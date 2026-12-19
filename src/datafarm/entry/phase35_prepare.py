"""Compile a checked native scene + request into independent DEV and Judge inputs."""
import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from datafarm.adapters.llm import responses
from datafarm.adapters.sandbox.scene_runtime import runtime_dependencies
from datafarm.cap.search import SearchConfig
from datafarm.entry import phase35, phase35_actor, task_plan
from datafarm.entry.judge_cli import compose_inputs
from datafarm.entry.reproduction import write_new
from datafarm.entry.scene_job import _bind_scene_brief
from datafarm.expert.adapter import (TaskAdapter, Budgets, SeedSet, load_holdout_seeds,
                                     validate_holdout_against_dev)
from datafarm.expert.layout import RoundPaths
from datafarm.expert.round import prepare_round, load_round_adapter
from datafarm.expert.util import Clock
from datafarm.judge.contract_binding import observation_spec, source_binding
from datafarm.judge.protocol import normalize_task, validate_requirement_owners
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.identifiers import storage_key, logical_id
from datafarm.kernel.io import read_json, sha256_file, sha256_json
from datafarm.kernel.store import ArtifactStore
from datafarm.task.planning import load_scene_group, build_context

BRIEF = """## Task
DEV_ONLY {{ task_id }}. Read public-task.json and the public source manifest.
Workspace {{ round.workspace }}. Rollouts {{ round.rollouts }}.
{{ handoff_md }}
## Expert interface
Implement {{ facts.default_class }}.run(self, actions). {{ facts.scene_interface }}
Imports {{ facts.allowed_imports }}.
## Verifier
{{ verifier.name }} {{ verifier.version }} at {{ verifier.judge_points }}.
{{ verifier.criteria_md }}
## Runtime limits
{{ runtime_facts_md }}
## Budget
{{ budget.max_counted_rollouts }} counted, {{ budget.max_concurrent_rollouts }} concurrent,
{{ budget.total_wall }} total, {{ budget.wall_per_session }} per session,
{{ budget.max_sessions }} sessions, {{ budget.max_usd }}, {{ budget.max_infra_failures }} infra failures.
## Tools
Use the tool session over xh rollout, xh wait, xh status and xh result.
xh submit is disabled. Escalation uses xh flag-for-human.
## Readable paths
{{ readable_md }}
{{ masked_md }}
## Forbidden
{{ forbidden_md }}
## Deliverables
{{ deliverables_md }}
## Submit protocol
Never use xh submit or --final. Use complete_dev after inspecting real evidence.
## Holdout policy
Holdout is hidden and never used here. Development seeds {{ dev_seeds }}.
## Stop or abort
Use xh flag-for-human for an unresolved blocker.
"""


def _path(value):
    if not Path(value).is_absolute():
        raise ValueError('Absolute server path required')
    return str(Path(value).resolve(strict=True))


def _write(root, name, value):
    path = root / (name + '.json')
    if path.is_symlink():
        raise ValueError('Unexpected symlink in preparation')
    write_new(path, value)
    return str(path)


def _policy(profile, work):
    keys = {'expert_runtime', 'work', 'layout', 'native_config', 'scene_check_by_seed',
            'family', 'provider', 'library', 'holdout', 'budgets', 'expert_budget',
            'control_budgets', 'search', 'plan_root', 'scene_group_id', 'planner_output_tokens'}
    if set(profile) - keys:
        raise ValueError('Unexpected host fields in development profile')
    runtime = profile['expert_runtime']
    if runtime != {'mode': 'process', 'acknowledge_weak_isolation': True} or runtime['acknowledge_weak_isolation'] is not True:
        raise ValueError('Explicit process acknowledgement required')
    logical_id(profile['family'], label='family')
    Budgets.from_config(profile['budgets'])
    _path(profile['library'])
    limit = profile['expert_budget']
    if (set(limit) != {'timeout_s', 'max_calls'} or type(limit['timeout_s']) not in (int, float)
            or not 1 <= limit['timeout_s'] <= 1800 or type(limit['max_calls']) is not int
            or not 1 <= limit['max_calls'] <= 100000):
        raise ValueError('Invalid process Expert budget')
    provider = responses.validate_config(profile['provider'])
    responses._tokens(provider.get('output_tokens'))
    budget = phase35_actor.budget_for_work(work)
    if not provider['call_log'] or profile['budgets'].get('max_usd') is not None or (budget and budget.enforced):
        raise ValueError('Requires logged Responses and compatible existing spend policy')
    search = SearchConfig(**profile['search']).validate()
    if search.observation_mode != 'privileged_state':
        raise ValueError('Explicit privileged_state required')
    seeds = [*search.debug_seeds, *search.validation_seeds, *search.verification_seeds]
    validate_holdout_against_dev(load_holdout_seeds(_path(profile['holdout']['seeds_file'])),
                                 SeedSet.from_config({'explicit': seeds}))
    checks = profile['scene_check_by_seed']
    if set(checks) != {str(s) for s in seeds}:
        raise ValueError('Exactly the development seeds need checked scenes')
    return provider, search, {str(s): _path(checks[str(s)]) for s in seeds}


