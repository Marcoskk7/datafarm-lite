#!/usr/bin/env python3
"""Run a local native MuJoCo feasibility probe with a trusted Python expert."""
import argparse
import json
import math
from pathlib import Path
import sys
import time
import traceback

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))

from datafarm.adapters.sim import mujoco_runtime as native  # noqa: E402
from datafarm.entry.episode_export import export_episode  # noqa: E402
from datafarm.entry.mujoco_migration import read_package  # noqa: E402
from datafarm.entry.scene_files import load_prepared, robot_descriptor  # noqa: E402
from datafarm.entry.scene_rollout import SceneActions  # noqa: E402
from datafarm.expert.episode import EpisodeRecorder, episode_identity  # noqa: E402
from datafarm.ir.scene_graph import NATIVE_MUJOCO_BACKEND  # noqa: E402
from datafarm.kernel.artifacts import ArtifactRef  # noqa: E402
from datafarm.kernel.io import atomic_write_json, sha256_file, utc_now  # noqa: E402
from datafarm.scene import layout  # noqa: E402
from datafarm.simulation.tcp_control import ControlFault, ControlProfile  # noqa: E402
from datafarm.task.request_profile import validate_task_payload  # noqa: E402


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


class TrustedProbeActions(SceneActions):
    def observe_with_budget(self):
        return {'state': self.observe(), 'remaining_wall_s': max(0., self.deadline - time.monotonic())}


