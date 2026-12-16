"""Source-bound action-driven NativeScene replay, separate from state playback.

Only the initial measured state is restored. All later states come from eight
physics substeps driven by complete, recorded actuator readbacks.
"""
from __future__ import annotations

from copy import deepcopy
import importlib
import math
from pathlib import Path
import threading

from datafarm.expert.episode import validate_episode
from datafarm.expert.replay import PROFILE, TOLERANCES, validate_tolerances, verify_action_replay
from datafarm.ir.episode_state import validate_state
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import sha256_file
from datafarm.kernel.schema import canonical_json_bytes, validate_ref
from datafarm.simulation.robot_binding import verify_binding

# Exact recorder pin inventory, not arbitrary module names supplied by an Episode.
RECORDING_MODULES = (
    'datafarm.entry.native_scene_rollout', 'datafarm.adapters.sim.mujoco_runtime',
    'datafarm.entry.scene_job', 'datafarm.adapters.agent_harness.scene_execution',
    'datafarm.adapters.agent_harness.scene_worker', 'datafarm.expert.episode',
    'datafarm.simulation.tcp_control', 'datafarm.simulation.robot_binding',
    'datafarm.entry.mujoco_scene_check', 'datafarm.entry.mujoco_migration',
    'datafarm.adapters.sim.mujoco_assets',
)
DT = 1 / 120
SUBSTEPS = 8


def _load_resources(config, seed):
    # Entry owns loading/admission. Do not launch an expert or reuse its clock.
    from datafarm.entry.native_scene_rollout import factory
    return factory(config, seed=seed)


def _input_pins(config, seed):
    work = Path(config['work'])
    paths = [work / 'prepared.json', work / 'mujoco' / 'migration.json',
             Path(config['layout']), Path(config['native_config']),
             Path(config['scene_check_by_seed'][str(seed)]), Path(config['expert_snapshot'])]
    return {str(path.resolve()): sha256_file(path) for path in paths}


def _model_sha256(host):
    """Fingerprint the actual compiled model, including drives/solver parameters."""
    import hashlib
    import numpy as np
    buffer = np.empty(host.mj.mj_sizeModel(host.model), dtype=np.uint8)
    host.mj.mj_saveModel(host.model, buffer=buffer)
    return hashlib.sha256(buffer.tobytes()).hexdigest()


def _port_signature(host):
    # Bind mutable lookup tables to an independently reconstructed native host.
    return {'binding': host.binding, 'nodes': host.nodes, 'drives': host.drives,
            'roots': {name: body.id for name, body in host.roots.items()},
            'bodies': {name: body.id for name, body in host.bodies.items()},
            'joints': {name: joint.id for name, joint in host.joints.items()}}