def _actor(root, profile, native, checks, provider, search, row, store, index_path):
    private = root / 'private'
    public = root / 'public'
    public_task = store.load(ArtifactRef.from_dict(row['public_task_ref']))
    files = {}
    for key, ref in {'public-task': row['public_task_ref'], **row.get('public_file_refs', {})}.items():
        if key not in ('public-task', 'scene-geometry'):
            raise ValueError('Unrecognized public file')
        path = Path(_write(public, key, store.load(ArtifactRef.from_dict(ref))))
        files[key] = dict(root=str(public), path=path.name, sha256=sha256_file(path))
    runtime = profile['expert_runtime']
    deployment = {key: native[key] for key in ('work', 'layout', 'native_config')}
    deployment.update(scene_check_by_seed=checks, task_ref=row['task_ref'], dev_only=True,
                      expert_budget=profile['expert_budget'], family=profile['family'],
                      expert_runtime=runtime, expert_runtime_dependencies=runtime_dependencies(runtime))
    config = _write(private, 'deployment', deployment)
    factory = Path(__file__).resolve().with_name('native_scene_rollout.py')
    pins = dict(entry='datafarm.entry.scene_job', factory_sha256=sha256_file(factory),
                configuration_sha256=sha256_file(config))
    target = 'native-parent/native'
    argv = [sys.executable, '-m', pins['entry'], '--factory', str(factory),
            '--factory-sha256', pins['factory_sha256'], '--config', config,
            '--config-sha256', pins['configuration_sha256'], '--expert-isolation', 'process',
            '--expert', '{run_dir}/expert_snapshot.py:{expert_class}', '--seed', '{seed}',
            '--attempt-id', '{attempt_id}', '--output', '{run_dir}/' + target]
    template = private / 'dev-brief.md'
    if not template.exists():
        with template.open('x') as stream:
            stream.write(BRIEF)
    if template.is_symlink() or template.read_text() != BRIEF:
        raise ValueError('Changed development brief')
    cls = native['class_name']
    holdout = {**profile['holdout'], 'seeds_file': _path(profile['holdout']['seeds_file'])}
    raw = dict(schema='datafarm.expert-harness.adapter/1', identity_profile='datafarm.logical-identity/1',
        task_id=row['task_id'], title=row['task_id'], task_ir=store.document(ArtifactRef.from_dict(row['task_ref'])).payload,
        brief=dict(template=str(template), facts=dict(default_class=cls)),
        verifier=dict(version='dev-only-v1', name='Execution summary only', judge_points=['terminal'],
                      criteria=['No success verdict, submission or training admission.']),
        runtime_facts=[dict(id='limits', title='Public control budgets', text=json.dumps(native['budgets']))],
        forbidden=['No holdout, submission or private file reads.'],
        deliverables=[dict(file='expert.py', what='Development strategy')],
        seeds=dict(dev=dict(explicit=[int(s) for s in checks])), holdout=holdout, budgets=profile['budgets'],
        agent=dict(backend='codex', model=provider['model']), expert=dict(default_file='expert.py', default_class=cls),
        workspace=dict(readable=[str(public)], protected=[str(private), str(store.root), holdout['seeds_file']]),
        isolation=dict(agent=runtime, rollout=runtime),
        rollout=dict(backend='local', dev_only=True, trusted_scene=pins,
            sim=dict(argv=argv, cwd='{run_dir}', log='sim.log', requires_output=target+'/episode-ref.json',
                     writable_run_subdirs=['native-parent'], timeout_s=profile['expert_budget']['timeout_s']),
            init_state=dict(file=target+'/initial-state.json', valid='valid', family='family'),
            dev_outcome=dict(schema='execution-summary/1', file=target+'/episode-ref.json')),
        manifest=dict(files=[str(factory), config]))
    _bind_scene_brief(raw)
    adapter = TaskAdapter.load(Path(_write(private, 'adapter', raw)))
    round_dir = str(root / 'round')
    actor = dict(provider={**provider, 'work_root': str(private/'provider')},
        public_task=str(public/'public-task.json'), store=str(store.root), routed_index=str(index_path),
        library=_path(profile['library']), task_work=native['work'],
        engine=dict(round_dir=round_dir, expert_class=cls, trace_relative='primitive.jsonl',
                    observation_mode='privileged_state'),
        tools=dict(search=asdict(search), ledger_dir=str(private/'ledger'), public_files=files, dev_only=True,
                   wall_s=min(3600, adapter.budgets.wall_per_session_s, adapter.budgets.total_wall_s)))
    phase35_actor.verify_public_binding(public_task, adapter)
    phase35_actor.verify_materialized_input(actor, public_task, adapter)
    actor_path = _write(private, 'actor', actor)
    paths = RoundPaths(Path(round_dir))
    with phase35_actor.task_lock(native['work']):
        if paths.round_json.exists():
            load_round_adapter(paths, adapter.path)
            if not paths.state.is_file():
                raise ValueError('Incomplete prior round; no automatic reset')
        else:
            prepare_round(adapter, paths.root, clock=Clock())
    return [sys.executable, '-m', 'datafarm.entry.phase35_actor', '--config', actor_path,
            '--round-dir', round_dir, '--adapter', str(private/'adapter.json'), '--require-dev-only']


