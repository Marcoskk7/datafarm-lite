"""Small source-located measurements, not task predicates or a success DSL.

Contact absence requires complete coverage. A detachment fact is an adjacent
contact-to-no-contact transition, not proof of grasp, intentional release,
transport history, support, or within-cycle ordering. No commanded aperture is
used. Geometry functions remain in geometry_relations and use full vertices.
"""
import math


def contact_fact(state, node_id, body_names):
    """Contact between a named scene node and explicit opposing body names."""
    if (not isinstance(node_id, str) or not node_id or not isinstance(body_names, (list, tuple))
            or not body_names or any(not isinstance(b, str) or not b for b in body_names)):
        raise ValueError('Explicit scene node and nonempty opposing body names required')
    contacts = state.get('contacts', {})
    rows = contacts.get('rows')
    fact = dict(contact=None, availability=contacts.get('availability', 'unknown'),
                coverage=contacts.get('coverage', 'unknown'), control_step=state.get('control_step'),
                time_s=state.get('time_s'), source=['contacts'], matching_rows=[],
                reason='contact evidence unavailable')
    if contacts.get('availability') != 'available' or not isinstance(rows, list):
        return fact
    for i, row in enumerate(rows):
        distance = row.get('dist_m')
        if type(distance) not in (int, float) or not math.isfinite(distance):
            return dict(fact, reason='invalid contact distance')
        if ((row.get('a') == node_id and row.get('body_b') in body_names)
                or (row.get('b') == node_id and row.get('body_a') in body_names)) and distance <= 0:
            fact['matching_rows'].append(i)
    if fact['matching_rows']:
        fact.update(contact=True, reason='observed matching contact')
    elif contacts.get('coverage') == 'complete':
        fact.update(contact=False, reason='complete snapshot contains no matching contact')
    else:
        fact['reason'] = 'incomplete coverage cannot establish absence'
    return fact


def detachment_fact(previous, current, node_id, body_names):
    """Date only a NEW adjacent detachment; persistent absence is False.

    Same-step snapshots cannot establish substep order. Unknown endpoints stay
    unknown, even if the current state is detached or an old opening exists.
    """
    before = contact_fact(previous, node_id, body_names)
    after = contact_fact(current, node_id, body_names)
    fact = dict(detached_transition=None, before=before, after=after,
                interval_steps=[before['control_step'], after['control_step']],
                interval_time_s=[before['time_s'], after['time_s']],
                source=['state_trace', 'contacts'], within_cycle_order=None,
                reason='adjacent ordered snapshots required')
    a, b = before['control_step'], after['control_step']
    ta, tb = before['time_s'], after['time_s']
    if (type(a) is not int or type(b) is not int or b != a + 1
            or type(ta) not in (int, float) or type(tb) not in (int, float)
            or not math.isfinite(ta) or not math.isfinite(tb) or tb <= ta):
        return fact
    if before['contact'] is None or after['contact'] is None:
        return dict(fact, reason='unknown contact endpoint')
    return dict(fact, detached_transition=before['contact'] and not after['contact'],
                reason='snapshot contact-to-absence transition only')


def _pose(entity):
    if not isinstance(entity, dict) or entity.get('availability') != 'available':
        return None
    p, q = entity.get('position_m'), entity.get('quaternion_xyzw')
    if (not isinstance(p, list) or len(p) != 3 or not isinstance(q, list) or len(q) != 4
            or any(type(x) not in (int, float) or not math.isfinite(x) for x in p + q)
            or abs(sum(x*x for x in q)-1) > 1e-8):
        return None
    return p, q


