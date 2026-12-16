"""Exact JSON transport tests; fixtures do not establish Isaac physical quality."""
from copy import deepcopy
import hashlib
import json

import pytest

from datafarm.kernel import measurement_geometry_codec as codec


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def geometry():
    return {"points_local_m": [[i, -0.0, 0.12345678901234568] for i in range(24)],
            "face_vertex_counts": [3] * 8, "face_vertex_indices": list(range(24)),
            "metadata": {"source": "raw 螖 USD", "availability": "available"}}


def envelope(rows=4):
    return {"profile": "episode-measurements/1", "coverage": "complete",
            "source_binding": {"episode_id": "test", "sha256": "a" * 64},
            "source_geometry": {"meshes": [geometry()]},
            "hard_substeps": [{"control_step": i, "substep_index": 0,
                "time_s": i * 0.1, "sampling": "post_solver_step",
                "joints": {"q": [i, -0.0], "limits_lower": [-1], "limits_upper": [1]},
                "contacts": {"coverage": "complete", "rows": []},
                "source_geometry": {**geometry(), "vertices_world_m": [[i, 2.0, 3.0]],
                                    "world_transform": [[1, 0, i], [0, 1, 0]]},
                "backend_source_geometry": deepcopy(geometry()),
                "cooked_geometry": {**geometry(), "position_m": [i, 0, 0],
                                    "rotation_matrix": list(range(9)), "bbox_min_m": [i, 0, 0]},
                "nongeometry": deepcopy(geometry())} for i in range(rows)]}


def test_exact_roundtrip_detached_and_idempotent():
    original = envelope(); before = canonical(original)
    compact = codec.compress_geometry(original)
    assert codec.is_compact_geometry(compact)
    assert canonical(original) == before
    assert canonical(codec.expand_geometry(compact)) == before
    assert canonical(codec.compress_geometry(compact)) == canonical(compact)
    assert len(canonical(compact)) < len(before)
    result = codec.expand_geometry(compact)
    result["hard_substeps"][0]["backend_source_geometry"]["points_local_m"][0][0] = 999
    assert result["hard_substeps"][1]["backend_source_geometry"]["points_local_m"][0][0] == 0
    assert canonical(codec.expand_geometry(compact)) == before
    original["source_geometry"]["meshes"][0]["points_local_m"][0][0] = 888
    assert canonical(codec.expand_geometry(compact)) == before


def test_all_four_scopes_only_and_dynamic_values_inline():
    original = envelope()
    original["source_boundary"] = {"raw": geometry()}
    compact = codec.compress_geometry(original)
    assert codec.REF_KEY in compact["source_boundary"]["raw"]
    for raw, encoded in zip(original["hard_substeps"], compact["hard_substeps"]):
        assert encoded["nongeometry"] == raw["nongeometry"]
        assert encoded["joints"] == raw["joints"]
        assert encoded["contacts"] == raw["contacts"]
        for channel, keys in {"source_geometry": ["vertices_world_m", "world_transform"],
                              "cooked_geometry": ["position_m", "rotation_matrix", "bbox_min_m"]}.items():
            for key in keys:
                assert canonical(encoded[channel][key]) == canonical(raw[channel][key])
    assert canonical(codec.expand_geometry(compact)) == canonical(original)


def test_numeric_types_negative_zero_order_and_json_transport():
    original = envelope()
    original["backend_source_geometry"] = {"arrays": [[1, 1.0, -0.0, 0.0, 1e-300, 1e300] * 20] * 2}
    compact = json.loads(canonical(codec.compress_geometry(original)))
    assert canonical(codec.expand_geometry(compact)) == canonical(original)
    for digest, subtree in compact[codec.CATALOG_KEY].items():
        assert hashlib.sha256(canonical(subtree)).hexdigest() == digest


def test_legacy_detached_unchanged_and_no_nongeometry_interning():
    original = {"actions": [geometry(), geometry()], "other": geometry()}
    assert not codec.is_compact_geometry(original)
    expanded = codec.expand_geometry(original)
    assert canonical(expanded) == canonical(original)
    expanded["other"]["points_local_m"].clear()
    assert original["other"]["points_local_m"]
    compact = codec.compress_geometry(original)
    assert compact[codec.CATALOG_KEY] == {}
    assert compact["actions"] == original["actions"]