def validate_source_binding(setup, resources):
    """Revalidate loaded source artifacts, runtime, public contract and code pins."""
    from datafarm.ir import scene_graph
    from datafarm.judge.contract_binding import verify_contract
    from datafarm.task.request_profile import validate_request, validate_task_payload

    store, host = resources['store'], resources['native_host']
    for key in ('scene_ref', 'runtime_ref', 'task_ref', 'expert_ref', 'task_contract_ref'):
        if resources[key] != setup.get(key):
            raise ValueError('native replay resource reference differs: ' + key)
    graph = store.load(ArtifactRef.from_dict(setup['scene_ref']))
    scene_graph.validate(graph)
    if graph['backend'] != scene_graph.NATIVE_MUJOCO_BACKEND or graph != host.graph:
        raise ValueError('native replay scene/backend differs')
    if setup['node_ids'] != list(host.nodes) or setup['node_ids'] != [n['node_id'] for n in graph['nodes']]:
        raise ValueError('native replay node coverage/order differs')
    if setup['asset_refs'] != [row['record'] for row in graph['assets']]:
        raise ValueError('native replay AssetRecord coverage/order differs')
    refs = {row['asset_id']: row['record'] for row in graph['assets']}
    if (host.nodes != {n['node_id']: n['asset_id'] for n in graph['nodes']}
            or set(host.roots) != set(host.nodes)):
        raise ValueError('native replay entity measurement bindings differ')
    if refs != host.record_refs:
        raise ValueError('native replay host AssetRecord bindings differ')
    records = {asset: store.load(ArtifactRef.from_dict(ref)) for asset, ref in refs.items()}
    if records != host.records:
        raise ValueError('native replay measurement records differ')
    runtime = store.load(ArtifactRef.from_dict(setup['runtime_ref']))
    if type(resources['settle_steps']) is not int or not 1 <= resources['settle_steps'] <= 1200:
        raise ValueError('native replay requires source-qualified settling steps')
    if (graph['runtime_profile'] != setup['runtime_ref'] or runtime['backend'] != 'mujoco_native'
            or runtime['version'] != host.mj.__version__ or runtime['version'] != host.manifest['version']
            or runtime['binding_sha256'] != host.binding['binding_sha256']
            or runtime['substeps'] != SUBSTEPS or host.manifest['substeps'] != SUBSTEPS
            or runtime['control_dt_s'] != DT or setup['control_dt_s'] != DT or host.dt_s != DT
            or runtime['physics_dt_s'] != host.model.opt.timestep
            or not math.isclose(host.model.opt.timestep * SUBSTEPS, DT, rel_tol=0, abs_tol=1e-12)
            or runtime['control_profile'] != setup.get('control_profile')
            or runtime['control_profile'] != host.profile.to_dict()
            or host.profile != resources['control_profile']
            or runtime['solver'] != host.solver_config
            or runtime['initial_joint_positions'] != resources['initial_joint_positions']
            or runtime['settle_steps'] != resources['settle_steps']
            or setup.get('initialization') != {'reset': 'host_owned', 'settle_steps': resources['settle_steps'],
                                               'state_restore': 'unverified'}):
        raise ValueError('native replay runtime/initialization differs')
    bundle = store.load(ArtifactRef.from_dict(graph['asset_bundle']))
    if runtime['asset_bundle'] != graph['asset_bundle'] or set(bundle['assets']) != set(refs):
        raise ValueError('native replay migrated asset coverage differs')
    for asset, ref in bundle['assets'].items():
        manifest = store.load(ArtifactRef.from_dict(ref))
        if manifest['identity']['record'] != refs[asset] or manifest['identity']['mujoco'] != runtime['version']:
            raise ValueError('native replay migrated asset fingerprint differs')
    evidence = store.load(ArtifactRef.from_dict(runtime['assembly_evidence']))
    if (evidence.get('ok') is not True or evidence['asset_bundle'] != graph['asset_bundle']
            or not all(graph['checks'][key][field] for key, field in
                       (('settle', 'stable'), ('penetration', 'ok'), ('reachability', 'ok')))):
        raise ValueError('native replay scene admission failed')
    verify_binding(host.binding)
    robot_asset = host.nodes[host.robot_node]
    hashes = [row['artifact']['sha256'] for row in records[robot_asset]['files'] if row['format'] == 'urdf']
    if hashes != [host.binding['descriptor']['source_sha256']]:
        raise ValueError('native replay robot descriptor/source differs')
    if set(setup['source_sha256']) != set(RECORDING_MODULES):
        raise ValueError('native replay requires the complete recording source pin inventory')
    for name in RECORDING_MODULES:
        if sha256_file(importlib.import_module(name).__file__) != setup['source_sha256'][name]:
            raise ValueError('native replay recording source fingerprint differs: ' + name)
    task = store.document(ArtifactRef.from_dict(setup['task_ref']))
    payload = validate_task_payload(task.payload)
    request = validate_request(store.load(ArtifactRef.from_dict(setup['request_ref'])))
    store.load_bytes(ArtifactRef.from_dict(setup['original_request_ref']))
    store.load_bytes(ArtifactRef.from_dict(setup['expert_ref']))
    if (task.artifact_id != setup['task_revision'] or payload['task_revision'] != setup['task_revision']
            or payload['task_id'] != setup['task_id'] or payload['scene_id'] != graph['scene_id']
            or setup['scene_ref'] not in [ref.to_dict() for ref in task.evidence]
            or [ref.to_dict() for ref in task.predecessors] != [setup['request_ref']]
            or payload['request_id'] != request['request_id']
            or request['original_request_ref'] != setup['original_request_ref']):
        raise ValueError('native replay task/request lineage differs')
    verify_contract(store, setup['task_contract_ref'], task_ref=setup['task_ref'], scene_ref=setup['scene_ref'])
    return deepcopy(setup)


