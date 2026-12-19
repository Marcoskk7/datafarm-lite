"""Bounded native grounding facts; not an Expert, Judge, or success certificate.

The caller owns the fresh host factory, static scene check and engineering
limits. Reuse the existing scene settle/penetration and native motion service.
No collision, solver, actuator, or task thresholds are changed here.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import math
from pathlib import Path

import numpy as np

from datafarm.adapters.sim import isaac_ik, mujoco_runtime
from datafarm.adapters.sim.isaac_scene import penetration_summary
from datafarm.entry import mujoco_scene_check
from datafarm.entry import scene_rollout
from datafarm.entry.scene_rollout import SceneActions
from datafarm.simulation import robot_binding, robot_semantics, tcp_control
from datafarm.simulation.robot_binding import digest
from datafarm.simulation.tcp_control import pose_error


def _arrays_digest(model, prefixes, *, exclude=()):
    h = hashlib.sha256()
    for name in sorted(model._all_fields):
        if not name.startswith(prefixes) or name in exclude:
            continue
        value = getattr(model, name)
        if isinstance(value, np.ndarray):
            h.update(name.encode())
            h.update(str((value.dtype.str, value.shape)).encode())
            h.update(value.tobytes())
    return h.hexdigest()


def _options(model):
    # Include all effective options, not only the user's requested overrides.
    return {name: (value.tolist() if isinstance(value, np.ndarray) else value)
            for name in model.opt._float_fields + model.opt._floatarray_fields + model.opt._int_fields
            for value in [getattr(model.opt, name)]}


def fingerprint(runtime, initial, settings):
    """Bind compiled physics, drive/controller, clock, reset and check code bytes.

    Visual identity is separate: camera-only changes do not invalidate physical
    measurements. This is a cache key, never an admission artifact.
    """
    model = runtime.model
    physical = _arrays_digest(model, ('body_', 'jnt_', 'dof_', 'geom_', 'mesh_',
                                      'hfield_', 'eq_', 'exclude_', 'pair_', 'qpos',
                                      'tendon_', 'wrap_', 'flex_', 'plugin_'),
                              exclude=('geom_rgba', 'geom_matid'))
    names = {kind: [getattr(model, kind)(i).name for i in range(getattr(model, count))]
             for kind, count in (('body', 'nbody'), ('joint', 'njnt'), ('geom', 'ngeom'),
                                 ('actuator', 'nu'))}
    code = {module.__name__: hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()
            for module in (mujoco_runtime, mujoco_scene_check, scene_rollout, isaac_ik, robot_binding, robot_semantics, tcp_control)}
    code[__name__] = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    from datafarm.adapters.sim import isaac_scene
    code[isaac_scene.__name__] = hashlib.sha256(Path(isaac_scene.__file__).read_bytes()).hexdigest()
    state = {name: getattr(runtime.data, name).tolist()
             for name in ('qpos', 'qvel', 'act', 'ctrl', 'qacc_warmstart', 'mocap_pos', 'mocap_quat', 'eq_active')}
    components = dict(
        model=digest(dict(arrays=physical, names=names, options=_options(model),
                          dimensions=[model.nq, model.nv, model.nu, model.nbody, model.ngeom, model.neq])),
        controller=digest(dict(profile=runtime.profile.to_dict(),
                               binding=runtime.binding,
                               actuators=_arrays_digest(model, ('actuator_',)))),
        clock=digest(dict(physics_dt_s=float(model.opt.timestep), control_dt_s=runtime.dt_s,
                          substeps=runtime.substeps, configured=runtime.runtime_physics)),
        scene=digest({key: runtime.graph.get(key) for key in ('nodes', 'robot', 'collision_groups')}),
        backend=runtime.mj.__version__, checks=digest(code), settings=digest(settings),
        reset=digest(dict(initial=initial, state=state)))
    visual = digest(dict(cameras=runtime.graph.get('cameras'),
                         compiled=_arrays_digest(model, ('cam_', 'light_', 'mat_', 'tex_', 'geom_rgba', 'geom_matid'))))
    return dict(key=digest(components), components=components, visual=visual, implementations=code)


def model_facts(runtime):
    model, mj = runtime.model, runtime.mj
    collision = []
    for i in range(model.ngeom):
        collision.append(dict(name=model.geom(i).name, body=model.body(int(model.geom_bodyid[i])).name,
                              contype=int(model.geom_contype[i]), conaffinity=int(model.geom_conaffinity[i]),
                              enabled=bool(model.geom_contype[i] or model.geom_conaffinity[i]),
                              friction=model.geom_friction[i].tolist(), condim=int(model.geom_condim[i])))
    opts = _options(model)
    opts.update(integrator=mj.mjtIntegrator(model.opt.integrator).name,
                cone=mj.mjtCone(model.opt.cone).name, solver=mj.mjtSolver(model.opt.solver).name)
    return dict(label='measured', source='compiled_model', backend=mj.__version__, solver=opts,
                clock=dict(physics_dt_s=float(model.opt.timestep), control_dt_s=runtime.dt_s,
                           actual_substeps_per_cycle=runtime.substeps), collision_geoms=collision,
                base_mount=dict(label='measured', root_pose=runtime.body_pose(runtime.roots[runtime.robot_node]),
                                welded_to_world=int(model.body_weldid[runtime.roots[runtime.robot_node].id]) == 0,
                                support_relation_status='unknown',
                                reason='fixed base is not proof of physical mounting/support'),
                robot_collision_enabled=any(row['enabled'] and row['body'].startswith(runtime.robot_prefix)
                                            for row in collision),
                contact_dynamics_enabled=not bool(model.opt.disableflags & int(mj.mjtDisableBit.mjDSBL_CONTACT)),
                excluded_body_pairs=model.exclude_signature.tolist(),
                joints=[dict(name=runtime.model.joint(i).name, type=int(model.jnt_type[i]),
                             limited=bool(model.jnt_limited[i]), limits=model.jnt_range[i].tolist())
                        for i in range(model.njnt)],
                inertials=[dict(name=model.body(i).name, mass_kg=float(model.body_mass[i]),
                                inertia_kg_m2=model.body_inertia[i].tolist()) for i in range(1, model.nbody)],
                collision_checked_motion=False, hardware_limits_status='unknown',
                limits_source='compiled simulation model; not hardware calibration')


def collision_aperture(runtime):
    # Independently project enabled compiled finger collision boxes/meshes.
    # Unsupported shapes stay unknown; do not substitute URDF width semantics.
    from itertools import product
    gripper = runtime.binding['semantics']['gripper']
    if gripper is None or not gripper.get('width_observation'):
        return dict(status='unknown', reason='no two-finger geometry binding')
    coefficients = gripper['width_observation']['joint_coefficients']
    if len(coefficients) != 2:
        return dict(status='unknown', reason='requires two opposing finger joints')
    joints = list(coefficients)
    first = runtime.joints[runtime.robot_prefix + joints[0]].id
    axis = -np.sign(coefficients[joints[0]]) * runtime.data.xaxis[first]
    intervals = []
    for name in joints:
        joint = runtime.joints[runtime.robot_prefix + name].id
        body = int(runtime.model.jnt_bodyid[joint])
        points = []
        for i in range(runtime.model.ngeom):
            model, data, mj = runtime.model, runtime.data, runtime.mj
            if model.geom_bodyid[i] != body or not (model.geom_contype[i] or model.geom_conaffinity[i]):
                continue
            kind = model.geom_type[i]
            if kind == mj.mjtGeom.mjGEOM_BOX:
                vertices = np.asarray(list(product(*[(-v, v) for v in model.geom_size[i]])))
            elif kind == mj.mjtGeom.mjGEOM_MESH:
                mesh = int(model.geom_dataid[i])
                start, count = int(model.mesh_vertadr[mesh]), int(model.mesh_vertnum[mesh])
                vertices = model.mesh_vert[start:start+count]
            else:
                return dict(status='unknown', reason='unsupported compiled finger collision geometry')
            world = vertices @ data.geom_xmat[i].reshape(3, 3).T + data.geom_xpos[i]
            points.extend(world @ axis)
        if not points:
            return dict(status='unknown', reason='finger collision geometry is disabled or absent')
        intervals.append([float(min(points)), float(max(points))])
    gap = intervals[1][0] - intervals[0][1]
    return dict(status='measured', label='measured', source='compiled_enabled_collision_envelopes',
                gap_m=gap, projected_finger_intervals_m=intervals,
                semantic_width_m=runtime.observe()['gripper']['width_m'],
                limitation='envelope gap only; does not prove grasp or hardware calibration')


def _health(runtime):
    return bool(runtime.healthy and not runtime.step_outcome_unknown
                and not runtime.data.warning.number.any()
                and all(np.isfinite(getattr(runtime.data, key)).all() for key in ('qpos', 'qvel', 'ctrl')))


def _support_facts(runtime, pairs, tolerance):
    """Actual supporting contact forces, not proximity or a static layout claim."""
    mj, model, data = runtime.mj, runtime.model, runtime.data
    rows = []
    for node, support in pairs:
        forces, contacts = [], []
        for contact_id, contact in enumerate(data.contact[:data.ncon]):
            bodies = [model.body(int(model.geom_bodyid[g])).name for g in contact.geom]
            owners = [body.split('/', 1)[0] if '/' in body else None for body in bodies]
            if set(owners) != {node, support} or node == support:
                continue
            force = np.zeros(6)
            mj.mj_contactForce(model, data, contact_id, force)
            # Contact frame normal points geom0 -> geom1; positive force acts on geom1.
            world = np.asarray(contact.frame).reshape(3, 3).T @ force[:3]
            on_node = world if owners[1] == node else -world
            forces.append(float(on_node[2]))
            contacts.append(dict(dist_m=float(contact.dist), force_on_node_N=on_node.tolist()))
        upward = sum(forces)
        rows.append(dict(node=node, support=support, label='measured', contacts=contacts,
                         upward_contact_force_N=upward,
                         observed=any(c['dist_m'] <= tolerance for c in contacts) and upward > 0))
    return rows


def preflight(factory, initial, *, static_check, tolerances, settle_s, hold_steps,
              support_pairs=(), tcp_delta_m=None, exercise_gripper=False, cache=None):
    """Consume one fresh host; always reset/check anomalies even on a cache hit.

    Only successful measured reusable checks enter the caller-owned cache. An
    operation-specific grasp/lift/release and camera result remain UNKNOWN.
    The input host must be disposable: diagnostics consume its control budget.
    """
    if (not math.isfinite(settle_s) or settle_s <= 0 or type(hold_steps) is not int
            or not 1 <= hold_steps <= 1200 or type(exercise_gripper) is not bool):
        raise ValueError('preflight requires bounded positive settle/hold settings')
    required = ('drift_tol', 'speed_tol', 'joint_tol_active', 'joint_tol_passive', 'penetration_tol')
    limits = {key: getattr(tolerances, key) for key in required}
    if any(isinstance(v, bool) or not math.isfinite(v) or v < 0 for v in limits.values()):
        raise ValueError('preflight tolerances must be finite and nonnegative')
    if tcp_delta_m is not None and (len(tcp_delta_m) != 3 or not all(math.isfinite(v) for v in tcp_delta_m)):
        raise ValueError('tcp_delta_m requires three finite values')
    runtime = factory()
    periods = settle_s / runtime.dt_s
    if not 1 <= round(periods) <= 1200 or not math.isclose(periods, round(periods), abs_tol=1e-9):
        raise ValueError('settle_s must span 1 to 1200 complete control cycles')
    runtime.reset(initial, 0)
    reset = dict(label='measured', source='fresh_native_reset', time_s=float(runtime.data.time),
                 control_step=runtime.control_step, step_attempts=runtime.step_attempts,
                 service_calls=runtime.service.calls, service_steps=runtime.service.total_steps,
                 healthy=_health(runtime), observation=runtime.observe())
    reset['ok'] = (reset['healthy'] and reset['time_s'] == 0 and reset['control_step'] == 0
                   and reset['step_attempts'] == 0 and reset['service_calls'] == 0 and reset['service_steps'] == 0
                   and np.allclose(runtime.data.qvel, 0, atol=1e-12)
                   and all(math.isclose(runtime.read_joint(runtime.robot_prefix+n)[0], q, abs_tol=1e-12)
                           for n, q in initial.items()))
    settings = dict(limits=limits, settle_s=settle_s, hold_steps=hold_steps, support_pairs=list(support_pairs),
                    tcp_delta_m=tcp_delta_m, exercise_gripper=exercise_gripper, static_check=static_check)
    identity = fingerprint(runtime, initial, settings)
    start = runtime.snapshot(0, runtime.dt_s)
    overlap = penetration_summary(start['contacts']['rows'], tolerances.penetration_tol)
    reset['initial_overlap'] = overlap
    reset['ok'] = reset['ok'] and overlap['ok']
    cached = cache.get(identity['key']) if cache is not None else None
    if reset['ok'] and cached is not None:
        if (cached.get('identity') == identity['components'] and cached.get('reusable_ok') is True
                and cached.get('report_sha256') == digest(cached.get('report'))
                and cached['report'].get('reusable_checks_ok') is True):
            return dict(deepcopy(cached['report']), reset=reset, identity=identity,
                        cache=dict(hit=True, fresh_reset_checked=True))
    facts = model_facts(runtime)
    before = runtime.observe()
    begin_time, begin_step = float(runtime.data.time), runtime.control_step
    for _ in range(hold_steps):
        runtime.step(runtime.begin(runtime.drives), {})
    after = runtime.observe()
    dp, dr = pose_error(before['tcp'], after['tcp'])
    actual_period = (float(runtime.data.time) - begin_time) / hold_steps
    clock_ok = math.isclose(actual_period, runtime.dt_s, rel_tol=1e-9, abs_tol=1e-12)
    hold = dict(label='measured', start_physics_time_s=begin_time,
                end_physics_time_s=float(runtime.data.time), steps=runtime.control_step-begin_step, actual_cycle_dt_s=actual_period,
                tcp_drift_m=dp, tcp_rotation_rad=dr, observation=after,
                ok=_health(runtime) and clock_ok and dp <= runtime.profile.position_tolerance_m
                   and dr <= runtime.profile.orientation_tolerance_rad,
                limits_source='existing_control_profile')
    settle_start = float(runtime.data.time)
    settle, penetration, _ = mujoco_scene_check.settle_scene(runtime, settle_s, tolerances)
    settle['actual_time_window_s'] = [settle_start, float(runtime.data.time)]
    supports = _support_facts(runtime, support_pairs, tolerances.penetration_tol)
    motion = dict(status='unknown', reason='no public motion probe requested')
    if tcp_delta_m is not None:
        target = deepcopy(runtime.observe()['tcp'])
        target['position_m'] = [p+d for p, d in zip(target['position_m'], tcp_delta_m, strict=True)]
        result = SceneActions(runtime, runtime, runtime).move_tcp(dict(target_pose=target, mode='position'))
        measured = runtime.observe()['tcp']
        error, _ = pose_error(measured, target)
        motion = dict(label='measured', target=target, result=result, measured=measured, error_m=error,
                      ok=result['reason_code'] == 'TARGET_REACHED' and error <= runtime.profile.position_tolerance_m)
    gripper = dict(status='not_applicable' if runtime.binding['semantics']['gripper'] is None else 'unknown',
                   reason='no gripper model binding' if runtime.binding['semantics']['gripper'] is None
                   else 'opening/closing response not exercised', observation=runtime.observe().get('gripper'), collision_aperture=collision_aperture(runtime))
    if exercise_gripper and runtime.binding['semantics']['gripper'] is not None:
        responses = []
        for command in (1, 0):
            result = SceneActions(runtime, runtime, runtime).move_gripper(command)
            observation = runtime.observe()['gripper']
            responses.append(dict(command=command, result=result, observation=observation,
                                  collision_aperture=collision_aperture(runtime)))
            if result['reason_code'] != 'SETTLED':
                break
        gripper.update(label='measured', status='measured', reason='bounded open/close response exercised', responses=responses,
                       ok=len(responses) == 2 and all(row['result']['reason_code'] == 'SETTLED'
                           and row['observation']['within_defined_range']
                           and row['collision_aperture']['status'] == 'measured' for row in responses),
                       limitation='model collision-envelope net aperture, not physical hardware calibration or grasp')
    checks = [reset['ok'], static_check.get('ok') is True, hold['ok'], settle['stable'], penetration['ok'],
              facts['robot_collision_enabled'], facts['contact_dynamics_enabled'], all(row['observed'] for row in supports), _health(runtime)]
    if tcp_delta_m is not None:
        checks.append(motion['ok'])
    if exercise_gripper and runtime.binding['semantics']['gripper'] is not None:
        checks.append(gripper['ok'])
    final_identity = fingerprint(runtime, initial, settings)
    # State evolves, but model/controller/clock/check identities must not change during a probe.
    changed = [key for key in identity['components'] if key != 'reset'
               and identity['components'][key] != final_identity['components'][key]]
    checks.append(not changed)
    report = dict(identity=identity, reusable_scope='requested robot/asset/scene/control probes only; not task or visual', cache=dict(hit=False, fresh_reset_checked=True), reset=reset,
                  layers=dict(robot_asset=facts, scene=dict(static=deepcopy(static_check), settle=settle,
                    penetration=penetration, support=supports), control=dict(hold=hold, ik_motion=motion, gripper=gripper),
                    task=dict(status='unknown', reason='grasp/lift/hold/release requires current task-specific experiment'),
                    visual=dict(status='unknown', reason='no camera/render probe')),
                  changed_during_probe=changed, reusable_checks_ok=all(checks), physical_task_success='unknown',
                  software_pass='not_evaluated', failure_owner='grounding' if not all(checks) else None)
    if cache is not None and all(checks):
        cache[identity['key']] = dict(identity=identity['components'], reusable_ok=True, report=deepcopy(report), report_sha256=digest(report))
    return report
