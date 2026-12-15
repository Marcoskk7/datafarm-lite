"""CPU-only integration tests; no physical capture or successful-task claims."""
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest

from b_contract_fixtures import recorder, state
from datafarm.kernel import episode_measurements as measurements
from datafarm.kernel import measurement_geometry_codec as codec
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.store import ArtifactStore, ArtifactIntegrityError
from datafarm.entry.scene_rollout import _preserve_measurement_failure


def fixture(tmp_path, *, binary=True):
    store = ArtifactStore(tmp_path / "store")
    r = recorder(); r.input({}, {}, {}); r.measured(state(1))
    ep = r.finish("timeout", "LOCAL_IK_NONCONVERGENCE")
    raw = {"units": {"length": "m", "angle": "rad", "time": "s"},
           "configured_substeps": 2, "coverage": "complete", "unavailable_reason": None,
           "hard_substeps": [{"control_step": 0, "substep_index": i, "time_s": (i + 1) * .05,
               "sampling": "post_solver_step", "joints": {}, "body_com_world_m": [],
               "contacts": {"coverage": "complete", "rows": []}, "cooked_geometry": {},
               "source_geometry": {}, "backend_source_geometry": {}} for i in range(2)]}
    if binary:
        ep["setup"].update(codec.binary_geometry_binding())
        raw.update(codec.binary_geometry_binding())
        raw["effective_binary_geometry_limits"] = codec.current_binary_geometry_limits()
        entries = {}
        for source in sorted(codec.BINARY_GEOMETRY_SOURCES):
            entry = codec.publish_binary_geometry(store, geometry_source=source,
                source_identity={"source": source, "body_index": 0}, shape_type="mesh",
                vertices_local=np.array([[0., -0., 0.], [1., 0., 0.], [0., 1., 0.]]),
                local_transform=np.eye(4), topology={"triangle_indices": np.array([0, 1, 2])})
            entries[entry["geometry_id"]] = entry
        raw.update(geometry_catalog={"schema": codec.BINARY_GEOMETRY_SCHEMA, "entries": entries},
            geometry_unavailable=[], geometry_transforms=[{
                **{k: row[k] for k in ("control_step", "substep_index", "time_s")},
                "shapes": [{"geometry_id": gid, "body_pose": np.eye(4).tolist(),
                    "shape_transform": np.eye(4).tolist(), "source_mapping": entry["source_identity"]}
                    for gid, entry in entries.items()]} for row in raw["hard_substeps"]])
    if binary:
        for row, transform in zip(raw["hard_substeps"], raw["geometry_transforms"]):
            for source in codec.BINARY_GEOMETRY_SOURCES:
                row[source] = {"availability": "available", "coverage": "complete", "shapes": [
                    {**deepcopy(shape), "availability": "available"} for shape in transform["shapes"]
                    if entries[shape["geometry_id"]]["geometry_source"] == source]}
    return store, ep, raw


def test_bind_verifies_static_once_assert_only_metadata(tmp_path, monkeypatch):
    store, ep, raw = fixture(tmp_path)
    opened = []
    original = store.open_verified_file
    def track(ref):
        opened.append(ref)
        return original(ref)
    monkeypatch.setattr(store, "open_verified_file", track)
    monkeypatch.setattr(codec, "compress_geometry", lambda *_a, **_k: pytest.fail("JSON compression"))
    monkeypatch.setattr(codec, "resolve_binary_geometry_world", lambda *_a, **_k: pytest.fail("world expansion"))
    bound = measurements.bind_measurements(ep, raw, store=store)
    assert bound["profile"] == "episode-measurements/2"
    assert len(opened) == 6  # three distinct source entries, two static arrays each
    monkeypatch.setattr(store, "open_verified_file", lambda *_: pytest.fail("assert read binary"))
    ep["episode_measurements"] = bound
    assert measurements.assert_measurements_valid(bound, ep) is None
    assert ep["termination"]["reason_code"] == "LOCAL_IK_NONCONVERGENCE"
    raw["geometry_transforms"][0]["shapes"].clear()
    assert bound["geometry_transforms"][0]["shapes"]