class NativeActionReplayHost:
    """One-shot independent NativeScene/clock; failed outcomes poison this host.

    ``software_fixture`` must be explicit for injected/fixture resources. The
    default is source-bound runtime evidence, not independent physical acceptance.
    """
    def __init__(self, *, setup, config, seed, qualification='source_bound_runtime'):
        if qualification not in ('software_fixture', 'source_bound_runtime'):
            raise ValueError('explicit native replay qualification required')
        self.setup, self.config, self.seed = deepcopy(setup), deepcopy(config), seed
        self._qualification = qualification
        self.failures, self.measured_states = [], []
        self.owned = self.pending = self.restored = self.unhealthy = self.used = False
        self.owner = None
        self.steps = 0
        self.input_pins = _input_pins(self.config, seed)
        self.resources = _load_resources(self.config, seed)
        self.native = self.resources['native_host']
        if (self.native.control_step or self.native.step_attempts or self.native.recorder is not None
                or not self.native.healthy or self.native.step_outcome_unknown):
            raise ValueError('independent fresh native replay host required')
        if self.native.model.nu != len(self.native.drives):
            raise ValueError('native replay requires all actuators to be known position drives')
        self.model_sha256 = _model_sha256(self.native)
        self.source_binding()

    def qualification(self):
        return self._qualification

    def _failure(self, phase, error):
        self.failures.append({'phase': phase, 'control_step': self.steps,
                              'exception_type': type(error).__name__,
                              'reason': str(error), 'reason_code': getattr(error, 'code', None),
                              'step_outcome_unknown': bool(self.native.step_outcome_unknown)})
        self.unhealthy = True

    def source_binding(self):
        try:
            if _input_pins(self.config, self.seed) != self.input_pins:
                raise ValueError('native replay deployment input fingerprint changed')
            # Re-read package bytes and source admission through the same factory.
            current = _load_resources(self.config, self.seed)
            validate_source_binding(self.setup, current)
            validate_source_binding(self.setup, self.resources)
            if _port_signature(current['native_host']) != _port_signature(self.native):
                raise ValueError('native replay measurement/actuator port binding changed')
            if (_model_sha256(current['native_host']) != self.model_sha256
                    or _model_sha256(self.native) != self.model_sha256):
                raise ValueError('native replay compiled model fingerprint changed')
            if _input_pins(self.config, self.seed) != self.input_pins:
                raise ValueError('native replay deployment changed while loading')
            return deepcopy(self.setup)
        except Exception as error:
            self._failure('source_binding', error)
            raise

    def acquire(self):
        if self.unhealthy or self.used or self.owned or not self.native.acquire():
            self.failures.append({'phase': 'acquire', 'control_step': self.steps,
                                  'reason': 'native replay owner busy or one-shot host unavailable',
                                  'reason_code': 'NATIVE_REPLAY_OWNER_UNAVAILABLE',
                                  'step_outcome_unknown': bool(self.native.step_outcome_unknown)})
            return False
        self.owned, self.used, self.owner = True, True, threading.get_ident()
        return True

    def _owner(self):
        if not self.owned or self.owner != threading.get_ident():
            raise ValueError('exclusive native replay thread owner required')

    def release(self):
        self._owner()
        try:
            self.native.release()
            self.owned, self.owner = False, None
        except Exception as error:
            self._failure('release', error)
            raise

    def _ready(self):
        self._owner()
        if self.unhealthy or not self.native.healthy or self.native.step_outcome_unknown:
            raise ValueError('native replay requires a new qualified host; unknown outcome is not retried')
        if not math.isclose(self.native.model.opt.timestep * SUBSTEPS, DT, rel_tol=0, abs_tol=1e-12):
            raise ValueError('native replay physics clock changed')

    def restore(self, state):
        self._ready()
        if self.restored or self.pending or self.steps:
            raise ValueError('native replay permits initial-only state restore')
        try:
            import numpy as np
            host, mj, model, data = self.native, self.native.mj, self.native.model, self.native.data
            state = validate_state(state, node_ids=self.setup['node_ids'], step=0, dt=DT)
            # Reset once, not the settling trajectory; retain measured passive q/dq.
            mj.mj_resetData(model, data)
            covered = set()
            for node, root in host.roots.items():
                reading = state['entities'][node]
                if reading['asset_id'] != host.nodes[node]:
                    raise ValueError('native initial entity asset identity differs')
                joints = {name.removeprefix(node + '/'): joint for name, joint in host.joints.items()
                          if name.startswith(node + '/')}
                if list(joints) != [row['name'] for row in reading['joints']]:
                    raise ValueError('native initial joint coverage/order differs')
                links = {name.removeprefix(node + '/') for name in host.bodies if name.startswith(node + '/')}
                if links != set(reading['links']):
                    raise ValueError('native initial link coverage differs')
                index = int(model.body_jntadr[root.id])
                if index >= 0 and model.jnt_type[index] == mj.mjtJoint.mjJNT_FREE:
                    if model.body_parentid[root.id] != 0:
                        raise ValueError('native free root must be world-level')
                    address, dof = int(model.jnt_qposadr[index]), int(model.jnt_dofadr[index])
                    q = [reading['quaternion_xyzw'][3], *reading['quaternion_xyzw'][:3]]
                    data.qpos[address:address + 7] = reading['position_m'] + q
                    data.qvel[dof:dof + 3] = reading['linear_velocity_m_s']
                    rotation = np.empty(9)
                    mj.mju_quat2Mat(rotation, np.asarray(q))
                    # MuJoCo free angular qvel is body-local; observations are world.
                    data.qvel[dof + 3:dof + 6] = rotation.reshape(3, 3).T @ reading['angular_velocity_rad_s']
                    covered.add(index)
                for row in reading['joints']:
                    joint = joints[row['name']]
                    sliding = model.jnt_type[joint.id] == mj.mjtJoint.mjJNT_SLIDE
                    if row['type'] != ('prismatic' if sliding else 'revolute'):
                        raise ValueError('native initial joint type differs')
                    data.qpos[joint.qposadr[0]], data.qvel[joint.dofadr[0]] = row['q'], row['dq']
                    covered.add(joint.id)
            if covered != set(range(model.njnt)):
                raise ValueError('native initial state lacks free/ball/internal joint coverage')
            # Recorder time is relative to the end of its configured settling.
            self.clock_origin_s = self.resources['settle_steps'] * DT
            data.time = self.clock_origin_s + state['time_s']
            host.set_targets(self.resources['initial_joint_positions'])
            mj.mj_forward(model, data)
            host.control_step, host.step_attempts = 0, 0
            self.restored = True
        except Exception as error:
            self._failure('restore', error)
            raise

    def apply(self, targets):
        self._ready()
        try:
            if not self.restored or self.pending:
                raise ValueError('native replay input requires a restored host and no pending input')
            if not isinstance(targets, dict) or set(targets) != set(self.native.drives):
                raise ValueError('complete recorded native position-drive inputs required')
            # Existing binding rejects passive/mimic/out-of-limit targets; no clipping.
            self.native.set_targets(targets)
            readback = self.native.begin(self.native.drives)
            if readback != targets:
                raise ValueError('native replay actuator readback differs')
            self.pending = True
            return readback
        except Exception as error:
            self._failure('apply', error)
            raise

    def step(self):
        self._ready()
        try:
            if not self.pending:
                raise ValueError('native replay step has no complete applied input')
            host = self.native
            host.step_attempts += 1
            host.step_outcome_unknown = True
            # NativeScene._advance is exactly mj_step(nstep=8) + forward/health.
            host._advance()
            import numpy as np
            if (host.data.warning.number.any() or not np.isfinite(host.data.qpos).all()
                    or not np.isfinite(host.data.qvel).all() or not np.isfinite(host.data.qacc).all()):
                raise ValueError('native replay nonfinite state or solver warning')
            if not math.isclose(host.data.time, self.clock_origin_s + (self.steps + 1) * DT,
                                rel_tol=0, abs_tol=1e-9):
                raise ValueError('native replay measured physics clock differs')
            self.steps += 1
            host.control_step = self.steps
            host.step_outcome_unknown = self.pending = False
        except Exception as error:
            self.native.healthy = False
            self._failure('step', error)
            raise

    def snapshot(self, step):
        self._ready()
        try:
            if not self.restored or self.pending or type(step) is not int or step != self.steps:
                raise ValueError('native replay snapshot control clock differs')
            if not math.isclose(self.native.data.time, self.clock_origin_s + step * DT,
                                rel_tol=0, abs_tol=1e-9):
                raise ValueError('native replay snapshot physics clock differs')
            actual = validate_state(self.native.snapshot(step, DT), node_ids=self.setup['node_ids'], step=step, dt=DT)
            self.measured_states.append(deepcopy(actual))
            return actual
        except Exception as error:
            self._failure('snapshot', error)
            raise


