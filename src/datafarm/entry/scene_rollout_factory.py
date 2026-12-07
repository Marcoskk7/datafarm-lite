"""Generic trusted scene_job factory: one accepted scene + task + expert -> resources.

`datafarm.entry.scene_job` loads this file as the trusted factory, so the config
schema below is the contract between the runner and the simulator host. All
Isaac imports stay inside `create_resources`; importing this module is CPU-only.
"""
from __future__ import annotations

import argparse
import atexit
from contextlib import ExitStack
import json
from pathlib import Path
import sys
from typing import Any

ALLOWED = {
    "family", "store", "prepared", "scene_ref", "task_ref", "expert", "control_profile",
    "settle_steps", "max_bytes", "expert_budget", "task_contract_ref", "launcher_args",
    "expert_runtime", "judge_freeze", "measured_speed_policy",
    "expert_snapshot",  # 由 scene_job 注入：本次尝试的 broker 快照；存在时它就是被 pin 的 expert
}
REQUIRED = {"family", "store", "prepared", "scene_ref", "task_ref", "expert", "control_profile",
            "settle_steps", "max_bytes", "expert_budget"}


def _path(value: Any, label: str, *, directory: bool = False) -> Path:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be a nonempty path string")
    path = Path(value)
    if not path.exists() or (directory and not path.is_dir()):
        raise ValueError(f"{label} does not exist: {value}")
    return path.resolve()


def validate_config(config: Any) -> dict[str, Any]:
    if not isinstance(config, dict):
        raise ValueError("factory config must be an object")
    unknown = set(config) - ALLOWED
    missing = REQUIRED - set(config)
    if unknown or missing:
        raise ValueError(f"factory config missing {sorted(missing)} or has unknown {sorted(unknown)}")
    for key in ("store", "prepared"):
        _path(config[key], key, directory=True)
    _path(config["expert"], "expert")
    if config.get("expert_snapshot") is not None:
        _path(config["expert_snapshot"], "expert_snapshot")
    if not isinstance(config["scene_ref"], dict) or not isinstance(config["task_ref"], dict):
        raise ValueError("scene_ref and task_ref must be ArtifactRef objects")
    if type(config["settle_steps"]) is not int or config["settle_steps"] < 0:
        raise ValueError("settle_steps must be a nonnegative integer")
    if type(config["max_bytes"]) is not int or config["max_bytes"] <= 0:
        raise ValueError("max_bytes must be a positive integer")
    budget = config["expert_budget"]
    if (not isinstance(budget, dict) or set(budget) != {"timeout_s", "max_calls"}
            or type(budget["max_calls"]) is not int or budget["max_calls"] <= 0):
        raise ValueError("expert_budget must be {timeout_s, max_calls}")
    if not isinstance(config["control_profile"], dict) or config["control_profile"].get("schema_version") is None:
        raise ValueError("control_profile must be a versioned object")
    if config.get("task_contract_ref") is not None and not isinstance(config["task_contract_ref"], dict):
        raise ValueError("task_contract_ref must be an ArtifactRef object")
    launcher = config.get("launcher_args", ["--headless"])
    if not isinstance(launcher, list) or any(not isinstance(item, str) for item in launcher):
        raise ValueError("launcher_args must be a list of strings")
    return dict(config)


def _launcher(argv: list[str]):
    from isaaclab.app import add_launcher_args
    parser = argparse.ArgumentParser()
    add_launcher_args(parser)
    launcher, _ = parser.parse_known_args(argv)
    launcher.physics = None
    return launcher


def create_resources(config: dict[str, Any], *, seed: int) -> dict[str, Any]:
    config = validate_config(config)
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.kernel.store import ArtifactStore
    from datafarm.entry.scene_files import robot_descriptor
    from datafarm.adapters.sim import scene_runtime

    store = ArtifactStore(Path(config["store"]))
    prepared = json.loads((Path(config["prepared"]) / "prepared.json").read_text(encoding="utf-8"))
    scene_ref = config["scene_ref"]
    resolved = scene_runtime.load_scene(store, scene_ref, prepared,
                                        asset_roots=scene_runtime.asset_roots(prepared))
    graph = resolved["graph"]
    runtime_ref = graph["runtime_profile"]
    runtime = store.load(ArtifactRef.from_dict(runtime_ref))
    robot_node = next(node for node in graph["nodes"] if node["semantic_tag"] == "robot")
    package = Path(prepared["assets"][robot_node["asset_id"]]["package"])
    sys.path.insert(0, str(package))
    descriptor = robot_descriptor(package, runtime["robot_profile"])[0]
    # 每次尝试 pin broker 给的快照字节（候选 expert 迭代）；直接调用时回退到配置里的基线 expert。
    expert_source = config.get("expert_snapshot") or config["expert"]
    expert_ref = store.put_bytes("expert.source", Path(expert_source).resolve().read_bytes(),
                                 media_type="text/x-python")

    import warp as wp
    wp.config.enable_backward = False
    from isaaclab.app import launch_simulation
    from robot_profiles import make_robot_cfg, make_simulation_cfg

    sim_cfg = make_simulation_cfg(runtime["robot_profile"], "newton_mjwarp")
    sim_cfg.physics.solver_cfg.nconmax = runtime["solver"]["nconmax"]
    sim_cfg.physics.solver_cfg.njmax = runtime["solver"]["njmax"]
    scene_runtime.configure_solver_substeps(sim_cfg, runtime)
    stack = ExitStack()
    atexit.register(stack.close)
    stack.enter_context(launch_simulation(sim_cfg, _launcher(config.get("launcher_args", ["--headless"]))))

    try:
        import isaaclab.sim as sim_utils
        from isaaclab.scene import InteractiveScene
        from datafarm.adapters.sim import isaac_scene
        from datafarm.simulation.isaac_robot import IsaacRobotAPI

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
        resources = {
            "store": store,
            "task_ref": config["task_ref"],
            "scene_ref": scene_ref,
            "prepared": prepared,
            "asset_roots": scene_runtime.asset_roots(prepared),
            "api": api,
            "simulation": sim,
            "scene": scene,
            "control_profile": config["control_profile"],
            "runtime_ref": runtime_ref,
            "expert_ref": expert_ref.to_dict(),
            "reset": reset,
            "settle_steps": config["settle_steps"],
            "max_bytes": config["max_bytes"],
            "task_contract_ref": config.get("task_contract_ref"),
            "expert_budget": config["expert_budget"],
            "close": stack.close,
        }
        return resources
    except BaseException:
        stack.close()
        raise
