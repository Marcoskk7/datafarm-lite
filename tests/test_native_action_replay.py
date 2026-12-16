"""Replay software regressions, plus real MuJoCo minimal models (not task acceptance)."""
from copy import deepcopy
import importlib
import math
from pathlib import Path
import threading
from types import SimpleNamespace

import pytest

from datafarm.entry import native_action_replay as replay
from datafarm.expert.episode import EpisodeRecorder
from datafarm.render.terminal_capture import source_event, terminal_event
from datafarm.expert.replay import TOLERANCES
from datafarm.ir.episode_state import UNITS
from datafarm.kernel.io import sha256_file
from datafarm.kernel.store import ArtifactStore
from datafarm.simulation.robot_binding import digest, discover_urdf
from datafarm.simulation.tcp_control import ControlProfile


TOL = {key: 1e-8 for key in TOLERANCES}


def setup():
    def ref(kind):
        return {'kind': kind, 'sha256': 'a' * 64, 'media_type': 'application/json'}
    return dict(episode_id='episode.fixture', task_id='task.fixture', task_revision='revision.fixture',
                attempt_id='attempt.fixture', task_ref=ref('task-ir'), request_ref=ref('task-request'),
                original_request_ref=ref('task-request-source'), scene_ref=ref('ir.scene-graph'),
                runtime_ref=ref('sim.runtime-profile'), expert_ref=ref('expert'),
                task_contract_ref=ref('judge-episode-contract'), node_ids=['robot'],
                asset_refs=[ref('ir.asset-record')], control_dt_s=replay.DT,
                source_sha256={'fixture': 'a' * 64})


def state(step):
    joint = dict(name='slide', type='prismatic', unit='m', q=.02, dq=0.)
    return dict(control_step=step, time_s=step * replay.DT, units=UNITS, frame_id='world',
                entities={'robot': dict(availability='available', asset_id='robot', position_m=[0, 0, 1],
                                       quaternion_xyzw=[0, 0, 0, 1], linear_velocity_m_s=[0, 0, 0],
                                       angular_velocity_rad_s=[0, 0, 0], joints=[joint], links={})},
                robot={'joint_names': ['slide'], 'q': [.02], 'dq': [0.]},
                contacts=dict(control_step=step, availability='available', coverage='complete',
                              sampling='cycle_end_snapshot', rows=[]))


def episode(binding=None, states=None, targets=None):
    states = states or [state(i) for i in range(4)]
    recorder = EpisodeRecorder(binding or setup(), max_steps=100, max_bytes=4_000_000)
    recorder.initial(states[0])
    for i, measured in enumerate(states[1:]):
        applied = targets[i] if targets is not None else {'slide': .03}
        recorder.input({'ignored_requested_goal': 1000.}, applied, {})
        recorder.measured(measured)
    return recorder.finish('completed', 'fixture_done')


class SoftwareNative:
    """SDK-independent port fixture. It never qualifies physics or real episodes."""
    def __init__(self):
        self.control_step = self.step_attempts = 0
        self.recorder = None
        self.healthy, self.step_outcome_unknown = True, False
        self.model = SimpleNamespace(nu=1, opt=SimpleNamespace(timestep=replay.DT / replay.SUBSTEPS))
        class Warnings:
            def any(self):
                return False
        self.data = SimpleNamespace(time=0., warning=SimpleNamespace(number=Warnings()),
                                    qpos=[.02], qvel=[0.], qacc=[0.])
        self.nodes = self.roots = self.bodies = self.joints = {}
        self.drives = {'slide': 0}
        self.binding = {'schema_version': 'robot-binding/2', 'controllable_joints': ['slide'],
                        'effective_position_limits': {'slide': [0., .06]}}
        self.binding['binding_sha256'] = digest(self.binding)
        self.lock = threading.Lock()
        self.ctrl = {'slide': 0.}
        self.applied = []
        self.fail_step = False

    def acquire(self):
        return self.lock.acquire(blocking=False)

    def release(self):
        self.lock.release()

    def set_targets(self, targets):
        from datafarm.simulation.robot_binding import validate_targets
        self.ctrl = validate_targets(self.binding, targets)
        self.applied.append(deepcopy(targets))

    def begin(self, names):
        return {name: self.ctrl[name] for name in names}

    def _advance(self):
        self.data.time += replay.DT
        if self.fail_step:
            raise RuntimeError('fixture unknown step after clock advance')

    def snapshot(self, step, dt):
        return state(step)