def contact_diagnostics(expected, actual, dt):
    """Retain raw cycle-end samples and sampled first-contact timing; no gate."""
    def first(samples):
        result = {}
        for state in samples:
            contact = state['contacts']
            if contact['availability'] != 'available' or contact['coverage'] != 'complete':
                continue
            for row in contact['rows']:
                if row['dist_m'] <= 0:
                    pair = tuple(sorted(((row['a'] or '', row['body_a']), (row['b'] or '', row['body_b']))))
                    result.setdefault(pair, state['control_step'])
        return result
    left, right = first(expected), first(actual)
    timing = []
    for pair in sorted(left.keys() | right.keys()):
        a, b = left.get(pair), right.get(pair)
        timing.append({'pair': [list(end) for end in pair], 'source_first_sample_step': a,
                       'replay_first_sample_step': b, 'delta_s': None if a is None or b is None else (b - a) * dt})
    return {'status': 'unverified', 'basis': 'cycle_end_snapshot_only', 'within_cycle_timing': 'unknown',
            'source_samples': [deepcopy(s['contacts']) for s in expected],
            'replay_samples': [deepcopy(s['contacts']) for s in actual], 'first_contact_timing': timing,
            'different_sample_steps': [i for i, (a, b) in enumerate(zip(expected, actual))
                                       if a['contacts'] != b['contacts']]}