def prepare(request, profile, output, *, approve_model=False, planner=None, router=None):
    from datafarm.entry.phase35_grounding import checked_factory
    from datafarm.entry.scene_rollout import SceneActions
    from datafarm.task.capabilities import native_from_host

    if type(approve_model) is not bool:
        raise ValueError('Explicit boolean approval required')
    output = Path(output).resolve()
    if any((p/'.git').exists() for p in (output, *output.parents)):
        raise ValueError('Private preparation output must stay outside Git')
    work = Path(_path(profile['work']))
    if output.is_relative_to(work) or work.is_relative_to(output):
        raise ValueError('Use separate work and output directories')
    store = ArtifactStore((work/'store').resolve(strict=True))
    provider, search, checks = _policy(profile, work)
    native = dict(work=str(work), layout=_path(profile['layout']), check=next(iter(checks.values())),
                  native_config=_path(profile['native_config']), budgets=profile['control_budgets'], class_name='Expert')
    factory, _, checked = checked_factory(work, Path(native['layout']), Path(native['check']), Path(native['native_config']))
    scene = checked['scene_graph']
    if any(read_json(path)['scene_graph'] != scene for path in checks.values()):
        raise ValueError('Development seeds must use the planned scene')
    host = factory()
    cap = native_from_host(store, scene, host, SceneActions(host, host, host),
                           budgets=native['budgets'], class_name=native['class_name'])
    if host.control_step or host.step_attempts or host.service.calls:
        raise ValueError('Unexpected physics during planning')
    del host, factory
    group = profile.get('scene_group_id', storage_key('scene-group', {'scene_ref': scene}))
    plan_root = Path(_path(profile['plan_root'])) if 'plan_root' in profile else output/'plans'
    plan = task_plan.plan_request(request_yaml=request, scene_refs=[scene], capabilities=[cap],
        scene_group_id=group, store=store, out_dir=plan_root, provider_config=provider,
        approve_model=approve_model and 'plan_root' not in profile,
        output_tokens=profile.get('planner_output_tokens', provider['output_tokens']), transport='responses', call=planner)
    proposal = read_json(plan_root/plan['operation_id']/'proposal.json')
    table = store.load(ArtifactRef.from_dict(plan['table_ref']))
    context = build_context(store.load(ArtifactRef.from_dict(table['request_ref'])), table['request_ref'],
                            group, load_scene_group(store, [scene], [cap]))
    routed = phase35.route_responsibilities(context, proposal, config=provider, output=output/'routing',
                                             approve_model=approve_model, call=router)
    index = task_plan.materialize_routed_plan(store, plan, routed, proposal, output, native_inputs=native)
    directory = output / storage_key('routed-plan', dict(table_ref=plan['table_ref'],
        responsibility_sha256=sha256_json(routed), native_evidence=index['native_evidence']))
    index_path = directory/'index.json'
    if read_json(index_path) != index:
        raise ValueError('Routed index changed')
    proposal_ref = store.put_json('task-proposal', proposal).to_dict()
    results = []
    for row in index['tasks']:
        item = dict(task_id=row['task_id'], status=row['status'], outer_missing=row['outer_missing'],
                    actor_missing=row['actor_missing'], collection_authorized=False)
        results.append(item)
        if row['status'] != 'dev_inputs_ready':
            continue
        root = directory / row['task_id'] / storage_key('dev', {'profile_sha256': sha256_json(profile)})
        item['actor_argv'] = _actor(root, profile, native, checks, provider, search, row, store, index_path)
        binding = source_binding(store, row['task_ref'], row['scene_ref'])
        task = normalize_task(store.load(ArtifactRef.from_dict(row['task_ref'])))
        ids = {r['id'] for r in task['requirements']}
        owners = validate_requirement_owners([r for r in index['requirement_owners'] if r['id'] in ids], task)
        packet = dict(store=str(store.root), index=str(index_path), index_sha256=sha256_file(index_path),
                      binding=binding, proposal_ref=proposal_ref, owners=owners, public_task_ref=row['public_task_ref'],
                      runtime_config=native['native_config'], runtime_sha256=sha256_file(native['native_config']))
        item['judge_packet'] = _write(root/'private', 'judge-packet', packet)
        item['judge_status'] = 'awaiting_measurements_and_cases'
    return dict(tasks=results, index=str(index_path), collection_authorized=False)


