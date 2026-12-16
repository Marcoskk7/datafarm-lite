"""Numeric pass-through preserves transport bytes and public detachment, not performance qualification."""
from copy import deepcopy
import hashlib
import json

import pytest
from datafarm.kernel import measurement_geometry_codec as codec


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def matrix(offset=0):
    return [[i, -0.0, offset + 0.12345678901234568] for i in range(32)]


def fixture(kind):
    if kind == "unique":
        return {"hard_substeps": [{"cooked_geometry": {"vertices_world_m": matrix(i)}} for i in range(3)]}
    if kind == "repeated":
        return {"source_geometry": {"arrays": [matrix(), matrix(), matrix()]}}
    if kind == "dynamic":
        return {"cooked_geometry": {"world_transform": [matrix(), matrix()], "bbox_min_m": [0, -0.0, 1]}}
    if kind == "nongeometry":
        return {"actions": [matrix(), matrix()], "other": {"matrix": matrix()}}
    if kind == "mixed":
        return {"source_geometry": {"arrays": [matrix(), matrix(), {"label": "record", "values": matrix(2)}]}}
    raise AssertionError(kind)


# Canonical compact SHA256 values measured from unmodified HEAD 2ec09a4.
BASELINE_SHA256 = {
    "unique": "8ad73a8e2d47da1fc08bbbfe7bcbcb6844689a96e6d2fdc870c24d6bca9633ea",
    "repeated": "782083dcdb48fa967359505d1bab0ed8ce93cf7efc850e003ab6d10fbaa6dab2",
    "dynamic": "bb8dc458db8f086799e0e1882897c4e5030dffa6bb851ada9317b597de903d3a",
    "nongeometry": "5fbf5ee82f21980badee223e8c782cd1c505b3a6f948a302ce68f36336b7bba4",
    "mixed": "040465acebcbbda467914c426f27db70852b2a98b43081caa1a90dc450c3bcba",
}


@pytest.mark.parametrize("kind", list(BASELINE_SHA256))
def test_exact_baseline_wire_and_roundtrip(kind):
    original = fixture(kind); before = canonical(original)
    compact = codec.compress_geometry(original)
    assert hashlib.sha256(canonical(compact)).hexdigest() == BASELINE_SHA256[kind]
    assert canonical(original) == before
    assert canonical(codec.expand_geometry(compact)) == before
    assert compact[codec.SEAL_KEY]["expanded_sha256"] == hashlib.sha256(before).hexdigest()
    assert compact[codec.SEAL_KEY]["expanded_bytes"] == len(before)
    assert canonical(codec.compress_geometry(compact)) == canonical(compact)
    if kind == "repeated":
        arrays = compact["source_geometry"]["arrays"]
        assert all(codec.REF_KEY in a for a in arrays)
        assert len({a[codec.REF_KEY] for a in arrays}) == 1
    if kind in ("unique", "dynamic", "nongeometry"):
        assert compact[codec.CATALOG_KEY] == {}


@pytest.mark.parametrize("kind", ["unique", "dynamic", "nongeometry"])
def test_inline_numeric_arrays_detached_in_both_directions(kind):
    original = fixture(kind)
    compact = codec.compress_geometry(original); wire = canonical(compact)
    if kind == "unique":
        raw = original["hard_substeps"][0]["cooked_geometry"]["vertices_world_m"]
        encoded = compact["hard_substeps"][0]["cooked_geometry"]["vertices_world_m"]
    elif kind == "dynamic":
        raw = original["cooked_geometry"]["world_transform"][0]
        encoded = compact["cooked_geometry"]["world_transform"][0]
    else:
        raw, encoded = original["actions"][0], compact["actions"][0]
    assert raw is not encoded and raw[0] is not encoded[0]
    raw[0][0] = 999
    assert canonical(compact) == wire
    encoded[1][0] = 888
    assert raw[1][0] == 1


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_nonfinite_numeric_arrays_still_rejected(bad):
    value = fixture("unique"); value["hard_substeps"][0]["cooked_geometry"]["vertices_world_m"][0][1] = bad
    before = repr(value)
    with pytest.raises(ValueError): codec.compress_geometry(value)
    assert repr(value) == before


