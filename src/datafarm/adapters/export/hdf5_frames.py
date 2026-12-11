"""Validate and decode the RenderManifest inputs for image-aligned HDF5."""
from __future__ import annotations

from io import BytesIO
from fractions import Fraction
import json
import math
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from datafarm.ir import render_spec
from datafarm.ir.common import check, pose, ref
from datafarm.ir.scene_graph import CONTROL_HZ
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.render.plan import view_intrinsics


CAMERAS = ("camera.head", "camera.left_wrist")


def load_streams(store, episode, episode_ref, manifest_ref, variants=()):
    ref(manifest_ref, "render_manifest")
    check(manifest_ref["kind"] == "ir.render-manifest", "RenderManifest reference required")
    manifest = store.load(ArtifactRef.from_dict(manifest_ref))
    render_spec.validate_manifest(manifest)
    scene_ref = episode["setup"]["scene_ref"]
    check(manifest["episode"] == episode_ref, "RenderManifest episode differs from the source Episode")
    check(manifest["scene_graph"] == scene_ref, "RenderManifest scene differs from the source Episode")
    check(manifest["state_playback"]["status"] == "verified", "RenderManifest state playback is not verified")
    check(episode["termination"]["trace_complete"], "Image export requires a complete Episode trace")
    check(math.isclose(episode["setup"]["control_dt_s"], 1 / CONTROL_HZ, rel_tol=1e-7),
          f"Image export requires the RenderSpec clock of {CONTROL_HZ} Hz")

    spec = store.load(ArtifactRef.from_dict(manifest["render_spec"]))
    graph = store.load(ArtifactRef.from_dict(scene_ref))
    render_spec.validate(spec, graph)
    check(spec["episode"] == episode_ref and spec["scene_graph"] == scene_ref,
          "RenderSpec source differs from the Episode or SceneGraph")
    render_spec.validate_manifest(manifest, spec)

    native = spec["engine"] == render_spec.MUJOCO_ENGINE
    if native:
        check("terminal_capture" in manifest, "native image export requires terminal capture; no full tail export")
    available = {stream["variant_id"]: stream for stream in manifest["streams"]}
    if variants:
        check(len(variants) == len(set(variants)) and set(variants) <= available.keys(),
              "Selected render variants must be distinct and present in the manifest")
        selected = [available[name] for name in variants]
    else:
        selected = list(available.values()) if native else [stream for stream in available.values() if stream["camera_id"] in CAMERAS]
    if native:
        check(bool(selected) and len({s["camera_id"] for s in selected}) == len(selected),
              "Select exactly one native render variant per camera")
    else:
        check(sorted(s["camera_id"] for s in selected) == sorted(CAMERAS),
              "Select exactly one render variant for camera.head and camera.left_wrist")

    views = {view["view_id"]: view for view in spec["views"]}
    appearances = {variant["variant_id"]: (set(variant["material_set"]), set(variant["light_set"]))
                   for variant in spec["variants"]}
    check(all(appearances[s["variant_id"]] == appearances[selected[0]["variant_id"]] for s in selected),
          "Render variants must use the same material and light sets")
    capture = manifest.get("terminal_capture")
    if "capture" in spec or capture is not None:
        from datafarm.render.terminal_capture import source_event
        check(capture is not None and capture["status"] == "complete", "terminal capture incomplete; no full tail export")
        event, origin = source_event(episode, allow_legacy=capture["event_origin"] == "legacy_derived")
        check(capture["event"] == event and capture["event_origin"] == origin, "capture event differs from source Episode")
        terminal_rows = {row["variant_id"]: row for row in capture["views"]}
    else:
        terminal_rows = {}
    state_steps = [state["control_step"] for state in episode["state_trace"]]
    result = []
    for stream in selected:
        variant = stream["variant_id"]
        view = views[stream["view_id"]]
        expected_camera = view["camera_id"] if view["kind"] == "physical" else "view." + view["view_id"]
        check((native or view["kind"] == "physical") and expected_camera == stream["camera_id"],
              f"{variant}: stream camera differs from its physical view")
        entries = [entry for entry in manifest["frame_map"] if entry["variant_id"] == variant]
        steps = [entry["control_step"] for entry in entries]
        check(steps == render_spec.frame_steps(state_steps, view["fps"]),
              f"{variant}: frame map does not cover the Episode sampling grid")
        for entry in entries:
            check(entry["status"] == "ok",
                  f"{variant}: invalid frame {entry['frame_index']}: {entry.get('reason', entry['status'])}")

        calibration = store.load(ArtifactRef.from_dict(stream["intrinsics"]))
        check(calibration == view_intrinsics(spec, graph, stream["view_id"]),
              f"{variant}: intrinsics differ from the bound SceneGraph")
        extrinsics = store.load(ArtifactRef.from_dict(stream["extrinsics"]))
        frames = extrinsics.get("frames")
        check(extrinsics.get("convention") == "opencv" and isinstance(frames, list) and len(frames) == len(steps),
              f"{variant}: expected one OpenCV camera pose per frame")
        poses = []
        for index, (step, frame) in enumerate(zip(steps, frames, strict=True)):
            check(isinstance(frame, dict) and frame.get("frame_index") == index and frame.get("control_step") == step,
                  f"{variant}: extrinsics index differs at frame {index}")
            transform = frame.get("T_world_camera")
            pose(transform, f"{variant}.T_world_camera[{index}]")
            check(transform["frame_id"] == "world", f"{variant}: camera pose must use the world frame")
            poses.append(transform["position_m"] + transform["quaternion_xyzw"])
        if "depth" in view.get("modalities", ["rgb"]):
            check(isinstance(stream.get("depth_frames"), list) and len(stream["depth_frames"]) == len(steps),
                  "periodic depth coverage missing")
            for image in stream["depth_frames"]:
                ref(image, "periodic.depth")
                check(image["media_type"] == "application/x-npy", "periodic depth media type differs")
                decode_image(store, image, "depth", calibration)
        bound_stream = dict(stream)
        if variant in terminal_rows:
            terminal = terminal_rows[variant]
            check(terminal["control_step"] == len(episode["actions"]), "terminal does not close all action intervals")
            for modality, image in terminal["images"].items():
                decode_image(store, image, modality, calibration)
            bound_stream["terminal_capture"] = terminal
        result.append((bound_stream, steps, view["fps"], calibration, poses))
    if not native:
        check(result[0][1:3] == result[1][1:3], "Selected camera streams are not synchronized")
    return result


