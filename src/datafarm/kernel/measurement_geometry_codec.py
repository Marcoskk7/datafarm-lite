"""Opt-in, lossless JSON geometry subtree interning (no simulator dependencies).

This is a transport codec, NOT measurement validation or physical certification.
Only subtrees below the four geometry channel names are eligible. Exact repeated
world-coordinate arrays may also be interned. Bounds, poses and transforms remain
inline, including their children.
All other fields survive unchanged. Catalogs contain raw JSON, never references.

Canonical JSON equality includes numeric types, float representations (including
negative zero), and array ordering; original JSON whitespace/key order is not a
transport invariant. SHA256 seals integrity, not authenticity. Small or unique
geometry need not shrink, and unique world arrays are never discarded to fit a cap.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from copy import deepcopy

ENCODING = "json-geometry-subtrees/1"
CHANNELS = frozenset({"source_geometry", "backend_source_geometry", "cooked_geometry", "source_boundary"})
REF_KEY = "$geometry_ref"
ENCODING_KEY = "geometry_encoding"
CATALOG_KEY = "geometry_catalog"
SEAL_KEY = "geometry_codec"
RESERVED = frozenset({ENCODING_KEY, CATALOG_KEY, SEAL_KEY})
# Codec safety bounds, not admission budgets. Callers must still enforce their
# original Episode/worker budgets. The input bound admits a 520 MB source envelope.
MAX_INPUT_BYTES = 1024 * 1024 * 1024
MAX_EXPANDED_BYTES = 1024 * 1024 * 1024
MAX_DEPTH = 64
MAX_NODES = 100_000_000
MAX_CATALOG_ENTRIES = 100_000
MIN_SUBTREE_BYTES = 256
_SHA = re.compile(r"[0-9a-f]{64}\Z")


_LIMIT_CONSTANTS = {
    "max_input_bytes": "MAX_INPUT_BYTES", "max_expanded_bytes": "MAX_EXPANDED_BYTES",
    "max_nodes": "MAX_NODES", "max_depth": "MAX_DEPTH",
    "max_catalog_entries": "MAX_CATALOG_ENTRIES",
}
_LIMIT_HARD_MAX = {
    "max_input_bytes": 16 * 1024 ** 3, "max_expanded_bytes": 16 * 1024 ** 3,
    "max_nodes": 1_000_000_000, "max_depth": 128, "max_catalog_entries": 1_000_000,
}


def validate_transport_limits(limits=None):
    """Resolve detached finite transport policy; data never authorizes its limits.

    Explicit policies require every key and exact positive integer values. None
    reads the current module constants, retaining historical default/test behavior.
    These resource limits are not physical or dataset admission criteria.
    """
    if limits is None:
        limits = {key: globals()[name] for key, name in _LIMIT_CONSTANTS.items()}
    if type(limits) is not dict or set(limits) != set(_LIMIT_CONSTANTS):
        raise ValueError("transport limits require exact plain mapping keys")
    for key, upper in _LIMIT_HARD_MAX.items():
        if type(limits[key]) is not int or not 1 <= limits[key] <= upper:
            raise ValueError("invalid transport limit " + key)
    return limits.copy()


def transport_limits_digest(limits=None):
    """Canonical SHA256 for the caller to bind separately; not codec metadata."""
    return hashlib.sha256(_canonical(validate_transport_limits(limits))).hexdigest()


def _atom(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def _dynamic(key):
    key = key.lower()
    return ("transform" in key or "matrix" in key or "pose" in key
            or key.startswith("bbox_") or key in {"position_m", "quaternion_xyzw", "rotation", "translation"})


def _digest_ok(value):
    return type(value) is str and _SHA.fullmatch(value) is not None


def _numeric_fragments(value, *, matrix):
    """Exact numeric JSON in C-encoded batches of at most 4096 nodes/rows.

    Caller has inspected the numeric shape; allow_nan=False remains authoritative.
    Element bounds are not byte bounds for unusually large individual integers.
    Wide rows alone use vector chunks; ordinary coordinate rows encode together.
    """
    yield b"["
    if matrix:
        start = 0
        emitted = False
        while start < len(value):
            if emitted:
                yield b","
            if len(value[start]) + 1 > 4096:
                yield from _numeric_fragments(value[start], matrix=False)
                start += 1
            else:
                end, weight = start, 0
                while end < len(value) and end - start < 4096:
                    row_weight = 1 + len(value[end])
                    if weight + row_weight > 4096:
                        break
                    weight += row_weight
                    end += 1
                yield _canonical(value[start:end])[1:-1]
                start = end
            emitted = True
    else:
        for start in range(0, len(value), 4096):
            if start:
                yield b","
            yield _canonical(value[start:start + 4096])[1:-1]
    yield b"]"


def _summary(value, *, catalog=None, expand=False, allow_refs=False, limit=None, limits=None):
    """Bounded canonical digest, with fast JSON encoding of reference-free blocks.

    Shape validation is separate from encoding. Memoized statistics count shared
    objects once for computation but charge every occurrence to expansion limits.
    Cached encoded blocks are bounded; large envelopes are never encoded at once.
    """
    limits = validate_transport_limits(limits)
    limit = limits["max_expanded_bytes" if expand else "max_input_bytes"] if limit is None else limit
    if type(limit) is not int or not 1 <= limit <= limits["max_expanded_bytes" if expand else "max_input_bytes"]:
        raise ValueError("invalid geometry summary byte limit")
    stats = {}
    numeric_shapes = {}
    active = set()

    def inspect(item, depth=0):
        if depth > limits["max_depth"]:
            raise ValueError("geometry codec depth cap exceeded")
        container = type(item) in (dict, list)
        identity = id(item)
        if container and identity in active:
            raise ValueError("cyclic geometry JSON")
        if container and identity in stats:
            result = stats[identity]
            if depth + result[1] > limits["max_depth"]:
                raise ValueError("geometry codec depth cap exceeded")
            return result
        # Numeric vectors/matrices are atomic canonical blocks. Validate/count
        # their scalars without serializing every three-coordinate vertex first.
        # Matrix rows are not memoized individually (millions of tiny entries).
        numeric = lambda v: type(v) in (int, float, bool) or v is None
        flat = type(item) is list and bool(item) and all(numeric(v) for v in item)
        matrix = (type(item) is list and bool(item) and not flat
                  and all(type(row) is list and all(numeric(v) for v in row) for row in item))
        if flat or matrix:
            count = 1 + len(item) if flat else 1 + len(item) + sum(len(row) for row in item)
            height = 1 if flat else 2
            if count > limits["max_nodes"]:
                raise ValueError(f"geometry codec node cap exceeded: observed_nodes={count}, "
                                 f"max_nodes={limits['max_nodes']}")
            if depth + height > limits["max_depth"]:
                raise ValueError("geometry codec depth cap exceeded")
            # allow_nan=False rejects nonfinite values in the C JSON encoder.
            try:
                byte_count = (len(_canonical(item)) if count <= 4096 else
                              sum(len(fragment) for fragment in _numeric_fragments(item, matrix=matrix)))
            except ValueError as exc:
                raise ValueError("geometry codec requires finite JSON floats") from exc
            result = (count, height, byte_count, False)
            if byte_count > 4 * 1024 * 1024:
                numeric_shapes[identity] = matrix
            if byte_count > limit and not expand:
                raise ValueError("geometry codec byte cap exceeded")
            if matrix or len(item) > 4:
                stats[identity] = result
            return result
        if container:
            active.add(identity)
            if type(item) is dict:
                if any(type(k) is not str for k in item):
                    raise ValueError("geometry codec requires string JSON keys")
                children = [inspect(v, depth + 1) for v in item.values()]
                overhead = 2 + max(0, len(item)-1) + sum(len(_atom(k))+1 for k in item)
                reference = REF_KEY in item
            else:
                children = [inspect(v, depth + 1) for v in item]
                overhead = 2 + max(0, len(item)-1)
                reference = False
            result = (1 + sum(c[0] for c in children),
                      1 + max((c[1] for c in children), default=-1),
                      overhead + sum(c[2] for c in children),
                      reference or any(c[3] for c in children))
            active.remove(identity)
            stats[identity] = result
        elif item is None or type(item) in (str, bool, int, float):
            if type(item) is float and not math.isfinite(item):
                raise ValueError("geometry codec requires finite JSON floats")
            if type(item) is str and len(item) > limit:
                raise ValueError("geometry codec byte cap exceeded")
            result = (1, 0, len(_atom(item)), False)
        else:
            raise ValueError("geometry codec requires plain JSON values")
        # Reference-bearing wire counts are provisional during expansion;
        # walk charges the exact logical replacement nodes below.
        if result[0] > limits["max_nodes"] and not (expand and result[3]):
            raise ValueError(f"geometry codec node cap exceeded: observed_nodes={result[0]}, "
                             f"max_nodes={limits['max_nodes']}")
        if result[2] > limit and not expand:
            raise ValueError("geometry codec byte cap exceeded")
        return result

    root_stats = inspect(value)
    if root_stats[3] and not allow_refs:
        raise ValueError("invalid geometry reference in plain JSON")
    digest = hashlib.sha256()
    size = nodes = cache_bytes = 0
    used = set()
    cache = {}

    def emit(fragment):
        nonlocal size
        size += len(fragment)
        if size > limit:
            raise ValueError("geometry codec byte cap exceeded")
        digest.update(fragment)

    def walk(item, depth, scoped=False, blocked=False):
        nonlocal nodes, cache_bytes
        if depth > limits["max_depth"]:
            raise ValueError("geometry codec depth cap exceeded")
        if type(item) in (dict, list):
            info = stats.get(id(item))
            if info is None:
                info = inspect(item, depth)
            count, height, byte_count, refs = info
            if depth + height > limits["max_depth"]:
                raise ValueError("geometry codec depth cap exceeded")
            if not refs and byte_count > 4 * 1024 * 1024 and id(item) in numeric_shapes:
                nodes += count
                if nodes > limits["max_nodes"]:
                    raise ValueError("geometry codec node cap exceeded")
                if size + byte_count > limit:
                    raise ValueError("geometry codec byte cap exceeded")
                for fragment in _numeric_fragments(item, matrix=numeric_shapes[id(item)]):
                    emit(fragment)
                return
            if not refs and byte_count <= 4 * 1024 * 1024:
                nodes += count
                if nodes > limits["max_nodes"]:
                    raise ValueError("geometry codec node cap exceeded")
                if size + byte_count > limit:
                    raise ValueError("geometry codec byte cap exceeded")
                raw = cache.get(id(item))
                if raw is None:
                    raw = _canonical(item)
                    if cache_bytes + len(raw) <= 8 * 1024 * 1024:
                        cache[id(item)] = raw
                        cache_bytes += len(raw)
                emit(raw)
                return
        if type(item) is dict and REF_KEY in item:
            if not allow_refs or not scoped or blocked or set(item) != {REF_KEY}:
                raise ValueError("invalid or out-of-scope geometry reference")
            ref = item[REF_KEY]
            if not _digest_ok(ref) or catalog is None or ref not in catalog:
                raise ValueError("invalid or unresolved geometry reference")
            used.add(ref)
            if expand:
                # Validate the reference before charging only its replacement.
                # The wrapper remains charged in the nonexpanding wire walk.
                if id(catalog[ref]) not in stats:
                    inspect(catalog[ref])
                walk(catalog[ref], depth, scoped, blocked)
                return
        nodes += 1
        if nodes > limits["max_nodes"]:
            raise ValueError("geometry codec node cap exceeded")
        if type(item) is dict:
            emit(b"{")
            for index, key in enumerate(sorted(item)):
                if index: emit(b",")
                emit(_atom(key)); emit(b":")
                walk(item[key], depth + 1, scoped or key in CHANNELS,
                     blocked or (scoped and _dynamic(key)))
            emit(b"}")
        elif type(item) is list:
            emit(b"[")
            for index, child in enumerate(item):
                if index: emit(b",")
                walk(child, depth + 1, scoped, blocked)
            emit(b"]")
        else:
            emit(_atom(item))

    walk(value, 0)
    return digest.hexdigest(), size, used


def _header(envelope):
    if type(envelope) is not dict:
        raise ValueError("geometry codec requires a dictionary envelope")
    if ENCODING_KEY not in envelope:
        if RESERVED.intersection(envelope):
            raise ValueError("geometry codec reserved field collision")
        return False
    if envelope[ENCODING_KEY] != ENCODING:
        raise ValueError("unknown geometry encoding")
    if not RESERVED.issubset(envelope):
        raise ValueError("incomplete compact geometry header")
    return True


def _prepare(envelope, *, limits=None):
    limits = validate_transport_limits(limits)
    compact = _header(envelope)
    if not compact:
        _summary(envelope, limits=limits)
        _summary(envelope, expand=True, limits=limits)
        return False, envelope, None
    catalog = envelope[CATALOG_KEY]
    seal = envelope[SEAL_KEY]
    if type(catalog) is not dict or len(catalog) > limits["max_catalog_entries"]:
        raise ValueError("invalid geometry catalog or entry cap exceeded")
    if (type(seal) is not dict or set(seal) != {"expanded_sha256", "expanded_bytes"}
            or not _digest_ok(seal["expanded_sha256"])
            or type(seal["expanded_bytes"]) is not int or seal["expanded_bytes"] < 0
            or seal["expanded_bytes"] > limits["max_expanded_bytes"]):
        raise ValueError("invalid expanded geometry seal or byte cap exceeded")
    # Verify entries independently; neither recursive references nor pose/transform data
    # belong in the immutable catalog. Hashes use precisely canonical JSON bytes.
    for key, value in catalog.items():
        if not _digest_ok(key) or type(value) not in (dict, list):
            raise ValueError("invalid geometry catalog entry")
        digest, _, _ = _summary(value, limits=limits)
        if digest != key:
            raise ValueError("geometry catalog digest differs")
        if not _immutable(value):
            raise ValueError("dynamic geometry cannot be interned")
    body = {k: v for k, v in envelope.items() if k not in RESERVED}
    # Count complete wire bytes, including the catalog, while checking reference
    # placement separately (catalog entries themselves are never scoped references).
    # One wire walk checks both complete byte size and reference scope. Adding
    # headers does not change the geometry scope of the original body fields.
    _summary(envelope, catalog=catalog, allow_refs=True, limits=limits)
    digest, size, used = _summary(body, catalog=catalog, expand=True,
                                 allow_refs=True, limits=limits)
    if used != set(catalog):
        raise ValueError("unreferenced geometry catalog entry")
    if size != seal["expanded_bytes"] or digest != seal["expanded_sha256"]:
        raise ValueError("expanded geometry seal differs")
    return True, body, catalog


def _numeric_array(value):
    """Reference-free numeric vectors/matrices, only after full JSON validation.

    No tuples, mappings, strings or nested records qualify. This predicate does
    not replace finite-number, depth, node, digest or expanded-byte validation.
    """
    if type(value) is not list:
        return False
    scalar_types = (int, float, bool, type(None))
    if all(type(v) in scalar_types for v in value):
        return True
    return all(type(row) is list and all(type(v) in scalar_types for v in row)
               for row in value)


def _immutable(value):
    if _numeric_array(value):
        return True
    if type(value) is dict:
        return all(not _dynamic(k) and k != REF_KEY and _immutable(v) for k, v in value.items())
    if type(value) is list:
        return all(_immutable(v) for v in value)
    return True


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def compress_geometry(envelope, *, limits=None):
    """Return a detached opt-in compact envelope; already compact input is verified.

    Exact repeated list/dict subtrees only, largest eligible parent first. No
    coordinates are derived, rounded or reordered. No catalog entry is itself
    encoded. Unique/small geometry stays inline; compression is not a budget gate.
    """
    limits = validate_transport_limits(limits)
    if _header(envelope):
        _prepare(envelope, limits=limits)
        return deepcopy(envelope)
    body = envelope
    # A single validated raw summary supplies both the source seal and caps.
    digest, size, _ = _summary(body, limits=limits)
    candidates = {}
    immutable_cache = {}
    fingerprints = {}

    def immutable(value):
        if type(value) not in (dict, list):
            return True
        if _numeric_array(value):
            return True
        identity = id(value)
        if identity not in immutable_cache:
            if type(value) is dict:
                immutable_cache[identity] = all(not _dynamic(k) and k != REF_KEY and immutable(v)
                                                for k, v in value.items())
            else:
                immutable_cache[identity] = all(immutable(v) for v in value)
        return immutable_cache[identity]

    def fingerprint(value):
        # Small coordinate vectors cannot save space, and millions of per-vector
        # memo entries would cost more memory than the input numeric arrays.
        if (type(value) is list and len(value) <= 4
                and all(type(v) in (int, float, bool) or v is None for v in value)):
            return None
        identity = id(value)
        if identity not in fingerprints:
            raw = _canonical(value)
            fingerprints[identity] = ((hashlib.sha256(raw).hexdigest(), len(raw))
                                      if len(raw) >= MIN_SUBTREE_BYTES else None)
        return fingerprints[identity]

    def gather(value, scoped=False, blocked=False):
        if blocked or type(value) not in (dict, list):
            return
        if scoped and immutable(value):
            signature = fingerprint(value)
            if signature is not None:
                key, length = signature
                entry = candidates.setdefault(key, [value, length, 0])
                if entry[1] != length:
                    raise ValueError("geometry digest collision")
                entry[2] += 1
        if type(value) is dict:
            for key, child in value.items():
                gather(child, scoped or key in CHANNELS, scoped and _dynamic(key))
        else:
            if all(type(v) not in (dict, list) for v in value):
                return
            if all(type(row) is list and all(type(v) not in (dict, list) for v in row)
                   for row in value):
                return
            for child in value:
                gather(child, scoped)

    gather(body)
    selected = {}

    def encode(value, scoped=False, blocked=False):
        if not blocked and scoped and type(value) in (dict, list) and immutable(value):
            signature = fingerprint(value)
            if signature is not None:
                key, _ = signature
                if key in candidates and candidates[key][2] >= 2:
                    selected[key] = selected.get(key, 0) + 1
                    return {REF_KEY: key}
        if type(value) is dict:
            return {k: encode(v, scoped or k in CHANNELS, blocked or (scoped and _dynamic(k)))
                    for k, v in value.items()}
        if type(value) is list:
            # Reference selection still wins. Borrow validated numeric arrays only
            # inside this call; the final prune detaches every output occurrence.
            if _numeric_array(value):
                return value
            return [encode(v, scoped, blocked) for v in value]
        return value

    encoded = encode(body)
    # An ancestor reference can hide a child's second occurrence. Only keep
    # references whose actual use saves bytes after the catalog-key overhead.
    keep = {k for k, n in selected.items()
            if n * (candidates[k][1] - len(_canonical({REF_KEY: k}))) > candidates[k][1] + len(_atom(k)) + 2}

    def prune(value):
        if type(value) is dict:
            if REF_KEY in value:
                return {REF_KEY: value[REF_KEY]} if value[REF_KEY] in keep else prune(candidates[value[REF_KEY]][0])
            return {k: prune(v) for k, v in value.items()}
        if type(value) is list:
            # Combine pruning with per-position detachment, without deepcopy's
            # identity memo: shared caller arrays/rows must not alias in output.
            if _numeric_array(value):
                return [row.copy() for row in value] if value and type(value[0]) is list else value.copy()
            return [prune(v) for v in value]
        return value

    result = prune(encoded)
    result[ENCODING_KEY] = ENCODING
    result[CATALOG_KEY] = {k: prune(candidates[k][0]) for k in sorted(keep)}
    result[SEAL_KEY] = {"expanded_sha256": digest, "expanded_bytes": size}
    _prepare(result, limits=limits)
    return result


def expand_geometry(envelope, *, limits=None):
    """Verify integrity/caps, then return an exact detached legacy dictionary.

    Every reference occurrence gets its own copy; modifying one expanded row
    cannot mutate another row or the catalog. Legacy input is detached unchanged.
    """
    compact, body, catalog = _prepare(envelope, limits=limits)
    if not compact:
        return deepcopy(body)

    def expand(value):
        if type(value) is dict:
            if REF_KEY in value:
                return deepcopy(catalog[value[REF_KEY]])
            return {k: expand(v) for k, v in value.items()}
        if type(value) is list:
            return [expand(v) for v in value]
        return value

    return expand(body)


def is_compact_geometry(envelope, *, limits=None):
    """Return whether encoding is opted in, validating integrity in either case.

    Unknown/malformed encodings raise ValueError rather than falling back to
    legacy. This performs a bounded streaming verification, not an expansion copy.
    """
    return _prepare(envelope, limits=limits)[0]


def validate_geometry_encoding(envelope, *, limits=None):
    """Validate without allocating expanded geometry; return None.

    Checks plain JSON, wire/depth/node caps, digest catalog, reference scope,
    expanded canonical SHA256 and exact expanded byte count by streaming. Uses
    the explicit transport policy (1 GiB expanded default), not admission policy.
    Does not mutate input, create a logical copy, or certify measurement sources.
    """
    _prepare(envelope, limits=limits)


def logical_geometry_view(envelope, *, limits=None):
    """Return a validated detached legacy view, excluding codec header/catalog."""
    return expand_geometry(envelope, limits=limits)


def consume_geometry(envelope, *, limits=None):
    """Decode an ephemeral trusted-worker dictionary IN PLACE; return that object.

    This is deliberately NOT a detached public view. The caller must own the
    entire tree exclusively (normally freshly parsed JSON in the isolated worker).
    Full integrity, reference scope and expansion caps are validated before any
    mutation. Inline objects are reused; each catalog reference gets a distinct
    deep copy, never a shared mutable catalog object. Legacy input is validated
    and returned untouched. Original source artifacts must never be passed here.

    Validation errors leave input untouched. Allocation/runtime failures during
    decoding are not transactional: the worker must discard its ephemeral input
    and fail, never retry or evaluate a partially decoded tree.
    """
    compact, _, catalog = _prepare(envelope, limits=limits)
    if not compact:
        return envelope

    def decode(value):
        # Full _prepare has already checked every value and reference. Numeric
        # arrays cannot contain references; keep their identity and bypass the
        # recursive per-coordinate decoder. Catalog references still copy below.
        if _numeric_array(value):
            return value
        if type(value) is dict:
            if REF_KEY in value:
                return deepcopy(catalog[value[REF_KEY]])
            for key in value:
                value[key] = decode(value[key])
        elif type(value) is list:
            for index in range(len(value)):
                value[index] = decode(value[index])
        return value

    # Do not decode the catalog itself; it remains an unmodified source until
    # all occurrences are copied. Removing metadata only follows complete decode.
    for key in envelope:
        if key not in RESERVED:
            envelope[key] = decode(envelope[key])
    for key in RESERVED:
        del envelope[key]
    return envelope

# Current binary measurement format. Independent of the JSON subtree codec above;
# these APIs never accept or expand that transport format.
BINARY_GEOMETRY_SCHEMA = "binary-geometry-catalog/2"
ANALYTIC_PLANE_SCHEMA = "analytic-plane/1"
# Fixed conservative numeric working-data charges; not a process RSS cap.
_ANALYTIC_PLANE_STATIC_BYTES = 160
_ANALYTIC_PLANE_WORLD_BYTES = 1024
BINARY_GEOMETRY_SOURCES = frozenset({"cooked_geometry", "source_geometry", "backend_source_geometry"})
BINARY_GEOMETRY_MEDIA = "application/x-npy"
BINARY_GEOMETRY_LIMITS = {
    "max_wire_bytes": 16 * 1024 ** 2, "max_artifact_bytes": 1024 ** 3,
    "max_expanded_bytes": 256 * 1024 ** 2, "max_nodes": 1_000_000,
    "max_depth": 32, "max_catalog_entries": 100_000,
}


class BinaryGeometryError(ValueError):
    """Machine-readable resource/integrity failure, never a physical verdict."""

    def __init__(self, reason, *, stage, entry=None, sample=None, **observations):
        self.diagnostics = {
            "reason_code": reason, "processing_stage": stage,
            "geometry_source": (entry or {}).get("geometry_source"),
            "geometry_id": (entry or {}).get("geometry_id"),
            "control_step": (sample or {}).get("control_step"),
            "substep": (sample or {}).get("substep_index"), **observations,
        }
        for field in ("expanded_bytes", "wire_bytes", "artifact_bytes"):
            if field in observations:
                self.diagnostics.update(observed_bytes=observations[field],
                                        max_bytes=observations["max_" + field])
        if "nodes" in observations:
            self.diagnostics.update(observed_nodes=observations["nodes"])
        super().__init__(json.dumps(self.diagnostics, sort_keys=True))


# Trusted runtime policy. Episode snapshots describe this policy but never select it.
from contextlib import contextmanager
from contextvars import ContextVar

BINARY_GEOMETRY_POLICY_SCHEMA = "binary-geometry-policy/1"
BINARY_GEOMETRY_POLICY_KEY = "binarygeometrylimits_sha256"
_BINARY_GEOMETRY_POLICY = ContextVar("binary_geometry_policy", default=None)


def _validate_binary_limits(limits, *, complete=False):
    if type(limits) is not dict or set(limits) - set(BINARY_GEOMETRY_LIMITS):
        raise ValueError("unknown binary geometry budget")
    if complete and set(limits) != set(BINARY_GEOMETRY_LIMITS):
        raise ValueError("complete binary geometry policy limits required")
    result = {**BINARY_GEOMETRY_LIMITS, **limits}
    if any(type(v) is not int or v <= 0 for v in result.values()):
        raise ValueError("positive integer binary geometry budgets required")
    return result


def current_binary_geometry_limits():
    """Return detached effective trusted limits; never inspect input metadata."""
    value = _BINARY_GEOMETRY_POLICY.get()
    return _validate_binary_limits(BINARY_GEOMETRY_LIMITS if value is None else value, complete=True)


@contextmanager
def binary_geometry_scope(limits=None):
    """Set an explicit host-owned policy and restore it even on failure."""
    value = _validate_binary_limits(BINARY_GEOMETRY_LIMITS if limits is None else limits, complete=True)
    token = _BINARY_GEOMETRY_POLICY.set(value)
    try:
        yield
    finally:
        _BINARY_GEOMETRY_POLICY.reset(token)


def read_binary_geometry_policy(path):
    from pathlib import Path
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate binary geometry policy key")
            result[key] = value
        return result
    value = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    if (type(value) is not dict or set(value) != {"schema", "limits"}
            or value["schema"] != BINARY_GEOMETRY_POLICY_SCHEMA):
        raise ValueError("explicit binary-geometry-policy/1 required")
    return _validate_binary_limits(value["limits"], complete=True)


def binary_geometry_binding():
    return {BINARY_GEOMETRY_POLICY_KEY: _binary_json_digest(current_binary_geometry_limits())}


def require_binary_geometry_binding(source):
    if type(source) is not dict or source.get(BINARY_GEOMETRY_POLICY_KEY) != binary_geometry_binding()[BINARY_GEOMETRY_POLICY_KEY]:
        raise ValueError("binary geometry policy binding missing or mismatched")
    return current_binary_geometry_limits()


def _binary_limits(limits):
    # Explicit low-level overrides are host API arguments, not document fields.
    if limits is None:
        return current_binary_geometry_limits()
    if type(limits) is not dict or set(limits) - set(BINARY_GEOMETRY_LIMITS):
        raise ValueError("unknown binary geometry budget")
    return _validate_binary_limits({**current_binary_geometry_limits(), **limits}, complete=True)


def _binary_cap(observed, maximum, name, stage, entry=None, sample=None):
    if observed > maximum:
        raise BinaryGeometryError("GEOMETRY_BUDGET_EXCEEDED", stage=stage, entry=entry,
                                  sample=sample, **{name: observed, "max_" + name: maximum})


def _binary_json_digest(value):
    digest = hashlib.sha256()
    for token in json.JSONEncoder(sort_keys=True, separators=(",", ":"),
                                  ensure_ascii=False, allow_nan=False).iterencode(value):
        digest.update(token.encode("utf-8"))
    return digest.hexdigest()


def _binary_structure(value, limits):
    """Charge every serialized node once, including repeated dynamic matrices.

    This is a whole-envelope complexity budget, not a per-sample allowance.
    Source/clock context is diagnostic only: it must never reset the counter or
    exempt identical transforms, which still occupy distinct wire records.
    """
    nodes = wire = 0
    catalog = value.get("catalog", {}) if type(value) is dict else {}
    entries = catalog.get("entries", {}) if type(catalog) is dict else {}
    entries = entries if type(entries) is dict else {}
    def visit(item, depth, entry=None, sample=None):
        nonlocal nodes
        if type(item) is dict:
            if "control_step" in item and "substep_index" in item:
                sample = item
            if "geometry_id" in item:
                candidate = entries.get(item["geometry_id"]) if type(item["geometry_id"]) is str else None
                entry = candidate if type(candidate) is dict else item
        nodes += 1
        _binary_cap(nodes, limits["max_nodes"], "nodes", "descriptor_validation", entry, sample)
        _binary_cap(depth, limits["max_depth"], "depth", "descriptor_validation", entry, sample)
        if type(item) is dict:
            if any(type(k) is not str for k in item):
                raise ValueError("string descriptor keys required")
            for child in item.values(): visit(child, depth + 1, entry, sample)
        elif type(item) is list:
            for child in item: visit(child, depth + 1, entry, sample)
        elif type(item) not in (str, int, float, bool, type(None)):
            raise ValueError("plain JSON descriptors required")
    visit(value, 0)
    for token in json.JSONEncoder(sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).iterencode(value):
        wire += len(token.encode("utf-8"))
        _binary_cap(wire, limits["max_wire_bytes"], "wire_bytes", "descriptor_validation")
    return nodes, wire


def _binary_affine(value):
    import numpy as np
    matrix = np.asarray(value, dtype=np.float64)
    if (matrix.shape != (4, 4) or not np.isfinite(matrix).all()
            or not np.array_equal(matrix[3], [0, 0, 0, 1])):
        raise ValueError("finite complete 4x4 affine with homogeneous last row required")
    # Singular/reflected/sheared transforms are not silently normalized.
    return matrix


def _binary_plane(value):
    """Exact oriented surface n dot x = offset; no finite proxy or halfspace claim."""
    import numpy as np
    if (type(value) is not dict or set(value) !=
            {"schema", "normal_local", "offset_local_m", "extent"}
            or value["schema"] != ANALYTIC_PLANE_SCHEMA or value["extent"] != "unbounded"):
        raise ValueError("exact analytic unbounded plane required")
    normal, offset = value["normal_local"], value["offset_local_m"]
    if (type(normal) is not list or len(normal) != 3
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in normal)
            or type(offset) not in (int, float) or not math.isfinite(offset)):
        raise ValueError("finite analytic plane coefficients required")
    if not math.isclose(float(np.linalg.norm(normal)), 1.0, rel_tol=0, abs_tol=1e-12):
        raise ValueError("unit analytic plane normal required; no silent normalization")
    return np.asarray([*normal, -offset], dtype=np.float64)


def _binary_entry(entry):
    import numpy as np
    keys = {"geometry_id", "geometry_source", "source_identity", "shape_type",
            "local_transform", "arrays", "geometry_hash"}
    plane_keys = (keys - {"arrays"}) | {"analytic"}
    if type(entry) is not dict or set(entry) not in (keys, plane_keys):
        raise ValueError("exact current binary geometry entry required")
    if entry["geometry_source"] not in BINARY_GEOMETRY_SOURCES:
        raise ValueError("distinct supported geometry source required")
    if type(entry["source_identity"]) is not dict or not entry["source_identity"]:
        raise ValueError("explicit source identity required")
    if type(entry["shape_type"]) is not str or not entry["shape_type"]:
        raise ValueError("explicit shape type required")
    _binary_affine(entry["local_transform"])
    body = {k: v for k, v in entry.items() if k not in ("geometry_id", "geometry_hash")}
    digest = _binary_json_digest(body)
    if entry["geometry_id"] != digest or entry["geometry_hash"] != digest:
        raise ValueError("geometry identity/hash differs")
    if "analytic" in entry:
        coefficients = _binary_plane(entry["analytic"])
        try:
            transformed = np.linalg.solve(_binary_affine(entry["local_transform"]).T,
                                          coefficients)
        except np.linalg.LinAlgError as exc:
            raise ValueError("singular analytic plane affine") from exc
        if not np.isfinite(transformed).all():
            raise ValueError("nonfinite analytic plane affine result")
        return {}
    arrays = entry["arrays"]
    if type(arrays) is not dict or "vertices_local" not in arrays:
        raise ValueError("local vertices required")
    if set(arrays) not in ({"vertices_local"}, {"vertices_local", "triangle_indices"},
                           {"vertices_local", "face_vertex_counts", "face_vertex_indices"}):
        raise ValueError("explicit unmodified topology representation required")
    for name, descriptor in arrays.items():
        if type(descriptor) is not dict or set(descriptor) != {"ref", "dtype", "shape", "nbytes", "file_bytes"}:
            raise ValueError("exact binary array descriptor required")
        ref = descriptor["ref"]
        if (type(ref) is not dict or set(ref) != {"kind", "sha256", "media_type"}
                or ref["kind"] != "measurement.geometry-array" or ref["media_type"] != BINARY_GEOMETRY_MEDIA
                or not _digest_ok(ref["sha256"])):
            raise ValueError("binary array reference invalid")
        dtype = np.dtype(descriptor["dtype"])
        shape = descriptor["shape"]
        if (dtype.hasobject or dtype.kind not in ("f", "i", "u") or dtype.str != descriptor["dtype"]
                or type(shape) is not list or any(type(n) is not int or n < 0 for n in shape)):
            raise ValueError("numeric dtype and finite shape required")
        if name == "vertices_local":
            if len(shape) != 2 or shape[1] != 3 or shape[0] == 0:
                raise ValueError("nonempty Nx3 vertices required")
        elif dtype.kind not in ("i", "u") or len(shape) != 1:
            raise ValueError("topology requires original one-dimensional integer array")
        if (type(descriptor["nbytes"]) is not int or descriptor["nbytes"] != math.prod(shape) * dtype.itemsize
                or type(descriptor["file_bytes"]) is not int or descriptor["file_bytes"] <= descriptor["nbytes"]):
            raise ValueError("binary array byte count differs")
    return arrays


def publish_binary_geometry(store, *, geometry_source, source_identity, shape_type,
                            vertices_local=None, local_transform, topology=None, limits=None,
                            analytic=None):
    """Publish one immutable static entry; no world coordinates or old fallback.

    Exactly one of vertices_local or analytic is required. Analytic uses the
    exact analytic-plane/1 coefficients; topology is forbidden, no files, vertices
    or finite AABB are manufactured. Catalog /1 and JSON geometry are not accepted.
    Caller supplies already source-captured arrays. Scale must be represented
    exactly once (in local vertices OR affine). Returns an entry keyed by its ID
    when inserted into a catalog. Original topology is never triangulated.
    """
    import numpy as np
    import tempfile
    from pathlib import Path
    limits = _binary_limits(limits)
    if geometry_source not in BINARY_GEOMETRY_SOURCES:
        raise ValueError("distinct supported geometry source required")
    if analytic is not None:
        if vertices_local is not None or topology is not None:
            raise ValueError("analytic plane and vertex/topology arrays are mutually exclusive")
        entry = {"geometry_source": geometry_source, "source_identity": source_identity,
                 "shape_type": shape_type, "local_transform": _binary_affine(local_transform).tolist(),
                 "analytic": analytic}
        digest = _binary_json_digest(entry)
        entry.update(geometry_id=digest, geometry_hash=digest)
        _binary_structure(entry, limits)
        _binary_entry(entry)
        _binary_cap(_ANALYTIC_PLANE_STATIC_BYTES, limits["max_expanded_bytes"],
                    "expanded_bytes", "publish_preflight", entry)
        _binary_cap(1, limits["max_catalog_entries"], "catalog_entries", "publish_preflight", entry)
        return json.loads(json.dumps(entry, allow_nan=False))
    if vertices_local is None:
        raise ValueError("local vertices or analytic plane required")
    arrays = {"vertices_local": np.asarray(vertices_local), **(topology or {})}
    # Validate metadata before publishing any artifacts.
    descriptors = {}
    for name, array in arrays.items():
        if not isinstance(array, np.ndarray) or array.dtype.hasobject or array.dtype.kind not in ("f", "i", "u"):
            raise ValueError("numeric numpy arrays required")
        descriptors[name] = {"ref": {"kind": "measurement.geometry-array", "sha256": "0" * 64,
                                   "media_type": BINARY_GEOMETRY_MEDIA},
                             "dtype": array.dtype.str, "shape": list(array.shape),
                             "nbytes": array.nbytes, "file_bytes": array.nbytes + 1}
    entry = {"geometry_source": geometry_source, "source_identity": source_identity,
             "shape_type": shape_type, "local_transform": _binary_affine(local_transform).tolist(),
             "arrays": descriptors}
    digest = _binary_json_digest(entry)
    entry.update(geometry_id=digest, geometry_hash=digest)
    _binary_structure(entry, limits)
    _binary_entry(entry)
    _binary_cap(sum(a.nbytes for a in arrays.values()), limits["max_expanded_bytes"],
                "expanded_bytes", "publish_preflight", entry)
    _binary_topology(arrays)
    total = 0
    with tempfile.TemporaryDirectory(prefix="datafarm-geometry-") as directory:
        for name, array in arrays.items():
            path = Path(directory) / (name + ".npy")
            np.save(path, array, allow_pickle=False)
            total += path.stat().st_size
            _binary_cap(total, limits["max_artifact_bytes"], "artifact_bytes", "publish", entry)
            ref = store.put_file("measurement.geometry-array", path, media_type=BINARY_GEOMETRY_MEDIA)
            descriptors[name].update(ref=ref.to_dict(), file_bytes=path.stat().st_size)
    body = {k: v for k, v in entry.items() if k not in ("geometry_id", "geometry_hash")}
    digest = _binary_json_digest(body)
    entry.update(geometry_id=digest, geometry_hash=digest)
    # Detach only the small descriptor; no array tree is constructed.
    return json.loads(json.dumps(entry, allow_nan=False))


def publish_analytic_plane(store, *, geometry_source, source_identity, local_transform,
                           normal_local=(0.0, 0.0, 1.0), offset_local_m=0.0,
                           shape_type="plane", limits=None):
    """Native plane convenience entry; same strict current publisher, no migration."""
    return publish_binary_geometry(store, geometry_source=geometry_source,
        source_identity=source_identity, shape_type=shape_type, local_transform=local_transform,
        analytic={"schema": ANALYTIC_PLANE_SCHEMA, "normal_local": list(normal_local),
                  "offset_local_m": offset_local_m, "extent": "unbounded"}, limits=limits)


def _binary_topology(arrays):
    import numpy as np
    vertices = arrays["vertices_local"]
    if not np.isfinite(vertices).all():
        raise ValueError("nonfinite local vertices")
    for key in ("triangle_indices", "face_vertex_indices"):
        if key in arrays and arrays[key].size and (arrays[key].min() < 0 or arrays[key].max() >= len(vertices)):
            raise ValueError("topology index outside vertices")
    if "triangle_indices" in arrays and arrays["triangle_indices"].size % 3:
        raise ValueError("triangle index count differs")
    if "face_vertex_counts" in arrays:
        counts = arrays["face_vertex_counts"]
        if (np.any(counts < 3) or sum(int(v) for v in counts) != arrays["face_vertex_indices"].size):
            raise ValueError("polygon topology count differs")


def _read_binary_array(store, descriptor, limits, entry, sample=None):
    """Require hash-bound private file snapshot; never retain full raw bytes."""
    import numpy as np
    from datafarm.kernel.artifacts import ArtifactRef
    _binary_cap(descriptor["nbytes"], limits["max_expanded_bytes"], "expanded_bytes", "array_read", entry, sample)
    with store.open_verified_file(ArtifactRef.from_dict(descriptor["ref"]),
                                  max_bytes=descriptor["file_bytes"]) as handle:
        handle.seek(0, 2)
        if handle.tell() != descriptor["file_bytes"]:
            raise ValueError("binary file size differs")
        handle.seek(0)
        version = np.lib.format.read_magic(handle)
        if version == (1, 0):
            shape, _, dtype = np.lib.format.read_array_header_1_0(handle)
        elif version == (2, 0):
            shape, _, dtype = np.lib.format.read_array_header_2_0(handle)
        else:
            raise ValueError("unsupported NPY header")
        if list(shape) != descriptor["shape"] or dtype.str != descriptor["dtype"] or dtype.hasobject:
            raise ValueError("binary header dtype/shape differs")
        if handle.tell() + descriptor["nbytes"] != descriptor["file_bytes"]:
            raise ValueError("binary payload length differs")
        handle.seek(0)
        return np.load(handle, allow_pickle=False)


def _binary_catalog_metadata(catalog, transforms, *, action_count, substeps, control_dt_s, limits,
                             coverage="complete", unavailable_reason=None):
    if type(catalog) is not dict or set(catalog) != {"schema", "entries"} or catalog["schema"] != BINARY_GEOMETRY_SCHEMA:
        raise ValueError("current binary geometry catalog required")
    entries = catalog["entries"]
    if type(entries) is not dict or not entries:
        raise ValueError("nonempty geometry catalog entries required")
    _binary_cap(len(entries), limits["max_catalog_entries"], "catalog_entries", "catalog_validation")
    _binary_structure({"catalog": catalog, "transforms": transforms}, limits)
    total = 0
    for key, entry in entries.items():
        arrays = _binary_entry(entry)
        if key != entry["geometry_id"]:
            raise ValueError("catalog key/geometry identity differs")
        total += sum(d["file_bytes"] for d in arrays.values())
        _binary_cap(total, limits["max_artifact_bytes"], "artifact_bytes", "catalog_validation", entry)
    if (type(action_count) is not int or action_count < 0 or type(substeps) is not int or substeps <= 0
            or type(control_dt_s) not in (int, float) or not math.isfinite(control_dt_s) or control_dt_s <= 0):
        raise ValueError("explicit finite dynamic clock required")
    if coverage not in ("complete", "partial"):
        raise ValueError("explicit complete/partial geometry coverage required")
    if coverage == "partial" and (type(unavailable_reason) is not str or not unavailable_reason.strip()):
        raise ValueError("partial geometry requires unavailable_reason")
    if coverage == "complete" and unavailable_reason is not None:
        raise ValueError("complete geometry cannot carry unavailable_reason")
    if (type(transforms) is not list or len(transforms) > action_count * substeps
            or coverage == "complete" and len(transforms) != action_count * substeps):
        raise ValueError("complete dynamic substep coverage required")
    active_identity = {gid: _binary_json_digest({"source": e["geometry_source"],
                                                   "identity": e["source_identity"]})
                       for gid, e in entries.items()}
    identities = set(active_identity.values())
    previous = -1
    for index, sample in enumerate(transforms):
        if type(sample) is not dict or set(sample) != {"control_step", "substep_index", "time_s", "shapes"}:
            raise ValueError("exact dynamic sample required")
        step, sub = sample["control_step"], sample["substep_index"]
        if (type(step) is not int or type(sub) is not int or not 0 <= step < action_count
                or not 0 <= sub < substeps):
            raise ValueError("dynamic geometry clock outside range")
        absolute = step * substeps + sub
        if absolute <= previous or coverage == "complete" and absolute != index:
            raise ValueError("dynamic geometry clock differs")
        previous = absolute
        if (type(sample["control_step"]) is not int or type(sample["substep_index"]) is not int
                or sample["control_step"] != step or sample["substep_index"] != sub
                or type(sample["time_s"]) not in (int, float) or not math.isfinite(sample["time_s"])
                or abs(sample["time_s"] - (step + (sub + 1) / substeps) * control_dt_s) > 1e-10):
            raise ValueError("dynamic geometry clock differs")
        shapes = sample["shapes"]
        # Catalog retains immutable historical revisions. Each dynamic sample
        # must select exactly one current revision for every source identity,
        # not repeat all obsolete revisions at every solver substep.
        if (type(shapes) is not list or len(shapes) > len(identities)
                or coverage == "complete" and len(shapes) != len(identities)):
            raise ValueError("complete per-substep geometry mapping required")
        seen = set()
        seen_identities = set()
        for shape in shapes:
            if type(shape) is not dict or set(shape) != {"geometry_id", "body_pose", "shape_transform", "source_mapping"}:
                raise ValueError("exact dynamic shape required")
            gid = shape["geometry_id"]
            if gid not in entries or gid in seen:
                raise ValueError("unresolved/duplicate dynamic geometry")
            seen.add(gid)
            identity = active_identity[gid]
            if identity in seen_identities:
                raise ValueError("duplicate active source geometry revision")
            seen_identities.add(identity)
            _binary_affine(shape["body_pose"])
            _binary_affine(shape["shape_transform"])
            if shape["source_mapping"] != entries[gid]["source_identity"]:
                raise ValueError("dynamic source mapping differs")
    return total


def validate_binary_geometry_metadata(catalog, transforms, *, action_count, substeps,
                                      control_dt_s, limits=None, coverage="complete",
                                      unavailable_reason=None):
    """Validate descriptors, source hashes and clocks WITHOUT reading binary files.

    This receipt proves metadata consistency only, not artifact existence, pixel
    content, array finiteness/topology, or physical correctness. Use the store
    validator at binding for actual file verification. Explicit partial records
    remain partial even if the supplied subset itself is internally consistent.
    """
    total = _binary_catalog_metadata(catalog, transforms, action_count=action_count,
        substeps=substeps, control_dt_s=control_dt_s, limits=_binary_limits(limits),
        coverage=coverage, unavailable_reason=unavailable_reason)
    return {"schema": BINARY_GEOMETRY_SCHEMA, "catalog_entries": len(catalog["entries"]),
            "artifact_bytes": total, "dynamic_samples": len(transforms),
            "coverage": coverage, "unavailable_reason": unavailable_reason,
            "binary_verified": False, "world_expanded": False}


def validate_binary_geometry_catalog(store, catalog, transforms, *, action_count, substeps,
                                     control_dt_s, limits=None, coverage="complete",
                                     unavailable_reason=None):
    """Verify all static files and clocks, one geometry at a time, never world-expand."""
    limits = _binary_limits(limits)
    receipt = validate_binary_geometry_metadata(catalog, transforms, action_count=action_count,
        substeps=substeps, control_dt_s=control_dt_s, limits=limits, coverage=coverage,
        unavailable_reason=unavailable_reason)
    for entry in catalog["entries"].values():
        descriptors = _binary_entry(entry)
        expanded = (_ANALYTIC_PLANE_STATIC_BYTES if "analytic" in entry else
                    sum(d["nbytes"] for d in descriptors.values()))
        _binary_cap(expanded, limits["max_expanded_bytes"], "expanded_bytes", "static_validation", entry)
        arrays = {name: _read_binary_array(store, d, limits, entry) for name, d in descriptors.items()}
        if "analytic" not in entry:
            _binary_topology(arrays)
        del arrays
    return {**receipt, "binary_verified": True}


def resolve_binary_geometry_world(store, catalog, transforms, geometry_id, *, control_step,
                                  substep_index, action_count, substeps, control_dt_s, limits=None):
    """Read only requested geometry; output ndarray, no Python vertex-list copy.

    V_world = body_pose @ shape_transform @ catalog.local_transform @ V_local.
    shape_transform is the explicitly recorded dynamic residual (identity if
    none); do not repeat a static shape transform already in local_transform.
    Complete metadata/clocks are checked; unrelated binary files are NOT read.
    """
    import numpy as np
    limits = _binary_limits(limits)
    _binary_catalog_metadata(catalog, transforms, action_count=action_count, substeps=substeps,
                             control_dt_s=control_dt_s, limits=limits)
    if (type(control_step) is not int or type(substep_index) is not int
            or not 0 <= control_step < action_count or not 0 <= substep_index < substeps):
        raise ValueError("requested dynamic sample outside clock")
    if geometry_id not in catalog["entries"]:
        raise ValueError("requested geometry is not in current catalog")
    entry = catalog["entries"][geometry_id]
    sample = transforms[control_step * substeps + substep_index]
    shape = next((s for s in sample["shapes"] if s["geometry_id"] == geometry_id), None)
    if shape is None:
        raise BinaryGeometryError("GEOMETRY_REVISION_NOT_ACTIVE", stage="world_resolution",
                                  entry=entry, sample=sample)
    if "analytic" in entry:
        raise BinaryGeometryError("ANALYTIC_GEOMETRY_HAS_NO_VERTICES", stage="world_resolution",
                                  entry=entry, sample=sample)
    descriptor = entry["arrays"]["vertices_local"]
    count = descriptor["shape"][0]
    # Local input + float64 output + one float64 arithmetic temporary.
    expanded = sum(d["nbytes"] for d in entry["arrays"].values()) + count * 3 * 8 * 2
    _binary_cap(expanded, limits["max_expanded_bytes"], "expanded_bytes", "world_resolution", entry, sample)
    _binary_cap(count * 4 + 1, limits["max_nodes"], "nodes", "world_resolution", entry, sample)
    arrays = {name: _read_binary_array(store, d, limits, entry, sample)
              for name, d in entry["arrays"].items()}
    _binary_topology(arrays)
    vertices = arrays["vertices_local"]
    matrix = _binary_affine(shape["body_pose"]) @ _binary_affine(shape["shape_transform"]) @ _binary_affine(entry["local_transform"])
    world = vertices @ matrix[:3, :3].T
    world += matrix[:3, 3]
    if not np.isfinite(world).all():
        raise ValueError("nonfinite world vertices")
    return {"geometry_id": geometry_id, "geometry_source": entry["geometry_source"],
            "control_step": control_step, "substep_index": substep_index, "time_s": sample["time_s"],
            "vertices_world_m": world, "expanded_bytes": expanded}


def resolve_binary_geometry_plane_world(store, catalog, transforms, geometry_id, *, control_step,
                                        substep_index, action_count, substeps, control_dt_s, limits=None):
    """Resolve oriented infinite plane n_world dot x = offset_world_m.

    Uses full affine inverse-transpose, retains reflection/shear, and normalizes
    coefficients together. Does not read artifacts or invent vertices/AABB. Store
    is retained for symmetry with the mesh resolver; unrelated files are not read.
    This is an analytic surface, NOT proof of collision halfspace/support semantics.
    """
    import numpy as np
    limits = _binary_limits(limits)
    _binary_catalog_metadata(catalog, transforms, action_count=action_count, substeps=substeps,
                             control_dt_s=control_dt_s, limits=limits)
    if (type(control_step) is not int or type(substep_index) is not int
            or not 0 <= control_step < action_count or not 0 <= substep_index < substeps):
        raise ValueError("requested dynamic sample outside clock")
    if geometry_id not in catalog["entries"]:
        raise ValueError("requested geometry is not in current catalog")
    entry = catalog["entries"][geometry_id]
    sample = transforms[control_step * substeps + substep_index]
    shape = next((s for s in sample["shapes"] if s["geometry_id"] == geometry_id), None)
    if shape is None:
        raise BinaryGeometryError("GEOMETRY_REVISION_NOT_ACTIVE", stage="plane_world_resolution",
                                  entry=entry, sample=sample)
    if "analytic" not in entry:
        raise BinaryGeometryError("GEOMETRY_IS_NOT_ANALYTIC_PLANE", stage="plane_world_resolution",
                                  entry=entry, sample=sample)
    _binary_cap(_ANALYTIC_PLANE_WORLD_BYTES, limits["max_expanded_bytes"],
                "expanded_bytes", "plane_world_resolution", entry, sample)
    _binary_cap(1, limits["max_nodes"], "nodes", "plane_world_resolution", entry, sample)
    matrix = (_binary_affine(shape["body_pose"]) @ _binary_affine(shape["shape_transform"])
              @ _binary_affine(entry["local_transform"]))
    try:
        coefficients = np.linalg.solve(matrix.T, _binary_plane(entry["analytic"]))
    except np.linalg.LinAlgError as exc:
        raise BinaryGeometryError("SINGULAR_ANALYTIC_PLANE_TRANSFORM", stage="plane_world_resolution",
                                  entry=entry, sample=sample) from exc
    norm = float(np.linalg.norm(coefficients[:3]))
    if not np.isfinite(coefficients).all() or not math.isfinite(norm) or norm <= 0:
        raise ValueError("nonfinite/degenerate world plane")
    coefficients /= norm
    if not np.isfinite(coefficients).all():
        raise ValueError("nonfinite normalized world plane")
    return {"geometry_id": geometry_id, "geometry_source": entry["geometry_source"],
            "control_step": control_step, "substep_index": substep_index, "time_s": sample["time_s"],
            "normal_world": coefficients[:3], "offset_world_m": float(-coefficients[3]),
            "extent": "unbounded", "expanded_bytes": _ANALYTIC_PLANE_WORLD_BYTES}

# Dynamic matrices are numeric payload, not millions of JSON scalar nodes.
# No legacy decoder: producers opt into this explicit current stream API.
BINARY_TRANSFORM_SCHEMA = "binary-transform-stream/1"


def _transform_catalog(catalog, limits):
    if (type(catalog) is not dict or set(catalog) != {"schema", "entries"}
            or catalog["schema"] != BINARY_GEOMETRY_SCHEMA
            or type(catalog["entries"]) is not dict):
        raise ValueError("current binary geometry catalog required")
    _binary_cap(len(catalog["entries"]), limits["max_catalog_entries"],
                "catalog_entries", "transform_metadata")
    total = 0
    identities = {}
    for gid, entry in catalog["entries"].items():
        arrays = _binary_entry(entry)
        if gid != entry["geometry_id"]:
            raise ValueError("catalog key/geometry identity differs")
        total += sum(d["file_bytes"] for d in arrays.values())
        identities[gid] = _binary_json_digest({"source": entry["geometry_source"],
                                              "identity": entry["source_identity"]})
    return total, identities


def _transform_descriptor(descriptor, records):
    import numpy as np
    if type(descriptor) is not dict or set(descriptor) != {"ref", "dtype", "shape", "nbytes", "file_bytes"}:
        raise ValueError("exact transform array descriptor required")
    ref = descriptor["ref"]
    if (type(ref) is not dict or set(ref) != {"kind", "sha256", "media_type"}
            or ref["kind"] != "measurement.geometry-array" or ref["media_type"] != BINARY_GEOMETRY_MEDIA
            or not _digest_ok(ref["sha256"])):
        raise ValueError("hash-bound transform artifact required")
    if (descriptor["dtype"] != np.dtype("<f8").str
            or type(descriptor["shape"]) is not list
            or any(type(n) is not int for n in descriptor["shape"])
            or descriptor["shape"] != [records, 2, 4, 4]
            or type(descriptor["nbytes"]) is not int or descriptor["nbytes"] != records * 256
            or type(descriptor["file_bytes"]) is not int
            or descriptor["file_bytes"] <= descriptor["nbytes"]):
        raise ValueError("exact float64 transform shape/size required")


def validate_binary_transform_metadata(catalog, stream, *, action_count, substeps,
                                       control_dt_s, limits=None, coverage="complete",
                                       unavailable_reason=None):
    """Validate compact indices, hashes and complete clocks; no binary reads.

    geometry_ids index immutable catalog revisions (sources never coalesce).
    samples keep their actual clocks and ordered geometry_indices. Matrix rows
    follow samples then indices, including every repeated transform occurrence.

    Empty catalogs preserve failed capture only with partial coverage and an
    explicit reason; their samples must have no shape indices. Zero actions
    require zero samples. A nonempty catalog with zero actions can be complete
    for static metadata (no dynamic execution is implied); an empty catalog can
    never claim complete geometry, including when action_count is zero.
    """
    limits = _binary_limits(limits)
    static_bytes, identities = _transform_catalog(catalog, limits)
    if (type(stream) is not dict or set(stream) !=
            {"schema", "geometry_ids", "samples", "matrices", "stream_hash"}
            or stream["schema"] != BINARY_TRANSFORM_SCHEMA):
        raise ValueError("current binary transform stream required")
    _binary_structure({"catalog": catalog, "transforms": stream}, limits)
    if stream["stream_hash"] != _binary_json_digest({k: v for k, v in stream.items() if k != "stream_hash"}):
        raise ValueError("transform stream hash differs")
    gids, samples = stream["geometry_ids"], stream["samples"]
    if (type(gids) is not list or any(type(gid) is not str for gid in gids)
            or gids != sorted(catalog["entries"])):
        raise ValueError("exact sorted catalog revision index required")
    if (type(action_count) is not int or action_count < 0 or type(substeps) is not int or substeps <= 0
            or type(control_dt_s) not in (int, float) or not math.isfinite(control_dt_s) or control_dt_s <= 0):
        raise ValueError("explicit finite dynamic clock required")
    if (coverage not in ("complete", "partial")
            or coverage == "complete" and unavailable_reason is not None
            or coverage == "partial" and (type(unavailable_reason) is not str or not unavailable_reason.strip())):
        raise ValueError("explicit transform coverage/reason required")
    if not catalog["entries"] and coverage != "partial":
        raise ValueError("empty geometry catalog requires partial coverage and explicit reason")
    if (type(samples) is not list or len(samples) > action_count * substeps
            or coverage == "complete" and len(samples) != action_count * substeps):
        raise ValueError("complete dynamic substep coverage required")
    records = 0
    previous = -1
    identity_count = len(set(identities.values()))
    for i, sample in enumerate(samples):
        if type(sample) is not dict or set(sample) != {"control_step", "substep_index", "time_s", "geometry_indices"}:
            raise ValueError("exact indexed dynamic sample required")
        step, sub, time = sample["control_step"], sample["substep_index"], sample["time_s"]
        if (type(step) is not int or type(sub) is not int or not 0 <= step < action_count
                or not 0 <= sub < substeps):
            raise ValueError("dynamic geometry clock outside range")
        absolute = step * substeps + sub
        if (absolute <= previous or coverage == "complete" and absolute != i
                or type(time) not in (int, float) or not math.isfinite(time)
                or abs(time - (step + (sub + 1) / substeps) * control_dt_s) > 1e-10):
            raise ValueError("dynamic geometry clock differs")
        previous = absolute
        indices = sample["geometry_indices"]
        if (type(indices) is not list or any(type(n) is not int or not 0 <= n < len(gids) for n in indices)
                or len(indices) > identity_count
                or coverage == "complete" and len(indices) != identity_count):
            raise ValueError("complete indexed shape mapping required")
        active = [identities[gids[n]] for n in indices]
        if len(set(active)) != len(active):
            raise ValueError("duplicate active source geometry revision")
        records += len(indices)
    _transform_descriptor(stream["matrices"], records)
    total = static_bytes + stream["matrices"]["file_bytes"]
    _binary_cap(total, limits["max_artifact_bytes"], "artifact_bytes", "transform_metadata")
    _binary_cap(stream["matrices"]["nbytes"], limits["max_expanded_bytes"],
                "expanded_bytes", "transform_metadata")
    return {"schema": BINARY_TRANSFORM_SCHEMA, "dynamic_samples": len(samples),
            "transform_records": records, "artifact_bytes": total,
            "coverage": coverage, "unavailable_reason": unavailable_reason,
            "binary_verified": False, "world_expanded": False}


def publish_binary_transform_stream(store, catalog, transforms, *, action_count, substeps,
                                    control_dt_s, limits=None, coverage="complete",
                                    unavailable_reason=None):
    """Publish every input matrix, ordered and lossless at float64 precision.

    Input is the producer's in-memory sample/shape records, NOT a persisted legacy
    format. No world expansion, static array duplication or compatibility path.
    All metadata, matrices and budgets are checked before put_file is called.
    """
    import numpy as np
    import tempfile
    from pathlib import Path
    limits = _binary_limits(limits)
    _transform_catalog(catalog, limits)
    if type(transforms) is not list:
        raise ValueError("producer dynamic sample records required")
    gids = sorted(catalog["entries"])
    index = {gid: i for i, gid in enumerate(gids)}
    samples = []
    records = 0
    for sample in transforms:
        if type(sample) is not dict or set(sample) != {"control_step", "substep_index", "time_s", "shapes"}:
            raise ValueError("exact producer dynamic sample required")
        if type(sample["shapes"]) is not list:
            raise ValueError("producer shape list required")
        indices = []
        for shape in sample["shapes"]:
            if type(shape) is not dict or set(shape) != {"geometry_id", "body_pose", "shape_transform", "source_mapping"}:
                raise ValueError("exact producer dynamic shape required")
            gid = shape["geometry_id"]
            if type(gid) is not str or gid not in index:
                raise ValueError("unresolved dynamic geometry")
            if shape["source_mapping"] != catalog["entries"][gid]["source_identity"]:
                raise ValueError("dynamic source mapping differs")
            _binary_affine(shape["body_pose"])
            _binary_affine(shape["shape_transform"])
            indices.append(index[gid])
        records += len(indices)
        samples.append({k: sample[k] for k in ("control_step", "substep_index", "time_s")}
                       | {"geometry_indices": indices})
    # NPY 1.0 header for this fixed numeric dtype/rank is small; use the actual
    # numpy header writer so preflight and published bytes agree exactly.
    import io
    header = io.BytesIO()
    np.lib.format.write_array_header_1_0(header,
        {"descr": np.dtype("<f8").str, "fortran_order": False, "shape": (records, 2, 4, 4)})
    descriptor = {"ref": {"kind": "measurement.geometry-array", "sha256": "0" * 64,
                           "media_type": BINARY_GEOMETRY_MEDIA},
                  "dtype": np.dtype("<f8").str, "shape": [records, 2, 4, 4],
                  "nbytes": records * 256, "file_bytes": records * 256 + header.tell()}
    stream = {"schema": BINARY_TRANSFORM_SCHEMA, "geometry_ids": gids,
              "samples": samples, "matrices": descriptor}
    stream["stream_hash"] = _binary_json_digest(stream)
    validate_binary_transform_metadata(catalog, stream, action_count=action_count, substeps=substeps,
        control_dt_s=control_dt_s, limits=limits, coverage=coverage, unavailable_reason=unavailable_reason)
    with tempfile.TemporaryDirectory(prefix="datafarm-transforms-") as directory:
        path = Path(directory) / "transforms.npy"
        # Write rows directly to disk, not a second full float64 ndarray in RAM.
        with path.open("wb") as handle:
            handle.write(header.getvalue())
            for sample in transforms:
                for shape in sample["shapes"]:
                    for key in ("body_pose", "shape_transform"):
                        handle.write(np.asarray(shape[key], dtype="<f8").tobytes(order="C"))
        if path.stat().st_size != descriptor["file_bytes"]:
            raise ValueError("published transform size differs")
        descriptor["ref"] = store.put_file("measurement.geometry-array", path,
                                            media_type=BINARY_GEOMETRY_MEDIA).to_dict()
    stream["stream_hash"] = _binary_json_digest({k: v for k, v in stream.items() if k != "stream_hash"})
    return json.loads(json.dumps(stream, allow_nan=False))


def _transform_payload_offset(handle, descriptor):
    """Check exact NPY header/length before any payload allocation."""
    import numpy as np
    handle.seek(0, 2)
    if handle.tell() != descriptor["file_bytes"]:
        raise ValueError("binary file size differs")
    handle.seek(0)
    version = np.lib.format.read_magic(handle)
    if version == (1, 0):
        shape, fortran, dtype = np.lib.format.read_array_header_1_0(handle)
    elif version == (2, 0):
        shape, fortran, dtype = np.lib.format.read_array_header_2_0(handle)
    else:
        raise ValueError("unsupported NPY header")
    if (list(shape) != descriptor["shape"] or dtype.str != descriptor["dtype"]
            or dtype.hasobject or fortran):
        raise ValueError("binary header dtype/shape/order differs")
    offset = handle.tell()
    if offset + descriptor["nbytes"] != descriptor["file_bytes"]:
        raise ValueError("binary payload length differs")
    return offset


def _read_transform_pairs(handle, count):
    import numpy as np
    raw = handle.read(count * 256)
    if len(raw) != count * 256:
        raise ValueError("truncated transform payload")
    return np.frombuffer(raw, dtype="<f8").reshape(count, 2, 4, 4)


def _check_transform_pair(pair, entry, sample, stage):
    import numpy as np
    if (not np.isfinite(pair).all()
            or not np.array_equal(pair[:, 3, :], [[0, 0, 0, 1], [0, 0, 0, 1]])):
        raise BinaryGeometryError("INVALID_DYNAMIC_AFFINE", stage=stage,
                                  entry=entry, sample=sample)


def validate_binary_transform_stream(store, catalog, stream, **kwargs):
    """Verify full artifact hash/header and every matrix in bounded chunks.

    Static file verification is separate. The file-backed verified snapshot is
    reused; validation never allocates the complete dynamic ndarray in RAM.
    """
    from datafarm.kernel.artifacts import ArtifactRef
    receipt = validate_binary_transform_metadata(catalog, stream, **kwargs)
    descriptor = stream["matrices"]
    with store.open_verified_file(ArtifactRef.from_dict(descriptor["ref"]),
                                  max_bytes=descriptor["file_bytes"]) as handle:
        _transform_payload_offset(handle, descriptor)
        for sample in stream["samples"]:
            indices = sample["geometry_indices"]
            for start in range(0, len(indices), 256):
                batch = indices[start:start + 256]
                pairs = _read_transform_pairs(handle, len(batch))
                for pair, index in zip(pairs, batch):
                    entry = catalog["entries"][stream["geometry_ids"][index]]
                    _check_transform_pair(pair, entry, sample, "transform_validation")
    return {**receipt, "binary_verified": True}


def resolve_binary_transform_sample(store, catalog, stream, *, control_step,
                                    substep_index, **kwargs):
    """Resolve one sample into the producer's shape structure, not the full stream.

    Verifies the complete artifact hash/header and requested matrices. Partial clocks are looked up by
    actual step/substep; no fabricated samples or index-as-clock assumption.
    """
    limits = _binary_limits(kwargs.get("limits"))
    validate_binary_transform_metadata(catalog, stream, **kwargs)
    if type(control_step) is not int or type(substep_index) is not int:
        raise ValueError("integer requested dynamic clock required")
    offset = 0
    found = None
    for sample in stream["samples"]:
        if sample["control_step"] == control_step and sample["substep_index"] == substep_index:
            found = sample
            break
        offset += len(sample["geometry_indices"])
    if found is None:
        raise ValueError("requested dynamic sample unavailable")
    import numpy as np
    from datafarm.kernel.artifacts import ArtifactRef
    descriptor = stream["matrices"]
    with store.open_verified_file(ArtifactRef.from_dict(descriptor["ref"]),
                                  max_bytes=descriptor["file_bytes"]) as handle:
        payload = _transform_payload_offset(handle, descriptor)
        handle.seek(payload + offset * 256)
        arrays = _read_transform_pairs(handle, len(found["geometry_indices"]))
    shapes = []
    for i, index in enumerate(found["geometry_indices"]):
        gid = stream["geometry_ids"][index]
        entry = catalog["entries"][gid]
        pair = arrays[i]
        if (not np.isfinite(pair).all()
                or not np.array_equal(pair[:, 3, :], [[0, 0, 0, 1], [0, 0, 0, 1]])):
            raise BinaryGeometryError("INVALID_DYNAMIC_AFFINE", stage="transform_resolution",
                                      entry=entry, sample=found)
        shapes.append({"geometry_id": gid, "body_pose": pair[0].tolist(),
                       "shape_transform": pair[1].tolist(),
                       "source_mapping": deepcopy(entry["source_identity"])})
    return {k: found[k] for k in ("control_step", "substep_index", "time_s")} | {"shapes": shapes}


def validate_binary_geometry_stream(store, catalog, stream, **kwargs):
    """Verify static arrays and dynamic stream, one static geometry at a time."""
    limits = _binary_limits(kwargs.get("limits"))
    receipt = validate_binary_transform_stream(store, catalog, stream, **kwargs)
    for entry in catalog["entries"].values():
        descriptors = _binary_entry(entry)
        expanded = (_ANALYTIC_PLANE_STATIC_BYTES if "analytic" in entry else
                    sum(d["nbytes"] for d in descriptors.values()))
        _binary_cap(expanded, limits["max_expanded_bytes"], "expanded_bytes", "static_validation", entry)
        arrays = {name: _read_binary_array(store, d, limits, entry) for name, d in descriptors.items()}
        if "analytic" not in entry:
            _binary_topology(arrays)
        del arrays
    return {**receipt, "static_binary_verified": True}


def resolve_binary_geometry_stream_world(store, catalog, stream, geometry_id, *,
                                         control_step, substep_index, **kwargs):
    """Resolve requested mesh/plane from current binary dynamics, no full JSON tree.

    Local mesh vertex order and topology remain untouched. Analytic planes return
    coefficients, never fabricated vertices or a finite bounding box.
    """
    import numpy as np
    limits = _binary_limits(kwargs.get("limits"))
    sample = resolve_binary_transform_sample(store, catalog, stream,
        control_step=control_step, substep_index=substep_index, **kwargs)
    if type(geometry_id) is not str or geometry_id not in catalog["entries"]:
        raise ValueError("requested geometry is not in current catalog")
    entry = catalog["entries"][geometry_id]
    shape = next((s for s in sample["shapes"] if s["geometry_id"] == geometry_id), None)
    if shape is None:
        raise BinaryGeometryError("GEOMETRY_REVISION_NOT_ACTIVE", stage="world_resolution",
                                  entry=entry, sample=sample)
    matrix = (_binary_affine(shape["body_pose"]) @ _binary_affine(shape["shape_transform"])
              @ _binary_affine(entry["local_transform"]))
    result = {"geometry_id": geometry_id, "geometry_source": entry["geometry_source"],
              "control_step": control_step, "substep_index": substep_index, "time_s": sample["time_s"]}
    if "analytic" in entry:
        _binary_cap(_ANALYTIC_PLANE_WORLD_BYTES, limits["max_expanded_bytes"], "expanded_bytes",
                    "plane_world_resolution", entry, sample)
        try:
            coefficients = np.linalg.solve(matrix.T, _binary_plane(entry["analytic"]))
        except np.linalg.LinAlgError as exc:
            raise BinaryGeometryError("SINGULAR_ANALYTIC_PLANE_TRANSFORM", stage="plane_world_resolution",
                                      entry=entry, sample=sample) from exc
        norm = float(np.linalg.norm(coefficients[:3]))
        if not np.isfinite(coefficients).all() or not math.isfinite(norm) or norm <= 0:
            raise ValueError("nonfinite/degenerate world plane")
        coefficients /= norm
        return {**result, "normal_world": coefficients[:3], "offset_world_m": float(-coefficients[3]),
                "extent": "unbounded", "expanded_bytes": _ANALYTIC_PLANE_WORLD_BYTES}
    descriptors = _binary_entry(entry)
    count = descriptors["vertices_local"]["shape"][0]
    expanded = sum(d["nbytes"] for d in descriptors.values()) + count * 3 * 8 * 2
    _binary_cap(expanded, limits["max_expanded_bytes"], "expanded_bytes", "world_resolution", entry, sample)
    _binary_cap(count * 4 + 1, limits["max_nodes"], "nodes", "world_resolution", entry, sample)
    arrays = {name: _read_binary_array(store, d, limits, entry, sample) for name, d in descriptors.items()}
    _binary_topology(arrays)
    world = arrays["vertices_local"] @ matrix[:3, :3].T
    world += matrix[:3, 3]
    if not np.isfinite(world).all():
        raise ValueError("nonfinite world vertices")
    return {**result, "vertices_world_m": world, "expanded_bytes": expanded}
