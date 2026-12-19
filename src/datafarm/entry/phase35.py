"""Phase35 request/collection composition over the retained stage runner.

This entry owns routing, source invalidation and requirement-owner completeness,
not task policies, the simulator, a second tool framework or admission. Stage
arguments/outputs still use the existing e2e config. A successful stage execution
is not a qualified task or dataset; original Judge/Broker/quality gates remain.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path
import sys

from datafarm.entry import e2e
from datafarm.task.request_profile import validate_request

# Ordered software responsibilities, not a registry of task names or Experts.
ROUTES = {
    'request': ('datafarm.entry.request_cli', None),
    'scene': ('datafarm.entry.scene_author_cli', None),
    'task-plan': ('datafarm.entry.task_plan', None),
    'grounding': ('datafarm.entry.phase35_grounding', None),
    'judge': ('datafarm.entry.judge_cli', 'build'),
    'expert': ('datafarm.entry.phase35_actor', None),
    'holdout': ('datafarm.entry.expert_cli', 'eval-holdout'),
    'collect': ('datafarm.entry.scene_job', None),
    'evaluate': ('datafarm.entry.judge_cli', 'evaluate-recorded'),
    'quality': ('datafarm.entry.observation_quality_cli', None),
    'export': ('datafarm.entry.episode_export', None),
}
OWNERS = frozenset({'task', 'environment', 'quality', 'batch', 'host'})


def requirement_owners(request, assignments):
    """Check explicit compiler assignments; never guess semantics from keywords.

    All source IDs/text remain unchanged. Pending batch/quality/host evidence is
    not projected into a successful single-episode task predicate. The caller
    persists this in its existing run records, not a competing Task/Scene IR.
    """
    request = validate_request(request)
    requirements = [{'id': 'request.demand', 'text': request['demand']}]
    for key in ('goals', 'constraints', 'forbidden_shortcuts', 'variation'):
        requirements.extend(request.get(key, []))
    ids = {r['id'] for r in requirements}
    if not isinstance(assignments, dict) or set(assignments) != ids:
        raise ValueError('Every original requirement needs explicit responsibility; no dropped or new IDs')
    result = []
    for row in requirements:
        owners = assignments[row['id']]
        if (not isinstance(owners, list) or not owners or len(set(owners)) != len(owners)
                or any(o not in OWNERS for o in owners)):
            raise ValueError('Invalid requirement responsibility')
        result.append({**row, 'owners': list(owners), 'status': 'unverified'})
    return result


def routed_config(config, purpose):
    """Reuse e2e ordering/resume/locks with pinned current source and safe routes."""
    if purpose not in ('develop', 'collect'):
        raise ValueError('Explicit develop or collect purpose required')
    names = [s.id for s in config.stages]
    expected = list(ROUTES)
    if any(n not in ROUTES for n in names) or len(set(names)) != len(names):
        raise ValueError('Unknown or duplicate Phase35 stage')
    if names != sorted(names, key=expected.index):
        raise ValueError('Phase35 stage order differs from development/freeze/collection path')
    required = {'task-plan', 'grounding', 'judge', 'expert', 'holdout'} if purpose == 'develop' else {
        'collect', 'evaluate', 'quality', 'export'}
    if not required <= set(names):
        raise ValueError('Missing required Phase35 responsibilities: ' + ','.join(sorted(required-set(names))))
    if purpose == 'collect' and set(names) - {'collect', 'evaluate', 'quality', 'export'}:
        raise ValueError('Frozen collection cannot call task, Expert or Judge development')
    root = Path(__file__).resolve().parents[1]
    # All imported product code is bound, not just CLI scripts. This is deliberately
    # conservative; we do not silently reuse outputs after an untracked dependency edit.
    sources = tuple(str(p) for p in sorted(root.rglob('*.py')))
    stages = []
    for stage in config.stages:
        module, verb = ROUTES[stage.id]
        command = stage.command
        if (len(command) < 3 or command[0] != sys.executable or command[1:3] != ('-m', module)
                or (verb is not None and (len(command) < 4 or command[3] != verb))):
            raise ValueError('Stage must delegate the retained exact entry: ' + stage.id)
        if any(flag in command for flag in ('--force', '--fake', '--diagnose-execution')):
            raise ValueError('No fake/force/diagnostic substitution in the Phase35 route')
        if '--isolation' in command and command[command.index('--isolation')+1:][:1] == ('none',):
            raise ValueError('No unisolated Expert fallback')
        stages.append(replace(stage, inputs=tuple(dict.fromkeys((*stage.inputs, *sources))),
                              requires_approval=stage.requires_approval or stage.id in {
                                  'request', 'scene', 'task-plan', 'judge', 'expert'}))
    return replace(config, stages=tuple(stages))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    run = sub.add_parser('run')
    run.add_argument('--config', type=Path, required=True)
    run.add_argument('--work', type=Path, required=True)
    run.add_argument('--purpose', choices=('develop', 'collect'), required=True)
    run.add_argument('--request', type=Path)
    run.add_argument('--stop-after')
    run.add_argument('--dry-run', action='store_true')
    run.add_argument('--approve-model', action='store_true')
    args = parser.parse_args(argv)
    try:
        config = routed_config(e2e.load_config(args.config, work=args.work), args.purpose)
        return e2e.run(config, args.work, stop_after=args.stop_after, force=False,
                       retry_stage=None, approve_model=args.approve_model, sentence=None,
                       request_path=args.request, dry_run=args.dry_run)
    except (ValueError, OSError) as exc:
        parser.exit(2, f'{type(exc).__name__}: {exc}\n')


if __name__ == '__main__':
    raise SystemExit(main())