def test_unique_large_world_arrays_never_discarded_even_if_no_savings():
    original = {"hard_substeps": [{"cooked_geometry": {
        "vertices_world_m": [[i, j, 0.1] for j in range(1000)]}} for i in range(2)]}
    compact = codec.compress_geometry(original)
    assert compact[codec.CATALOG_KEY] == {}
    assert compact["hard_substeps"] == original["hard_substeps"]
    assert len(canonical(compact)) > len(canonical(original))
    assert canonical(codec.expand_geometry(compact)) == canonical(original)


@pytest.mark.parametrize("function", [codec.compress_geometry, codec.expand_geometry, codec.is_compact_geometry])
@pytest.mark.parametrize("value", [[], {codec.ENCODING_KEY: "unknown"},
    {codec.CATALOG_KEY: {}}, {codec.ENCODING_KEY: codec.ENCODING},
    {"source_geometry": {codec.REF_KEY: "a" * 64}}, {"bad": float("nan")},
    {"bad": float("inf")}, {"bad": (1, 2)}, {1: "bad"}])
def test_invalid_inputs_fail_closed_without_mutation(function, value):
    before = repr(value)
    with pytest.raises(ValueError):
        function(value)
    assert repr(value) == before


def first_reference(value):
    if isinstance(value, dict):
        if codec.REF_KEY in value:
            return value
        for child in value.values():
            found = first_reference(child)
            if found is not None:
                return found
    if isinstance(value, list):
        for child in value:
            found = first_reference(child)
            if found is not None:
                return found
    return None


@pytest.mark.parametrize("mutation", ["digest", "unresolved", "invalid_ref", "mixed_ref", "seal_hash",
    "seal_size", "unused", "out_of_scope", "dynamic_ref", "recursive", "wrong_catalog_type", "boolean_size"])
def test_compact_tamper_rejected_by_every_interface(mutation):
    value = codec.compress_geometry(envelope())
    catalog = value[codec.CATALOG_KEY]; key = next(iter(catalog))
    reference = first_reference(value["hard_substeps"])
    if mutation == "digest":
        if isinstance(catalog[key], list): catalog[key].append("tamper")
        else: catalog[key]["tamper"] = True
    elif mutation == "unresolved": reference[codec.REF_KEY] = "f" * 64
    elif mutation == "invalid_ref": reference[codec.REF_KEY] = 42
    elif mutation == "mixed_ref": reference["extra"] = True
    elif mutation == "seal_hash": value[codec.SEAL_KEY]["expanded_sha256"] = "f" * 64
    elif mutation == "seal_size": value[codec.SEAL_KEY]["expanded_bytes"] += 1
    elif mutation == "boolean_size": value[codec.SEAL_KEY]["expanded_bytes"] = True
    elif mutation == "unused":
        extra = {"unused": list(range(100))}
        catalog[hashlib.sha256(canonical(extra)).hexdigest()] = extra
    elif mutation == "out_of_scope": value["actions"] = [deepcopy(reference)]
    elif mutation == "dynamic_ref": value["cooked_geometry"] = {"world_transform": deepcopy(reference)}
    elif mutation == "recursive": catalog[key] = {codec.REF_KEY: key}
    elif mutation == "wrong_catalog_type": value[codec.CATALOG_KEY] = []
    for function in (codec.compress_geometry, codec.expand_geometry, codec.is_compact_geometry,
                     codec.validate_geometry_encoding, codec.logical_geometry_view):
        with pytest.raises(ValueError): function(value)


def test_dynamic_catalog_rejected_even_with_valid_digest():
    original = envelope(); compact = codec.compress_geometry(original)
    item = {"world_transform": [[0, 1, 2]]}
    key = hashlib.sha256(canonical(item)).hexdigest()
    compact[codec.CATALOG_KEY][key] = item
    with pytest.raises(ValueError, match="dynamic"):
        codec.expand_geometry(compact)