def software_host(monkeypatch):
    native = SoftwareNative()
    resources = {'native_host': native, 'settle_steps': 0}
    monkeypatch.setattr(replay, '_input_pins', lambda *a: {'fixture': 'pin'})
    monkeypatch.setattr(replay, '_load_resources', lambda *a: resources)
    monkeypatch.setattr(replay, '_model_sha256', lambda host: 'compiled_fixture')
    monkeypatch.setattr(replay, 'validate_source_binding', lambda binding, resources: deepcopy(binding))
    host = replay.NativeActionReplayHost(setup=setup(), config={}, seed=0, qualification='software_fixture')
    # Only these SDK-independent tests replace initial restoration.
    def restore(initial):
        host._ready()
        host.restored, host.clock_origin_s = True, 0.
    monkeypatch.setattr(host, 'restore', restore)
    return host


def test_sdk_independent_reuses_verifier_and_all_applied_inputs(monkeypatch):
    host = software_host(monkeypatch)
    payload = episode()
    original = deepcopy(payload)
    report = replay.verify_native_action_replay(payload, host, TOL, verifier_id='fixture.reviewer')
    assert report['qualification'] == 'software_fixture'
    assert report['status'] == 'verified' and report['checked_states'] == 4
    assert host.native.applied == [{'slide': .03}] * 3
    assert host.native.step_attempts == 3 and not host.native.lock.locked()
    assert report['hidden_solver_state_restore'] == report['contact_replay'] == 'unverified'
    assert report['native_diagnostics']['hidden_solver_restore'] == 'unknown'
    assert payload == original


@pytest.mark.parametrize('targets', [{}, {'unknown': .03}, {'slide': .1}, {'slide': True}, {'slide': math.nan}])
def test_sdk_independent_rejects_incomplete_passive_limits_and_nonfinite(monkeypatch, targets):
    host = software_host(monkeypatch)
    assert host.acquire()
    host.restore(state(0))
    with pytest.raises(ValueError):
        host.apply(targets)
    assert host.unhealthy and host.native.step_attempts == 0
    host.release()
    assert not host.acquire()


def test_unknown_step_retains_failure_releases_and_never_retries(monkeypatch):
    host = software_host(monkeypatch)
    host.native.fail_step = True
    report = replay.verify_native_action_replay(episode(), host, TOL, verifier_id='fixture.reviewer')
    assert report['status'] == 'error' and report['checked_states'] == 1
    assert report['native_diagnostics']['step_outcome_unknown']
    assert 'unknown step after clock advance' in report['native_diagnostics']['failures'][0]['reason']
    assert host.native.step_attempts == 1 and not host.native.lock.locked()
    assert not host.acquire()
    with pytest.raises(ValueError):
        host.step()
    assert host.native.step_attempts == 1


def test_busy_host_is_not_restored_or_stepped(monkeypatch):
    host = software_host(monkeypatch)
    host.native.lock.acquire()
    try:
        report = replay.verify_native_action_replay(episode(), host, TOL, verifier_id='fixture.reviewer')
        assert report['status'] == 'error' and report['checked_states'] == 0
        assert host.native.step_attempts == 0 and not host.restored
    finally:
        host.native.lock.release()


def test_readback_must_match_exactly(monkeypatch):
    host = software_host(monkeypatch)
    monkeypatch.setattr(host.native, 'begin', lambda names: {'slide': .03000000001})
    report = replay.verify_native_action_replay(episode(), host, TOL, verifier_id='fixture.reviewer')
    assert report['status'] == 'error'
    assert report['native_diagnostics']['failures'][0]['phase'] == 'apply'
    assert host.native.step_attempts == 0


