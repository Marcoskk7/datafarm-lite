"""NVIDIA SimReady retrieval over the Hugging Face Hub HTTP API and the USD Search API.

Two indexes, one client:

1. **Hub datasets** — one directory per asset, each carrying its own packaging manifest
   (``package_id``, ``license``, hashes) and a bill of materials listing every file with its size
   and sha256. The default dataset is ``nvidia/simready-assets``; every publisher (NVIDIA, Palatial,
   AGiBot-X, Comau, ...) keeps its own repository, so an asset is addressed by
   ``(dataset, asset directory)``.
2. **USD Search API** — the catalog behind SimReady Central, ``/search``. It indexes every
   publisher's dataset, ranks by semantic similarity, paginates by cursor and reports the catalog
   size in the ``x-paginable-total`` header. Results are plain Hub URLs
   (``/datasets/<repo>/blob/<commit>/<asset>/simready_usd/<file>.usd``), which is exactly what
   :meth:`SimReadyClient.probe` and :meth:`SimReadyClient.fetch` consume.

Retrieval degrades deliberately: ``*.hf.space`` (the search API's host) is unreachable from some
deployments (mainland China), and mirrors do not proxy the Space, so discovery cannot assume it:

    api (live, every publisher) -> cache (last catalog, every publisher) -> tree (NVIDIA dataset)

``source="auto"`` walks that ladder and never raises for an unreachable API; it only fails when no
rung works, and it reports which rung answered so a run can be audited. In a restricted network,
build the catalog with ``tools/simready.py index`` while the API is reachable, point ``HF_ENDPOINT``
(at ``https://hf-mirror.com``, or a proxy) at whatever serves the package bytes, and search with
``--source cache`` so an unreachable API costs no timeout. Mirror caveats, measured 2026-12-02:
docs/reference/scene-assembly.md.

Downloading verifies the BOM digest against the packaging manifest (when the manifest declares one;
``bom_verified_against_packaging`` records which) and every file against the BOM,
then writes a fetch manifest that later stages bind by content.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Iterable

from datafarm.kernel.io import atomic_write_json, sha256_file, utc_now

DEFAULT_ENDPOINT = "https://huggingface.co"
DEFAULT_SEARCH_ENDPOINT = "https://nvidia-simready-central.hf.space"
DATASET = "nvidia/simready-assets"
PACKAGING = "com.nvidia.simready.packaging.json"
BOM = ".metadata/com.nvidia.simready.packaging.bom.json"
ROOT_USDS = ".metadata/com.nvidia.simready.root_usds.json"
LICENSE = ".metadata/LICENSE.txt"
PHYSICS_LAYER = "simready_usd/payloads/Physics/physics.usda"
FETCH_MANIFEST = "simready-fetch.json"
FETCH_SCHEMA = "datafarm.simready-fetch/1"
INDEX_SCHEMA = "datafarm.simready-index/1"
SEARCH_SOURCES = ("auto", "api", "cache", "tree")
API_PAGE_LIMIT = 1000
_ROOT_USD_SUFFIXES = (".usd", ".usda")
_COMMIT = re.compile(r"^[0-9a-f]{40}$")
_ASSET = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
ASSET_NAME = _ASSET  # 资产名语法（缓存目录名）；作者布局与 fetch manifest 中的名字都按它校验
_JOINT = re.compile(r"def\s+Physics(Prismatic|Revolute|Fixed|Spherical)Joint\s+\"([^\"]+)\"")
_ASSET_URL = re.compile(r"/datasets/([^/]+/[^/]+)/(?:blob|resolve)/([^/]+)/([^/]+)/")


class SimReadyError(RuntimeError):
    pass


class SimReadyNotFound(SimReadyError):
    """The endpoint answered, but the object does not exist (HTTP 404)."""


class SimReadyFailure(SimReadyError):
    """Something failed, and ``attempts`` says at which step and why.

    Search failures carry one entry per index rung (``api``/``cache``/``tree``) with
    ``{"source", "status", "error"}``; fetch failures carry one entry with ``step``
    (``pin``/``packaging``/``bom``/``file:<relative>``). ``str(error)`` always names the step too,
    so a log line alone is still readable.
    """

    def __init__(self, message: str, attempts: list[dict[str, Any]]):
        super().__init__(message)
        self.attempts = attempts


def _brief(error: BaseException, width: int = 220) -> str:
    text = str(error).replace("\n", " ")
    return text if len(text) <= width else text[: width - 1] + "…"


def endpoint_from_env() -> str:
    return os.environ.get("HF_ENDPOINT", DEFAULT_ENDPOINT).rstrip("/")


def search_endpoint_from_env() -> str:
    """``SIMREADY_SEARCH_ENDPOINT``; set it to an empty string to force the Hub-only path."""
    return os.environ.get("SIMREADY_SEARCH_ENDPOINT", DEFAULT_SEARCH_ENDPOINT).rstrip("/")


def index_cache_from_env() -> Path | None:
    value = os.environ.get("SIMREADY_INDEX_CACHE")
    return Path(value).expanduser() if value else None


def source_from_env() -> str:
    return (os.environ.get("SIMREADY_SEARCH_SOURCE") or "auto").strip().lower()


def tokens(text: str) -> list[str]:
    """Split asset names and queries into lowercase words: ``bigPlate_a01`` -> big, plate, a01."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    return [t for t in re.split(r"[^A-Za-z0-9]+", spaced.lower()) if t]


