"""Source-bound native recorder for the production scene-job isolated expert port."""
from copy import deepcopy
import importlib
from pathlib import Path

from datafarm.adapters.sim import mujoco_runtime as native
from datafarm.entry.mujoco_migration import load_migrated
from datafarm.entry.mujoco_scene_check import load_checked_scene, runtime_profile
from datafarm.entry.scene_files import load_prepared, robot_descriptor
from datafarm.entry.scene_rollout import SceneActions, _expert_failure_reason
from datafarm.expert.episode import EpisodeRecorder, episode_identity
from datafarm.judge.contract_binding import verify_contract
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import sha256_file, utc_now, read_json
from datafarm.simulation.tcp_control import ControlProfile
from datafarm.task.request_profile import validate_task_payload, validate_request


def validate_config(config, *, seed):
    """Reject incomplete deployment configuration before accessing simulator resources."""
    dev_only = config.get('dev_only', False) if isinstance(config, dict) else False
    if type(dev_only) is not bool:
        raise ValueError('explicit boolean development mode required')
    required = {'work', 'layout', 'native_config', 'scene_check_by_seed', 'task_ref',
                'expert_snapshot', 'expert_budget', 'family'}
    if not dev_only:
        required.add('task_contract_ref')
    elif config.get('task_contract_ref') is not None or config.get('judge_freeze') is not None:
        raise ValueError('DEV_ONLY cannot claim a frozen task contract')
    if not isinstance(config, dict) or required - set(config):
        raise ValueError('native deployment configuration missing required fields')
    if type(seed) is not int or seed < 0:
        raise ValueError('native seed must be a nonnegative integer')
    checks = config['scene_check_by_seed']
    if not isinstance(checks, dict) or str(seed) not in checks:
        raise ValueError('native seed has no independently checked scene')
    for name in ('work', 'layout', 'native_config', 'expert_snapshot'):
        value = config[name]
        if (not isinstance(value, str) or not value
                or not (Path(value).is_dir() if name == 'work' else Path(value).is_file())):
            raise ValueError('native deployment path unavailable: ' + name)
    if not isinstance(checks[str(seed)], str) or not Path(checks[str(seed)]).is_file():
        raise ValueError('native checked scene path unavailable')
    from datafarm.kernel.schema import validate_ref
    for name in ('task_ref',) if dev_only else ('task_ref', 'task_contract_ref'):
        validate_ref(config[name], name)
    if config['task_ref']['kind'] != 'task-ir' or (not dev_only and config['task_contract_ref']['kind'] != 'judge-episode-contract'):
        raise ValueError('native typed task and Judge contract required')
    from datafarm.kernel.identifiers import logical_id
    logical_id(config['family'], label='family')
    budget = config['expert_budget']
    import math
    if (not isinstance(budget, dict) or set(budget) != {'timeout_s', 'max_calls'}
            or type(budget['timeout_s']) not in (int, float) or not math.isfinite(budget['timeout_s'])
            or not 0 < budget['timeout_s'] <= 3600 or type(budget['max_calls']) is not int
            or not 1 <= budget['max_calls'] <= 100000):
        raise ValueError('native explicit expert budgets required')
    if config.get('online_capture') is not None:
        from datafarm.render.native_online_capture import validate_request as validate_capture
        validate_capture(config['online_capture'])
    return deepcopy(config)


