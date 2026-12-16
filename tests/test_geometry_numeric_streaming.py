"""Exact large numeric JSON streaming; no full-record performance claim."""
import hashlib
import json
import pytest
from datafarm.kernel import measurement_geometry_codec as codec
from test_geometry_numeric_passthrough import BASELINE_SHA256, fixture


def canonical(v):
    return json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


@pytest.mark.parametrize("value,matrix", [([], False), ([1, 1.0, -0.0, 0.0, None, True, False, 1e-300, 1e300], False),
    ([[], [1, -0.0], [], [None, True, 1.0]], True), ([list(range(9000)), []], True)])
def test_exact_fragments_types_ragged_empty(value, matrix):
    assert b"".join(codec._numeric_fragments(value, matrix=matrix)) == canonical(value)


@pytest.mark.parametrize("matrix", [False, True])
def test_large_inspected_numeric_shape_streams_without_row_inspect(monkeypatch, matrix):
    value = [[i, -0.0, 0.12345678901234568] for i in range(150000)] if matrix else [0.12345678901234568] * 250000
    raw = canonical(value); assert len(raw) > 4 * 1024 * 1024
    original = codec._canonical; calls = []
    def checked(item):
        calls.append(len(item))
        assert item is not value
        if matrix:
            assert not (len(item) == 3 and item and type(item[0]) is int)
        return original(item)
    monkeypatch.setattr(codec, "_canonical", checked)
    digest, size, used = codec._summary(value)
    assert (digest, size, used) == (hashlib.sha256(raw).hexdigest(), len(raw), set())
    assert max(calls) <= 4096
    # Both inspection and hashing encode batches, not 150,000 coordinate rows.
    assert len(calls) < (len(value) // 100 if matrix else len(value) // 1000)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_tail_nonfinite_rejected(bad):
    value = [[0.0, 1.0, 2.0]] * 10000 + [[1, bad, 2]]
    with pytest.raises(ValueError, match="finite"): codec._summary(value)


@pytest.mark.parametrize("cap", ["MAX_INPUT_BYTES", "MAX_NODES", "MAX_DEPTH"])
def test_summary_caps_preserved(monkeypatch, cap):
    monkeypatch.setattr(codec, cap, 1)
    with pytest.raises(ValueError): codec._summary([[0, 1, 2], []])


def test_expanded_reference_occurrences_charge_complete_bytes_and_nodes(monkeypatch):
    compact = codec.compress_geometry({"hard_substeps": [
        {"control_step": i, "source_geometry": list(range(2000))} for i in range(4)
    ]})
    assert compact[codec.CATALOG_KEY]
    total = compact[codec.SEAL_KEY]["expanded_bytes"]
    wire = canonical(compact); assert len(wire) < total
    monkeypatch.setattr(codec, "MAX_EXPANDED_BYTES", total - 1)
    with pytest.raises(ValueError): codec.validate_geometry_encoding(compact)
    monkeypatch.setattr(codec, "MAX_EXPANDED_BYTES", total)
    monkeypatch.setattr(codec, "MAX_NODES", 5000)
    with pytest.raises(ValueError, match="node"): codec.validate_geometry_encoding(compact)


@pytest.mark.parametrize("kind", list(BASELINE_SHA256))
def test_golden_wire_still_exact(kind):
    value = fixture(kind); compact = codec.compress_geometry(value)
    assert hashlib.sha256(canonical(compact)).hexdigest() == BASELINE_SHA256[kind]
    assert canonical(codec.expand_geometry(compact)) == canonical(value)


def test_shared_aliases_detached_and_nested_refs_rejected():
    row = [1, -0.0, 2]; shared = [row, row]
    value = {"cooked_geometry": {"world_transform": shared}, "actions": [shared, shared]}
    before = canonical(value); compact = codec.compress_geometry(value)
    a, b, c = compact["cooked_geometry"]["world_transform"], *compact["actions"]
    assert len({id(r) for x in (a, b, c) for r in x}) == 6
    a[0][0] = 99; assert b[0][0] == c[0][0] == 1 and canonical(value) == before
    bad = {"source_geometry": [[0, 1], [{codec.REF_KEY: "a" * 64}]]}
    with pytest.raises(ValueError): codec.compress_geometry(bad)


def test_small_matrix_keeps_single_c_encoding_per_pass(monkeypatch):
    value = [[1, -0.0, None], [], [True, 2.0]]
    original = codec._canonical
    calls = []
    def checked(item):
        calls.append(item)
        return original(item)
    monkeypatch.setattr(codec, "_canonical", checked)
    assert codec._summary(value)[:2] == (hashlib.sha256(canonical(value)).hexdigest(), len(canonical(value)))
    assert len(calls) == 2 and all(item is value for item in calls)


def test_matrix_batches_bound_rows_and_elements(monkeypatch):
    value = [[], [1, 2, 3]] * 3000 + [list(range(10000)), [], [-0.0, None]]
    original = codec._canonical
    calls = []
    def checked(item):
        calls.append(item)
        assert len(item) <= 4096
        if item and type(item[0]) is list:
            assert sum(1 + len(row) for row in item) <= 4096
        return original(item)
    monkeypatch.setattr(codec, "_canonical", checked)
    assert b"".join(codec._numeric_fragments(value, matrix=True)) == canonical(value)
    assert len(calls) < 20


def test_large_reference_expansion_charges_each_occurrence(monkeypatch):
    value = [[i, -0.0, 0.12345678901234568] for i in range(150000)]
    raw = canonical(value)
    key = hashlib.sha256(raw).hexdigest()
    body = {"source_geometry": [{codec.REF_KEY: key}, {codec.REF_KEY: key}]}
    catalog = {key: value}
    expanded = canonical({"source_geometry": [value, value]})
    assert len(raw) > 4 * 1024 * 1024
    result = codec._summary(body, catalog=catalog, expand=True, allow_refs=True,
                            limit=len(expanded))
    assert result == (hashlib.sha256(expanded).hexdigest(), len(expanded), {key})
    with pytest.raises(ValueError, match="byte"):
        codec._summary(body, catalog=catalog, expand=True, allow_refs=True,
                       limit=len(expanded) - 1)
    # One matrix fits; two expanded occurrences must still exceed this node cap.
    monkeypatch.setattr(codec, "MAX_NODES", 1 + 4 * len(value) + 100)
    with pytest.raises(ValueError, match="node"):
        codec._summary(body, catalog=catalog, expand=True, allow_refs=True,
                       limit=len(expanded))


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_large_matrix_tail_nonfinite_rejected(bad):
    value = [[0, -0.0, 0.12345678901234568]] * 150000 + [[0, bad, 2]]
    with pytest.raises(ValueError, match="finite"):
        codec._summary(value)


def test_large_streaming_exact_caps(monkeypatch):
    value = [[0, -0.0, 0.12345678901234568]] * 150000
    raw = canonical(value)
    assert len(raw) > 4 * 1024 * 1024
    monkeypatch.setattr(codec, "MAX_INPUT_BYTES", len(raw))
    monkeypatch.setattr(codec, "MAX_NODES", 1 + 4 * len(value))
    monkeypatch.setattr(codec, "MAX_DEPTH", 2)
    assert codec._summary(value)[:2] == (hashlib.sha256(raw).hexdigest(), len(raw))
    monkeypatch.setattr(codec, "MAX_NODES", 4 * len(value))
    with pytest.raises(ValueError, match="node"):
        codec._summary(value)
    monkeypatch.setattr(codec, "MAX_NODES", 1 + 4 * len(value))
    monkeypatch.setattr(codec, "MAX_DEPTH", 1)
    with pytest.raises(ValueError, match="depth"):
        codec._summary(value)
    monkeypatch.setattr(codec, "MAX_DEPTH", 2)
    monkeypatch.setattr(codec, "MAX_INPUT_BYTES", len(raw) - 1)
    with pytest.raises(ValueError, match="byte"):
        codec._summary(value)
