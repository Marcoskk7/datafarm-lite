"""Current binary geometry keeps source binding and explicit metadata evidence."""
from copy import deepcopy
import pytest
from datafarm.kernel.episode_measurements import bind_measurements, validate_measurements
from datafarm.kernel.io import canonical_json_bytes
from datafarm.judge.episode_input import project_episode, path_exists, evidence_path, validate_input
from datafarm.judge.execution import run_source
from test_episode_measurements_v1 import episode, capture
from test_b_judge_episode import contract


def measured(tmp_path):
    from test_binary_measurement_callers import fixture
    store, ep, raw = fixture(tmp_path)
    ep["episode_measurements"] = bind_measurements(ep, raw, store=store)
    return store, ep, raw


def test_binary_bind_projection_and_logical_contract(tmp_path):
    store, ep, raw = measured(tmp_path)
    bound = ep["episode_measurements"]
    assert validate_measurements(bound, ep) == bound
    projection = project_episode(ep)
    assert projection["episode_measurements"] == bound
    field = evidence_path(["episode_measurements", "geometry_transforms", "samples", "geometry_indices"])
    assert path_exists(projection, field)
    c = contract(ep)
    assert field in c["observations"]["available_fields"]
    c["conditions"][0]["evidence_fields"] = [field]
    assert validate_input(projection, c) == projection
    source = "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': all(len(r['geometry_indices']) == 3 for r in episode['episode_measurements']['geometry_transforms']['samples'])}, {}, 'geometry')"
    # The preserved task failure is never replaced by a successful predicate.
    verdict = run_source(source, projection, c, {}, diagnose_execution=True)
    assert verdict["reason_code"] == "EXECUTION_TIMEOUT:LOCAL_IK_NONCONVERGENCE"


def test_binary_tamper_rejected_before_judge(tmp_path):
    _, ep, _ = measured(tmp_path)
    c = contract(ep); projected = project_episode(ep)
    next(iter(projected["episode_measurements"]["geometry_catalog"]["entries"].values()))["geometry_hash"] = "f" * 64
    with pytest.raises(ValueError): validate_input(projected, c)


def test_binary_hash_binding_and_source_unchanged(tmp_path):
    store, ep, raw = measured(tmp_path); before = canonical_json_bytes(raw)
    bound = bind_measurements(ep, raw, store=store)
    assert "geometry_encoding" not in bound
    assert canonical_json_bytes(raw) == before
    altered = deepcopy(bound); altered["source_episode_sha256"] = "f" * 64
    with pytest.raises(ValueError): validate_measurements(altered, ep)


def test_codec_is_part_of_the_frozen_judge_runtime():
    from datafarm.judge.compiler import runtime_dependencies
    paths = {p.name for p in runtime_dependencies()}
    assert "measurement_geometry_codec.py" in paths
    assert "episode_measurements.py" in paths


def test_binary_metadata_paths_not_world_evidence(tmp_path):
    _, ep, _ = measured(tmp_path)
    c = contract(ep)
    field = evidence_path(["episode_measurements", "geometry_transforms", "samples", "geometry_indices"])
    assert field in c["observations"]["available_fields"]
    assert not path_exists(project_episode(ep), evidence_path(
        ["episode_measurements", "hard_substeps", "cooked_geometry", "shapes", "vertices_world_m"]))


@pytest.mark.parametrize("key", ["geometry_catalog", "geometry_transforms", "geometry_unavailable"])
def test_binary_metadata_stripping_cannot_masquerade_as_plain(tmp_path, key):
    _, ep, _ = measured(tmp_path)
    altered = deepcopy(ep["episode_measurements"]); altered.pop(key)
    with pytest.raises(ValueError): validate_measurements(altered, ep)
    ep["episode_measurements"] = altered
    with pytest.raises(ValueError): project_episode(ep)


def test_transport_cap_precedes_logical_expansion(tmp_path, monkeypatch):
    from datafarm.judge import execution
    _, ep, _ = measured(tmp_path)
    c = contract(ep); projection = project_episode(ep)
    monkeypatch.setattr(execution, "worker_limits", lambda: (1, 3072))
    monkeypatch.setattr(execution, "validate_episode", lambda *a: pytest.fail("expanded before cap"))
    source = "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'geometry')"
    assert run_source(source, projection, c, {})["outcome"] == "error"


def test_state_path_does_not_expand_geometry(tmp_path, monkeypatch):
    from datafarm.judge import episode_input
    _, ep, _ = measured(tmp_path)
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
