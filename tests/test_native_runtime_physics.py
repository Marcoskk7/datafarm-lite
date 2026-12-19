"""Per-instance clock regressions; real CPU MuJoCo fixtures, not task certification."""
from copy import deepcopy
import json
import math
import os
import time

from datafarm.kernel.io import sha256_file
from types import SimpleNamespace
from pathlib import Path

import numpy as np
import pytest

from datafarm.adapters.sim import mujoco_runtime as native
from datafarm.entry.mujoco_scene_check import check, runtime_profile
from datafarm.simulation.robot_binding import discover_urdf, digest
from datafarm.simulation.tcp_control import ControlProfile

CLOCK = {'physics_dt_s': .002, 'control_dt_s': .02, 'substeps': 10}
SOLVER = {'impratio': 10, 'noslip_iterations': 0}
URDF = b'''<robot name="fixture"><link name="base"/><link name="tool"/>
<joint name="slide" type="prismatic"><parent link="base"/><child link="tool"/>
<axis xyz="1 0 0"/><limit lower="-.1" upper=".1" effort="100" velocity="1"/>
</joint></robot>'''
XML = '''<mujoco><worldbody><body name="base"><body name="tool" pos="0 0 .1">
<joint name="slide" type="slide" axis="1 0 0" range="-.1 .1"/>
<geom type="sphere" size=".01" mass=".1" friction=".7 .005 .0001"/>
</body></body></worldbody><actuator>
<position name="drive_slide" joint="slide" kp="300" kv="10"/>
</actuator></mujoco>'''


def make_host(tmp_path, clock=None, solver=None):
    pytest.importorskip('mujoco')
    package = tmp_path / 'package'
    package.mkdir(exist_ok=True)
    (package / 'model.xml').write_text(XML)
    graph = {'nodes': [{'node_id': 'robot', 'asset_id': 'fixture', 'semantic_tag': 'robot',
                        'pose': {'frame_id': 'world', 'position_m': [0, 0, .1],
                                 'quaternion_xyzw': [0, 0, 0, 1]}}]}
    model = native.build_scene(graph, {'fixture': package}, solver=solver, runtime_physics=clock)
    dt = native.runtime_clock(clock)['control_dt_s']
    profile = ControlProfile(dt, 80, .04, .1, 1., {'slide': .1}, .002, .08, 6,
                             round(120 / dt), round(180 / dt), 120, 900, reference_speed_fraction=1.,
                             measured_speed_policy='report')
    robot_profile = {'schema_version': 'robot-profile/2', 'groups': {'arm': ['slide']},
                     'tcp': {'link': 'tool', 'position_m': [0, 0, 0], 'quaternion_xyzw': [0, 0, 0, 1],
                             'calibration_ref': {'kind': 'fixture', 'media_type': 'application/json',
                                                 'sha256': 'a' * 64}}}
    host = native.NativeScene(model, graph, discover_urdf(URDF), robot_profile, profile,
                              runtime_physics=clock)
    host.reset({'slide': 0.}, 0)
    return host


def test_historical_defaults_and_independent_recommended_clock(tmp_path):
    old = make_host(tmp_path)
    new = make_host(tmp_path, CLOCK, SOLVER)
    assert (native.DT, native.SUBSTEPS) == (1 / 120, 8)
    assert old.dt_s == native.DT and old.substeps == 8
    assert old.model.opt.impratio == 1.
    assert 'runtime_physics' not in old.manifest
    assert new.runtime_physics == CLOCK and new.manifest['runtime_physics'] == CLOCK
    assert new.profile.max_total_control_steps == 9000
    assert new.profile.max_total_control_steps * new.dt_s == 180
    assert new.model.opt.timestep == .002 and new.substeps == 10 and new.dt_s == .02
    assert new.model.opt.impratio == 10 and new.model.opt.noslip_iterations == 0
    assert new.model.opt.integrator == new.mj.mjtIntegrator.mjINT_IMPLICITFAST
    assert new.model.opt.cone == new.mj.mjtCone.mjCONE_ELLIPTIC
    for key in ('body_mass', 'geom_friction', 'jnt_range', 'actuator_gainprm', 'actuator_biasprm'):
        np.testing.assert_array_equal(getattr(old.model, key), getattr(new.model, key))
    new.step({'slide': 0.}, {})
    old.step({'slide': 0.}, {})
    assert new.data.time == pytest.approx(.02) and old.data.time == pytest.approx(native.DT)
    assert new.snapshot(1, new.dt_s)['time_s'] == .02
    settings = {'control_profile': new.profile.to_dict(), 'initial_joint_positions': {'slide': 0.},
                'runtime_physics': CLOCK, 'solver': SOLVER}
    retained = runtime_profile(new, settings, {}, 10)
    assert retained['control_dt_s'] == .02 and retained['physics_dt_s'] == .002
    assert retained['substeps'] == 10 and retained['runtime_physics'] == CLOCK


