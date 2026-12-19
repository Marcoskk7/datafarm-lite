"""Qualify a planned scene using the native MuJoCo packages selected by prepare."""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

from datafarm.adapters.sim import mujoco_runtime as native
from datafarm.adapters.sim.isaac_scene import added_contacts, penetration_summary
from datafarm.entry.mujoco_migration import load_migrated
from datafarm.entry.scene_files import robot_descriptor
from datafarm.ir import scene_graph
from datafarm.ir.scene_graph import NATIVE_MUJOCO_BACKEND
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import atomic_write_json, sha256_file
from datafarm.scene import layout, planning
from datafarm.simulation.tcp_control import ControlProfile


def runtime_profile(runtime, config, bundle, settle_steps):
    return {**runtime.manifest, 'physics_dt_s': runtime.model.opt.timestep, 'control_dt_s': runtime.dt_s,
            'asset_bundle': bundle, 'control_profile': ControlProfile.from_dict(config['control_profile']).to_dict(),
            'initial_joint_positions': config['initial_joint_positions'],
            'settle_steps': settle_steps, 'solver': config.get('solver', {})}


def load_checked_scene(path, store, layout_path, *, profile, nodes, records):
    report = json.loads(path.read_bytes())
    scene_ref, evidence_ref = report['scene_graph'], report['evidence']
    evidence = store.load(ArtifactRef.from_dict(evidence_ref))
    if (evidence['backend'] != NATIVE_MUJOCO_BACKEND['physics'] or evidence['ok'] is not True
            or evidence['spec_sha256'] != sha256_file(layout_path) or evidence['asset_bundle'] != profile['asset_bundle']):
        raise ValueError('assembly evidence did not pass or differs from the selected native layout and assets')
    graph = store.load(ArtifactRef.from_dict(scene_ref))
    scene_graph.validate(graph)
    if (graph['backend'] != NATIVE_MUJOCO_BACKEND or graph['asset_bundle'] != profile['asset_bundle']
            or graph['nodes'] != nodes or {row['asset_id']: row['record'] for row in graph['assets']} != records
            or not all(graph['checks'][key][field] for key, field in
                       (('settle', 'stable'), ('penetration', 'ok'), ('reachability', 'ok')))):
        raise ValueError('checked SceneGraph does not match the current native scene')
    profile_ref = graph['runtime_profile']
    if store.load(ArtifactRef.from_dict(profile_ref)) != {**profile, 'assembly_evidence': evidence_ref}:
        raise ValueError('native rollout settings differ from scene check; requalify the selected configuration')
    return scene_ref, profile_ref


def advance(runtime, steps):
    runtime.mj.mj_step(runtime.model, runtime.data, nstep=steps)
    runtime.mj.mj_forward(runtime.model, runtime.data)
    if runtime.data.warning.number.any() or not np.isfinite(runtime.data.qpos).all():
        raise ValueError('native simulation issued warnings or produced nonfinite state during scene check')


def settle_scene(runtime, seconds, tolerances):
    model = runtime.model
    steps = round(seconds / model.opt.timestep)
    start = runtime.snapshot(0, runtime.dt_s)
    advance(runtime, steps)
    end = runtime.snapshot(0, runtime.dt_s)
    initial = penetration_summary(start['contacts']['rows'], tolerances.penetration_tol)
    final = penetration_summary(end['contacts']['rows'], tolerances.penetration_tol)
    new_contacts = added_contacts(initial, final)
    penetration = {**final, 'pairs': dict(final['pairs']), 'initial': initial, 'ok': initial['ok'] and final['ok'],
                   'max_depth_m': max(initial['max_depth_m'], final['max_depth_m'])}
    # Preserve the deepest pair details for diagnostics even if it existed only at initialization.
    for key, pair in initial['pairs'].items():
        if pair['depth_m'] > penetration['pairs'].get(key, {}).get('depth_m', -math.inf):
            penetration['pairs'][key] = pair

    nodes, measured = {}, {}
    max_drift = max_speed = max_active = max_passive = 0.
    for node_id, after in end['entities'].items():
        before = start['entities'][node_id]
        drift = math.dist(before['position_m'], after['position_m'])
        speed = math.hypot(*after['linear_velocity_m_s'])
        max_drift, max_speed = max(max_drift, drift), max(max_speed, speed)
        held = node_id == runtime.robot_node
        node_contacts = {key: row for key, row in new_contacts.items() if node_id in (row['a'], row['b'])}
        joint_checks = []
        for old, new in zip(before['joints'], after['joints'], strict=True):
            name, position = new['name'], new['q']
            joint = runtime.joints[f'{node_id}/{name}']
            bounds = joint.range.tolist() if joint.limited[0] else [None, None]
            within = bounds[0] is None or bounds[0] - 1e-9 <= position <= bounds[1] + 1e-9
            change = abs(position - old['q'])
            row = dict(name=name, actuated=held, start=old['q'], measured=position,
                       drift_m=change, limits=bounds, within_limits=within)
            if held:
                max_active = max(max_active, change)
                row.update(tolerance_m=tolerances.joint_tol_active, ok=within and change <= tolerances.joint_tol_active)
            else:
                max_passive = max(max_passive, change)
                moved = change > tolerances.joint_tol_passive
                row.update(moved=moved, new_contacts=node_contacts, ok=within and (not moved or not node_contacts))
            joint_checks.append(row)
        if joint_checks:
            measured[node_id] = {row['name']: row['measured'] for row in joint_checks}
        nodes[node_id] = dict(start_m=before['position_m'], end_m=after['position_m'], drift_m=drift,
                              end_speed_mps=speed, joint_checks=joint_checks)
    stable = (max_drift <= tolerances.drift_tol and max_speed <= tolerances.speed_tol
              and all(row['ok'] for node in nodes.values() for row in node['joint_checks']))
    settle = dict(ran=True, steps=steps, seconds=seconds, physics_dt_s=model.opt.timestep,
                  max_drift_m=max_drift, max_end_speed_mps=max_speed, max_joint_drift=max_active,
                  max_passive_joint_drift=max_passive, stable=stable, nodes=nodes,
                  measured_joint_state=measured, new_contacts=new_contacts,
                  tolerances=dict(drift_m=tolerances.drift_tol, speed_mps=tolerances.speed_tol,
                                  joint_active=tolerances.joint_tol_active, joint_passive=tolerances.joint_tol_passive))
    return settle, penetration, end['contacts']['rows']


