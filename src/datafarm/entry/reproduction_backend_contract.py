"""Read-only dual-backend contract inventory and explicitly scoped Episode/HDF5 readback.

No simulator, model service or renderer is started here. Fixture readback remains fixture
validation; a single backend report never grants cross-backend or task readiness.
"""
from __future__ import annotations

import argparse
import ast
import json
from pathlib import Path

from datafarm.adapters.export.hdf5_episode import episode_arrays
from datafarm.expert.episode import validate_episode
from datafarm.ir import scene_graph
from datafarm.judge.episode_input import project_episode
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import sha256_file
from datafarm.kernel.store import ArtifactStore

SCHEMA = "datafarm.reproduction-backend-contract/1"
SOURCE_PORTS = {
    "src/datafarm/adapters/sim/mujoco_runtime.py": {"NativeScene": {"reset", "observe", "snapshot", "step", "hold", "capabilities", "move_tcp", "move_gripper", "project_target"}},
    "src/datafarm/adapters/sim/isaac_control.py": {"IsaacControlHost": {"observe", "step", "hold", "joint_speed_limit"}},
    "src/datafarm/simulation/isaac_robot.py": {"IsaacRobotAPI": {"observe", "capabilities", "set_joint_targets", "set_gripper"}},
    "src/datafarm/adapters/sim/scene_measurements.py": {"SceneMeasurements": {"snapshot", "project_target"}},
}
MATRIX = [
    {"module": "Scene", "shared": "datafarm.scene-graph/1; SI/world; content-addressed assets/runtime/checks", "specific": "Isaac USD/asset bundle vs native converted MJCF/package bundle; backend pins not interchangeable", "sources": ["src/datafarm/ir/scene_graph.py", "src/datafarm/adapters/sim/scene_runtime.py", "src/datafarm/entry/native_scene_rollout.py"]},
    {"module": "Robot API", "shared": "Source-bound joints/TCP/gripper, measured q/dq; target staging is not motion success", "specific": "Isaac runtime drive/limit tensor readback; MuJoCo named joints/actuators and URDF speed limits", "sources": ["src/datafarm/simulation/isaac_robot.py", "src/datafarm/adapters/sim/mujoco_runtime.py", "src/datafarm/simulation/tcp_control.py"]},
    {"module": "Expert", "shared": "Existing run(actions), bounded broker guest; source/freeze/seed authorization independent of model vendor", "specific": "Backend-specific trusted factory must match actual SceneGraph/runtime; explicit acknowledged PRoot is weak isolation, never an implicit bwrap fallback", "sources": ["src/datafarm/entry/scene_job.py", "src/datafarm/expert/rollout.py"]},
    {"module": "Simulation", "shared": "Host-owned reset/step; control_step/time; unknown step outcome forbids retry", "specific": "Native DT=1/120, 8 physics substeps; Isaac uses simulation dt and explicit qualified solver settings", "sources": ["src/datafarm/adapters/sim/mujoco_runtime.py", "src/datafarm/adapters/sim/isaac_control.py", "src/datafarm/adapters/sim/scene_runtime.py"]},
    {"module": "Observation", "shared": "Exact measured state shape, SI/world, quaternion_xyzw, per-entity joints/links", "specific": "Full scene measurements need explicit Isaac scene+measurement ports; API-only observe is not a complete Episode", "sources": ["src/datafarm/ir/episode_state.py", "src/datafarm/adapters/sim/scene_measurements.py"]},
    {"module": "Action", "shared": "requested_joint_targets vs applied_joint_targets/actuator_readback; interval [k,k+1]", "specific": "Position drives/IK implementation differ; neither backend claims collision-checked planning", "sources": ["src/datafarm/expert/episode.py", "src/datafarm/simulation/tcp_control.py"]},
    {"module": "Contact", "shared": "cycle_end_snapshot; unavailable rows=null; coverage explicit; no force/normal claim", "specific": "Native full detected contacts at cycle end; Isaac nacon/naconmax proof may be truncated or query unavailable. End snapshot does NOT establish solver-substep coverage", "sources": ["src/datafarm/ir/episode_state.py", "src/datafarm/adapters/sim/isaac_scene.py", "src/datafarm/kernel/episode_measurements.py"]},
    {"module": "Episode", "shared": "measured-scene-episode/1; N actions/N+1 states for complete trace; recorder judgement/replay unverified", "specific": "Source module hashes/backend/runtime must be checked for each actual capture; old Episode not auto-upgraded", "sources": ["src/datafarm/expert/episode.py"]},
    {"module": "Camera", "shared": "Explicit view/variant/camera identity, OpenCV optical extrinsics and source-step frame mapping", "specific": "Native EGL vs Isaac RTX/NewtonWarp. Geometry projection does not test occlusion; render only writes source states, not physics action replay", "sources": ["src/datafarm/ir/render_spec.py", "src/datafarm/adapters/render/isaac/playback.py", "tools/render_native_mujoco.py"]},
    {"module": "Judge", "shared": "judge-episode/1 projection + frozen task-contract observation/source binding; available evidence only", "specific": "Geometry/substep channels optional, must be complete and source-bound; missing evidence is not success or zero contact", "sources": ["src/datafarm/judge/episode_input.py", "src/datafarm/judge/contract_binding.py"]},
    {"module": "HDF5", "shared": "datafarm.episode-hdf5/1 states/actions; /2 adds RGB uint8, float64 state/time/extrinsics, int64 intervals", "specific": "Offline Native/Isaac export selects arbitrary physical/virtual cameras with explicit variants and optional sync groups; raw PNGs stay exact, legacy video is lossy. Offline image sampling requires 120Hz source clock; online capture is separately validated", "sources": ["src/datafarm/adapters/export/hdf5_episode.py", "src/datafarm/adapters/export/hdf5_frames.py"]},
]


