# Reject unsafe dynamics without misattributing exploratory limit failures.
from copy import deepcopy

import pytest

from datafarm.adapters.sim.mujoco_runtime import _prediction_fault


def trial(*ticks):
    first, *rest = [dict(rejection_causes=list(causes)) for causes in ticks]
    return dict(first, stationary_command_horizon=rest)


def test_one_exploratory_limit_failure_cannot_mask_speed_blocker():
    trials = [trial([], ['GRIPPER_WIDTH_SPEED_UNSAFE', 'JOINT_SPEED_UNSAFE']),
              trial(['POSITION_UNSAFE', 'GRIPPER_WIDTH_SPEED_UNSAFE'])]
    original = deepcopy(trials)
    reason, feasible = _prediction_fault(trials)
    assert reason == 'CONTROL_SPEED_UNACHIEVABLE'
    assert feasible == [0]
    assert trials == original


def test_position_attribution_requires_every_candidate_to_fail_position():
    reason, feasible = _prediction_fault([trial([], ['POSITION_UNSAFE']), trial(['POSITION_UNSAFE'])])
    assert reason == 'CONTROL_POSITION_UNACHIEVABLE' and feasible == []


@pytest.mark.parametrize('cause', ['NONFINITE_STATE', 'SIMULATION_WARNING'])
def test_numerical_precedence_is_unchanged(cause):
    assert _prediction_fault([trial(['POSITION_UNSAFE']), trial([cause])])[0] == 'CONTROL_PREDICTION_NUMERICAL_ERROR'


def test_pure_width_failure_still_speed_fault():
    assert _prediction_fault([trial(['GRIPPER_WIDTH_SPEED_UNSAFE'])]) == ('CONTROL_SPEED_UNACHIEVABLE', [0])


def test_native_rejection_records_joint_mapping_and_keeps_state():
    from datafarm.simulation.tcp_control import ControlFault
    from test_native_gripper_width_governor import make_host, protected_state, assert_protected
    host = make_host()
    # A real out-of-bounds negative fixture, not a production relaxation.
    master = host.joints[host.robot_prefix+'drive']
    host.data.qpos[int(master.qposadr[0])] = .2
    host.mj.mj_forward(host.model, host.data)
    before = protected_state(host)
    limits = {**host.profile.joint_speed_limits, 'drive': .02}
    state = host.observe()
    with pytest.raises(ControlFault):
        host.govern_targets({'arm_joint': 0., 'drive': .04}, state, .1, 1., limits, gripper_width_limit=.02)
    assert_protected(host, before)
    rejected = next(e for e in host.events if e['kind'] == 'control_prediction_rejected')
    mapping = rejected['joint_mapping']['drive']
    assert mapping['qpos_address'] == int(master.qposadr[0])
    assert mapping['observation_index'] == state['joint_names'].index('drive')
    assert mapping['measured'] == .2 and mapping['requested_reference'] == .04
    violations = [v for t in rejected['trials'] for tick in [t, *t['stationary_command_horizon']]
                  for v in tick['position_violations']]
    assert any(v['joint']=='drive' and v['above_limit'] > 0 for v in violations)
    assert rejected['reason_code'] == 'CONTROL_POSITION_UNACHIEVABLE'
    assert not rejected['position_nonrejecting_candidate_indices']
    follower = rejected['trials'][0]['observed_joint_state']['left_slide']
    assert follower['commanded'] is False and follower['mimic_residual'] is not None


def test_binding_observation_index_is_not_assumed_to_be_qpos_address(tmp_path):
    from test_phase35_grounding_preflight import factory, CLOCK
    from datafarm.adapters.sim.mujoco_runtime import NativeScene, build_scene
    host = factory(tmp_path)
    # The free object precedes the robot, shifting qpos by 7 and dof by 6.
    graph = deepcopy(host.graph); graph['nodes'].reverse()
    model = build_scene(graph, {'robot': tmp_path/'robot', 'box': tmp_path/'box'}, runtime_physics=CLOCK)
    host = NativeScene(model, graph, host.binding['descriptor'], None, host.profile, runtime_physics=CLOCK)
    host.reset({'slide': .01}, 0)
    joint = host.joints['robot/slide']
    assert int(joint.qposadr[0]) == 7 and int(joint.dofadr[0]) == 6
    assert host.binding['joint_index']['slide'] == 0
    assert host.observe()['q'] == [.01]
    target, evidence = host.govern_targets({'slide': .01}, host.observe(), .1, 1., {'slide': .1})
    tick = evidence['trials'][-1]['observed_joint_state']['slide']
    assert tick['qpos_address'] == 7 and tick['dof_address'] == 6 and tick['observation_index'] == 0
    assert tick['q'] == evidence['trials'][-1]['joint_position']['slide']


def test_formal_scene_actions_propagates_native_prediction_rejection_without_dispatch():
    import numpy as np
    from datafarm.entry.scene_rollout import SceneActions
    from test_native_gripper_width_governor import make_host, set_finger_lag
    host = make_host()
    set_finger_lag(host, 1)
    qpos, qvel, before_time = host.data.qpos.copy(), host.data.qvel.copy(), host.data.time
    parameters = {key: getattr(host.model, key).copy() for key in
                  ('jnt_range', 'eq_data', 'eq_solref', 'eq_solimp', 'actuator_gainprm',
                   'actuator_biasprm', 'body_mass', 'geom_contype', 'geom_conaffinity')}
    # Identical narrow port instantiated by native_scene_rollout.record_native_episode.
    # This real MuJoCo fixture does not claim factory/isolated-Expert admission.
    actions = SceneActions(host, host, host)
    result = actions.move_gripper(0)
    assert result['reason_code'] == 'CONTROL_SPEED_UNACHIEVABLE'
    assert result['status'] == 'error' and actions.results == [result]
    assert result['start_step'] == result['end_step'] == 0
    assert host.control_step == host.step_attempts == 0 and not host.step_outcome_unknown
    np.testing.assert_array_equal(qpos, host.data.qpos)
    np.testing.assert_array_equal(qvel, host.data.qvel)
    assert before_time == host.data.time
    for key, values in parameters.items():
        np.testing.assert_array_equal(values, getattr(host.model, key))
    receipt = next(event for event in host.events if event['kind'] == 'control_attempt_result')
    assert receipt['failure_stage'] == 'prediction'
    assert receipt['applied'] is False and receipt['step_called'] is False
    assert receipt['step_attempts'] == 0 and receipt['raw_post'] is None
    assert actions._calls[0]['api'] == 'move_gripper'
    assert actions._calls[0]['start_step'] == actions._calls[0]['end_step'] == 0