def placement_probes(runtime, spec, nodes, records, args):
    model, mj = runtime.model, runtime.mj
    state_kind = mj.mjtState.mjSTATE_INTEGRATION
    baseline = np.empty(mj.mj_stateSize(model, state_kind))
    mj.mj_getState(model, runtime.data, baseline, state_kind)
    by_id = {node['node_id']: node for node in nodes}
    probes = []
    try:
        for probe in spec.get('probes', []):
            node_id = next(node['node_id'] for node in nodes if node['asset_id'] == probe['asset_id'])
            root = runtime.roots[node_id]
            joint = int(model.body_jntadr[root.id])
            if joint < 0 or model.jnt_type[joint] != mj.mjtJoint.mjJNT_FREE:
                raise ValueError(f"{probe['name']}: placement probes require a free rigid body")
            target = layout.target_world(probe, by_id, records)
            data = runtime.data
            mj.mj_setState(model, data, baseline, state_kind)
            address, dof = int(model.jnt_qposadr[joint]), int(model.jnt_dofadr[joint])
            data.qpos[address:address + 3] = target
            data.qvel[dof:dof + 6] = 0
            data.qacc_warmstart[dof:dof + 6] = 0
            mj.mj_forward(model, data)
            advance(runtime, round(args.probe_s / model.opt.timestep))
            state = runtime.snapshot(0, runtime.dt_s)
            entity = state['entities'][node_id]
            rest = entity['position_m']
            speed = math.hypot(*entity['linear_velocity_m_s'])
            touching = sorted({str(row['b'] if row['a'] == node_id else row['a'])
                               for row in state['contacts']['rows']
                               if node_id in (row['a'], row['b']) and row['dist_m'] < .002})
            lower, upper = probe['expect_rest_z_min_m'], probe['expect_rest_z_max_m']
            probes.append(dict(name=probe['name'], node=node_id, released_at_m=target.tolist(), rest_m=rest,
                               end_speed_mps=speed, touching=touching, expected_rest_z_m=[lower, upper],
                               support_node=probe['node'],
                               ok=lower <= rest[2] <= upper and speed <= args.speed_tol and probe['node'] in touching))
    finally:
        mj.mj_setState(model, runtime.data, baseline, state_kind)
        mj.mj_forward(model, runtime.data)
    return probes


def validate_current_plan(work, spec, records, descriptor, planned, *, spec_sha256):
    """Compare geometry and authenticate additive preparation provenance separately.

    Legacy plans have no preparation digest; modern plans must match the current
    prepared bytes. Never ignore any other extra field or a changed geometry.
    """
    expected = planning.run_plan(spec, records, descriptor, spec_sha256=spec_sha256)
    if "prepared_sha256" in planned:
        expected["prepared_sha256"] = sha256_file(Path(work) / "prepared.json")
    if expected != planned:
        raise ValueError('native check requires a current plan for these asset records; rerun plan')