def score(name: str, terms: Iterable[str]) -> float:
    """Word-level match score; 0 means no query term matched the asset name."""
    words = tokens(name)
    total = 0.0
    for term in terms:
        term = term.lower()
        if term in words:
            total += 2.0
        elif any(w.startswith(term) or term in w for w in words):
            total += 1.0
    return total


def parse_asset_url(url: str) -> tuple[str, str, str] | None:
    """``(dataset, commit, asset)`` from a Hub blob/resolve URL, or None if it is not one."""
    match = _ASSET_URL.search(urllib.parse.urlsplit(url).path)
    if not match:
        return None
    return match.group(1), match.group(2), match.group(3)


def parse_joints(physics_usda: str) -> list[dict[str, Any]]:
    """Joints declared in a SimReady physics layer, with axis and limits when authored."""
    joints = []
    matches = list(_JOINT.finditer(physics_usda))
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(physics_usda)
        body = physics_usda[match.end():end]

        def attr(name: str) -> str | None:
            found = re.search(r"physics:" + name + r"\s*=\s*\"?([^\"\n]+)\"?", body)
            return found.group(1).strip() if found else None

        joint: dict[str, Any] = {"name": match.group(2), "type": match.group(1).lower()}
        if attr("axis"):
            joint["axis"] = attr("axis")
        for key in ("lowerLimit", "upperLimit"):
            value = attr(key)
            if value is not None:
                try:
                    joint[key] = float(value)
                except ValueError:
                    pass
        joints.append(joint)
    return joints


@dataclass
class Candidate:
    """One asset directory. ``dataset``/``revision`` identify where it lives and which commit to fetch.

    ``score`` is comparable only within one response (rank for API hits, word overlap for tree/cache
    hits); ``similarity`` keeps the API's own number when there is one.
    """

    asset: str
    score: float
    joints: list[dict[str, Any]] | None = None
    license: str | None = None
    package_id: str | None = None
    collection: str | None = None
    dataset: str | None = None
    revision: str | None = None
    url: str | None = None
    source: str | None = None
    similarity: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {key: value for key, value in self.__dict__.items() if value is not None}


def parse_collection(physics_usda: str) -> str | None:
    """SimReady records the source kit, e.g. ``props_endeavor_kitchen``, in the layer metadata."""
    found = re.search(r"asset_dir\s*=\s*\"[^\"]*?/([^/\"]+)/[^/\"]+\"", physics_usda)
    return found.group(1) if found else None