def factory(config, *, seed):
    """Deployment must bind a checked scene per seed; no implicit task sampler."""
    # Keep the unknown-seed failure explicit for callers before validating paths.
    if not isinstance(config, dict):
        raise ValueError('native deployment configuration must be an object')
    if not isinstance(config.get('scene_check_by_seed'), dict) or str(seed) not in config['scene_check_by_seed']:
        raise ValueError('native seed has no independently checked scene')
    config = validate_config(config, seed=seed)
    work = Path(config['work'])
    checks = config['scene_check_by_seed']
    if str(seed) not in checks:
        raise ValueError('native seed has no independently checked scene')
    store, prepared, records = load_prepared(work)
    layout_path = Path(config['layout'])
    retained = None
    if 'retained_scene' in config:
        from datafarm.entry.reproduction_retained_scene import verify_receipt
        retained = verify_receipt(config['retained_scene'], work=work, layout=layout_path,
                                  checked=checks[str(seed)])
        if Path(config['native_config']).resolve() != work.resolve()/'run-config.json':
            raise ValueError('retained native settings path differs')
        if seed != 101:
            raise ValueError('retained reproduction is bound to seed 101')
    layout = read_json(layout_path)
    settings = read_json(Path(config['native_config']))
    packages, bundle = load_migrated(work, store, prepared)
    checked = read_json(Path(checks[str(seed)]))
    graph = store.load(ArtifactRef.from_dict(checked['scene_graph']))
    robot = layout['robot']
    entry = prepared['assets'][robot['asset_id']]
    descriptor, _ = robot_descriptor(Path(entry['package']), entry['package_asset'])
    profile = ControlProfile.from_dict(settings['control_profile'])
    clock_kwargs = ({'runtime_physics': settings['runtime_physics']}
                    if 'runtime_physics' in settings else {})
    model = native.build_scene(graph, packages, solver=settings.get('solver'), **clock_kwargs)
    host = native.NativeScene(model, graph, descriptor, settings['robot_profile'], profile, **clock_kwargs)
    from datafarm.scene import layout as layout_tools
    if retained is None:
        nodes = layout_tools.resolve_nodes(layout, records)
        robot_node = dict(node_id=robot['node_id'], asset_id=robot['asset_id'], semantic_tag='robot',
                          pose=layout_tools.robot_base_pose(layout, nodes, records))
    else:
        if retained['scene_ref'] != checked['scene_graph'] or retained['runtime_ref'] != graph['runtime_profile']:
            raise ValueError('retained factory scene identity differs')
        robot_node = next(node for node in graph['nodes'] if node['semantic_tag'] == 'robot')
        nodes = [node for node in graph['nodes'] if node['semantic_tag'] != 'robot']
    expected_profile = runtime_profile(host, settings, bundle, settings['settle_steps'])
    scene_ref, runtime_ref = load_checked_scene(Path(checks[str(seed)]), store, layout_path,
        profile=expected_profile, nodes=graph['nodes'] if retained is not None else [robot_node, *nodes],
        records={name: item['record'] for name, item in prepared['assets'].items()})
    if retained is not None:
        verify_receipt(config['retained_scene'], work=work, layout=layout_path, checked=checks[str(seed)])
    host.records = records
    host.solver_config = deepcopy(settings.get('solver', {}))
    host.record_refs = {name: item['record'] for name, item in prepared['assets'].items()}
    expert_ref = store.put_bytes('expert', Path(config['expert_snapshot']).read_bytes(), media_type='text/x-python').to_dict()
    return dict(store=store, task_ref=config['task_ref'], scene_ref=scene_ref, runtime_ref=runtime_ref,
                expert_ref=expert_ref, task_contract_ref=config.get('task_contract_ref'), native_host=host,
                control_profile=profile, initial_joint_positions=settings['initial_joint_positions'],
                settle_steps=settings['settle_steps'], max_bytes=settings['max_bytes'],
                expert_budget=config['expert_budget'],
                **({'online_capture': config['online_capture']} if config.get('online_capture') is not None else {}))


