# Real CPU fixtures; software regressions are not robot/task success evidence.
from types import SimpleNamespace

import pytest

from datafarm.adapters.sim.mujoco_runtime import NativeScene, build_scene
from datafarm.grounding.mujoco_preflight import fingerprint, preflight
from datafarm.simulation.robot_binding import discover_urdf
from datafarm.simulation.tcp_control import ControlProfile

CLOCK = dict(physics_dt_s=.002, control_dt_s=.02, substeps=10)
TOL = SimpleNamespace(drift_tol=.005, speed_tol=.01, joint_tol_active=.02,
                      joint_tol_passive=.005, penetration_tol=.003)
URDF = b'''<robot name="fixture"><link name="base"/><link name="tool0"/>
<joint name="slide" type="prismatic"><parent link="base"/><child link="tool0"/>
<axis xyz="0 0 1"/><limit lower="-.1" upper=".1" effort="100" velocity="1"/></joint></robot>'''


def factory(tmp_path, *, gain=300, camera=False):
    package = tmp_path / 'robot'; package.mkdir(exist_ok=True)
    package.joinpath('model.xml').write_text(f'''<mujoco><worldbody><body name="base">
<body name="tool0" pos="0 0 .1"><joint name="slide" type="slide" axis="0 0 1" range="-.1 .1"/>
<geom type="sphere" size=".01" mass=".1"/></body></body></worldbody>
<actuator><position name="drive_slide" joint="slide" kp="{gain}" kv="10"/></actuator></mujoco>''')
    box = tmp_path / 'box'; box.mkdir(exist_ok=True)
    box.joinpath('model.xml').write_text('''<mujoco><worldbody><body name="asset_root"><freejoint/>
<geom type="box" size=".02 .02 .02" mass=".1"/></body></worldbody></mujoco>''')
    graph = dict(nodes=[dict(node_id='robot', asset_id='robot', semantic_tag='robot',
                            pose=dict(frame_id='world', position_m=[0, 0, .2], quaternion_xyzw=[0, 0, 0, 1])),
                        dict(node_id='box', asset_id='box', semantic_tag='box',
                            pose=dict(frame_id='world', position_m=[.3, 0, .021],
                                      quaternion_xyzw=[0, 0, 0, 1]))])
    if camera:
        graph['cameras'] = [{'camera_id': 'changed'}]
    model = build_scene(graph, dict(robot=package, box=box), runtime_physics=CLOCK,
                        solver=dict(impratio=10, noslip_iterations=0))
    profile = ControlProfile(.02, 80, .04, .1, 1., {'slide': .1}, .004, .08, 4,
                             200, 600, 10, 10, measured_speed_policy='report')
    return NativeScene(model, graph, discover_urdf(URDF), None, profile, runtime_physics=CLOCK)


def run(tmp_path, cache=None, **kwargs):
    return preflight(lambda: factory(tmp_path, **kwargs), {'slide': 0.}, static_check={'ok': True},
                     tolerances=TOL, settle_s=.2, hold_steps=10, support_pairs=[('box', None)],
                     tcp_delta_m=[0, 0, .006], cache=cache)


def test_measured_clock_solver_support_ik_and_fresh_reset_cache(tmp_path):
    cache = {}
    result = run(tmp_path, cache)
    assert result['reusable_checks_ok'], result
    assert result['physical_task_success'] == 'unknown'
    assert result['software_pass'] == 'not_evaluated'
    assert result['layers']['control']['hold']['actual_cycle_dt_s'] == pytest.approx(.02)
    assert result['layers']['scene']['support'][0]['upward_contact_force_N'] > 0
    assert result['layers']['robot_asset']['solver']['solver'] == 'mjSOL_NEWTON'
    assert result['layers']['robot_asset']['solver']['iterations'] == 100
    second = run(tmp_path, cache)
    assert second['cache']['hit'] and second['reset']['time_s'] == 0
    assert second['reset']['observation']['q'] == [0.]


def test_static_pass_cannot_hide_dynamic_hold_failure(tmp_path):
    cache = {}
    result = run(tmp_path, cache, gain=0)
    assert result['layers']['scene']['static']['ok']
    assert not result['layers']['control']['hold']['ok']
    assert not result['reusable_checks_ok'] and not cache


def test_controller_change_invalidates_previous_cache(tmp_path):
    cache = {}
    first = run(tmp_path, cache)
    changed = run(tmp_path, cache, gain=0)
    assert first['reusable_checks_ok']
    assert not changed['cache']['hit']
    assert first['identity']['components']['controller'] != changed['identity']['components']['controller']


def test_camera_only_change_preserves_physical_cache(tmp_path):
    cache = {}
    first = run(tmp_path, cache)
    second = run(tmp_path, cache, camera=True)
    assert second['cache']['hit']
    assert first['identity']['visual'] != second['identity']['visual']


def test_model_contact_clock_reset_and_check_settings_invalidate(tmp_path):
    host = factory(tmp_path); host.reset({'slide': 0.}, 0)
    first = fingerprint(host, {'slide': 0.}, {})
    for field in ('geom_friction', 'actuator_gainprm', 'eq_data', 'body_mass'):
        array = getattr(host.model, field)
        if not array.size:
            continue
        saved = array.copy(); array.flat[0] += .01
        assert fingerprint(host, {'slide': 0.}, {})['key'] != first['key']
        array[:] = saved
    host.model.opt.iterations += 1
    assert fingerprint(host, {'slide': 0.}, {})['key'] != first['key']
    host.model.opt.iterations -= 1
    host.model.opt.timestep = .001
    assert fingerprint(host, {'slide': 0.}, {})['key'] != first['key']
    host.model.opt.timestep = .002
    assert fingerprint(host, {'slide': .01}, {})['key'] != first['key']
    assert fingerprint(host, {'slide': 0.}, {'hold_steps': 20})['key'] != first['key']


