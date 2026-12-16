"""Quality-gated contiguous training samples; raw Episode archives remain separate.

Segmentation is read only by the independent gate, never exported as model input.
The caller supplies a saved review receipt; this adapter verifies and re-evaluates
its sealed sources rather than trusting a producer's eligibility flag.
"""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from datafarm.adapters.export.hdf5_episode import episode_arrays, _publish_fresh
from datafarm.adapters.export.hdf5_frames import decode_image
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import sha256_file, sha256_json
from datafarm.task.observation_quality import RECEIPT_SCHEMA, evaluate_observation_quality

SCHEMA = "datafarm.training-sample-hdf5/1"


def verified_receipt(store, receipt_ref, episode_ref):
    """Validate receipt integrity and all deterministic decisions against sources."""
    reference = ArtifactRef.from_dict(receipt_ref)
    if reference.kind != "observation-quality-receipt":
        raise ValueError("observation-quality-receipt reference required")
    receipt = store.load(reference)
    body = {k: v for k, v in receipt.items() if k != "receipt_sha256"}
    if receipt.get("schema") != RECEIPT_SCHEMA or receipt.get("receipt_sha256") != sha256_json(body):
        raise ValueError("quality receipt schema or digest mismatch")
    if receipt.get("episode_ref") != episode_ref:
        raise ValueError("quality receipt Episode binding mismatch")
    actual = evaluate_observation_quality(store, episode_ref, receipt["quality_spec_ref"], receipt["capture_ref"])
    # Time of execution and CLI wrapper hashes differ; decisions and evaluated
    # source/threshold hashes must match exactly. A saved flag alone is insufficient.
    for key in ("episode_sha256", "spec_sha256", "capture_sha256", "task_id", "critical_roles",
                "thresholds", "threshold_sources", "state_action_eligibility", "rgb_eligibility",
                "per_camera_eligibility", "segment_eligibility", "motion_statistics", "camera_statistics",
                "status", "eligible", "reason_codes"):
        if receipt.get(key) != actual.get(key):
            raise ValueError(f"quality receipt re-evaluation mismatch: {key}")
    expected = actual["source_code_hashes"]
    if any(receipt.get("source_code_hashes", {}).get(k) != v for k, v in expected.items()):
        raise ValueError("quality receipt evaluator code hash differs; request a new independent review")
    return receipt


def _passed(decision, name):
    if decision.get("status") != "pass" or decision.get("eligible") is not True:
        raise ValueError(f"{name} not admitted: {decision.get('status')} {decision.get('reason_codes')}")



def _terminal_source(store, camera, episode, episode_ref):
    """Validate the independent endpoint; never substitute a periodic frame."""
    import math
    import numpy as np
    row = camera.get("terminal_frame")
    if not isinstance(row, dict):
        raise ValueError("independent terminal_frame missing")
    n = len(episode["actions"])
    state = episode["state_trace"][-1]
    if (episode["termination"].get("trace_complete") is not True
            or type(row.get("control_step")) is not int or row["control_step"] != n
            or type(row.get("frame_index")) is not int
            or row["frame_index"] != len(camera["frames"])
            or row.get("time_s") != state["time_s"]
            or row.get("state_sha256") != sha256_json(state)):
        raise ValueError("terminal source clock/state/index mismatch")
    pose = row.get("T_world_camera", {})
    values = pose.get("position_m", []) + pose.get("quaternion_xyzw", [])
    if (len(pose.get("position_m", [])) != 3 or len(pose.get("quaternion_xyzw", [])) != 4
            or not all(type(v) in (int, float) and math.isfinite(v) for v in values)
            or not math.isclose(math.hypot(*pose["quaternion_xyzw"]), 1., abs_tol=1e-6)):
        raise ValueError("terminal extrinsic invalid")
    for key, expected in (("episode_ref", episode_ref), ("scene_ref", episode["setup"]["scene_ref"]),
                          ("intrinsics_ref", camera["intrinsics_ref"]), ("event_kind", "terminal")):
        if row.get(key) != expected:
            raise ValueError("terminal binding mismatch: " + key)
    seg = row.get("segmentation", {})
    if set(seg) != {"ref", "mapping_ref"}:
        raise ValueError("terminal segmentation binding missing")
    mapping = store.load(ArtifactRef.from_dict(seg["mapping_ref"]))
    for key in ("frame_index", "control_step", "time_s", "state_sha256"):
        if mapping.get(key) != row[key]:
            raise ValueError("terminal segmentation clock mismatch")
    for key, expected in (("episode_ref", episode_ref), ("scene_ref", episode["setup"]["scene_ref"])):
        if mapping.get(key) != expected:
            raise ValueError("terminal segmentation source mismatch")
    for key in ("camera_id", "view_id", "variant_id"):
        if mapping.get(key) != camera[key]:
            raise ValueError("terminal segmentation camera mismatch")
    from io import BytesIO
    labels = np.load(BytesIO(store.load_bytes(ArtifactRef.from_dict(seg["ref"]))), allow_pickle=False)
    calibration = store.load(ArtifactRef.from_dict(camera["intrinsics_ref"]))
    if labels.shape != (calibration["height"], calibration["width"]) or labels.dtype.kind not in "iu" or (labels < 0).any():
        raise ValueError("terminal segmentation shape/dtype mismatch")
    if mapping.get("reliable") is not True:
        raise ValueError("terminal segmentation mapping unreliable")
    known = {r["object_id"] for r in mapping.get("labels", [])} | set(mapping.get("background_ids", []))
    if set(np.unique(labels).tolist()) - known:
        raise ValueError("terminal segmentation IDs unmapped")
    decode_image(store, row["rgb_ref"], "rgb", calibration)
    return row


