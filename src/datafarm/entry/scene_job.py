"""Broker-compatible scene job with a pinned trusted deployment resource factory."""
import argparse
from dataclasses import replace
import importlib.util
import json
import math
from copy import deepcopy
import time
from pathlib import Path

from datafarm.adapters.agent_harness.scene_execution import run_expert
from datafarm.entry.scene_rollout import record_scene_episode
from datafarm.kernel.io import sha256_file, sha256_bytes, atomic_write_bytes, atomic_write_json, canonical_json_bytes
from datafarm.kernel.artifacts import ArtifactRef


def execute_job(config, factory, expert_file, seed, attempt_id, output, class_name=None):
    """Factory supplies A-bound initialized resources; no fixture/default task factory."""
    from datafarm.kernel.identifiers import logical_id
    if not isinstance(config, dict):
        raise ValueError('explicit scene configuration required')
    logical_id(attempt_id, label='attempt_id')
    logical_id(config.get('family'), label='family')
    if type(seed) is not int or seed < 0 or not callable(factory):
        raise ValueError('explicit seed and trusted resource factory required')
    expert_file, output = Path(expert_file), Path(output)
    if output.exists():
        raise ValueError('fresh job output required')
    dev_only = config.get('dev_only', False)
    if type(dev_only) is not bool:
        raise ValueError('explicit boolean development mode required')
    runtime = config.get('expert_runtime')
    if dev_only and (runtime is None or config.get('judge_freeze') is not None
                     or config.get('task_contract_ref') is not None):
        raise ValueError('DEV_ONLY requires explicit execution runtime and no formal Judge claim')
    runtime_metadata = None
    if runtime is not None:
        from datafarm.adapters.sandbox.scene_runtime import runtime_record
        max_expert_timeout = 1800
        runtime_metadata = runtime_record(runtime)
    dependencies=config.get('expert_runtime_dependencies')
    if dependencies is not None:
        from datafarm.adapters.sandbox.scene_runtime import runtime_dependencies, dependency_identity
        if runtime is None or dependencies != runtime_dependencies(runtime):
            raise ValueError('selected runtime dependency manifest differs before execution')
        runtime_metadata={**runtime_metadata,'dependencies':dependency_identity(dependencies)}
    # The broker's per-attempt snapshot is an explicit factory input, so a factory can pin the
    # expert that actually runs instead of a fixed baseline.
    resources = dict(factory({**deepcopy(config), 'expert_snapshot': str(expert_file.resolve())}, seed=seed))
    close = resources.pop('close', None)
    if close is not None and not callable(close):
        raise ValueError('factory close hook must be callable')
    try:
        if 'native_host' in resources and 'measured_speed_policy' in config:
            if config['measured_speed_policy'] != resources['control_profile'].measured_speed_policy:
                raise ValueError('native speed policy change requires same-backend scene recheck')
        if 'measured_speed_policy' in config:
            from datafarm.simulation.tcp_control import ControlProfile
            profile = resources['control_profile']
            if isinstance(profile, dict):
                profile = ControlProfile.from_dict(profile)
            resources['control_profile'] = replace(profile, measured_speed_policy=config['measured_speed_policy'])
        store = resources['store']
        portable = resources.get('task_contract_ref')
        frozen = config.get('judge_freeze')
        if runtime is not None and not dev_only:
            if (not isinstance(frozen,dict) or set(frozen) != {'directory','sha256'} or portable is None):
                raise ValueError('Weak scene job requires an external live Judge freeze and contract')
        def verify_authority():
            if runtime_metadata is not None:
                from datafarm.adapters.sandbox.scene_runtime import runtime_record
                current=runtime_record(runtime)
                expected_runtime={k:v for k,v in runtime_metadata.items() if k!='dependencies'}
                if current != expected_runtime:
                    raise ValueError('Selected execution runtime changed during job')
            if frozen is not None:
                from datafarm.judge.contract_binding import verify_contract
                verify_contract(store, portable, task_ref=resources['task_ref'], scene_ref=resources['scene_ref'],
                                bundle=frozen['directory'], anchor=frozen['sha256'])
        verify_authority()
        expected = resources['store'].load_bytes(ArtifactRef.from_dict(resources['expert_ref']))
        if expert_file.read_bytes() != expected:
            raise ValueError('snapshot expert differs from pinned source')
        budget = resources.pop('expert_budget')
        if (not isinstance(budget,dict) or set(budget) != {'timeout_s','max_calls'} or
                type(budget['timeout_s']) not in (int,float) or not math.isfinite(budget['timeout_s']) or
                not 0 < budget['timeout_s'] <= 3600 or type(budget['max_calls']) is not int or
                not 1 <= budget['max_calls'] <= 100000):
            raise ValueError('explicit expert wall/call budgets required')
        if runtime is not None and budget['timeout_s'] > max_expert_timeout:
            raise ValueError(f'Expert timeout exceeds {max_expert_timeout} seconds')
        upstream_cancel = resources.get('cancelled')
        if upstream_cancel is not None and not callable(upstream_cancel):
            raise ValueError('cancellation probe must be callable')
        deadline = time.monotonic()+budget['timeout_s']
        def cancelled():
            value = upstream_cancel() if upstream_cancel is not None else False
            if type(value) is not bool:
                raise ValueError('cancellation probe must return bool')
            return time.monotonic() >= deadline or value
        resources['cancelled'] = cancelled
        def executor(actions, source):
            if source != expert_file.read_bytes():
                raise ValueError('snapshot changed before execution')
            remaining = deadline-time.monotonic()
            if remaining <= 0:
                raise TimeoutError('expert wall budget exhausted')
            verify_authority()
            try:
                run_expert(expert_file, actions, timeout_s=remaining, max_calls=budget['max_calls'],
                           class_name=class_name, runtime=runtime, expected_source=expected,
                           execution_deadline=deadline)
            finally:
                if expert_file.read_bytes() != expected:
                    raise ValueError('pinned expert source changed during execution')
                verify_authority()
        if runtime_metadata is not None:
            resources['execution_runtime'] = runtime_metadata
        trace = []
        recorder_entry = record_scene_episode
        if 'native_host' in resources:
            from datafarm.entry.native_scene_rollout import record_native_episode
            if not dev_only and (frozen is None or portable is None):
                raise ValueError('native production requires a live external Judge freeze')
            if dev_only:
                resources['dev_only'] = True
            recorder_entry = record_native_episode
        if dependencies is not None and runtime_dependencies(runtime)!=dependencies:
            raise ValueError('selected runtime dependency manifest changed before recording')
        result = recorder_entry(**resources, expert=None, expert_executor=executor,
                                      attempt_id=attempt_id, primitive_trace=trace)
        # Detect changed authority even when the recorder returns a partial/error Episode.
        verify_authority()
        if dependencies is not None and runtime_dependencies(runtime)!=dependencies:
            raise ValueError('selected runtime dependency manifest changed during recording')
        if expert_file.read_bytes() != expected:
            raise ValueError('pinned expert source changed during recording')
        output.mkdir(parents=True)
        atomic_write_bytes(output / 'primitive.jsonl', b''.join(canonical_json_bytes(row) + b'\n' for row in trace))
        atomic_write_json(output/'episode-ref.json',result)
        atomic_write_json(output/'initial-state.json',{'valid':result.get('episode_ref') is not None,'family':config['family']})
        return result
    finally:
        if close is not None:
            close()


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('config','factory','output'):
        parser.add_argument('--'+name,type=Path,required=True)
    parser.add_argument('--require-frozen', action='store_true')
    parser.add_argument('--expert', required=True, help='snapshotted file:class or function source file')
    parser.add_argument('--factory-sha256',required=True)
    parser.add_argument('--config-sha256', required=True)
    parser.add_argument('--expert-isolation', choices=('bwrap', 'proot', 'process'))
    parser.add_argument('--seed',type=int,required=True)
    parser.add_argument('--attempt-id',required=True)
    args=parser.parse_args(argv)
    if sha256_file(args.factory)!=args.factory_sha256:
        parser.error('trusted factory source changed')
    config_bytes = args.config.read_bytes()
    if sha256_bytes(config_bytes) != args.config_sha256:
        parser.error('trusted scene deployment configuration_sha256 mismatch')
    config_value = json.loads(config_bytes)
    if not isinstance(config_value, dict):
        parser.error('trusted scene configuration must be an object')
    if args.require_frozen and (config_value.get('dev_only', False) is not False
            or not isinstance(config_value.get('judge_freeze'), dict)
            or not isinstance(config_value.get('task_contract_ref'), dict)):
        parser.error('Frozen collection requires formal deployment with Judge freeze and contract')
    if args.expert_isolation == 'bwrap' and config_value.get('expert_runtime') is not None:
        parser.error('trusted bwrap scene cannot downgrade to a weak expert runtime')
    if args.expert_isolation == 'bwrap':
        frozen = config_value.get('judge_freeze')
        if not isinstance(frozen, dict) or set(frozen) != {'directory', 'sha256'}:
            parser.error('trusted bwrap scene requires an external live Judge freeze')
    selected = (config_value.get('expert_runtime') or {}).get('mode')
    if (args.expert_isolation == 'process' or selected == 'process') and args.expert_isolation != selected:
        parser.error('explicit process selection and matching configuration required')
    if args.expert_isolation == 'proot' and selected != 'proot':
        parser.error('explicit PRoot expert runtime required')
    spec=importlib.util.spec_from_file_location('deployment_scene_factory',args.factory)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    expert, sep, class_name = args.expert.rpartition(':')
    expert_file = Path(expert if sep else args.expert)
    value=execute_job(config_value,module.create_resources,expert_file,args.seed,args.attempt_id,args.output,class_name if sep else None)
    return 0 if value['episode_ref'] is not None else 2