@pytest.mark.parametrize("cap", ["MAX_INPUT_BYTES", "MAX_EXPANDED_BYTES", "MAX_DEPTH", "MAX_NODES", "MAX_CATALOG_ENTRIES"])
def test_caps_fail_before_expansion_allocation(monkeypatch, cap):
    compact = codec.compress_geometry(envelope())
    monkeypatch.setattr(codec, cap, 1)
    monkeypatch.setattr(codec, "deepcopy", lambda _: pytest.fail("copy before cap validation"))
    with pytest.raises(ValueError): codec.expand_geometry(compact)


def test_reference_expansion_depth_cap(monkeypatch):
    compact = codec.compress_geometry(envelope())
    # Catalog alone and wire references fit, but expanded geometry nesting does not.
    monkeypatch.setattr(codec, "MAX_DEPTH", 5)
    with pytest.raises(ValueError, match="depth"): codec.expand_geometry(compact)


def test_expansion_bomb_seal_cannot_bypass_cap(monkeypatch):
    compact = codec.compress_geometry(envelope())
    compact[codec.SEAL_KEY]["expanded_bytes"] = 1
    monkeypatch.setattr(codec, "MAX_EXPANDED_BYTES", 100)
    with pytest.raises(ValueError, match="byte cap"): codec.expand_geometry(compact)


def test_representative_repeated_geometry_below_350mb():
    # Bounded ~10 MB CPU fixture; actual99 requires a full server benchmark.
    immutable = {"points_local_m": [[i, -0.0, 0.12345678901234568] for i in range(128)],
                 "face_vertex_indices": list(range(128)), "metadata": "x" * 3000}
    original = {"hard_substeps": [{"source_geometry": {"meshes": [immutable] * 12,
        "vertices_world_m": [[i, 0.0, 1.0]], "world_transform": [1.0, i]}} for i in range(108)]}
    compact = codec.compress_geometry(original)
    inline_bytes = len(canonical(original)); compact_bytes = len(canonical(compact))
    assert 5_000_000 < inline_bytes < 15_000_000
    assert compact_bytes < 350_000_000
    assert compact_bytes < inline_bytes / 10
    assert canonical(codec.expand_geometry(compact)) == canonical(original)
    assert compact[codec.SEAL_KEY]["expanded_bytes"] == inline_bytes


def test_exact_repeated_world_arrays_interned_unique_arrays_preserved():
    repeated = [[i, -0.0, 0.12345678901234568] for i in range(64)]
    original = {"hard_substeps": [{"control_step": i, "substep_index": 0,
        "time_s": i * 0.1, "source_geometry": {"vertices_world_m": deepcopy(repeated),
        "world_transform": [1, i]}} for i in range(108)]}
    original["hard_substeps"][-1]["source_geometry"]["vertices_world_m"][0][0] = 999
    compact = codec.compress_geometry(original)
    refs = [row["source_geometry"]["vertices_world_m"] for row in compact["hard_substeps"]]
    assert all(codec.REF_KEY in row for row in refs[:-1])
    assert len({row[codec.REF_KEY] for row in refs[:-1]}) == 1
    assert isinstance(refs[-1], list)
    assert canonical(codec.expand_geometry(compact)) == canonical(original)


def test_nonexpanding_validator_and_logical_view(monkeypatch):
    original = envelope(); compact = codec.compress_geometry(original)
    before = canonical(compact)
    assert canonical(codec.logical_geometry_view(compact)) == canonical(original)
    assert canonical(codec.logical_geometry_view(original)) == canonical(original)
    monkeypatch.setattr(codec, "deepcopy", lambda _: pytest.fail("nonexpanding validator copied"))
    assert codec.validate_geometry_encoding(compact) is None
    assert codec.validate_geometry_encoding(original) is None
    assert codec.is_compact_geometry(compact)
    assert canonical(compact) == before


def test_subtrees_hidden_by_selected_parent_do_not_leave_unused_catalog():
    child = list(range(128))
    original = {"source_geometry": {"shapes": [{"local": child}] * 3, "other": child}}
    compact = codec.compress_geometry(original)
    codec.validate_geometry_encoding(compact)
    assert canonical(codec.expand_geometry(compact)) == canonical(original)


