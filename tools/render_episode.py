"""用 Isaac RTX 渲染一条 episode：request 的 `render` 段 + SceneGraph → RenderSpec → 回放 state_trace 出图。

    python tools/render_episode.py spec   --work W --episode episode-ref.json --variants VARIANTS.json \
        [--render JSON] [--fps 30] --out spec.json
    python tools/render_episode.py render --work W --spec spec.json --out render-out.json [--headless]

`VARIANTS.json` 是任务自己的外观表（`datafarm.isaac-render-variants/1`），例：
`examples/render/plate-drawer-airbot.v1.json`。材质槽和虚拟视角属于任务，所以没有默认表。

`episode-ref.json` 直接用 B 线录制输出：顶层 `episode_ref`（兼容旧的 `{"episode": ArtifactRef}`）。
场景只按 Episode 的 `setup.scene_ref` 加载；`W/check.json` 若存在，其 SceneGraph 引用必须与之相同。
`W` 是场景准备目录：`store/`（含该 Episode 及其依赖）与 `prepared.json`（主机路径索引）。`spec` 和 `render`
都经 `scene_runtime.load_scene` 解析场景，并核对解析出的资产记录与 `setup.asset_refs` 一致，工作目录里的场景或
资产与录制版本不一致时在渲染前报错。`--fps` 给出时所有视角按该帧率渲染（120 Hz 控制下 30 fps 即控制步 0、4、8…），
否则取相机自身的 `fps`。`spec` 纯 CPU；`render` 需要 Isaac Lab 3.0 的 Python，加载同一场景但不步进物理。
产物（RenderSpec、每路 mp4、内外参、RenderManifest）都进 `W/store`，`--out` 只写引用（顶层 `render_manifest`）。
"""
from __future__ import annotations

import argparse
import importlib.metadata
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'tools'))

from datafarm.kernel.artifacts import ArtifactRef  # noqa: E402
from datafarm.kernel.io import atomic_write_json, sha256_file  # noqa: E402
from datafarm.kernel.store import ArtifactStore  # noqa: E402

DEFAULT_RENDER = '{"engine": "isaac_rtx", "views": ["head", "left_wrist", "third_person"], "materials": 2, "lights": 2}'


def load_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _claimed_scene(work: Path) -> dict | None:
    """工作目录自己声明的 SceneGraph（`check.json`）；没有该文件时只用 Episode 的 `setup.scene_ref`。"""
    path = work / 'check.json'
    return load_json(path)['scene_graph'] if path.exists() else None


def _episode_payload(store: ArtifactStore, episode_ref: dict) -> dict:
    return store.load(ArtifactRef.from_dict(episode_ref))['payload']


def load_bound_scene(store: ArtifactStore, payload: dict, prepared: dict, *, claimed: dict | None,
                     claimed_by: str, native_work: Path | None = None) -> dict:
    """按 Episode 的 `setup.scene_ref` 解析场景并核对资产与录制一致；返回 `scene_runtime.load_scene` 的结果。"""
    from datafarm.adapters.sim import scene_runtime
    from datafarm.render import episode_binding

    bound = episode_binding.scene_ref(payload, claimed=claimed, claimed_by=claimed_by)
    from datafarm.ir import scene_graph
    graph = store.load(ArtifactRef.from_dict(bound))
    if graph.get('backend') == scene_graph.NATIVE_MUJOCO_BACKEND:
        from datafarm.entry.mujoco_migration import load_migrated
        scene_graph.validate(graph)
        if native_work is None:
            raise ValueError('native source work directory required')
        _, bundle_ref = load_migrated(native_work, store, prepared)
        if bundle_ref != graph['asset_bundle']:
            raise ValueError('native asset bundle differs from the source scene')
        asset_refs = [row['record'] for row in graph['assets']]
        if {row['asset_id']: row['record'] for row in graph['assets']} != {
                name: item['record'] for name, item in prepared['assets'].items()}:
            raise ValueError('native source AssetRecords differ')
        resolved = {'scene_ref': bound, 'graph': graph, 'asset_refs': asset_refs}
    else:
        resolved = scene_runtime.load_scene(store, bound, prepared, asset_roots=scene_runtime.asset_roots(prepared))
    episode_binding.check_resolved(payload, resolved)
    return resolved


