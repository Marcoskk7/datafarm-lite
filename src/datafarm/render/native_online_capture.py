"""Opt-in synchronous RGB from the advancing native host, never physics playback.

This standalone JSON/PNG receipt is not an Episode frame_map, HDF5 schema, Judge
verdict or visual-quality certificate. Importing this module does not load GL.
"""
from __future__ import annotations

from copy import deepcopy
from contextlib import contextmanager
from datetime import datetime, timezone
import math
import os
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from datafarm.kernel.io import (atomic_write_json,
                               canonical_json_bytes, is_finite_number,
                               sha256_file, sha256_json, utc_now)
from datafarm.render import plan

REQUEST_SCHEMA = "datafarm.native-online-capture-request/1"
SCHEMA = "datafarm.native-online-capture/1"
MODE = "native_online_same_host_state_callback"


HOST_CLOCK = {"utc": "system_wall_clock_utc", "monotonic": "time.monotonic_ns",
              "latency": "monotonic_end_minus_start", "simulation_time": "separate_not_host_time"}


def host_stamp():
    """Actual host clocks, never a simulation timestamp or inferred duration."""
    monotonic_ns, unix_ns = time.monotonic_ns(), time.time_ns()
    seconds, nanos = divmod(unix_ns, 1_000_000_000)
    utc = datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    return {"utc": utc + f".{nanos:09d}Z", "unix_time_ns": unix_ns,
            "monotonic_ns": monotonic_ns, "pid": os.getpid()}


def host_interval(start, end):
    return {"start": start, "end": end,
            "latency_s": (end["monotonic_ns"] - start["monotonic_ns"]) / 1_000_000_000}


@contextmanager
def timed(timings, stage):
    """Retain attempted operations' actual end/latency even when they fail."""
    start = host_stamp()
    status = "failed"
    try:
        yield
        status = "complete"
    finally:
        timings[stage] = {**host_interval(start, host_stamp()), "status": status}