def test_distinct_float_bytes_not_merged():
    negative = [-0.0] * 128
    positive = [0.0] * 128
    original = {"source_geometry": {"arrays": [negative, negative, positive, positive]}}
    compact = codec.compress_geometry(original)
    # Largest repeated eligible records may be selected, but the two signed-zero
    # variants must remain distinct under the expanded canonical seal.
    expanded = codec.expand_geometry(compact)
    assert canonical(expanded) == canonical(original)
    assert canonical(expanded["source_geometry"]["arrays"][0]) != canonical(expanded["source_geometry"]["arrays"][2])


def test_geometry_channel_under_blocked_transform_cannot_smuggle_reference():
    compact = codec.compress_geometry(envelope())
    reference = first_reference(compact["hard_substeps"])
    compact["source_geometry"]["world_transform"] = {"source_geometry": deepcopy(reference)}
    with pytest.raises(ValueError, match="out-of-scope"):
        codec.validate_geometry_encoding(compact)


def test_cycles_and_shared_depth_rejected():
    cycle = {}; cycle["self"] = cycle
    with pytest.raises(ValueError, match="cyclic"): codec.compress_geometry(cycle)
    shared = {"a": list(range(3))}
    nested = shared
    for _ in range(codec.MAX_DEPTH): nested = {"a": nested}
    with pytest.raises(ValueError, match="depth"):
        codec.validate_geometry_encoding({"first": shared, "deep": nested})


def test_numeric_matrix_nonfinite_and_depth_caps(monkeypatch):
    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError, match="finite"):
            codec.validate_geometry_encoding({"cooked_geometry": {"vertices_world_m": [[0, bad, 2]]}})
    monkeypatch.setattr(codec, "MAX_DEPTH", 2)
    with pytest.raises(ValueError, match="depth"):
        codec.validate_geometry_encoding({"source_geometry": [[0, 1, 2]]})


def test_large_numeric_matrix_atomic_candidates_preserve_vertices():
    vertices = [[i, -0.0, 0.12345678901234568] for i in range(4096)]
    original = {"hard_substeps": [{"control_step": i, "cooked_geometry": {
        "vertices_world_m": deepcopy(vertices)}} for i in range(4)]}
    compact = codec.compress_geometry(original)
    assert len(compact[codec.CATALOG_KEY]) == 1
    assert canonical(codec.expand_geometry(compact)) == canonical(original)


def test_consume_exact_reuses_inline_arrays_and_copies_each_reference():
    original = envelope()
    compact = json.loads(canonical(codec.compress_geometry(original)))
    inline = compact["hard_substeps"][0]["source_geometry"]["vertices_world_m"]
    joints = compact["hard_substeps"][0]["joints"]
    catalog = compact[codec.CATALOG_KEY]
    before_catalog = canonical(catalog)
    result = codec.consume_geometry(compact)
    assert result is compact
    assert canonical(result) == canonical(original)
    assert result["hard_substeps"][0]["source_geometry"]["vertices_world_m"] is inline
    assert result["hard_substeps"][0]["joints"] is joints
    assert not codec.RESERVED.intersection(result)
    first = result["hard_substeps"][0]["backend_source_geometry"]["points_local_m"]
    second = result["hard_substeps"][1]["backend_source_geometry"]["points_local_m"]
    assert first is not second and first[0] is not second[0]
    first[0][0] = 999
    assert second[0][0] == 0
    assert canonical(catalog) == before_catalog


@pytest.mark.parametrize("mutation", ["seal", "reference", "digest", "scope"])
def test_consume_validation_failure_does_not_mutate(monkeypatch, mutation):
    compact = codec.compress_geometry(envelope())
    if mutation == "seal": compact[codec.SEAL_KEY]["expanded_bytes"] += 1
    elif mutation == "reference": first_reference(compact["hard_substeps"])[codec.REF_KEY] = "f" * 64
    elif mutation == "digest":
        key = next(iter(compact[codec.CATALOG_KEY]))
        compact[codec.CATALOG_KEY][key] = ["tampered"]
    elif mutation == "scope": compact["actions"] = [deepcopy(first_reference(compact["hard_substeps"]))]
    before = canonical(compact)
    monkeypatch.setattr(codec, "deepcopy", lambda _: pytest.fail("copy before validation completed"))
    with pytest.raises(ValueError): codec.consume_geometry(compact)
    assert canonical(compact) == before