def static_contract(root: Path) -> dict:
    """AST/source presence inspection only; never a physical compatibility proof."""
    root = Path(root)
    results = []
    paths = sorted(set(SOURCE_PORTS) | {p for row in MATRIX for p in row["sources"]})
    for name in paths:
        path = root / name
        row = {"path": name, "status": "PASS"}
        try:
            tree = ast.parse(path.read_text(encoding="utf-8-sig"))
            row["sha256"] = sha256_file(path)
            for cls, ports in SOURCE_PORTS.get(name, {}).items():
                found = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls), None)
                methods = {n.name for n in found.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))} if found else set()
                missing = sorted(ports - methods)
                if missing:
                    raise ValueError(f"{cls} missing ports: {missing}")
        except (OSError, SyntaxError, ValueError) as exc:
            row.update(status="FAIL", reason=str(exc))
        results.append(row)
    return {"schema": SCHEMA, "evidence_type": "Static Verification", "status": "PASS" if all(r["status"] == "PASS" for r in results) else "FAIL", "sources": results, "matrix": MATRIX, "dynamic": {"mujoco_native": "NOT EXECUTED", "isaaclab": "NOT EXECUTED"}, "boundary": "AST/source checks do not establish simulator, Judge, rendering, isolation or cross-backend runtime compatibility"}


def audit_payload(payload: dict) -> dict:
    """Use existing validators/projection, without executing a Judge."""
    episode = validate_episode(payload)
    projected = project_episode(episode)
    contact = episode["contacts"]
    measurement = episode.get("episode_measurements")
    return {"profile": episode["profile"], "states": len(episode["state_trace"]), "actions": len(episode["actions"]), "trace_complete": episode["termination"]["trace_complete"], "termination": episode["termination"]["status"], "judge_projection": projected["schema_version"], "judge_evaluation": "NOT EXECUTED", "contact_availability": sorted({r["availability"] for r in contact}), "contact_coverage": sorted({r["coverage"] for r in contact}), "solver_measurements": "ABSENT" if measurement is None else {"coverage": measurement.get("coverage"), "configured_substeps": measurement.get("configured_substeps")}, "raw_judgement": episode["judgement"], "raw_replay": episode["replay"]}


