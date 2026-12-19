# Report policy advises request speeds; never waives robot model protections.
from copy import deepcopy
from dataclasses import replace

import numpy as np
import pytest

from datafarm.simulation.tcp_control import ControlFault, TCPMotionService
from test_phase35_grounding_preflight import factory


def host_for(tmp_path, policy):
    host = factory(tmp_path)
    host.profile = replace(host.profile, measured_speed_policy=policy)
    host.service = TCPMotionService(host.binding, host, host, host.profile)
    host.reset({'slide': 0.}, 0)
    host.events = []
    host.emit = lambda event: host.events.append(deepcopy(event))
    return host


def govern(host, target=.01):
    return host.govern_targets({'slide': target}, host.observe(), 1e-8, 1., {'slide': .1})


def test_report_advises_tcp_request_speed_but_reject_keeps_old_guard(tmp_path):
    host = host_for(tmp_path, 'report')
    saved = host.data.qpos.copy()
    targets, evidence = govern(host)
    ticks = [evidence['trials'][-1], *evidence['trials'][-1]['stationary_command_horizon']]
    assert any('TCP_SPEED_UNSAFE' in tick['advisory_speed_causes'] for tick in ticks)
    assert all(not tick['hard_rejection_causes'] for tick in ticks)
    assert all(tick['acceptable'] for tick in ticks)
    assert ticks[0]['model_joint_speed_limits'] == {'slide': 1.}
    np.testing.assert_array_equal(saved, host.data.qpos)
    assert host.step_attempts == 0
    host.step(targets, {})  # Real dispatch remains under the model guard.
    assert host.control_step == 1 and host.healthy
    reject = host_for(tmp_path, 'reject')
    with pytest.raises(ControlFault, match='CONTROL_SPEED_UNACHIEVABLE'):
        govern(reject)


def test_report_model_joint_speed_still_rejects_shadow(tmp_path):
    host = host_for(tmp_path, 'report')
    joint = host.joints['robot/slide']
    host.data.qvel[int(joint.dofadr[0])] = 2.
    host.mj.mj_forward(host.model, host.data)
    with pytest.raises(ControlFault):
        govern(host)
    rejected = host.events[-1]
    assert rejected['kind'] == 'model_motion_limit'
    assert any(row['kind']=='velocity' for row in rejected['violations'])
    assert host.step_attempts == 0


def test_report_measured_model_speed_stays_hard(tmp_path):
    host = host_for(tmp_path, 'report')
    host.data.qvel[int(host.joints['robot/slide'].dofadr[0])] = 2.
    with pytest.raises(ControlFault, match='SIMULATION_ERROR'):
        host._check_model_motion()
    assert host.events[-1]['violations'][0]['kind'] == 'velocity'


def test_report_model_position_stays_hard(tmp_path):
    host = host_for(tmp_path, 'report')
    host.data.qpos[int(host.joints['robot/slide'].qposadr[0])] = .2
    with pytest.raises(ControlFault, match='SIMULATION_ERROR'):
        host._check_model_motion()


def test_report_model_limits_include_mimic_and_ignore_request_profile():
    from test_native_gripper_width_governor import make_host
    host = make_host()
    host.profile = replace(host.profile, measured_speed_policy='report')
    assert host._model_speed_limits() == {'arm_joint': 1., 'drive': .2, 'left_slide': .2, 'right_slide': .2}
    follower = host.joints['robot/left_slide']
    host.data.qvel[int(follower.dofadr[0])] = .3
    with pytest.raises(ControlFault, match='SIMULATION_ERROR'):
        host._check_model_motion()
    assert any(row['joint']=='left_slide' for row in host.events[-1]['violations'])


def test_binary_width_point02_is_request_conversion_not_model():
    from test_native_gripper_width_governor import make_host
    host = make_host()
    request = host.service._gripper_request(0)
    model = host._model_speed_limits()['drive']
    master_speed = min(host.service._gripper_joint_speed('drive'),
                       request['speed_m_s']*abs(host.binding['semantics']['gripper']['joint_per_m']))
    assert model == .2 and request['speed_m_s'] == .02 and master_speed == .02


