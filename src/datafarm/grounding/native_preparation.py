"""Callable R02 preparation for the trusted entry, never a task-success Judge.

The entry supplies its source-checked disposable host factory and task-specific
public probes. No model state/parameters or thresholds are patched. Static PASS
cannot substitute for requested dynamic responses. Visual checks are separate.
"""
from copy import deepcopy
import hashlib
import math
from pathlib import Path


from datafarm.entry.scene_rollout import SceneActions
from datafarm.grounding.mujoco_preflight import (
    collision_aperture, fingerprint, preflight,
)
from datafarm.simulation.effector_channels import EffectorActions


PHASES = ('open', 'close', 'micro_motion', 'grasp', 'lift', 'hold', 'release')


def validate_probes(probes):
    if not isinstance(probes, list) or not 1 <= len(probes) <= 16:
        raise ValueError('one bounded public probe list required')
    for p in probes:
        if not isinstance(p, dict) or set(p) != {'phase', 'api', 'request'} or p['phase'] not in PHASES:
            raise ValueError('invalid public preparation probe')
        if p['api'] == 'move_gripper':
            r = p['request']
            if (not isinstance(r, dict) or set(r) != {'width_m'} or type(r['width_m']) not in (int, float)
                    or not math.isfinite(r['width_m']) or r['width_m'] <= 0):
                raise ValueError('preparation requires a legal nonzero explicit width, not empty zero closure')
        elif p['api'] == 'move_tcp_delta':
            r = p['request']
            if (not isinstance(r, list) or len(r) != 3 or any(type(v) not in (int, float)
                    or not math.isfinite(v) for v in r)):
                raise ValueError('TCP delta requires three finite metric values')
        else:
            raise ValueError('unsupported public preparation API')


def public_facts(host):
    actions = SceneActions(host, host, host)
    state = actions.observe()
    return dict(capabilities=actions.capabilities(),
                effectors=EffectorActions(host.binding, actions).capabilities(),
                geometry=dict(frame_id='world', position_unit='m', rotation='quaternion_xyzw',
                              tcp=state['robot'].get('tcp'), collision_aperture=collision_aperture(host)),
                clock=dict(physics_dt_s=float(host.model.opt.timestep), control_dt_s=host.dt_s,
                           substeps=host.substeps, physics_time_s=float(host.data.time),
                           snapshot_time_s=state['time_s'], snapshot_time_source='control_step * control_dt_s'),
                joint_limits=[dict(name=j['name'], type=j['type'], unit='m' if j['type']=='prismatic' else 'rad',
                                   position_limits=j['limits']['position'],
                                   model_velocity_limit=j['limits']['velocity'],
                                   effective_position_limits=host.binding['effective_position_limits'][j['name']],
                                   source_sha256=host.binding['descriptor']['source_sha256'],
                                   limit_source='robot_descriptor; compiled ranges in preflight robot_asset')
                              for j in host.binding['descriptor']['joints'] if j['type'] != 'fixed'],
                fields=dict(joint_state='measured_model_joints', entity_pose='compiled_model_world_pose',
                            contacts=deepcopy(state['contacts']),
                            contact_position='unavailable_in_formal_snapshot',
                            contact_force='unavailable_in_formal_snapshot',
                            contact_normal='unavailable_in_formal_snapshot',
                            physical_hardware_calibration='unknown', visual='unknown'))