def _audit_self_contained_hdf5(handle) -> None:
    """Inspect links/storage without following links or reading attributes/dataset values."""
    import h5py

    active, complete = set(), set()
    # Enter/leave markers distinguish a real hard-link cycle from an acyclic alias.
    pending = [(handle, "/", False)]
    while pending:
        group, path, leaving = pending.pop()
        identity = h5py.h5o.get_info(group.id).addr
        if leaving:
            active.remove(identity)
            complete.add(identity)
            continue
        if identity in active:
            raise ValueError(f"{path}: HDF5 group cycle is not a self-contained export")
        if identity in complete:
            continue
        active.add(identity)
        pending.append((group, path, True))
        children = []
        for name in group:
            child_path = path.rstrip("/") + "/" + name
            # Names are direct children, never paths with unaudited intermediate links.
            link = group.get(name, getlink=True)
            if not isinstance(link, h5py.HardLink):
                kind = type(link).__name__
                raise ValueError(f"{child_path}: HDF5 {kind} is not a self-contained export")
            obj = group[name]  # Only the checked same-file hard link may be opened.
            if isinstance(obj, h5py.Group):
                children.append((obj, child_path, False))
            elif isinstance(obj, h5py.Dataset):
                properties = obj.id.get_create_plist()
                try:
                    if properties.get_external_count():
                        raise ValueError(f"{child_path}: HDF5 external raw storage is not a self-contained export")
                    if properties.get_layout() == h5py.h5d.VIRTUAL:
                        raise ValueError(f"{child_path}: HDF5 virtual dataset is not a self-contained export")
                finally:
                    properties.close()
        pending.extend(reversed(children))


def _audit_terminal_frames(group, payload, steps, row):
    """Audit separate terminal datasets and the complete observation/action tail.

    This checks stored self-consistency only; source PNG/depth pixels and measured
    camera binding are authenticated separately by ``audit_source_images``.
    """
    import h5py
    import numpy as np
    from datafarm.render.terminal_capture import observation_intervals

    label = group.name
    if group.attrs.get("terminal_coverage") != "complete" or "terminal" not in group:
        raise ValueError(f"{label}: terminal capture missing/incomplete")
    terminal = group["terminal"]
    if not isinstance(terminal, h5py.Group):
        raise ValueError(f"{label}: terminal must be a group")

    def numeric(parent, key, expected, dtype):
        if key not in parent or not isinstance(parent[key], h5py.Dataset):
            raise ValueError(f"{label}: terminal/action mapping dataset missing: {key}")
        dataset = parent[key]
        expected = np.asarray(expected, dtype=dtype)
        # [()] supports scalar terminal step/time as well as mapping arrays.
        if dataset.dtype != expected.dtype or dataset.shape != expected.shape or not np.array_equal(dataset[()], expected):
            raise ValueError(f"{label}: terminal/action mapping differs: {key}")

    last = len(payload["actions"])
    if not payload["termination"]["trace_complete"] or payload["state_trace"][-1]["control_step"] != last:
        raise ValueError(f"{label}: terminal requires a complete Episode")
    numeric(terminal, "control_step", last, "int64")
    numeric(terminal, "time_s", payload["state_trace"][-1]["time_s"], "float64")
    expected_pose = row["T_world_camera"]["position_m"] + row["T_world_camera"]["quaternion_xyzw"]
    numeric(terminal, "T_world_camera", expected_pose, "float64")
    if (terminal.attrs.get("capture_status") != "ok" or
            terminal.attrs.get("state_sha256") != row["state_sha256"] or
            terminal.attrs.get("mode") != "offline_terminal_event_recorded_state_replay"):
        raise ValueError(f"{label}: terminal capture status/state/mode differs")
    for modality, reference in row["images"].items():
        if modality not in terminal or not isinstance(terminal[modality], h5py.Dataset):
            raise ValueError(f"{label}: terminal {modality} missing")
        if json.loads(terminal.attrs.get(modality + "_ref", "null")) != reference:
            raise ValueError(f"{label}: terminal {modality} reference differs")
        image = terminal[modality]
        expected_shape = group["rgb"].shape[1:] if modality == "rgb" else group["rgb"].shape[1:3]
        if image.shape != expected_shape or (modality == "rgb" and image.dtype != np.dtype("uint8")):
            raise ValueError(f"{label}: terminal {modality} shape/dtype differs")
        if modality == "depth":
            values = image[()]
            if image.dtype.kind != "f" or not np.isfinite(values).all() or (values < 0).any():
                raise ValueError(f"{label}: terminal depth invalid")
    if {k for k in ("rgb", "depth") if k in terminal} != set(row["images"]):
        raise ValueError(f"{label}: terminal modalities differ")
    if "observation_intervals" not in group or not isinstance(group["observation_intervals"], h5py.Group):
        raise ValueError(f"{label}: terminal observation/action tail mapping missing")
    mapping = group["observation_intervals"]
    intervals = observation_intervals(steps.tolist(), last)
    for key in ("start_step", "end_step", "start_index", "end_index"):
        numeric(mapping, key, [i[key] for i in intervals], "int64")
    for key in ("start_kind", "end_kind"):
        if key not in mapping or not isinstance(mapping[key], h5py.Dataset) or h5py.check_string_dtype(mapping[key].dtype) is None:
            raise ValueError(f"{label}: terminal/action mapping missing/invalid: {key}")
        if mapping[key].shape != (len(intervals),) or mapping[key].asstr()[()].tolist() != [i[key] for i in intervals]:
            raise ValueError(f"{label}: terminal/action mapping differs: {key}")
    for key, step_key in (("start_time_s", "start_step"), ("end_time_s", "end_step")):
        numeric(mapping, key, [payload["state_trace"][i[step_key]]["time_s"] for i in intervals], "float64")