def test_snapshot_clock_not_synthesized_from_requested_step(monkeypatch):
    host = software_host(monkeypatch)
    assert host.acquire()
    host.restore(state(0))
    host.native.data.time = .1
    with pytest.raises(ValueError, match='physics clock'):
        host.snapshot(0)
    host.release()


def test_owner_thread_is_exclusive(monkeypatch):
    host = software_host(monkeypatch)
    assert host.acquire()
    failures = []
    def other():
        try:
            host.release()
        except ValueError as error:
            failures.append(str(error))
    thread = threading.Thread(target=other)
    thread.start(); thread.join()
    assert failures and host.native.lock.locked()
    host.release()


def test_source_drift_preflight_is_retained(monkeypatch):
    host = software_host(monkeypatch)
    monkeypatch.setattr(replay, '_input_pins', lambda *a: {'fixture': 'changed'})
    report = replay.verify_native_action_replay(episode(), host, TOL, verifier_id='fixture.reviewer')
    assert report['reason_code'] == 'NATIVE_REPLAY_PREFLIGHT_ERROR'
    assert 'fingerprint changed' in report['native_diagnostics']['failures'][0]['reason']
    assert host.native.step_attempts == 0


def test_entry_loader_uses_native_factory(monkeypatch):
    import datafarm.entry.native_scene_rollout as rollout
    calls = []
    def factory(config, *, seed):
        calls.append((config, seed))
        return {'native_host': 'fixture'}
    monkeypatch.setattr(rollout, 'factory', factory)
    assert replay._load_resources({'config': 'fixture'}, 7) == {'native_host': 'fixture'}
    assert calls == [({'config': 'fixture'}, 7)]


def test_contact_timing_differences_do_not_fake_contact_qualification():
    expected, actual = [state(i) for i in range(3)], [state(i) for i in range(3)]
    row = dict(a='robot', b=None, body_a='tool', body_b='ground', dist_m=-.001)
    expected[1]['contacts']['rows'] = [row]
    actual[2]['contacts']['rows'] = [row]
    evidence = replay.contact_diagnostics(expected, actual, replay.DT)
    assert evidence['different_sample_steps'] == [1, 2]
    assert evidence['first_contact_timing'][0]['delta_s'] == replay.DT
    assert evidence['status'] == 'unverified' and evidence['within_cycle_timing'] == 'unknown'
    assert evidence['source_samples'][1]['rows'] == [row]