def capture_memory():
    """Process RSS and lifetime high-water mark; never imply cgroup/GPU usage."""
    result = {"rss_bytes": None, "peak_rss_bytes": None,
              "scope": "capture_process_not_gpu_or_cgroup"}
    try:
        import resource
        import sys
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        result["peak_rss_bytes"] = int(peak if sys.platform == "darwin" else peak * 1024)
        with open("/proc/self/statm", encoding="ascii") as stream:
            result["rss_bytes"] = int(stream.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    except (ImportError, OSError, ValueError):
        pass
    return result


def capture_estimate(intrinsics, *, segmentation=False):
    """Conservative incremental readback/encoding estimate, not observed RSS.

    Segmentation reserves uint64 IDs and a second CPU view/copy. PNG worst-case
    allowance includes filter bytes and zlib/PNG overhead; no compression ratio
    is assumed. Renderer resident GPU allocation is reported separately.
    """
    pixels = intrinsics["width"] * intrinsics["height"]
    rgb = pixels * 3
    ids = pixels * 8 if segmentation else 0
    png = rgb + intrinsics["height"] + (rgb // 16384 + 1) * 5 + 65536
    npy = ids + 65536 if segmentation else 0
    return {"rgb_raw_bytes": rgb, "segmentation_raw_bytes": ids,
            "artifact_bytes": png + npy,
            "working_set_bytes": max(rgb * 3 + png, ids * 3 + npy) + 1048576,
            "scope": "incremental_cpu_readback_and_encoding_estimate",
            "gpu_resident_bytes_estimate": rgb + ids}


def encode_capture_file(array, path, *, modality):
    """Encode directly to a file, never a full BytesIO/getvalue duplicate."""
    if modality == "rgb":
        from PIL import Image
        import numpy as np
        if array.dtype != np.uint8 or array.ndim != 3 or array.shape[-1] != 3:
            raise ValueError("renderer RGB is not raw uint8 HxWx3")
        Image.fromarray(array).save(path, format="PNG")
    else:
        import numpy as np
        with open(path, "wb") as stream:
            np.save(stream, array, allow_pickle=False)


def capture_budget_check(*, estimate, written, max_artifact_bytes,
                         max_working_set_bytes, terminal_reserve=0):
    for resource, observed, maximum in (
        ("working_set", estimate["working_set_bytes"], max_working_set_bytes),
        ("artifact", written + estimate["artifact_bytes"] + terminal_reserve,
         max_artifact_bytes)):
        if observed > maximum:
            raise ValueError(f"CAPTURE_{resource.upper()}_BUDGET_EXHAUSTED "
                             f"processing_stage=pre_readback observed_bytes={observed} "
                             f"max_bytes={maximum} terminal_reserve_bytes={terminal_reserve}")


def validate_request(request):
    """Validate the opt-in before creating files or loading a renderer."""
    if not isinstance(request, dict) or request.get("schema") != REQUEST_SCHEMA:
        raise ValueError("native online capture request schema required")
    allowed = {"schema", "output", "cameras", "every_n_steps", "max_frames", "max_artifact_bytes", "max_working_set_bytes"}
    if set(request) - allowed:
        raise ValueError("unsupported native online capture setting")
    if not isinstance(request.get("output"), str) or not request["output"]:
        raise ValueError("native online capture output required")
    cameras = request.get("cameras")
    if not isinstance(cameras, list) or not cameras or len(cameras) > 16:
        raise ValueError("native online capture needs 1..16 explicit cameras")
    ids = []
    for camera in cameras:
        if isinstance(camera, str) and camera:
            ids.append(camera)
            continue
        if not isinstance(camera, dict):
            raise ValueError("camera must be a SceneGraph camera ID or calibration object")
        cid = camera.get("camera_id")
        if not isinstance(cid, str) or not cid:
            raise ValueError("explicit camera_id required")
        ids.append(cid)
        if "near_clip_m" in camera and (not is_finite_number(camera["near_clip_m"])
                                         or camera["near_clip_m"] <= 0):
            raise ValueError("finite positive camera near_clip_m required")
        intr = camera.get("intrinsics", {})
        if any(not is_finite_number(intr.get(k)) or intr[k] <= 0 for k in ("fx", "fy")):
            raise ValueError("finite positive focal lengths required")
        if any(type(intr.get(k)) is not int or not 1 <= intr[k] <= 4096 for k in ("width", "height")):
            raise ValueError("integer camera resolution 1..4096 required")
        if any(not is_finite_number(intr.get(k)) for k in ("cx", "cy")):
            raise ValueError("finite principal point required")
        if not isinstance(camera.get("mount"), str) or not camera["mount"]:
            raise ValueError("camera mount required")
        if camera.get("link") is not None and (not isinstance(camera["link"], str) or not camera["link"]):
            raise ValueError("camera link must be a nonempty name")
        offset = camera.get("offset", {})
        if offset.get("frame_id") != (camera.get("link") or camera["mount"]):
            raise ValueError("camera offset frame differs from mount/link")
        for key, size in (("position_m", 3), ("quaternion_xyzw", 4)):
            v = offset.get(key)
            if not isinstance(v, list) or len(v) != size or not all(is_finite_number(x) for x in v):
                raise ValueError("finite camera pose required")
        if math.hypot(*offset["quaternion_xyzw"]) <= 0:
            raise ValueError("nonzero camera rotation required")
        if camera.get("optical_frame", {}).get("convention") not in ("opencv", "ros", "opengl"):
            raise ValueError("explicit optical convention required")
        distortion = camera.get("distortion", {})
        if distortion.get("model") != "none" or distortion.get("coefficients", []) != []:
            raise ValueError("online native RGB requires undistorted calibration")
    for cid in ids:
        if cid in (".", "..") or any(c in cid for c in ("/", "\\", "\x00")):
            raise ValueError("camera ID cannot be a file/HDF5 path")
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate capture camera IDs")
    result = deepcopy(request)
    for key, default, maximum in (("every_n_steps", 4, 1000000),
                                  ("max_frames", 10000, 100000),
                                  ("max_artifact_bytes", 1073741824, 1099511627776),
                                  ("max_working_set_bytes", 268435456, 1099511627776)):
        value = request.get(key, default)
        if type(value) is not int or not 1 <= value <= maximum:
            raise ValueError("positive bounded capture " + key + " required")
        result[key] = value
    return result


def camera_world(camera, graph, state):
    """Resolve dynamic mount/link poses from this measured state, not layout init."""
    import numpy as np

    frames = {f["frame_id"]: f for f in graph.get("frames", [])}
    def frame(name, visited=()):
        if name in visited:
            raise ValueError("cyclic camera mount frame")
        if name == "world":
            return np.eye(4)
        if name in state["entities"]:
            return plan.pose_matrix(state["entities"][name])
        if name not in frames:
            raise ValueError("unavailable measured camera mount: " + name)
        f = frames[name]
        return frame(f.get("parent_frame_id") or "world", (*visited, name)) @ plan.pose_matrix(f["pose"])
    if camera.get("link") is not None:
        mount = plan.pose_matrix(state["entities"][camera["mount"]]["links"][camera["link"]])
    else:
        mount = frame(camera["mount"])
    return mount @ plan.optical_offset(camera)


def live_state(host):
    """Source evidence from the SAME MjData used by controls and rendering."""
    data = host.data
    result = {"model_time_s": float(data.time)}
    for name in ("qpos", "qvel", "act", "ctrl", "mocap_pos", "mocap_quat", "userdata", "qacc_warmstart"):
        value = getattr(data, name, None)
        if value is not None:
            result[name] = value.tolist()
    return result


def clipping_planes(model, camera):
    # Effective visualization planes in metres; never mutate the physics model.
    # A request override is not pixel verification: task surfaces may be clipped.
    near = camera.get("near_clip_m", float(model.vis.map.znear * model.stat.extent))
    far = float(model.vis.map.zfar * model.stat.extent)
    if not is_finite_number(near) or not is_finite_number(far) or not 0 < near < far:
        raise ValueError("invalid camera/model visual clipping planes")
    return {"near_clip_m": float(near), "far_clip_m": far,
            "near_origin": "explicit_camera_request" if "near_clip_m" in camera
                           else "model_visual_znear_times_extent"}


def render_rgb(host, camera, state, renderer):
    """Only visualization scene cameras are written; model/data are not restored.

    Free MjvCamera avoids adding named cameras to the original physics model.
    After update_scene, set both GL eyes to the source-bound optical pose and
    asymmetric pinhole frustum (pixel centres follow OpenCV). No model edits.
    """
    import mujoco
    import numpy as np

    world = camera_world(camera, host.graph, state)
    intrinsic = camera["intrinsics"]
    free = mujoco.MjvCamera()
    free.type = mujoco.mjtCamera.mjCAMERA_FREE
    renderer.update_scene(host.data, camera=free)
    planes = clipping_planes(host.model, camera)
    near, far = planes["near_clip_m"], planes["far_clip_m"]
    width, height = intrinsic["width"], intrinsic["height"]
    for eye in renderer.scene.camera:
        eye.pos[:] = world[:3, 3]
        eye.forward[:] = world[:3, 2]
        eye.up[:] = -world[:3, 1]
        eye.orthographic = 0
        eye.frustum_near, eye.frustum_far = near, far
        eye.frustum_top = (intrinsic["cy"] + .5) * near / intrinsic["fy"]
        eye.frustum_bottom = -(height - .5 - intrinsic["cy"]) * near / intrinsic["fy"]
        eye.frustum_center = ((width - 1) / 2 - intrinsic["cx"]) * near / intrinsic["fx"]
        # MuJoCo 3.12 visualization camera stores horizontal HALF-width here.
        # A full width halves fx; actual asymmetric pixel tests bind this rule.
        eye.frustum_width = width * near / (2 * intrinsic["fx"])
    renderer.scene.stereo = mujoco.mjtStereo.mjSTEREO_NONE
    pixels = np.array(renderer.render(), copy=True)
    return pixels, world.tolist()


class NativeOnlineCapture:
    """Synchronous periodic+fresh-terminal capture with durable failure receipts."""
    def __init__(self, host, request, *, episode_id, scene_ref, runtime_ref,
                 expert_ref, source_sha256, renderer_factory=None):
        from datafarm.kernel.identifiers import logical_id
        logical_id(episode_id, label="episode_id")
        self.host, self.model, self.data = host, host.model, host.data
        self.request = validate_request(request)
        graph_cameras = {c["camera_id"]: c for c in host.graph.get("cameras", [])}
        self.cameras = [deepcopy(graph_cameras[c] if isinstance(c, str) else c)
                        for c in self.request["cameras"]]
        validate_request({**self.request, "cameras": self.cameras})
        # Test renderers may supply no visualization model. Missing evidence
        # stays explicit; never invent calibration or backfill historical rows.
        self.clipping = {c["camera_id"]: clipping_planes(self.model, c)
                         for c in self.cameras} if hasattr(self.model, "vis") else {}
        self.episode_id = episode_id
        self.scene_ref, self.runtime_ref, self.expert_ref = map(deepcopy, (scene_ref, runtime_ref, expert_ref))
        self.sources = deepcopy(source_sha256)
        self.sources["datafarm.render.native_online_capture"] = sha256_file(__file__)
        self.render_request = {**deepcopy(self.request), "cameras": self.cameras,
                               "scene_ref": self.scene_ref, "runtime_ref": self.runtime_ref,
                               "episode_id": episode_id, "source_sha256": self.sources}
        self.request_id = sha256_json(self.render_request)
        self.output = Path(self.request["output"]) / episode_id
        self.output.mkdir(parents=True, exist_ok=False)
        self.closed = False
        self.sequence, self.bytes_written = 0, 0
        self.resource_samples = []
        self.terminal_reserve_bytes = sum(capture_estimate(c["intrinsics"])["artifact_bytes"]
                                          for c in self.cameras)
        self.frames, self.callbacks, self.errors = [], [], []
        self.renderers, self.renderer_factory = {}, renderer_factory
        self.terminal, self.episode_ref = None, None
        self.last_step = -1
        self.callback_invocations = []
        self.setup_timing = {}
        self.model_time_offset = float(host.data.time) - host.control_step * host.dt_s
        with timed(self.setup_timing, "render_request_write"):
            atomic_write_json(self.output / "render-request.json", self.render_request, fsync_dir=True)

    def _renderer(self, camera):
        intrinsic = camera["intrinsics"]
        size = (intrinsic["height"], intrinsic["width"])
        if size not in self.renderers:
            factory = self.renderer_factory
            if factory is None:
                import mujoco
                factory = mujoco.Renderer
            self.renderers[size] = factory(self.model, height=size[0], width=size[1])
        return self.renderers[size]

    def _capture(self, kind, state, event, invocation_id):
        capture_start = host_stamp()
        callback_timing = {}
        if self.closed:
            raise ValueError("native online capture already closed")
        callback = {"kind": kind, "episode_id": self.episode_id,
                    "control_step": state["control_step"], "time_s": state["time_s"],
                    "state_sha256": sha256_json(state), "event": deepcopy(event),
                    "event_id": event.get("event_id") or sha256_json(event),
                    "callback_sequence": len(self.callbacks), "render_request_id": self.request_id,
                    "invocation_id": invocation_id, "host_clock": HOST_CLOCK,
                    "host_capture_start": capture_start}
        before = live_state(self.host)
        callback["live_state_sha256"] = sha256_json(before)
        callback["model_time_s"] = before["model_time_s"]
        callback["measured_state"] = deepcopy(state)
        callback["live_state"] = before
        callback["callback_id"] = sha256_json(callback)
        live_ok = (self.host.model is self.model and self.host.data is self.data
                   and self.host.control_step == state["control_step"]
                   and math.isclose(before["model_time_s"], self.model_time_offset + state["time_s"],
                                    rel_tol=0, abs_tol=1e-8)
                   and math.isclose(state["time_s"], self.host.control_step * self.host.dt_s, abs_tol=1e-12)
                   and self.host.snapshot(self.host.control_step, self.host.dt_s) == state)
        if kind == "terminal":
            live_ok = (live_ok and event.get("trace_complete") is True
                       and event.get("episode_id") == self.episode_id
                       and event.get("state_sha256") == callback["state_sha256"]
                       and event.get("control_step") == state["control_step"]
                       and event.get("time_s") == state["time_s"])
        state_file = self.output / (callback["callback_id"] + ".json")
        with timed(callback_timing, "source_state_write"):
            atomic_write_json(state_file, callback, fsync_dir=True)
            source_hash = sha256_file(state_file)
        callback_ref = {"path": str(state_file), "sha256": source_hash}
        self.callbacks.append(callback_ref)
        first_frame_index = len(self.frames)
        for camera in self.cameras:
            frame_start = host_stamp()
            frame_timing = {stage: {"status": "not_attempted", "start": None, "end": None,
                                    "latency_s": None}
                            for stage in ("render", "png_encode", "image_write")}
            row = {"schema": SCHEMA, "mode": MODE, "episode_id": self.episode_id,
                   "sequence": self.sequence, "callback_id": callback["callback_id"],
                   "invocation_id": invocation_id, "host_clock": HOST_CLOCK,
                   "host_timing": frame_timing,
                   "event_id": callback["event_id"], "event_kind": kind,
                   "camera_id": camera["camera_id"], "render_request_id": self.request_id,
                   "control_step": state["control_step"], "time_s": state["time_s"],
                   "model_time_s": before["model_time_s"], "state_sha256": callback["state_sha256"],
                   "live_state_sha256": callback["live_state_sha256"], "source_sha256": self.sources,
                   "action_index": state["control_step"] - 1 if state["control_step"] else None,
                   "callback_source": callback_ref, "intrinsics": deepcopy(camera["intrinsics"]),
                   "intrinsics_sha256": sha256_json(camera["intrinsics"]),
                   "raster_calibration": {"mode": "free_camera_pinhole_frustum",
                       "frustum_width_semantics": "half_width", "resampling": "none"}, "T_world_camera_opencv": None,
                   "image": None, "status": "error", "reason": "", "write_finished": False}
            if camera["camera_id"] in self.clipping:
                row["clipping_planes"] = deepcopy(self.clipping[camera["camera_id"]])
            self.sequence += 1
            pixels = None
            try:
                if not live_ok:
                    raise ValueError("ONLINE_SOURCE_STATE_MISMATCH")
                estimate = capture_estimate(camera["intrinsics"])
                reserve = (self.terminal_reserve_bytes if kind != "terminal" else
                           sum(capture_estimate(c["intrinsics"])["artifact_bytes"]
                               for c in self.cameras[self.cameras.index(camera) + 1:]))
                reserved_frames = (len(self.cameras) if kind != "terminal" else
                                   len(self.cameras) - self.cameras.index(camera) - 1)
                if len(self.frames) + 1 + reserved_frames > self.request["max_frames"]:
                    raise ValueError("ONLINE_FRAME_BUDGET_EXHAUSTED processing_stage=pre_readback "
                                     f"observed_frames={len(self.frames) + 1 + reserved_frames} "
                                     f"max_frames={self.request['max_frames']}")
                capture_budget_check(estimate=estimate, written=self.bytes_written,
                    max_artifact_bytes=self.request["max_artifact_bytes"],
                    max_working_set_bytes=self.request["max_working_set_bytes"],
                    terminal_reserve=reserve)
                row["resource_preflight"] = estimate
                self.resource_samples.append(capture_memory())
                with timed(frame_timing, "render"):
                    pixels, transform = render_rgb(self.host, camera, state, self._renderer(camera))
                if live_state(self.host) != before:
                    raise ValueError("ONLINE_RENDER_MUTATED_PHYSICS_STATE")
                if pixels.shape[:2] != (camera["intrinsics"]["height"], camera["intrinsics"]["width"]):
                    raise ValueError("ONLINE_RGB_RESOLUTION_MISMATCH")
                descriptor, temporary = tempfile.mkstemp(prefix=".capture-", suffix=".png", dir=self.output)
                os.close(descriptor)
                try:
                    with timed(frame_timing, "png_encode"):
                        encode_capture_file(pixels, temporary, modality="rgb")
                    del pixels
                    size = Path(temporary).stat().st_size
                    if self.bytes_written + size + reserve > self.request["max_artifact_bytes"]:
                        raise ValueError("ONLINE_IMAGE_BYTE_BUDGET_EXHAUSTED "
                                         f"observed_bytes={self.bytes_written + size + reserve} "
                                         f"max_bytes={self.request['max_artifact_bytes']}")
                    path = self.output / f"rgb-{row['sequence']:08d}.png"
                    with timed(frame_timing, "image_write"):
                        with open(temporary, "r+b") as stream:
                            os.fsync(stream.fileno())
                        digest = sha256_file(temporary)
                        os.replace(temporary, path)
                        if sha256_file(path) != digest:
                            raise ValueError("ONLINE_IMAGE_WRITE_HASH_MISMATCH")
                    self.bytes_written += size
                    row.update(status="ok", write_finished=True, T_world_camera_opencv=transform,
                               image={"path": str(path), "sha256": digest,
                                      "bytes": size, "media_type": "image/png"})
                finally:
                    Path(temporary).unlink(missing_ok=True)
                    self.resource_samples.append(capture_memory())
            except Exception as error:
                row["reason"] = f"{type(error).__name__}: {error}"
            finally:
                pixels = None
            frame_timing["capture"] = host_interval(frame_start, host_stamp())
            self.frames.append(row)
            # End of a write cannot occur inside the very bytes being written.
            # Detached completion receipts bind those actual fsync end times.
            try:
                with timed(frame_timing, "frame_record_write"):
                    with (self.output / "frames.jsonl").open("ab") as stream:
                        stream.write(canonical_json_bytes(row) + b"\n")
                        stream.flush()
                        os.fsync(stream.fileno())
                receipt_path = self.output / f"frame-write-{row['sequence']:08d}.json"
                with timed(frame_timing, "frame_completion_write"):
                    atomic_write_json(receipt_path, {
                        "schema": "datafarm.native-online-frame-write/1", "host_clock": HOST_CLOCK,
                        "callback_id": row["callback_id"], "sequence": row["sequence"],
                        "image": row["image"], "image_write_finished": row["write_finished"],
                        "host_timing": deepcopy(frame_timing)}, fsync_dir=True)
                row["write_receipt"] = {"path": str(receipt_path), "sha256": sha256_file(receipt_path)}
            except Exception as error:
                row.update(status="error", write_finished=False)
                self.errors.append({"stage": "frame_record_write", "sequence": row["sequence"],
                                    "reason": f"{type(error).__name__}: {error}",
                                    "host_timing": deepcopy(frame_timing)})
        callback_timing["capture"] = host_interval(capture_start, host_stamp())
        captured = self.frames[first_frame_index:]
        for stage, source_stage in (("render", "render"), ("write", "image_write")):
            spans = [r["host_timing"][source_stage] for r in captured if r["host_timing"].get(source_stage, {}).get("start") is not None]
            callback_timing[stage] = ({**host_interval(spans[0]["start"], spans[-1]["end"]),
                                       "active_latency_s": sum(span["latency_s"] for span in spans),
                                       "scope": "first_start_to_last_end_including_intervening_work"}
                                      if spans else {"status": "not_attempted", "start": None,
                                                     "end": None, "latency_s": None})
        completion_path = self.output / (callback["callback_id"] + "-complete.json")
        with timed(callback_timing, "completion_write"):
            atomic_write_json(completion_path, {
                "schema": "datafarm.native-online-callback-complete/1", "host_clock": HOST_CLOCK,
                "callback_id": callback["callback_id"], "invocation_id": invocation_id,
                "source": callback_ref, "host_timing": deepcopy(callback_timing),
                "frames": [{"sequence": r["sequence"], "status": r["status"],
                            "host_timing": deepcopy(r["host_timing"])} for r in captured],
                "write_finished": all(r["write_finished"] for r in captured)}, fsync_dir=True)
        callback_ref["completion"] = {"path": str(completion_path), "sha256": sha256_file(completion_path)}
        callback_ref["host_timing"] = callback_timing

    def _invocation(self, kind, state):
        start = host_stamp()
        invocation = {"kind": kind, "control_step": state.get("control_step"),
                      "time_s": state.get("time_s"), "host_start": start,
                      "sequence": len(self.callback_invocations), "render_request_id": self.request_id}
        invocation["invocation_id"] = sha256_json(invocation)
        self.callback_invocations.append(invocation)
        return invocation

    def on_state(self, state, action_event):
        """Called after recorder.measured; render errors never replace physics verdict."""
        invocation = self._invocation("on_state", state)
        try:
            if state["control_step"] != self.last_step + 1:
                raise ValueError("ONLINE_STATE_CALLBACK_ORDER")
            self.last_step = state["control_step"]
            if state["control_step"] % self.request["every_n_steps"] == 0:
                self._capture("periodic", state, {"kind": "native_measured_state", **deepcopy(action_event)},
                              invocation["invocation_id"])
        except Exception as error:
            self.errors.append({"stage": "on_state", "control_step": state.get("control_step"),
                                "reason": f"{type(error).__name__}: {error}"})
        finally:
            invocation["host_timing"] = host_interval(invocation["host_start"], host_stamp())

    def on_terminal(self, event, state):
        """Always fresh-render terminal even when periodic sampled the same step."""
        invocation = self._invocation("on_terminal", state)
        try:
            if self.terminal is not None:
                raise ValueError("ONLINE_TERMINAL_DUPLICATE")
            self.terminal = deepcopy(event)
            self._capture("terminal", state, event, invocation["invocation_id"])
        except Exception as error:
            self.errors.append({"stage": "on_terminal", "reason": f"{type(error).__name__}: {error}"})
        finally:
            invocation["host_timing"] = host_interval(invocation["host_start"], host_stamp())

    def bind_episode(self, reference, sealed_event):
        if self.closed:
            raise ValueError("native online capture already closed")
        if sealed_event != self.terminal:
            self.errors.append({"stage": "bind_episode", "reason": "ONLINE_SEALED_EVENT_MISMATCH"})
        else:
            self.episode_ref = deepcopy(reference)

    def close(self):
        """Finish render/write before exposing a standalone source-bound manifest."""
        if self.closed:
            return deepcopy(self.close_result)
        close_start = host_stamp()
        close_timing, renderer_closes = {}, []
        for renderer in self.renderers.values():
            renderer_timing = {}
            renderer_closes.append(renderer_timing)
            try:
                with timed(renderer_timing, "renderer_close_flush"):
                    renderer.close()
            except Exception as error:
                self.errors.append({"stage": "renderer_close", "reason": f"{type(error).__name__}: {error}"})
        for row in self.frames:
            if row["status"] == "ok":
                try:
                    if sha256_file(row["image"]["path"]) != row["image"]["sha256"]:
                        raise ValueError("ONLINE_FINAL_IMAGE_HASH_MISMATCH")
                except Exception as error:
                    self.errors.append({"stage": "write_readback", "sequence": row["sequence"],
                                        "reason": f"{type(error).__name__}: {error}"})
            try:
                receipt = row["write_receipt"]
                if sha256_file(receipt["path"]) != receipt["sha256"]:
                    raise ValueError("ONLINE_FINAL_FRAME_WRITE_RECEIPT_HASH_MISMATCH")
            except Exception as error:
                self.errors.append({"stage": "write_readback", "sequence": row["sequence"],
                                    "artifact_type": "frame.write_receipt",
                                    "reason": f"{type(error).__name__}: {error}"})
        for reference in self.callbacks:
            try:
                if sha256_file(reference["path"]) != reference["sha256"]:
                    raise ValueError("ONLINE_FINAL_CALLBACK_HASH_MISMATCH")
            except Exception as error:
                self.errors.append({"stage": "write_readback", "path": reference["path"],
                                    "reason": f"{type(error).__name__}: {error}"})
            try:
                completion = reference["completion"]
                if sha256_file(completion["path"]) != completion["sha256"]:
                    raise ValueError("ONLINE_FINAL_CALLBACK_COMPLETION_HASH_MISMATCH")
            except Exception as error:
                self.errors.append({"stage": "write_readback", "path": reference["path"],
                                    "artifact_type": "callback.completion",
                                    "reason": f"{type(error).__name__}: {error}"})
        terminal_rows = [f for f in self.frames if f["event_kind"] == "terminal"]
        periodic_steps = [json_row["control_step"] for json_row in self.frames
                          if json_row["event_kind"] == "periodic"]
        terminal_step = self.terminal.get("control_step") if self.terminal is not None else None
        expected_periodic = ([step for step in range(0, terminal_step + 1, self.request["every_n_steps"])
                              for _ in self.cameras] if type(terminal_step) is int else [])
        complete = (not self.errors and periodic_steps == expected_periodic
                    and self.episode_ref is not None and self.terminal is not None
                    and self.terminal.get("trace_complete") is True
                    and len(terminal_rows) == len(self.cameras)
                    and bool(self.frames) and all(f["status"] == "ok" and f["write_finished"] for f in self.frames))
        self.manifest = {"schema": SCHEMA, "mode": MODE, "episode_id": self.episode_id,
                         "host_clock": HOST_CLOCK, "setup_host_timing": self.setup_timing,
                         "callback_invocations": self.callback_invocations,
                         "renderer_close_flush": renderer_closes,
                         "host_close_start": close_start,
                         "close_flush_receipt_path": str(self.output / "close-flush.json"),
                         "episode_ref": self.episode_ref, "scene_ref": self.scene_ref,
                         "runtime_ref": self.runtime_ref, "expert_ref": self.expert_ref,
                         "render_request_id": self.request_id, "render_request": self.render_request,
                         "source_sha256": self.sources, "terminal_event": self.terminal,
                         "callbacks": self.callbacks, "frames": self.frames, "errors": self.errors,
                         "status": "complete" if complete else "failed",
                         "completion_status": "complete" if complete else ("partial" if any(f["image"] for f in self.frames) else "failed"),
                         "write_finished": True,
                         "resources": {"max_artifact_bytes": self.request["max_artifact_bytes"],
                             "max_working_set_bytes": self.request["max_working_set_bytes"],
                             "artifact_bytes": self.bytes_written,
                             "terminal_reserve_bytes": self.terminal_reserve_bytes,
                             "memory_samples": self.resource_samples},
                         "missing_frames": [{"sequence": f["sequence"], "camera_id": f["camera_id"],
                             "event_kind": f["event_kind"], "reason": f["reason"]}
                             for f in self.frames if f["status"] != "ok"],
                         "render_closed": not any(e["stage"] == "renderer_close" for e in self.errors),
                         "created_at": utc_now(), "same_host": True,
                         "model_time_offset_s": self.model_time_offset,
                         "expected_periodic_steps_per_camera": expected_periodic,
                         "capture_coverage_complete": periodic_steps == expected_periodic,
                         "calibration_pixel_verification": "unverified",
                         "dataset_admission": "unverified", "data_kind": "simulation_synthetic"}
        path = self.output / "manifest.json"
        with timed(close_timing, "manifest_write"):
            atomic_write_json(path, self.manifest, fsync_dir=True)
            manifest_hash = sha256_file(path)
        close_timing["close_flush"] = host_interval(close_start, host_stamp())
        receipt_path = self.output / "close-flush.json"
        with timed(close_timing, "close_receipt_write"):
            atomic_write_json(receipt_path, {
                "schema": "datafarm.native-online-close-flush/1", "host_clock": HOST_CLOCK,
                "episode_id": self.episode_id, "manifest_path": str(path),
                "manifest_sha256": manifest_hash, "host_timing": deepcopy(close_timing),
                "renderer_close_flush": renderer_closes, "write_finished": True,
                "pending_writes": 0, "status": self.manifest["status"]}, fsync_dir=True)
        self.closed = True
        self.close_result = {**deepcopy(self.manifest), "manifest_path": str(path),
                             "manifest_sha256": manifest_hash, "host_timing": close_timing,
                             "close_flush_receipt": {"path": str(receipt_path),
                                                     "sha256": sha256_file(receipt_path)}}
        return deepcopy(self.close_result)


def capture_failure(host, request, *, episode_id, scene_ref, runtime_ref, expert_ref,
                    source_sha256, stage, error):
    """Best-effort unique setup/close failure receipt, never a physics verdict.

    Failed existing output must not overwrite an earlier manifest or PNG. If the
    destination is inaccessible, return an explicit unwritten receipt instead.
    """
    failure_start, failure_timing = host_stamp(), {}
    from datafarm.kernel.identifiers import logical_id
    logical_id(episode_id, label="episode_id")
    try:
        request_id = sha256_json(request)
    except (TypeError, ValueError):
        request_id = None
    sources = {**deepcopy(source_sha256), "datafarm.render.native_online_capture": sha256_file(__file__)}
    receipt = {"schema": SCHEMA, "mode": MODE, "episode_id": episode_id,
               "scene_ref": deepcopy(scene_ref), "runtime_ref": deepcopy(runtime_ref),
               "expert_ref": deepcopy(expert_ref), "source_sha256": sources,
               "render_request": deepcopy(request), "render_request_id": request_id,
               "status": "failed", "frames": [], "same_host": True,
               "host_clock": HOST_CLOCK, "host_failure_start": failure_start,
               "errors": [{"stage": stage, "reason": f"{type(error).__name__}: {error}"}],
               "write_finished": False, "manifest_path": None, "manifest_sha256": None,
               "data_kind": "simulation_synthetic", "dataset_admission": "unverified"}
    try:
        output = request.get("output") if isinstance(request, dict) else None
        if not isinstance(output, str) or not output:
            raise ValueError("failure receipt output unavailable")
        directory = Path(output) / episode_id
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / ("capture-failure-" + uuid4().hex + ".json")
        receipt["write_finished"] = True
        with timed(failure_timing, "failure_receipt_write"):
            atomic_write_json(path, receipt, fsync_dir=True)
        failure_timing["failure"] = host_interval(failure_start, host_stamp())
        return {**receipt, "manifest_path": str(path), "manifest_sha256": sha256_file(path),
                "host_timing": failure_timing}
    except Exception as write_error:
        receipt["write_finished"] = False
        receipt["errors"].append({"stage": "failure_receipt_write",
                                 "reason": f"{type(write_error).__name__}: {write_error}"})
        failure_timing["failure"] = host_interval(failure_start, host_stamp())
        receipt["host_timing"] = failure_timing
        return receipt