def check(args, spec, store, prepared, records, planned):
    if spec["robot"].get("joint_state"):
        raise ValueError("mujoco_native does not support non-empty robot.joint_state; use native config initial_joint_positions")
    work = Path(args.work)
    (work / 'check.json').unlink(missing_ok=True)
    if args.mujoco_config is None:
        raise ValueError('native check requires --mujoco-config with robot, control and initial joint profiles')
    if set(args.launcher) - {'--headless'}:
        raise ValueError('native check uses CPU MuJoCo; Isaac launcher flags are unsupported')
    for key in ('settle_s', 'probe_s', 'drift_tol', 'speed_tol', 'joint_tol_active', 'joint_tol_passive', 'penetration_tol'):
        value = getattr(args, key)
        if not math.isfinite(value) or (value <= 0 if key in ('settle_s', 'probe_s') else value < 0):
            raise ValueError(f'invalid native check setting: {key}')
    config = json.loads(args.mujoco_config.read_bytes())
    clock = native.runtime_clock(config.get('runtime_physics'))
    if args.solver_substeps not in (None, clock['substeps']):
        raise ValueError('native solver substeps must match the configured runtime clock')
    settle_steps = round(args.settle_s / clock['control_dt_s'])
    if not 1 <= settle_steps <= 1200 or not math.isclose(args.settle_s, settle_steps * clock['control_dt_s'], abs_tol=1e-9):
        raise ValueError('native settle duration must span 1 to 1200 complete control periods')
    if round(args.probe_s / clock['physics_dt_s']) < 1:
        raise ValueError('native placement probes require at least one physics step')
    robot = spec['robot']
    prepared_robot = prepared['assets'][robot['asset_id']]
    descriptor, _ = robot_descriptor(Path(prepared_robot['package']), prepared_robot['package_asset'])
    spec_sha256 = sha256_file(args.spec)
    validate_current_plan(work, spec, records, descriptor, planned, spec_sha256=spec_sha256)
    packages, bundle = load_migrated(work, store, prepared)
    nodes = planned['nodes']
    robot_node = dict(node_id=robot['node_id'], asset_id=robot['asset_id'], semantic_tag='robot',
                      pose=planned['robot_base_pose'])
    preliminary = {'nodes': [robot_node, *nodes]}
    model = native.build_scene(preliminary, packages, solver=config.get('solver'),
                               runtime_physics=config.get('runtime_physics'))
    runtime = native.NativeScene(model, preliminary, descriptor, config['robot_profile'],
                                 ControlProfile.from_dict(config['control_profile']),
                                 runtime_physics=config.get('runtime_physics'))
    runtime.reset(config['initial_joint_positions'], 0)
    settle, penetration, contacts = settle_scene(runtime, args.settle_s, args)
    probes = placement_probes(runtime, spec, nodes, records, args)
    forbidden = {frozenset((a, b)) for group in spec['collision_groups'].values()
                 for a in group['entities'] for b in group['forbidden_with']}
    violations = [row for row in contacts if row['dist_m'] <= 0 and frozenset((row['a'], row['b'])) in forbidden]
    probes_ok = all(probe['ok'] for probe in probes)
    ok = bool(planned['ok'] and settle['stable'] and penetration['ok'] and probes_ok and not violations)
    evidence = dict(backend=NATIVE_MUJOCO_BACKEND['physics'], spec_sha256=spec_sha256,
                    plan_sha256=sha256_file(work / 'plan.json'), asset_bundle=bundle,
                    initial_joint_state={node['node_id']: node['joint_state'] for node in nodes if 'joint_state' in node},
                    settle=settle, penetration=penetration, probes=probes, probes_ok=probes_ok,
                    forbidden_contacts=violations, footprint_ok=planned['footprint']['ok'], ok=ok)
    evidence_ref = store.put_json('scene.check-evidence', evidence).to_dict()
    profile = {**runtime_profile(runtime, config, bundle, settle_steps), 'assembly_evidence': evidence_ref}
    profile_ref = store.put_json('sim.runtime-profile', profile).to_dict()
    ledger_ref = store.put_json('ir.physics-ledger', layout.physics_ledger(records, preliminary['nodes'])).to_dict()
    record_refs = {asset: item['record'] for asset, item in prepared['assets'].items()}
    graph = layout.build_scene_graph(
        spec=spec, nodes=nodes, records=records, record_refs=record_refs, descriptor=descriptor,
        asset_bundle=bundle, ledger=ledger_ref, runtime_profile=profile_ref, reach=planned['reachability'],
        settle={key: settle[key] for key in ('ran', 'steps', 'max_drift_m', 'stable')},
        penetration={key: penetration[key] for key in ('ran', 'max_depth_m', 'ok')}, backend=NATIVE_MUJOCO_BACKEND)
    graph_ref = store.put_json('ir.scene-graph', graph).to_dict()
    atomic_write_json(work / 'scene-graph.json', graph)
    atomic_write_json(work / 'check.json', {'scene_graph': graph_ref, 'evidence': evidence_ref, **evidence})
    print(json.dumps(dict(ok=ok, reachability_ok=planned['reachability']['ok'], probes_ok=probes_ok,
                          max_drift_m=settle['max_drift_m'], max_penetration_m=penetration['max_depth_m'],
                          forbidden_contacts=len(violations), scene_graph=graph_ref['sha256']), indent=1))
    return int(not ok)