def verify_native_action_replay(payload, host, tolerances, *, verifier_id):
    """Reuse the shared all-state comparator, retaining native failure details."""
    payload = validate_episode(payload)
    tolerances = validate_tolerances(tolerances)
    from datafarm.kernel.identifiers import logical_id
    logical_id(verifier_id, label='verifier_id')
    try:
        report = verify_action_replay(payload, host, tolerances, verifier_id=verifier_id)
    except Exception as error:
        # Shared verifier preflight raises outside its owned-runtime try/finally.
        report = {'schema': PROFILE, 'verifier_id': verifier_id, 'episode_id': payload['setup']['episode_id'],
                  'source_binding': deepcopy(payload['setup']), 'qualification': host.qualification(),
                  'status': 'error', 'reason_code': 'NATIVE_REPLAY_PREFLIGHT_ERROR', 'checked_states': 0,
                  'expected_states': len(payload['state_trace']), 'max_errors': {k: 0. for k in TOLERANCES},
                  'mismatched_steps': [], 'tolerances': tolerances, 'contact_replay': 'unverified',
                  'hidden_solver_state_restore': 'unverified', 'bitwise_replay': 'unverified'}
        if not host.failures:
            host._failure('preflight', error)
    report['native_diagnostics'] = {'failures': deepcopy(host.failures), 'step_attempts': host.native.step_attempts,
                                  'step_outcome_unknown': host.native.step_outcome_unknown,
                                  'state_restore': 'initial_only', 'physics_substeps': SUBSTEPS,
                                  'hidden_solver_restore': 'unknown', 'state_playback': 'not_performed',
                                  'initial_actuator_state': 'configured_reset_targets',
                                  'absolute_clock': 'configured_settle_offset_plus_episode_clock'}
    report['contact_diagnostics'] = contact_diagnostics(payload['state_trace'], host.measured_states, DT)
    canonical_json_bytes(report)
    return report