@dataclass
class SimReadyClient:
    endpoint: str = field(default_factory=endpoint_from_env)
    dataset: str = DATASET
    revision: str = "main"
    timeout_s: float = 60.0
    retries: int = 3
    opener: Callable[..., Any] = urllib.request.urlopen
    search_endpoint: str = field(default_factory=search_endpoint_from_env)
    search_timeout_s: float = 12.0
    search_retries: int = 1
    index_cache: Path | None = field(default_factory=index_cache_from_env)

    def __post_init__(self) -> None:
        self.endpoint = self.endpoint.rstrip("/")
        self.search_endpoint = self.search_endpoint.rstrip("/")
        for name, value in (("endpoint", self.endpoint), ("search_endpoint", self.search_endpoint)):
            parsed = urllib.parse.urlsplit(value)
            if parsed.scheme not in ("http", "https") or parsed.username or parsed.query:
                raise SimReadyError(f"{name} must be a plain http(s) URL without credentials or query")
        if self.index_cache is not None:
            self.index_cache = Path(self.index_cache)

    # -- HTTP ---------------------------------------------------------------------------------
    def _rehost(self, url: str) -> str:
        """Pagination links point at huggingface.co; keep following the configured endpoint."""
        parsed, base = urllib.parse.urlsplit(url), urllib.parse.urlsplit(self.endpoint)
        return urllib.parse.urlunsplit((base.scheme, base.netloc, parsed.path, parsed.query, ""))

    def _open(self, url: str, *, timeout: float | None = None, retries: int | None = None):
        attempts = self.retries if retries is None else retries
        last: Exception | None = None
        for attempt in range(attempts):
            try:
                return self.opener(urllib.request.Request(url, headers={"User-Agent": "datafarm-lite"}),
                                   timeout=self.timeout_s if timeout is None else timeout)
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    raise SimReadyNotFound(f"404 for {url}") from exc
                if exc.code in (401, 403):
                    raise SimReadyError(f"{exc.code} for {url}") from exc
                last = exc
            except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
                last = exc
            time.sleep(min(2 ** attempt, 8))
        raise SimReadyError(f"request failed after {attempts} attempts: {url}: {last}")

    def _json(self, url: str) -> tuple[Any, str]:
        with self._open(url) as response:
            return json.loads(response.read()), response.headers.get("Link") or ""

    def _search_json(self, url: str) -> tuple[Any, dict[str, str]]:
        """One USD Search response plus its headers (``x-paginable-total``, ``x-next-cursor``)."""
        if not self.search_endpoint:
            raise SimReadyError("no search endpoint configured")
        with self._open(url, timeout=self.search_timeout_s, retries=self.search_retries) as response:
            payload = json.loads(response.read())
            headers = getattr(response, "headers", None) or {}
            return payload, {str(key).lower(): str(value) for key, value in headers.items()}

    def _quote(self, relative: str) -> str:
        return urllib.parse.quote(relative, safe="/@")

    def file_url(self, asset: str, relative: str, *, dataset: str | None = None,
                 revision: str | None = None) -> str:
        dataset = dataset or self.dataset
        revision = revision or self.revision
        return f"{self.endpoint}/datasets/{dataset}/resolve/{revision}/{self._quote(asset + '/' + relative)}"

    def read_bytes(self, asset: str, relative: str, *, dataset: str | None = None,
                   revision: str | None = None) -> bytes:
        with self._open(self.file_url(asset, relative, dataset=dataset, revision=revision)) as response:
            return response.read()

    def read_json(self, asset: str, relative: str, *, dataset: str | None = None,
                  revision: str | None = None) -> Any:
        return json.loads(self.read_bytes(asset, relative, dataset=dataset, revision=revision))

    def _read_optional(self, asset: str, relative: str, *, dataset: str, revision: str) -> bytes | None:
        """Metadata that NVIDIA packages carry but some publisher packages omit."""
        try:
            return self.read_bytes(asset, relative, dataset=dataset, revision=revision)
        except SimReadyNotFound:
            return None

    # -- revision and index -------------------------------------------------------------------
    def pin(self) -> str:
        """Resolve ``revision`` to a commit sha so every later URL is immutable."""
        if _COMMIT.fullmatch(self.revision):
            return self.revision
        info, _ = self._json(f"{self.endpoint}/api/datasets/{self.dataset}/revision/{self.revision}")
        sha = info.get("sha") if isinstance(info, dict) else None
        if not isinstance(sha, str) or not _COMMIT.fullmatch(sha):
            raise SimReadyError(f"cannot resolve revision {self.revision!r}")
        self.revision = sha
        return sha

    def list_assets(self) -> list[str]:
        url = f"{self.endpoint}/api/datasets/{self.dataset}/tree/{self.revision}?recursive=false&limit=1000"
        names: list[str] = []
        while url:
            page, link = self._json(url)
            names.extend(item["path"] for item in page if item.get("type") == "directory")
            match = re.search(r"<([^>]+)>;\s*rel=\"next\"", link)
            url = self._rehost(match.group(1)) if match else ""
        return sorted(set(names))

    # -- USD Search API -----------------------------------------------------------------------
    def api_search(self, terms: list[str], *, limit: int = 50,
                   dataset: str | None = None) -> tuple[list[Candidate], dict[str, str]]:
        """Query the SimReady Central catalog: every publisher, semantic ranking, one page.

        Raises :class:`SimReadyError` when the endpoint is unreachable or answers with
        something unexpected — :meth:`search` decides whether to degrade.
        """
        if not terms:
            raise SimReadyError("search needs at least one term")
        params = {"description": " ".join(terms), "limit": str(max(1, min(int(limit), API_PAGE_LIMIT)))}
        payload, headers = self._search_json(f"{self.search_endpoint}/search?{urllib.parse.urlencode(params)}")
        if not isinstance(payload, list):
            raise SimReadyError("unexpected USD Search response: expected a list of hits")
        results: list[Candidate] = []
        seen: set[tuple[str, str]] = set()
        for index, item in enumerate(payload):
            target = parse_asset_url(item.get("url") or "") if isinstance(item, dict) else None
            if target is None:
                continue
            repo, commit, asset = target
            if dataset and repo != dataset:
                continue
            if (repo, asset) in seen:
                continue  # one hit per asset directory, not per root USD
            seen.add((repo, asset))
            similarity = item.get("score")
            results.append(Candidate(
                asset=asset,
                score=float(len(payload) - index),
                dataset=repo,
                revision=commit if _COMMIT.fullmatch(commit) else None,
                url=item.get("url"),
                source="api",
                similarity=float(similarity) if isinstance(similarity, (int, float)) else None,
            ))
        return results, headers

    def refresh_index(self, cache: Path | None = None, *, page_limit: int = API_PAGE_LIMIT,
                      max_pages: int = 20, log: Callable[[str], None] = lambda message: None) -> dict[str, Any]:
        """Write the whole catalog to ``cache`` so later searches work with the API unreachable.

        Paging follows ``x-next-cursor`` while ``x-has-more`` is true. One entry per asset
        directory: several root USDs of the same asset collapse into one line.
        """
        target = Path(cache or self.index_cache or "simready-index.json")
        assets: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        cursor: str | None = None
        total: int | None = None
        pages = 0
        while pages < max_pages:
            params = {"limit": str(min(int(page_limit), API_PAGE_LIMIT))}
            if cursor:
                params["cursor"] = cursor
            payload, headers = self._search_json(f"{self.search_endpoint}/search?{urllib.parse.urlencode(params)}")
            if not isinstance(payload, list):
                raise SimReadyError("unexpected USD Search response: expected a list of hits")
            for item in payload:
                target_url = item.get("url") if isinstance(item, dict) else None
                parsed = parse_asset_url(target_url or "")
                if parsed is None:
                    continue
                repo, commit, asset = parsed
                if (repo, asset) in seen:
                    continue
                seen.add((repo, asset))
                assets.append({"dataset": repo, "asset": asset, "revision": commit, "url": target_url})
            if headers.get("x-paginable-total", "").isdigit():
                total = int(headers["x-paginable-total"])
            cursor = headers.get("x-next-cursor")
            pages += 1
            log(f"simready: catalog page {pages}: {len(assets)} assets, total {total}")
            if headers.get("x-has-more", "").lower() != "true" or not cursor:
                break
        document = {
            "schema": INDEX_SCHEMA,
            "search_endpoint": self.search_endpoint,
            "captured_at": utc_now(),
            "total": total if total is not None else len(assets),
            "asset_count": len(assets),
            "assets": sorted(assets, key=lambda entry: (entry["dataset"], entry["asset"])),
        }
        atomic_write_json(target, document)
        return document

    def cached_candidates(self, cache: Path | None = None,
                          dataset: str | None = None) -> list[Candidate]:
        target = cache or self.index_cache
        if target is None:
            raise SimReadyError("no catalog cache configured: run `simready.py index` first")
        path = Path(target)
        document = json.loads(path.read_text(encoding="utf-8"))
        if document.get("schema") != INDEX_SCHEMA:
            raise SimReadyError(f"{path}: not a SimReady catalog (schema {document.get('schema')!r})")
        results = []
        for entry in document.get("assets") or []:
            repo = entry.get("dataset") or self.dataset
            if dataset and repo != dataset:
                continue
            results.append(Candidate(asset=entry["asset"], score=0.0, dataset=repo,
                                     revision=entry.get("revision"), url=entry.get("url"), source="cache"))
        return results

    # -- search -------------------------------------------------------------------------------
    def search(self, terms: list[str], *, source: str | None = None, context: list[str] = (),
               names: list[str] | None = None, limit: int = 10, require_joint: str | None = None,
               min_joints: int = 1, probe: bool = False, probe_limit: int = 40, workers: int = 8,
               dataset: str | None = None,
               log: Callable[[str], None] = lambda message: None) -> list[Candidate]:
        """Rank assets against ``terms``.

        ``source`` picks the index: ``api`` (SimReady Central, every publisher), ``cache`` (last
        :meth:`refresh_index`, every publisher), ``tree`` (Hub listing of ``self.dataset`` only) or
        ``auto`` (api -> cache -> tree, degrading instead of failing). ``names`` restricts the pool
        and therefore implies ``tree``. With ``probe`` (implied by ``require_joint``) the top
        ``probe_limit`` hits are probed in parallel and re-ranked by name, source collection and
        joint names; ``context`` terms (e.g. ``kitchen``) only score against collection and joints.
        """
        if not terms:
            raise SimReadyError("search needs at least one term")
        chosen = (source or source_from_env()).strip().lower()
        if chosen not in SEARCH_SOURCES:
            raise SimReadyError(f"source must be one of {', '.join(SEARCH_SOURCES)}")
        if names is not None:
            chosen = "tree"
        wanted = max(limit, probe_limit) if (probe or require_joint) else limit
        ranked = self._ranked(terms, chosen, wanted, dataset=dataset, names=names, log=log)
        if not (probe or require_joint):
            return ranked[:limit]
        head = ranked[:probe_limit]
        with ThreadPoolExecutor(max_workers=max(1, workers)) as pool_exec:
            probed = list(pool_exec.map(self.probe, head))
        results: list[Candidate] = []
        for candidate in probed:
            matching = [j for j in candidate.joints or [] if j["type"] == require_joint]
            if require_joint and len(matching) < min_joints:
                continue
            extra = " ".join([candidate.collection or ""] + [j["name"] for j in candidate.joints or []])
            candidate.score = candidate.score + 0.5 * score(extra, [*terms, *context])
            results.append(candidate)
        results.sort(key=lambda c: (-c.score, c.asset))
        return results[:limit]

    def _ranked(self, terms: list[str], source: str, wanted: int, *, dataset: str | None,
                names: list[str] | None, log: Callable[[str], None]) -> list[Candidate]:
        if source == "tree":
            return self._only("tree", lambda: self._tree_candidates(terms, names))
        if source == "api":
            return self._only("api", lambda: self.api_search(terms, limit=wanted, dataset=dataset)[0])
        if source == "cache":
            return self._only("cache", lambda: self._cache_candidates(terms, dataset))
        attempts: list[dict[str, Any]] = []
        try:
            return self.api_search(terms, limit=wanted, dataset=dataset)[0]
        except SimReadyError as exc:
            attempts.append({"source": "api", "status": "failed", "error": _brief(exc)})
            log(f"simready: USD Search API unavailable ({_brief(exc)}); degrading")
        if self.index_cache and self.index_cache.is_file():
            try:
                candidates = self._cache_candidates(terms, dataset)
                log(f"simready: using cached catalog {self.index_cache}")
                return candidates
            except (OSError, ValueError, KeyError) as exc:
                attempts.append({"source": "cache", "status": "failed", "error": _brief(exc)})
                log(f"simready: cached catalog unusable ({_brief(exc)}); degrading")
            except SimReadyError as exc:
                attempts.append({"source": "cache", "status": "failed", "error": _brief(exc)})
                log(f"simready: cached catalog unusable ({_brief(exc)}); degrading")
        else:
            attempts.append({"source": "cache", "status": "skipped",
                             "error": f"no catalog cache configured (run `simready.py index --dest {self.index_cache or 'PATH'}`)"})
        log("simready: falling back to the Hub tree listing")
        try:
            return self._tree_candidates(terms, names)
        except SimReadyError as exc:
            attempts.append({"source": "tree", "status": "failed", "error": _brief(exc)})
            raise SimReadyFailure("no SimReady index answered: " + "; ".join(
                f"{a['source']} {a['status']}: {a['error']}" for a in attempts), attempts) from exc

    def _only(self, source: str, call: Callable[[], list[Candidate]]) -> list[Candidate]:
        """Run one explicitly requested source: no fallback, but the failure names it."""
        try:
            return call()
        except SimReadyError as exc:
            raise SimReadyFailure(f"{source} source failed: {_brief(exc)}",
                                  [{"source": source, "status": "failed", "error": _brief(exc)}]) from exc

    def _tree_candidates(self, terms: list[str], names: list[str] | None = None) -> list[Candidate]:
        pool = names if names is not None else self.list_assets()
        ranked = sorted(((score(n, terms), n) for n in pool), key=lambda item: (-item[0], item[1]))
        return [Candidate(asset=name, score=value, dataset=self.dataset,
                          revision=self.revision if _COMMIT.fullmatch(self.revision) else None,
                          source="tree")
                for value, name in ranked if value > 0]

    def _cache_candidates(self, terms: list[str], dataset: str | None = None) -> list[Candidate]:
        """Rank a cached catalog by asset name, with the publisher as a weaker match.

        The cache has no similarity scores, so ``franka`` also has to find ``fr3v2_1`` and the other
        ``frankarobotics/simready-assets`` packages: the publisher org scores half a term.
        """
        pool = self.cached_candidates(dataset=dataset)
        ranked = sorted(((score(c.asset, terms) + 0.5 * score((c.dataset or "").split("/")[0], terms), c)
                         for c in pool), key=lambda item: (-item[0], item[1].asset))
        return [candidate for value, candidate in ranked if value > 0]

    # -- probe --------------------------------------------------------------------------------
    def probe(self, asset: "str | Candidate") -> Candidate:
        """Read packaging manifest, source collection and physics joints without downloading geometry."""
        if isinstance(asset, Candidate):
            name, dataset, revision = asset.asset, asset.dataset or self.dataset, asset.revision or self.revision
            base = asset
        else:
            name, dataset, revision, base = asset, self.dataset, self.revision, None
        try:
            packaging = self.read_json(name, PACKAGING, dataset=dataset, revision=revision)
        except SimReadyError as exc:
            raise SimReadyFailure(f"{dataset}/{name}: packaging failed: {_brief(exc)}",
                                  [{"step": "packaging", "error": _brief(exc)}]) from exc
        try:
            layer = self.read_bytes(name, PHYSICS_LAYER, dataset=dataset, revision=revision).decode("utf-8", "replace")
            joints, collection = parse_joints(layer), parse_collection(layer)
        except SimReadyError:
            joints, collection = None, None
        return Candidate(
            asset=name,
            score=base.score if base else 0.0,
            joints=joints,
            license=packaging.get("license"),
            package_id=packaging.get("package_id"),
            collection=collection,
            dataset=dataset if dataset != self.dataset else (base.dataset if base else None),
            revision=revision if _COMMIT.fullmatch(revision) else (base.revision if base else None),
            url=base.url if base else None,
            source=base.source if base else None,
            similarity=base.similarity if base else None,
        )

    # -- download -----------------------------------------------------------------------------
    def fetch(self, asset: str, destination: Path, *, skip: Callable[[str], bool] | None = None,
              log: Callable[[str], None] = lambda message: None, dataset: str | None = None,
              revision: str | None = None) -> dict[str, Any]:
        """Download one asset into ``destination/<asset>`` and verify it against its own BOM.

        ``dataset``/``revision`` come from a search hit when the asset is not in ``self.dataset``;
        the commit is mandatory there because only the search index says which commit the hit
        describes. Files already present with the right digest are kept (resume).
        """
        if not _ASSET.fullmatch(asset):
            raise SimReadyError(f"invalid asset name {asset!r}")
        repo = dataset or self.dataset
        try:
            commit = revision or (self.pin() if repo == self.dataset else "")
        except SimReadyError as exc:
            raise SimReadyFailure(f"{repo}: resolving the revision failed: {_brief(exc)}",
                                  [{"step": "pin", "error": _brief(exc)}]) from exc
        if not _COMMIT.fullmatch(commit):
            raise SimReadyError(f"{repo}/{asset}: pass the commit sha from the search result")
        root = Path(destination) / asset

        def read(relative: str, step: str) -> bytes:
            try:
                return self.read_bytes(asset, relative, dataset=repo, revision=commit)
            except SimReadyError as exc:
                raise SimReadyFailure(f"{repo}/{asset}: {step} failed: {_brief(exc)}",
                                      [{"step": step, "error": _brief(exc)}]) from exc

        packaging_bytes = read(PACKAGING, "packaging")
        packaging = json.loads(packaging_bytes)
        bom_bytes = read(BOM, "bom")
        declared = {m.get("name"): m.get("hash", {}).get("sha256") for m in packaging.get("metadata", [])}
        bom_digest = hashlib.sha256(bom_bytes).hexdigest()
        declared_bom = declared.get(PurePosixPath(BOM).name)
        if declared_bom not in (None, bom_digest):
            raise SimReadyError(f"{asset}: BOM digest does not match the packaging manifest")
        # 未在 packaging manifest 声明摘要的 BOM 只能信任来源 commit：如实记录，不冒充已校验
        bom_verified = declared_bom is not None
        if not bom_verified:
            log(f"{asset}: packaging manifest declares no BOM digest; BOM trusted from commit {commit} only")
        bom = json.loads(bom_bytes)
        items = bom.get("items")
        if not isinstance(items, list) or not items:
            raise SimReadyError(f"{asset}: empty bill of materials")
        metadata = {PACKAGING: packaging_bytes, BOM: bom_bytes}
        for relative in (ROOT_USDS, LICENSE):
            data = self._read_optional(asset, relative, dataset=repo, revision=commit)
            if data is not None:
                metadata[relative] = data
        for relative, data in metadata.items():
            _write(root / relative, data)
        files, skipped = [], []
        for item in items:
            relative, digest, size = item["relative_path"], item["hash"]["sha256"], int(item["size"])
            _safe_relative(relative)
            if skip and skip(relative):
                skipped.append(relative)
                continue
            target = root / relative
            if not (target.is_file() and target.stat().st_size == size and sha256_file(target) == digest):
                log(f"{asset}: {relative} ({size} B)")
                try:
                    self._download(asset, relative, target, digest, size, dataset=repo, revision=commit)
                except SimReadyError as exc:
                    raise SimReadyFailure(f"{repo}/{asset}: download of {relative} failed: {_brief(exc)}",
                                          [{"step": "file:" + relative, "error": _brief(exc)}]) from exc
            files.append({"relative_path": relative, "sha256": digest, "size": size})
        roots = _root_usds(metadata.get(ROOT_USDS), files)
        manifest = {
            "schema": FETCH_SCHEMA,
            "asset": asset,
            "dataset": repo,
            "revision": commit,
            "source_uri": f"https://huggingface.co/datasets/{repo}/tree/{commit}/{asset}",
            "package_id": packaging.get("package_id"),
            "license": packaging.get("license") or "unknown",
            "package_hash": packaging.get("package_hash", {}).get("sha256"),
            "content_hash": packaging.get("content_hash", {}).get("sha256"),
            "bom_sha256": bom_digest,
            "bom_verified_against_packaging": bom_verified,
            "root_usds": roots,
            "retrieved_at": utc_now(),
            "files": files,
            "skipped": skipped,
            "metadata_files": {k: hashlib.sha256(v).hexdigest() for k, v in metadata.items()},
        }
        atomic_write_json(root / FETCH_MANIFEST, manifest)
        return manifest

    def _download(self, asset: str, relative: str, target: Path, digest: str, size: int, *,
                  dataset: str | None = None, revision: str | None = None) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(self.retries):
            handle, temporary = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
            hasher, written = hashlib.sha256(), 0
            try:
                url = self.file_url(asset, relative, dataset=dataset, revision=revision)
                with os.fdopen(handle, "wb") as out, self._open(url) as response:
                    for block in iter(lambda: response.read(1 << 20), b""):
                        out.write(block)
                        hasher.update(block)
                        written += len(block)
                if written == size and hasher.hexdigest() == digest:
                    os.replace(temporary, target)
                    return
            except (OSError, SimReadyError):
                if attempt == self.retries - 1:
                    raise
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
        raise SimReadyError(f"{asset}/{relative}: downloaded bytes do not match the BOM digest")


