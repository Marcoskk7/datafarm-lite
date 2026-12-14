"""Small CPU fixtures verify trusted policy propagation, not physics acceptance."""
from copy import deepcopy
import json
import pytest
from datafarm.kernel import measurement_geometry_codec as codec
from datafarm.kernel.measurement_transport import (transport_scope, binding, current_limits,
    require_binding, read_policy, KEY)
from datafarm.kernel.episode_measurements import bind_measurements, validate_sample_clock
from datafarm.expert.episode import validate_episode
from datafarm.judge.episode_input import project_episode, validate_input
from datafarm.adapters.export.hdf5_episode import episode_arrays
from test_episode_measurements_v1 import episode, capture
from test_b_judge_episode import contract


def test_scope_binding_producer_consumers_and_restore(monkeypatch):
    limits = codec.validate_transport_limits()
    ep = episode()
    monkeypatch.setattr(codec, "MAX_NODES", 10)
    with transport_scope(limits):
        ep["setup"].update(binding())
        ep["episode_measurements"] = bind_measurements(ep, capture(), compact_geometry=True)
        validate_episode(ep)
        projected = project_episode(ep)
        validate_input(projected, contract(ep))
        assert episode_arrays(ep)["attrs"][KEY] == binding()[KEY]
        assert projected[KEY] == ep["episode_measurements"]["source_binding"][KEY]
        with transport_scope(None):
            with pytest.raises(ValueError, match="policy binding"):
                validate_episode(ep)
        assert current_limits() == limits
    assert current_limits() is None
    with pytest.raises(ValueError, match="policy binding"):
        project_episode(ep)
    stripped = deepcopy(ep); stripped["setup"].pop(KEY)
    with pytest.raises(ValueError):
        validate_episode(stripped)
    stripped["episode_measurements"]["source_binding"].pop(KEY)
    with pytest.raises(ValueError):
        validate_episode(stripped)


def test_missing_mismatched_and_nested_policy():
    first = codec.validate_transport_limits()
    second = {**first, "max_nodes": first["max_nodes"] + 1}
    assert binding() == {}
    with transport_scope(first):
        with pytest.raises(ValueError, match="policy binding"):
            require_binding({})
        original = binding()
        with transport_scope(second):
            with pytest.raises(ValueError, match="policy binding"):
                require_binding(original)
        require_binding(original)
    assert binding() == {}


def test_inline_measurement_cannot_evade_default_cap(monkeypatch):
    ep = episode(); measured = bind_measurements(ep, capture())
    monkeypatch.setattr(codec, "MAX_NODES", 10)
    with pytest.raises(ValueError, match="node cap"):
        validate_sample_clock(measured, 1, .1)


def test_policy_file_exact_and_no_metadata_authorization(tmp_path):
    path = tmp_path / "policy.json"
    limits = codec.validate_transport_limits()
    path.write_text(json.dumps({"schema": "measurement-transport-limits/1", "limits": limits}))
    assert read_policy(path) == limits
    assert current_limits() is None
    for value in ({"schema": "wrong", "limits": limits}, {"schema": "measurement-transport-limits/1", "limits": limits, "other": 1}):
        path.write_text(json.dumps(value))
        with pytest.raises(ValueError):
            read_policy(path)


def test_judge_transport_is_separate_trusted_payload(monkeypatch):
    from datafarm.judge import execution
    from types import SimpleNamespace
    ep = episode()
    limits = codec.validate_transport_limits()
    observed = []
    def run(*args, **kwargs):
        assert "input" not in kwargs
        value = json.load(kwargs["stdin"])
        observed.append(value)
        return SimpleNamespace(returncode=0, stdout=b'{"ok": false, "error": "fixture stop"}')
    monkeypatch.setattr(execution.subprocess, "run", run)
    with transport_scope(limits):
        ep["setup"].update(binding())
        ep["episode_measurements"] = bind_measurements(ep, capture())
        projected = project_episode(ep)
        result = execution.run_source("def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True})", projected, contract(ep), {})
    assert observed, result
    assert observed[0]["measurement_transport_limits"] == limits
    assert observed[0]["episode"][KEY] == codec.transport_limits_digest(limits)


def test_direct_logical_view_requires_both_bindings():
    from datafarm.judge.episode_input import logical_episode_view, path_exists
    ep = episode(); limits = codec.validate_transport_limits()
    with transport_scope(limits):
        ep["setup"].update(binding())
        ep["episode_measurements"] = bind_measurements(ep, capture(), compact_geometry=True)
        projected = project_episode(ep)
        logical_episode_view(projected)
        for target in ("top", "measurement"):
            broken = deepcopy(projected)
            if target == "top": broken.pop(KEY)
            else: broken["episode_measurements"]["source_binding"].pop(KEY)
            with pytest.raises(ValueError, match="policy binding"):
                logical_episode_view(broken)
            with pytest.raises(ValueError, match="policy binding"):
                path_exists(broken, '["episode_measurements","hard_substeps"]')


def test_worker_without_measurements_still_requires_binding(monkeypatch):
    from datafarm.judge import worker
    monkeypatch.setattr(worker, "resource_limits", lambda *a: None)
    limits = codec.validate_transport_limits()
    payload = {"memory_mb": 256, "timeout_s": 1, "episode": {},
        "source": "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True})",
        "contract": {}, "scene": {}, "measurement_transport_limits": limits}
    with pytest.raises(ValueError, match="policy binding"):
        worker.execute(payload)
    payload["episode"][KEY] = codec.transport_limits_digest(limits)
    assert worker.execute(payload)["success"] is True
    payload["episode"][KEY] = "0" * 64
    with pytest.raises(ValueError, match="policy binding"):
        worker.execute(payload)