def relative_pose_fact(state, node_id, reference_id):
    """Origin displacement in reference axes and shortest relative rotation.

    Origins are NOT centres of mass, lower faces, complete footprints or support.
    q and -q represent the same rotation. No geometry is guessed from node pose.
    """
    fact = dict(position_in_reference_m=None, rotation_angle_rad=None,
                source=[['entities', node_id, 'position_m'], ['entities', node_id, 'quaternion_xyzw'],
                        ['entities', reference_id, 'position_m'], ['entities', reference_id, 'quaternion_xyzw']],
                frame_id=reference_id, control_step=state.get('control_step'),
                time_s=state.get('time_s'), semantics='recorded origins, not geometric centres or support',
                reason='world-frame available poses required')
    if state.get('frame_id') != 'world' or state.get('units') != {'length':'m', 'angle':'rad', 'time':'s'}:
        return fact
    entities = state.get('entities', {})
    target, reference = _pose(entities.get(node_id)), _pose(entities.get(reference_id))
    if target is None or reference is None:
        return fact
    p, q = target
    rp, rq = reference
    x, y, z, w = rq
    rotation = [[1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
                [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
                [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)]]
    delta = [a-b for a,b in zip(p,rp)]
    return dict(fact, position_in_reference_m=[sum(rotation[j][i]*delta[j] for j in range(3)) for i in range(3)],
                rotation_angle_rad=2*math.acos(min(1, abs(sum(a*b for a,b in zip(q,rq))))),
                reason='measured pose relation')


def window_fact(states, node_id, control_dt_s):
    """Threshold-free sampled window; unknown channels do not erase other facts."""
    fact = dict(duration_s=None, maximum_origin_drift_m=None, maximum_rotation_drift_rad=None,
                maximum_linear_speed_m_s=None, maximum_angular_speed_rad_s=None,
                interval_steps=None, source=[], unknown=[],
                semantics='sampled origin window only; not stability or between-sample continuity')
    if not isinstance(states, list) or not states:
        return dict(fact, unknown=['window unavailable'])
    a, b = states[0].get('control_step'), states[-1].get('control_step')
    fact['interval_steps'] = [a,b]
    valid_dt = type(control_dt_s) in (int,float) and math.isfinite(control_dt_s) and control_dt_s > 0
    if valid_dt and all(type(s.get('control_step')) is int and
            s['control_step'] == a+i and type(s.get('time_s')) in (int,float) and
            math.isfinite(s['time_s']) and abs(s['time_s']-s['control_step']*control_dt_s) <= 1e-10
            for i,s in enumerate(states)):
        fact['duration_s'] = (b-a)*control_dt_s
    else:
        fact['unknown'].append('adjacent control clock unavailable')
    entities = [s.get('entities', {}).get(node_id) for s in states]
    poses = [_pose(e) if s.get('frame_id') == 'world' and
             s.get('units') == {'length':'m','angle':'rad','time':'s'} else None
             for s,e in zip(states,entities)]
    if all(p is not None for p in poses):
        p0,q0 = poses[0]
        fact['maximum_origin_drift_m'] = max(math.dist(p,p0) for p,q in poses)
        fact['maximum_rotation_drift_rad'] = max(2*math.acos(min(1,abs(sum(x*y for x,y in zip(q,q0))))) for p,q in poses)
    else:
        fact['unknown'].append('world poses unavailable')
    for field, metric in [('linear_velocity_m_s','maximum_linear_speed_m_s'),
                          ('angular_velocity_rad_s','maximum_angular_speed_rad_s')]:
        vectors = [e.get(field) if isinstance(e,dict) and e.get('availability') == 'available' else None for e in entities]
        if all(isinstance(v,list) and len(v)==3 and all(type(x) in (int,float) and math.isfinite(x) for x in v)
               for v in vectors) and all(p is not None for p in poses):
            fact[metric] = max(math.sqrt(sum(x*x for x in v)) for v in vectors)
        else:
            fact['unknown'].append(field+' unavailable')
    fact['source'] = [['state_trace',s['control_step'],'entities',node_id] for s in states]
    return fact


def boundary_fact(state, node_id, vertices_local_m, source):
    """Transform complete supplied local vertices; caller must retain source seal."""
    from .keyframes import rotate
    from .geometry_relations import halfspace_relation
    fact = dict(vertices_world_m=None, source=source,
                pose_source=['entities',node_id], control_step=state.get('control_step'),
                time_s=state.get('time_s'), reason='source boundary/world pose unavailable')
    pose = _pose(state.get('entities',{}).get(node_id))
    if vertices_local_m is None or pose is None or state.get('frame_id') != 'world' or \
            state.get('units') != {'length':'m','angle':'rad','time':'s'}:
        return fact
    halfspace_relation(vertices_local_m,[{'normal':[0,0,1],'offset_m':0}])
    p,q = pose
    return dict(fact, vertices_world_m=[[x+y for x,y in zip(p,rotate(q,v))] for v in vertices_local_m],
                reason='supplied complete boundary transformed; no force/support conclusion')
