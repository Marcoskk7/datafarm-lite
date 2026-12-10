"""Dynamic soft-mimic software fixtures, not task or Holdout success evidence.

Only the master is actuated. Independent finger states can lag the soft joint
constraints, so commanded/master velocity is not measured aperture velocity.
"""
from copy import deepcopy
import time

import numpy as np
import pytest

from datafarm.adapters.sim.mujoco_runtime import DT, SUBSTEPS, NativeScene
from datafarm.simulation.robot_binding import discover_urdf
from datafarm.simulation.tcp_control import ControlFault, ControlProfile


URDF = b'''<robot name="soft_mimic_fixture">
<link name="base"/><link name="arm"/><link name="virtual"/>
<link name="left"><collision><geometry><box size=".01 .04 .06"/></geometry></collision></link>
<link name="right"><collision><geometry><box size=".01 .04 .06"/></geometry></collision></link>
<joint name="arm_joint" type="prismatic"><parent link="base"/><child link="arm"/>
<axis xyz="0 0 1"/><limit lower="-.1" upper=".1" velocity="1" effort="100"/></joint>
<joint name="drive" type="prismatic"><parent link="arm"/><child link="virtual"/>
<axis xyz="1 0 0"/><limit lower="0" upper=".08" velocity=".2" effort="100"/></joint>
<joint name="left_slide" type="prismatic"><parent link="arm"/><child link="left"/>
<origin xyz="-.015 0 0"/><axis xyz="-1 0 0"/>
<limit lower="0" upper=".05" velocity=".2" effort="100"/><mimic joint="drive" multiplier=".5"/></joint>
<joint name="right_slide" type="prismatic"><parent link="arm"/><child link="right"/>
<origin xyz=".015 0 0"/><axis xyz="1 0 0"/>
<limit lower="0" upper=".05" velocity=".2" effort="100"/><mimic joint="drive" multiplier=".5"/></joint>
</robot>'''

XML = '''<mujoco>
<option timestep=".0010416666666666667" gravity="0 0 0" integrator="implicitfast"/>
<worldbody><body name="robot/base"><body name="robot/arm">
<joint name="robot/arm_joint" type="slide" axis="0 0 1" range="-.1 .1"/>
<geom type="sphere" size=".01" mass="1" contype="0" conaffinity="0"/>
<body name="robot/virtual"><joint name="robot/drive" type="slide" axis="1 0 0" range="0 .08"/>
<geom type="sphere" size=".005" mass="10" contype="0" conaffinity="0"/></body>
<body name="robot/left" pos="-.015 0 0">
<joint name="robot/left_slide" type="slide" axis="-1 0 0" range="0 .05"/>
<geom type="box" size=".005 .02 .03" mass=".001" contype="0" conaffinity="0"/></body>
<body name="robot/right" pos=".015 0 0">
<joint name="robot/right_slide" type="slide" axis="1 0 0" range="0 .05"/>
<geom type="box" size=".005 .02 .03" mass=".001" contype="0" conaffinity="0"/></body>
</body></body></worldbody>
<equality>
<joint joint1="robot/left_slide" joint2="robot/drive" polycoef="0 .5 0 0 0" solref=".02 1"/>
<joint joint1="robot/right_slide" joint2="robot/drive" polycoef="0 .5 0 0 0" solref=".02 1"/>
</equality>
<actuator><position name="robot/drive_arm_joint" joint="robot/arm_joint" kp="300" kv="10"/>
<position name="robot/drive_drive" joint="robot/drive" kp="3000" kv="100"/></actuator>
</mujoco>'''


def make_host(*, fallback=False):
    # Required native dependency: missing MuJoCo fails rather than skipping P0.
    import mujoco
    model = mujoco.MjModel.from_xml_string(XML)
    robot_profile = {
        'schema_version': 'robot-profile/2', 'groups': {'arm': ['arm_joint']},
        'tcp': {'link': 'arm', 'position_m': [0, 0, 0],
                'quaternion_xyzw': [0, 0, 0, 1],
                'calibration_ref': {'kind': 'fixture', 'sha256': 'a'*64,
                                    'media_type': 'application/json'}},
    }
    if fallback:
        robot_profile['gripper'] = {
            'master_joint': 'drive', 'width_range_m': [.02, .10],
            'joint_per_m': 1., 'joint_offset': -.02,
            'calibration_ref': {'kind': 'fixture', 'sha256': 'b'*64,
                                'media_type': 'application/json'},
        }
    profile = ControlProfile(DT, 80, .04, .1, 1., {'arm_joint': .1},
                             .002, .08, 2, 30, 120, 10, 10)
    graph = {'nodes': [{'node_id': 'robot', 'asset_id': 'fixture',
                        'semantic_tag': 'robot'}]}
    host = NativeScene(model, graph, discover_urdf(URDF), robot_profile, profile)
    host.reset({'arm_joint': 0., 'drive': .04}, 0)
    host.events = []
    host.emit = lambda event: host.events.append(deepcopy(event))
    assert set(host.drives) == {'arm_joint', 'drive'}
    assert model.nu == model.neq == 2
    assert host.binding['semantics']['gripper'] is not None
    return host


