"""SimReady search over the USD Search API, with the cache and Hub-tree fallbacks."""
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import urllib.error
import urllib.parse

from datafarm.adapters.assets.simready import (
    BOM, INDEX_SCHEMA, PACKAGING, ROOT_USDS, LICENSE, Candidate, SimReadyClient, SimReadyError,
    SimReadyFailure,
)

COMMIT = "a" * 40
OTHER = "b" * 40
NVIDIA = "nvidia/simready-assets"
PALATIAL = "PalatialSim/palatial-nv-asset-library"


class Response(io.BytesIO):
    def __init__(self, payload, headers: dict[str, str] | None = None):
        super().__init__(payload if isinstance(payload, bytes) else json.dumps(payload).encode())
        self.headers = headers or {}


class FakeServer:
    """Serves the USD Search API on one host and the Hub API on another; records every URL."""

    def __init__(self, *, hits=None, pages=None, tree_pages=None, files=None,
                 search_error: str | None = None, hub_error: str | None = None):
        self.hits = hits or []
        self.pages = pages or []
        self.tree_pages = tree_pages or []
        self.files = files or {}
        self.search_error = search_error
        self.hub_error = hub_error
        self.urls: list[str] = []

    def __call__(self, request, timeout):
        url, path = request.full_url, urllib.parse.urlsplit(request.full_url).path
        self.urls.append(url)
        if "search.test" in url:
            if self.search_error:
                raise urllib.error.URLError(self.search_error)
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            index = int(query.get("cursor", ["0"])[0])
            hits, headers = self.pages[index] if self.pages else (self.hits, {})
            return Response(hits, {"x-paginable-total": str(sum(len(p[0]) for p in self.pages) or len(self.hits)),
                                   "x-has-more": "true" if self.pages and index + 1 < len(self.pages) else "false",
                                   **({"x-next-cursor": str(index + 1)} if self.pages and index + 1 < len(self.pages) else {}),
                                   **headers})
        if self.hub_error:
            raise urllib.error.URLError(self.hub_error)
        if "/revision/" in path:
            return Response({"sha": COMMIT})
        if "/tree/" in path:
            query = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)
            index = int(query.get("cursor", ["0"])[0])
            link = ""
            if index + 1 < len(self.tree_pages):
                link = f'<https://huggingface.co{path}?limit=1000&cursor={index + 1}>; rel="next"'
            return Response(self.tree_pages[index], {"Link": link} if link else {})
        commit, relative = path.split("/resolve/", 1)[1].split("/", 1)
        relative = urllib.parse.unquote(relative)
        if relative not in self.files:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return Response(self.files[relative])


def hit(repo: str, commit: str, asset: str, score: float) -> dict:
    return {"url": f"https://huggingface.co/datasets/{repo}/blob/{commit}/{asset}/simready_usd/{asset}_01.usd",
            "score": score}


def client(server, **kwargs) -> SimReadyClient:
    return SimReadyClient(endpoint="https://hub.test", search_endpoint="https://search.test",
                          revision="main", opener=server, retries=1, search_retries=1, **kwargs)


def package(asset: str, files: dict[str, bytes], *, metadata: dict | None = None) -> dict[str, bytes]:
    """A minimal SimReady package: packaging manifest + honest BOM + the given files."""
    bom = json.dumps({"items": [{"relative_path": k, "size": len(v), "hash": {"sha256": hashlib.sha256(v).hexdigest()}}
                                for k, v in files.items()]}).encode()
    manifest = {"package_id": f"pkg.{asset}", "license": "CC-BY-4.0", "metadata": list((metadata or {}).items())}
    manifest["metadata"].append({"name": Path(BOM).name, "hash": {"sha256": hashlib.sha256(bom).hexdigest()}})
    return {f"{asset}/{PACKAGING}": json.dumps(manifest).encode(),
            f"{asset}/{BOM}": bom} | {f"{asset}/{k}": v for k, v in files.items()}


class SearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_api_search_maps_publisher_dataset_commit_and_keeps_relevance_order(self):
        server = FakeServer(hits=[hit(NVIDIA, COMMIT, "primitives_block_a01", 1.15),
                                  {"url": "https://huggingface.co/datasets/" + NVIDIA + "/blob/" + COMMIT
                                          + "/primitives_block_a01/simready_usd/second_root.usd", "score": 1.12},
                                  hit(PALATIAL, OTHER, "D00034", 1.10)])
        found = client(server).search(["cube"], source="api")
        self.assertEqual([c.asset for c in found], ["primitives_block_a01", "D00034"])
        self.assertEqual(found[1].dataset, PALATIAL)
        self.assertEqual(found[1].revision, OTHER)
        self.assertEqual(found[1].source, "api")
        self.assertAlmostEqual(found[0].similarity, 1.15)
        self.assertGreater(found[0].score, found[1].score)
        self.assertEqual(json.loads(json.dumps(found[1].to_dict()))["dataset"], PALATIAL)

    def test_dataset_filter_keeps_only_that_publisher(self):
        server = FakeServer(hits=[hit(NVIDIA, COMMIT, "cube_a01", 1.2), hit(PALATIAL, OTHER, "D00034", 1.1)])
        found = client(server).search(["cube"], source="api", dataset=NVIDIA)
        self.assertEqual([c.asset for c in found], ["cube_a01"])

    def test_auto_degrades_to_the_hub_tree_when_the_api_is_unreachable(self):
        server = FakeServer(tree_pages=[[{"type": "directory", "path": "table_a01"},
                                        {"type": "directory", "path": "dishware_plate_a01"}]],
                            search_error="blocked by network")
        notes: list[str] = []
        found = client(server).search(["table"], source="auto", log=notes.append)
        self.assertEqual([(c.asset, c.source) for c in found], [("table_a01", "tree")])
        self.assertTrue(any("degrading" in note for note in notes))
        self.assertTrue(any("/api/datasets" in url for url in server.urls))

    def test_auto_prefers_the_cached_catalog_over_the_tree_listing(self):
        cache = self.tmp / "index.json"
        cache.write_text(json.dumps({"schema": INDEX_SCHEMA, "assets": [
            {"dataset": NVIDIA, "asset": "primitives_cube_nvidia_a01", "revision": COMMIT,
             "url": "https://huggingface.co/datasets/nvidia/simready-assets/blob/" + COMMIT + "/x"},
            {"dataset": PALATIAL, "asset": "cube_toy_a02", "revision": OTHER, "url": "u"},
        ]}), encoding="utf-8")
        server = FakeServer(search_error="blocked by network")
        notes: list[str] = []
        found = client(server, index_cache=cache).search(["cube"], source="auto", log=notes.append)
        self.assertEqual(sorted(c.asset for c in found), ["cube_toy_a02", "primitives_cube_nvidia_a01"])
        self.assertTrue(all(c.source == "cache" for c in found))
        self.assertFalse(any("/tree/" in url for url in server.urls))
        self.assertTrue(any("cached catalog" in note for note in notes))

    def test_cached_search_also_matches_the_publisher_org(self):
        cache = self.tmp / "index.json"
        cache.write_text(json.dumps({"schema": INDEX_SCHEMA, "assets": [
            {"dataset": PALATIAL, "asset": "D00034", "revision": OTHER, "url": "u"},
            {"dataset": NVIDIA, "asset": "dishware_plate_a01", "revision": COMMIT, "url": "u"},
        ]}), encoding="utf-8")
        found = client(FakeServer(), index_cache=cache).search(["palatial"], source="cache")
        self.assertEqual([c.asset for c in found], ["D00034"])

    def test_cache_source_without_a_cache_explains_what_to_run(self):
        with self.assertRaisesRegex(SimReadyError, "simready.py index"):
            client(FakeServer()).search(["cube"], source="cache")

    def test_a_catalog_without_the_expected_schema_is_rejected(self):
        cache = self.tmp / "index.json"
        cache.write_text(json.dumps({"schema": "something/else", "assets": []}), encoding="utf-8")
        with self.assertRaisesRegex(SimReadyError, "not a SimReady catalog"):
            client(FakeServer()).cached_candidates(cache=cache)

    def test_index_pages_the_catalog_and_dedupes_root_usds_per_asset(self):
        server = FakeServer(pages=[([hit(NVIDIA, COMMIT, "cube_a01", 1.0),
                                     {"url": "https://huggingface.co/datasets/" + NVIDIA + "/blob/" + COMMIT
                                             + "/cube_a01/simready_usd/cube_a01_02.usd", "score": 0.9}],
                                    {"x-paginable-total": "3"}),
                                   ([hit(PALATIAL, OTHER, "D00034", 0.8)], {"x-paginable-total": "3"})])
        cache = self.tmp / "index.json"
        document = client(server).refresh_index(cache)
        self.assertEqual(document["schema"], INDEX_SCHEMA)
        self.assertEqual(document["total"], 3)
        self.assertEqual([entry["asset"] for entry in document["assets"]], ["D00034", "cube_a01"])
        self.assertEqual(json.loads(cache.read_text(encoding="utf-8"))["asset_count"], 2)
        self.assertIn("cursor=1", server.urls[1])

    def test_probe_of_a_search_hit_reads_that_publishers_dataset(self):
        files = package("D00001", {"simready_usd/D00001.usd": b"#usda 1.0\n"},
                        metadata={"com.nvidia.simready.conformance.Package@1.0.0.json": "{}"})
        server = FakeServer(files=files)
        candidate = Candidate(asset="D00001", score=3.0, dataset=PALATIAL, revision=OTHER,
                              url="https://huggingface.co/datasets/" + PALATIAL + "/blob/" + OTHER + "/D00001/x.usd",
                              source="api")
        probed = client(server).probe(candidate)
        self.assertEqual((probed.dataset, probed.revision), (PALATIAL, OTHER))
        self.assertEqual(probed.package_id, "pkg.D00001")
        self.assertIsNone(probed.joints)  # this package ships no physics layer
        self.assertTrue(any(f"/datasets/{PALATIAL}/resolve/{OTHER}/D00001/" in url for url in server.urls))


    def test_probe_of_an_asset_without_a_manifest_names_the_step(self):
        with self.assertRaises(SimReadyFailure) as caught:
            client(FakeServer(files={})).probe("missing_a01")
        self.assertEqual(caught.exception.attempts[0]["step"], "packaging")