@pytest.mark.parametrize('clock', [
    {}, {'physics_dt_s': .002}, {**CLOCK, 'extra': 1}, [],
    {**CLOCK, 'physics_dt_s': 0}, {**CLOCK, 'control_dt_s': -1},
    {**CLOCK, 'physics_dt_s': math.nan}, {**CLOCK, 'control_dt_s': math.inf},
    {**CLOCK, 'physics_dt_s': True}, {**CLOCK, 'control_dt_s': '.02'},
    {**CLOCK, 'substeps': True}, {**CLOCK, 'substeps': 10.}, {**CLOCK, 'substeps': 0},
    {**CLOCK, 'substeps': 9}, {**CLOCK, 'control_dt_s': .021},
    {'physics_dt_s': 1e-15, 'control_dt_s': 1e-15, 'substeps': 10},
])
def test_invalid_clock_rejected(clock):
    with pytest.raises(ValueError):
        native.runtime_clock(clock)


@pytest.mark.parametrize('noslip', [-1, 0., True, '0', math.inf])
def test_invalid_noslip_rejected(noslip):
    pytest.importorskip('mujoco')
    with pytest.raises(ValueError, match='noslip_iterations'):
        native.build_scene({'nodes': []}, {}, solver={'noslip_iterations': noslip}, runtime_physics=CLOCK)


def test_model_and_control_profile_must_match_configured_clock(tmp_path):
    host = make_host(tmp_path, CLOCK, SOLVER)
    for clock, profile in ((None, host.profile), (CLOCK, host.profile.__class__.from_dict(
            {**host.profile.to_dict(), 'dt_s': native.DT}))):
        with pytest.raises(ValueError, match='clocks differ'):
            native.NativeScene(host.model, host.graph, discover_urdf(URDF), None, profile,
                               runtime_physics=clock)
    host.model.opt.timestep = .001
    with pytest.raises(ValueError, match='clocks differ'):
        native.NativeScene(host.model, host.graph, discover_urdf(URDF), None, host.profile,
                           runtime_physics=CLOCK)


def test_scene_check_cli_substeps_compare_to_config(tmp_path):
    config = tmp_path / 'config.json'
    config.write_text(json.dumps({'runtime_physics': CLOCK}))
    args = SimpleNamespace(work=tmp_path, mujoco_config=config, launcher=[], solver_substeps=8,
                           settle_s=.2, probe_s=.2, drift_tol=.005, speed_tol=.01,
                           joint_tol_active=.02, joint_tol_passive=.005, penetration_tol=.003)
    with pytest.raises(ValueError, match='configured runtime clock'):
        check(args, {'robot': {}}, None, {}, {}, {})
    args.solver_substeps = 10
    args.settle_s = .21
    with pytest.raises(ValueError, match='complete control periods'):
        check(args, {'robot': {}}, None, {}, {}, {})


def test_recommended_real_native_control_and_prediction(tmp_path):
    started = time.monotonic()
    host = make_host(tmp_path, CLOCK, SOLVER)
    rawstates = [host.snapshot(0, host.dt_s)]
    host.on_state_call = lambda state, event: rawstates.append(deepcopy(state))
    protected = {key: getattr(host.model, key).copy() for key in
                 ('body_mass', 'geom_friction', 'jnt_range', 'actuator_gainprm', 'actuator_biasprm')}
    state = host.observe()
    targets, evidence = host.govern_targets({'slide': .001}, state, .04, 1., {'slide': .1})
    assert host.data.time == 0 and host.control_step == 0
    assert evidence['prediction_substeps'] == evidence['prediction_candidates'] * 3 * 10
    assert evidence['maximum_prediction_substeps'] == 3 * 10 * 11
    host.step(targets, {})
    assert host.data.time == pytest.approx(.02)
    target = deepcopy(host.observe()['tcp'])
    target['position_m'][0] += .006
    request = {'target_pose': target, 'mode': 'position', 'linear_speed_m_s': .02,
               'angular_speed_rad_s': .2, 'max_control_steps': 200}
    events = []
    host.emit = events.append
    result = host.move_tcp(request)
    assert result['reason_code'] == 'TARGET_REACHED'
    assert host.control_step > 1 and host.data.time == pytest.approx(host.control_step * .02)
    assert not host.data.warning.number.any() and np.isfinite(host.data.qpos).all()
    for key, before in protected.items():
        np.testing.assert_array_equal(getattr(host.model, key), before)
    evidence_path = tmp_path / 'actual-native-control.json'
    evidence_path.write_text(json.dumps({'evidence_kind': 'real_server_cpu_mujoco_fixture_not_task_judge',
                      'pid': os.getpid(), 'affinity': sorted(os.sched_getaffinity(0)),
                      'clock': CLOCK, 'solver': SOLVER, 'commands': request, 'result': result,
                      'control_steps': host.control_step, 'actual_sim_s': host.data.time,
                      'rawstates': rawstates, 'events': events, 'wall_s': time.monotonic() - started,
                      'source_sha256': {str(module): sha256_file(module) for module in (
                          Path(native.__file__), Path(__file__))},
                      'events_sha256': digest(events)}, sort_keys=True))
    print(json.dumps({'evidence_path': str(evidence_path), 'sha256': sha256_file(evidence_path),
                      'pid': os.getpid(), 'affinity': sorted(os.sched_getaffinity(0)),
                      'clock': CLOCK, 'solver': SOLVER, 'reason_code': result['reason_code'],
                      'control_steps': host.control_step, 'rawstates_count': len(rawstates),
                      'sim_s': host.data.time, 'wall_s': time.monotonic() - started}))