def position(host, data, name):
    joint = host.joints[host.robot_prefix + name]
    return float(data.qpos[joint.qposadr[0]])


def aperture(host, data):
    """Independent binding formula; intentionally not host._gripper_width."""
    gripper = host.binding['semantics']['gripper']
    measured = gripper.get('width_observation')
    if measured:
        return measured['offset_m'] + sum(
            c * position(host, data, n) for n, c in measured['joint_coefficients'].items())
    return (position(host, data, gripper['master_joint']) - gripper['joint_offset']) / gripper['joint_per_m']


def set_finger_lag(host, direction):
    # Positive means the fingers start behind an opening, negative a closure.
    for name in ('left_slide', 'right_slide'):
        joint = host.joints[host.robot_prefix + name]
        host.data.qpos[joint.qposadr[0]] -= direction * .0025
    host.mj.mj_forward(host.model, host.data)


def protected_state(host):
    mj = host.mj
    flags = mj.mjtState.mjSTATE_INTEGRATION
    integration = np.empty(mj.mj_stateSize(host.model, flags))
    mj.mj_getState(host.model, host.data, integration, flags)
    model = {key: getattr(host.model, key).copy() for key in (
        'jnt_range', 'dof_damping', 'actuator_gainprm', 'actuator_biasprm',
        'geom_friction', 'body_mass', 'eq_data', 'eq_solref', 'eq_solimp')}
    data = {key: getattr(host.data, key).copy() for key in (
        'qpos', 'qvel', 'ctrl', 'qacc', 'qacc_warmstart', 'xpos', 'xquat')}
    return integration, model, data, host.control_step, host.step_attempts, host.profile.to_dict()


def assert_protected(host, saved):
    current = protected_state(host)
    np.testing.assert_array_equal(current[0], saved[0])
    for section in (1, 2):
        for key, expected in saved[section].items():
            np.testing.assert_array_equal(current[section][key], expected, err_msg=key)
    assert current[3:] == saved[3:]


def independent_horizon(host, targets):
    """Reproduce stationary candidate on a different MjData, never real steps."""
    data = host.mj.MjData(host.model)
    host.mj.mj_copyData(data, host.model, host.data)
    for name, value in targets.items():
        data.ctrl[host.drives[name]] = value
    rows = []
    previous = aperture(host, data)
    for _ in range(3):
        host.mj.mj_step(host.model, data, nstep=SUBSTEPS)
        host.mj.mj_forward(host.model, data)
        width = aperture(host, data)
        master = host.joints[host.robot_prefix + 'drive']
        rows.append({'width': width, 'delta': width-previous,
                     'master_velocity': float(data.qvel[master.dofadr[0]])})
        previous = width
    return rows


def govern(host, state, targets, width_limit):
    return host.govern_targets(targets, state, .1, 1., {'arm_joint': .1, 'drive': .012},
                               gripper_width_limit=width_limit)


@pytest.mark.parametrize('direction', [1, -1], ids=['opening', 'closing'])
def test_soft_mimic_actual_width_not_master_old_contract_misses_overspeed(direction):
    host = make_host()
    set_finger_lag(host, direction)
    state = host.observe()
    gripper = host.binding['semantics']['gripper']
    inferred = (position(host, host.data, 'drive')-gripper['joint_offset'])/gripper['joint_per_m']
    assert abs(state['gripper']['width_m']-inferred) > .004
    assert state['gripper']['state_source'] == 'measured_finger_joints'
    saved = protected_state(host)
    targets, evidence = host.govern_targets({'arm_joint': 0., 'drive': .04}, state,
                                           .1, 1., {'arm_joint': .1, 'drive': .012})
    assert evidence['trials'][-1]['acceptable']
    assert evidence['maximum_prediction_substeps'] == 264
    assert evidence['prediction_substeps'] <= 264
    assert_protected(host, saved)
    rows = independent_horizon(host, targets)
    assert all(abs(row['master_velocity']) <= .012+1e-6 for row in rows)
    assert direction*rows[0]['delta'] > .012*DT+1e-6
    assert_protected(host, saved)