def audit_hdf5(payload: dict, path: Path, reference: dict) -> dict:
    """Actual readback of all shared numeric/text datasets and image timing, not visual QA."""
    import h5py
    import numpy as np

    arrays = episode_arrays(payload)
    checked, streams = [], []
    with h5py.File(path, "r") as handle:
        _audit_self_contained_hdf5(handle)
        if json.loads(handle["meta"].attrs["episode_ref"]) != reference:
            raise ValueError("HDF5 Episode reference differs")
        for name, (rows, dtype) in arrays["datasets"].items():
            dataset = handle[name]
            if dtype == "utf8":
                if dataset.asstr()[:].tolist() != rows:
                    raise ValueError(f"{name}: text differs")
            else:
                expected = np.asarray(rows, dtype=dtype)
                if dataset.dtype != expected.dtype or not np.array_equal(dataset[:], expected, equal_nan=True):
                    raise ValueError(f"{name}: dtype/values differ")
            checked.append(name)
        for name, value in arrays["attrs"].items():
            if name != "export_schema" and handle["meta"].attrs[name] != value:
                raise ValueError(f"HDF5 metadata differs: {name}")
        capture_raw = handle["meta"].attrs.get("terminal_capture", "")
        capture = json.loads(capture_raw) if capture_raw else None
        completeness = handle["meta"].attrs.get("image_completeness")
        if completeness not in (None, "unknown_legacy", "complete"):
            raise ValueError("HDF5 image completeness invalid")
        if capture is not None:
            from datafarm.ir.render_spec import validate_terminal_capture
            from datafarm.render.terminal_capture import source_event
            if not isinstance(capture, dict) or capture.get("status") != "complete" or completeness != "complete":
                raise ValueError("HDF5 terminal capture metadata incomplete")
            # Without the ArtifactStore this is a consistency check, not source
            # authentication. The source-image audit compares the real manifest.
            validate_terminal_capture(capture, {
                "episode": reference, "scene_graph": payload["setup"]["scene_ref"],
                "render_spec": capture["render_spec"],
                "streams": [{"variant_id": r["variant_id"], "camera_id": r["camera_id"],
                             "intrinsics": r["intrinsics"]} for r in capture["views"]],
            })
            event, origin = source_event(payload, allow_legacy=capture["event_origin"] == "legacy_derived")
            if capture["event"] != event or capture["event_origin"] != origin:
                raise ValueError("HDF5 terminal event differs from source Episode")
            terminal_rows = {(r["camera_id"], r["variant_id"]): r for r in capture["views"]}
        else:
            terminal_rows = {}
            if completeness == "complete":
                raise ValueError("HDF5 terminal capture metadata missing")
        sync_clocks = {}
        rgb_sources = {}
        sync_groups = {}
        def visit(name, group):
            # Only camera/variant groups are periodic streams. A nested
            # terminal group has a 3-D RGB and scalar control_step/time_s.
            if len(name.split("/")) != 2 or not isinstance(group, h5py.Group):
                return
            if "rgb" not in group:
                raise ValueError(f"{name}: periodic RGB missing")
            rgb = group["rgb"]
            steps = group["control_step"][:]
            if steps.ndim != 1:
                raise ValueError(f"{name}: invalid frame source steps")
            count = len(steps)
            if count == 0 or steps.dtype != np.dtype("int64") or not np.all(np.diff(steps) > 0) or not np.all((steps >= 0) & (steps < len(payload["state_trace"]))):
                raise ValueError(f"{name}: invalid frame source steps")
            if rgb.dtype != np.dtype("uint8") or len(rgb.shape) != 4 or rgb.shape[0] != count or rgb.shape[-1] != 3 or min(rgb.shape[1:3]) <= 0:
                raise ValueError(f"{name}: invalid RGB shape/dtype")
            if group["frame_index"].dtype != np.dtype("int64") or not np.array_equal(group["frame_index"][:], np.arange(count, dtype=np.int64)):
                raise ValueError(f"{name}: frame index gap")
            expected_time = np.asarray([payload["state_trace"][int(s)]["time_s"] for s in steps], dtype="float64")
            if group["time_s"].dtype != np.dtype("float64") or not np.array_equal(group["time_s"][:], expected_time):
                raise ValueError(f"{name}: frame time differs")
            expected_intervals = np.asarray(list(zip(steps[:-1], steps[1:], strict=True)), dtype="int64").reshape(-1, 2)
            if group["action_interval_steps"].dtype != np.dtype("int64") or not np.array_equal(group["action_interval_steps"][:], expected_intervals):
                raise ValueError(f"{name}: action intervals differ")
            extrinsics = group["T_world_camera"][:]
            if group.attrs["camera_convention"] != "opencv" or extrinsics.dtype != np.dtype("float64") or extrinsics.shape != (count, 7) or not np.isfinite(extrinsics).all():
                raise ValueError(f"{name}: camera convention/extrinsics invalid")
            if not np.allclose(np.linalg.norm(extrinsics[:, 3:], axis=1), 1, rtol=0, atol=1e-6):
                raise ValueError(f"{name}: camera quaternion invalid")
            sync_group = group.attrs.get("sync_group", "")
            if sync_group:
                from datafarm.ir.common import identifier
                identifier(sync_group, "HDF5 sync_group")
                clock = (steps.tolist(), group.attrs.get("fps"))
                if sync_group in sync_clocks and sync_clocks[sync_group] != clock:
                    raise ValueError(f"{name}: explicit sync group clocks differ")
                sync_clocks[sync_group] = clock
            sync_groups[name.split("/")[0]] = sync_group or None
            rgb_source = group.attrs.get("rgb_source", "legacy_decoded_mp4")
            if rgb_source not in ("raw_png", "legacy_decoded_mp4"):
                raise ValueError(f"{name}: invalid RGB source")
            rgb_sources[name.split("/")[0]] = rgb_source
            if rgb_source == "raw_png":
                refs = group.get("rgb_frame_refs")
                if (not isinstance(refs, h5py.Dataset) or refs.shape != (count,) or
                        h5py.check_string_dtype(refs.dtype) is None):
                    raise ValueError(f"{name}: raw RGB frame references missing/invalid")
                from datafarm.ir.common import ref
                for text in refs.asstr()[()]:
                    reference_value = json.loads(text)
                    ref(reference_value, "HDF5 raw RGB reference")
                    artifact = ArtifactRef.from_dict(reference_value)
                    if artifact.media_type != "image/png":
                        raise ValueError(f"{name}: raw RGB reference must be PNG")
                if group.attrs.get("rgb_fidelity") != "exact_source_pixels":
                    raise ValueError(f"{name}: raw RGB fidelity differs")
            elif "rgb_frame_refs" in group:
                raise ValueError(f"{name}: legacy video has unexpected raw RGB references")
            row = terminal_rows.get(tuple(name.split("/")))
            marked_terminal = (group.attrs.get("terminal_coverage") not in (None, "unknown_legacy") or
                               "terminal" in group or "observation_intervals" in group)
            if capture is not None or marked_terminal:
                if row is None:
                    raise ValueError(f"{name}: terminal capture metadata/selected view missing")
                _audit_terminal_frames(group, payload, steps, row)
            streams.append({"path": name, "frames": count, "rgb_shape": list(rgb.shape), "source_timing": "PASS", "terminal_timing_and_action_tail": "PASS" if row is not None else "UNKNOWN LEGACY", "camera_pose_shape": "PASS", "image_content": "NOT EVALUATED", "camera_binding_to_render_manifest": "NOT EVALUATED"})
        if "frames" in handle:
            handle["frames"].visititems(visit)
        for key, values in (("camera_sync_groups", sync_groups), ("camera_rgb_sources", rgb_sources)):
            if key in handle["meta"].attrs and json.loads(handle["meta"].attrs[key]) != values:
                raise ValueError(f"HDF5 {key} differs from selected streams")
        if capture is not None:
            variants = json.loads(handle["meta"].attrs.get("render_variants", "null"))
            actual = {tuple(s["path"].split("/")) for s in streams}
            if not actual <= set(terminal_rows) or variants != dict(actual):
                raise ValueError("HDF5 terminal selected camera/variant coverage differs")
        schema = handle["meta"].attrs["export_schema"]
        if schema not in ("datafarm.episode-hdf5/1", "datafarm.episode-hdf5/2") or bool(streams) != (schema == "datafarm.episode-hdf5/2"):
            raise ValueError("HDF5 export schema/streams inconsistent")
    return {"status": "PASS", "sha256": sha256_file(path), "schema": schema, "datasets_checked": checked, "streams": streams, "boundary": "State/action bit-exact readback and stored image timing only; no pixel decode, visibility, replay execution or independent Judge evaluation"}