def prepare_native(factory, initial, *, static_check, tolerances, settle_s, hold_steps,
                   probes, required_phases=PHASES, support_pairs=(), object_node=None,
                   cache=None, sample_sink=None):
    """I0 callable: source-checked factory -> real SceneActions -> pre-Expert gate.

    Reusable preflight checks are dependency-cached; task operations are always
    fresh. The sink receives cycle-end raw states/commands for retention outside
    the repository. No winning trajectory is part of the public facts.
    """
    validate_probes(probes)
    if not set(required_phases).issubset(PHASES):
        raise ValueError('unknown required preparation phase')
    host = factory()
    base = preflight(lambda: host, initial, static_check=static_check, tolerances=tolerances,
                     settle_s=settle_s, hold_steps=hold_steps, support_pairs=support_pairs, cache=cache)
    identity = fingerprint(host, initial, dict(probes=probes, object_node=object_node,
                                             required_phases=list(required_phases)))
    identity['preparation_code_sha256'] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    actions = SceneActions(host, host, host)
    rows, samples = [], []
    error = None
    old_hook = host.on_state_call

    def capture(state, event):
        row = dict(state=deepcopy(state), event=deepcopy(event), physics_time_s=float(host.data.time),
                   qpos=host.data.qpos.tolist(), qvel=host.data.qvel.tolist(), ctrl=host.data.ctrl.tolist(),
                   aperture=collision_aperture(host), warnings=host.data.warning.number.tolist())
        samples.append(row)
        if sample_sink is not None:
            sample_sink(deepcopy(row))
        if old_hook is not None:
            old_hook(state, event)

    before_model = identity['components']
    host.on_state_call = capture
    try:
        if base['reusable_checks_ok']:
            for p in probes:
                before = actions.observe()
                start = float(host.data.time)
                request = deepcopy(p['request'])
                if p['api'] == 'move_tcp_delta':
                    target = deepcopy(before['robot']['tcp'])
                    target['position_m'] = [v+d for v, d in zip(target['position_m'], request, strict=True)]
                    request = dict(target_pose=target, mode='position')
                    result = actions.move_tcp(request)
                    expected = 'TARGET_REACHED'
                else:
                    result = actions.move_gripper(request)
                    expected = 'SETTLED'
                after = actions.observe() if host.healthy and not host.step_outcome_unknown else None
                contact = after['contacts'] if after is not None else {}
                contact_rows = contact.get('rows') or []
                grasp_bodies = {c['body_a'] if c['a'] == host.robot_node else c['body_b']
                    for c in contact_rows if {c['a'], c['b']} == {host.robot_node, object_node}}
                contact_stop = (p['phase'] == 'grasp' and result['reason_code'] == 'GRIPPER_BLOCKED'
                    and after is not None and not host.step_outcome_unknown
                    and contact.get('availability') == 'available' and contact.get('coverage') == 'complete'
                    and len(grasp_bodies) >= 2 and after['robot'].get('gripper', {}).get('width_m', 0) > 0)
                rows.append(dict(phase=p['phase'], api=p['api'], request=request, result=result,
                                 before=before, after=after, start_physics_s=start,
                                 end_physics_s=float(host.data.time), ok=result['reason_code'] == expected or contact_stop,
                                 contact_stop_only=contact_stop))
                if not rows[-1]['ok']:
                    error = dict(phase=p['phase'], reason_code=result['reason_code'])
                    break
    except Exception as exc:
        error = dict(reason_code=getattr(exc, 'code', type(exc).__name__), message=str(exc))
    finally:
        host.on_state_call = old_hook
    after_identity = fingerprint(host, initial, dict(probes=probes, object_node=object_node,
                                                   required_phases=list(required_phases)))
    changed = [k for k in before_model if k != 'reset' and before_model[k] != after_identity['components'][k]]
    completed = {r['phase'] for r in rows if r['ok']}
    missing = sorted(set(required_phases)-completed)
    # Contacts alone never establish stable grasp. Require actual object-follow
    # and release evidence; missing object/fields remains unknown, never zero.
    manipulation = dict(status='unknown', reason='object-follow/contact/release evidence incomplete')
    selected = {r['phase']: r for r in rows}
    if object_node is not None and all(p in selected and selected[p]['after'] is not None
                                       for p in ('grasp', 'lift', 'hold', 'release')):
        def obj(phase, side='after'):
            return selected[phase][side]['entities'].get(object_node)
        grasp, lift, hold, release = [obj(p) for p in ('grasp', 'lift', 'hold', 'release')]
        contact = selected['grasp']['after']['contacts']
        if all(v and v.get('availability') == 'available' for v in (grasp, lift, hold, release)) and contact.get('availability') == 'available' and contact.get('coverage') == 'complete':
            touches = [r for r in contact['rows'] if {r['a'], r['b']} == {host.robot_node, object_node}]
            touched = len({r['body_a'] if r['a'] == host.robot_node else r['body_b'] for r in touches}) >= 2
            rise = lift['position_m'][2]-grasp['position_m'][2]
            hold_samples = [s['state']['entities'].get(object_node) for s in samples
                            if selected['hold']['result']['start_step'] < s['state']['control_step']
                            <= selected['hold']['result']['end_step']]
            hold_observed = bool(hold_samples) and all(v and v.get('availability') == 'available' for v in hold_samples)
            drift = max((math.dist(lift['position_m'], v['position_m']) for v in hold_samples if v), default=math.inf)
            follow_samples = [s['state'] for s in samples
                              if selected['lift']['result']['start_step'] < s['state']['control_step']
                              <= selected['hold']['result']['end_step']]
            follow_observed = bool(follow_samples) and all(
                v['entities'].get(object_node, {}).get('availability') == 'available' for v in follow_samples)
            follow_error = max((abs((v['robot']['tcp']['position_m'][2]
                - selected['grasp']['after']['robot']['tcp']['position_m'][2])
                - (v['entities'][object_node]['position_m'][2]-grasp['position_m'][2]))
                for v in follow_samples if v['entities'].get(object_node, {}).get('availability') == 'available'),
                default=math.inf)
            release_contacts = selected['release']['after']['contacts']
            released = (release_contacts.get('availability') == 'available' and release_contacts.get('coverage') == 'complete' and not any(
                {r['a'], r['b']} == {host.robot_node, object_node} for r in release_contacts['rows']))
            tcp_rise = selected['lift']['after']['robot']['tcp']['position_m'][2]-selected['grasp']['after']['robot']['tcp']['position_m'][2]
            ok = (touched and rise > 0 and abs(tcp_rise-rise) <= tolerances.drift_tol
                  and follow_observed and follow_error <= tolerances.drift_tol
                  and hold_observed and drift <= tolerances.drift_tol and released)
            manipulation = dict(status='measured', ok=ok, contact_observed=touched,
                                object_rise_m=rise, tcp_rise_m=tcp_rise, hold_drift_m=drift if math.isfinite(drift) else None, hold_cycle_samples=len(hold_samples),
                                released_contact=released, follow_cycle_samples=len(follow_samples),
                                max_follow_error_m=follow_error if math.isfinite(follow_error) else None, limits_source='caller scene drift tolerance',
                                task_success='not_evaluated')
    manipulation_required = bool(set(required_phases) & {'grasp', 'lift', 'hold', 'release'})
    ready = (base['reusable_checks_ok'] and not error and not missing and not changed
             and (not manipulation_required or manipulation.get('ok') is True))
    status = 'VERIFIED' if ready else 'FAILED' if error or not base['reusable_checks_ok'] or changed or manipulation.get('ok') is False else 'BLOCKED'
    return dict(status=status, ready_for_expert=ready, failure_owner=None if ready else 'grounding',
                preflight=base, dependency_identity=identity, changed_during_probe=changed,
                public=public_facts(host) if host.healthy and not host.step_outcome_unknown else None,
                probes=rows, primitive_calls=deepcopy(actions._calls), samples=samples,
                missing_phases=missing, manipulation=manipulation, error=error,
                task_success='not_evaluated', visual_status='unknown',
                reusable_scope='robot/scene checks only; task probes run fresh',
                actual_physics_time_s=float(host.data.time))
