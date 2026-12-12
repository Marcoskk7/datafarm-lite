#!/usr/bin/env python3
"""场景视觉闸门的出图：加载 `check` 写出的 SceneGraph，用 Isaac RTX 从 3 个固定虚拟视角各渲染一张 PNG。

    python tools/scene_snapshot.py --work PREPARED_DIR --out-dir DIR [--width 640 --height 480] --headless

`PREPARED_DIR` 是 `scene_assemble.py prepare/check` 的工作目录（`store/`、`prepared.json`、`check.json`）。
只写状态、不步进物理：节点按 SceneGraph 位姿生成，铰接关节与机器人关节按声明值写入。视觉闸门只在 `check`
通过之后运行，此时静置漂移已在容差内，SceneGraph 位姿就是静置后的样子。视角由 `datafarm.scene.views`
从 SceneGraph 推导。输出 `DIR/<view>.png` 和 `DIR/views.json`（视角、文件、相机位姿）。必须用 Isaac Lab 的 Python。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from datafarm.kernel.artifacts import ArtifactRef  # noqa: E402
from datafarm.kernel.io import atomic_write_json  # noqa: E402
from datafarm.kernel.store import ArtifactStore  # noqa: E402


def load_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding='utf-8'))


def snapshot(args) -> int:
    from datafarm.adapters.sim import scene_runtime
    from datafarm.entry.scene_files import robot_descriptor
    from datafarm.scene.views import fixed_views

    work = args.work
    store = ArtifactStore(work / 'store')
    prepared = load_json(work / 'prepared.json')
    scene_ref = load_json(work / 'check.json')['scene_graph']
    resolved = scene_runtime.load_scene(store, scene_ref, prepared, asset_roots=scene_runtime.asset_roots(prepared))
    graph = resolved['graph']
    runtime = store.load(ArtifactRef.from_dict(graph['runtime_profile']))
    profile = runtime['robot_profile']
    package = Path(prepared['assets'][graph['robot']['asset_id']]['package'])
    descriptor = robot_descriptor(package, profile)[0]
    sys.path.insert(0, str(package))
    views = fixed_views(graph, resolved['records'], width=args.width, height=args.height)
    spec = {'engine': 'isaac_rtx', 'views': views}

    import warp as wp
    wp.config.enable_backward = False
    from isaaclab.app import add_launcher_args, launch_simulation
    parser = argparse.ArgumentParser()
    add_launcher_args(parser)
    launcher_args, _ = parser.parse_known_args(args.launcher)
    # 与 tools/render_episode.py 的 RTX 分支相同：先启动 Kit 再加载 pxr，否则 RTX 插件与 USD 库符号冲突。
    launcher_args.physics = None
    launcher_args.require_kit = True
    launcher_args.enable_cameras = True
    args.out_dir.mkdir(parents=True, exist_ok=True)
    with launch_simulation(None, launcher_args):
        import isaaclab.sim as sim_utils
        from isaaclab.scene import InteractiveScene
        from PIL import Image
        from robot_profiles import make_robot_cfg, make_simulation_cfg
        from datafarm.adapters.render.isaac.playback import Playback
        from datafarm.adapters.sim import isaac_scene

        sim = sim_utils.SimulationContext(make_simulation_cfg(profile, 'newton_mjwarp'))
        cfg_cls = scene_runtime.scene_config(resolved, make_robot_cfg(profile, 'newton_mjwarp'),
                                             drawer_damping=runtime['articulated_fixture_drive']['damping'])
        scene = InteractiveScene(cfg_cls(num_envs=1, env_spacing=4.0))
        player = Playback(sim, scene, scene_graph=graph, spec=spec, descriptor=descriptor)
        player.add_cameras()
        sim.reset()
        scene.reset()
        player.after_reset()
        nodes = [n for n in graph['nodes'] if n['semantic_tag'] != 'robot']
        isaac_scene.apply_initial_state(sim, scene, nodes=nodes, assets=resolved['specs'])
        robot = next(n for n in graph['nodes'] if n['semantic_tag'] == 'robot')
        isaac_scene.apply_robot_joint_state(sim, scene, robot)
        player.place_cameras()
        player.render(args.warmup)
        written = []
        for view in views:
            image, _ = player.capture(view['view_id'])
            if image is None:
                print(f"{view['view_id']}: renderer returned no RGB", file=sys.stderr, flush=True)
                raise SystemExit(1)
            path = args.out_dir / f"{view['view_id']}.png"
            Image.fromarray(image).save(path)
            written.append({'view_id': view['view_id'], 'file': path.name, 'pose': view['pose'],
                            'intrinsics': view['intrinsics']})
        atomic_write_json(args.out_dir / 'views.json', {'schema': 'datafarm.scene-snapshot/1',
                                                        'scene_graph': scene_ref, 'views': written})
        print(json.dumps({'views': [w['file'] for w in written], 'out_dir': str(args.out_dir)}), flush=True)
        # Kit 关闭时直接结束进程：结果必须在 launch_simulation 上下文里写完。
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--work', type=Path, required=True, help='prepared dir with store/, prepared.json, check.json')
    parser.add_argument('--out-dir', type=Path, required=True)
    parser.add_argument('--width', type=int, default=640)
    parser.add_argument('--height', type=int, default=480)
    parser.add_argument('--warmup', type=int, default=60, help='RTX passes before capture')
    args, rest = parser.parse_known_args()
    args.launcher = rest
    return snapshot(args)


if __name__ == '__main__':
    raise SystemExit(main())
