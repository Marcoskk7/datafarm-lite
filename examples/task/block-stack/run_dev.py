"""Direct dev rollout for the block-stack example (no Judge contract yet).

This is the debug/dev path used before the Judge freeze; it composes A's scene
with B's recorder and the module-level `run(robot)` entry. The full runner uses
`scene_job` + the generic factory with the frozen contract for acceptance.

    python examples/task/block-stack/run_dev.py --config dev-config.json \\
        --expert expert.py --seed 0 --output OUT
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from datafarm.kernel.artifacts import ArtifactRef  # noqa: E402
from datafarm.kernel.store import ArtifactStore  # noqa: E402
from datafarm.entry.scene_files import robot_descriptor  # noqa: E402
from datafarm.adapters.sim import scene_runtime  # noqa: E402


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="run_dev.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--expert", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args, rest = parser.parse_known_args(argv)
    cfg = json.loads(args.config.read_text(encoding="utf-8"))
    output = args.output
    output.mkdir(parents=True, exist_ok=True)
    started = time.time()

    store = ArtifactStore(Path(cfg["store"]))
    prepared = json.loads((Path(cfg["prepared"]) / "prepared.json").read_text(encoding="utf-8"))
    scene_ref = cfg["scene_ref"]
    resolved = scene_runtime.load_scene(store, scene_ref, prepared,
                                        asset_roots=scene_runtime.asset_roots(prepared))
    graph = resolved["graph"]
    runtime_ref = graph["runtime_profile"]
    runtime = store.load(ArtifactRef.from_dict(runtime_ref))
    robot_node = next(node for node in graph["nodes"] if node["semantic_tag"] == "robot")
    package = Path(prepared["assets"][robot_node["asset_id"]]["package"])
    sys.path.insert(0, str(package))
    descriptor = robot_descriptor(package, runtime["robot_profile"])[0]
    expert_path = args.expert.resolve()
    expert_ref = store.put_bytes("expert.source", expert_path.read_bytes(), media_type="text/x-python")
    spec = importlib.util.spec_from_file_location("task_expert_under_test", expert_path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    expert = module.run

    import warp as wp
    wp.config.enable_backward = False
    from isaaclab.app import add_launcher_args, launch_simulation
    launcher_parser = argparse.ArgumentParser()
    add_launcher_args(launcher_parser)
    launcher, _ = launcher_parser.parse_known_args(rest)
    launcher.physics = None
    from robot_profiles import make_robot_cfg, make_simulation_cfg

    sim_cfg = make_simulation_cfg(runtime["robot_profile"], "newton_mjwarp")
    sim_cfg.physics.solver_cfg.nconmax = runtime["solver"]["nconmax"]
    sim_cfg.physics.solver_cfg.njmax = runtime["solver"]["njmax"]
    with launch_simulation(sim_cfg, launcher):
        import isaaclab.sim as sim_utils
        from isaaclab.scene import InteractiveScene
        from datafarm.adapters.sim import isaac_scene
        from datafarm.simulation.isaac_robot import IsaacRobotAPI
        from datafarm.entry import scene_rollout

        sim = sim_utils.SimulationContext(sim_cfg)
        scene_cfg = scene_runtime.scene_config(
            resolved, make_robot_cfg(runtime["robot_profile"], "newton_mjwarp"),
            drawer_damping=runtime["articulated_fixture_drive"]["damping"])
        scene = InteractiveScene(scene_cfg(num_envs=1, env_spacing=4.0))

        def reset() -> None:
            sim.reset()
            scene.reset()

        reset()
        api = IsaacRobotAPI(isaac_scene.entity(scene, robot_node["node_id"]), descriptor)
        attempt_id = f"dev.seed-{args.seed}.{int(started)}"
        result = scene_rollout.record_scene_episode(
            store=store, task_ref=cfg["task_ref"], scene_ref=scene_ref, prepared=prepared,
            asset_roots=scene_runtime.asset_roots(prepared), api=api, simulation=sim, scene=scene,
            control_profile=cfg["control_profile"], runtime_ref=runtime_ref,
            expert_ref=expert_ref.to_dict(), attempt_id=attempt_id, reset=reset,
            settle_steps=cfg["settle_steps"], expert=expert, max_bytes=cfg["max_bytes"])
    summary = {"seed": args.seed, "attempt_id": attempt_id, "expert_ref": expert_ref.to_dict(),
               "scene_ref": scene_ref, "task_ref": cfg["task_ref"], "runtime_ref": runtime_ref, **result,
               "timing_s": round(time.time() - started, 2),
               "randomization": "not applied: record_scene_episode refuses unbound randomization; seed recorded only"}
    if result.get("episode_ref"):
        document = store.load(ArtifactRef.from_dict(result["episode_ref"]))
        (output / "episode.json").write_text(json.dumps(document), encoding="utf-8")
        summary["steps"] = len(document["payload"]["actions"])
    (output / "episode-ref.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    (output / "result.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    print("DEV_DONE", json.dumps({k: summary.get(k) for k in
                                  ("seed", "execution_status", "trace_complete", "steps", "timing_s")}))
    return 0 if result.get("episode_ref") else 2


if __name__ == "__main__":
    raise SystemExit(main())