@pytest.mark.parametrize('direction', [1, -1], ids=['opening', 'closing'])
def test_keyword_bounds_actual_aperture_on_every_shadow_tick_or_rejects(direction):
    host = make_host()
    set_finger_lag(host, direction)
    state = host.observe()
    saved = protected_state(host)
    try:
        targets, evidence = govern(host, state, {'arm_joint': 0., 'drive': .04}, .012)
    except ControlFault as error:
        assert error.code == 'CONTROL_SPEED_UNACHIEVABLE'
        evidence = host.events[-1]
        assert 'GRIPPER_WIDTH_SPEED_UNSAFE' in evidence['rejection_causes']
    else:
        selected = evidence['trials'][-1]
        assert selected['all_ticks_acceptable']
        rows = independent_horizon(host, targets)
        assert all(abs(row['delta']) <= .012*DT+1e-6 for row in rows)
    assert_protected(host, saved)
    assert evidence['prediction_substeps'] <= 720
    for trial in evidence['trials']:
        for tick in (trial, *trial['stationary_command_horizon']):
            assert tick['gripper_width_limit_m_s'] == .012
            assert tick['gripper_width_displacement_slop_m'] == 1e-6
            safe = tick['gripper_width_velocity_m_s']*DT <= .012*DT+1e-6
            assert tick['gripper_width_safe'] == safe
            assert ('GRIPPER_WIDTH_SPEED_UNSAFE' in tick['rejection_causes']) == (not safe)


@pytest.mark.parametrize('fallback', [False, True], ids=['affine-fingers', 'master-fallback'])
def test_measurement_fallback_and_shared_width_formula(fallback):
    host = make_host(fallback=fallback)
    set_finger_lag(host, 1)
    state = host.observe()
    assert state['gripper']['state_source'] == (
        'measured_master_joint' if fallback else 'measured_finger_joints')
    assert state['gripper']['width_m'] == pytest.approx(aperture(host, host.data))
    assert host._gripper_width(host.data) == pytest.approx(aperture(host, host.data))
    saved = protected_state(host)
    limit = 1. if not fallback else .012
    targets, evidence = govern(host, state, {'arm_joint': 0., 'drive': .04}, limit)
    selected = evidence['trials'][-1]
    rows = independent_horizon(host, targets)
    for tick, row in zip((selected, *selected['stationary_command_horizon']), rows, strict=True):
        assert tick['gripper_width_m'] == pytest.approx(row['width'], abs=1e-12)
        assert tick['gripper_width_velocity_m_s'] == pytest.approx(abs(row['delta'])/DT, abs=1e-12)
    assert_protected(host, saved)


@pytest.mark.parametrize('limit', [0., -.012, float('nan'), float('inf'), -float('inf')])
def test_invalid_width_limits_rejected_without_touching_real_state(limit):
    host = make_host()
    state = host.observe()
    saved = protected_state(host)
    with pytest.raises(ControlFault, match='INVALID_ARGUMENT'):
        govern(host, state, {'arm_joint': 0., 'drive': .04}, limit)
    assert_protected(host, saved)


@pytest.mark.parametrize('mode', ['gripper', 'position'])
def test_attempt_passes_keyword_only_to_capable_native_governor(mode):
    host = make_host()
    state = host.observe()
    seen = []
    original = host.govern_targets
    def spy(targets, before, linear, angular, speeds, *, gripper_width_limit=None):
        seen.append(gripper_width_limit)
        return original(targets, before, linear, angular, speeds,
                        gripper_width_limit=gripper_width_limit)
    host.govern_targets = spy
    host.service._attempt({'arm_joint': 0., 'drive': .04}, state, {},
        call_id='synthetic-width-test', mode=mode, request={'width_m': .06},
        deadline=time.monotonic()+5., linear_limit=.1, angular_limit=1.,
        speeds={'arm_joint': .1, 'drive': .012}, check=lambda *_: None,
        gripper_width_limit=.012)
    assert seen == [.012]
    assert host.step_attempts == host.control_step == 1
    receipt = [e for e in host.events if e['kind']=='control_attempt_result'][-1]
    assert receipt['error_code'] is None and receipt['applied'] is True
    assert receipt['prediction']['trials'][-1]['gripper_width_limit_m_s'] == .012


