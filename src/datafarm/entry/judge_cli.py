"""Judge 正式入口：生成、验证、冻结与执行任务 Judge，并为 adapter/1 写入新版本。

用法：``python -m datafarm.entry.judge_cli {build,verify,evaluate,attach} ...``。
本入口是组合根：把 adapters 层的 Codex ``structured_call`` 注入 Judge 作者/审查者角色。
provider-config 可通过环境变量名显式绑定 FYP；私人凭证不写入任务或命令行。
"""
from __future__ import annotations

import argparse
import importlib
import json
from pathlib import Path

from datafarm.adapters.agent_harness.codex import structured
from datafarm.cap.io import write_json
from datafarm.judge.compiler import JudgeCompiler, evaluate_bundle, verify_bundle
from datafarm.judge.integration import attach_adapter
from datafarm.judge.protocol import build_input, file_sha, strict_json_loads
from datafarm.judge.provider import JudgeCodexProvider
from datafarm.entry.codex_gateway import bind_gateway
from datafarm.kernel.io import sha256_json
from datafarm.kernel.measurement_transport import read_policy, transport_scope
from datafarm.kernel.measurement_geometry_codec import read_binary_geometry_policy, binary_geometry_scope


def read_json(path):
    return strict_json_loads(Path(path).read_bytes())


def build_provider(config, *, gateway=None) -> JudgeCodexProvider:
    """绑定 Codex 结构化调用；传输源码摘要进入构建身份。"""
    config, gateway = bind_gateway(config, gateway)
    gateway_identity = getattr(gateway, 'fingerprint', None)
    if gateway is not None and gateway_identity is None:
        gateway_identity = sha256_json({'base': gateway.base,
            'class': type(gateway).__module__ + '.' + type(gateway).__qualname__})
    transport = sha256_json({'structured': file_sha(Path(structured.__file__)),
                            'gateway': gateway_identity})
    return JudgeCodexProvider(config, structured.structured_call,
                              transport_fingerprint=transport, gateway=gateway)


def configured_provider(config, factory=None):
    # Operator-selected existing transport; no implicit fallback.
    if factory is None:
        return build_provider(config)
    if factory != 'datafarm.entry.research_provider:build_judge_provider':
        raise ValueError('Unsupported Judge provider factory')
    module, name = factory.split(':', 1)
    return getattr(importlib.import_module(module), name)(config)