def test_recommended_recorder_uses_instance_clock(tmp_path, monkeypatch):
    """Mock admission only; use this file's real NativeScene and the real recorder."""
    from datafarm.entry import native_scene_rollout as entry
    from datafarm.ir import scene_graph
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.kernel.store import ArtifactStore

    host = make_host(tmp_path, CLOCK, SOLVER)
    store = ArtifactStore(tmp_path / 'store')
    urdf = store.put_bytes('robot.urdf', URDF, media_type='application/xml').to_dict()
    record = store.put_json('ir.asset-record', {
        'files': [{'format': 'urdf', 'artifact': urdf}]}).to_dict()
    host.record_refs = {'fixture': record}
    host.solver_config = SOLVER
    package = store.put_json('sim.mujoco-asset-manifest', {
        'identity': {'record': record, 'mujoco': host.manifest['version']}}).to_dict()
    bundle = store.put_json('sim.mujoco-asset-bundle', {'assets': {'fixture': package}}).to_dict()
    evidence = store.put_json('scene.check-evidence', {'ok': True, 'asset_bundle': bundle}).to_dict()
    settings = {'control_profile': host.profile.to_dict(), 'initial_joint_positions': {'slide': 0.},
                'solver': SOLVER, 'runtime_physics': CLOCK}
    runtime = {**runtime_profile(host, settings, bundle, 0), 'assembly_evidence': evidence}
    runtime_ref = store.put_json('sim.runtime-profile', runtime).to_dict()
    host.graph.update(scene_id='scene.fixture', backend=scene_graph.NATIVE_MUJOCO_BACKEND,
                      runtime_profile=runtime_ref, asset_bundle=bundle,
                      assets=[{'asset_id': 'fixture', 'record': record}],
                      checks={'settle': {'stable': True}, 'penetration': {'ok': True},
                              'reachability': {'ok': True}})
    scene_ref = store.put_json('ir.scene-graph', host.graph).to_dict()
    source = store.put_bytes('request-source', b'fixture', media_type='text/plain').to_dict()
    request_ref = store.put_json('task-request', {
        'request_id': 'request.fixture', 'original_request_ref': source}).to_dict()
    task_ref = store.put_json('task-ir', {
        'schema': 'datafarm.task-ir', 'artifact_id': 'revision.fixture',
        'schema_version': '1.0.0', 'created_at': '2026-12-18T00:00:00Z', 'producer': 'fixture',
        'payload': {'task_id': 'task.fixture', 'task_revision': 'revision.fixture',
                    'request_id': 'request.fixture', 'scene_id': 'scene.fixture', 'roles': [],
                    'demand': 'fixture', 'forbidden_shortcuts': [], 'predicates': [],
                    'skill_evidence': [], 'stage_graph': {}},
        'evidence': [scene_ref], 'predecessors': [request_ref]}).to_dict()
    expert_ref = store.put_bytes('expert', b'pass', media_type='text/x-python').to_dict()
    contract_ref = store.put_json('task-contract', {}).to_dict()
    # This is a recorder/clock regression, not independent scene/task admission.
    monkeypatch.setattr(scene_graph, 'validate', lambda graph: None)
    monkeypatch.setattr(entry, 'verify_contract', lambda *args, **kwargs: None)
    monkeypatch.setattr(entry, 'validate_task_payload', lambda payload: payload)
    monkeypatch.setattr(entry, 'validate_request', lambda request: request)
    args = dict(store=store, task_ref=task_ref, scene_ref=scene_ref, runtime_ref=runtime_ref,
                expert_ref=expert_ref, task_contract_ref=contract_ref, native_host=host,
                control_profile=host.profile, initial_joint_positions={'slide': 0.}, settle_steps=0,
                max_bytes=1_000_000, attempt_id='attempt.fixture')
    result = entry.record_native_episode(**args, expert_executor=lambda *a: host.step({'slide': 0.}, {}))
    episode = store.load(ArtifactRef.from_dict(result['episode_ref']))['payload']
    assert result['execution_status'] == 'completed' and result['task_success'] is None
    assert episode['setup']['control_dt_s'] == .02
    assert len(episode['actions']) == 1 and len(episode['state_trace']) == 2
    assert episode['state_trace'][1]['time_s'] == .02
    assert host.data.time == pytest.approx(.02)
    runtime['substeps'] = 8
    args['runtime_ref'] = store.put_json('sim.runtime-profile', runtime).to_dict()
    host.graph['runtime_profile'] = args['runtime_ref']
    args['scene_ref'] = store.put_json('ir.scene-graph', host.graph).to_dict()
    with pytest.raises(ValueError, match='runtime configuration differs'):
        entry.record_native_episode(**args, expert_executor=lambda *a: None)