def write_frames(handle, store, streams, states):
    import numpy as np

    for stream, steps, fps, intrinsics, poses in streams:
        group = handle.require_group(f"frames/{stream['camera_id']}/{stream['variant_id']}")
        for key in ("video", "intrinsics", "extrinsics"):
            group.attrs[f"{key}_ref"] = json.dumps(stream[key])
        group.attrs["terminal_coverage"] = "complete" if "terminal_capture" in stream else "unknown_legacy"
        group.attrs["fps"] = fps
        group.attrs["camera_convention"] = "opencv"
        calibration = group.create_group("intrinsics")
        for key in render_spec.INTRINSIC_KEYS:
            calibration.attrs[key] = intrinsics[key]
        group.create_dataset("T_world_camera", data=np.asarray(poses, dtype=np.float64))
        group.create_dataset("frame_index", data=np.arange(len(steps), dtype=np.int64))
        group.create_dataset("control_step", data=np.asarray(steps, dtype=np.int64))
        group.create_dataset("time_s", data=np.asarray([states[step]["time_s"] for step in steps], dtype=np.float64))
        intervals = list(zip(steps[:-1], steps[1:], strict=True))
        group.create_dataset("action_interval_steps", data=np.asarray(intervals, dtype=np.int64).reshape(-1, 2))
        height, width = intrinsics["height"], intrinsics["width"]
        rgb = group.create_dataset("rgb", shape=(len(steps), height, width, 3), dtype=np.uint8,
                                   chunks=(1, height, width, 3), compression="lzf")
        _decode_video(store, stream["video"], rgb, fps)
        if "terminal_capture" in stream:
            from datafarm.render.terminal_capture import observation_intervals
            row = stream["terminal_capture"]
            terminal = group.create_group("terminal")
            for key in ("control_step", "time_s"):
                terminal.create_dataset(key, data=row[key])
            terminal.attrs["capture_status"] = row["status"]
            terminal.attrs["state_sha256"] = row["state_sha256"]
            terminal.attrs["mode"] = "offline_terminal_event_recorded_state_replay"
            terminal.create_dataset("T_world_camera", data=np.asarray(
                row["T_world_camera"]["position_m"] + row["T_world_camera"]["quaternion_xyzw"], dtype=np.float64))
            for modality, image in row["images"].items():
                terminal.attrs[f"{modality}_ref"] = json.dumps(image)
                terminal.create_dataset(modality, data=decode_image(store, image, modality, intrinsics), compression="lzf")
            if "depth" in row["images"]:
                terminal.attrs["depth_units"] = "m"
                terminal.attrs["depth_convention"] = "optical_axis_distance"
                periodic_depth = group.create_dataset("depth", shape=(len(steps), height, width),
                                                      dtype=np.float32, compression="lzf")
                check(len(stream.get("depth_frames", [])) == len(steps), "periodic depth coverage missing")
                for i, image in enumerate(stream["depth_frames"]):
                    periodic_depth[i] = decode_image(store, image, "depth", intrinsics)
                group.attrs["depth_units"] = "m"
            intervals = observation_intervals(steps, row["control_step"])
            mapping = group.create_group("observation_intervals")
            for key in ("start_step", "end_step", "start_index", "end_index"):
                mapping.create_dataset(key, data=np.asarray([i[key] for i in intervals], dtype=np.int64))
            for key in ("start_kind", "end_kind"):
                import h5py
                mapping.create_dataset(key, data=np.asarray([i[key] for i in intervals], dtype=h5py.string_dtype("utf-8")))
            for key, step_key in (("start_time_s", "start_step"), ("end_time_s", "end_step")):
                mapping.create_dataset(key, data=np.asarray([states[i[step_key]]["time_s"] for i in intervals], dtype=np.float64))