def _write_terminal(group, store, row, calibration, frames, episode):
    import h5py
    import numpy as np
    terminal = group.create_group("terminal")
    group.attrs["terminal_coverage"] = "complete"
    for key in ("frame_index", "control_step", "time_s"):
        terminal.create_dataset(key, data=row[key])
    terminal.attrs["state_sha256"] = row["state_sha256"]
    terminal.attrs["rgb_ref"] = json.dumps(row["rgb_ref"])
    terminal.attrs["segmentation"] = json.dumps(row["segmentation"])
    terminal.attrs["mode"] = "independent_online_terminal"
    terminal.create_dataset("T_world_camera", data=np.asarray(
        row["T_world_camera"]["position_m"] + row["T_world_camera"]["quaternion_xyzw"], dtype=np.float64))
    terminal.create_dataset("rgb", data=decode_image(store, row["rgb_ref"], "rgb", calibration), compression="lzf")
    # Periodic pixels stay intact, even when the terminal clock coincides.
    # Reuse the existing tail interval semantics; endpoint kind records which
    # independently captured observation closes the last nonempty interval.
    from datafarm.render.terminal_capture import observation_intervals
    steps = [f["control_step"] for f in frames]
    offset = steps[0]
    intervals = observation_intervals([s - offset for s in steps], row["control_step"] - offset)
    for interval in intervals:
        interval["start_step"] += offset
        interval["end_step"] += offset
    mapping = group.create_group("observation_intervals")
    for key in ("start_step", "end_step", "start_index", "end_index"):
        mapping.create_dataset(key, data=np.asarray([r[key] for r in intervals], dtype=np.int64))
    for key in ("start_kind", "end_kind"):
        mapping.create_dataset(key, data=np.asarray([r[key] for r in intervals], dtype=h5py.string_dtype("utf-8")))
    for key, step in (("start_time_s", "start_step"), ("end_time_s", "end_step")):
        mapping.create_dataset(key, data=np.asarray([episode["state_trace"][r[step]]["time_s"] for r in intervals], dtype=np.float64))


