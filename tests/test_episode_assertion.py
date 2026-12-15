"""Assertion-only validation retains full contracts without discarded copies."""
from copy import deepcopy

import pytest

from datafarm.adapters.export.hdf5_episode import episode_arrays
from datafarm.expert import episode as episodes
from datafarm.ir import episode_state as states
from datafarm.kernel import episode_measurements as measurements
from datafarm.kernel.schema import canonical_json_bytes
from test_b_episode_state import state
from test_episode_measurement_assertion import measured_episode


def no_copy(_):
    pytest.fail("assertion/export must not deepcopy the source")


def test_public_state_returns_nested_detached_copy():
    source = state(1)
    before = canonical_json_bytes(source)
    result = states.validate_state(source, node_ids=list(source["entities"]), step=1, dt=.1)
    assert result == source and result is not source
    result["robot"]["q"][0] += 1
    result["entities"]["object.a"]["position_m"][0] += 1
    assert canonical_json_bytes(source) == before
    result_before = canonical_json_bytes(result)
    source["robot"]["dq"][0] += 2
    assert canonical_json_bytes(result) == result_before


def test_state_assertion_no_copy_and_full_validation(monkeypatch):
    source = state(1)
    before = canonical_json_bytes(source)
    monkeypatch.setattr(states, "deepcopy", no_copy)
    assert states.assert_state_valid(source, node_ids=list(source["entities"]), step=1, dt=.1) is None
    assert canonical_json_bytes(source) == before
    source["robot"]["q"][-1] = float("inf")
    with pytest.raises(ValueError):
        states.assert_state_valid(source)


@pytest.mark.parametrize("binary", [False, True])
def test_episode_assertion_and_arrays_no_measurement_copy(tmp_path, monkeypatch, binary):
    source = measured_episode(tmp_path, binary=binary)
    before = canonical_json_bytes(source)
    expected = episode_arrays(deepcopy(source))
    calls = []
    assertion = measurements.assert_measurements_valid

    def checked(value, episode):
        calls.append((value, episode))
        return assertion(value, episode)

    monkeypatch.setattr(measurements, "assert_measurements_valid", checked)
    for module in (episodes, states, measurements):
        monkeypatch.setattr(module, "deepcopy", no_copy)
    assert episodes.assert_episode_valid(source) is None
    actual = episode_arrays(source)
    assert actual == expected
    assert len(calls) == 2
    assert all(value is source["episode_measurements"] and episode is source for value, episode in calls)
    assert canonical_json_bytes(source) == before


@pytest.mark.parametrize("binary", [False, True])
@pytest.mark.parametrize("mutation", ["state_tail", "action_tail", "canonical_tail", "measurement_tail", "geometry"])
def test_invalid_tail_rejected_identically_before_copy(tmp_path, monkeypatch, binary, mutation):
    source = measured_episode(tmp_path, binary=binary)
    if mutation == "state_tail":
        source["state_trace"][-1]["time_s"] = 99
    elif mutation == "action_tail":
        source["actions"][-1]["applied_joint_targets"]["bad"] = float("inf")
    elif mutation == "canonical_tail":
        source.pop("episode_measurements")
        source["extra_tail"] = {"value": object()}
    elif mutation == "measurement_tail":
        source["episode_measurements"]["hard_substeps"][-1]["time_s"] = 99
    elif binary:
        source["episode_measurements"]["geometry_transforms"]["samples"][-1]["geometry_indices"][0] = 999999
    else:
        source["episode_measurements"]["hard_substeps"][-1]["cooked_geometry"]["invalid_tail"] = float("inf")
    monkeypatch.setattr(episodes, "deepcopy", no_copy)
    monkeypatch.setattr(states, "deepcopy", no_copy)
    messages = []
    for validate in (episodes.assert_episode_valid, episodes.validate_episode, episode_arrays):
        with pytest.raises(ValueError) as error:
            validate(source)
        messages.append((type(error.value), str(error.value)))
    assert messages[0] == messages[1] == messages[2]


@pytest.mark.parametrize("binary", [False, True])
@pytest.mark.parametrize("field", ["linear_velocity_m_s", "angular_velocity_rad_s"])
def test_arrays_velocity_vectors_are_detached_in_both_directions(tmp_path, monkeypatch, binary, field):
    source = measured_episode(tmp_path, binary=binary)
    before = canonical_json_bytes(source)
    for module in (episodes, states, measurements):
        monkeypatch.setattr(module, "deepcopy", no_copy)
    result = episode_arrays(source)
    for node in source["setup"]["node_ids"]:
        rows = result["datasets"][f"state/entities/{node}/{field}"][0]
        for index, row in enumerate(rows):
            source_vector = source["state_trace"][index]["entities"][node][field]
            assert row == source_vector and row is not source_vector
            row[0] += 1
    assert canonical_json_bytes(source) == before
    result_before = deepcopy(result)
    for node in source["setup"]["node_ids"]:
        for snapshot in source["state_trace"]:
            snapshot["entities"][node][field][1] += 2
    assert result == result_before
