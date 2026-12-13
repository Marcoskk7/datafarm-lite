"""Prune/detach candidate semantics; real raw-record performance is unqualified."""
from copy import deepcopy
import hashlib

import pytest

from datafarm.kernel import measurement_geometry_codec as codec
from test_geometry_numeric_passthrough import BASELINE_SHA256, canonical, fixture


@pytest.mark.parametrize("kind", list(BASELINE_SHA256))
def test_golden_wire_and_input_preserved(kind):
    value = fixture(kind)
    before = canonical(value)
    result = codec.compress_geometry(value)
    assert hashlib.sha256(canonical(result)).hexdigest() == BASELINE_SHA256[kind]
    assert canonical(codec.expand_geometry(result)) == before
    assert canonical(value) == before


def mutable_ids(value):
    if type(value) is dict:
        yield id(value)
        for child in value.values():
            yield from mutable_ids(child)
    elif type(value) is list:
        yield id(value)
        for child in value:
            yield from mutable_ids(child)


@pytest.mark.parametrize("retained", [False, True])
def test_body_catalog_rows_and_source_all_detached(retained):
    row = [1, -0.0, None, True]
    shared = [row] * (100 if retained else 2)
    value = {"source_geometry": {"arrays": [shared, shared, shared]},
             "cooked_geometry": {"world_transform": shared},
             "actions": [shared, shared], "other": {"row": row}}
    before = canonical(value)
    result = codec.compress_geometry(value)
    assert bool(result[codec.CATALOG_KEY]) is retained
    ids = list(mutable_ids(result))
    assert len(ids) == len(set(ids))
    assert set(ids).isdisjoint(mutable_ids(value))
    arrays = [result["cooked_geometry"]["world_transform"], *result["actions"]]
    if retained:
        arrays += list(result[codec.CATALOG_KEY].values())
    else:
        arrays += result["source_geometry"]["arrays"]
    arrays[0][0][0] = 99
    assert all(a[0][0] == 1 for a in arrays[1:])
    assert result["other"]["row"][0] == 1
    assert canonical(value) == before


def test_final_prepare_sees_detached_result_once_no_inline_deepcopy(monkeypatch):
    value = fixture("unique")
    original_prepare = codec._prepare
    seen = []
    def checked(result, *, limits=None):
        seen.append(result)
        assert set(mutable_ids(result)).isdisjoint(mutable_ids(value))
        return original_prepare(result, limits=limits)
    def forbidden(*args, **kwargs):
        raise AssertionError("raw inline output must detach in prune, not deepcopy")
    monkeypatch.setattr(codec, "_prepare", checked)
    monkeypatch.setattr(codec, "deepcopy", forbidden)
    result = codec.compress_geometry(value)
    assert seen == [result]


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"),
                                  {codec.REF_KEY: "a" * 64}, (1, 2)])
def test_invalid_json_unchanged(bad):
    value = {"source_geometry": {"values": [[1, bad]]}}
    before = repr(value)
    with pytest.raises(ValueError):
        codec.compress_geometry(value)
    assert repr(value) == before


@pytest.mark.parametrize("cap", ["MAX_INPUT_BYTES", "MAX_EXPANDED_BYTES", "MAX_NODES",
                                 "MAX_DEPTH", "MAX_CATALOG_ENTRIES"])
def test_all_caps_still_reject_without_input_mutation(monkeypatch, cap):
    value = fixture("repeated")
    before = canonical(value)
    monkeypatch.setattr(codec, cap, 0 if cap == "MAX_CATALOG_ENTRIES" else 1)
    with pytest.raises(ValueError):
        codec.compress_geometry(value)
    assert canonical(value) == before


def test_already_compact_validation_and_detachment_preserved(monkeypatch):
    value = codec.compress_geometry(fixture("repeated"))
    original = codec._prepare
    seen = []
    def checked(v, *, limits=None):
        seen.append(v)
        return original(v, limits=limits)
    monkeypatch.setattr(codec, "_prepare", checked)
    result = codec.compress_geometry(value)
    assert seen == [value]
    assert canonical(result) == canonical(value)
    assert set(mutable_ids(result)).isdisjoint(mutable_ids(value))
    damaged = deepcopy(value)
    damaged[codec.SEAL_KEY]["expanded_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        codec.compress_geometry(damaged)