def write_training_sample(store, episode_ref, receipt_ref, output, *, modalities=("state_action", "rgb"),
                          camera_ids=(), segment=None):
    """Write only an explicitly admitted full Episode or one contiguous segment.

    segment is exactly (start_step, end_step), half-open actions. State and RGB
    keep original source control steps/timestamps. Context remains contiguous and
    training_action_mask identifies core actions. No stitching or resampling.
    """
    import h5py
    import numpy as np

    output = Path(output)
    if output.exists():
        raise FileExistsError("training samples never overwrite")
    if not modalities or len(set(modalities)) != len(modalities) or set(modalities) - {"state_action", "rgb"}:
        raise ValueError("explicit distinct state_action/rgb modalities required")
    if "rgb" in modalities and "state_action" not in modalities:
        raise ValueError("RGB training samples require their State-Action context")
    if camera_ids and "rgb" not in modalities:
        raise ValueError("camera selection requires RGB modality")
    if isinstance(camera_ids, (str, bytes)) or len(set(camera_ids)) != len(camera_ids):
        raise ValueError("camera_ids must be distinct")
    receipt = verified_receipt(store, receipt_ref, episode_ref)
    episode = store.document(ArtifactRef.from_dict(episode_ref)).payload
    n = len(episode["actions"])
    start, end = 0, n
    decision = receipt
    if segment is not None:
        if (not isinstance(segment, (list, tuple)) or len(segment) != 2
                or any(type(v) is not int for v in segment) or not 0 <= segment[0] < segment[1] <= n):
            raise ValueError("segment must be one bounded contiguous half-open action interval")
        start, end = segment
        matches = [s for s in receipt["segment_eligibility"] if (s["start_step"], s["end_step"]) == (start, end)]
        if len(matches) != 1:
            raise ValueError("segment must exactly match an independently evaluated interval")
        decision = matches[0]
    _passed(decision["state_action_eligibility"], "State-Action")
    context_start = decision.get("context_start_step", start)
    context_end = decision.get("context_end_step", end)
    if not 0 <= context_start <= start < end <= context_end <= n:
        raise ValueError("invalid contiguous context boundaries")
    selected = []
    if "rgb" in modalities:
        _passed(decision["rgb_eligibility"], "RGB")
        per_camera = decision["per_camera_eligibility"]
        from datafarm.task.observation_quality import evaluate_camera_selection
        reliable = {c["camera_id"] for c in receipt["camera_statistics"]
                    if c["alignment"]["status"] == "pass"}
        if camera_ids:
            if set(camera_ids) - reliable:
                raise ValueError("requested camera not independently admitted: capture alignment")
            selection = list(camera_ids)
        else:
            selection = [c["camera_id"] for c in per_camera if c["status"] == "pass" and c["eligible"] is True]
        def evaluate_selection(ids):
            return evaluate_camera_selection(receipt, episode, ids, start_step=context_start,
                end_step=context_end, require_endpoints=True, segment=segment is not None)
        selection_result = evaluate_selection(selection)
        if not camera_ids and selection_result["rgb_eligibility"]["status"] != "pass":
            # Complementary reliable views may jointly cover the task even when
            # neither observes every operation. Preserve the entire evidence set.
            selection = sorted(reliable)
            selection_result = evaluate_selection(selection)
        _passed(selection_result["rgb_eligibility"], "requested camera not independently admitted; selected-set RGB")
        eligible = [c for c in per_camera if c["camera_id"] in selection]
        capture = store.load(ArtifactRef.from_dict(receipt["capture_ref"]))
        for c in eligible:
            key = tuple(c[k] for k in ("camera_id", "view_id", "variant_id"))
            matches = [v for v in capture["cameras"] if tuple(v[k] for k in
                       ("camera_id", "view_id", "variant_id")) == key]
            if len(matches) != 1:
                raise ValueError("capture stream identity is ambiguous")
            # Group membership comes from the verified authoritative receipt,
            # never the optional producer echo. Selection has already excluded
            # every member of a broken group, even if just one was requested.
            camera = {**matches[0], "sync_group": c.get("sync_group", "")}
            _terminal_source(store, camera, episode, episode_ref)
            frames = [f for f in camera["frames"] if context_start <= f["control_step"] <= context_end]
            if not frames or frames[0]["control_step"] != context_start or (frames[-1]["control_step"] != context_end and context_end != n):
                raise ValueError("segment endpoint observations missing; no copied frames")
            selected.append((camera, frames))
    arrays = episode_arrays(episode)
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, prefix=output.name + ".", suffix=".partial", delete=False) as file:
        temporary = Path(file.name)
    try:
        with h5py.File(temporary, "w") as handle:
            meta = handle.create_group("meta")
            for key, value in arrays["attrs"].items():
                meta.attrs[key] = value
            meta.attrs["export_schema"] = SCHEMA
            meta.attrs["data_origin"] = "simulation_synthetic_not_real_ready"
            meta.attrs["episode_ref"] = json.dumps(episode_ref)
            meta.attrs["quality_receipt_ref"] = json.dumps(receipt_ref)
            meta.attrs["source_action_interval"] = json.dumps([start, end])
            meta.attrs["source_context_interval"] = json.dumps([context_start, context_end])
            meta.attrs["modalities"] = json.dumps(list(modalities))
            if "rgb" in modalities:
                meta.attrs["selected_camera_quality"] = json.dumps(selection_result)
            meta.attrs["camera_sync_groups"] = json.dumps(
                {c["camera_id"]: c["sync_group"] for c, _ in selected})
            meta.attrs["segmentation_exported"] = False
            shapes = {}
            for path, (rows, dtype) in arrays["datasets"].items():
                if path.startswith(("state/", "contacts/")):
                    rows = rows[context_start:context_end + 1]
                elif path.startswith("action/"):
                    rows = rows[context_start:context_end]
                elif path == "events/records":
                    rows = [row for row in rows if context_start <= json.loads(row)["control_step"] <= context_end]
                value = np.asarray(rows, dtype=h5py.string_dtype("utf-8") if dtype == "utf8" else dtype)
                handle.create_dataset(path, data=value)
                shapes[path] = list(value.shape)
            handle.create_dataset("action/training_mask", data=np.asarray(
                [start <= i < end for i in range(context_start, context_end)], dtype=bool))
            for camera, frames in selected:
                base = f"frames/{camera['camera_id']}/{camera['variant_id']}"
                group = handle.create_group(base)
                group.attrs["view_id"] = camera["view_id"]
                group.attrs["sync_group"] = camera["sync_group"]
                group.attrs["rgb_source"] = "raw_capture_pixels"
                calibration = store.load(ArtifactRef.from_dict(camera["intrinsics_ref"]))
                group.attrs["intrinsics_ref"] = json.dumps(camera["intrinsics_ref"])
                group.attrs["extrinsics_ref"] = json.dumps(camera["extrinsics_ref"])
                group.attrs["intrinsics"] = json.dumps(calibration)
                extrinsics = store.load(ArtifactRef.from_dict(camera["extrinsics_ref"]))["frames"]
                poses = {f["control_step"]: f["T_world_camera"] for f in extrinsics}
                for key in ("frame_index", "control_step", "time_s"):
                    group.create_dataset(key, data=np.asarray([f[key] for f in frames],
                        dtype=np.float64 if key == "time_s" else np.int64))
                group.create_dataset("state_sha256", data=np.asarray([f["state_sha256"] for f in frames],
                                     dtype=h5py.string_dtype("utf-8")))
                group.create_dataset("rgb_frame_refs", data=np.asarray([json.dumps(f["rgb_ref"]) for f in frames],
                                     dtype=h5py.string_dtype("utf-8")))
                group.create_dataset("T_world_camera", data=np.asarray([
                    poses[f["control_step"]]["position_m"] + poses[f["control_step"]]["quaternion_xyzw"]
                    for f in frames], dtype=np.float64))
                rgb = group.create_dataset("rgb", shape=(len(frames), calibration["height"], calibration["width"], 3),
                                           dtype=np.uint8, compression="lzf")
                for i, frame in enumerate(frames):
                    rgb[i] = decode_image(store, frame["rgb_ref"], "rgb", calibration)
                group.create_dataset("action_interval_steps", data=np.asarray([
                    [a["control_step"], b["control_step"]] for a, b in zip(frames, frames[1:])], dtype=np.int64).reshape(-1, 2))
                if context_end == n:
                    _write_terminal(group, store, camera["terminal_frame"], calibration, frames, episode)
                shapes[base + "/rgb"] = list(rgb.shape)
            handle.flush()
        report = {"schema": SCHEMA, "path": str(output.resolve()), "sha256": sha256_file(temporary),
                  "episode_ref": episode_ref, "quality_receipt_ref": receipt_ref,
                  "source_action_interval": [start, end], "source_context_interval": [context_start, context_end],
                  "modalities": list(modalities), "camera_ids": [c["camera_id"] for c, _ in selected],
                  "datasets": shapes, "data_origin": "simulation_synthetic_not_real_ready"}
        _publish_fresh(temporary, output)
        return report
    finally:
        temporary.unlink(missing_ok=True)
