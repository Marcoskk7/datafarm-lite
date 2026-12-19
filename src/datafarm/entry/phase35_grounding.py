# Source-checked native preparation; no task policy or collection bypass.
from pathlib import Path
from types import SimpleNamespace
import argparse
import importlib
import json
import math
import time
from datafarm.adapters.sim import mujoco_runtime as native
from datafarm.entry.scene_files import load_prepared, verify_prepared_files, robot_descriptor
from datafarm.entry.mujoco_migration import load_migrated
from datafarm.entry.mujoco_scene_check import load_checked_scene, runtime_profile
from datafarm.grounding.native_preparation import prepare_native, PHASES
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import read_json, sha256_file
from datafarm.kernel.identifiers import write_once_json
from datafarm.simulation.tcp_control import ControlProfile


def checked_factory(work, layout_path, check_path, native_config):
    store, prepared, records = load_prepared(Path(work))
    verify_prepared_files(prepared)
    settings, checked, spec = read_json(native_config), read_json(check_path), read_json(layout_path)
    packages, bundle = load_migrated(Path(work), store, prepared)
    graph = store.load(ArtifactRef.from_dict(checked['scene_graph']))
    entry = prepared['assets'][spec['robot']['asset_id']]
    descriptor, _ = robot_descriptor(Path(entry['package']), entry['package_asset'])
    profile = ControlProfile.from_dict(settings['control_profile'])
    def factory():
        model = native.build_scene(graph, packages, solver=settings.get('solver'),
                                   runtime_physics=settings.get('runtime_physics'))
        host = native.NativeScene(model, graph, descriptor, settings['robot_profile'], profile,
                                  runtime_physics=settings.get('runtime_physics'))
        from datafarm.scene import layout
        nodes = layout.resolve_nodes(spec, records)
        robot = spec['robot']
        robot_node = dict(node_id=robot['node_id'], asset_id=robot['asset_id'], semantic_tag='robot',
                         pose=layout.robot_base_pose(spec, nodes, records))
        load_checked_scene(check_path, store, layout_path,
            profile=runtime_profile(host, settings, bundle, settings['settle_steps']),
            nodes=[robot_node, *nodes], records={n:a['record'] for n,a in prepared['assets'].items()})
        return host
    return factory, settings, checked


def run_preparation(factory, settings, checked, *, purpose, probes, support_pairs=(),
                    object_node=None, max_sim_s=20., max_wall_s=180., sample_sink=None):
    if purpose not in ('dev-only','task-qualification'):
        raise ValueError('Explicit development or task qualification purpose required')
    if any(type(v) not in (int,float) or not math.isfinite(v) or v<=0 for v in (max_sim_s,max_wall_s)):
        raise ValueError('Finite positive preparation budget required')
    if purpose=='dev-only' and any(p.get('phase') in ('grasp','lift','hold','release') for p in probes):
        raise ValueError('Manipulation probes require task-qualification purpose')
    required = ('open','close','micro_motion') if purpose=='dev-only' else PHASES
    t = checked['settle']['tolerances']
    tolerances = SimpleNamespace(drift_tol=t['drift_m'], speed_tol=t['speed_mps'],
        joint_tol_active=t['joint_active'], joint_tol_passive=t['joint_passive'],
        penetration_tol=checked['penetration']['tolerance_m'])
    start = time.monotonic()
    def bounded_factory():
        host = factory()
        host._cancel = lambda: time.monotonic()-start>=max_wall_s or host.data.time>=max_sim_s-host.dt_s
        return host
    report = prepare_native(bounded_factory, settings['initial_joint_positions'],
        static_check=checked, tolerances=tolerances,
        settle_s=settings['settle_steps']*settings['control_profile']['dt_s'],
        hold_steps=settings['control_profile']['settle_steps'], probes=probes,
        required_phases=required, support_pairs=support_pairs, object_node=object_node,
        sample_sink=sample_sink)
    ready = report['ready_for_expert'] is True
    report.update(purpose=purpose, wall_s=time.monotonic()-start,
        dev_capability_ready=ready if purpose=='dev-only' else report['preflight']['reusable_checks_ok'],
        task_qualified=ready and purpose=='task-qualification',
        collection_authorized=False, formal_task_success='not_evaluated')
    if purpose=='dev-only': report['ready_for_expert']=False
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description='Phase35 native preparation, DEV_ONLY distinct from task qualification')
    for name in ('work','layout','check','native-config','probes','output'):
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--purpose',choices=('dev-only','task-qualification'),required=True)
    p.add_argument('--object-node')
    p.add_argument('--support-pairs',type=Path)
    p.add_argument('--max-sim-s',type=float,default=20.)
    p.add_argument('--max-wall-s',type=float,default=180.)
    args=p.parse_args(argv);args.output.mkdir(parents=True,exist_ok=True)
    receipt=args.output/'result.json'
    if receipt.exists() or (args.output/'intent.json').exists():
        p.error('Output already used; read original evidence before new run')
    paths={k:getattr(args,k) for k in ('layout','check','native_config','probes')}
    paths['prepared']=args.work/'prepared.json'
    if args.support_pairs:paths['support_pairs']=args.support_pairs
    sources={n:sha256_file(importlib.import_module(n).__file__) for n in (
        __name__, 'datafarm.grounding.native_preparation', 'datafarm.grounding.mujoco_preflight',
        'datafarm.adapters.sim.mujoco_runtime','datafarm.entry.scene_rollout')}
    intent=dict(purpose=args.purpose,inputs={k:sha256_file(v) for k,v in paths.items()},source_sha256=sources,
        budgets=dict(sim_s=args.max_sim_s,wall_s=args.max_wall_s),collection_authorized=False)
    write_once_json(args.output/'intent.json',intent)
    try:
        factory,settings,checked=checked_factory(args.work,args.layout,args.check,args.native_config)
        def sample(row):
            with (args.output/'samples.jsonl').open('a',encoding='utf-8') as f:
                f.write(json.dumps(row,allow_nan=False)+'\n')
        report=run_preparation(factory,settings,checked,purpose=args.purpose,
            probes=read_json(args.probes),support_pairs=read_json(args.support_pairs) if args.support_pairs else (),
            object_node=args.object_node,max_sim_s=args.max_sim_s,max_wall_s=args.max_wall_s,sample_sink=sample)
        report['inputs_unchanged']=all(sha256_file(paths[k])==v for k,v in intent['inputs'].items())
        if not report['inputs_unchanged']:
            report.update(status='FAILED',dev_capability_ready=False,task_qualified=False)
    except Exception as exc:
        report=dict(status='FAILED',purpose=args.purpose,dev_capability_ready=False,task_qualified=False,
            collection_authorized=False,error=dict(type=type(exc).__name__,reason=str(exc)),formal_task_success='not_evaluated')
    write_once_json(receipt,report)
    print(json.dumps({k:report.get(k) for k in ('status','purpose','dev_capability_ready','task_qualified',
        'collection_authorized','error','wall_s','formal_task_success')}))
    return 0 if (report.get('dev_capability_ready') if args.purpose=='dev-only' else report.get('task_qualified')) else 1

if __name__=='__main__':raise SystemExit(main())
