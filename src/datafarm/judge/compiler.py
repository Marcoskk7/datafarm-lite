"""通用 Judge 构建器：候选生成 → 宿主检查 → 独立审查 → 自动冻结。"""
from copy import deepcopy
import json
import hashlib
import os
from pathlib import Path
import shutil

from datafarm.cap.io import write_json, write_source
from datafarm.expert.manifest import build_manifest, diff_manifests
from .execution import audit_source, run_source
from .protocol import (BUILD_SCHEMA, CONTRACT_SCHEMA, JudgeError, check, file_sha, identifier,
                       private_fields, sha, validate_candidate, validate_cases, validate_episode, validate_scene_binding, strict_json_loads, validate_composition, validate_composition_record)
from .keyframes import expand_case
from .manifest import RESPONSES_KIND, production_pair, validate_responses_execution


def read_json(path):
    return strict_json_loads(Path(path).read_bytes())


def ref(path, kind, media='application/json'):
    return dict(kind=kind, sha256=file_sha(path), media_type=media)


def immutable_json(path, value):
    data = (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf-8')
    if path.exists():
        check(path.read_bytes() == data, 'Persisted attempt changed: ' + str(path))
    else:
        write_json(path, value)


def public_task(inputs):
    """Only the validated public projection may enter CaP context."""
    from datafarm.cap.public_task import validate_public_task
    return validate_public_task(inputs['observations']['public_task'])


def model_inputs(inputs, composition=None):
    """模型只需任务与状态规格；完整开发轨迹留给宿主，避免上下文膨胀和样例记忆。

    Each summary carries the episode's exact top-level fields and its first state and action,
    so independent cases are written in the real layout rather than guessed from prose."""
    value = {k: deepcopy(v) for k, v in inputs.items() if k != 'development_cases'}
    value['development_case_summary'] = [dict(id=c['id'], expected_outcome=c['expected_outcome'],
        violates=c.get('violates', []), state_count=len(c['episode'].get('state_trace', [])),
        layout=episode_layout(c['episode']),
        scene_binding={'embedded_sha256': sha(c['scene_metadata'])} if 'scene_metadata' in c else c.get('scene_metadata_ref'))
        for c in inputs['development_cases']]
    # Keep the first template verbatim for independent keyframe expansion.
    # Only identical top-level fields are shared. Missing fields stay missing.
    if 'requirement_owners' in inputs:
        from .protocol import scored_requirements
        value['task_requirement_ids'] = [r['id'] for r in scored_requirements(inputs)]
    summaries = value['development_case_summary']
    for row in summaries[1:]:
        base = summaries[0]['layout']
        layout = row['layout']
        shared = [k for k in layout if k in base and sha(base[k]) == sha(layout[k])]
        if shared:
            row['copy_from_first_layout'] = shared
            for key in shared:
                del layout[key]
    if composition is not None:
        value['scene_composition'] = deepcopy(composition)
    return value



def restore_layout(summaries, index):
    # Restore only explicitly shared keys; never fill absent fields from case zero.
    check(type(index) is int and 0 <= index < len(summaries), 'Invalid layout index')
    row = summaries[index]
    layout = deepcopy(row['layout'])
    shared = row.get('copy_from_first_layout', [])
    check(isinstance(shared, list) and all(isinstance(k, str) for k in shared)
          and len(set(shared)) == len(shared), 'Invalid shared layout keys')
    base = summaries[0]['layout']
    check(all(k in base and k not in layout for k in shared), 'Ambiguous shared layout key')
    for key in shared:
        layout[key] = deepcopy(base[key])
    return layout


def repair_evidence(cases, reports):
    """Small temporal windows from failed public development cases only.

    Contact changes are observations, never inferred release or grasp labels.
    No selection of independent reviewer cases or holdout traces.
    """
    failed = {r['id'] for r in reports if not r['passed']}
    evidence = []
    for case in cases:
        if case['id'] not in failed:
            continue
        states = case['episode'].get('state_trace')
        # Malformed fixtures can be intentional error controls. An optional
        # preview must not hide the original host error or invent observations.
        if not states or not isinstance(states, list):
            continue
        from datafarm.ir.episode_state import validate_state
        try:
            for state in states:
                validate_state(state)
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
        changes = []
        previous = None
        for i, state in enumerate(states):
            contacts = state['contacts']
            pairs = contacts['rows']
            signature = (contacts['availability'], contacts['coverage'],
                         None if pairs is None else frozenset(
                             (tuple(sorted(((r['a'] or '', r['body_a']),
                                            (r['b'] or '', r['body_b'])))), r['dist_m'] <= 0)
                             for r in pairs))
            if i and signature != previous:
                changes.append(i)
            previous = signature
        selected = {0, len(states)-1}
        for i in changes[:2] + changes[-2:]:
            selected.update((i-1, i))
        rows = []
        for i in sorted(selected):
            state = states[i]
            contacts = state['contacts']
            pairs = contacts['rows']
            rows.append(dict(state_index=i, control_step=state['control_step'], time_s=state['time_s'],
                             frame_id=state['frame_id'], units=deepcopy(state['units']),
                             source=['state_trace', i],
                             contact_preview_complete=pairs is not None and len(pairs) <= 6,
                             pose_preview_complete=len(state['entities']) <= 6,
                             tcp=state['robot'].get('tcp'), gripper=state['robot'].get('gripper'),
                             pose_preview={name: {k: entity.get(k) for k in
                                           ('availability','position_m','quaternion_xyzw')}
                                           for name, entity in list(state['entities'].items())[:6]},
                             availability=contacts['availability'], coverage=contacts['coverage'],
                             row_count=None if pairs is None else len(pairs),
                             contact_preview=None if pairs is None else pairs[:6]))
        evidence.append(dict(id=case['id'], episode_sha256=sha(case['episode']),
                             state_count=len(states), sparse=len(selected) < len(states),
                             contact_changes=len(changes), samples=rows,
                             semantics='diagnostic snapshots only; no release, continuity or support conclusion'))
        if len(evidence) == 2:
            break
    return evidence


def episode_layout(episode):
    """Top-level fields verbatim; trajectory arrays reduced to their length and first entry."""
    out = {}
    for key, item in episode.items():
        if isinstance(item, list) and key != 'node_ids':
            out[key] = dict(length=len(item), first=deepcopy(item[0]) if item else None)
        else:
            out[key] = deepcopy(item)
    return out


def contract_for(candidate, inputs, identity, composition=None):
    contract = dict(schema_version=CONTRACT_SCHEMA, task_id=inputs['task']['task_id'],
                task_version=inputs['task']['task_version'], freeze_id=identity,
                requirements=deepcopy(inputs['task']['requirements']), conditions=deepcopy(candidate['conditions']),
                thresholds={t['id']: deepcopy(t) for t in candidate['thresholds']},
                required_capabilities=candidate['required_capabilities'][:],
                observations=deepcopy(inputs['observations']), scene_sha256=sha(inputs['scene']),
                public_task=public_task(inputs))
    if composition is not None:
        runtime = validate_composition_record(inputs, composition)
        contract['scene_sha256'] = sha(runtime)
        contract['scene_composition_sha256'] = sha(composition)
    if 'requirement_owners' in inputs:
        contract['requirement_owners'] = deepcopy(inputs['requirement_owners'])
    contract['source_binding'] = deepcopy(inputs['observations']['source_binding'])
    return contract


def verify_dependency_pins(dependencies, pins):
    check(set(dependencies) == set(pins), 'Dependency pin inventory mismatch')
    for name, path in dependencies.items():
        check(file_sha(path) == pins[name], 'Dependency differs from original pin: ' + name)


def snapshot_dependencies(dependencies, pins):
    """Verified immutable bytes; original hashes must never be recomputed as new truth."""
    verify_dependency_pins(dependencies, pins)
    snapshots = {}
    for name, path in dependencies.items():
        raw = path.read_bytes()
        check(hashlib.sha256(raw).hexdigest() == pins[name], 'Dependency changed while reading snapshot')
        snapshots[name] = raw
    verify_dependency_pins(dependencies, pins)
    return snapshots


def resolve_case_scenes(cases, default_scene, scene_root=None):
    """Materialize verified ref bytes once; retain refs for freeze dependency inventory."""
    validate_cases(cases)
    resolved, dependencies = [], {}
    for case in cases:
        row = deepcopy(case)
        if 'scene_metadata_ref' in row:
            reference = row['scene_metadata_ref']
            check(scene_root is not None, 'Case scene reference requires explicit host scene_root')
            root = Path(scene_root).resolve(strict=True)
            name = reference['path']
            check(not Path(name).is_absolute() and '..' not in Path(name.replace('\\', '/')).parts,
                  'Unsafe case scene path')
            path = (root / name).resolve(strict=True)
            check(path.is_relative_to(root) and path.is_file(), 'Case scene outside host root')
            raw = path.read_bytes()
            check(hashlib.sha256(raw).hexdigest() == reference['sha256'], 'Case scene digest changed')
            row['scene_metadata'] = strict_json_loads(raw)
            check(file_sha(path) == reference['sha256'], 'Case scene changed during snapshot read')
            check(isinstance(row['scene_metadata'], dict), 'Case scene must be object')
            dependencies['case-scene-' + reference['sha256']] = path
            # Ref stays in original inputs/dependencies; materialized case has unambiguous scene.
            row.pop('scene_metadata_ref')
        selected = row.get('scene_metadata', default_scene)
        private_fields(selected)
        if 'scene_metadata' in row:
            validate_scene_binding(row['episode'], selected)
        resolved.append(row)
    return resolved, dependencies


def test_cases(source, contract, scene, cases, *, scene_root=None):
    cases, _ = resolve_case_scenes(cases, scene, scene_root)
    reports = []
    for case in cases:
        selected = case.get('scene_metadata', scene)
        verdict = run_source(source, case['episode'], contract, selected)
        repeated = run_source(source, case['episode'], contract, selected)
        expected = case['expected_outcome']
        # 反例不仅要总体失败，还须真实触发所标注的那个条件，避免伪造覆盖。
        violations = case.get('violates', [])
        deterministic = sha(verdict) == sha(repeated)
        matched = deterministic and verdict['outcome'] == expected and all(verdict['predicate_results'].get(v) is False for v in violations)
        reports.append(dict(id=case['id'], expected=expected, violates=violations, deterministic=deterministic,
                            passed=matched, result=verdict,
                            known_violations=[k for k,v in verdict['predicate_results'].items() if v is False],
                            unknown_conditions=[k for k,v in verdict['predicate_results'].items() if v is None]))
    return reports


def reviewed_cases(review, candidate, contract, template=None):
    check(isinstance(review, dict) and set(review) == {'verdict', 'condition_checks', 'independent_cases', 'issues'},
          'Invalid independent review')
    check(review['verdict'] in ('pass', 'revise', 'needs_input'), 'Unknown review verdict')
    check(isinstance(review['issues'], list) and all(isinstance(v, str) for v in review['issues']), 'Invalid review issues')
    ids = {c['id'] for c in candidate['conditions']}
    checks = review['condition_checks']
    check(isinstance(checks, list) and {c.get('condition_id') for c in checks} == ids and len(checks) == len(ids),
          'Review did not cover every condition')
    if review['verdict'] == 'pass':
        check(not review['issues'] and all(c.get(k) is True for c in checks
              for k in ('faithful', 'thresholds_supported', 'observables_sufficient')), 'Review attestation incomplete')
    cases = []
    for case in review['independent_cases']:
        case_id = identifier(case['id'])
        keyframes, episode_text = case.get('keyframes_json'), case.get('episode_json')
        check((keyframes is None) != (episode_text is None),
              f'Independent case {case_id} needs exactly one of keyframes_json or episode_json')
        if keyframes is not None:
            check(template is not None, 'Keyframe cases need a recorded development episode as template')
            episode = expand_case(keyframes, template)
        else:
            try:
                episode = strict_json_loads(episode_text)
            except (ValueError, TypeError) as exc:
                raise JudgeError(f'Invalid independent case {case_id}: episode_json is not JSON') from exc
        row = dict(id=case_id, episode=episode, expected_outcome=case['expected_outcome'], violates=case['violates'])
        if case.get('scene_json') is not None:
            row['scene_metadata'] = strict_json_loads(case['scene_json'])
            check(isinstance(row['scene_metadata'], dict), 'Independent scene must be an object')
            private_fields(row['scene_metadata'])
            validate_scene_binding(episode, row['scene_metadata'])
        cases.append(row)
    validate_cases(cases)
    if review['verdict'] == 'pass':
        check({'success', 'failure'} <= {c['expected_outcome'] for c in cases},
              'Independent review requires positive and negative cases')
        for case in cases:
            # Error and aborted controls can intentionally omit measured evidence.
            if case['expected_outcome'] in ('success', 'failure'):
                try:
                    validate_episode(case['episode'], contract)
                    termination = case['episode'].get('termination', {})
                    check(isinstance(termination, dict), 'Episode termination must be an object')
                    check(termination.get('status') != 'aborted', 'Physical control cannot be aborted')
                except (ValueError, KeyError, TypeError, AttributeError) as exc:
                    raise JudgeError(f'Invalid independent case {case["id"]}: {exc}') from exc
    return cases


def runtime_dependencies():
    """判定语义依赖也纳入冻结，不能只哈希生成的入口程序。"""
    root = Path(__file__).resolve().parent
    # 包初始化与 JSON 读取器同样能影响判定输入，不能只绑定 evaluate 的直接调用文件。
    # 正式入口 entry/judge_cli.py 与注入的 Codex 传输同样纳入：改动它们必须使冻结失效。
    return sorted(root.glob('*.py')) + [root.parent / n for n in (
        '__init__.py', 'kernel/__init__.py', 'kernel/io.py', 'kernel/file_lock.py',
        'kernel/episode_measurements.py', 'kernel/measurement_geometry_codec.py',
        'cap/__init__.py', 'cap/io.py', 'adapters/__init__.py', 'adapters/agent_harness/__init__.py',
        'adapters/agent_harness/codex/__init__.py', 'adapters/agent_harness/codex/structured.py',
        'adapters/agent_harness/codex/fyp_gateway.py', 'entry/codex_gateway.py',
        'adapters/sandbox/__init__.py', 'adapters/sandbox/proot.py', 'adapters/sandbox/proot_exec.py',
        'adapters/sandbox/scene_runtime.py', 'adapters/sandbox/scene_proot.py', 'adapters/sandbox/model.py',
        'adapters/sandbox/registry.py', 'adapters/sandbox/bwrap.py', 'adapters/sandbox/unshare.py',
        'adapters/sandbox/jobwrapper.py', 'ir/episode_state.py',
        'adapters/agent_harness/scene_execution.py', 'adapters/agent_harness/scene_worker.py', 'entry/scene_job.py',
        'entry/scene_rollout.py',
        'expert/__init__.py', 'expert/manifest.py', 'expert/util.py', 'expert/state.py',
        'expert/layout.py', 'expert/adapter.py', 'expert/rollout.py', 'entry/__init__.py', 'entry/judge_cli.py', 'kernel/identifiers.py', 'kernel/schema.py', 'kernel/artifacts.py',
        'expert/episode.py', 'task/__init__.py', 'task/request_profile.py', 'cap/public_task.py', 'task/planning.py',
        'kernel/store.py', 'ir/__init__.py', 'ir/common.py', 'ir/scene_graph.py', 'ir/asset_record.py',
        'ir/execution_outcome.py', 'entry/native_scene_rollout.py',
        'adapters/sim/mujoco_runtime.py', 'simulation/tcp_control.py', 'render/terminal_capture.py',
        'render/native_online_capture.py')]


def freeze(folder, candidate, contract, inputs, author, reviewer, reports, cases, dependencies, *, dependency_pins=None, dependency_snapshots=None, composition=None, trusted_responses=None):
    """所有门槛通过后生成最终包；freeze.json 是外部 adapter 固定的内容锚点。"""
    dependency_pins = dependency_pins if dependency_pins is not None else {k: file_sha(v) for k, v in dependencies.items()}
    dependency_snapshots = dependency_snapshots if dependency_snapshots is not None else snapshot_dependencies(dependencies, dependency_pins)
    verify_dependency_pins(dependencies, dependency_pins)
    bundle = folder / 'frozen'
    review = read_json(folder / 'review.json')
    production, provenance_dependencies = production_pair(candidate, author, review, reviewer, trusted_responses=trusted_responses)
    for name, path in provenance_dependencies.items():
        check(name in dependencies and dependencies[name] == path,
              'Responses evidence/source must be pinned before freeze')
    # 部分写入后中断可续接；每个已经落盘的文件必须字节一致，禁止回填新内容。
    if (bundle / 'freeze.json').exists():
        verify_bundle(bundle, file_sha(bundle / 'freeze.json'), allow_fixture=True)
        frozen = read_json(bundle / 'freeze.json')
        return dict(status='frozen', ready_for_cap=frozen['ready_for_cap'], bundle=str(bundle.resolve()),
                    freeze_ref=ref(bundle / 'freeze.json', 'judge-freeze'), task_contract_ref=frozen['task_contract_ref'])
    if composition is not None:
        validate_composition_record(inputs, composition)
    bundle.mkdir(exist_ok=True)
    if RESPONSES_KIND in (author.get('kind'), reviewer.get('kind')):
        immutable_json(bundle / 'responses-host-trust.json', trusted_responses)
    if composition is not None:
        immutable_json(bundle / 'composition.json', composition)
    source = candidate['source'].replace('\r\n', '\n').encode('utf-8')
    if (bundle / 'judge.py').exists():
        check((bundle / 'judge.py').read_bytes() == source, 'Persisted judge source changed')
    else:
        write_source(bundle / 'judge.py', candidate['source'])
    for name, value in [('conditions', candidate['conditions']), ('input', inputs), ('scene', composition['runtime_scene'] if composition is not None else inputs['scene']),
                        ('cases', cases), ('validation', reports), ('author-execution', author),
                        ('reviewer-execution', reviewer), ('review', read_json(folder / 'review.json'))]:
        immutable_json(bundle / (name + '.json'), value)
    if (folder / 'reviewer-evidence.json').exists():
        immutable_json(bundle / 'reviewer-evidence.json', read_json(folder / 'reviewer-evidence.json'))
    contract.update(judge_ref=ref(bundle / 'judge.py', 'judge-source', 'text/x-python'),
                    negative_controls_ref=ref(bundle / 'cases.json', 'judge-controls'),
                    validation_ref=ref(bundle / 'validation.json', 'judge-validation'),
                    review_ref=ref(bundle / 'review.json', 'judge-review'), ready_for_cap=production)
    immutable_json(bundle / 'task-contract.json', contract)
    copied = []
    for name, path in dependencies.items():
        identifier(name)
        target = bundle / 'dependencies' / name
        target.parent.mkdir(exist_ok=True)
        expected = dependency_pins[name]
        check(file_sha(path) == expected, 'Dependency changed before freeze copy')
        raw = dependency_snapshots[name]
        check(hashlib.sha256(raw).hexdigest() == expected, 'Dependency snapshot differs from original pin')
        if target.exists():
            check(file_sha(target) == expected, 'Persisted dependency changed')
        else:
            target.write_bytes(raw)
        check(file_sha(target) == expected and file_sha(path) == expected, 'Dependency changed at freeze copy boundary')
        copied.append(target.resolve())
    # 原始部署依赖也必须保护：只验证包内副本会漏掉运行中实际使用的资产被替换。
    review_originals = []
    if (bundle / 'reviewer-evidence.json').exists():
        from .input_assembly import verify_evidence_index
        index = read_json(bundle / 'reviewer-evidence.json')
        verify_evidence_index(index)
        review_originals = [Path(row['path']) for row in index]
    protected = sorted(p.resolve() for p in bundle.iterdir() if p.is_file()) + copied + list(dependencies.values()) + review_originals + runtime_dependencies()
    baseline = build_manifest([str(p) for p in protected], extra={'freeze_id': contract['freeze_id']})
    check(all(v['kind'] == 'file' for v in baseline['entries'].values()), 'Frozen dependency missing or not regular')
    frozen = dict(schema_version='judge-freeze/1', freeze_id=contract['freeze_id'],
                  ready_for_cap=production, manifest=baseline, task_contract_ref=ref(bundle / 'task-contract.json', 'task-contract'))
    verify_dependency_pins(dependencies, dependency_pins)
    for name, path in dependencies.items():
        check(baseline['entries'][str(path.resolve())]['sha256'] == dependency_pins[name], 'Manifest dependency differs from original pin')
    write_json(bundle / 'freeze.json', frozen)
    verify_dependency_pins(dependencies, dependency_pins)
    return dict(status='frozen', ready_for_cap=production, bundle=str(bundle.resolve()),
                freeze_ref=ref(bundle / 'freeze.json', 'judge-freeze'), task_contract_ref=frozen['task_contract_ref'])


def verify_bundle(bundle, expected_sha256=None, *, allow_fixture=False):
    bundle = Path(bundle).resolve()
    check(allow_fixture or isinstance(expected_sha256, str) and len(expected_sha256) == 64,
          'Production evaluation requires an external freeze SHA-256 anchor')
    if expected_sha256:
        check(file_sha(bundle / 'freeze.json') == expected_sha256, 'Freeze anchor changed')
    frozen = read_json(bundle / 'freeze.json')
    check(frozen.get('schema_version') == 'judge-freeze/1', 'Unsupported freeze version')
    check(frozen.get('ready_for_cap') is True or allow_fixture, 'Scripted fixture cannot start production CaP')
    baseline = frozen['manifest']
    current = build_manifest(baseline['entries'], extra=baseline.get('extra'))
    check(not diff_manifests(baseline, current) and current['digest'] == baseline['digest'], 'Frozen judge dependency changed')
    if (bundle / 'reviewer-evidence.json').exists():
        from .input_assembly import verify_evidence_index
        verify_evidence_index(read_json(bundle / 'reviewer-evidence.json'))
    contract = read_json(bundle / 'task-contract.json')
    check(contract['schema_version'] == CONTRACT_SCHEMA and contract['freeze_id'] == frozen['freeze_id'], 'Contract mismatch')
    from .episode_input import validate_observation_spec
    validate_observation_spec(contract['observations'])
    check(contract.get('source_binding') == contract['observations']['source_binding'], 'Contract source binding differs')
    from .protocol import build_input
    inputs = read_json(bundle / 'input.json')
    check(build_input(inputs['task']['original'], inputs['scene'], inputs['observations'], inputs['development_cases'],
                     requirement_owners=inputs.get('requirement_owners')) == inputs,
          'Frozen input uses an obsolete or invalid /1 layout')
    check(contract['task_id'] == inputs['task']['task_id'] and contract['task_version'] == inputs['task']['task_version'],
          'Frozen task identity differs')
    candidate = dict(source=(bundle / 'judge.py').read_text(encoding='utf-8'),
                     conditions=contract['conditions'], thresholds=list(contract['thresholds'].values()),
                     required_capabilities=contract['required_capabilities'], missing_inputs=[])
    check(not validate_candidate(candidate, inputs), 'Frozen Judge has unsupported capabilities')
    composition_path = bundle / 'composition.json'
    composition = read_json(composition_path) if composition_path.exists() else None
    check(('scene_composition_sha256' in contract) == (composition is not None), 'Composition mode differs')
    selected_scene = validate_composition_record(inputs, composition) if composition is not None else inputs['scene']
    check(read_json(bundle / 'scene.json') == selected_scene, 'Frozen runtime scene differs')
    expected = contract_for(candidate, inputs, frozen['freeze_id'], composition)
    check(all(contract.get(k) == v for k, v in expected.items()), 'Frozen contract semantics differ from input')
    check(contract.get('ready_for_cap') is frozen['ready_for_cap'], 'Frozen readiness differs')
    author, reviewer = read_json(bundle / 'author-execution.json'), read_json(bundle / 'reviewer-execution.json')
    if RESPONSES_KIND in (author.get('kind'), reviewer.get('kind')):
        original = candidate
        if author.get('kind') == RESPONSES_KIND:
            original = read_json(Path(author['provenance']['files']['decision.json']['path']))
            normalized = {**original, 'source': original['source'].replace('\r\n', '\n')}
            check(normalized == candidate, 'Frozen Judge differs from Responses decision')
        production, provenance_dependencies = production_pair(original, author, read_json(bundle / 'review.json'), reviewer,
            trusted_responses=read_json(bundle / 'responses-host-trust.json'))
        check(frozen['ready_for_cap'] is production, 'Responses production readiness differs')
        check(all(str(path) in baseline['entries'] for path in provenance_dependencies.values()),
              'Frozen Responses provenance dependency missing')
    check(file_sha(bundle / 'task-contract.json') == frozen['task_contract_ref']['sha256'], 'TaskContract changed')
    check(file_sha(bundle / 'judge.py') == contract['judge_ref']['sha256'], 'Judge source changed')
    return contract


def evaluate_bundle(bundle, episode, expected_sha256=None, *, allow_fixture=False, host_scene=None,
                    diagnose_execution=False, diagnose_resources=False, geometry_store=None,
                    geometry_requests=None, geometry_limits=None, resource_diagnostics_sink=None):
    # 内容异常不是合法任务失败，应直接拒绝使用这个冻结版本。
    contract = verify_bundle(bundle, expected_sha256, allow_fixture=allow_fixture)
    bundle = Path(bundle)
    scene = read_json(bundle / 'scene.json')
    if host_scene is not None:
        check(isinstance(host_scene, dict), 'Runtime host scene must be an object')
        graph = scene.get('source_scene_graph_sha256', contract['source_binding']['scene_ref']['sha256'])
        runtime_graph = host_scene.get('source_scene_graph_sha256', contract['source_binding']['scene_ref']['sha256'])
        check(graph is not None and runtime_graph == graph,
              'Runtime host scene differs from frozen source scene')
        # Only host observation records may vary. Geometry constants, algorithms,
        # limits, mass, frames and every other frozen field remain byte-canonical equal.
        mutable = {'geometry_trust', 'hard_attestation', 'solved_samples',
                   'solver_geometry_samples', 'trusted_geometry_samples'}
        check({k: v for k, v in host_scene.items() if k not in mutable} ==
              {k: v for k, v in scene.items() if k not in mutable},
              'Runtime host scene changed frozen constants')
        for key, varying in (
                ('geometry_trust', {'source_episode_sha256'}),
                ('hard_attestation', {'source_episode_sha256', 'hard_results', 'executed_substep_count'})):
            frozen_header = {k: v for k, v in scene.get(key, {}).items() if k not in varying}
            runtime_header = {k: v for k, v in host_scene.get(key, {}).items() if k not in varying}
            check(runtime_header == frozen_header, 'Runtime host scene changed frozen attestation policy')
        validate_scene_binding(episode, host_scene)
        digest = sha(episode)
        for key in ('geometry_trust', 'hard_attestation'):
            check(host_scene.get(key, {}).get('source_episode_sha256') == digest,
                  'Runtime host scene not bound to current canonical episode')
        private_fields(host_scene)
        scene = host_scene
    check(type(diagnose_execution) is bool, 'Explicit boolean diagnostic mode required')
    options = {'diagnose_execution': True} if diagnose_execution else {}
    if resource_diagnostics_sink is not None:
        options["resource_diagnostics_sink"] = resource_diagnostics_sink
    if diagnose_resources:
        options['diagnose_resources'] = True
    if geometry_requests is not None or geometry_store is not None or geometry_limits is not None:
        options.update(geometry_store=geometry_store, geometry_requests=geometry_requests, geometry_limits=geometry_limits)
    return run_source((bundle / 'judge.py').read_text(encoding='utf-8'), episode, contract, scene, **options)


class JudgeCompiler:
    """最多三版候选；身份与中间产物落盘，中断后只续接原调用，不隐式重发。"""
    def __init__(self, provider, *, max_candidates=3, trusted_responses=None):
        check(type(max_candidates) is int and 1 <= max_candidates <= 3, 'At most three candidate versions')
        self.provider, self.max_candidates = provider, max_candidates
        self.trusted_responses = deepcopy(trusted_responses)

    def _complete(self, work, role, payload):
        """两角色共用任务调用账本；费用未知保留 null，不伪装成零或硬预算。"""
        path = work / 'model-usage.json'
        ledger = read_json(path) if path.exists() else dict(schema_version='judge-model-usage/1',
            cost_mode='advisory', cost_usd=None, cost_status='unknown', calls={})
        key = sha({'role': role, 'payload': payload, 'provider': getattr(self.provider, 'fingerprint', None)})
        previous = ledger['calls'].get(key, {})
        ledger['calls'][key] = {**previous, 'role':role, 'status':'starting', 'cost_usd':None}
        write_json(path, ledger)
        try:
            value, execution = self.provider.complete(role, payload)
            if execution.get('kind') == RESPONSES_KIND:
                validate_responses_execution(value, execution, expected_request={'role': role, 'payload': payload},
                                             expected_config=self.provider.config)
        except BaseException:
            ledger['calls'][key]['status'] = 'pending_or_failed'
            write_json(path, ledger)
            raise
        receipt = execution.get('receipt', {})
        ledger['calls'][key].update(status='complete', identity=receipt.get('identity'),
            usage=receipt.get('usage'), upstream_requests=receipt.get('transport', {}).get('upstream_requests'),
            actual_model=receipt.get('actual_model') if execution.get('kind') == RESPONSES_KIND
            else receipt.get('transport', {}).get('actual_model'))
        write_json(path, ledger)
        return value, execution

    def build(self, inputs, work, dependencies=None, *, scene_root=None, runtime_scene=None,
              reviewer_public_ids=(), reviewer_max_bytes=None):
        dependencies = {k: Path(v).resolve(strict=True) for k, v in (dependencies or {}).items()}
        if {'input','candidate','host-tests'} & dependencies.keys():
            raise ValueError('Dependency shadows a reserved Reviewer original')
        inline = None
        if reviewer_public_ids or reviewer_max_bytes is not None:
            from .input_assembly import evidence_index, reviewer_inline_evidence
            selected = list(reviewer_public_ids)
            check(set(selected) <= dependencies.keys(), 'Unknown Reviewer public file')
            inline = reviewer_inline_evidence(evidence_index({k:dependencies[k] for k in selected}),
                                               selected, max_total_bytes=reviewer_max_bytes)
            for row in inline:
                private_fields(strict_json_loads(row['content']))
                row.pop('path')
        if getattr(self.provider, 'kind', None) == RESPONSES_KIND:
            import inspect
            from .manifest import trusted_responses_execution, OFFICIAL_IDENTITIES
            if self.trusted_responses is not None:
                trusted_responses_execution({}, self.trusted_responses)
                if self.trusted_responses['fixture'] is False:
                    check({
                        'transport': self.provider.call.__module__ + ':' + self.provider.call.__qualname__,
                        'composition': type(self.provider).__module__ + ':' + type(self.provider).__qualname__,
                    } == OFFICIAL_IDENTITIES, 'Trusted host requires official callable/provider identities')
            for name, path in (('responses-transport', inspect.getsourcefile(self.provider.call)),
                               ('responses-composition', inspect.getsourcefile(type(self.provider)))):
                check(name not in dependencies, 'Responses dependency name collision')
                dependencies[name] = Path(path).resolve(strict=True)
        check(inputs.get('schema_version') == BUILD_SCHEMA, 'Unsupported build input version')
        from .protocol import build_input
        check(build_input(inputs['task']['original'], inputs['scene'], inputs['observations'], inputs['development_cases'],
                     requirement_owners=inputs.get('requirement_owners')) == inputs,
              'Build input normalization changed or missing')
        private_fields(inputs)
        composition = validate_composition(inputs, runtime_scene) if runtime_scene is not None else None
        selected_scene = composition['runtime_scene'] if composition is not None else inputs['scene']
        development_cases, scene_dependencies = resolve_case_scenes(inputs['development_cases'], inputs['scene'], scene_root)
        check(not set(dependencies) & set(scene_dependencies), 'Case dependency name collision')
        dependencies.update(scene_dependencies)
        dependency_pins = {k: file_sha(v) for k, v in dependencies.items()}
        for case in inputs['development_cases']:
            if 'scene_metadata_ref' in case:
                expected = case['scene_metadata_ref']['sha256']
                check(dependency_pins['case-scene-' + expected] == expected, 'Original case scene pin changed before identity')
        dependency_snapshots = snapshot_dependencies(dependencies, dependency_pins)
        identity_fields = dict(inputs=inputs, policy={'max_candidates': self.max_candidates, 'trusted_responses': self.trusted_responses},
                            provider=getattr(self.provider, 'fingerprint', type(self.provider).__qualname__),
                            dependencies=dependency_pins,
                            implementation={str(p.relative_to(Path(__file__).resolve().parent.parent)): file_sha(p)
                                            for p in runtime_dependencies()})
        if composition is not None:
            identity_fields['composition'] = composition
        if inline is not None:
            check(all(dependency_pins[r['id']] == r['sha256'] for r in inline), 'Reviewer original changed')
            identity_fields['policy']['reviewer_public_ids'] = selected
            identity_fields['policy']['reviewer_max_bytes'] = reviewer_max_bytes
        identity = sha(identity_fields)
        work = Path(work)
        work.mkdir(parents=True, exist_ok=True)
        # 原子锁避免两个构建器并发写入同一候选；崩溃残留锁必须检查后显式恢复。
        try:
            handle = os.open(work / '.build.lock', os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError as exc:
            raise JudgeError('Build locked; inspect active process before removing stale lock') from exc
        os.write(handle, str(os.getpid()).encode())
        os.close(handle)
        try:
            state_path = work / 'build.json'
            if state_path.exists():
                state = read_json(state_path)
                check(state['identity'] == identity, 'Build inputs/code changed; create a new task version/work directory')
                if state.get('status') == 'frozen':
                    verify_bundle(state['bundle'], state['freeze_ref']['sha256'], allow_fixture=True)
                    return state
            else:
                write_json(work / 'input.json', inputs)
            state = dict(identity=identity, status='building', attempts=[])
            feedback = []
            for number in range(1, self.max_candidates+1):
                folder = work / f'candidate-{number:02}'
                folder.mkdir(exist_ok=True)
                try:
                    author_request = dict(inputs=model_inputs(inputs, composition), candidate_version=number, revision_feedback=feedback)
                    candidate, author = self._complete(work, 'judge_author', author_request)
                    immutable_json(folder / 'candidate.json', candidate)
                    immutable_json(folder / 'author-execution.json', author)
                    check(author.get('role') == 'judge_author', 'Wrong author execution role')
                    missing_caps = validate_candidate(candidate, inputs)
                    if candidate['missing_inputs'] or missing_caps:
                        # Diagnostic only: no Reviewer/freeze or evidence relaxation.
                        if candidate['missing_inputs'] and not missing_caps:
                            audit_source(candidate['source'])
                            contract = contract_for(candidate, inputs, identity, composition)
                            reports = test_cases(candidate['source'], contract, selected_scene, development_cases)
                            immutable_json(folder / 'host-tests.json', reports)
                            state['diagnostic_host_tests'] = reports
                        state.update(status='needs_input' if candidate['missing_inputs'] else 'needs_capability',
                                     missing_inputs=candidate['missing_inputs'], missing_capabilities=missing_caps)
                        write_json(state_path, state)
                        return state
                    audit_source(candidate['source'])
                    contract = contract_for(candidate, inputs, identity, composition)
                    reports = test_cases(candidate['source'], contract, selected_scene, development_cases)
                    immutable_json(folder / 'host-tests.json', reports)
                    check(all(r['passed'] for r in reports), 'Host case mismatch')
                    # reviewer 只看当前候选和原输入，不传作者会话、解释或上一版修订历史。
                    from .input_assembly import evidence_index
                    originals = {'input': work / 'input.json', 'candidate': folder / 'candidate.json',
                                 'host-tests': folder / 'host-tests.json', **dependencies}
                    review_index = evidence_index(originals)
                    immutable_json(folder / 'reviewer-evidence.json', review_index)
                    payload = dict(inputs=model_inputs(inputs, composition), candidate=candidate,
                                   host_tests=reports, public_evidence_index=review_index)
                    if inline is not None:
                        verify_dependency_pins(dependencies, dependency_pins)
                        payload['public_originals'] = inline
                    review, reviewer = self._complete(work, 'judge_reviewer', payload)
                    immutable_json(folder / 'review.json', review)
                    immutable_json(folder / 'reviewer-execution.json', reviewer)
                    check(reviewer.get('role') == 'judge_reviewer', 'Wrong reviewer execution role')
                    a_sessions = author.get('receipt', {}).get('sessions', [])
                    r_sessions = reviewer.get('receipt', {}).get('sessions', [])
                    check(len(a_sessions) == len(r_sessions) == 1 and not set(a_sessions) & set(r_sessions),
                          'Author/reviewer must be separate fresh executions')
                    template = inputs['development_cases'][0]['episode'] if inputs['development_cases'] else None
                    independent = reviewed_cases(review, candidate, contract, template)
                    if review['verdict'] == 'needs_input':
                        state.update(status='needs_input', missing_inputs=review['issues'])
                        write_json(state_path, state)
                        return state
                    check(review['verdict'] == 'pass', 'Independent review requested revision: ' + '; '.join(review['issues']))
                    combined = development_cases + independent
                    validate_cases(combined)
                    ids = {c['id'] for c in candidate['conditions']}
                    covered = {v for c in combined if c['expected_outcome'] == 'failure' for v in c.get('violates', [])}
                    check(ids == covered, 'Every condition needs a labeled negative control')
                    production, provenance_dependencies = production_pair(candidate, author, review, reviewer, trusted_responses=self.trusted_responses)
                    if composition is not None and (production or RESPONSES_KIND in (author.get('kind'), reviewer.get('kind'))):
                        mutable = {'geometry_trust','hard_attestation','trusted_geometry_samples','solved_samples','solver_geometry_samples'}
                        for case in combined:
                            selected = case.get('scene_metadata', selected_scene)
                            check({k:v for k,v in selected.items() if k not in mutable} == {k:v for k,v in selected_scene.items() if k not in mutable}, 'Production case changed runtime policy constants')
                            for key, varying in [('geometry_trust', {'source_episode_sha256'}), ('hard_attestation', {'source_episode_sha256','hard_results','executed_substep_count'})]:
                                check({k:v for k,v in selected.get(key,{}).items() if k not in varying} == {k:v for k,v in selected_scene.get(key,{}).items() if k not in varying}, 'Production case changed runtime header')
                    all_reports = test_cases(candidate['source'], contract, selected_scene, combined)
                    immutable_json(folder / 'all-tests.json', all_reports)
                    bad = [r for r in all_reports if not r['passed']]
                    check(not bad, 'Independent case mismatch: ' + '; '.join(
                        f'{r["id"]} expected={r["expected"]} actual={r["result"]["outcome"]}'
                        for r in bad))
                    verify_dependency_pins(dependencies, dependency_pins)
                    freeze_dependencies = dict(dependencies)
                    freeze_pins, freeze_snapshots = dict(dependency_pins), dict(dependency_snapshots)
                    for name, path in provenance_dependencies.items():
                        check(name not in freeze_dependencies, 'Responses provenance dependency collision')
                        freeze_dependencies[name] = path
                        role, evidence_name = name[len('responses-'):].split('-', 1)
                        execution = author if role == 'judge_author' else reviewer
                        proof = execution['provenance']
                        record = proof['files'].get(evidence_name, proof['sources'].get(evidence_name))
                        freeze_pins[name] = record['sha256']
                    freeze_snapshots.update(snapshot_dependencies(provenance_dependencies,
                        {name: freeze_pins[name] for name in provenance_dependencies}))
                    state.update(freeze(folder, candidate, contract, inputs, author, reviewer,
                                        all_reports, combined, freeze_dependencies, dependency_pins=freeze_pins,
                                        dependency_snapshots=freeze_snapshots, composition=composition,
                                        trusted_responses=self.trusted_responses))
                    state['attempts'].append(dict(version=number, status='frozen', candidate_sha256=sha(candidate)))
                    write_json(state_path, state)
                    return state
                except (JudgeError, ValueError, KeyError, TypeError, AttributeError) as exc:
                    failure = dict(version=number, status='validation_failed', reason=str(exc))
                    if (folder / 'host-tests.json').exists():
                        failure['host_tests'] = read_json(folder / 'host-tests.json')
                        failure['development_windows'] = repair_evidence(development_cases, failure['host_tests'])
                    write_json(folder / 'failure.json', failure)
                    state['attempts'].append(failure)
                    feedback = [dict(candidate=read_json(folder / 'candidate.json') if (folder / 'candidate.json').exists() else None,
                                     failure=failure)]
                    write_json(state_path, state)
                except (RuntimeError, OSError) as exc:
                    state.update(status='model_pending_or_failed', candidate_version=number, reason=str(exc))
                    write_json(state_path, state)
                    return state
            state.update(status='validation_failed')
            write_json(state_path, state)
            return state
        finally:
            (work / '.build.lock').unlink()