def compose_inputs(args):
    # Explicit current originals only; no task-name inference or prior-run discovery.
    originals = {k: read_json(getattr(args, k)) for k in ('task', 'scene', 'observations', 'cases')}
    owners = read_json(args.requirement_owners) if args.requirement_owners else None
    fields = ('store', 'initial_state', 'runtime_config')
    supplied = [getattr(args, key) is not None for key in fields]
    if any(supplied) and (not all(supplied) or owners is None):
        raise ValueError('Public assembly requires store, initial-state, runtime-config and requirement-owners together')
    if all(supplied):
        if getattr(args, 'runtime_scene', None):
            raise ValueError('Do not combine derived public assembly with a separate runtime-scene')
        from datafarm.kernel.store import ArtifactStore
        from datafarm.judge.input_assembly import assemble_public_input
        paths = {k: getattr(args, k) for k in originals}
        paths.update(initial_state=args.initial_state, runtime_config=args.runtime_config,
                     requirement_owners=args.requirement_owners)
        return assemble_public_input(**originals, requirement_owners=owners,
            initial_state=read_json(args.initial_state), store=ArtifactStore(args.store),
            runtime_config=read_json(args.runtime_config), public_paths=paths)
    inputs = build_input(*[originals[k] for k in ('task', 'scene', 'observations', 'cases')],
                         **({'requirement_owners': owners} if owners is not None else {}))
    deps = {'input-' + k: getattr(args, k) for k in originals}
    if args.requirement_owners:
        deps['input-requirement-owners'] = args.requirement_owners
    return {'inputs': inputs, 'runtime_scene': None, 'dependencies': deps}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog='python -m datafarm.entry.judge_cli', description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    build = subs.add_parser('build')
    for flag in ('task', 'scene', 'observations', 'cases', 'provider-config', 'work'):
        build.add_argument('--' + flag, type=Path, required=True)
    build.add_argument('--provider-factory', choices=['datafarm.entry.research_provider:build_judge_provider'],
                       help='Explicit existing Responses transport; default remains Codex')
    build.add_argument('--responses-host-trust', type=Path,
                       help='Explicit independently reviewed host trust; absent means fixture-only')
    build.add_argument('--runtime-scene', type=Path, help='Explicit checked-graph-bound verifier runtime policy')
    build.add_argument('--case-scene-root', type=Path, help='Explicit root for source-bound case scenes')
    build.add_argument('--dependencies', type=Path, help='Host mapping of dependency names to local files')
    build.add_argument('--reviewer-original', action='append', default=[],
                       choices=('task','scene','observations','cases','requirement_owners'),
                       help='Repeat for each public JSON original to include in the Reviewer request')
    build.add_argument('--reviewer-max-bytes', type=int, help='Total complete original byte budget')
    build.add_argument('--max-candidates', type=int, default=3)
    assemble = subs.add_parser('assemble', help='Validate and source-bind public inputs without a model call')
    for flag in ('task', 'scene', 'observations', 'cases', 'store', 'initial-state',
                 'runtime-config', 'requirement-owners', 'output'):
        assemble.add_argument('--' + flag, type=Path, required=True)
    for flag in ('store', 'initial-state', 'runtime-config', 'requirement-owners'):
        build.add_argument('--' + flag, type=Path)
    for command in ('evaluate', 'verify', 'attach'):
        child = subs.add_parser(command)
        child.add_argument('--bundle', type=Path, required=True)
        child.add_argument('--freeze-sha256', required=True)
        if command == 'evaluate':
            child.add_argument('--episode', type=Path, required=True)
            child.add_argument('--host-scene', type=Path, help='Host measurements; frozen constants immutable')
            child.add_argument('--output', type=Path, required=True)
        if command == 'attach':
            child.add_argument('--adapter', type=Path, required=True)
            child.add_argument('--episode-relative', required=True)
            child.add_argument('--output', type=Path, required=True)
            child.add_argument('--public-task-output', type=Path, required=True)
    for command in ('bind-episode-contract', 'evaluate-recorded'):
        child = subs.add_parser(command)
        child.add_argument('--store', type=Path, required=True)
        child.add_argument('--bundle', type=Path, required=True)
        child.add_argument('--freeze-sha256', required=True)
        child.add_argument('--output', type=Path, required=True)
        if command == 'bind-episode-contract':
            child.add_argument('--task-ref', type=Path, required=True)
            child.add_argument('--scene-ref', type=Path, required=True)
        else:
            child.add_argument('--episode-ref', type=Path, required=True)
            child.add_argument('--contract-ref', type=Path, required=True)
            child.add_argument('--diagnose-execution', action='store_true',
                               help='Evaluate predicates diagnostically; preserve recorded execution failure/non-admission')
            child.add_argument('--classify-execution', action='store_true',
                               help='Append a source-bound execution classification reference; preserve raw JudgeResult')
    for child in (build, assemble, *[subs.choices[name] for name in
                           ('evaluate', 'verify', 'attach', 'bind-episode-contract', 'evaluate-recorded')]):
        child.add_argument('--binary-geometry-policy', type=Path,
                           help='Explicit host-owned binary-geometry-policy/1; never read from Episode')
        child.add_argument('--measurement-transport-policy', type=Path,
                           help='Explicit per-invocation measurement transport policy /1')
    args = parser.parse_args(argv)
    try:
        with transport_scope(read_policy(args.measurement_transport_policy)
                             if args.measurement_transport_policy else None), binary_geometry_scope(
                                 read_binary_geometry_policy(args.binary_geometry_policy)
                                 if args.binary_geometry_policy else None):
            if args.command in ('bind-episode-contract', 'evaluate-recorded'):
                from datafarm.kernel.store import ArtifactStore
                from datafarm.judge.contract_binding import bind_contract, evaluate_episode
                store = ArtifactStore(args.store)
                if args.output.exists():
                    raise ValueError('Use a new output path; prior receipts are immutable')
                if args.command == 'bind-episode-contract':
                    ref = bind_contract(store, read_json(args.task_ref), read_json(args.scene_ref), args.bundle, args.freeze_sha256)
                    write_json(args.output, ref.to_dict())
                else:
                    episode_ref = read_json(args.episode_ref)
                    if isinstance(episode_ref, dict) and 'episode_ref' in episode_ref:
                        episode_ref = episode_ref['episode_ref']
                    if episode_ref is None:
                        raise ValueError('initialization failed; no valid Episode')
                    options = {'classification': True} if args.classify_execution else {}
                    if args.diagnose_execution:
                        options['diagnose_execution'] = True
                    receipt, ref = evaluate_episode(store, episode_ref, read_json(args.contract_ref),
                                                    args.bundle, args.freeze_sha256, **options)
                    output = {**receipt['result'], 'receipt_ref':ref.to_dict(), 'episode_ref':episode_ref}
                    if args.classify_execution:
                        # Never flatten the sidecar schema/labels into judge-result/1.
                        # A missing sidecar is an integration failure, not success.
                        from datafarm.kernel.schema import validate_ref
                        classification_ref = receipt['classification_ref']
                        validate_ref(classification_ref, 'classification_ref')
                        if classification_ref['kind'] != 'judge-execution-classification':
                            raise ValueError('Execution classification reference kind differs')
                        output['classification_ref'] = classification_ref
                    write_json(args.output, output)
                return 0
            if args.command == 'assemble':
                if args.output.exists():
                    raise ValueError('Use a new assembly directory; original receipts are immutable')
                composition = compose_inputs(args)
                # Create only after every original/geometry/ownership binding validates.
                args.output.mkdir(parents=True, exist_ok=False)
                for key, value in composition.items():
                    if key == 'dependencies':
                        value = {k: str(p) for k, p in value.items()}
                    write_json(args.output / (key.replace('_', '-') + '.json'), value)
                print(json.dumps({'status': 'assembled', 'output': str(args.output),
                    'model_called': False, 'judge_frozen': False, 'collection_authorized': False}))
                return 0
            if args.command == 'build':
                composition = compose_inputs(args)
                inputs, deps = composition['inputs'], composition['dependencies']
                inline_options = {}
                if args.reviewer_original or args.reviewer_max_bytes is not None:
                    ids = [k if k in deps else 'input-' + k.replace('_','-') for k in args.reviewer_original]
                    if not ids or not set(ids) <= deps.keys() or not args.reviewer_max_bytes:
                        raise ValueError('Select available public originals and a positive byte limit')
                    inline_options = dict(reviewer_public_ids=ids, reviewer_max_bytes=args.reviewer_max_bytes)
                if args.dependencies:
                    extra = read_json(args.dependencies)
                    if not isinstance(extra, dict) or set(extra) & set(deps):
                        raise ValueError('Extra dependencies must not replace public originals')
                    deps.update(extra)
                if args.runtime_scene:
                    deps['input-runtime-scene'] = args.runtime_scene
                trust = read_json(args.responses_host_trust) if args.responses_host_trust else None
                if trust is not None:
                    if args.provider_factory != 'datafarm.entry.research_provider:build_judge_provider':
                        raise ValueError('Responses host trust requires the explicit Responses factory')
                    from datafarm.judge.manifest import trusted_responses_execution
                    trusted_responses_execution({}, trust)  # validate host policy before a paid call
                provider = configured_provider(read_json(args.provider_config), args.provider_factory)
                result = JudgeCompiler(provider, max_candidates=args.max_candidates, trusted_responses=trust).build(inputs, args.work, deps, **inline_options, scene_root=args.case_scene_root, runtime_scene=composition['runtime_scene'] if composition['runtime_scene'] is not None else read_json(args.runtime_scene) if args.runtime_scene else None)
                print(json.dumps(result, ensure_ascii=False, indent=2))
                return 0 if result['status'] == 'frozen' else 2
            if args.command == 'evaluate':
                result = evaluate_bundle(args.bundle, read_json(args.episode), args.freeze_sha256,
                                         host_scene=read_json(args.host_scene) if args.host_scene else None)
                write_json(args.output, result)
                # error/aborted 也要持久化结构化结果，由 harness 区分计数，不能转换成 false。
                return 0
            contract = verify_bundle(args.bundle, args.freeze_sha256)
            if args.command == 'attach':
                if args.output.exists() or args.public_task_output.exists():
                    raise ValueError('Use new adapter/public task paths; existing task versions are immutable')
                raw = attach_adapter(read_json(args.adapter), args.bundle, args.freeze_sha256, args.episode_relative)
                write_json(args.output, raw)
                write_json(args.public_task_output, contract['public_task'])
            else:
                print(json.dumps({'status': 'verified', 'task_id': contract['task_id'], 'freeze_id': contract['freeze_id']}))
            return 0
    except (ValueError, RuntimeError, OSError, KeyError, TypeError) as exc:
        parser.exit(2, f'{type(exc).__name__}: {exc}\n')


if __name__ == '__main__':
    raise SystemExit(main())