def test_missing_store_and_missing_binary_reject_at_bind(tmp_path, monkeypatch):
    store, ep, raw = fixture(tmp_path)
    with pytest.raises(ValueError, match="artifact store"):
        measurements.bind_measurements(ep, raw)
    def missing(*_):
        raise ArtifactIntegrityError("missing binary")
    monkeypatch.setattr(store, "open_verified_file", missing)
    with pytest.raises(ArtifactIntegrityError):
        measurements.bind_measurements(ep, raw, store=store)


@pytest.mark.parametrize("mutation", ["tail", "clock", "mapping", "source", "missing_channel", "partial_complete", "diagnostic_clock"])
def test_binary_integrity_rejection(tmp_path, mutation):
    store, ep, raw = fixture(tmp_path)
    if mutation == "tail": raw["geometry_transforms"].pop()
    elif mutation == "clock": raw["geometry_transforms"][1]["time_s"] = .11
    elif mutation == "mapping": raw["geometry_transforms"][1]["shapes"][0]["source_mapping"] = {}
    elif mutation == "source": next(iter(raw["geometry_catalog"]["entries"].values()))["geometry_source"] = "merged"
    elif mutation == "missing_channel": del raw["hard_substeps"][0]["backend_source_geometry"]
    else:
        raw["geometry_unavailable"] = [{"control_step": 0, "substep_index": 0,
            "time_s": .05, "geometry_source": "source_geometry", "source_mapping": {},
            "availability": "unavailable", "reason_code": "BODY_MAPPING_MISSING"}]
        if mutation == "diagnostic_clock":
            raw.update(coverage="partial", unavailable_reason="BODY_MAPPING_MISSING")
            raw["geometry_unavailable"][0]["time_s"] = .3
    with pytest.raises(ValueError): measurements.bind_measurements(ep, raw, store=store)


def test_partial_preserves_unavailable_and_never_promotes(tmp_path):
    store, ep, raw = fixture(tmp_path)
    raw.update(coverage="partial", unavailable_reason="BODY_MAPPING_MISSING")
    raw["geometry_unavailable"] = [{"control_step": 0, "substep_index": 0, "time_s": .05,
        "geometry_source": "source_geometry", "source_mapping": {}, "availability": "unavailable",
        "reason_code": "BODY_MAPPING_MISSING"}]
    # Keep available channel evidence matched; missing shape has a concrete diagnostic.
    shape = raw["geometry_transforms"][0]["shapes"].pop()
    source = raw["geometry_catalog"]["entries"][shape["geometry_id"]]["geometry_source"]
    missing = {"geometry_source": source, "source_mapping": shape["source_mapping"],
               "availability": "unavailable", "reason_code": "BODY_MAPPING_MISSING"}
    raw["hard_substeps"][0][source] = {"availability": "available", "coverage": "partial", "shapes": [missing]}
    raw["geometry_unavailable"].extend([{**missing, "control_step": 0, "substep_index": 0, "time_s": .05},
        {"geometry_source": source, "source_mapping": {}, "availability": "unavailable",
         "reason_code": "GEOMETRY_SOURCE_PARTIAL_OR_EMPTY", "control_step": 0, "substep_index": 0, "time_s": .05}])
    bound = measurements.bind_measurements(ep, raw, store=store)
    assert bound["coverage"] == "partial"
    assert bound["geometry_unavailable"] == raw["geometry_unavailable"]
    measurements.assert_measurements_valid(bound, ep)