SCENE_INTERFACE_FACT = (
    "Read capabilities() for the bound tool, supported actions, gripper range and remaining control steps. "
    "For move_tcp, pass a request with target_pose in a registered frame. The schema version, speeds, "
    "tolerances, settle_steps, max_control_steps and max_wall_time_s have defaults. "
    "Optional gripper in the same request changes the jaws during TCP motion: 0 closes, 1 opens, "
    "and {width_m: ...} sets the width in metres. Omit gripper to keep the previous jaw target. "
    "Default to gripper=1 for a clear pre-grasp approach with an empty tool. Close during TCP motion "
    "only after verifying the target is aligned and the path permits it. If blocked, check tcp_reached "
    "and measured contact before proceeding. Standalone move_gripper accepts the same 0, 1, or {width_m: ...}. "
    "Use the full gripper-motion-request/1 only to tune speed, tolerance or timing. "
    "Results report status completed|rejected|failed|timeout|aborted|error and reason_code. "
    "Standalone gripper motion and combined closures can also return blocked. "
    "For camera-dependent tasks, check project_target({camera_id, target_id}) before approach and again before "
    "closing. Continue only when in_frame is true. Consult capabilities().projection_camera_ids. "
    "Projection is geometric and does not measure occlusion. "
    "If a proposed phase exceeds its budget before sending a motion, call "
    "report_budget_rejection({phase, reason_code, required, available}) with reason_code "
    "WALL_BUDGET, STEP_BUDGET, or CALL_BUDGET. The record does not advance physics. "
    "There is no wait/reset/step primitive; the host owns physics, measurement and persistence.")


