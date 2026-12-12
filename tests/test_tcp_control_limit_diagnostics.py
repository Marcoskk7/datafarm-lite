"""CPU-only diagnostics regressions; replayed values do not certify Isaac physics.

Episode82 q values and master bounds come from external receipts 384/423.
Follower/arm bounds below are explicit fixture choices, not verified runtime bounds.
"""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from datafarm.simulation.robot_binding import BindingError, bind_robot, discover_urdf, validate_targets
from datafarm.simulation.tcp_control import ControlFault, ControlProfile, TCPMotionService

NAMES = ["left_joint3", "left_g2_joint", "left_g2_left_joint", "left_g2_right_joint"]
PRE = [-0.012744581326842308, 9.732224981462423e-8,
       6.359238113873289e-8, 7.230220688825284e-8]
POST = [-0.013364855200052261, -2.022866283368785e-7,
        -8.138189514284022e-6, 1.5974028428900056e-5]


@pytest.fixture
def motion():
    source = b'''<robot name="diagnostic-fixture">
<link name="base"/><link name="arm"/><link name="master"/><link name="left"/><link name="right"/>
<joint name="left_joint3" type="revolute"><parent link="base"/><child link="arm"/><limit lower="-1" upper="1" velocity="2" effort="5"/></joint>
<joint name="left_g2_joint" type="prismatic"><parent link="arm"/><child link="master"/><limit lower="0" upper="0.072" velocity="0.2" effort="5"/></joint>
<joint name="left_g2_left_joint" type="prismatic"><parent link="master"/><child link="left"/><limit lower="0" upper="0.036" velocity="0.1" effort="5"/><mimic joint="left_g2_joint" multiplier="0.5"/></joint>
<joint name="left_g2_right_joint" type="prismatic"><parent link="master"/><child link="right"/><limit lower="0" upper="0.036" velocity="0.1" effort="5"/><mimic joint="left_g2_joint" multiplier="0.5"/></joint>
</robot>'''
    binding = bind_robot(discover_urdf(source), joint_names=NAMES)
    profile = ControlProfile(
        dt_s=1/120, bandwidth_s_inv=80, damping=.04,
        max_linear_speed_m_s=.15, max_angular_speed_rad_s=1.5,
        joint_speed_limits={NAMES[0]: 1.2}, position_tolerance_m=.004,
        orientation_tolerance_rad=.08, settle_steps=12, max_control_steps=240,
        max_total_control_steps=16000, max_calls=104, max_wall_time_s=240,
        measured_joint_position_slop=1e-7)
    host = SimpleNamespace(control_step=1, events=[])
    host.emit = lambda event: host.events.append(deepcopy(event))
    backend = SimpleNamespace(joint_names=[NAMES[0]], joint_speed_limits={NAMES[0]: 2},
                              manifest={"sha256": "b"*64})
    return TCPMotionService(binding, backend, host, profile)


def state(q):
    return {"joint_names": NAMES[:], "q": list(q), "dq": [0.]*4,
            "tcp": {"frame_id": "world", "position_m": [0., 0., 0.],
                    "quaternion_xyzw": [0., 0., 0., 1.]}}


def test_episode82_values_preserve_first_event_and_expose_follower(motion):
    before, after = state(PRE), state(POST)
    original = deepcopy(after)
    assert motion._state(before, motion._joint_speeds) is before
    with pytest.raises(ControlFault, match="^JOINT_LIMIT$"):
        motion._state(after, motion._joint_speeds)
    assert motion.host.events == [
        {"kind": "measured_joint_position_limit", "control_step": 1,
         "joint": NAMES[1], "measured": POST[1], "lower_limit": 0.,
         "upper_limit": .072, "measured_slop": 1e-7},
        {"kind": "measured_joint_position_limit", "control_step": 1,
         "joint": NAMES[2], "measured": POST[2], "lower_limit": 0.,
         "upper_limit": .036, "measured_slop": 1e-7},
    ]
    assert after == original


def test_all_lower_and_upper_violations_in_binding_order(motion):
    observed = state([-1.01, -.001, -.002, .037])
    with pytest.raises(ControlFault, match="^JOINT_LIMIT$"):
        motion._state(observed, motion._joint_speeds)
    assert [e["joint"] for e in motion.host.events] == NAMES
    assert [e["measured"] for e in motion.host.events] == observed["q"]


@pytest.mark.parametrize("q", [[0., -1e-7, -5e-8, .036+1e-7], PRE])
def test_slop_inclusive_preserves_raw_and_emits_nothing(motion, q):
    observed = state(q)
    original = deepcopy(observed)
    assert motion._state(observed, motion._joint_speeds) is observed
    assert observed == original
    assert motion.host.events == []


@pytest.mark.parametrize("target", [-5e-8, POST[1]])
def test_measured_slop_never_allows_negative_master_command(motion, target):
    with pytest.raises(BindingError, match="Target exceeds authored position limit"):
        validate_targets(motion.binding, {NAMES[1]: target})
    assert motion.host.events == []


def test_earlier_speed_fault_keeps_original_priority(motion):
    observed = state(POST)
    observed["dq"][0] = 1.21
    with pytest.raises(ControlFault, match="^SPEED_LIMIT$"):
        motion._state(observed, motion._joint_speeds)
    assert [e["kind"] for e in motion.host.events] == ["measured_speed_limit"]


def test_position_fault_still_precedes_same_joint_speed_fault(motion):
    observed = state([-1.01, *POST[1:]])
    observed["dq"][0] = 1.21
    with pytest.raises(ControlFault, match="^JOINT_LIMIT$"):
        motion._state(observed, motion._joint_speeds)
    assert [e["joint"] for e in motion.host.events] == NAMES[:3]
    assert all(e["kind"] == "measured_joint_position_limit" for e in motion.host.events)


def test_nonfinite_state_still_rejected_before_limit_events(motion):
    observed = state(POST)
    observed["q"][-1] = float("nan")
    with pytest.raises(ControlFault, match="^NONFINITE_STATE$"):
        motion._state(observed, motion._joint_speeds)
    assert motion.host.events == []