def native_resources(tmp_path, monkeypatch):
    """Real compiled/stepped minimal model; task/admission schema ports are fixtures."""
    mj = pytest.importorskip('mujoco')
    from datafarm.adapters.sim import mujoco_assets
    from datafarm.adapters.sim.mujoco_runtime import NativeScene, build_scene
    inertial = '<inertial><mass value=".1"/><inertia ixx=".01" ixy="0" ixz="0" iyy=".01" iyz="0" izz=".01"/></inertial>'
    urdf = tmp_path / 'robot.urdf'
    urdf.write_text('<robot name="fixture">' + ''.join('<link name="' + n + '">' + inertial + '</link>'
                    for n in ('base', 'tool0', 'finger')) +
                    '<joint name="slide" type="prismatic"><parent link="base"/><child link="tool0"/>'
                    '<origin xyz="0 0 .1"/><axis xyz="1 0 0"/><limit lower="0" upper=".06" effort="10" velocity="1"/></joint>'
                    '<joint name="follower" type="prismatic"><parent link="tool0"/><child link="finger"/>'
                    '<origin xyz="0 0 .1"/><axis xyz="1 0 0"/><limit lower="0" upper=".03" effort="10" velocity="1"/>'
                    '<mimic joint="slide" multiplier=".5"/></joint></robot>')
    packages = {}
    for asset in ('robot', 'object', 'cabinet'):
        path = tmp_path / asset; path.mkdir(); packages[asset] = path
    mujoco_assets.convert_robot(urdf, tmp_path, packages['robot'],
                               {'actuators': {'slide': {'kp': 300, 'kv': 10}}, 'tcp_bodies': ['finger']})
    (packages['object'] / 'model.xml').write_text('<mujoco><worldbody><body name="asset_root"><freejoint name="root"/>'
        '<geom type="sphere" size=".03" mass=".2"/></body></worldbody></mujoco>')
    (packages['cabinet'] / 'model.xml').write_text('<mujoco><worldbody><body name="asset_root">'
        '<body name="drawer"><joint name="passive" type="slide" axis="1 0 0" range="0 .2" damping=".1"/>'
        '<geom type="box" size=".03 .03 .03" mass=".2"/></body></body></worldbody></mujoco>')
    graph = {'backend': {'name': 'mujoco', 'version': mj.__version__, 'physics': 'mujoco_native'},
             'scene_id': 'scene.fixture', 'nodes': [dict(node_id=n, asset_id=n, semantic_tag='robot' if n == 'robot' else 'object',
                    pose=dict(frame_id='world', position_m=[i, 0, 1.], quaternion_xyzw=[0, 0, 0, 1]))
                    for i, n in enumerate(packages)],
             'checks': {'settle': {'stable': True}, 'penetration': {'ok': True}, 'reachability': {'ok': True}}}
    descriptor = discover_urdf(urdf.read_bytes())
    profile = ControlProfile(replay.DT, 80, .04, .1, 1., {'slide': .1}, .002, .08, 6, 240, 500, 10, 10,
                             reference_speed_fraction=.6)
    store = ArtifactStore(tmp_path / 'store')
    refs = {n: store.put_json('ir.asset-record', {'asset_id': n, 'files': [
        {'format': 'urdf', 'artifact': {'sha256': descriptor['source_sha256']}}] if n == 'robot' else []}).to_dict()
        for n in packages}
    graph['assets'] = [dict(asset_id=n, record=r) for n, r in refs.items()]
    manifests = {n: store.put_json('sim.mujoco-asset-manifest', {'identity': {'record': r, 'mujoco': mj.__version__}}).to_dict()
                 for n, r in refs.items()}
    graph['asset_bundle'] = store.put_json('sim.mujoco-asset-bundle', {'assets': manifests}).to_dict()
    evidence = store.put_json('scene.check-evidence', {'ok': True, 'asset_bundle': graph['asset_bundle']}).to_dict()
    runtime = dict(backend='mujoco_native', version=mj.__version__, substeps=8,
                   binding_sha256='temporary', control_dt_s=replay.DT, physics_dt_s=replay.DT / 8,
                   control_profile=profile.to_dict(), solver={}, initial_joint_positions={'slide': .02},
                   settle_steps=20, assembly_evidence=evidence, asset_bundle=graph['asset_bundle'])
    temporary = NativeScene(build_scene(graph, packages), graph, descriptor, None, profile)
    runtime['binding_sha256'] = temporary.binding['binding_sha256']
    graph['runtime_profile'] = store.put_json('sim.runtime-profile', runtime).to_dict()
    binding = setup()
    binding.update(scene_ref=store.put_json('ir.scene-graph', graph).to_dict(), runtime_ref=graph['runtime_profile'],
                   node_ids=list(packages), asset_refs=list(refs.values()), control_profile=profile.to_dict(),
                   initialization={'reset': 'host_owned', 'settle_steps': 20, 'state_restore': 'unverified'},
                   source_sha256={n: sha256_file(importlib.import_module(n).__file__) for n in replay.RECORDING_MODULES})
    def fresh():
        host = NativeScene(build_scene(graph, packages), deepcopy(graph), descriptor, None, profile)
        host.record_refs = deepcopy(refs)
        host.records = {n: store.load(replay.ArtifactRef.from_dict(r)) for n, r in refs.items()}
        host.solver_config = {}
        return dict(store=store, native_host=host, control_profile=profile, settle_steps=20,
                    initial_joint_positions={'slide': .02}, **{k: binding[k] for k in
                    ('scene_ref', 'runtime_ref', 'task_ref', 'expert_ref', 'task_contract_ref')})
    # Only public task/request/assembly schema validation is a fixture. Native
    # source/ref/model/runtime/binding checks and physics execute unmodified.
    from datafarm.ir import scene_graph
    from datafarm.judge import contract_binding
    from datafarm.task import request_profile
    monkeypatch.setattr(scene_graph, 'validate', lambda graph: None)
    monkeypatch.setattr(contract_binding, 'verify_contract', lambda *a, **kw: None)
    monkeypatch.setattr(request_profile, 'validate_task_payload', lambda p: p)
    monkeypatch.setattr(request_profile, 'validate_request', lambda p: p)
    real_load = store.load
    monkeypatch.setattr(store, 'load', lambda ref: dict(request_id='request.fixture', original_request_ref=binding['original_request_ref'])
                        if ref.kind == 'task-request' else real_load(ref))
    monkeypatch.setattr(store, 'load_bytes', lambda ref: b'fixture')
    monkeypatch.setattr(store, 'document', lambda ref: SimpleNamespace(artifact_id=binding['task_revision'],
        payload=dict(task_revision=binding['task_revision'], task_id=binding['task_id'], scene_id=graph['scene_id'], request_id='request.fixture'),
        evidence=[replay.ArtifactRef.from_dict(binding['scene_ref'])], predecessors=[replay.ArtifactRef.from_dict(binding['request_ref'])]))
    monkeypatch.setattr(replay, '_input_pins', lambda *a: {'fixture': 'pin'})
    monkeypatch.setattr(replay, '_load_resources', lambda *a: fresh())
    return binding, fresh