def replay_native_episode(config, episode_ref, tolerances, *, seed, verifier_id):
    """Load independently via native_scene_rollout.factory; store a separate report.

    Source-loading failures raise before physics (there may be no trusted store).
    Once the Episode/store is loaded, host/source/runtime failures are reported.
    """
    validate_ref(episode_ref, 'episode_ref')
    reference = ArtifactRef.from_dict(episode_ref)
    if reference.kind != 'episode-ir':
        raise ValueError('Episode IR reference required')
    resources = _load_resources(config, seed)
    store = resources['store']
    payload = validate_episode(store.document(reference).payload)
    tolerances = validate_tolerances(tolerances)
    from datafarm.kernel.identifiers import logical_id
    logical_id(verifier_id, label='verifier_id')
    try:
        host = NativeActionReplayHost(setup=payload['setup'], config=config, seed=seed)
    except Exception as error:
        report = {'schema': PROFILE, 'verifier_id': verifier_id, 'episode_id': payload['setup']['episode_id'],
                  'source_binding': deepcopy(payload['setup']), 'qualification': 'source_bound_runtime',
                  'status': 'error', 'reason_code': 'NATIVE_REPLAY_HOST_INITIALIZATION_ERROR',
                  'checked_states': 0, 'expected_states': len(payload['state_trace']),
                  'max_errors': {k: 0. for k in TOLERANCES}, 'mismatched_steps': [], 'tolerances': tolerances,
                  'contact_replay': 'unverified', 'hidden_solver_state_restore': 'unverified',
                  'bitwise_replay': 'unverified', 'native_diagnostics': {
                      'failures': [{'phase': 'host_initialization', 'exception_type': type(error).__name__,
                                    'reason': str(error), 'reason_code': getattr(error, 'code', None)}],
                      'step_attempts': 0, 'step_outcome_unknown': False,
                      'source_qualification': 'failed', 'hidden_solver_restore': 'unknown',
                      'state_playback': 'not_performed'},
                  'contact_diagnostics': contact_diagnostics(payload['state_trace'], [], DT)}
    else:
        report = verify_native_action_replay(payload, host, tolerances, verifier_id=verifier_id)
    report['episode_ref'] = reference.to_dict()
    import datafarm.expert.replay as comparison
    import datafarm.ir.episode_state as state_schema
    report['verifier_source_sha256'] = {'entry': sha256_file(Path(__file__)),
                                       'comparison': sha256_file(comparison.__file__),
                                       'state_schema': sha256_file(state_schema.__file__)}
    receipt = store.put_json('action-replay-report', report)
    return report, receipt
