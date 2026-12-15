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