def captured_native_episode(binding, fresh):
    host = fresh()['native_host']
    host.reset({'slide': .02}, 20)
    # Nonzero qvel, passive articulation and rotated moving free root at initial.
    mj, data, model = host.mj, host.data, host.model
    data.qpos[host.joints['cabinet/passive'].qposadr[0]] = .07
    data.qvel[host.joints['cabinet/passive'].dofadr[0]] = .013
    joint = model.joint('object/root'); address, dof = joint.qposadr[0], joint.dofadr[0]
    data.qpos[address + 3:address + 7] = [math.sqrt(.5), 0., 0., math.sqrt(.5)]
    data.qvel[dof:dof + 6] = [.02, -.01, .03, .1, .2, -.1]
    mj.mj_forward(model, data)
    states, targets = [host.snapshot(0, replay.DT)], []
    for i in range(12):
        target = {'slide': .03 + i * .0005}
        host.step(target, {})
        targets.append(host.begin(host.drives))
        states.append(host.snapshot(i + 1, replay.DT))
    return episode(binding, states, targets)


def test_real_mujoco_initial_restore_and_action_evolution(tmp_path, monkeypatch):
    binding, fresh = native_resources(tmp_path, monkeypatch)
    payload = captured_native_episode(binding, fresh)
    host = replay.NativeActionReplayHost(setup=binding, config={}, seed=0, qualification='software_fixture')
    report = replay.verify_native_action_replay(payload, host, TOL, verifier_id='fixture.reviewer')
    assert report['status'] == 'verified', report
    assert report['checked_states'] == 13 and host.native.step_attempts == 12
    assert host.native.data.time == pytest.approx((20 + 12) * replay.DT)
    assert host.native.read_joint('cabinet/passive')[0] != .07
    assert payload['state_trace'][-1]['robot']['q'] != payload['state_trace'][0]['robot']['q']
    assert host.model_sha256 == replay._model_sha256(host.native)
    assert not host.native._lock.locked()
    assert report['qualification'] == 'software_fixture'


def test_real_mujoco_changed_recorded_action_causes_divergence(tmp_path, monkeypatch):
    binding, fresh = native_resources(tmp_path, monkeypatch)
    payload = captured_native_episode(binding, fresh)
    payload['actions'][3]['applied_joint_targets']['slide'] = .055
    host = replay.NativeActionReplayHost(setup=binding, config={}, seed=0, qualification='software_fixture')
    report = replay.verify_native_action_replay(payload, host, TOL, verifier_id='fixture.reviewer')
    assert report['status'] == 'rejected' and 4 in report['mismatched_steps']
    assert report['checked_states'] == 13 and host.native.step_attempts == 12