def test_unknown_or_tampered_cached_pass_is_not_reused(tmp_path):
    cache = {}; result = run(tmp_path, cache)
    cache[result['identity']['key']]['identity'] = {}
    assert not run(tmp_path, cache)['cache']['hit']


def test_missing_contact_does_not_prove_support(tmp_path):
    result = preflight(lambda: factory(tmp_path), {'slide': 0.}, static_check={'ok': True},
                       tolerances=TOL, settle_s=.2, hold_steps=1, support_pairs=[('box', 'robot')])
    assert not result['layers']['scene']['support'][0]['observed']
    assert not result['reusable_checks_ok']


def test_invalid_duration_rejected(tmp_path):
    with pytest.raises(ValueError, match='complete control cycles'):
        preflight(lambda: factory(tmp_path), {'slide': 0.}, static_check={'ok': True},
                  tolerances=TOL, settle_s=.21, hold_steps=1)


def test_cached_report_digest_must_match(tmp_path):
    cache = {}; first = run(tmp_path, cache)
    cache[first['identity']['key']]['report']['layers']['control']['hold']['tcp_drift_m'] = 0.123
    assert not run(tmp_path, cache)['cache']['hit']


def test_disabled_robot_collision_fails_reuse(tmp_path):
    def disabled():
        host = factory(tmp_path)
        for i in range(host.model.ngeom):
            if host.model.body(int(host.model.geom_bodyid[i])).name.startswith(host.robot_prefix):
                host.model.geom_contype[i] = host.model.geom_conaffinity[i] = 0
        return host
    # Negative fixture only: no production collision changes.
    result = preflight(disabled, {'slide': 0.}, static_check={'ok': True},
                       tolerances=TOL, settle_s=.2, hold_steps=1)
    assert not result['layers']['robot_asset']['robot_collision_enabled']
    assert not result['reusable_checks_ok']


def test_compiled_aperture_matches_enabled_finger_envelopes():
    from datafarm.grounding.mujoco_preflight import collision_aperture
    from test_native_gripper_width_governor import make_host
    host = make_host()
    # Re-enable fixture colliders: this positive aperture test cannot depend on
    # the older governor fixture's collision-disabled shortcut.
    host.model.geom_contype[:] = 1
    host.model.geom_conaffinity[:] = 1
    host.mj.mj_forward(host.model, host.data)
    measured = collision_aperture(host)
    assert measured['status'] == 'measured'
    assert measured['gap_m'] == pytest.approx(.06)
    assert measured['gap_m'] == pytest.approx(measured['semantic_width_m'])
    host.model.geom_contype[:] = 0
    host.model.geom_conaffinity[:] = 0
    assert collision_aperture(host)['status'] == 'unknown'


def test_service_budget_residue_cannot_reuse_cache(tmp_path):
    cache = {}; first = run(tmp_path, cache)
    def residual():
        host = factory(tmp_path); host.service.calls = 1
        return host
    second = preflight(residual, {'slide': 0.}, static_check={'ok': True},
                       tolerances=TOL, settle_s=.2, hold_steps=10,
                       support_pairs=[('box', None)], tcp_delta_m=[0, 0, .006], cache=cache)
    assert not second['reset']['ok']
    assert not second['cache']['hit'] and not second['reusable_checks_ok']


def test_implementation_hash_is_part_of_cache_identity(tmp_path, monkeypatch):
    from datafarm.entry import mujoco_scene_check
    host = factory(tmp_path); host.reset({'slide': 0.}, 0)
    before = fingerprint(host, {'slide': 0.}, {})
    source = tmp_path / 'check-version.py'; source.write_text('# different check implementation\n')
    monkeypatch.setattr(mujoco_scene_check, '__file__', str(source))
    after = fingerprint(host, {'slide': 0.}, {})
    assert before['components']['checks'] != after['components']['checks']
    assert before['key'] != after['key']


def test_initial_overlap_is_checked_before_cached_pass(tmp_path):
    cache = {}; run(tmp_path, cache)
    def overlap():
        host = factory(tmp_path)
        joint = host.model.joint(int(host.model.body('box/asset_root').jntadr[0]))
        address = int(joint.qposadr[0])
        host.model.qpos0[address + 2] = .01
        return host
    result = preflight(overlap, {'slide': 0.}, static_check={'ok': True}, tolerances=TOL,
                       settle_s=.2, hold_steps=10, support_pairs=[('box', None)],
                       tcp_delta_m=[0, 0, .006], cache=cache)
    assert not result['reset']['initial_overlap']['ok']
    assert not result['cache']['hit'] and not result['reusable_checks_ok']


def test_changed_control_profile_invalidates_cache(tmp_path):
    from dataclasses import replace
    host = factory(tmp_path); host.reset({'slide': 0.}, 0)
    before = fingerprint(host, {'slide': 0.}, {})
    host.profile = replace(host.profile, damping=.05)
    after = fingerprint(host, {'slide': 0.}, {})
    assert before['components']['controller'] != after['components']['controller']
    assert before['key'] != after['key']