def test_report_preserves_width_and_joint_request_excess_as_advisory():
    from test_native_gripper_width_governor import make_host, set_finger_lag, protected_state, assert_protected
    host = make_host()
    host.profile = replace(host.profile, measured_speed_policy='report')
    set_finger_lag(host, 1)
    saved = protected_state(host)
    targets, evidence = host.govern_targets({'arm_joint':0., 'drive':.04}, host.observe(),
        1e-8, 1., {'arm_joint':1e-8, 'drive':1e-8}, gripper_width_limit=1e-8)
    for tick in [evidence['trials'][-1], *evidence['trials'][-1]['stationary_command_horizon']]:
        assert 'GRIPPER_WIDTH_SPEED_UNSAFE' in tick['rejection_causes']
        assert 'JOINT_SPEED_UNSAFE' in tick['rejection_causes']
        assert set(tick['advisory_speed_causes']) == {'GRIPPER_WIDTH_SPEED_UNSAFE', 'JOINT_SPEED_UNSAFE'}
        assert tick['hard_rejection_causes'] == [] and tick['acceptable']
        assert not tick['model_speed_violations']
    assert targets == {'arm_joint':0., 'drive':.04}
    assert_protected(host, saved)


def test_report_shadow_model_violation_is_not_advisory():
    from test_native_gripper_width_governor import make_host, set_finger_lag
    host = make_host()
    host.profile = replace(host.profile, measured_speed_policy='report')
    set_finger_lag(host, 1)
    # Runtime source limit is stricter than URDF: respect min(source, host),
    # never reinterpret it as a request cap. Negative fixture, not production change.
    host.joint_speed_limits['left_slide'] = .001
    with pytest.raises(ControlFault):
        host.govern_targets({'arm_joint':0.,'drive':.04},host.observe(),.1,1.,
                           {'arm_joint':.1,'drive':.02},gripper_width_limit=.02)
    rejected = host.events[-1]
    assert rejected['kind']=='control_prediction_rejected'
    tick = rejected['trials'][0]
    assert 'MODEL_JOINT_SPEED_UNSAFE' in tick['hard_rejection_causes']
    assert 'MODEL_JOINT_SPEED_UNSAFE' not in tick['advisory_speed_causes']
    assert tick['model_joint_speed_limits']['left_slide']==.001


@pytest.mark.parametrize('field', ['qpos','qvel','ctrl'])
def test_report_nonfinite_actual_state_never_advisory(tmp_path, field):
    host=host_for(tmp_path,'report')
    getattr(host.data,field).flat[0]=float('nan')
    with pytest.raises(ControlFault,match='SIMULATION_ERROR'):
        host._check_model_motion()


def test_report_missing_source_speed_fails_closed(tmp_path):
    host=host_for(tmp_path,'report')
    host.joint_speed_limits['slide']=float('nan')
    with pytest.raises(ControlFault,match='CAPABILITY_UNAVAILABLE'):
        govern(host)


def test_report_step_checks_model_after_physics_before_success(tmp_path, monkeypatch):
    host=host_for(tmp_path,'report')
    actual_advance=host._advance
    def unsafe_after_physics():
        actual_advance()
        host.data.qvel[int(host.joints['robot/slide'].dofadr[0])]=2.
    # Fault injection proves the post-step path; not a physics success experiment.
    monkeypatch.setattr(host,'_advance',unsafe_after_physics)
    with pytest.raises(ControlFault,match='SIMULATION_ERROR'):
        host.step({'slide':0.}, {})
    assert host.step_attempts==host.control_step==1
    assert not host.healthy and host.step_outcome_unknown
    assert host.events[-1]['kind']=='model_motion_limit'