def test_empty_partial_catalog_keeps_failed_channels(tmp_path):
    store, ep, raw = fixture(tmp_path)
    raw["geometry_catalog"]["entries"].clear()
    for row in raw["geometry_transforms"]: row["shapes"].clear()
    raw.update(coverage="partial", unavailable_reason="ALL_GEOMETRY_UNAVAILABLE")
    for row in raw["hard_substeps"]:
        for source in codec.BINARY_GEOMETRY_SOURCES:
            row[source] = {"availability": "unavailable", "coverage": "partial", "shapes": []}
            raw["geometry_unavailable"].append({"geometry_source": source, "source_mapping": {},
                "availability": "unavailable", "reason_code": "ALL_GEOMETRY_UNAVAILABLE",
                **{k: row[k] for k in ("control_step", "substep_index", "time_s")}})
    bound = measurements.bind_measurements(ep, raw, store=store)
    assert bound["coverage"] == "partial"


def test_cpu_non_geometry_fixture_uses_current_profile(tmp_path):
    _, ep, raw = fixture(tmp_path, binary=False)
    bound = measurements.bind_measurements(ep, raw)
    assert bound["profile"] == measurements.PROFILE
    measurements.assert_measurements_valid(bound, ep)
    old = deepcopy(bound); old["profile"] = "episode-measurements/1"
    with pytest.raises(ValueError): measurements.assert_measurements_valid(old, ep)


@pytest.mark.parametrize("exported", [True, False])
def test_failure_preserves_unsealed_capture_and_refs_without_retry(tmp_path, exported):
    store, ep, raw = fixture(tmp_path)
    capture = SimpleNamespace(geometry_catalog=raw["geometry_catalog"], rows=raw["hard_substeps"],
        source_geometry={}, backend_identity={}, count=2, reason="BODY_MAPPING_MISSING")
    def forbidden(*_): pytest.fail("export retried")
    capture.export = forbidden
    error = ValueError("binding failed")
    ref = _preserve_measurement_failure(store, capture, ep, error, capture=raw if exported else None)
    saved = store.load(ref)
    assert saved["status"] == "failed" and saved["binary_verified"] is False
    assert saved["episode"]["termination"]["reason_code"] == "LOCAL_IK_NONCONVERGENCE"
    assert saved["capture"]["geometry_catalog"] == raw["geometry_catalog"]
    assert saved["capture"]["hard_substeps"] == raw["hard_substeps"]
    for entry in saved["capture"]["geometry_catalog"]["entries"].values():
        for descriptor in entry["arrays"].values():
            with store.open_verified_file(ArtifactRef.from_dict(descriptor["ref"])) as handle:
                assert handle.read(1)


def test_scene_entry_injects_store_and_preserves_binding_exception():
    # Inspect the actual composition root, not a separate imitation of its call.
    import ast
    import inspect
    from datafarm.entry.scene_rollout import record_scene_episode
    tree = ast.parse(inspect.getsource(record_scene_episode))
    calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)]
    bind = next(node for node in calls if isinstance(node.func, ast.Name)
                and node.func.id == "bind_measurements")
    assert {keyword.arg: ast.unparse(keyword.value) for keyword in bind.keywords} == {"store": "store"}
    source = inspect.getsource(record_scene_episode)
    assert source.index("measurement_capture.store = store") < source.index("measurement_capture.capture_source(")
    blocks = [node for node in ast.walk(tree) if isinstance(node, ast.Try)
              and any(call is bind for call in ast.walk(node))]
    assert any(any(isinstance(node, ast.Raise) and node.cause is not None
                       for node in ast.walk(handler)) for block in blocks for handler in block.handlers)
    assert any(isinstance(node.func, ast.Name) and node.func.id == "_preserve_measurement_failure"
               for node in calls)


def test_failure_preserves_structured_budget_diagnostics(tmp_path):
    store, ep, raw = fixture(tmp_path)
    capture = SimpleNamespace(geometry_catalog=raw["geometry_catalog"], rows=raw["hard_substeps"],
        source_geometry={}, backend_identity={}, count=2, reason=None)
    error = codec.BinaryGeometryError("nodes exceeded", stage="catalog_validation",
        nodes=12, max_nodes=10)
    ref = _preserve_measurement_failure(store, capture, ep, error, capture=raw)
    saved = store.load(ref)
    assert saved["diagnostics"] == error.diagnostics
    assert saved["diagnostics"]["observed_nodes"] == 12
    assert saved["diagnostics"]["max_nodes"] == 10