def _bind_scene_brief(result):
    """Scene experts use the worker protocol, not the legacy next_plan/execute_joint_plan port."""
    from datafarm.adapters.agent_harness.scene_execution import SCENE_EXPERT_POLICY
    expert = result.setdefault('expert', {})
    expert['allowed_imports'] = list(SCENE_EXPERT_POLICY['allowed_imports'])
    expert['max_bytes'] = min(int(expert.get('max_bytes', SCENE_EXPERT_POLICY['max_bytes'])), SCENE_EXPERT_POLICY['max_bytes'])
    brief = result.setdefault('brief', {})
    facts = brief.setdefault('facts', {})
    facts['allowed_imports'] = '`math` only'
    facts['scene_interface'] = SCENE_INTERFACE_FACT
    template = Path(__file__).resolve().parents[3] / 'configs' / 'expert-harness' / 'template-scene-brief.md'
    if Path(str(brief.get('template', ''))).name == 'template-brief.md' and template.is_file():
        brief['template'] = str(template)


def bind_scene_adapter(raw, *, factory, factory_sha256, config, store_root, contract_ref_document, bundle, anchor):
    """Build a new adapter/1 deployment config; never mutate the input adapter."""
    from copy import deepcopy
    import sys
    from datafarm.kernel.identifiers import logical_id, require_identity_profile
    from datafarm.judge.compiler import verify_bundle
    if raw.get('schema') != 'datafarm.expert-harness.adapter/1':
        raise ValueError('adapter/1 required')
    require_identity_profile(raw);logical_id(raw.get('task_id'))
    contract=verify_bundle(Path(bundle),anchor)
    from datafarm.kernel.store import ArtifactStore
    from datafarm.judge.contract_binding import verify_contract
    store = ArtifactStore(store_root)
    portable = json.loads(Path(contract_ref_document).read_text(encoding='utf-8'))
    authority = verify_contract(store, portable, bundle=bundle, anchor=anchor)
    if contract.get('schema_version') != 'task-contract/1' or contract['task_id'] != raw['task_id']:
        raise ValueError('matching measured Judge freeze/1 required')
    if authority['task_id'] != raw['task_id']:
        raise ValueError('portable contract task differs')
    if raw.get('task_ir') is not None:
        # The private source-bound Task IR, not a public summary, is the host authority.
        document = store.document(ArtifactRef.from_dict(authority['task_ref']))
        if raw['task_ir'] != document.payload:
            raise ValueError('adapter Task IR differs from frozen source')
    if sha256_file(factory)!=factory_sha256:
        raise ValueError('trusted factory source differs')
    result=deepcopy(raw)
    config_bytes = Path(config).read_bytes()
    configuration_sha256 = sha256_bytes(config_bytes)
    config_value=json.loads(config_bytes)
    logical_id(config_value.get('family'), label='family')
    runtime = config_value.get('expert_runtime')
    if runtime is not None:
        if (result.get('isolation', {}).get('rollout', {}).get('mode') == 'bwrap'
                or result.get('rollout', {}).get('trusted_scene', {}).get('expert_isolation') == 'bwrap'):
            raise ValueError('trusted bwrap scene cannot bind a weak expert runtime')
        from datafarm.adapters.sandbox.scene_runtime import validate_runtime
        validate_runtime(runtime)
        requested = result.get('isolation', {}).get('rollout', {})
        if requested and requested != {'mode':runtime['mode'], 'acknowledge_weak_isolation':True}:
            raise ValueError('explicit runtime differs from requested isolation')
        if config_value.get('judge_freeze') != {'directory':str(Path(bundle).resolve()),'sha256':anchor}:
            raise ValueError('Selected runtime config must pin the same live Judge freeze')
        result.setdefault('isolation', {})['rollout'] = {'mode':runtime['mode'], 'acknowledge_weak_isolation':True}
        result['rollout']['trusted_scene'] = {'entry':'datafarm.entry.scene_job',
            'configuration_sha256':configuration_sha256, 'factory_sha256':factory_sha256}
    else:
        isolation = result.get('isolation', {}).get('rollout', {})
        if isolation not in ({}, {'mode': 'bwrap'}):
            raise ValueError('trusted scene requires bwrap; no weak/none/unshare downgrade or fallback')
        if config_value.get('judge_freeze') != {'directory': str(Path(bundle).resolve()), 'sha256': anchor}:
            raise ValueError('bwrap config must pin the same live Judge freeze')
        result.setdefault('isolation', {})['rollout'] = {'mode': 'bwrap'}
        result['rollout']['trusted_scene'] = {'entry': 'datafarm.entry.scene_job',
            'configuration_sha256': configuration_sha256, 'factory_sha256': factory_sha256,
            'expert_isolation': 'bwrap'}
    result['task_ir']=dict(store.document(ArtifactRef.from_dict(authority['task_ref'])).payload)
    _bind_scene_brief(result)
    result['verifier'].update(version=contract['freeze_id'],criterion_ids=[c['id'] for c in contract['conditions']],
        criteria=[c['description'] for c in contract['conditions']],criteria_tokens=[c['description'] for c in contract['conditions']],
        judge_bundle={'directory':str(Path(bundle).resolve()),'sha256':anchor})
    result['rollout']['sim']={'argv':[sys.executable,'-m','datafarm.entry.scene_job',
        '--factory',str(Path(factory).resolve()),'--factory-sha256',factory_sha256,
        '--config',str(Path(config).resolve()),'--expert','{run_dir}/expert_snapshot.py:{expert_class}',
        '--seed','{seed}','--attempt-id','{attempt_id}','--output','{run_dir}/native-parent/native'],
        'cwd':'{run_dir}','log':'sim.log','requires_output':'native-parent/native/episode-ref.json',
        'writable_run_subdirs':['native-parent'], 'timeout_s':3600}
    result['rollout']['sim']['argv'] += ['--config-sha256',configuration_sha256]
    if runtime is None:
        result['rollout']['sim']['argv'] += ['--expert-isolation', 'bwrap']
    elif runtime['mode'] == 'process':
        result['rollout']['sim']['argv'] += ['--expert-isolation', 'process']
    # prepare_run_dir creates only the parent; the entry owns a fresh native directory.
    result['rollout']['judge']=[{'name':'generated-judge','argv':[sys.executable,'-m','datafarm.entry.judge_cli',
        'evaluate-recorded','--store',str(Path(store_root).resolve()),'--bundle',str(Path(bundle).resolve()),
        '--freeze-sha256',anchor,'--episode-ref','{run_dir}/native-parent/native/episode-ref.json',
        '--contract-ref',str(Path(contract_ref_document).resolve()),'--output','{run_dir}/verdict.json'],
        'outputs':['verdict.json']}]
    result['rollout']['verdict']={'schema':'judge-result/1','file':'verdict.json','success':'success',
        'fields':{'reason_code':'reason_code','predicate_results':'predicate_results','metrics':'metrics'}}
    result['rollout']['init_state']={'file':'native-parent/native/initial-state.json','valid':'valid','family':'family'}
    # Development rollouts are executed but not judged: CaP iterates with its own self-check and the
    # frozen Judge above scores only the final submission once, on hidden holdout seeds.
    result['rollout']['dev_outcome']={'schema':'execution-summary/1','file':'native-parent/native/episode-ref.json'}
    result.setdefault('manifest',{}).setdefault('files',[]).extend([str(Path(factory).resolve()),str(Path(config).resolve()),str(Path(contract_ref_document).resolve())])
    if runtime is None:
        from datafarm.expert.adapter import validate_trusted_scene_rollout
        validate_trusted_scene_rollout(result)
    return result


if __name__=='__main__':raise SystemExit(main())