def run(args):
    import mujoco

    if mujoco.__version__ != NATIVE_MUJOCO_BACKEND['version']:
        raise ValueError('native feasibility runtime is pinned to MuJoCo 3.12.0')
    store, prepared, records = load_prepared(args.work)
    spec, config = read(args.layout), read(args.config)
    if prepared['spec_sha256'] != sha256_file(args.layout):
        raise ValueError('layout differs from scene preparation')
    robot = spec['robot']
    robot_entry = prepared['assets'][robot['asset_id']]
    descriptor, _ = robot_descriptor(Path(robot_entry['package']), robot_entry['package_asset'])
    assets = read(args.work / 'mujoco' / 'migration.json')['assets']
    packages, package_refs = {}, {}
    for asset_id, entry in prepared['assets'].items():
        result = assets[asset_id]
        if result['status'] != 'ready_for_probes':
            raise ValueError(f'{asset_id}: {result.get("reason", "migration blocked")}')
        package = args.work / 'mujoco' / result['package']
        manifest = read_package(package)
        if manifest['identity']['record'] != entry['record'] or manifest['identity']['mujoco'] != mujoco.__version__:
            raise ValueError(f'{asset_id}: migrated package has incompatible provenance')
        packages[asset_id] = package.resolve()
        package_refs[asset_id] = store.put_json('sim.mujoco-asset-manifest', manifest).to_dict()

    task_ref = read(args.task_ref)['task_ref']
    task_doc = store.load(ArtifactRef.from_dict(task_ref))
    task = validate_task_payload(task_doc['payload'])
    if task['scene_id'] != spec['scene_id']:
        raise ValueError('task and native scene layouts differ')
    request_ref, = task_doc['predecessors']
    request = store.load(ArtifactRef.from_dict(request_ref))
    store.load_bytes(ArtifactRef.from_dict(request['original_request_ref']))
    args.output.mkdir(parents=True)
    profile = ControlProfile.from_dict(config['control_profile'])
    nodes = layout.resolve_nodes(spec, records)
    robot_node = dict(node_id=robot['node_id'], asset_id=robot['asset_id'], semantic_tag='robot',
                      pose=layout.robot_base_pose(spec, nodes, records))
    preliminary = {'nodes': [robot_node, *nodes]}
    solver = config.get('solver', {})
    model = native.build_scene(preliminary, packages, solver=solver)
    runtime = native.NativeScene(model, preliminary, descriptor, config['robot_profile'], profile)
    start = runtime.snapshot(0, native.DT)
    settle_steps = config['settle_steps']
    if type(settle_steps) is not int or not 1 <= settle_steps <= 1200:
        raise ValueError('settle_steps must be between 1 and 1200')
    runtime.reset(config['initial_joint_positions'], settle_steps)
    initial = runtime.snapshot(0, native.DT)
    drift = max(math.dist(state['position_m'], start['entities'][node]['position_m'])
                for node, state in initial['entities'].items())
    depth = max([0., *(-row['dist_m'] for row in initial['contacts']['rows'])])
    settle = dict(ran=True, steps=settle_steps, max_drift_m=drift, stable=drift <= .005)
    penetration = dict(ran=True, max_depth_m=depth, ok=depth <= .003)
    atomic_write_json(args.output / 'qualification.json', dict(settle=settle, penetration=penetration,
                      contacts=initial['contacts']['rows']))
    if not (settle['stable'] and penetration['ok']):
        raise ValueError(f'native initial scene failed qualification: drift={drift:.6f}, penetration={depth:.6f}')

    bundle = store.put_json('sim.mujoco-asset-bundle', {'assets': package_refs}).to_dict()
    runtime_ref = store.put_json('sim.runtime-profile', {**runtime.manifest, 'physics_dt_s': native.DT,
                                 'initial_joint_positions': config['initial_joint_positions'],
                                 'settle_steps': settle_steps, 'asset_bundle': bundle, 'solver': solver}).to_dict()
    ledger = store.put_json('ir.physics-ledger', layout.physics_ledger(records, preliminary['nodes'])).to_dict()
    record_refs = {asset: item['record'] for asset, item in prepared['assets'].items()}
    graph = layout.build_scene_graph(spec=spec, nodes=nodes, records=records, record_refs=record_refs,
                                     descriptor=descriptor, asset_bundle=bundle, ledger=ledger, runtime_profile=runtime_ref,
                                     reach=dict(checked=False, ok=False, notes='native runtime probe'),
                                     settle=settle, penetration=penetration, backend=NATIVE_MUJOCO_BACKEND)
    scene_ref = store.put_json('ir.scene-graph', graph).to_dict()
    expert = args.trusted_expert.read_bytes()
    expert_ref = store.put_bytes('expert', expert, media_type='text/x-python').to_dict()
    setup = dict(episode_id=episode_identity(task['task_id'], task['task_revision'], args.attempt),
                 task_id=task['task_id'], task_revision=task['task_revision'], attempt_id=args.attempt,
                 task_ref=task_ref, request_ref=request_ref, original_request_ref=request['original_request_ref'],
                 scene_ref=scene_ref, runtime_ref=runtime_ref, expert_ref=expert_ref, asset_refs=list(record_refs.values()),
                 node_ids=list(runtime.nodes), control_dt_s=native.DT, control_profile=profile.to_dict(),
                 source_sha256={'native_entry': sha256_file(Path(__file__)), 'native_runtime': sha256_file(Path(native.__file__))})
    recorder = EpisodeRecorder(setup, max_steps=profile.max_total_control_steps, max_bytes=config['max_bytes'])
    recorder.initial(initial)
    runtime.recorder = recorder
    actions = TrustedProbeActions(runtime, runtime, runtime)
    actions.deadline = time.monotonic() + config['expert_wall_s']
    runtime.set_deadline(actions.deadline)
    scope = {'__name__': 'trusted_native_expert'}
    status, reason = 'completed', 'EXPERT_RETURNED'
    try:
        exec(compile(expert, str(args.trusted_expert), 'exec'), scope)
        scope['run'](actions)
        failed = next((r for r in actions.results if r['status'] not in ('completed', 'blocked')), None)
        if failed is not None:
            status = failed['status'] if failed['status'] in ('error', 'aborted', 'timeout') else 'failed'
            reason = failed['reason_code']
    except ControlFault as error:
        status, reason = 'failed', error.code
    except Exception:
        traceback.print_exc()
        status, reason = 'error', 'EXPERT_EXCEPTION'
    if not runtime.healthy:
        status, reason = 'error', 'HOST_REQUALIFICATION_REQUIRED'
    payload = recorder.finish(status, reason)
    episode_ref = store.put_document(recorder.document(payload, created_at=utc_now())).to_dict()
    atomic_write_json(args.output / 'episode-ref.json', {'episode_ref': episode_ref, **payload['termination']})
    atomic_write_json(args.output / 'primitive.json', actions.results)
    atomic_write_json(args.output / 'primitive-trace.json', actions.trace(payload['state_trace']))
    atomic_write_json(args.output / 'hdf5.json', export_episode(store, episode_ref, args.output / 'episode.h5'))
    print(f'{status} {reason}; {len(payload["actions"])} steps; {episode_ref["sha256"]}')
    return int(status != 'completed')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('work', 'layout', 'task-ref', 'config', 'output', 'trusted-expert'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--attempt', required=True)
    return run(parser.parse_args())


if __name__ == '__main__':
    raise SystemExit(main())