def record_native_episode(*, store, task_ref, scene_ref, runtime_ref, expert_ref, task_contract_ref,
                          native_host, control_profile, initial_joint_positions, settle_steps, max_bytes,
                          attempt_id, expert=None, expert_executor=None, primitive_trace=None,
                          execution_runtime=None, cancelled=None, online_capture=None, dev_only=False):
    if expert is not None or not callable(expert_executor):
        raise ValueError('native production requires the isolated expert executor')
    if type(dev_only) is not bool:
        raise ValueError('explicit boolean development mode required')
    if dev_only and (task_contract_ref is not None or execution_runtime is None
                     or execution_runtime.get('mode') not in ('proot', 'process')):
        raise ValueError('DEV_ONLY requires real execution metadata and no frozen contract claim')
    host = native_host
    graph = store.load(ArtifactRef.from_dict(scene_ref))
    from datafarm.ir import scene_graph
    scene_graph.validate(graph)
    if graph['backend'] != scene_graph.NATIVE_MUJOCO_BACKEND or graph != host.graph:
        raise ValueError('native host and checked scene differ')
    runtime = store.load(ArtifactRef.from_dict(runtime_ref))
    if (runtime_ref != graph['runtime_profile'] or runtime['version'] != host.manifest['version']
            or runtime['binding_sha256'] != host.binding['binding_sha256']
            or runtime['control_dt_s'] != host.dt_s
            or runtime.get('substeps') != host.manifest.get('substeps')
            or runtime.get('runtime_physics') != host.manifest.get('runtime_physics')
            or control_profile != host.profile
            or runtime.get('control_profile') != control_profile.to_dict()
            or runtime['solver'] != getattr(host, 'solver_config', None)
            or runtime['physics_dt_s'] != host.model.opt.timestep
            or runtime['initial_joint_positions'] != initial_joint_positions or runtime['settle_steps'] != settle_steps):
        raise ValueError('native runtime configuration differs; recheck scene')
    bundle = store.load(ArtifactRef.from_dict(graph['asset_bundle']))
    if set(bundle['assets']) != set(host.record_refs):
        raise ValueError('native package coverage differs')
    for asset, reference in bundle['assets'].items():
        manifest = store.load(ArtifactRef.from_dict(reference))
        if manifest['identity']['record'] != host.record_refs[asset] or manifest['identity']['mujoco'] != runtime['version']:
            raise ValueError('native package provenance differs')
    evidence = store.load(ArtifactRef.from_dict(runtime['assembly_evidence']))
    if (evidence.get('ok') is not True or evidence['asset_bundle'] != graph['asset_bundle']
            or not all(graph['checks'][key][field] for key, field in
                       (('settle', 'stable'), ('penetration', 'ok'), ('reachability', 'ok')))):
        raise ValueError('native production scene admission failed')
    if {row['asset_id']: row['record'] for row in graph['assets']} != host.record_refs:
        raise ValueError('native host AssetRecord bindings differ')
    if dev_only:
        # Same typed public task/request/scene binding, without pretending a Judge exists.
        from datafarm.judge.contract_binding import source_binding
        source_binding(store, task_ref, scene_ref)
    else:
        verify_contract(store, task_contract_ref, task_ref=task_ref, scene_ref=scene_ref)
    task = store.load(ArtifactRef.from_dict(task_ref))
    payload = validate_task_payload(task['payload'])
    if task['schema'] != 'datafarm.task-ir' or task['artifact_id'] != payload['task_revision']:
        raise ValueError('native task revision differs')
    if any(role['node_id'] not in host.nodes for role in payload['roles']):
        raise ValueError('native task role outside scene')
    if payload['scene_id'] != graph['scene_id'] or scene_ref not in task['evidence']:
        raise ValueError('native task must bind the checked scene')
    request_ref, = task['predecessors']
    request = validate_request(store.load(ArtifactRef.from_dict(request_ref)))
    if request['request_id'] != payload['request_id']:
        raise ValueError('native task/request differ')
    store.load_bytes(ArtifactRef.from_dict(request['original_request_ref']))
    if set(host.nodes) != {node['node_id'] for node in graph['nodes']} or host.control_step or host.step_attempts:
        raise ValueError('native production requires a fresh complete host')
    if request_ref['kind'] != 'task-request' or expert_ref['kind'] != 'expert':
        raise ValueError('native request/expert reference kind differs')
    from datafarm.simulation.robot_binding import verify_binding
    verify_binding(host.binding)
    robot_asset = host.nodes[host.robot_node]
    robot_record = store.load(ArtifactRef.from_dict(host.record_refs[robot_asset]))
    urdf_hashes = [row['artifact']['sha256'] for row in robot_record['files'] if row['format'] == 'urdf']
    if urdf_hashes != [host.binding['descriptor']['source_sha256']]:
        raise ValueError('native robot descriptor differs from source AssetRecord')
    source = store.load_bytes(ArtifactRef.from_dict(expert_ref))
    setup = dict(episode_id=episode_identity(payload['task_id'], payload['task_revision'], attempt_id),
        task_id=payload['task_id'], task_revision=payload['task_revision'], attempt_id=attempt_id,
        task_ref=task_ref, request_ref=request_ref, original_request_ref=request['original_request_ref'],
        scene_ref=scene_ref, runtime_ref=runtime_ref, expert_ref=expert_ref, task_contract_ref=task_contract_ref,
        asset_refs=[row['record'] for row in graph['assets']], node_ids=list(host.nodes),
        control_dt_s=host.dt_s, control_profile=control_profile.to_dict(),
        initialization={'reset': 'host_owned', 'settle_steps': settle_steps, 'state_restore': 'unverified'},
        source_sha256={name: sha256_file(importlib.import_module(name).__file__) for name in
            ('datafarm.entry.native_scene_rollout', 'datafarm.adapters.sim.mujoco_runtime',
             'datafarm.entry.scene_job', 'datafarm.adapters.agent_harness.scene_execution',
             'datafarm.adapters.agent_harness.scene_worker', 'datafarm.expert.episode',
             'datafarm.simulation.tcp_control', 'datafarm.simulation.robot_binding',
             'datafarm.entry.mujoco_scene_check', 'datafarm.entry.mujoco_migration',
             'datafarm.adapters.sim.mujoco_assets')})
    if dev_only:
        setup['development_only'] = True
    if execution_runtime is not None:
        if (execution_runtime.get('mode') not in ('proot', 'process') or execution_runtime.get('security_boundary') is not False
                or execution_runtime.get('acknowledge_weak_isolation') is not True):
            raise ValueError('explicit weak execution metadata required')
        setup['execution_runtime'] = deepcopy(execution_runtime)
    host.reset(initial_joint_positions, settle_steps)
    recorder = EpisodeRecorder(setup, max_steps=control_profile.max_total_control_steps, max_bytes=max_bytes)
    recorder.initial(host.snapshot(0, host.dt_s))
    host.recorder, host._cancel = recorder, cancelled
    capture, capture_result = None, None
    previous_callback = getattr(host, 'on_state_call', None)
    capture_kwargs = dict(episode_id=setup['episode_id'], scene_ref=scene_ref,
        runtime_ref=runtime_ref, expert_ref=expert_ref, source_sha256=setup['source_sha256'])
    def capture_failed(stage, error):
        from datafarm.render.native_online_capture import capture_failure
        return capture_failure(host, online_capture, **capture_kwargs, stage=stage, error=error)
    if online_capture is not None:
        from datafarm.render.native_online_capture import NativeOnlineCapture
        try:
            if previous_callback is not None:
                raise ValueError('native online capture requires an unoccupied state callback')
            capture = NativeOnlineCapture(host, online_capture, **capture_kwargs)
            def capture_state(state, action_event):
                nonlocal capture_result
                try:
                    capture.on_state(state, action_event)
                except Exception as error:
                    # Capture faults must not escape the measured physics callback.
                    capture_result = capture_failed('on_state', error)
            host.on_state_call = capture_state
            capture_state(recorder.states[0], {'kind': 'native_initial_state'})
        except Exception as error:
            host.on_state_call = previous_callback
            capture_result = capture_failed('capture_setup', error)
            if capture is not None:
                try:
                    capture.close()
                except Exception as cleanup_error:
                    cleanup = capture_failed('capture_setup_cleanup', cleanup_error)
                    capture_result['cleanup_failure'] = cleanup
            capture = None
    actions = SceneActions(host, host, host)
    status, reason = 'completed', 'EXPERT_RETURNED'
    try:
        expert_executor(actions, source)
        failed = next((row for row in actions.results if row['status'] not in ('completed', 'blocked')), None)
        if failed:
            status = failed['status'] if failed['status'] in ('error', 'aborted', 'timeout') else 'failed'
            reason = failed['reason_code']
    except Exception as error:
        status, reason = 'error', _expert_failure_reason(error)
    if not host.healthy or host.step_outcome_unknown:
        status, reason = 'error', 'HOST_REQUALIFICATION_REQUIRED'
    try:
        if capture is not None:
            from datafarm.render.terminal_capture import terminal_event
            event = terminal_event({'setup': setup, 'state_trace': recorder.states,
                'actions': recorder.actions, 'termination': {'status': status, 'reason_code': reason,
                    'trace_complete': len(recorder.states) == len(recorder.actions) + 1}})
            # Actual live terminal callback BEFORE EpisodeRecorder.finish closes it.
            try:
                capture.on_terminal(event, recorder.states[-1])
            except Exception as error:
                capture_result = capture_failed('on_terminal', error)
        result = recorder.finish(status, reason)
        ref = store.put_document(recorder.document(result, created_at=utc_now()))
        if capture is not None:
            try:
                capture.bind_episode(ref.to_dict(), result['termination']['event'])
            except Exception as error:
                capture_result = capture_failed('bind_episode', error)
    finally:
        if capture is not None:
            host.on_state_call = previous_callback
            try:
                closed_capture = capture.close()
                if capture_result is None:
                    capture_result = closed_capture
            except Exception as error:
                capture_result = capture_failed('capture_close', error)
    if primitive_trace is not None:
        primitive_trace.extend(actions.trace(result['state_trace']))
    return dict(episode_ref=ref.to_dict(), episode_id=setup['episode_id'], execution_status=status,
                reason_code=reason, trace_complete=result['termination']['trace_complete'],
                task_success=None, judgement='unverified', action_replay='unverified',
                **({'development_only': True, 'collection_authorized': False} if dev_only else {}),
                **({'online_capture': {'status': capture_result['status'],
                    'manifest_path': capture_result['manifest_path'],
                    'manifest_sha256': capture_result['manifest_sha256']}} if online_capture is not None else {}))


def create_resources(config, *, seed):
    """scene_job CLI factory entry (same seed-bound admission as factory)."""
    return factory(config, seed=seed)