def _root_usds(declared: bytes | None, files: list[dict[str, Any]]) -> list[str]:
    """Root USDs from ``root_usds.json`` when the package ships one, else the BOM's top-level layers."""
    if declared is not None:
        return json.loads(declared).get("entries") or []
    return [item["relative_path"] for item in files
            if PurePosixPath(item["relative_path"]).suffix in _ROOT_USD_SUFFIXES
            and len(PurePosixPath(item["relative_path"]).parts) == 2]


def thumbnails_only_skip(relative: str) -> bool:
    """Default skip rule: texture preview thumbnails are not referenced by any USD layer."""
    parts = PurePosixPath(relative).parts
    return ".thumbs" in parts and parts[:2] != ("simready_usd", ".thumbs")


def verify_fetch(root: Path) -> dict[str, Any]:
    """Re-hash a fetched asset directory against its fetch manifest."""
    manifest = json.loads((Path(root) / FETCH_MANIFEST).read_text(encoding="utf-8"))
    if manifest.get("schema") != FETCH_SCHEMA:
        raise SimReadyError("not a SimReady fetch manifest")
    for item in manifest["files"]:
        path = Path(root) / item["relative_path"]
        if not path.is_file() or sha256_file(path) != item["sha256"]:
            raise SimReadyError(f"fetched file changed or missing: {item['relative_path']}")
    return manifest


def _safe_relative(relative: str) -> None:
    path = PurePosixPath(relative)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise SimReadyError(f"unsafe BOM path {relative!r}")


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
