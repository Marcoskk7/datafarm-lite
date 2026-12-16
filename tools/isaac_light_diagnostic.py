"""Paired same-state RGB/native-ID lighting diagnostic (NOT dataset admission).

CPU: python tools/isaac_light_diagnostic.py --work W --episode episode-ref.json
     --spec spec-ref.json --server-ready readiness.json --renderer-settings settings.json
     --output NEW --validate
GPU (authorized host only): replace --validate with --execute. Optional
--dependency-exception-policy uses the existing qualification readiness policy.
Each arm runs once in a fresh Sim6.2 Kit-USD child; no physics stepping or expert.
Only one active dome intensity changes, exactly 1200 -> 120. Source materials
must already be in the scene (nonempty material variants fail closed).
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import traceback
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

from datafarm.kernel.artifacts import ArtifactRef  # noqa: E402
from datafarm.kernel.io import atomic_write_json, sha256_file, sha256_json  # noqa: E402
from datafarm.kernel.store import ArtifactStore  # noqa: E402

MODE = "offline_state_playback_light_diagnostic"
SCHEMA = "datafarm.isaac-light-diagnostic/1"


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def paired_specs(spec, graph):
    from datafarm.adapters.render.isaac.online_capture import validate_capture_spec
    validate_capture_spec(spec, graph)
    if spec["engine"] != "isaac_rtx":
        raise ValueError("diagnostic requires Isaac RTX; no backend fallback")
    active = set(spec["variants"][0]["light_set"])
    domes = [i for i, light in enumerate(spec["lights"])
             if light["light_id"] in active and light["type"] == "dome"]
    if len(domes) != 1 or spec["lights"][domes[0]]["intensity"] != 1200:
        raise ValueError("exactly one active dome at intensity 1200 required")
    baseline, candidate = deepcopy(spec), deepcopy(spec)
    candidate["lights"][domes[0]]["intensity"] = 120
    return {"baseline": baseline, "candidate": candidate}


def renderer_override(spec, settings):
    """Empty source settings mean no override, not a new default value."""
    from datafarm.adapters.render.isaac.online_capture import validate_renderer_settings
    if settings is None or settings == {}:
        return None
    return validate_renderer_settings(spec, settings)


def compare_frame_sources(reports):
    """Keep source identity exact; tolerate only numeric camera readback noise."""
    import numpy as np
    from datafarm.render import plan
    a, b = reports["baseline"]["frames"], reports["candidate"]["frames"]
    if set(a) != set(b):
        raise ValueError("paired camera identities differ")
    maximum = 0.0
    for view, baseline in a.items():
        candidate = b[view]
        keys = ("control_step", "time_s", "state_sha256")
        if [{k: r[k] for k in keys} for r in baseline] != [{k: r[k] for k in keys} for r in candidate]:
            raise ValueError("paired source clocks/states differ")
        for x, y in zip(baseline, candidate, strict=True):
            first, second = plan.pose_matrix(x["T_world_camera"]), plan.pose_matrix(y["T_world_camera"])
            difference = float(np.max(np.abs(first - second)))
            if not np.isfinite(difference) or difference > 1e-6:
                raise ValueError("paired camera optical readback differs")
            maximum = max(maximum, difference)
    return {"max_pose_matrix_abs_delta": maximum, "pose_matrix_atol": 1e-6,
            "scope": "diagnostic floating readback only; source clock/state hashes exact"}


def load_source(work, episode_path, spec_path):
    from datafarm.expert.episode import validate_episode
    from datafarm.render import episode_binding
    from render_episode import load_bound_scene, _claimed_scene
    work = Path(work).resolve(strict=True)
    if not (work / "store").is_dir():
        raise ValueError("existing source store required")
    store = ArtifactStore(work / "store")
    reference = episode_binding.episode_ref(read(episode_path))
    document = store.load(ArtifactRef.from_dict(reference))
    payload = document["payload"]
    validate_episode(payload)
    if not payload["termination"]["trace_complete"]:
        raise ValueError("complete sealed Episode required; failure payload is not a source")
    if payload["setup"]["control_dt_s"] != 1 / 120:
        raise ValueError("diagnostic capture requires source 120Hz clock")
    spec_ref = read(spec_path)["render_spec"]
    if spec_ref["kind"] != "ir.render-spec":
        raise ValueError("stored RenderSpec reference required")
    spec = store.load(ArtifactRef.from_dict(spec_ref))
    if spec["episode"] != reference:
        raise ValueError("RenderSpec references another Episode")
    prepared = read(work / "prepared.json")
    resolved = load_bound_scene(store, payload, prepared, claimed=spec["scene_graph"],
                                claimed_by="original RenderSpec scene_graph")
    if _claimed_scene(work) not in (None, resolved["scene_ref"]):
        raise ValueError("source check SceneGraph differs")
    pair = paired_specs(spec, resolved["graph"])
    return store, reference, payload, spec_ref, prepared, resolved, pair


def fresh_output(path):
    path = Path(path).resolve()
    path.mkdir(parents=True, exist_ok=False)
    return path


def usd_snapshot(stage, cameras, spec):
    """Read effective authored/default USD attributes, not LightCfg claims."""
    from datafarm.adapters.render.isaac.playback import LIGHT_ROOT
    from datafarm.adapters.sim.isaac_scene import prim_name
    def properties(path):
        prim = stage.GetPrimAtPath(path)
        if not prim or not prim.IsValid():
            raise ValueError(f"USD prim unavailable: {path}")
        result = {}
        for attr in prim.GetAttributes():
            value = attr.Get()
            # USD vectors/enums cannot be blindly cast to native JSON.
            if value is None or type(value) in (bool, int, float, str):
                result[attr.GetName()] = value
            else:
                result[attr.GetName()] = {"usd_type": str(attr.GetTypeName()), "value": str(value)}
        return {"path": str(path), "type": prim.GetTypeName(), "attributes": result}
    lights = {name: properties(f"{LIGHT_ROOT}/{prim_name(name)}")
              for name in spec["variants"][0]["light_set"]}
    for light in spec["lights"]:
        if light["light_id"] in lights:
            if lights[light["light_id"]]["attributes"].get("inputs:intensity") != light["intensity"]:
                raise ValueError("effective USD light intensity differs")
    from pxr import UsdGeom
    camera_rows = {}
    for name, cam in cameras.items():
        row = properties(cam.cfg.prim_path)
        xform = UsdGeom.Xformable(stage.GetPrimAtPath(cam.cfg.prim_path))
        row["local_transform"] = [list(r) for r in xform.GetLocalTransformation()]
        row["reset_xform_stack"] = xform.GetResetXformStack()
        camera_rows[name] = row
    return {"lights": lights, "cameras": camera_rows}


def replay_frames(player, capture, payload, *, warmup, passes):
    """Use the existing raw sidecar method, never its online certificate/finish."""
    import numpy as np
    import torch
    from datafarm.adapters.render.isaac.online_capture import measured_camera_world
    from datafarm.render import plan
    trace = payload["state_trace"]
    wanted = {v["view_id"]: set(range(0, len(trace), 120 // v["fps"])) | {len(trace) - 1}
              for v in capture.spec["views"]}
    errors = []
    for index, step in enumerate(sorted(set.union(*wanted.values()))):
        state = trace[step]
        if not state.get("valid", True):
            raise ValueError("invalid source state; no fabricated placeholder RGB")
        player.write_state(state, step)
        error = tuple(float(v) for v in player.readback_error())
        if not all(np.isfinite(error)) or any(v > lim for v, lim in zip(error, (.01, .01, .001))):
            raise ValueError(f"source playback readback failed at {step}: {error}")
        errors.append({"control_step": step, "position_m": error[0],
                       "rotation_rad": error[1], "joint": error[2]})
        for view in capture.spec["views"]:
            pose = plan.matrix_pose(measured_camera_world(view, capture.graph, state, capture.descriptor))
            capture.cameras[view["view_id"]].set_world_poses(
                torch.tensor([pose["position_m"]], device=player.sim.device),
                torch.tensor([pose["quaternion_xyzw"]], device=player.sim.device), convention="ros")
        for _ in range(warmup if index == 0 else passes):
            player.sim.render()
        for view in capture.spec["views"]:
            if step not in wanted[view["view_id"]]:
                continue
            capture._capture(view, state)
            row = capture.frames[view["view_id"]][-1]
            if not row["segmentation"] or not row["native_mapping"]["reliable"]:
                raise ValueError(f"native IDs unavailable/unreliable at {step}; raw evidence retained")
    return errors


def worker(config, ready, binding):
    import isaac_lab_qualification as qualification
    validate_timeout_binding(config, binding)
    proof = qualification.preload_rtx_usd(binding, config, ready)
    output = Path(config["output"])
    capture = None
    started = time.monotonic()
    try:
        _, ref, payload, spec_ref, prepared, resolved, pair = load_source(
            config["work"], config["episode"], config["spec"])
        if source_pin(config) != config["source_pin"]:
            raise ValueError("diagnostic source changed after parent validation")
        spec, graph, runtime = pair[config["arm"]], resolved["graph"], resolved["runtime_profile"]
        import warp as wp
        wp.config.enable_backward = False
        from isaaclab.app import add_launcher_args, launch_simulation
        from datafarm.entry.scene_files import robot_descriptor
        from datafarm.adapters.sim import scene_runtime
        from datafarm.adapters.render.isaac.online_capture import IsaacOnlineCapture, create_cameras
        from datafarm.adapters.render.isaac.playback import Playback
        from datafarm.render.terminal_capture import flush_encoder
        package = Path(prepared["assets"][graph["robot"]["asset_id"]]["package"])
        descriptor, _ = robot_descriptor(package, runtime["robot_profile"])
        sys.path.insert(0, str(package))
        from robot_profiles import make_robot_cfg, make_simulation_cfg
        cfg = make_simulation_cfg(runtime["robot_profile"], "newton_mjwarp")
        cfg.physics.load_visual_shapes = True
        cfg.physics.solver_cfg.nconmax = runtime["solver"]["nconmax"]
        cfg.physics.solver_cfg.njmax = runtime["solver"]["njmax"]
        scene_runtime.configure_solver_substeps(cfg, runtime)
        launcher = qualification.parse_launcher_args(add_launcher_args, ["--headless"])
        launcher.physics = None
        launcher.require_kit, launcher.enable_cameras = True, True
        with launch_simulation(cfg, launcher):
            import isaaclab.sim as sim_utils
            from isaaclab.scene import InteractiveScene
            import omni.usd
            import carb
            sim = sim_utils.SimulationContext(cfg)
            cls = scene_runtime.scene_config(resolved, make_robot_cfg(runtime["robot_profile"], "newton_mjwarp"),
                drawer_damping=runtime["articulated_fixture_drive"]["damping"])
            scene_cfg = cls(num_envs=1, env_spacing=4.)
            for node in graph["nodes"]:
                asset = getattr(scene_cfg, node["node_id"].replace(".", "__"))
                asset.spawn.semantic_tags = list(asset.spawn.semantic_tags or []) + [("datafarm_entity", node["node_id"])]
            scene = InteractiveScene(scene_cfg)
            cameras = create_cameras(sim, spec, graph, renderer_settings=config["renderer_settings"])
            player = Playback(sim, scene, scene_graph=graph, spec=spec, descriptor=descriptor)
            player.cameras = cameras
            sim.reset()
            scene.reset()
            player.after_reset()
            capture = IsaacOnlineCapture(store=ArtifactStore(output / "store"), sim=sim, graph=graph,
                scene_ref=resolved["scene_ref"], spec=spec, cameras=cameras, output=output / "raw",
                descriptor=descriptor, max_bytes=config["max_bytes"], max_frames=config["max_frames"],
                renderer_settings=config["renderer_settings"])
            stage = omni.usd.get_context().get_stage()
            before = usd_snapshot(stage, cameras, spec)
            atomic_write_json(output / "usd-before.json", before)
            errors = replay_frames(player, capture, payload, warmup=config["warmup"], passes=config["passes"])
            videos = {name: capture._put("diagnostic.video", flush_encoder(encoder), "video/mp4")
                      for name, encoder in capture.encoders.items()}
            after = usd_snapshot(stage, cameras, spec)
            settings = carb.settings.get_settings()
            report = {"schema": SCHEMA, "mode": MODE, "status": "PASS", "dataset_admission": "NOT APPLICABLE",
                "scope": "simulation synthetic; offline state playback; NOT online capture or task acceptance",
                "elapsed_s": time.monotonic() - started, "arm": config["arm"], "source_pin": config["source_pin"], "episode_ref": ref,
                "original_render_spec": spec_ref, "diagnostic_spec": spec, "rtx_process": proof,
                "frames": capture.frames, "readback": errors, "videos": videos,
                "usd_before": before, "usd_after": after,
                "renderer_settings": config["renderer_settings"],
                "renderer_config_readback": capture.renderer_config_readback,
                "tone_settings": {key: settings.get(key) for key in (
                    "/rtx/post/tonemap/op", "/rtx/post/tonemap/filmIso", "/rtx/post/tonemap/cameraShutter",
                    "/rtx/post/tonemap/fNumber", "/rtx/post/tonemap/exposureMode")},
                "unknowns": "null runtime settings are unknown, not defaults; no exposure-root-cause claim"}
            atomic_write_json(output / "diagnostic.json", report)
            capture.closed = True
            return report
    except BaseException as exc:
        atomic_write_json(output / "failure.json", {"mode": MODE, "status": "FAIL", "error": str(exc),
            "elapsed_s": time.monotonic() - started, "traceback": traceback.format_exc(), "dataset_admission": "NOT APPLICABLE"})
        if capture is not None:
            capture.abort()
        raise


def source_pin(config):
    # Pin the actual wrapper/physics/IR/export helpers, not only input filenames.
    # Source-bound loader independently checks SceneGraph/runtime/assets digests.
    prepared = read(Path(config["work"]) / "prepared.json")
    packages = sorted({str(Path(row["package"]).resolve()) for row in prepared.get("assets", {}).values()
                       if "package" in row})
    package_code = {root: {p.relative_to(root).as_posix(): sha256_file(p)
                          for p in sorted(Path(root).rglob("*.py"))} for root in packages}
    result = {"episode_file": sha256_file(config["episode"]), "spec_file": sha256_file(config["spec"]),
              "prepared": sha256_file(Path(config["work"]) / "prepared.json"),
              "tool": sha256_file(__file__), "package_python": package_code,
              "checkout_python": {p.relative_to(ROOT).as_posix(): sha256_file(p)
                                  for folder in (ROOT / "src", ROOT / "tools")
                                  for p in sorted(folder.rglob("*.py"))}}
    if config.get("server_ready"):
        result["readiness"] = sha256_file(config["server_ready"])
    if config.get("dependency_exception_policy"):
        result["dependency_exception_policy"] = sha256_file(config["dependency_exception_policy"])
    return result


def validate_timeout_binding(config, binding):
    # qualification.preload_rtx_usd checks runner hash/env/config, not timeout.
    # execute_request's timeout check is bypassed by this diagnostic wrapper.
    value = config.get("child_timeout_s")
    if type(value) is not int or value <= 0 or type(binding.get("timeout_s")) is not int or binding["timeout_s"] != value:
        raise ValueError("diagnostic child timeout binding mismatch")


def execute_pair(config, ready, output, *, timeout_s):
    import isaac_lab_qualification as qualification
    if type(timeout_s) is not int or timeout_s <= 0:
        raise ValueError("positive integer child timeout required")
    reports = {}
    for arm in ("baseline", "candidate"):
        arm_output = fresh_output(output / arm)
        child = {**config, "arm": arm, "output": str(arm_output), "child_timeout_s": timeout_s}
        selected = qualification.rtx_usd_binding()
        env = dict(os.environ)
        original = env.get("LD_LIBRARY_PATH")
        env["LD_LIBRARY_PATH"] = ":".join(selected["paths"] + ([original] if original else []))
        binding = {"schema": "datafarm.isaac-rtx-process-binding/1", "selected": selected,
            "parent_pid": os.getpid(), "timeout_s": timeout_s, "runner_sha256": sha256_file(qualification.__file__),
            "config_sha256": sha256_json(child), "server_ready": ready,
            "original_ld_library_path": original, "child_ld_library_path": env["LD_LIBRARY_PATH"]}
        atomic_write_json(arm_output / "config.json", child)
        atomic_write_json(arm_output / "binding.json", binding)
        command = [sys.executable, "-I", "-B", str(Path(__file__).resolve()), "--worker",
                   str(arm_output / "config.json")]
        with (arm_output / "stdout.log").open("w") as stdout, (arm_output / "stderr.log").open("w") as stderr:
            try:
                result = subprocess.run(command, env=env, stdout=stdout, stderr=stderr, timeout=timeout_s)
                atomic_write_json(arm_output / "process.json", {"returncode": result.returncode, "command": command, "timeout_s": timeout_s})
                if result.returncode:
                    raise RuntimeError(f"{arm} failed; original logs retained; no retry")
            except subprocess.TimeoutExpired:
                atomic_write_json(arm_output / "process.json", {"status": "TIMEOUT", "timeout_s": timeout_s})
                raise
        reports[arm] = read(arm_output / "diagnostic.json")
        if reports[arm]["rtx_process"]["process_binding"] != binding:
            raise ValueError("child report binding differs")
    camera_comparison = compare_frame_sources(reports)
    runtime_comparison = compare_runtime(reports)
    atomic_write_json(output / "pair.json", {"schema": SCHEMA, "mode": MODE, "status": "PASS",
        "dataset_admission": "NOT APPLICABLE", "variable": "dome intensity 1200 -> 120 (not lux/EV)",
        "camera_comparison": camera_comparison, "runtime_comparison": runtime_comparison,
        "reports": {arm: str(output / arm / "diagnostic.json") for arm in reports}})


def compare_runtime(reports):
    """Reject an unmatched paired experiment, not merely a successful render call."""
    baseline, candidate = reports["baseline"], reports["candidate"]
    maximum = 0.0
    for key in ("source_pin", "renderer_settings", "renderer_config_readback", "tone_settings"):
        if baseline[key] != candidate[key]:
            raise ValueError(f"paired {key} differs; light-only attribution unavailable")
    for phase in ("usd_before", "usd_after"):
        a, b = deepcopy(baseline[phase]), deepcopy(candidate[phase])
        changed = 0
        if set(a["cameras"]) != set(b["cameras"]):
            raise ValueError("USD camera identities differ")
        for name, camera in a["cameras"].items():
            other = b["cameras"][name]
            attrs, other_attrs = camera.get("attributes", {}), other.get("attributes", {})
            if set(attrs) != set(other_attrs):
                raise ValueError("USD camera attribute identities differ")
            transforms = [key for key in attrs if key.startswith("xformOp:")]
            allowed = {"translate", "orient", "transform"}
            if transforms and all(key.split(":")[1] in allowed for key in transforms):
                import numpy as np
                left = np.asarray(camera.get("local_transform"), dtype=float)
                right = np.asarray(other.get("local_transform"), dtype=float)
                if left.shape != (4, 4) or right.shape != (4, 4) or not (
                        np.isfinite(left).all() and np.isfinite(right).all()):
                    raise ValueError("USD camera transform readback unavailable")
                delta = float(np.max(np.abs(left - right)))
                maximum = max(maximum, delta)
                if delta > 1e-6:
                    raise ValueError("USD camera transform differs")
                for key in transforms:
                    if not isinstance(attrs[key], dict) or not isinstance(other_attrs[key], dict) or (
                            attrs[key].get("usd_type") != other_attrs[key].get("usd_type")):
                        raise ValueError("USD camera transform type differs")
                    other_attrs[key] = deepcopy(attrs[key])
                other["local_transform"] = deepcopy(camera["local_transform"])
        for name, light in a["lights"].items():
            other = b["lights"][name]
            if light["type"] == "DomeLight":
                if (light["attributes"].get("inputs:intensity") != 1200 or
                        other["attributes"].get("inputs:intensity") != 120):
                    raise ValueError("actual paired dome intensity differs")
                other["attributes"]["inputs:intensity"] = 1200
                changed += 1
        if changed != 1 or a != b:
            raise ValueError("other effective USD camera/light properties differ")
    return {"transform_matrix_atol": 1e-6, "max_transform_matrix_abs_delta": maximum}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", type=Path, help=argparse.SUPPRESS)
    for key in ("work", "episode", "spec", "server-ready", "output", "dependency-exception-policy", "renderer-settings"):
        parser.add_argument("--" + key, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--validate", action="store_true")
    mode.add_argument("--execute", action="store_true")
    parser.add_argument("--warmup", type=int, default=60)
    parser.add_argument("--passes", type=int, default=8)
    parser.add_argument("--max-bytes", type=int, default=1073741824)
    parser.add_argument("--max-frames", type=int, default=10000)
    parser.add_argument("--child-timeout-s", type=int, default=1200)
    args = parser.parse_args()
    import isaac_lab_qualification as qualification
    if args.worker:
        config = read(args.worker)
        ready = qualification.readiness(Path(config["server_ready"]), config["dependency_exception_policy"])
        worker(config, ready, read(args.worker.parent / "binding.json"))
        return 0
    if not (args.validate or args.execute) or any(getattr(args, key) is None for key in (
            "work", "episode", "spec", "server_ready", "output", "renderer_settings")):
        parser.error("explicit mode, work/episode/spec/server-ready/output and original renderer-settings JSON required")
    if any(getattr(args, k) <= 0 for k in ("warmup", "passes", "max_bytes", "max_frames", "child_timeout_s")):
        parser.error("positive operational budgets required")
    config = {k: str(getattr(args, k).resolve()) for k in ("work", "episode", "spec", "server_ready")}
    config["dependency_exception_policy"] = args.dependency_exception_policy
    if args.dependency_exception_policy:
        config["dependency_exception_policy"] = str(args.dependency_exception_policy.resolve())
    ready = qualification.readiness(args.server_ready, args.dependency_exception_policy)
    *_, resolved, pair = load_source(args.work, args.episode, args.spec)
    config["renderer_settings"] = renderer_override(pair["baseline"], read(args.renderer_settings))
    config.update({k: getattr(args, k) for k in ("warmup", "passes", "max_bytes", "max_frames")})
    config["source_pin"] = source_pin(config)
    if args.output.resolve().is_relative_to(args.work.resolve()):
        raise ValueError("diagnostic output must be outside source work; no mutation of source store")
    output = fresh_output(args.output)
    atomic_write_json(output / "plan.json", {"mode": MODE, "source_pin": config["source_pin"],
        "specs": pair, "dataset_admission": "NOT APPLICABLE", "status": "CPU VALIDATED ONLY"})
    if args.execute:
        try:
            execute_pair(config, ready, output, timeout_s=args.child_timeout_s)
        except BaseException as exc:
            atomic_write_json(output / "failure.json", {"mode": MODE, "status": "FAIL",
                "error": str(exc), "traceback": traceback.format_exc(),
                "dataset_admission": "NOT APPLICABLE"})
            raise
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