@pytest.mark.parametrize("cap", ["MAX_INPUT_BYTES", "MAX_EXPANDED_BYTES", "MAX_DEPTH", "MAX_NODES", "MAX_CATALOG_ENTRIES"])
def test_caps_preserved_by_numeric_passthrough(monkeypatch, cap):
    value = fixture("repeated"); before = canonical(value)
    monkeypatch.setattr(codec, cap, 0 if cap == "MAX_CATALOG_ENTRIES" else 1)
    with pytest.raises(ValueError): codec.compress_geometry(value)
    assert canonical(value) == before


def test_nested_reference_never_hidden_as_numeric():
    value = fixture("mixed")
    value["source_geometry"]["arrays"][2]["values"] = [[0, 1], [{codec.REF_KEY: "a" * 64}]]
    before = deepcopy(value)
    assert not codec._numeric_array(value["source_geometry"]["arrays"][2]["values"])
    with pytest.raises(ValueError): codec.compress_geometry(value)
    assert value == before


def test_final_prepare_still_runs_after_detachment(monkeypatch):
    value = fixture("unique"); original_prepare = codec._prepare; seen = []
    def checked(result, *, limits=None):
        seen.append(result)
        raw = value["hard_substeps"][0]["cooked_geometry"]["vertices_world_m"]
        encoded = result["hard_substeps"][0]["cooked_geometry"]["vertices_world_m"]
        assert encoded is not raw and encoded[0] is not raw[0]
        return original_prepare(result, limits=limits)
    monkeypatch.setattr(codec, "_prepare", checked)
    result = codec.compress_geometry(value)
    assert seen == [result]


@pytest.mark.parametrize("matrix_input", [False, True])
def test_shared_arrays_across_dynamic_and_nongeometry_fields_are_independent(matrix_input):
    shared = [[1, -0.0, 3], [4, 5, 6]] if matrix_input else [1, -0.0, 3]
    value = {"cooked_geometry": {"world_transform": shared}, "actions": [shared, shared],
             "other": {"values": shared}}
    before = canonical(value)
    result = codec.compress_geometry(value)
    arrays = [result["cooked_geometry"]["world_transform"], *result["actions"], result["other"]["values"]]
    assert len({id(a) for a in arrays}) == 4
    assert all(a is not shared for a in arrays)
    if matrix_input:
        assert len({id(a[0]) for a in arrays}) == 4
        arrays[0][0][0] = 999
        assert all(a[0][0] == 1 for a in arrays[1:])
    else:
        arrays[0][0] = 999
        assert all(a[0] == 1 for a in arrays[1:])
    assert canonical(value) == before


def test_shared_matrix_rows_are_independent_within_and_across_arrays():
    row = [1, -0.0, 3]
    first = [row, row]
    second = [row, [4, 5, 6]]
    value = {"cooked_geometry": {"world_transform": first}, "actions": [first, second],
             "other": {"row": row}}
    before = canonical(value)
    result = codec.compress_geometry(value)
    a, b, c = result["cooked_geometry"]["world_transform"], result["actions"][0], result["actions"][1]
    rows = [a[0], a[1], b[0], b[1], c[0], result["other"]["row"]]
    assert len({id(r) for r in rows}) == len(rows)
    assert all(r is not row for r in rows)
    rows[0][0] = 999
    assert all(r[0] == 1 for r in rows[1:])
    assert canonical(value) == before


def test_shared_inline_geometry_and_action_array_are_independent():
    shared = [[1, -0.0, 3], [4, 5, 6]]
    value = {"cooked_geometry": {"vertices_world_m": shared}, "actions": [shared, shared]}
    result = codec.compress_geometry(value)
    assert result[codec.CATALOG_KEY] == {}
    geometry = result["cooked_geometry"]["vertices_world_m"]
    assert geometry is not result["actions"][0] and result["actions"][0] is not result["actions"][1]
    geometry[0][0] = 999
    assert result["actions"][0][0][0] == result["actions"][1][0][0] == shared[0][0] == 1
