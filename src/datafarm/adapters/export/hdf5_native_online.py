"""Standalone same-host native RGB -> fresh, source-bound synthetic HDF5.

Not an offline RenderManifest, replay certificate, depth stream or admission.
Hashes authenticate supplied bytes/consistency, not the honesty of a producer
with write access to all evidence. No simulator or renderer is invoked here.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from io import BytesIO
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from datafarm.adapters.export.hdf5_episode import _json, _publish_fresh, write_episode_hdf5
from datafarm.expert.episode import validate_episode
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import is_sha256, sha256_bytes, sha256_file, sha256_json
from datafarm.render.native_online_capture import HOST_CLOCK, MODE, SCHEMA, camera_world, validate_request
from datafarm.render.terminal_capture import source_event

EXPORT_SCHEMA = "datafarm.native-online-hdf5/1"


def _check(condition, message):
    if not condition:
        raise ValueError("native online export: " + message)


def _same(actual, expected, label):
    _check(sha256_json(actual) == sha256_json(expected), label + " mismatch")


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _stamp(value):
    _check(isinstance(value, dict), "host stamp missing")
    for key in ("monotonic_ns", "unix_time_ns", "pid"):
        _check(type(value.get(key)) is int and value[key] >= 0, "invalid host " + key)
    _check(value["pid"] > 0, "host pid missing")
    utc = value.get("utc")
    _check(isinstance(utc, str) and utc.endswith("Z"), "host UTC missing")
    parsed = datetime.fromisoformat(utc.replace("Z", "+00:00"))
    _check(abs(parsed.timestamp() - value["unix_time_ns"] / 1e9) <= 2e-6, "host UTC/unix mismatch")
    return value["monotonic_ns"]


def _interval(value, *, complete=False):
    _check(isinstance(value, dict), "host interval missing")
    if complete:
        _check(value.get("status") == "complete", "host operation unfinished")
    start, end = _stamp(value["start"]), _stamp(value["end"])
    _check(value["start"]["pid"] == value["end"]["pid"], "host interval pid mismatch")
    _check(end >= start and _number(value.get("latency_s")) and
           value["latency_s"] == (end - start) / 1e9, "host monotonic latency mismatch")
    # Wall clock can go backwards; it is never used to infer elapsed time.
    return start, end


def _within(inner, outer, label):
    _check(outer[0] <= inner[0] <= inner[1] <= outer[1], label + " host order")


class _Files:
    """Retain exact read bytes; reject escapes/symlinks and rehash before publish."""
    def __init__(self, root):
        self.root = root
        self.inventory = {}

    def read(self, reference):
        _check(isinstance(reference, dict) and is_sha256(reference.get("sha256")), "file SHA-256 missing")
        raw = Path(reference["path"])
        _check(raw.is_absolute(), "absolute evidence path required")
        _check(not any(p.is_symlink() for p in (raw, *raw.parents)), "symlink evidence forbidden")
        path = raw.resolve(strict=True)
        _check(path.is_relative_to(self.root) and path.is_file(), "evidence outside capture directory")
        data = path.read_bytes()
        digest = sha256_bytes(data)
        _check(digest == reference["sha256"], "file SHA-256 mismatch: " + str(path))
        if path in self.inventory:
            _check(self.inventory[path] == digest, "evidence changed between reads")
        self.inventory[path] = digest
        return data

    def unpinned(self, path):
        """Detached close receipt/JSONL get a readback pin, not external trust."""
        path = Path(path)
        return self.read({"path": str(path), "sha256": sha256_file(path)})

    def json(self, reference):
        return json.loads(self.read(reference))

    def recheck(self):
        for path, digest in self.inventory.items():
            self.read({"path": str(path), "sha256": digest})


def _projection(row):
    # JSONL is written before its own fsync/completion ends. Do not demand a
    # self-referential receipt or accept changing any non-timing frame content.
    result = {k: v for k, v in row.items() if k not in ("host_timing", "write_receipt", "callback_source")}
    result["callback_source"] = {k: row["callback_source"][k] for k in ("path", "sha256")}
    return result


def _decode_rgb(files, image, camera):
    """Authenticate and decode one original PNG; the caller owns its lifetime."""
    import numpy as np
    from PIL import Image

    data = files.read(image)
    _check(image["media_type"] == "image/png" and image["bytes"] == len(data) and
           data.startswith(b"\x89PNG\r\n\x1a\n"), "original PNG required")
    with Image.open(BytesIO(data)) as png:
        _check(png.format == "PNG" and png.mode == "RGB" and
               getattr(png, "n_frames", 1) == 1, "single RGB PNG required")
        pixels = np.array(png)
    intrinsic = camera["intrinsics"]
    _check(pixels.dtype == np.uint8 and pixels.shape ==
           (intrinsic["height"], intrinsic["width"], 3), "PNG resolution/type")
    return pixels


def _validate(payload, episode_ref, store, path, digest):
    import numpy as np

    episode = validate_episode(payload)
    event, _ = source_event(episode)
    _check(event["trace_complete"] is True, "complete sealed Episode required")
    _check(store is not None and isinstance(episode_ref, dict) and
           episode_ref.get("kind") == "episode-ir", "ArtifactStore and Episode reference required")
    document = store.document(ArtifactRef.from_dict(episode_ref))
    _same(document.payload, episode, "stored Episode")
    _check(document.artifact_id == episode["setup"]["episode_id"], "Episode document identity")
    setup, states = episode["setup"], episode["state_trace"]
    graph = store.load(ArtifactRef.from_dict(setup["scene_ref"]))
    _same(graph["runtime_profile"], setup["runtime_ref"], "SceneGraph runtime")
    store.load(ArtifactRef.from_dict(setup["runtime_ref"]))
    store.load_bytes(ArtifactRef.from_dict(setup["expert_ref"]))
    path = Path(path)
    _check(path.is_absolute(), "absolute manifest path required")
    files = _Files(path.resolve().parent)
    manifest = files.json({"path": str(path), "sha256": digest})
    _check(manifest.get("schema") == SCHEMA and manifest.get("mode") == MODE, "standalone manifest schema/mode")
    _check(manifest.get("status") == "complete" and manifest.get("errors") == [], "capture failed or has errors")
    for key in ("write_finished", "render_closed", "same_host", "capture_coverage_complete"):
        _check(manifest.get(key) is True, key + " required")
    _check(manifest.get("data_kind") == "simulation_synthetic", "synthetic data declaration required")
    _check(manifest["episode_id"] == setup["episode_id"], "manifest Episode identity")
    for key, expected in (("episode_ref", episode_ref), ("scene_ref", setup["scene_ref"]),
                          ("runtime_ref", setup["runtime_ref"]), ("expert_ref", setup["expert_ref"]),
                          ("terminal_event", event), ("host_clock", HOST_CLOCK)):
        _same(manifest[key], expected, key)
    sources = manifest["source_sha256"]
    _check(isinstance(sources, dict) and all(is_sha256(v) for v in sources.values()), "invalid source pin")
    capture_key = "datafarm.render.native_online_capture"
    _check(capture_key in sources, "capture implementation pin missing")
    _same(sources, {**setup["source_sha256"], capture_key: sources[capture_key]}, "Episode source pins")
    if capture_key in setup["source_sha256"]:
        _check(sources[capture_key] == setup["source_sha256"][capture_key], "capture source differs from Episode")
    request = manifest["render_request"]
    settings = {k: request[k] for k in ("schema", "output", "cameras", "every_n_steps", "max_frames", "max_artifact_bytes", "max_working_set_bytes")}
    _same(validate_request(settings), settings, "capture request")
    _check(all(isinstance(c, dict) for c in settings["cameras"]), "resolved camera calibration required")
    for key in ("episode_id", "scene_ref", "runtime_ref", "source_sha256"):
        _same(request[key], manifest[key], "request " + key)
    request_id = sha256_json(request)
    _check(request_id == manifest["render_request_id"], "render request hash")
    _same(json.loads(files.unpinned(path.parent / "render-request.json")), request, "disk render request")
    _interval(manifest["setup_host_timing"]["render_request_write"], complete=True)
    cameras = {c["camera_id"]: c for c in settings["cameras"]}
    for cid in cameras:
        _check(cid not in (".", "..") and "/" not in cid and "\\" not in cid and "\x00" not in cid,
               "camera ID cannot be an HDF5 path")
    last = len(states) - 1
    periodic = list(range(0, last + 1, settings["every_n_steps"]))
    expected = [("periodic", step, cid) for step in periodic for cid in cameras]
    expected += [("terminal", last, cid) for cid in cameras]
    _same(manifest["expected_periodic_steps_per_camera"],
          [step for step in periodic for _ in cameras], "periodic coverage declaration")
    frames = manifest["frames"]
    _check(len(frames) == len(expected) <= settings["max_frames"], "full periodic/fresh terminal frame coverage")
    invocations = manifest["callback_invocations"]
    _check(len(invocations) == len(states) + 1, "complete state+terminal callback invocations required")
    invocation_map, previous_end, pid = {}, None, None
    for i, invocation in enumerate(invocations):
        step = i if i <= last else last
        kind = "on_state" if i <= last else "on_terminal"
        _check(invocation["sequence"] == i and invocation["kind"] == kind and
               type(invocation["control_step"]) is int and invocation["control_step"] == step and
               invocation["time_s"] == states[step]["time_s"] and invocation["render_request_id"] == request_id,
               "callback invocation step/time/order")
        base = {k: v for k, v in invocation.items() if k not in ("invocation_id", "host_timing")}
        iid = sha256_json(base)
        _check(iid == invocation["invocation_id"] and iid not in invocation_map, "invocation hash/uniqueness")
        span = _interval(invocation["host_timing"])
        _same(invocation["host_start"], invocation["host_timing"]["start"], "invocation start")
        pid = invocation["host_start"]["pid"] if pid is None else pid
        _check(invocation["host_start"]["pid"] == pid and (previous_end is None or span[0] >= previous_end),
               "same-host invocation order")
        previous_end = span[1]
        invocation_map[iid] = invocation
    callbacks = manifest["callbacks"]
    _check(len(callbacks) == len(periodic) + 1, "callback coverage")
    callback_map = {}
    for i, reference in enumerate(callbacks):
        callback = files.json(reference)
        cid = callback["callback_id"]
        _check(cid == sha256_json({k: v for k, v in callback.items() if k != "callback_id"}) and
               cid not in callback_map, "callback hash/uniqueness")
        kind = "periodic" if i < len(periodic) else "terminal"
        step = periodic[i] if kind == "periodic" else last
        invocation = invocations[step if kind == "periodic" else -1]
        _check(callback["callback_sequence"] == i and callback["kind"] == kind and
               callback["episode_id"] == setup["episode_id"] and callback["invocation_id"] == invocation["invocation_id"] and
               callback["render_request_id"] == request_id and type(callback["control_step"]) is int and
               callback["control_step"] == step and callback["time_s"] == states[step]["time_s"], "callback source binding")
        _same(callback["host_clock"], HOST_CLOCK, "callback host clock")
        _same(callback["measured_state"], states[step], "callback measured state")
        _check(callback["state_sha256"] == sha256_json(states[step]) and
               callback["live_state_sha256"] == sha256_json(callback["live_state"]), "callback state hashes")
        offset, model_time = manifest["model_time_offset_s"], callback["model_time_s"]
        _check(_number(offset) and _number(model_time) and
               model_time == callback["live_state"]["model_time_s"] and
               math.isclose(model_time, offset + states[step]["time_s"], rel_tol=0, abs_tol=1e-8), "model clock binding")
        for values in callback["live_state"].values():
            def finite(v):
                return all(finite(x) for x in v) if isinstance(v, list) else _number(v)
            _check(finite(values), "nonfinite live state")
        _check(callback["event_id"] == (callback["event"].get("event_id") or sha256_json(callback["event"])), "callback event hash")
        if kind == "terminal":
            _same(callback["event"], event, "fresh terminal event")
        timings = reference["host_timing"]
        span = _interval(timings["capture"])
        _same(callback["host_capture_start"], timings["capture"]["start"], "callback capture start")
        _within(span, _interval(invocation["host_timing"]), "callback capture")
        for stage in ("source_state_write", "render", "write", "completion_write"):
            stage_span = _interval(timings[stage], complete=stage in ("source_state_write", "completion_write"))
            _within(stage_span, _interval(invocation["host_timing"]), "callback " + stage)
        completion = files.json(reference["completion"])
        _check(completion["schema"] == "datafarm.native-online-callback-complete/1" and
               completion["write_finished"] is True and completion["callback_id"] == cid and
               completion["invocation_id"] == callback["invocation_id"], "callback completion binding")
        _same(completion["host_clock"], HOST_CLOCK, "callback completion clock")
        _same(completion["source"], {k: reference[k] for k in ("path", "sha256")}, "completion source")
        _same(completion["host_timing"], {k: v for k, v in timings.items() if k != "completion_write"}, "completion timing snapshot")
        callback_map[cid] = (callback, reference, completion)
    image_bytes_total = 0
    jsonl = [json.loads(line) for line in files.unpinned(path.parent / "frames.jsonl").splitlines()]
    _check(len(jsonl) == len(frames), "durable frame records coverage")
    for sequence, (row, exp) in enumerate(zip(frames, expected)):
        kind, step, camera_id = exp
        camera = cameras[camera_id]
        _check(row["sequence"] == sequence and type(row["control_step"]) is int and
               (row["event_kind"], row["control_step"], row["camera_id"]) == exp and
               row["time_s"] == states[step]["time_s"] and row["action_index"] == (step - 1 if step else None), "frame mapping/order")
        for key, value in (("schema", SCHEMA), ("mode", MODE), ("episode_id", setup["episode_id"]),
                           ("render_request_id", request_id), ("host_clock", HOST_CLOCK), ("source_sha256", sources)):
            _same(row[key], value, "frame " + key)
        _check(row["status"] == "ok" and row["reason"] == "" and row["write_finished"] is True, "frame write incomplete")
        _check(row["callback_id"] in callback_map, "unresolved frame callback")
        callback, reference, completion = callback_map[row["callback_id"]]
        _same(row["callback_source"], reference, "frame callback reference")
        for key in ("invocation_id", "event_id", "state_sha256", "live_state_sha256", "model_time_s", "control_step", "time_s"):
            _same(row[key], callback[key], "frame callback " + key)
        _check(callback["kind"] == kind, "frame callback kind")
        _same(row["intrinsics"], camera["intrinsics"], "camera calibration")
        planes = row.get("clipping_planes")
        if planes is not None:
            _check(isinstance(planes, dict) and _number(planes.get("near_clip_m")) and
                   _number(planes.get("far_clip_m")) and
                   0 < planes["near_clip_m"] < planes["far_clip_m"], "camera clipping planes")
            origin = ("explicit_camera_request" if "near_clip_m" in camera else
                      "model_visual_znear_times_extent")
            _check(planes.get("near_origin") == origin, "camera clipping origin")
            if "near_clip_m" in camera:
                _check(planes["near_clip_m"] == camera["near_clip_m"], "camera near clip mismatch")
        _check(row["intrinsics_sha256"] == sha256_json(camera["intrinsics"]), "intrinsics hash")
        _same(row["raster_calibration"], {"mode": "free_camera_pinhole_frustum", "frustum_width_semantics": "half_width", "resampling": "none"}, "raster calibration")
        transform = np.asarray(row["T_world_camera_opencv"], dtype=np.float64)
        _check(transform.shape == (4, 4) and np.isfinite(transform).all() and
               np.allclose(transform, camera_world(camera, graph, states[step]), rtol=0, atol=1e-12), "measured camera extrinsics")
        timing = row["host_timing"]
        for stage in ("capture", "render", "png_encode", "image_write", "frame_record_write", "frame_completion_write"):
            _within(_interval(timing[stage], complete=stage != "capture"), _interval(reference["host_timing"]["capture"]), "frame " + stage)
        stages = ("render", "png_encode", "image_write", "frame_record_write", "frame_completion_write")
        _check(all(_interval(timing[a])[1] <= _interval(timing[b])[0] for a, b in zip(stages, stages[1:])), "frame operation order")
        receipt = files.json(row["write_receipt"])
        _check(receipt["schema"] == "datafarm.native-online-frame-write/1" and receipt["callback_id"] == row["callback_id"] and
               receipt["sequence"] == sequence and receipt["image_write_finished"] is True, "frame completion receipt")
        _same(receipt["host_clock"], HOST_CLOCK, "frame receipt clock")
        _same(receipt["image"], row["image"], "frame receipt image")
        _same(receipt["host_timing"], {k: v for k, v in timing.items() if k != "frame_completion_write"}, "frame receipt timing snapshot")
        _same(_projection(jsonl[sequence]), _projection(row), "durable frame record")
        _same(jsonl[sequence]["host_timing"], {k: v for k, v in timing.items() if k not in ("frame_record_write", "frame_completion_write")}, "durable frame timing")
        pixels = _decode_rgb(files, row["image"], camera)
        image_bytes_total += row["image"]["bytes"]
        del pixels  # Validation retains hashes/metadata, never the RGB cohort.
    _check(image_bytes_total <= settings["max_artifact_bytes"], "image byte budget")
    for cid, (_, _, completion) in callback_map.items():
        _same(completion["frames"], [{"sequence": r["sequence"], "status": r["status"], "host_timing": r["host_timing"]}
                                   for r in frames if r["callback_id"] == cid], "callback completed frames")
    closes = manifest["renderer_close_flush"]
    for close in closes:
        _interval(close["renderer_close_flush"], complete=True)
    receipt = json.loads(files.unpinned(manifest["close_flush_receipt_path"]))
    _check(receipt["schema"] == "datafarm.native-online-close-flush/1" and receipt["status"] == "complete" and
           receipt["write_finished"] is True and type(receipt["pending_writes"]) is int and receipt["pending_writes"] == 0 and
           receipt["episode_id"] == setup["episode_id"] and Path(receipt["manifest_path"]).resolve() == path.resolve() and
           receipt["manifest_sha256"] == digest, "close/flush manifest binding")
    _same(receipt["host_clock"], HOST_CLOCK, "close clock")
    _same(receipt["renderer_close_flush"], closes, "renderer close receipt")
    close_span = _interval(receipt["host_timing"]["close_flush"])
    _same(receipt["host_timing"]["close_flush"]["start"], manifest["host_close_start"], "close start")
    _check(close_span[0] >= previous_end, "close precedes terminal callback")
    _within(_interval(receipt["host_timing"]["manifest_write"], complete=True), close_span, "manifest write")
    for close in closes:
        _within(_interval(close["renderer_close_flush"]), close_span, "renderer close")
    return episode, manifest, files


def write_native_online_hdf5(payload, output, *, episode_ref, store,
                             online_manifest_path, online_manifest_sha256):
    """Validate sealed source and online evidence, then publish one NEW HDF5.

    A private fresh state writer result is augmented before publication; no
    previously delivered HDF5 is appended. Failed attempts retain a unique JSON
    receipt beside output, with inputs untouched and no partial HDF5 published.
    Calibration is the effective capture-request calibration (explicit overrides
    are legal); pixel calibration/visual admission remain unverified. Historical
    source hashes are preserved, not silently rebound to the exporting checkout.
    RGB memory is bounded by one frame (plus PNG/decoder workspace), not the
    frame count. Episode/manifest metadata and state writer remain in memory.
    """
    output = Path(output).absolute()
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"{output} exists; exports are never overwritten")
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        episode, manifest, files = _validate(payload, episode_ref, store,
                                                     online_manifest_path, online_manifest_sha256)
        import h5py
        import numpy as np
        with TemporaryDirectory(prefix=output.name + ".", dir=output.parent) as stage:
            temporary = Path(stage) / "episode.h5"
            write_episode_hdf5(episode, temporary, episode_ref=episode_ref)
            with h5py.File(temporary, "r+") as handle:
                meta = handle["meta"].attrs
                meta["state_export_schema"] = meta["export_schema"]
                meta["export_schema"] = EXPORT_SCHEMA
                meta["data_kind"] = "simulation_synthetic"
                meta["online_capture_mode"] = MODE
                meta["online_manifest_path"] = str(Path(online_manifest_path).resolve())
                meta["online_manifest_sha256"] = online_manifest_sha256
                meta["online_source_sha256"] = _json(manifest["source_sha256"])
                handle.create_dataset("provenance/online_manifest_json", data=_json(manifest), dtype=h5py.string_dtype("utf-8"))
                handle.create_dataset("provenance/verified_file_inventory_json", data=_json({str(k): v for k, v in files.inventory.items()}), dtype=h5py.string_dtype("utf-8"))
                meta["terminal_event"] = _json(manifest["terminal_event"])
                meta["image_completeness"] = "complete"
                meta["source_alignment"] = "verified"
                meta["calibration_pixel_verification"] = "unverified"
                meta["dataset_admission"] = "unverified"
                meta["modalities"] = _json(["rgb"])
                meta["camera_calibration_origin"] = "effective_native_online_capture_request"
                for camera in manifest["render_request"]["cameras"]:
                    cid = camera["camera_id"]
                    rows = [r for r in manifest["frames"] if r["camera_id"] == cid]
                    group = handle.create_group(f"frames/{cid}/online")
                    group.attrs["camera_calibration"] = _json(camera)
                    group.attrs["mapping_semantics"] = "image at current state; preceding action [s-1,s), initial has none"
                    planes = [r.get("clipping_planes") for r in rows]
                    group.attrs["clipping_evidence"] = (
                        "recorded_not_pixel_verified" if all(p is not None for p in planes) else "unverified")
                    for key in ("near_clip_m", "far_clip_m"):
                        group.create_dataset(key, data=np.asarray(
                            [p[key] if p is not None else math.nan for p in planes], dtype=np.float64))
                    intrinsic = camera["intrinsics"]
                    rgb = group.create_dataset("rgb", shape=(len(rows), intrinsic["height"],
                                                            intrinsic["width"], 3), dtype=np.uint8)
                    for index, row in enumerate(rows):
                        # Re-read/hash every source before writing one hyperslab.
                        # No all-frame decoded list, np.stack, or resampling.
                        pixels = _decode_rgb(files, row["image"], camera)
                        rgb[index] = pixels
                        del pixels
                    for key in ("sequence", "control_step"):
                        group.create_dataset(key, data=np.asarray([r[key] for r in rows], dtype=np.int64))
                    steps = [r["control_step"] for r in rows]
                    for key, values in (("initial_state_index", [0]*len(rows)), ("current_state_index", steps),
                                        ("action_index", [s-1 if s else -1 for s in steps]),
                                        ("action_interval_steps", [[s-1, s] if s else [-1, -1] for s in steps])):
                        group.create_dataset(key, data=np.asarray(values, dtype=np.int64))
                    for key in ("time_s", "model_time_s", "T_world_camera_opencv"):
                        group.create_dataset(key, data=np.asarray([r[key] for r in rows], dtype=np.float64))
                    for key in ("event_kind", "event_id", "callback_id", "invocation_id", "state_sha256", "live_state_sha256"):
                        group.create_dataset(key, data=np.asarray([r[key] for r in rows], dtype=h5py.string_dtype("utf-8")))
                    for key in ("host_timing", "callback_source", "image", "write_receipt"):
                        group.create_dataset(key + "_json", data=np.asarray([_json(r[key]) for r in rows], dtype=h5py.string_dtype("utf-8")))
                    for key in ("unix_time_ns", "monotonic_ns"):
                        for bound in ("start", "end"):
                            group.create_dataset("host_capture_" + bound + "_" + key,
                                                 data=np.asarray([r["host_timing"]["capture"][bound][key] for r in rows], dtype=np.int64))
                    # Include both coincident periodic and fresh terminal images.
                    # A zero-length observation interval contains no actions.
                    group.create_dataset("observation_interval_steps", data=np.asarray(list(zip(steps[:-1], steps[1:])), dtype=np.int64).reshape(-1, 2))
                    group.create_dataset("observation_interval_frame_indices", data=np.asarray([[i, i+1] for i in range(len(rows)-1)], dtype=np.int64).reshape(-1, 2))
                    group.create_dataset("observation_interval_time_s", data=np.asarray([[rows[i]["time_s"], rows[i+1]["time_s"]] for i in range(len(rows)-1)], dtype=np.float64).reshape(-1, 2))
                handle.flush()
            # Windows FlushFileBuffers requires a writable descriptor. The
            # staged file is ours; r+b preserves its bytes and the fsync gate.
            with temporary.open("r+b") as stream:
                os.fsync(stream.fileno())
            # Reauthenticate sources after encoding and before fresh publication.
            _same(store.document(ArtifactRef.from_dict(episode_ref)).payload, episode, "Episode publication readback")
            files.recheck()
            result = {"schema": EXPORT_SCHEMA, "path": str(output), "sha256": sha256_file(temporary),
                      "episode_id": episode["setup"]["episode_id"], "episode_ref": deepcopy(episode_ref),
                      "online_manifest_path": str(Path(online_manifest_path).resolve()),
                      "online_manifest_sha256": online_manifest_sha256, "frames": len(manifest["frames"]),
                      "source_alignment": "verified", "image_completeness": "complete",
                      "dataset_admission": "unverified", "data_kind": "simulation_synthetic"}
            _publish_fresh(temporary, output)
        return result
    except Exception as error:
        # Exclusive filename keeps every failure, without mutating old evidence.
        failure = output.with_name(output.name + ".failure-" + uuid4().hex + ".json")
        receipt = {"schema": "datafarm.native-online-hdf5-failure/1", "output": str(output),
                   "online_manifest_path": str(online_manifest_path), "online_manifest_sha256": online_manifest_sha256,
                   "episode_ref": episode_ref, "error_type": type(error).__name__, "reason": str(error),
                   "status": "failed", "data_kind": "simulation_synthetic"}
        try:
            with failure.open("x", encoding="utf-8") as stream:
                json.dump(receipt, stream, ensure_ascii=False, indent=2, allow_nan=False)
                stream.flush()
                os.fsync(stream.fileno())
        except OSError:
            pass  # Preserve the original error when failure evidence cannot be written.
        raise