def test_binary_policy_scope_nested_restore_and_detached():
    original = codec.current_binary_geometry_limits()
    first = {**original, "max_nodes": original["max_nodes"] + 1}
    with codec.binary_geometry_scope(first):
        snapshot = codec.current_binary_geometry_limits(); snapshot["max_nodes"] = 1
        assert codec.current_binary_geometry_limits() == first
        with codec.binary_geometry_scope({**first, "max_nodes": 2}):
            assert codec.current_binary_geometry_limits()["max_nodes"] == 2
        assert codec.current_binary_geometry_limits() == first
    assert codec.current_binary_geometry_limits() == original


@pytest.mark.parametrize("mutation", ["missing", "hash", "snapshot", "larger_snapshot"])
def test_binary_policy_binding_not_metadata_authority(tmp_path, mutation):
    store, ep, raw = fixture(tmp_path)
    bound = measurements.bind_measurements(ep, raw, store=store)
    if mutation == "missing": bound["source_binding"].pop(codec.BINARY_GEOMETRY_POLICY_KEY)
    elif mutation == "hash": bound["source_binding"][codec.BINARY_GEOMETRY_POLICY_KEY] = "f" * 64
    else: bound["effective_binary_geometry_limits"]["max_nodes"] = 1 if mutation == "snapshot" else 10**12
    before = codec.current_binary_geometry_limits()
    with pytest.raises(ValueError): measurements.assert_measurements_valid(bound, ep)
    assert codec.current_binary_geometry_limits() == before


def test_current_scope_enforced_and_policy_mismatch(tmp_path):
    store, ep, raw = fixture(tmp_path)
    bound = measurements.bind_measurements(ep, raw, store=store)
    limits = {**codec.current_binary_geometry_limits(), "max_nodes": 10}
    with codec.binary_geometry_scope(limits):
        with pytest.raises(ValueError, match="policy binding"):
            measurements.assert_measurements_valid(bound, ep)
        ep["setup"].update(codec.binary_geometry_binding())
        raw.update(codec.binary_geometry_binding())
        raw["effective_binary_geometry_limits"] = codec.current_binary_geometry_limits()
        with pytest.raises(codec.BinaryGeometryError) as error:
            measurements.bind_measurements(ep, raw, store=store)
        assert error.value.diagnostics["max_nodes"] == 10
        assert error.value.diagnostics["observed_nodes"] > 10


def test_binary_policy_file_exact_and_duplicate_rejection(tmp_path):
    import json
    path = tmp_path / "policy.json"
    limits = codec.current_binary_geometry_limits()
    value = {"schema": codec.BINARY_GEOMETRY_POLICY_SCHEMA, "limits": limits}
    path.write_text(json.dumps(value), encoding="utf-8")
    assert codec.read_binary_geometry_policy(path) == limits
    for bad in ({**value, "extra": 1}, {**value, "schema": "old"},
                {**value, "limits": {"max_nodes": 1}}, {**value, "limits": {**limits, "max_nodes": True}}):
        path.write_text(json.dumps(bad), encoding="utf-8")
        with pytest.raises(ValueError): codec.read_binary_geometry_policy(path)
    path.write_text('{"schema":"binary-geometry-policy/1","schema":"binary-geometry-policy/1","limits":{}}')
    with pytest.raises(ValueError, match="duplicate"): codec.read_binary_geometry_policy(path)


@pytest.mark.parametrize("mutation", ["drop_transform", "wrong_pose", "drop_channel", "anonymous_missing"])
def test_partial_channel_transform_and_diagnostic_integrity(tmp_path, mutation):
    store, ep, raw = fixture(tmp_path)
    raw.update(coverage="partial", unavailable_reason="MISSING")
    if mutation == "drop_transform": raw["geometry_transforms"][0]["shapes"].pop()
    elif mutation == "wrong_pose": raw["geometry_transforms"][0]["shapes"][0]["body_pose"][0][3] = 9
    elif mutation == "drop_channel": raw["hard_substeps"][0].pop("source_geometry")
    else:
        raw["hard_substeps"][0]["source_geometry"]["shapes"] = [{"availability": "unavailable",
            "geometry_source": "source_geometry", "source_mapping": {}, "reason_code": "MISSING"}]
    with pytest.raises(ValueError): measurements.bind_measurements(ep, raw, store=store)


