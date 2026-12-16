"""Pure host fixtures: no simulator/API, receipts are not task-success evidence."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from datafarm.simulation.tcp_control import ControlFault
from tests.test_cap_speed_mode import service


@pytest.fixture
def motion():
    s = service()
    h = s.host
    h.run_id = "public-dev-fixture"
    h.recorder = SimpleNamespace(setup={"episode_id": "fixture-episode"})
    h.arm = 0.0
    h.cancel_flag = False
    h.cancelled = lambda: h.cancel_flag
    h.begin = lambda names: {n: h.width if n == "master_joint" else h.arm for n in names}
    original_observe = h.observe

    def observe():
        state = original_observe()
        state["q"][2] = h.arm
        h.latest_observation = deepcopy(state)
        return state

    def step(targets, event):
        h.step_attempts += 1
        h.control_step += 1
        h.targets.append(deepcopy(targets))
        h.step_events.append(deepcopy(event))
        h.width = targets.get("master_joint", h.width)
        h.arm = targets.get("arm_joint", h.arm)
        return observe()

    h.observe, h.step = observe, step
    h.resolve_pose = lambda p: p
    s.backend.compute = lambda reference, mode: {"arm_joint": .01}
    h.govern_targets = lambda targets, state, linear, angular, speeds: (
        deepcopy(targets), {"cost": {"shadow_substeps": 8}, "rejection_causes": []})
    return s


def invoke(s, mode):
    if mode == "tcp":
        return s.move_tcp({"target_pose": s.host.observe()["tcp"]})
    return s.move_gripper({"width_m": .004})


def results(s):
    return [e for e in s.host.events if e["kind"] == "control_attempt_result"]


@pytest.mark.parametrize("mode", ["tcp", "gripper"])
def test_receipts_bind_identity_raw_states_and_real_steps(motion, mode):
    s = motion
    profile = s.profile.to_dict()
    r = invoke(s, mode)
    assert r["status"] == "completed"
    inputs = [e for e in s.host.events if e["kind"] == "control_attempt_input"]
    outputs = results(s)
    assert len(inputs) == len(outputs) == s.host.control_step
    assert len({e["attempt_id"] for e in outputs}) == len(outputs)
    for i, (a, b) in enumerate(zip(inputs, outputs)):
        assert a["attempt_id"] == b["attempt_id"]
        assert b["run_id"] == "public-dev-fixture" and b["episode_id"] == "fixture-episode"
        assert b["call_id"] == r["call_id"] and b["action_index"] == i
        assert b["start_step"] == i and b["end_step"] == i+1
        assert b["applied"] is True and b["error_code"] is None
        assert b["raw_pre"] is not None and b["raw_post"] is not None
        assert b["prediction"]["cost"]["shadow_substeps"] == 8
    assert not hasattr(s.host, "control_prediction_deadline")
    assert s.profile.to_dict() == profile


@pytest.mark.parametrize("mode", ["tcp", "gripper"])
@pytest.mark.parametrize("failure", ["CANCELLED", "WALL_TIME_LIMIT"])
def test_prediction_return_rechecked_before_any_real_step(motion, mode, failure, monkeypatch):
    s = motion
    clock = [10.0]
    monkeypatch.setattr("datafarm.simulation.tcp_control.time.monotonic", lambda: clock[0])
    s.host.control_prediction_deadline = 99.0
    seen = []

    def predict(targets, state, linear, angular, speeds):
        seen.append(s.host.control_prediction_deadline)
        if failure == "CANCELLED":
            s.host.cancel_flag = True
        else:
            clock[0] = 20.0
        return targets, {"cost": {"shadow_substeps": 8}}

    s.host.govern_targets = predict
    r = invoke(s, mode)
    assert seen == [15.0]
    assert r["reason_code"] == failure
    assert r["status"] == ("aborted" if failure == "CANCELLED" else "timeout")
    assert s.host.step_attempts == s.host.control_step == 0
    assert not s.host.targets and not s.host.held
    e, = results(s)
    assert e["applied"] is False and e["raw_post"] is None
    assert e["failure_stage"] == "pre_apply" and e["error_code"] == failure
    assert s.host.control_prediction_deadline == 99.0


@pytest.mark.parametrize("mode", ["tcp", "gripper"])
@pytest.mark.parametrize("code", ["JOINT_LIMIT", "SPEED_LIMIT", "GRIPPER_CONTROL_ERROR"])
def test_postcheck_failures_keep_applied_receipt_and_raw_readback(motion, mode, code):
    s = motion
    if code == "GRIPPER_CONTROL_ERROR":
        def bad(*args):
            raise ControlFault(code)
        s._check_gripper_speed = bad
        if mode == "tcp":
            mode = "combined"
    else:
        check = s._state
        def bad(state, speeds):
            if s.host.control_step:
                raise ControlFault(code)
            return check(state, speeds)
        s._state = bad
    r = (s.move_tcp({"target_pose": s.host.observe()["tcp"], "gripper": {"width_m": .004}})
         if mode == "combined" else invoke(s, mode))
    assert r["reason_code"] == code and s.host.control_step == 1
    e, = results(s)
    assert e["applied"] is True and e["failure_stage"] == "postcheck"
    assert e["raw_post"] == s.host.observe() and e["error_code"] == code
    if mode != "gripper":
        assert r["after"] == e["raw_post"]
    else:
        assert r["width_m"] == e["raw_post"]["gripper"]["width_m"]


@pytest.mark.parametrize("mode", ["tcp", "gripper"])
@pytest.mark.parametrize("code", ["CONTROL_SPEED_UNACHIEVABLE", "CONTROL_POSITION_UNACHIEVABLE",
                                    "CONTROL_PREDICTION_NUMERICAL_ERROR"])
def test_prediction_rejection_has_unapplied_attempt_not_skipped_success(motion, mode, code):
    s = motion
    def reject(*args):
        raise ControlFault(code)
    s.host.govern_targets = reject
    r = invoke(s, mode)
    assert r["status"] == "error" and r["reason_code"] == code
    assert s.host.step_attempts == 0 and not s.host.targets
    e, = results(s)
    assert e["applied"] is False and e["failure_stage"] == "prediction"
    assert e["error_code"] == code and e["requested_targets"]
    assert not hasattr(s.host, "control_prediction_deadline")


@pytest.mark.parametrize("mode", ["gripper", "combined"])
def test_gripper_prediction_covers_original_arm_and_master_limits(motion, mode):
    s = motion
    seen = []
    def predict(targets, state, linear, angular, speeds):
        seen.append((deepcopy(targets), deepcopy(speeds), linear, angular))
        return targets, {"rejection_causes": [], "cost": {"shadow_substeps": 8}}
    s.host.govern_targets = predict
    r = (s.move_tcp({"target_pose": s.host.observe()["tcp"], "gripper": {"width_m": .004}})
         if mode == "combined" else invoke(s, mode))
    assert r["status"] == "completed"
    assert seen
    for targets, speeds, linear, angular in seen:
        assert set(targets) == set(speeds) == {"arm_joint", "master_joint"}
        assert speeds["arm_joint"] == s._joint_speeds["arm_joint"]
        assert speeds["master_joint"] == .02
        assert linear == s.profile.max_linear_speed_m_s
        assert angular == s.profile.max_angular_speed_rad_s


@pytest.mark.parametrize("mode", ["tcp", "gripper"])
def test_unknown_host_step_does_not_fabricate_post_state(motion, mode):
    s = motion
    def broken(targets, event):
        s.host.step_attempts += 1
        s.host.step_outcome_unknown = True
        raise ControlFault("SIMULATION_ERROR")
    s.host.step = broken
    r = invoke(s, mode)
    assert r["reason_code"] == "SIMULATION_ERROR"
    e, = results(s)
    assert e["applied"] is None and e["raw_post"] is None
    assert e["step_outcome_unknown"] and e["step_called"]


def test_result_sink_failure_is_not_reported_as_completed(motion):
    s = motion
    emit = s.host.emit
    def broken(event):
        if event["kind"] == "control_attempt_result":
            raise OSError("fixture sink unavailable")
        emit(event)
    s.host.emit = broken
    r = invoke(s, "tcp")
    assert r["status"] == "error" and r["reason_code"] == "EVENT_SINK_ERROR"
    assert s.host.control_step == 1
    assert r["after"] == s.host.observe()


@pytest.mark.parametrize("mode", ["tcp", "gripper"])
def test_existing_stricter_deadline_is_restored_and_enforced(motion, mode, monkeypatch):
    s = motion
    clock = [10.0]
    monkeypatch.setattr("datafarm.simulation.tcp_control.time.monotonic", lambda: clock[0])
    s.host.control_prediction_deadline = 11.0
    def predict(targets, *args):
        assert s.host.control_prediction_deadline == 11.0
        clock[0] = 12.0
        return targets, {}
    s.host.govern_targets = predict
    r = invoke(s, mode)
    assert r["reason_code"] == "WALL_TIME_LIMIT" and s.host.step_attempts == 0
    assert s.host.control_prediction_deadline == 11.0


@pytest.mark.parametrize("mode", ["tcp", "gripper"])
def test_unknown_refresh_after_clock_advance_stays_unknown(motion, mode):
    s = motion
    def broken(targets, event):
        s.host.step_attempts += 1
        s.host.control_step += 1
        s.host.latest_observation = s.host.observe()
        s.host.step_outcome_unknown = True
        raise ControlFault("SIMULATION_ERROR")
    s.host.step = broken
    r = invoke(s, mode)
    e, = results(s)
    assert r["reason_code"] == "SIMULATION_ERROR"
    assert e["applied"] is None and e["raw_post"] is not None
    assert e["applied_targets"] is None


def test_governed_gripper_reference_not_ungoverned_reference_drives_settle(motion):
    s = motion
    def clamp(targets, *args):
        return {**targets, "master_joint": 0.0}, {"cost": {"shadow_substeps": 8}}
    s.host.govern_targets = clamp
    r = s.move_gripper({"width_m": .004})
    assert r["status"] == "timeout" and r["reason_code"] == "GRIPPER_NONCONVERGENCE"
    assert s.host.targets and all(t["master_joint"] == 0.0 for t in s.host.targets)
    assert all(e["applied_targets"]["master_joint"] == 0.0 for e in results(s))


@pytest.mark.parametrize("failure", ["CANCELLED", "WALL_TIME_LIMIT"])
def test_deadline_rechecked_after_diagnostic_target_readback(motion, failure, monkeypatch):
    s = motion
    clock = [10.0]
    monkeypatch.setattr("datafarm.simulation.tcp_control.time.monotonic", lambda: clock[0])
    begin = s.host.begin
    predicted = [False]
    def predict(targets, *args):
        predicted[0] = True
        return targets, {}
    def delayed_begin(names):
        if predicted[0]:
            if failure == "CANCELLED":
                s.host.cancel_flag = True
            else:
                clock[0] = 20.0
        return begin(names)
    s.host.begin = delayed_begin
    s.host.govern_targets = predict
    r = invoke(s, "tcp")
    assert r["reason_code"] == failure and s.host.step_attempts == 0
    e, = results(s)
    assert e["applied"] is False and e["applied_targets"] is None
    assert e["governed_targets"] is not None