def test_attempt_legacy_five_argument_governor_is_still_supported():
    host = make_host()
    host.govern_gripper_width = False
    seen = []
    def legacy(targets, before, linear, angular, speeds):
        seen.append(deepcopy(targets))
        return targets, {'fixture': 'legacy_five_argument'}
    host.govern_targets = legacy
    host.service._attempt({'arm_joint': 0., 'drive': .04}, host.observe(), {},
        call_id='synthetic-legacy-test', mode='gripper', request={'width_m': .06},
        deadline=time.monotonic()+5., linear_limit=.1, angular_limit=1.,
        speeds={'arm_joint': .1, 'drive': .012}, check=lambda *_: None,
        gripper_width_limit=.012)
    assert len(seen) == host.step_attempts == 1

@pytest.mark.parametrize('mode', ['gripper', 'tcp-with-gripper'])
def test_public_motion_entry_forwards_actual_width_speed_to_native_prediction(mode):
    host = make_host()
    seen = []
    original = host.govern_targets
    def spy(targets, before, linear, angular, speeds, *, gripper_width_limit=None):
        seen.append(gripper_width_limit)
        return original(targets, before, linear, angular, speeds,
                        gripper_width_limit=gripper_width_limit)
    host.govern_targets = spy
    width = host.observe()['gripper']['width_m']
    if mode == 'gripper':
        result = host.service.move_gripper({
            'schema_version': 'gripper-motion-request/1', 'width_m': width,
            'speed_m_s': .012, 'tolerance_m': .001, 'settle_steps': 2,
            'max_control_steps': 2})
        expected = .012
    else:
        result = host.service.move_tcp({'target_pose': host.observe()['tcp'],
            'mode': 'position', 'gripper': {'width_m': width}, 'max_control_steps': 2})
        expected = host.service._gripper_request({'width_m': width})['speed_m_s']
    assert result['status'] == 'completed', result['reason_code']
    assert len(seen) == host.control_step == 2
    assert seen == [expected, expected]


def test_affine_width_prediction_uses_owned_data_not_untrusted_width_field():
    host = make_host()
    state = host.observe()
    state['gripper']['width_m'] = 999.
    saved = protected_state(host)
    targets, evidence = govern(host, state, {'arm_joint': 0., 'drive': .04}, .012)
    selected = evidence['trials'][-1]
    rows = independent_horizon(host, targets)
    for tick, row in zip((selected, *selected['stationary_command_horizon']), rows, strict=True):
        assert tick['gripper_width_m'] == pytest.approx(row['width'], abs=1e-12)
        assert tick['gripper_width_velocity_m_s'] == pytest.approx(abs(row['delta'])/DT, abs=1e-12)
        assert tick['gripper_width_safe']
    assert_protected(host, saved)

@pytest.mark.parametrize('direction', [1, -1], ids=['opening', 'closing'])
def test_width_horizon_checks_adjacent_control_ticks_not_total_displacement(direction):
    host = make_host()
    set_finger_lag(host, direction)
    state = host.observe()
    saved = protected_state(host)
    targets, evidence = govern(host, state, {'arm_joint': 0., 'drive': .04}, .1)
    selected = evidence['trials'][-1]
    rows = independent_horizon(host, targets)
    assert all(abs(row['delta']) <= .1*DT+1e-6 for row in rows)
    assert abs(rows[-1]['width']-state['gripper']['width_m']) > .1*DT+1e-6
    assert len(selected['stationary_command_horizon']) == 2
    assert all(tick['gripper_width_safe'] for tick in (selected, *selected['stationary_command_horizon']))
    assert_protected(host, saved)


@pytest.mark.parametrize('direction', [1, -1], ids=['opening', 'closing'])
def test_later_shadow_width_violation_is_not_hidden_by_safe_first_tick(direction):
    host = make_host()
    set_finger_lag(host, direction)
    state = host.observe()
    saved = protected_state(host)
    try:
        _, evidence = govern(host, state, {'arm_joint': 0., 'drive': .04}, .06)
    except ControlFault as error:
        assert error.code == 'CONTROL_SPEED_UNACHIEVABLE'
        evidence = host.events[-1]
    trial = evidence['trials'][0]
    assert trial['gripper_width_safe'] is True
    assert trial['stationary_command_horizon'][0]['gripper_width_safe'] is False
    assert 'GRIPPER_WIDTH_SPEED_UNSAFE' in trial['stationary_command_horizon'][0]['rejection_causes']
    assert trial['acceptable'] is trial['all_ticks_acceptable'] is False
    assert_protected(host, saved)


