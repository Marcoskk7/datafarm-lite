"""Projection stays detached without making a discarded complete Episode copy."""
from copy import deepcopy

from datafarm.judge import episode_input, protocol
from test_b_judge_episode import data


def test_projection_does_not_mutate_or_alias_source():
    source = data()
    before = deepcopy(source)
    result = episode_input.project_episode(source)
    assert source == before
    result["state_trace"][0]["entities"]["object.a"]["position_m"][0] = 100
    result["actions"].clear()
    result["events"].append({"test": True})
    assert source == before


def test_projection_does_not_copy_full_episode(monkeypatch):
    source = data()
    real = episode_input.deepcopy
    copied = []

    def copy(value):
        assert value is not source
        copied.append(value)
        return real(value)

    from datafarm.expert import episode as measured

    def forbidden(value):
        raise AssertionError("discarded complete Episode copy")

    monkeypatch.setattr(measured, "deepcopy", forbidden)
    monkeypatch.setattr(episode_input, "deepcopy", copy)
    result = episode_input.project_episode(source)
    assert copied
    assert protocol.canonical(result) == protocol.canonical(episode_input.project_episode(source))


def test_measurement_projection_hash_and_detachment():
    from test_episode_measurements_v1 import episode, capture
    from datafarm.kernel.episode_measurements import bind_measurements
    from datafarm.kernel.io import sha256_json
    source = episode()
    source["episode_measurements"] = bind_measurements(source, capture())
    before = deepcopy(source)
    result = episode_input.project_episode(source)
    assert result["episode_measurements_sha256"] == sha256_json(source["episode_measurements"])
    assert result["episode_measurements"] == source["episode_measurements"]
    result["episode_measurements"]["source_binding"]["test"] = True
    assert source == before


def test_projection_canonical_matches_detached_validation_path(monkeypatch):
    from test_episode_measurements_v1 import episode, capture
    from datafarm.kernel.episode_measurements import bind_measurements
    from datafarm.expert.episode import validate_episode
    source = episode()
    source["episode_measurements"] = bind_measurements(source, capture())
    actual = episode_input.project_episode(source)
    # Historical validation returned a detached full Episode. Feeding that
    # same validated copy must produce exactly the same projection bytes.
    expected = episode_input.project_episode(validate_episode(source))
    assert protocol.canonical(actual) == protocol.canonical(expected)


def test_projected_portability_validation_remains_enforced(monkeypatch):
    import pytest
    source = data()
    # Isolate the final projection guard; production first validates the full
    # source as well. No secret or non-string key can enter a projection.
    monkeypatch.setattr(episode_input, "assert_episode_valid", lambda value: None)
    source["events"].append({"password": "not-a-real-credential"})
    with pytest.raises(ValueError):
        episode_input.project_episode(source)