def test_consume_legacy_identity_and_caps_no_mutation(monkeypatch):
    original = envelope(); before = canonical(original)
    assert codec.consume_geometry(original) is original
    assert canonical(original) == before
    compact = codec.compress_geometry(original); before = canonical(compact)
    monkeypatch.setattr(codec, "MAX_EXPANDED_BYTES", 1)
    with pytest.raises(ValueError): codec.consume_geometry(compact)
    assert canonical(compact) == before


def test_consume_numeric_matrix_fastpath_keeps_unique_inline_identity():
    vertices = [[i, -0.0, 0.12345678901234568] for i in range(4096)]
    original = {"hard_substeps": [{"control_step": i, "cooked_geometry": {
        "vertices_world_m": [[x + i, y, z] for x, y, z in vertices]}}
        for i in range(2)]}
    compact = codec.compress_geometry(original)
    assert compact[codec.CATALOG_KEY] == {}
    matrix = compact["hard_substeps"][0]["cooked_geometry"]["vertices_world_m"]
    row = matrix[0]
    assert codec.consume_geometry(compact) is compact
    assert compact["hard_substeps"][0]["cooked_geometry"]["vertices_world_m"] is matrix
    assert matrix[0] is row
    assert canonical(compact) == canonical(original)


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_consume_numeric_fastpath_never_bypasses_validation(bad):
    original = {"source_geometry": {"vertices_world_m": [[0, bad, 2]]}}
    before = repr(original)
    with pytest.raises(ValueError, match="finite"):
        codec.consume_geometry(original)
    assert repr(original) == before


def test_numeric_fastpath_does_not_hide_nested_reference(monkeypatch):
    compact = codec.compress_geometry(envelope())
    ref = deepcopy(first_reference(compact["hard_substeps"]))
    compact["source_geometry"]["world_transform"] = [[0, 1], [ref, 2]]
    before = canonical(compact)
    with pytest.raises(ValueError, match="out-of-scope"):
        codec.consume_geometry(compact)
    assert canonical(compact) == before


def test_numeric_array_predicate_strict_shapes():
    assert codec._numeric_array([[0, -0.0, 1], [2, None, True]])
    assert not codec._numeric_array([[0, 1], [{codec.REF_KEY: "a" * 64}]])
    assert not codec._numeric_array([[0, 1], ["text"]])
    assert not codec._numeric_array(((0, 1), (2, 3)))
    assert not codec._numeric_array([[[0, 1]]])


@pytest.mark.parametrize("node_margin", [0, -1])
def test_expanded_references_charge_exact_logical_nodes(node_margin):
    vertices = [[i, 0.125, -0.0] for i in range(32)]
    original = {"source_geometry": {"arrays": [deepcopy(vertices) for _ in range(3)]}}
    compact = codec.compress_geometry(original)
    assert len(compact[codec.CATALOG_KEY]) == 1
    body = {k: v for k, v in compact.items() if k not in codec.RESERVED}
    assert all(set(ref) == {codec.REF_KEY} for ref in body["source_geometry"]["arrays"])
    raw = canonical(original)
    wire = canonical(compact)
    # Root, geometry mapping, arrays list, then three matrices of 32 rows
    # with three scalars each. Reference wrappers are absent from logical JSON.
    logical_nodes = 3 + 3 * (1 + 32 * (1 + 3))
    limits = codec.validate_transport_limits()
    limits["max_nodes"] = logical_nodes + node_margin
    if node_margin < 0:
        with pytest.raises(ValueError, match="node cap"):
            codec._summary(body, catalog=compact[codec.CATALOG_KEY], expand=True,
                           allow_refs=True, limits=limits)
        with pytest.raises(ValueError, match="node cap"):
            codec.compress_geometry(original, limits=limits)
    else:
        assert codec._summary(body, catalog=compact[codec.CATALOG_KEY], expand=True,
                              allow_refs=True, limits=limits) == (
            hashlib.sha256(raw).hexdigest(), len(raw), set(compact[codec.CATALOG_KEY]))
        bounded = codec.compress_geometry(original, limits=limits)
        assert canonical(bounded) == wire
        assert canonical(codec.expand_geometry(bounded, limits=limits)) == raw
    assert canonical(compact) == wire
    assert canonical(original) == raw