def readback(store_root: Path, episode_ref_path: Path, hdf5: Path | None, *, evidence_type: str) -> dict:
    root = Path(store_root)
    if not root.is_dir():
        raise ValueError("existing ArtifactStore required; readback does not create a store")
    reference = json.loads(Path(episode_ref_path).read_text(encoding="utf-8-sig"))
    reference = reference.get("episode_ref", reference)
    artifact = ArtifactRef.from_dict(reference)
    if artifact.kind != "episode-ir":
        raise ValueError("episode-ir reference required")
    store = ArtifactStore(root)
    payload = store.document(artifact).payload
    result = audit_payload(payload)
    graph = store.load(ArtifactRef.from_dict(payload["setup"]["scene_ref"]))
    scene_graph.validate(graph)
    if set(payload["setup"]["node_ids"]) != {n["node_id"] for n in graph["nodes"]}:
        raise ValueError("Episode/SceneGraph node coverage differs")
    result.update(schema=SCHEMA, status="PASS", evidence_type=evidence_type, backend=graph["backend"], episode_sha256=artifact.sha256, scene_sha256=payload["setup"]["scene_ref"]["sha256"], source_sha256=payload["setup"]["source_sha256"], current_runtime="NOT EXECUTED", cross_backend="NOT EXECUTED")
    if hdf5 is not None:
        result["hdf5"] = audit_hdf5(payload, hdf5, reference)
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    static = sub.add_parser("static")
    static.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    dynamic = sub.add_parser("readback")
    dynamic.add_argument("--store", type=Path, required=True)
    dynamic.add_argument("--episode-ref", type=Path, required=True)
    dynamic.add_argument("--hdf5", type=Path)
    dynamic.add_argument("--evidence-type", choices=("fixture", "historical-smoke-readback", "current-smoke-readback"), required=True)
    args = parser.parse_args(argv)
    try:
        result = static_contract(args.root) if args.command == "static" else readback(args.store, args.episode_ref, args.hdf5, evidence_type=args.evidence_type)
        print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False))
        return 0 if result["status"] == "PASS" else 2
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, ImportError) as exc:
        print(json.dumps({"schema": SCHEMA, "status": "FAIL", "reason_type": type(exc).__name__, "reason": str(exc)}, indent=2))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())