@pytest.mark.parametrize('slop_used_m,accepted', [(.75e-6, True), (1.25e-6, False)],
                         ids=['inside-one-micron-slop', 'outside-one-micron-slop'])
def test_width_displacement_slop_matches_one_micron_postcheck(slop_used_m, accepted):
    host = make_host()
    set_finger_lag(host, 1)
    state = host.observe()
    saved = protected_state(host)
    targets = {'arm_joint': 0., 'drive': .04}
    rows = independent_horizon(host, targets)
    peak_delta = max(abs(row['delta']) for row in rows)
    width_limit = (peak_delta-slop_used_m)/DT
    try:
        _, evidence = govern(host, state, targets, width_limit)
    except ControlFault as error:
        assert not accepted and error.code == 'CONTROL_SPEED_UNACHIEVABLE'
        evidence = host.events[-1]
    trial = evidence['trials'][0]
    assert trial['candidate_targets'] == targets
    ticks = (trial, *trial['stationary_command_horizon'])
    assert len(ticks) == 3
    assert ticks[-1]['gripper_width_safe'] is accepted
    assert trial['all_ticks_acceptable'] is accepted
    assert ticks[-1]['gripper_width_displacement_slop_m'] == 1e-6
    assert_protected(host, saved)

@pytest.mark.parametrize('width_limit,candidate_count,budget',
                         [(None, 11, 264), (.012, 30, 720)],
                         ids=['legacy-five-argument-264', 'width-keyword-720'])
def test_exhausted_search_keeps_width_specific_and_legacy_budgets(width_limit, candidate_count, budget):
    host = make_host()
    # An already-fast arm forces bounded rejection without changing any model
    # or physics setting. This tests the full candidate list, not early success.
    arm = host.joints[host.robot_prefix + 'arm_joint']
    host.data.qvel[arm.dofadr[0]] = 2.
    host.mj.mj_forward(host.model, host.data)
    state = host.observe()
    saved = protected_state(host)
    args = ({'arm_joint': 0., 'drive': .04}, state, .001, 1.,
            {'arm_joint': .001, 'drive': .012})
    with pytest.raises(ControlFault, match='CONTROL_SPEED_UNACHIEVABLE'):
        if width_limit is None:
            host.govern_targets(*args)  # Actual original five-argument call.
        else:
            host.govern_targets(*args, gripper_width_limit=width_limit)
    event = host.events[-1]
    trials = event['trials']
    assert event['search_exhausted'] is True
    assert len(trials) == candidate_count
    scales = ([i/16 for i in range(16, -1, -1)] if width_limit is not None
              else [1., .75, .5, .25, .125, .0625, 0.])
    continuous = ([1., .75, .5, .25, .125, .0625, .03125, .015625, 0.]
                  if width_limit is not None else [])
    assert [(t['strategy'], t['fraction']) for t in trials] == (
        [('continuous_reference', fraction) for fraction in continuous]
        + [('scaled_reference', fraction) for fraction in scales]
        + [('signed_velocity_brake', fraction) for fraction in (.5, 1., 2., 3.)])
    assert event['prediction_substeps'] <= budget == candidate_count*3*SUBSTEPS
    assert all(t['gripper_width_limit_m_s'] == width_limit for t in trials)
    assert_protected(host, saved)


@pytest.mark.parametrize('width_limit,budget', [(None, 264), (.012, 720)],
                         ids=['legacy-receipt-264', 'width-receipt-720'])
def test_accepted_search_reports_correct_maximum_prediction_budget(width_limit, budget):
    host = make_host()
    state = host.observe()
    saved = protected_state(host)
    args = ({'arm_joint': 0., 'drive': .04}, state, .1, 1.,
            {'arm_joint': .1, 'drive': .012})
    if width_limit is None:
        _, evidence = host.govern_targets(*args)
    else:
        _, evidence = host.govern_targets(*args, gripper_width_limit=width_limit)
    assert evidence['maximum_prediction_substeps'] == budget
    assert evidence['prediction_substeps'] <= budget
    assert_protected(host, saved)