@pytest.mark.parametrize("node_margin", [0, -1])
def test_reference_wrapper_nodes_remain_charged_on_wire(node_margin):
    entry = list(range(128))
    key = hashlib.sha256(canonical(entry)).hexdigest()
    body = {"source_geometry": {codec.REF_KEY: key}}
    raw = canonical(body)
    limits = codec.validate_transport_limits()
    # Root dictionary, reference dictionary, digest string: three wire nodes.
    limits["max_nodes"] = 3 + node_margin
    if node_margin < 0:
        with pytest.raises(ValueError, match="node cap"):
            codec._summary(body, catalog={key: entry}, allow_refs=True, limits=limits)
    else:
        assert codec._summary(body, catalog={key: entry}, allow_refs=True,
                              limits=limits) == (hashlib.sha256(raw).hexdigest(), len(raw), {key})


@pytest.mark.parametrize("entry", [7, []])
def test_terminal_single_node_reference_has_no_premature_cap(entry):
    key = hashlib.sha256(canonical(entry)).hexdigest()
    body = {"source_geometry": {codec.REF_KEY: key}}
    raw = canonical({"source_geometry": entry})
    limits = codec.validate_transport_limits()
    limits["max_nodes"] = 2  # Root plus the terminal single-node replacement.
    assert codec._summary(body, catalog={key: entry}, expand=True, allow_refs=True,
                          limits=limits) == (hashlib.sha256(raw).hexdigest(), len(raw), {key})
    limits["max_nodes"] = 1
    with pytest.raises(ValueError, match="node cap"):
        codec._summary(body, catalog={key: entry}, expand=True, allow_refs=True, limits=limits)


def test_terminal_reference_still_validates_shape_and_resolution():
    entry = []
    key = hashlib.sha256(canonical(entry)).hexdigest()
    limits = codec.validate_transport_limits()
    limits["max_nodes"] = 2
    for ref in ({codec.REF_KEY: key, "extra": 0}, {codec.REF_KEY: "f" * 64}):
        with pytest.raises(ValueError, match="geometry reference"):
            codec._summary({"source_geometry": ref}, catalog={key: entry}, expand=True,
                           allow_refs=True, limits=limits)


@pytest.mark.parametrize("value,observed_nodes", [
    ([0, 1, 2], 4),
    ([[0, 1], [2, 3]], 7),
    ({"a": {"b": 0}, "c": 0}, 4),
])
def test_inspect_node_cap_reports_count_and_effective_explicit_limit(
        monkeypatch, value, observed_nodes):
    limits = codec.validate_transport_limits()
    limits["max_nodes"] = observed_nodes - 1
    # The reported/used limit must be the explicit policy, not the module default.
    monkeypatch.setattr(codec, "MAX_NODES", 1)
    before = canonical(value)
    with pytest.raises(ValueError) as rejected:
        codec._summary(value, limits=limits)
    assert str(rejected.value) == (
        f"geometry codec node cap exceeded: observed_nodes={observed_nodes}, "
        f"max_nodes={observed_nodes - 1}")
    assert limits["max_nodes"] == observed_nodes - 1
    assert canonical(value) == before
    limits["max_nodes"] = observed_nodes
    assert codec._summary(value, limits=limits) == (
        hashlib.sha256(before).hexdigest(), len(before), set())


def test_inspect_node_cap_detail_charges_shared_occurrences(monkeypatch):
    matrix = [[0, 1], [2, 3]]
    value = {"first": matrix, "second": matrix}
    assert value["first"] is value["second"]
    # Root + two occurrences of (matrix + two rows + four scalars).
    observed_nodes = 1 + 2 * (1 + 2 + 4)
    limits = codec.validate_transport_limits()
    limits["max_nodes"] = observed_nodes - 1
    monkeypatch.setattr(codec, "MAX_NODES", 1)
    before = canonical(value)
    with pytest.raises(ValueError) as rejected:
        codec._summary(value, limits=limits)
    assert str(rejected.value) == (
        f"geometry codec node cap exceeded: observed_nodes={observed_nodes}, "
        f"max_nodes={observed_nodes - 1}")
    assert value["first"] is value["second"]
    assert canonical(value) == before
    limits["max_nodes"] = observed_nodes
    assert codec._summary(value, limits=limits) == (
        hashlib.sha256(before).hexdigest(), len(before), set())
