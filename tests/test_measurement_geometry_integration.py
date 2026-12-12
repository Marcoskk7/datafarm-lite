"""Compact geometry keeps measured source binding and legacy Judge paths."""
from copy import deepcopy
import pytest
from datafarm.kernel.episode_measurements import bind_measurements, validate_measurements
from datafarm.kernel.measurement_geometry_codec import expand_geometry, compress_geometry
from datafarm.kernel.io import canonical_json_bytes
from datafarm.judge.episode_input import project_episode, path_exists, evidence_path, validate_input
from datafarm.judge.execution import run_source
from test_episode_measurements_v1 import episode, capture
from test_b_judge_episode import contract


def measured():
    ep = episode(); raw = capture()
    for i, row in enumerate(raw["hard_substeps"]):
        row["cooked_geometry"] = {"availability": "available", "coverage": "complete",
            "shapes": [{"node_id": "object.a", "vertices_world_m": [[j, -0.0, 1.0] for j in range(100)],
                        "position_m": [i, 0, 0]}]}
    return ep, raw


def test_compact_bind_projection_and_full_logical_contract():
    ep, raw = measured()
    inline = bind_measurements(ep, raw)
    compact = bind_measurements(ep, raw, compact_geometry=True)
    assert canonical_json_bytes(expand_geometry(compact)) == canonical_json_bytes(inline)
    ep["episode_measurements"] = compact
    assert validate_measurements(compact, ep) == compact
    projection = project_episode(ep)
    assert projection["episode_measurements"] == compact
    field = evidence_path(["episode_measurements", "hard_substeps", "cooked_geometry", "shapes", "vertices_world_m"])
    assert path_exists(projection, field)
    c = contract(ep)
    assert field in c["observations"]["available_fields"]
    assert not any("geometry_catalog" in f or "$geometry_ref" in f for f in c["observations"]["available_fields"])
    c["conditions"][0]["evidence_fields"] = [field]
    assert validate_input(projection, c) == projection
    source = "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': all(len(r['cooked_geometry']['shapes'][0]['vertices_world_m']) == 100 for r in episode['episode_measurements']['hard_substeps'])}, {}, 'geometry')"
    verdict = run_source(source, projection, c, {})
    assert verdict["outcome"] == "success", verdict


def test_compact_tamper_rejected_before_judge():
    ep, raw = measured(); ep["episode_measurements"] = bind_measurements(ep, raw, compact_geometry=True)
    c = contract(ep); projected = project_episode(ep)
    catalog = projected["episode_measurements"]["geometry_catalog"]
    next(iter(catalog.values())).append([999, 1, 2])
    with pytest.raises(ValueError): validate_input(projected, c)


def test_legacy_hash_unchanged_and_explicit_option():
    ep, raw = measured(); before = canonical_json_bytes(raw)
    inline = bind_measurements(ep, raw)
    assert "geometry_encoding" not in inline
    assert canonical_json_bytes(raw) == before
    with pytest.raises(ValueError): bind_measurements(ep, raw, compact_geometry=1)


def test_codec_is_part_of_the_frozen_judge_runtime():
    from datafarm.judge.compiler import runtime_dependencies
    paths = {p.name for p in runtime_dependencies()}
    assert "measurement_geometry_codec.py" in paths
    assert "episode_measurements.py" in paths


def test_inline_geometry_paths_are_also_discovered():
    ep, raw = measured(); ep["episode_measurements"] = bind_measurements(ep, raw)
    c = contract(ep)
    field = evidence_path(["episode_measurements", "hard_substeps", "cooked_geometry", "shapes", "vertices_world_m"])
    assert field in c["observations"]["available_fields"]


def test_compact_metadata_stripping_cannot_masquerade_as_inline():
    ep, raw = measured(); compact = bind_measurements(ep, raw, compact_geometry=True)
    for key in ("geometry_encoding", "geometry_catalog", "geometry_codec"):
        altered = deepcopy(compact); altered.pop(key)
        with pytest.raises(ValueError): validate_measurements(altered, ep)


def test_all_headers_stripped_rejected_as_malformed_legacy():
    ep, raw = measured(); compact = bind_measurements(ep, raw, compact_geometry=True)
    for key in ("geometry_encoding", "geometry_catalog", "geometry_codec"):
        compact.pop(key)
    with pytest.raises(ValueError): validate_measurements(compact, ep)
    ep["episode_measurements"] = compact
    with pytest.raises(ValueError): project_episode(ep)


def test_transport_cap_precedes_logical_expansion(monkeypatch):
    from datafarm.judge import execution
    ep, raw = measured(); ep["episode_measurements"] = bind_measurements(ep, raw, compact_geometry=True)
    c = contract(ep); projection = project_episode(ep)
    monkeypatch.setattr(execution, "worker_limits", lambda: (1, 3072))
    monkeypatch.setattr(execution, "validate_episode", lambda *a: pytest.fail("expanded before cap"))
    source = "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'geometry')"
    assert run_source(source, projection, c, {})["outcome"] == "error"


def test_state_path_does_not_expand_geometry(monkeypatch):
    from datafarm.judge import episode_input
    ep, raw = measured(); ep["episode_measurements"] = bind_measurements(ep, raw, compact_geometry=True)
    projection = project_episode(ep)
    monkeypatch.setattr(episode_input, "logical_episode_view", lambda *a: pytest.fail("unrelated path expanded"))
    assert path_exists(projection, evidence_path(["state_trace", "entities", "object.a", "position_m"]))


@pytest.mark.parametrize("status", ["error", "timeout", "failed", "aborted"])
@pytest.mark.parametrize("diagnostic", [False, True])
def test_over_cap_keeps_recorded_classification(monkeypatch, status, diagnostic):
    from datafarm.judge import execution
    from test_b_judge_episode import seal_fixture
    ep = episode(); ep["termination"]["status"] = status
    ep["termination"]["reason_code"] = "ORIGINAL_REASON"; seal_fixture(ep)
    c = contract(ep); projection = project_episode(ep)
    monkeypatch.setattr(execution, "worker_limits", lambda: (1, 3072))
    monkeypatch.setattr(execution, "validate_episode", lambda *a: pytest.fail("expanded before cap"))
    source = "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'geometry')"
    verdict = run_source(source, projection, c, {}, diagnose_execution=diagnostic)
    if status == "aborted": assert verdict["outcome"] == "aborted"
    else: assert verdict["reason_code"] == "EXECUTION_" + status.upper() + ":ORIGINAL_REASON"
    assert "worker input limit" in verdict["metrics"]["execution_diagnostics"]["reason_code"]