def _decode_video(store, video_ref, rgb, fps):
    import numpy as np

    count, height, width, channels = rgb.shape
    frame_size = height * width * channels
    with TemporaryDirectory(prefix="datafarm-render-video-") as directory:
        source = Path(directory) / "stream.mp4"
        source.write_bytes(store.load_bytes(ArtifactRef.from_dict(video_ref)))
        probe = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries",
             "stream=codec_name,width,height,avg_frame_rate", "-of", "json", str(source)],
            check=False, capture_output=True,
        )
        if probe.returncode:
            raise ValueError(f"{rgb.name}: ffprobe failed: {probe.stderr.decode(errors='replace').strip()}")
        streams = json.loads(probe.stdout)["streams"]
        check(len(streams) == 1, f"{rgb.name}: expected exactly one video stream")
        info = streams[0]
        check(info["codec_name"] == "h264", f"{rgb.name}: expected an H.264 video stream")
        check((info["height"], info["width"]) == (height, width), f"{rgb.name}: video resolution differs from calibration")
        check(info["avg_frame_rate"] != "0/0" and Fraction(info["avg_frame_rate"]) == fps,
              f"{rgb.name}: video frame rate differs from RenderSpec")
        timestamps = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames", "-show_entries",
             "frame=best_effort_timestamp_time", "-of", "json", str(source)],
            check=False, capture_output=True,
        )
        check(timestamps.returncode == 0, "video timestamp probe failed")
        presentation = json.loads(timestamps.stdout).get("frames", [])
        # Check actual CFR timestamps, not just avg_frame_rate. Missing/count decode
        # errors retain their existing diagnostic path below.
        for i, frame in enumerate(presentation):
            t = frame.get("best_effort_timestamp_time")
            check(t is not None and math.isclose(float(t), i/fps, rel_tol=0, abs_tol=1e-5),
                  "video presentation timestamp differs from periodic source clock")
        ffmpeg_options = subprocess.check_output(["ffmpeg", "-hide_banner", "-h", "full"])
        frame_sync = ["-fps_mode", "passthrough"] if b"-fps_mode" in ffmpeg_options else ["-vsync", "0"]
        with subprocess.Popen(
            ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-noautorotate", "-i", str(source),
             "-map", "0:v:0", *frame_sync, "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"],
            stdout=subprocess.PIPE,
        ) as process:
            try:
                for index in range(count):
                    frame = process.stdout.read(frame_size)
                    check(len(frame) == frame_size, f"{rgb.name}: incomplete decode at frame {index} of {count}")
                    rgb[index] = np.frombuffer(frame, dtype=np.uint8).reshape(height, width, channels)
                check(not process.stdout.read(1), f"{rgb.name}: more decoded frames than the manifest declares")
                check(process.wait() == 0, f"{rgb.name}: ffmpeg did not finish decoding successfully")
            finally:
                if process.poll() is None:
                    process.kill()


def decode_image(store, reference, modality, intrinsics):
    """Decode digest-verified single-frame bytes, never video padding/copying."""
    import numpy as np
    data = store.load_bytes(ArtifactRef.from_dict(reference))
    if modality == "rgb":
        from PIL import Image
        with Image.open(BytesIO(data)) as image:
            check(image.format == "PNG" and image.mode == "RGB", "terminal artifact must be RGB PNG")
            array = np.asarray(image).copy()
    else:
        array = np.load(BytesIO(data), allow_pickle=False)
        check(array.ndim == 2 and array.dtype.kind == "f" and np.isfinite(array).all()
              and (array >= 0).all(), "invalid metric depth artifact")
    check(array.shape == ((intrinsics["height"], intrinsics["width"], 3) if modality == "rgb" else
                          (intrinsics["height"], intrinsics["width"])), "terminal artifact resolution differs")
    return array
