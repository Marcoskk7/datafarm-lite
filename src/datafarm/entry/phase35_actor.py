"""Toolized Expert author through the original RoundRunner and one Broker.

Accepts a generated public-task file and an already prepared source-bound adapter;
no handwritten task registry, parallel simulator, Judge waiver or ledger reset.
PRoot is functional path translation only, never a training security boundary.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from copy import deepcopy
import fcntl
import json
from pathlib import Path
import socket
import sys

from datafarm.adapters.llm import responses
from datafarm.adapters.agent_harness.cap_session import ToolSessionBackend, build_tool_session_from_config
from datafarm.cap.library import SkillLibrary
from datafarm.cap.public_task import validate_public_task
from datafarm.cap.search import SearchConfig
from datafarm.cap.tool_session import ARGS
from datafarm.cap.xh import XHEngine
from datafarm.entry.research_provider import ResearchCodexProvider
from datafarm.expert.layout import RoundPaths
from datafarm.expert.round import RoundRunner, load_round_adapter, prepare_round
from datafarm.expert.adapter import TaskAdapter
from datafarm.expert.util import Clock
from datafarm.kernel.io import read_json, sha256_file, sha256_json
from datafarm.kernel.identifiers import write_once_json
from datafarm.orchestration.cost_budget import budget_for_work


def _outside(path, root, label):
    path=Path(path).resolve()
    if path.is_relative_to(root) or root.is_relative_to(path):
        raise ValueError(label+' must stay outside the author round')
    return path


def verify_public_binding(public, adapter):
    public=validate_public_task(public)
    from datafarm.task.request_profile import validate_task_payload
    payload=validate_task_payload(adapter.raw.get('task_ir'))
    if (public['task_id']!=adapter.task_id or public['task_id']!=payload['task_id']
            or public['task_revision']!=payload['task_revision']
            or public['request_id']!=payload['request_id'] or public['scene_id']!=payload['scene_id']
            or public['instruction']!=payload['demand'] or public['roles']!=payload['roles']
            or public['goals']+public['constraints']!=payload['predicates']
            or public['forbidden_shortcuts']!=payload['forbidden_shortcuts']
            or public['parameters']!=[{k:v for k,v in p.items() if k!='evidence_ref'} for p in payload['parameters']]):
        raise ValueError('Generated public task differs from the pinned original Task IR')
    return public


def verify_materialized_input(config, public, adapter):
    """Verify generated public Task against source refs; a file name is no authority."""
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.kernel.store import ArtifactStore
    store=ArtifactStore(config['store']);index=read_json(config['routed_index'])
    table=store.load(ArtifactRef.from_dict(index['source_table_ref']))
    row=next((r for r in index['tasks'] if r['task_id']==public['task_id']),None)
    original=next((r for r in table['tasks'] if r['task_id']==public['task_id']),None)
    if (row is None or original is None or row['status']!='dev_inputs_ready'
            or index.get('collection_authorized') is not False or row.get('collection_authorized') is not False
            or row['task_ref']!=original['task_ref'] or row['scene_ref']!=original['scene_ref']
            or store.load(ArtifactRef.from_dict(row['public_task_ref']))!=public
            or store.document(ArtifactRef.from_dict(row['task_ref'])).payload!=adapter.raw['task_ir']):
        raise ValueError('Original generated routed Task source binding differs')
    request=store.load(ArtifactRef.from_dict(table['request_ref']))
    if public['request_sha256']!=sha256_json(request):raise ValueError('Original request digest differs')
    evidence=index['native_evidence'].get(public['scene_id'])
    if evidence is None:raise ValueError('Current checked native capability evidence required')
    cap=store.load(ArtifactRef.from_dict(evidence['capability_ref']))
    if cap['scene_ref']!=row['scene_ref'] or any(public[k]!=cap[k] for k in
            ('api','program_contract','observations','control_budgets')):
        raise ValueError('Public runtime capability differs from checked native source')
    import importlib
    if any(sha256_file(importlib.import_module(name).__file__)!=sha
           for name,sha in evidence['source_sha256'].items()):
        raise ValueError('Materialized native implementation changed; re-read sources without regenerating task')
    manifest=config['tools']['public_files']
    for key,reference in row.get('public_file_refs',{}).items():
        item=manifest.get(key)
        if item is None or read_json(Path(item['root'])/item['path'])!=store.load(ArtifactRef.from_dict(reference)):
            raise ValueError('Public source manifest differs from materialized Task')
    for descriptor in public.get('public_sources',[]):
        document=store.load(ArtifactRef.from_dict(descriptor['source_ref']))
        item=manifest.get(descriptor['file_id'])
        if item is None:raise ValueError('Public geometry source omitted from author tools')
        path=Path(item['root'])/item['path']
        if sha256_file(path)!=item['sha256'] or read_json(path)!=document:
            raise ValueError('Public geometry source changed')
        selected=document
        for part in descriptor['selector']:
            if not isinstance(selected,dict) or part not in selected:
                raise ValueError('Public geometry selector is not present')
            selected=selected[part]
    return row


def admission(runner, paths, adapter, task_work, budget):
    """Active-session checks; original Broker still reserves/audits each rollout.

    _stop_reason counts the active session and must NOT be used here. No extra
    rollout reservation is created; reads remain legal at rollout budget end.
    """
    def admit(kind):
        if kind!='model' and kind not in {'tool:'+op for op in ARGS}:
            raise ValueError('Unknown author admission operation')
        if (runner.paths!=paths or runner.adapter.sha256!=adapter.sha256
                or not hasattr(runner,'state') or runner.state.status!='running'
                or runner.state.data.get('run_host')!=socket.gethostname()
                or runner.interrupted or runner.fatal or runner.state.data.get('stop')):
            raise ValueError('Original round is not active on this host')
        if runner._session_stop():raise ValueError('Original round wall/stop limit reached')
        ok,_=runner.guard.check('tool-author-admission')
        if not ok:raise ValueError('Original round source/manifest changed')
        if (task_work/'input.json').exists():
            from datafarm.task.contract import verify_input
            verify_input(task_work)
        if budget is not None:
            status=budget.status()
            if status['stop_required']:raise ValueError('Original task cost budget requires stop')
        if kind=='model' and not runner.approve_agent_spend:
            raise ValueError('Explicit model authorization required')
        if kind in ('tool:probe','tool:rollout_dev'):
            ok,_,why=runner.broker.accepting_rollouts()
            if not ok:raise ValueError(why)
    return admit


def frozen_submit_guard(public, adapter, *, dev_only):
    """No Judge content leaves host; retain original live freeze and task source."""
    def guard(task, source_sha):
        if dev_only:raise ValueError('DEV_ONLY cannot submit')
        if verify_public_binding(task,adapter)!=public:
            raise ValueError('Submission public task changed')
        from datafarm.judge.integration import adapter_bundle
        bundle,contract=adapter_bundle(adapter)
        if contract['task_version']!=public['task_revision']:
            raise ValueError('Frozen Judge task revision differs')
        inputs=read_json(bundle/'input.json')
        original=inputs['task']['original']
        if original.get('payload',original)!=adapter.raw['task_ir']:
            raise ValueError('Frozen Judge original Task IR differs')
        # ToolSession and original Broker separately audit/snapshot this hash.
        if not isinstance(source_sha,str) or len(source_sha)!=64:
            raise ValueError('Exact candidate hash required')
    return guard


def costed_provider(config, *, budget, ledger):
    """One original Responses call with original task reservation if applicable.

    Unknown USD stays unknown. An enforced USD policy is unsupported by this
    unpriced provider and refused BEFORE dispatch, never silently disabled.
    """
    config=responses.validate_config(config)
    if budget is not None and budget.enforced:
        raise ValueError('Responses cannot enforce the existing task USD policy')
    def call(request, **kwargs):
        tokens=kwargs.get('output_tokens') or config['output_tokens']
        identity=responses.call_identity(request,schema=kwargs['schema'],system=kwargs['system'],
            output_tokens=tokens,config=config,source_digest=kwargs.get('source_digest'),role=kwargs['role'])
        folder=Path(config['work_root'])/identity
        mapping=ledger/'cost-calls'/(identity+'.json')
        cached=folder.exists()
        if budget is not None and not cached:
            if mapping.exists():raise ValueError('Unresolved original cost reservation; do not replay')
            if budget.status()['stop_required']:raise ValueError('Original task cost budget requires stop')
            reservation='responses-'+identity
            budget.reserve(reservation,0)
            write_once_json(mapping,{'identity':identity,'reservation_id':reservation,
                'provider_directory':str(folder),'cost_status':'pending_or_unknown'})
        try:
            value,actual=responses.structured_call(request,with_folder=True,**kwargs)
            if actual!=folder:raise ValueError('Original Responses identity differs')
            return value
        finally:
            # Only this new call settles its reservation. Existing cache/unknown
            # operations never reserve/settle twice; original provider validates cache.
            if budget is not None and not cached and mapping.exists() and (folder/'receipt.json').is_file():
                receipt=read_json(folder/'receipt.json')
                if receipt.get('status') in ('complete','failed','error','interrupted','invalid'):
                    budget.settle('responses-'+identity,receipt)
    return ResearchCodexProvider(config,call)


def build_runner(config, *, round_dir, adapter_path=None, approve_agent_spend=False, approve_gpu=False):
    allowed={'provider','public_task','library','engine','tools','task_work','python','guest_wait_s','store','routed_index'}
    if (not isinstance(config,dict) or set(config)-allowed
            or not {'provider','public_task','library','engine','tools','task_work','store','routed_index'}<=set(config)):
        raise ValueError('Explicit generated public task, provider, library, engine, tools and task work required')
    paths=RoundPaths(Path(round_dir).resolve());adapter=load_round_adapter(paths,adapter_path)
    mode = adapter.isolation('agent').get('mode')
    if mode not in ('process','proot') or adapter.isolation('rollout').get('mode') != mode:
        raise ValueError('Phase35 author and rollout must select the same explicit process or PRoot mode')
    public=verify_public_binding(read_json(config['public_task']),adapter)
    verify_materialized_input(config,public,adapter)
    provider_config=responses.validate_config(config['provider']);responses._tokens(provider_config.get('output_tokens'))
    if provider_config['call_log'] is not True or provider_config['model']!=adapter.agent.get('model'):
        raise ValueError('Pinned model and original full Responses call evidence required')
    if adapter.budgets.max_usd is not None:
        raise ValueError('Responses cannot enforce pinned round USD; do not null existing budget')
    _outside(provider_config['work_root'],paths.root,'Private provider')
    ledger=_outside(config['tools']['ledger_dir'],paths.root,'Private tool ledger')
    library_path=_outside(config['library'],paths.root,'Initial skill library')
    task_work=_outside(config['task_work'],paths.root,'Original task work')
    protected=[Path(p).resolve() for p in adapter.protected_paths()]
    for root in (Path(provider_config['work_root']).resolve(),ledger):
        if not any(root.is_relative_to(p) for p in protected):
            raise ValueError('Private provider and tool ledger must be in original author masks')
    public_file=Path(config['public_task']).resolve()
    if not any(public_file.is_relative_to(Path(p).resolve()) for p in adapter.readable_paths()):
        raise ValueError('Generated public task must be in the original public readable scope')
    budget=budget_for_work(task_work)
    if budget is not None and budget.enforced:
        raise ValueError('Responses cannot enforce the existing task USD policy')
    search=SearchConfig(**config['tools']['search']).validate()
    for seeds in (search.debug_seeds,search.validation_seeds,search.verification_seeds):
        if any(s not in adapter.dev_seeds for s in seeds):raise ValueError('Every author partition must use development seeds')
    if config['tools'].get('wall_s',600)>min(adapter.budgets.wall_per_session_s,adapter.budgets.total_wall_s):
        raise ValueError('Tool session exceeds original round wall authorization')
    engine_config=deepcopy(config['engine'])
    if engine_config.get('round_dir')!=str(paths.root) or engine_config.get('expert_class')!=adapter.expert_policy['default_class']:
        raise ValueError('Engine differs from original prepared round/class')
    if engine_config.get('observation_mode')!='privileged_state':raise ValueError('Explicit privileged state required')
    provider=costed_provider(provider_config,budget=budget,ledger=ledger)
    engine=XHEngine(**engine_config)
    dev_only=config['tools'].get('dev_only',True)
    def admit(kind):return admission(runner,paths,adapter,task_work,budget)(kind)
    tools=build_tool_session_from_config(config['tools'],provider=provider,task=public,
        engine=engine,library=SkillLibrary(library_path),policy=adapter.expert_policy,admit=admit,
        submit_guard=frozen_submit_guard(public,adapter,dev_only=dev_only))
    def current_proof(spec):
        if (Path(spec.cwd)!=paths.workspace or runner.state.data.get('run_host')!=socket.gethostname()
                or runner.state.status!='running' or runner.sandbox.mode!=mode
                or runner.adapter.sha256!=adapter.sha256 or runner.interrupted or runner.fatal):
            raise ValueError('Current original author lifecycle differs')
        ok,_=runner.guard.check('tool-author-preflight')
        if not ok or not runner._probe_isolation():raise ValueError('Author runtime preflight failed')
        # Rerun ORIGINAL probe under original round lock, including resume. Never
        # accept the old JSON proof merely because another host once passed.
        return deepcopy(runner.state.data['isolation']['agent'])
    from datafarm.adapters.sandbox.python_runtime import python_runtime
    runtime,runtime_env=python_runtime() if mode == 'proot' else ([], {})
    executable=config.get('python',str(Path(sys.executable).resolve()))
    if executable!=str(Path(sys.executable).resolve()):
        raise ValueError('Author waiter must use the current resolved interpreter')
    mapped={Path(p).resolve() for p in adapter._paths(adapter.isolation('agent').get('extra_ro',[]))}
    if any(Path(source).resolve() not in mapped for source,_,_ in runtime):
        raise ValueError('Original author extra_ro must cover its resolved Python runtime')
    if mode == 'proot' and adapter.agent.get('env',{}).get('LD_LIBRARY_PATH')!=runtime_env.get('LD_LIBRARY_PATH'):
        raise ValueError('Original author must pin its current Python runtime library path')
    backend=ToolSessionBackend(tool_session=tools,isolation_check=current_proof, execution_mode=mode,
        python=executable,
        guest_wait_s=config.get('guest_wait_s',adapter.budgets.wall_per_session_s))
    runner=RoundRunner(paths,adapter,clock=Clock(),agent_backend=backend,
        approve_agent_spend=approve_agent_spend,approve_gpu=approve_gpu)
    return runner


@contextmanager
def task_lock(work):
    # Reuse ORIGINAL task-driver lock; concurrent task controllers must not race
    # budget status versus dispatch. No second controller/recursive Agent.
    with (Path(work)/'.driver.lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',type=Path,required=True);p.add_argument('--round-dir',type=Path,required=True)
    policy = p.add_mutually_exclusive_group()
    policy.add_argument('--require-formal', action='store_true',
                        help='Reject development sessions before entering the formal route')
    policy.add_argument('--require-dev-only', action='store_true',
                   help='Require a non-submitting tool session and a dev-only rollout adapter')
    p.add_argument('--adapter',type=Path);p.add_argument('--prepare',action='store_true')
    p.add_argument('--approve-agent-spend',action='store_true');p.add_argument('--approve-gpu',action='store_true')
    args=p.parse_args(argv)
    try:
        if not args.approve_agent_spend:raise ValueError('Explicit model authorization required before preparation')
        config=read_json(args.config)
        with task_lock(config['task_work']):
            if args.prepare:
                if args.adapter is None:raise ValueError('Preparing a new round requires its generated adapter')
                prepare_round(TaskAdapter.load(args.adapter),args.round_dir,clock=Clock())
            runner=build_runner(config,round_dir=args.round_dir,adapter_path=args.adapter,
                approve_agent_spend=args.approve_agent_spend,approve_gpu=args.approve_gpu)
            if args.require_dev_only and (runner.agent_backend.dev_only is not True
                    or runner.adapter.rollout.get('dev_only') is not True
                    or 'judge_bundle' in runner.adapter.verifier):
                raise ValueError('DEV_ONLY requires an explicit development adapter and non-submitting tools')
            if args.require_formal and (runner.agent_backend.dev_only is not False
                    or runner.adapter.rollout.get('dev_only') is True
                    or 'judge_bundle' not in runner.adapter.verifier):
                raise ValueError('Formal route requires submitting tools and a frozen adapter')
            result=runner.run();print(json.dumps(result,ensure_ascii=False))
            if args.require_formal and result.get('status') != 'completed':
                return 2
            if args.require_dev_only and result.get('status') != 'dev_completed':
                return 2
            return int(result.get('exit_code',0)) or (0 if result.get('status') in ('completed','dev_completed') else 2)
    except (ValueError,OSError) as exc:
        p.exit(2,f'{type(exc).__name__}: {exc}\n')


if __name__=='__main__':raise SystemExit(main())