def spec(args) -> int:
    from datafarm.render import episode_binding, plan
    store = ArtifactStore(args.work / 'store')
    episode_ref = episode_binding.episode_ref(load_json(args.episode))
    payload = _episode_payload(store, episode_ref)
    resolved = load_bound_scene(store, payload, load_json(args.work / 'prepared.json'),
                                claimed=_claimed_scene(args.work), claimed_by='check.json scene_graph', native_work=args.work)
    document = plan.build_spec(render=json.loads(args.render), scene_graph=resolved['graph'],
                               scene_graph_ref=resolved['scene_ref'], episode_ref=episode_ref,
                               config=load_json(args.variants), fps=args.fps)
    ref = store.put_json('ir.render-spec', document)
    atomic_write_json(args.out, {'render_spec': ref.to_dict()})
    print(json.dumps({'render_spec': ref.to_dict(), 'variants': [v['variant_id'] for v in document['variants']]}))
    return 0


def render(args) -> int:
    import numpy as np
    from datafarm.ir import render_spec
    from datafarm.render import plan
    from scene_assemble import robot_descriptor
    from datafarm.adapters.sim import scene_runtime

    work = args.work
    store = ArtifactStore(work / 'store')
    spec_ref = load_json(args.spec)['render_spec']
    spec_doc = store.load(ArtifactRef.from_dict(spec_ref))
    if spec_doc['engine'] == render_spec.MUJOCO_ENGINE:
        if set(args.launcher) - {'--headless'}:
            raise ValueError('native renderer does not accept Isaac launcher arguments')
        from render_native_mujoco import render as render_native
        from tempfile import TemporaryDirectory
        with TemporaryDirectory() as scratch:
            source = Path(scratch) / 'episode.json'
            atomic_write_json(source, {'episode_ref': spec_doc['episode']})
            _, manifest_ref = render_native(work, source, args.out.parent / (args.out.stem + '-media'),
                                            spec_document=spec_doc)
        atomic_write_json(args.out, {'render_manifest': manifest_ref})
        return 0
    prepared = load_json(work / 'prepared.json')
    episode = _episode_payload(store, spec_doc['episode'])
    resolved = load_bound_scene(store, episode, prepared, claimed=spec_doc['scene_graph'],
                                claimed_by='render spec scene_graph')
    graph = resolved['graph']
    render_spec.validate(spec_doc, graph)
    trace = episode['state_trace']
    package = Path(prepared['assets'][graph['robot']['asset_id']]['package'])
    runtime = store.load(ArtifactRef.from_dict(graph['runtime_profile']))
    profile = runtime['robot_profile']
    descriptor = robot_descriptor(package, profile)[0]
    sys.path.insert(0, str(package))
    steps_by_view = {v['view_id']: render_spec.frame_steps([s['control_step'] for s in trace], v['fps'])
                     for v in spec_doc['views']}

    import warp as wp
    wp.config.enable_backward = False
    from isaaclab.app import add_launcher_args, launch_simulation
    parser = argparse.ArgumentParser()
    add_launcher_args(parser)
    launcher_args, _ = parser.parse_known_args(args.launcher)
    # robot_profiles / isaaclab.sim 会加载 pxr；必须先启动 Kit，否则 RTX 插件与已加载的 USD 库符号冲突。
    launcher_args.physics = None
    newton = spec_doc["engine"] == render_spec.NEWTON_ENGINE
    launch_cfg = None
    if newton:
        from robot_profiles import make_simulation_cfg

        launch_cfg = make_simulation_cfg(profile, 'newton_mjwarp')
        launch_cfg.physics.load_visual_shapes = True
        launcher_args = {"visualizer": "none", "physics": None}
    else:
        launcher_args.require_kit = True
        launcher_args.enable_cameras = True
    drawer_damping = runtime['articulated_fixture_drive']['damping']
    out_dir = work / 'render' / spec_ref['sha256'][:12]
    out_dir.mkdir(parents=True, exist_ok=True)
    with launch_simulation(launch_cfg, launcher_args):
        import isaaclab.sim as sim_utils
        from isaaclab.scene import InteractiveScene
        from robot_profiles import make_robot_cfg, make_simulation_cfg
        from datafarm.adapters.render.isaac.playback import Playback
        from datafarm.adapters.render.isaac.video import Encoder

        sim_cfg = launch_cfg if newton else make_simulation_cfg(profile, 'newton_mjwarp')
        sim = sim_utils.SimulationContext(sim_cfg)
        cfg_cls = scene_runtime.scene_config(resolved, make_robot_cfg(profile, 'newton_mjwarp'),
                                             drawer_damping=drawer_damping)
        scene = InteractiveScene(cfg_cls(num_envs=1, env_spacing=4.0))
        player = Playback(sim, scene, scene_graph=graph, spec=spec_doc, descriptor=descriptor)
        player.add_cameras()
        sim.reset()
        scene.reset()
        player.after_reset()

        streams, frames = [], {}
        worst = {'position_m': 0.0, 'rotation_rad': 0.0, 'joint': 0.0,
                 'cameras': {v['view_id']: {'position_m': 0.0, 'rotation_rad': 0.0} for v in spec_doc['views']}}
        views = {v['view_id']: v for v in spec_doc['views']}
        for group in plan.appearance_groups(spec_doc):
            started = time.time()
            player.apply_appearance(group['material_set'], group['light_set'])
            variants = group['variants']
            encoders, poses = {}, {}
            for variant in variants:
                k = plan.view_intrinsics(spec_doc, graph, variant['view'])
                encoders[variant['variant_id']] = Encoder(
                    out_dir / f"{variant['variant_id']}.mp4", width=int(k['width']), height=int(k['height']),
                    fps=views[variant['view']]['fps'], crf=spec_doc['output']['crf'])
                frames[variant['variant_id']], poses[variant['variant_id']] = [], []
            wanted = sorted({s for v in variants for s in steps_by_view[v['view']]})
            for index, step in enumerate(wanted):
                state = trace[step]
                if state.get('valid', True):
                    player.write_state(state, state['control_step'])
                    position_error, rotation_error, joint_error = player.readback_error()
                    worst['position_m'] = max(worst['position_m'], position_error)
                    worst['rotation_rad'] = max(worst['rotation_rad'], rotation_error)
                    worst['joint'] = max(worst['joint'], joint_error)
                    targets = player.place_cameras()
                    player.render(1 if newton else (args.warmup if index == 0 else args.passes))
                for variant in variants:
                    if step not in steps_by_view[variant['view']]:
                        continue
                    k = plan.view_intrinsics(spec_doc, graph, variant['view'])
                    blank = np.zeros((int(k['height']), int(k['width']), 3), np.uint8)
                    image, actual, reason = None, None, ''
                    if state.get('valid', True):
                        image, actual = player.capture(variant['view'])
                        target = targets[variant['view']]
                        camera_error = float(np.linalg.norm(actual[:3, 3] - target[:3, 3]))
                        camera_turn = plan.rotation_angle(actual, target)
                        seen = worst['cameras'][variant['view']]
                        seen['position_m'] = max(seen['position_m'], camera_error)
                        seen['rotation_rad'] = max(seen['rotation_rad'], camera_turn)
                        if camera_error > args.camera_tol or camera_turn > args.camera_rotation_tol:
                            image, reason = None, (f'camera placed {camera_error:.4f} m / {camera_turn:.4f} rad '
                                                   f'from its target')
                    status, reason = plan.frame_status(state, image is not None, reason)
                    # 坏帧写黑图占位，保持帧号与控制步对齐；状态由 frame_map 标出，不复制上一帧。
                    encoders[variant['variant_id']].write(image if image is not None else blank)
                    entry = {'frame_index': len(frames[variant['variant_id']]), 'control_step': step,
                             'status': status, 'reason': reason}
                    frames[variant['variant_id']].append(entry)
                    poses[variant['variant_id']].append(
                        {'frame_index': entry['frame_index'], 'control_step': step,
                         'T_world_camera': plan.matrix_pose(actual) if actual is not None else None})
            for variant in variants:
                variant_id = variant['variant_id']
                video = store.put_bytes('render.video', encoders[variant_id].close(), media_type='video/mp4')
                intrinsics = store.put_json('camera.intrinsics', plan.view_intrinsics(spec_doc, graph,
                                                                                      variant['view']))
                extrinsics = store.put_json('camera.extrinsics', {'convention': 'opencv', 'frames': poses[variant_id]})
                streams.append({'variant_id': variant_id, 'view_id': variant['view'],
                                'camera_id': plan.stream_camera_id(spec_doc, variant['view']),
                                'video': video.to_dict(), 'intrinsics': intrinsics.to_dict(),
                                'extrinsics': extrinsics.to_dict(), 'frame_count': len(frames[variant_id])})
            print(f"group m={group['material_set']} l={group['light_set']}: {len(wanted)} steps, "
                  f"{len(variants)} variants in {time.time() - started:.1f}s", flush=True)
        # Kit 关闭时会直接结束进程，所以清单必须在 launch_simulation 上下文里写完。
        return _exit_inside_kit(_finish(args, store=store, spec_ref=spec_ref, spec_doc=spec_doc, streams=streams,
                                        frames=frames, worst=worst, out_dir=out_dir))


