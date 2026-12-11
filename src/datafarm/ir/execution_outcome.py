"""Execution-outcome classification shared by the broker (expert) and the Judge glue.

Lives in ``ir`` so ``expert`` no longer imports ``judge`` just to classify a run:

* ``classify_result`` maps a ``judge-result/1`` verdict (holdout / final judgement);
* ``classify_execution`` maps the recorder summary (``episode-ref.json``) for
  development rollouts, which are executed but never judged: CaP iterates with its
  own self-check and the frozen Judge only scores the final submission.
"""

# Recorder ``termination.reason_code`` values attributable to the expert; such runs are counted.
EXPERT_EXECUTION_REASONS = frozenset({
    'JOINT_LIMIT', 'SPEED_LIMIT', 'TRACKING_ERROR', 'LOCAL_IK_NONCONVERGENCE', 'GRIPPER_NONCONVERGENCE',
    'WALL_TIME_LIMIT', 'INVALID_ARGUMENT', 'UNKNOWN_FRAME', 'BUDGET_EXHAUSTED', 'CALL_BUDGET',
    'CONTROL_BUDGET', 'EXPERT_EXCEPTION', 'EXPERT_WALL_BUDGET', 'EXPERT_PROTOCOL_ERROR',
    'EXPERT_AUDIT_REJECTED'})
EXECUTION_STATUSES = ('completed', 'failed', 'error', 'timeout', 'aborted')


def execution_reason(value):
    """Return the recorder reason from ``EXECUTION_<STATUS>:<REASON>``, else None."""
    code = value.get('reason_code') if isinstance(value, dict) else None
    if not isinstance(code, str) or not code.startswith('EXECUTION_') or ':' not in code:
        return None
    return code.split(':', 1)[1]


def classify_result(value):
    """Classify a generated ``judge-result/1``; never coerces null/string with bool()."""
    if not isinstance(value, dict) or value.get('schema_version') != 'judge-result/1':
        return 'judge_failure', None, 'Missing or invalid generated JudgeResult'
    outcome, success = value.get('outcome'), value.get('success')
    if outcome in ('success', 'failure') and type(success) is bool and success == (outcome == 'success'):
        predicates = value.get('predicate_results')
        if predicates is not None and (not isinstance(predicates, dict) or not predicates
                                       or any(type(v) is not bool for v in predicates.values())
                                       or all(predicates.values()) != success):
            return 'judge_failure', None, 'Judge predicates contradict success'
        return 'judged', success, str(value.get('reason_code', outcome))
    if outcome == 'aborted' and success is None:
        return 'aborted', None, str(value.get('reason_code', 'aborted'))
    if outcome == 'error' and success is None and execution_reason(value) in EXPERT_EXECUTION_REASONS:
        # An execution failure caused by the expert is a valid, counted expert failure.
        return 'expert_error', False, str(value['reason_code'])
    return 'judge_failure', None, str(value.get('reason_code', 'invalid or unavailable judge evidence'))


def classify_execution(summary):
    """Classify a development rollout from the recorder summary, without any Judge.

    ``executed`` is counted with ``success=None``: whether the task was achieved is
    decided by the author's own self-check, never by the frozen Judge.
    """
    if not isinstance(summary, dict):
        return 'sim_failure', None, 'missing or invalid recorder summary'
    status, reason = summary.get('execution_status'), summary.get('reason_code')
    if summary.get('episode_ref') is None:
        return 'sim_failure', None, 'no recorded Episode (initialization failed: %s)' % (reason or 'unknown')
    if status not in EXECUTION_STATUSES:
        return 'sim_failure', None, 'unknown execution status %r' % (status,)
    code = 'EXECUTION_%s:%s' % (status.upper(), reason or 'UNSPECIFIED')
    if status == 'completed':
        if summary.get('trace_complete') is not True:
            return 'sim_failure', None, code + ' with an incomplete trace'
        return 'executed', None, code
    if reason in EXPERT_EXECUTION_REASONS:
        return 'expert_error', False, code
    return 'sim_failure', None, code + ' (host-side; not counted)'


def classify_bound_classification(value, *, expected_sha256, expected_binding):
    """Explicit sidecar consumer; trust anchors come from the independent receipt.

    Never pass sidecar-provided hashes/bindings as the expected values. This path
    does not run the legacy reason whitelist or coerce raw success=null. It is
    intentionally not selected by classify_result or development self-checks.
    """
    from datafarm.kernel.io import is_sha256, sha256_json
    from datafarm.kernel.schema import validate_ref
    invalid = ('INVALID', None, 'invalid or unbound classification sidecar')
    try:
        if (not is_sha256(expected_sha256) or sha256_json(value) != expected_sha256
                or value.get('schema') != 'datafarm.judge-execution-classification/1'
                or value.get('source_binding') != expected_binding):
            return invalid
        refs = {'episode_ref':'episode-ir', 'contract_ref':'judge-episode-contract',
                'raw_result_ref':'judge-raw-result', 'runtime_ref':'sim.runtime-profile',
                'scene_ref':'ir.scene-graph', 'task_ref':'task-ir', 'expert_ref':'expert'}
        if set(expected_binding) != set(refs) | {'freeze_sha256','classifier_sha256','control_profile_sha256'}:
            return invalid
        for key, kind in refs.items():
            validate_ref(expected_binding[key], key)
            if expected_binding[key]['kind'] != kind:
                return invalid
        if any(not is_sha256(expected_binding[k]) for k in
               ('freeze_sha256','classifier_sha256','control_profile_sha256')):
            return invalid
        label = value.get('classification')
        task, capture = value.get('task_classification'), value.get('capture_classification')
        if (task not in ('PASS','FAIL','ERROR','INVALID')
                or capture not in ('PASS','FAIL','ERROR','INVALID','NOT_EVALUATED')
                or value.get('scope') not in ('state_action','image_state_action')
                or type(value.get('capture_verified')) is not bool):
            return invalid
        expected_label = capture if task == 'PASS' and capture != 'NOT_EVALUATED' else task
        if (label != expected_label or (value['scope'] == 'state_action') != (capture == 'NOT_EVALUATED')):
            return invalid
        witnesses = value.get('evidence')
        if not isinstance(witnesses, list) or not witnesses:
            return invalid
        for row in witnesses:
            validate_ref(row['reference'], 'evidence reference')
            if (not isinstance(row.get('location'), list)
                    or row['reference'] not in list(expected_binding.values()) + [value.get('image_review_ref')]):
                return invalid
        if (label not in ('PASS','FAIL','ERROR','INVALID') or not value.get('evidence')
                or not isinstance(value.get('reason_code'), str)
                or value.get('raw_result_sha256') != expected_binding['raw_result_ref']['sha256']):
            return invalid
        return label, (label == 'PASS' if label in ('PASS','FAIL') else None), value['reason_code']
    except (ValueError, TypeError, KeyError, AttributeError):
        return invalid
