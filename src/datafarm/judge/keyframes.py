"""Expand a reviewer's keyframe case into a full judge-episode/1 on a recorded template.

A real state is ~8 KB and duration conditions need tens of steps, so a model cannot write
whole independent cases inside its output budget. The reviewer writes only what its case is
about: keyframes that set entity, robot and contact values at given control steps. The host
copies the first recorded state of a development episode, holds each value until the next
keyframe changes it, and fills the clock. The labels and the physical values stay the
reviewer's; the host only supplies the format, and the expanded case is then validated
like any recorded episode.
"""
from copy import deepcopy
import json
import math

from datafarm.ir.episode_state import ENTITY_KEYS, ROBOT_OPTIONAL, ROBOT_REQUIRED
from .protocol import check

MAX_STEPS = 1200
KEYFRAME_KEYS = {'control_step', 'entities', 'robot', 'contacts'}
CONTACT_KEYS = {'availability', 'coverage', 'rows'}
TERMINATION_KEYS = {'status', 'reason_code', 'trace_complete'}


def expand_case(text, template):
    """Return the full episode for a keyframes_json string, or raise JudgeError."""
    try:
        spec = json.loads(text)
    except ValueError as exc:
        check(False, 'Keyframe case is not JSON: ' + str(exc)[:200])
    check(isinstance(spec, dict) and set(spec) <= {'steps', 'keyframes', 'termination'}
          and {'steps', 'keyframes'} <= set(spec), 'Keyframe case needs steps and keyframes only')
    steps, frames = spec['steps'], spec['keyframes']
    check(type(steps) is int and 0 <= steps <= MAX_STEPS, f'Keyframe steps must be 0..{MAX_STEPS}')
    check(isinstance(frames, list) and frames, 'Keyframe list required')
    marks = [f.get('control_step') if isinstance(f, dict) else None for f in frames]
    check(all(type(m) is int and 0 <= m <= steps for m in marks) and marks == sorted(set(marks)),
          'Keyframe control_step values must be increasing within 0..steps')
    by_step = dict(zip(marks, frames))
    first = template['state_trace'][0]
    nodes = set(first['entities'])
    state, states = deepcopy(first), []
    for step in range(steps + 1):
        if step in by_step:
            state = apply_keyframe(state, by_step[step], nodes)
        current = deepcopy(state)
        current['control_step'] = step
        current['time_s'] = step * template['control_dt_s']
        current['contacts']['control_step'] = step
        states.append(current)
    action = template['actions'][0] if template['actions'] else None
    check(action is not None or steps == 0, 'Template episode has no action to repeat')
    actions = [dict(deepcopy(action), control_step=i) for i in range(steps)]
    termination = deepcopy(template['termination'])
    if 'termination' in spec:
        override = spec['termination']
        check(isinstance(override, dict) and set(override) <= TERMINATION_KEYS, 'Invalid termination override')
        termination.update(deepcopy(override))
    episode = {k: deepcopy(v) for k, v in template.items()
               if k not in ('state_trace', 'actions', 'contacts', 'events', 'termination',
                            'source_termination_event')}  # synthetic cases do not inherit a recorded seal
    episode.update(state_trace=states, actions=actions, contacts=[s['contacts'] for s in states],
                   events=[], termination=termination)
    return episode


def apply_keyframe(state, frame, nodes):
    check(set(frame) <= KEYFRAME_KEYS, 'Unknown keyframe fields')
    state = deepcopy(state)
    for node, patch in (frame.get('entities') or {}).items():
        check(node in nodes, 'Keyframe names an unknown scene node: ' + str(node))
        check(isinstance(patch, dict) and set(patch) <= set(ENTITY_KEYS), 'Unknown entity fields for ' + node)
        entity = state['entities'][node]
        old_p, old_q = entity['position_m'], entity['quaternion_xyzw']
        entity.update(deepcopy(patch))
        if 'links' not in patch and ('position_m' in patch or 'quaternion_xyzw' in patch):
            entity['links'] = {name: carry_link(link, old_p, old_q, entity['position_m'], entity['quaternion_xyzw'])
                               for name, link in entity['links'].items()}
    robot = frame.get('robot')
    if robot is not None:
        check(isinstance(robot, dict) and set(robot) <= set(ROBOT_REQUIRED) | set(ROBOT_OPTIONAL),
              'Unknown robot fields')
        state['robot'].update(deepcopy(robot))
    contacts = frame.get('contacts')
    if contacts is not None:
        check(isinstance(contacts, dict) and set(contacts) <= CONTACT_KEYS, 'Unknown contact fields')
        state['contacts'].update(deepcopy(contacts))
    return state


def carry_link(link, old_p, old_q, new_p, new_q):
    """Move a link rigidly with its entity root so link and root poses stay consistent."""
    try:
        delta = q_mul(new_q, q_conj(old_q))
        offset = [a - b for a, b in zip(link['position_m'], old_p)]
        moved = rotate(delta, offset)
        quat = q_mul(delta, link['quaternion_xyzw'])
        norm = math.sqrt(sum(c * c for c in quat))
        return dict(link, position_m=[a + b for a, b in zip(new_p, moved)],
                    quaternion_xyzw=[c / norm for c in quat])
    except (TypeError, ValueError, ZeroDivisionError, KeyError):
        check(False, 'Keyframe entity pose must be a finite position and quaternion')


def q_mul(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return [aw*bx + ax*bw + ay*bz - az*by, aw*by - ax*bz + ay*bw + az*bx,
            aw*bz + ax*by - ay*bx + az*bw, aw*bw - ax*bx - ay*by - az*bz]


def q_conj(q):
    return [-q[0], -q[1], -q[2], q[3]]


def rotate(q, v):
    return q_mul(q_mul(q, [v[0], v[1], v[2], 0.0]), q_conj(q))[:3]