class FailureDiagnosticsTests(unittest.TestCase):
    """A failure has to say which rung or step broke, not only that something broke."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def test_dead_ladder_reports_api_cache_and_tree_in_order(self):
        server = FakeServer(search_error="blocked by network", hub_error="blocked by network")
        with self.assertRaises(SimReadyFailure) as caught:
            client(server).search(["cube"], source="auto")
        attempts = caught.exception.attempts
        self.assertEqual([a["source"] for a in attempts], ["api", "cache", "tree"])
        self.assertEqual([a["status"] for a in attempts], ["failed", "skipped", "failed"])
        self.assertIn("no catalog cache configured", attempts[1]["error"])
        self.assertIn("blocked by network", attempts[0]["error"])
        self.assertIn("api failed", str(caught.exception))
        self.assertIn("tree failed", str(caught.exception))

    def test_explicit_source_failure_names_that_source(self):
        with self.assertRaises(SimReadyFailure) as caught:
            client(FakeServer(search_error="blocked by network")).search(["cube"], source="api")
        self.assertEqual(caught.exception.attempts, [{"source": "api", "status": "failed",
                                                      "error": caught.exception.attempts[0]["error"]}])
        self.assertTrue(str(caught.exception).startswith("api source failed:"))
        self.assertNotIn("tree", str(caught.exception))

    def test_missing_cache_when_it_is_requested_explicitly(self):
        with self.assertRaises(SimReadyFailure) as caught:
            client(FakeServer()).search(["cube"], source="cache")
        self.assertIn("simready.py index", str(caught.exception))


class ExternalFetchTests(unittest.TestCase):
    """Publisher packages omit root_usds.json and LICENSE.txt; the fetch must still verify and record."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.files = package("D00001", {"simready_usd/D00001.usd": b"#usda 1.0\n",
                                        "simready_usd/textures/base.png": b"png" * 4})

    def test_external_asset_fetches_at_its_own_commit_and_derives_roots_from_the_bom(self):
        manifest = client(FakeServer(files=self.files)).fetch(
            "D00001", self.tmp, dataset=PALATIAL, revision=OTHER)
        self.assertEqual((manifest["dataset"], manifest["revision"]), (PALATIAL, OTHER))
        self.assertEqual(manifest["root_usds"], ["simready_usd/D00001.usd"])
        self.assertEqual(manifest["license"], "CC-BY-4.0")
        self.assertNotIn(ROOT_USDS, manifest["metadata_files"])
        self.assertNotIn(LICENSE, manifest["metadata_files"])
        self.assertIn(f"datasets/{PALATIAL}/tree/{OTHER}/D00001", manifest["source_uri"])

    def test_undeclared_bom_digest_is_recorded_as_unverified(self):
        manifest = client(FakeServer(files=self.files)).fetch("D00001", self.tmp, dataset=PALATIAL, revision=OTHER)
        self.assertTrue(manifest["bom_verified_against_packaging"])
        packaging = json.loads(self.files[f"D00001/{PACKAGING}"])
        packaging["metadata"] = [m for m in packaging["metadata"] if m["name"] != Path(BOM).name]
        self.files[f"D00001/{PACKAGING}"] = json.dumps(packaging).encode()
        manifest = client(FakeServer(files=self.files)).fetch("D00001", self.tmp / "b", dataset=PALATIAL,
                                                              revision=OTHER)
        self.assertFalse(manifest["bom_verified_against_packaging"])

    def test_a_missing_packaging_manifest_names_the_step(self):
        server = FakeServer(files={})  # every resolve answers 404
        with self.assertRaises(SimReadyFailure) as caught:
            client(server).fetch("D00001", self.tmp, dataset=PALATIAL, revision=OTHER)
        self.assertEqual(caught.exception.attempts[0]["step"], "packaging")
        self.assertIn("packaging failed", str(caught.exception))

    def test_a_missing_file_names_the_file(self):
        del self.files["D00001/simready_usd/textures/base.png"]
        with self.assertRaises(SimReadyFailure) as caught:
            client(FakeServer(files=self.files)).fetch("D00001", self.tmp, dataset=PALATIAL, revision=OTHER)
        self.assertEqual(caught.exception.attempts[0]["step"], "file:simready_usd/textures/base.png")

    def test_external_asset_without_a_commit_is_refused(self):
        with self.assertRaisesRegex(SimReadyError, "commit sha"):
            client(FakeServer(files=self.files)).fetch("D00001", self.tmp, dataset=PALATIAL)


if __name__ == "__main__":
    unittest.main()