def _exit_inside_kit(code: int) -> int:
    """launch_simulation 只把块内 SystemExit 的状态交给 launcher.close(exit_code)；块内 return 非零会以 0 退出。"""
    if code:
        raise SystemExit(code)
    return code


def _finish(args, *, store, spec_ref, spec_doc, streams, frames, worst, out_dir) -> int:
    from datafarm.ir import render_spec
    from datafarm.render import plan
    ok = (worst['position_m'] <= args.position_tol and worst['rotation_rad'] <= args.rotation_tol
          and worst['joint'] <= args.joint_tol)
    playback = {'status': 'verified' if ok else 'failed', 'max_position_error_m': worst['position_m'],
                'max_rotation_error_rad': worst['rotation_rad'], 'max_joint_error': worst['joint'],
                'tolerance_m': args.position_tol, 'rotation_tolerance_rad': args.rotation_tol,
                'joint_tolerance': args.joint_tol,
                # 每路相机：仿真读回的光学位姿对按当帧 link 位姿算出的目标位姿，腕部相机即其朝向随帧核对
                'camera_placement': {view: {'max_position_error_m': v['position_m'],
                                            'max_rotation_error_rad': v['rotation_rad']}
                                     for view, v in worst['cameras'].items()},
                'camera_tolerance': {'position_m': args.camera_tol, 'rotation_rad': args.camera_rotation_tol},
                'notes': ("readback after write, no physics step: robot joints, entity root position and "
                          "XYZW orientation, entity joints; camera pose read back per frame")}
    engine = {'isaac_lab': importlib.metadata.version('isaaclab')}
    if spec_doc['engine'] == render_spec.NEWTON_ENGINE:
        engine['newton'] = importlib.metadata.version('newton')
    else:
        engine['isaac_sim'] = importlib.metadata.version('isaacsim')
    document = plan.manifest(spec_ref=spec_ref, spec=spec_doc, engine=engine, streams=streams, frames=frames,
                             playback=playback)
    manifest_ref = store.put_json('ir.render-manifest', document)
    atomic_write_json(args.out, {'render_manifest': manifest_ref.to_dict(), 'videos': str(out_dir),
                                 'spec_file_sha256': sha256_file(args.spec)})
    counts = {s: sum(e['status'] == s for e in document['frame_map']) for s in render_spec.FRAME_STATUS}
    print(json.dumps({'render_manifest': manifest_ref.to_dict(), 'state_playback': playback, 'frames': counts}),
          flush=True)
    return 0 if ok and counts['error'] == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('spec')
    p.add_argument('--work', type=Path, required=True)
    p.add_argument('--episode', type=Path, required=True,
                   help='B-line episode-ref.json: {"episode_ref": ArtifactRef} (legacy {"episode": ...} accepted)')
    p.add_argument('--fps', type=int, default=None,
                   help='render every view at this rate (must divide 120); default: each camera\'s own fps')
    p.add_argument('--render', default=DEFAULT_RENDER, help="request render section as JSON")
    p.add_argument('--variants', type=Path, required=True,
                   help="task appearance table (datafarm.isaac-render-variants/1)")
    p.add_argument('--out', type=Path, required=True)
    p = sub.add_parser('render')
    p.add_argument('--work', type=Path, required=True)
    p.add_argument('--spec', type=Path, required=True, help='JSON {"render_spec": ArtifactRef} from `spec`')
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--warmup', type=int, default=60, help='RTX passes on the first frame after an appearance change')
    p.add_argument('--passes', type=int, default=8, help='RTX passes per later frame')
    p.add_argument('--position-tol', type=float, default=0.01)
    p.add_argument('--rotation-tol', type=float, default=0.01, help='entity root orientation readback, rad')
    p.add_argument('--joint-tol', type=float, default=1e-3)
    p.add_argument('--camera-tol', type=float, default=1e-3)
    p.add_argument('--camera-rotation-tol', type=float, default=2e-3, help='camera orientation readback, rad')
    args, rest = parser.parse_known_args()
    args.launcher = rest
    return {'spec': spec, 'render': render}[args.command](args)


if __name__ == '__main__':
    raise SystemExit(main())