def judge(packet_path, cases, *, episode=None, observations=None, initial_state=None):
    """Reopen the exact current task store. No discovery of old runs or case labels."""
    packet = read_json(packet_path)
    store = ArtifactStore(Path(packet['store']).resolve(strict=True))
    index = read_json(packet['index'])
    binding = packet['binding']
    row = next(r for r in index['tasks'] if r['task_id'] == binding['task_id'])
    proposal = store.load(ArtifactRef.from_dict(packet['proposal_ref']))
    table = store.load(ArtifactRef.from_dict(index['source_table_ref']))
    original = next(r for r in table['tasks'] if r['task_id'] == binding['task_id'])
    scene = store.load(ArtifactRef.from_dict(row['scene_ref']))
    evidence = index['native_evidence'][scene['scene_id']]
    if (sha256_file(packet['index']) != packet['index_sha256']
            or sha256_file(packet['runtime_config']) != packet['runtime_sha256']
            or evidence['inputs']['native_config'] != packet['runtime_sha256']
            or row['task_ref'] != original['task_ref'] or row['scene_ref'] != original['scene_ref']
            or binding['request_ref'] != table['request_ref']
            or index['source_proposal_sha256'] != sha256_json(proposal)
            or table['identity']['proposal_sha256'] != sha256_json(proposal)
            or row['public_task_ref'] != packet['public_task_ref']
            or source_binding(store, row['task_ref'], row['scene_ref']) != binding):
        raise ValueError('Judge source binding changed')
    originals = {name: store.load(ArtifactRef.from_dict(row[name+'_ref'])) for name in ('task', 'scene')}
    ids = {r['id'] for r in normalize_task(originals['task'])['requirements']}
    if [r for r in index['requirement_owners'] if r['id'] in ids] != packet['owners']:
        raise ValueError('Changed requirement owners')
    public = store.load(ArtifactRef.from_dict(row['public_task_ref']))
    if episode is not None:
        if observations or initial_state:
            raise ValueError('Select a single measurement source')
        ref = read_json(episode)
        episode_ref = ref.get('episode_ref', ref)
        if not episode_ref:
            raise ValueError('Missing recorded Episode')
        payload = store.document(ArtifactRef.from_dict(episode_ref)).payload
        if (any(payload['setup'][key] != binding[key] for key in
                ('task_ref', 'scene_ref', 'request_ref', 'original_request_ref'))
                or payload['setup']['runtime_ref'] != scene['runtime_profile']):
            raise ValueError('Cross-task Episode')
        spec = observation_spec(payload, public, binding)
        state = payload['state_trace'][0]
    elif observations and initial_state:
        spec, state = read_json(observations), read_json(initial_state)
    else:
        raise ValueError('Provide a measured Episode or observations and initial state together')
    if spec['source_binding'] != binding or spec['public_task'] != public:
        raise ValueError('Cross-task observations')
    if state.get('control_step') != 0:
        raise ValueError('Initial state must be measured at step zero')
    originals.update(observations=spec, initial_state=state, requirement_owners=packet['owners'], cases=read_json(cases))
    root = Path(packet_path).resolve().parent / storage_key('judge', {'inputs_sha256': sha256_json(originals)})
    paths = {k: _write(root, k, v) for k, v in originals.items()}
    paths.update(store=str(store.root), runtime_config=packet['runtime_config'])
    composition = compose_inputs(SimpleNamespace(**paths))
    _write(root, 'evidence-index', composition['evidence_index'])
    argv = [sys.executable, '-m', 'datafarm.entry.judge_cli', 'build']
    for name, path in paths.items():
        argv.extend(['--'+name.replace('_', '-'), path])
    return dict(status='inputs_validated', frozen=False, collection_authorized=False, build_prefix=argv)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    dev = commands.add_parser('prepare')
    for name in ('profile', 'request', 'output'):
        dev.add_argument('--'+name, type=Path, required=True)
    dev.add_argument('--approve-model', action='store_true')
    review = commands.add_parser('judge')
    for name in ('packet', 'cases', 'episode', 'observations', 'initial-state'):
        review.add_argument('--'+name, type=Path, required=name in ('packet', 'cases'))
    args = parser.parse_args(argv)
    if args.command == 'prepare':
        result = prepare(args.request, read_json(args.profile), args.output, approve_model=args.approve_model)
    else:
        result = judge(args.packet, args.cases, episode=args.episode,
                       observations=args.observations, initial_state=args.initial_state)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