def test_real_mujoco_initial_only_restore_and_passive_drive_rejection(tmp_path, monkeypatch):
    binding, fresh = native_resources(tmp_path, monkeypatch)
    payload = captured_native_episode(binding, fresh)
    host = replay.NativeActionReplayHost(setup=binding, config={}, seed=0, qualification='software_fixture')
    assert host.acquire()
    host.restore(payload['state_trace'][0])
    with pytest.raises(ValueError, match='initial-only'):
        host.restore(payload['state_trace'][0])
    with pytest.raises(ValueError, match='complete recorded'):
        host.apply({'slide': .03, 'follower': .015})
    assert host.native.step_attempts == 0
    host.release()


@pytest.mark.parametrize('change', ['scene_ref', 'asset_refs', 'runtime_ref', 'source_missing', 'source_changed', 'source_extra',
                                   'nodes', 'descriptor', 'model', 'initialization', 'records', 'clock'])
def test_native_source_binding_rejects_mismatch(tmp_path, monkeypatch, change):
    binding, fresh = native_resources(tmp_path, monkeypatch)
    resources = fresh()
    if change in ('scene_ref', 'runtime_ref'):
        binding[change] = {**binding[change], 'sha256': 'b' * 64}
    elif change == 'asset_refs': binding['asset_refs'] = binding['asset_refs'][:-1]
    elif change == 'source_missing': binding['source_sha256'].pop(replay.RECORDING_MODULES[0])
    elif change == 'source_changed': binding['source_sha256'][replay.RECORDING_MODULES[0]] = 'b' * 64
    elif change == 'source_extra': binding['source_sha256']['arbitrary_plugin'] = 'b' * 64
    elif change == 'nodes': binding['node_ids'].reverse()
    elif change == 'descriptor': resources['native_host'].binding['descriptor']['source_sha256'] = 'b' * 64
    elif change == 'records': resources['native_host'].records = {}
    elif change == 'clock': resources['native_host'].model.opt.timestep *= 2
    elif change == 'initialization': binding['initialization']['settle_steps'] = 0
    elif change == 'model':
        host = replay.NativeActionReplayHost(setup=binding, config={}, seed=0, qualification='software_fixture')
        host.native.model.dof_damping[0] += .2
        with pytest.raises(ValueError, match='compiled model'):
            host.source_binding()
        return
    with pytest.raises(ValueError):
        replay.validate_source_binding(binding, resources)



def test_entry_stores_separate_episode_bound_report(tmp_path, monkeypatch):
    host = software_host(monkeypatch)
    payload = episode()
    original = deepcopy(payload)
    store = ArtifactStore(tmp_path / 'store')
    monkeypatch.setattr(store, 'document', lambda reference: SimpleNamespace(payload=payload))
    monkeypatch.setattr(replay, '_load_resources', lambda *a: {'store': store})
    monkeypatch.setattr(replay, 'NativeActionReplayHost', lambda **kw: host)
    # Source_binding has its own fixtures; the real report persistence is exercised.
    monkeypatch.setattr(host, 'source_binding', lambda: deepcopy(payload['setup']))
    ref = {'kind': 'episode-ir', 'sha256': 'a' * 64, 'media_type': 'application/json'}
    report, receipt = replay.replay_native_episode({}, ref, TOL, seed=0, verifier_id='fixture.reviewer')
    assert receipt.kind == 'action-replay-report'
    assert store.load(receipt) == report and report['episode_ref'] == ref
    assert report['status'] == 'verified' and payload == original
    assert set(report['verifier_source_sha256']) == {'entry', 'comparison', 'state_schema'}


def test_entry_rejects_non_episode_before_factory(monkeypatch):
    monkeypatch.setattr(replay, '_load_resources', lambda *a: pytest.fail('no factory call expected'))
    with pytest.raises(ValueError, match='Episode IR'):
        replay.replay_native_episode({}, setup()['task_ref'], TOL, seed=0, verifier_id='fixture.reviewer')