def test_partial_dropping_both_channel_and_transform_shape_requires_diagnostic(tmp_path):
    store, ep, raw = fixture(tmp_path)
    raw.update(coverage="partial", unavailable_reason="MISSING")
    removed = raw["geometry_transforms"][0]["shapes"].pop()
    source = raw["geometry_catalog"]["entries"][removed["geometry_id"]]["geometry_source"]
    raw["hard_substeps"][0][source]["shapes"] = []
    raw["hard_substeps"][0][source]["coverage"] = "partial"
    channel_diagnostic = {"control_step": 0, "substep_index": 0, "time_s": .05,
        "geometry_source": source, "source_mapping": {}, "availability": "unavailable", "reason_code": "MISSING"}
    raw["geometry_unavailable"] = [channel_diagnostic]
    with pytest.raises(ValueError, match="known geometry shape"):
        measurements.bind_measurements(ep, raw, store=store)
    raw["geometry_unavailable"].append({**channel_diagnostic, "source_mapping": removed["source_mapping"]})
    assert measurements.bind_measurements(ep, raw, store=store)["coverage"] == "partial"


@pytest.mark.parametrize("mutation", ["missing_hash", "wrong_hash", "missing_snapshot", "wrong_snapshot"])
def test_preseal_capture_policy_must_match_not_silently_overwritten(tmp_path, mutation):
    store, ep, raw = fixture(tmp_path)
    if mutation == "missing_hash": raw.pop(codec.BINARY_GEOMETRY_POLICY_KEY)
    elif mutation == "wrong_hash": raw[codec.BINARY_GEOMETRY_POLICY_KEY] = "f" * 64
    elif mutation == "missing_snapshot": raw.pop("effective_binary_geometry_limits")
    else: raw["effective_binary_geometry_limits"]["max_nodes"] += 1
    before = deepcopy(raw)
    with pytest.raises(ValueError, match="policy"):
        measurements.bind_measurements(ep, raw, store=store)
    assert raw == before


def test_cpu_capture_has_no_binary_policy_fields_even_with_setup_policy(tmp_path):
    _, ep, raw = fixture(tmp_path, binary=False)
    ep["setup"].update(codec.binary_geometry_binding())
    bound = measurements.bind_measurements(ep, raw)
    assert codec.BINARY_GEOMETRY_POLICY_KEY not in bound
    assert codec.BINARY_GEOMETRY_POLICY_KEY not in bound["source_binding"]
    assert "effective_binary_geometry_limits" not in bound
    measurements.assert_measurements_valid(bound, ep)


def test_binary_fixture_current_hashes_are_content_bound(tmp_path):
    from datafarm.kernel.io import sha256_json
    store, ep, raw = fixture(tmp_path)
    before = deepcopy(raw)
    bound = measurements.bind_measurements(ep, raw, store=store)
    assert raw == before
    assert bound["source_episode_sha256"] == measurements.episode_digest(ep)
    assert bound["trace_sha256"] == measurements.trace_digest(ep)
    assert sha256_json(bound) == "afe8aec6de1a6c7c57de698ba64599d7bb307f42a7e3ee3cad7e6fc7968157bd"


def test_bound_top_level_policy_hash_tamper_rejected(tmp_path):
    store, ep, raw = fixture(tmp_path)
    bound = measurements.bind_measurements(ep, raw, store=store)
    bound[codec.BINARY_GEOMETRY_POLICY_KEY] = "f" * 64
    with pytest.raises(ValueError, match="policy binding"):
        measurements.assert_measurements_valid(bound, ep)