def test_incomplete_episode_never_steps(monkeypatch):
    host = software_host(monkeypatch)
    payload = episode()
    payload['state_trace'].pop(); payload['contacts'].pop()
    payload['termination'] = {'status': 'error', 'reason_code': 'interrupted', 'trace_complete': False}
    report = replay.verify_native_action_replay(payload, host, TOL, verifier_id='fixture.reviewer')
    assert report['status'] == 'error' and host.native.step_attempts == 0
    assert 'incomplete trace' in report['native_diagnostics']['failures'][0]['reason']


def test_real_mujoco_contacts_remain_sampled_unverified(tmp_path, monkeypatch):
    binding, fresh = native_resources(tmp_path, monkeypatch)
    producer = fresh()['native_host']
    producer.reset({'slide': .02}, 20)
    joint = producer.model.joint('object/root')
    producer.data.qpos[joint.qposadr[0] + 2] = .031
    producer.data.qvel[joint.dofadr[0]:joint.dofadr[0] + 6] = 0
    producer.mj.mj_forward(producer.model, producer.data)
    states, targets = [producer.snapshot(0, replay.DT)], []
    for i in range(16):
        producer.step({'slide': .02}, {})
        targets.append(producer.begin(producer.drives))
        states.append(producer.snapshot(i + 1, replay.DT))
    payload = episode(binding, states, targets)
    assert any(s['contacts']['rows'] for s in states)
    host = replay.NativeActionReplayHost(setup=binding, config={}, seed=0, qualification='software_fixture')
    report = replay.verify_native_action_replay(payload, host, TOL, verifier_id='fixture.reviewer')
    assert report['checked_states'] == 17
    assert report['contact_diagnostics']['source_samples'] == payload['contacts']
    assert report['contact_diagnostics']['replay_samples']
    assert report['contact_replay'] == 'unverified'
    assert report['native_diagnostics']['hidden_solver_restore'] == 'unknown'
    # A settled solver warmstart is not present in Episode; contact replay may
    # diverge. Do not turn this test into evidence of bitwise/contact equivalence.
    assert report['status'] in ('verified', 'rejected')


def test_real_mujoco_missing_joint_coverage_fails_initial_restore(tmp_path, monkeypatch):
    binding, fresh = native_resources(tmp_path, monkeypatch)
    initial = captured_native_episode(binding, fresh)['state_trace'][0]
    initial['entities']['cabinet']['joints'] = []
    host = replay.NativeActionReplayHost(setup=binding, config={}, seed=0, qualification='software_fixture')
    assert host.acquire()
    with pytest.raises(ValueError, match='joint coverage'):
        host.restore(initial)
    assert host.unhealthy and host.native.step_attempts == 0
    host.release()


def test_real_mujoco_unknown_step_no_retry(tmp_path, monkeypatch):
    binding, fresh = native_resources(tmp_path, monkeypatch)
    payload = captured_native_episode(binding, fresh)
    host = replay.NativeActionReplayHost(setup=binding, config={}, seed=0, qualification='software_fixture')
    advance = host.native._advance
    def interrupted():
        advance()
        raise RuntimeError('interrupted after eight real physics substeps')
    monkeypatch.setattr(host.native, '_advance', interrupted)
    report = replay.verify_native_action_replay(payload, host, TOL, verifier_id='fixture.reviewer')
    assert report['status'] == 'error' and report['checked_states'] == 1
    assert host.native.step_attempts == 1 and host.native.step_outcome_unknown
    assert 'eight real physics' in report['native_diagnostics']['failures'][0]['reason']
    assert not host.native._lock.locked() and not host.acquire()
    assert host.native.step_attempts == 1




def test_real_mujoco_actuator_port_cannot_be_remapped(tmp_path, monkeypatch):
    binding, fresh = native_resources(tmp_path, monkeypatch)
    host = replay.NativeActionReplayHost(setup=binding, config={}, seed=0, qualification='software_fixture')
    host.native.drives = {'follower': 0}
    with pytest.raises(ValueError, match='port binding changed'):
        host.source_binding()
    assert host.unhealthy and host.native.step_attempts == 0


@pytest.mark.parametrize('phase', ['snapshot', 'release', 'postflight'])
def test_runtime_failure_details_are_not_swallowed(monkeypatch, phase):
    host = software_host(monkeypatch)
    if phase == 'snapshot':
        monkeypatch.setattr(host.native, 'snapshot', lambda *a: (_ for _ in ()).throw(RuntimeError('measurement unavailable')))
    elif phase == 'release':
        release = host.native.release
        def failed_release():
            release()
            raise RuntimeError('release outcome failed')
        monkeypatch.setattr(host.native, 'release', failed_release)
    else:
        source = host.source_binding
        def changed_source():
            if host.steps:
                monkeypatch.setattr(replay, '_input_pins', lambda *a: {'fixture': 'changed_after_replay'})
            return source()
        monkeypatch.setattr(host, 'source_binding', changed_source)
    report = replay.verify_native_action_replay(episode(), host, TOL, verifier_id='fixture.reviewer')
    assert report['status'] == 'error'
    assert report['native_diagnostics']['failures']
    assert not host.native.lock.locked()


def test_real_mujoco_fixed_root_is_not_teleported_to_source(tmp_path, monkeypatch):
    binding, fresh = native_resources(tmp_path, monkeypatch)
    payload = captured_native_episode(binding, fresh)
    for measured in payload['state_trace']:
        measured['entities']['cabinet']['position_m'][0] += .2
    # The intended negative compares a newly authored, shifted source fixture
    # with an unmodified fixed-root model. An old terminal seal must reject;
    # reseal the synthetic fixture, never disable the production source check.
    with pytest.raises(ValueError, match='terminal event differs'):
        source_event(payload)
    payload['termination']['event'] = terminal_event(payload)
    source_event(payload)
    host = replay.NativeActionReplayHost(setup=binding, config={}, seed=0, qualification='software_fixture')
    report = replay.verify_native_action_replay(payload, host, TOL, verifier_id='fixture.reviewer')
    assert report['status'] == 'rejected' and 0 in report['mismatched_steps']
    assert host.native.body_pose(host.native.roots['cabinet'])['position_m'][0] == pytest.approx(2.)
    assert report['checked_states'] == 13


def test_entry_retains_host_initialization_failure(tmp_path, monkeypatch):
    payload = episode()
    store = ArtifactStore(tmp_path / 'store')
    monkeypatch.setattr(store, 'document', lambda reference: SimpleNamespace(payload=payload))
    monkeypatch.setattr(replay, '_load_resources', lambda *a: {'store': store})
    def refused(**kw):
        raise ValueError('native source fingerprint mismatch at host initialization')
    monkeypatch.setattr(replay, 'NativeActionReplayHost', refused)
    ref = {'kind': 'episode-ir', 'sha256': 'a' * 64, 'media_type': 'application/json'}
    report, receipt = replay.replay_native_episode({}, ref, TOL, seed=0, verifier_id='fixture.reviewer')
    assert report['status'] == 'error' and report['checked_states'] == 0
    assert report['native_diagnostics']['source_qualification'] == 'failed'
    assert 'fingerprint mismatch' in report['native_diagnostics']['failures'][0]['reason']
    assert store.load(receipt) == report


def test_shifted_fixed_root_source_fixture_requires_new_terminal_seal():
    """Software-only seal regression; does not qualify native fixed-root physics."""
    payload = episode()
    old_event = deepcopy(payload['termination']['event'])
    for measured in payload['state_trace']:
        measured['entities']['robot']['position_m'][0] += .2
    with pytest.raises(ValueError, match='terminal event differs'):
        source_event(payload)
    payload['termination']['event'] = terminal_event(payload)
    event, origin = source_event(payload)
    assert origin == 'recorded' and event['event_id'] != old_event['event_id']
    assert payload['state_trace'][-1]['entities']['robot']['position_m'][0] == .2
