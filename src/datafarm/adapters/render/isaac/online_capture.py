"""Same-host IsaacLab camera capture; no physics/state replay or admission claims.

Imports are CPU safe. Isaac/torch imports occur only when creating live cameras.
The pinned v3.0.0 Camera API uses XYZW for both ``set_world_poses`` and
``quat_w_ros`` (unlike v2.x WXYZ), and ``instance_segmentation`` for IDs.
See ``OFFICIAL_COMMIT``: camera/camera.py:498-542 and camera_data.py:217-228
under source/isaaclab/isaaclab/sensors. ROS specifies optical axes, not a
quaternion component reorder.
"""
from __future__ import annotations

from copy import deepcopy
import os
import json
import tempfile
import math
from pathlib import Path
from typing import Mapping

import numpy as np

from datafarm.adapters.sim.isaac_scene import PRIM_ROOT, prim_name
from datafarm.ir import render_spec
from datafarm.kernel.io import atomic_write_json, sha256_file, sha256_json
from datafarm.render import plan
from datafarm.render.native_online_capture import (capture_estimate, capture_budget_check,
    capture_memory, encode_capture_file)

SCHEMA = "datafarm.observation-capture/1"
MAPPING_SCHEMA = "datafarm.segmentation-mapping/1"
MODE = "isaac_online_same_host_post_physics_step"
SEGMENTATION = "instance_segmentation"
MAX_METADATA_BYTES = 1048576
VIDEO_FRAME_OVERHEAD_BYTES = 65536
VIDEO_CONTAINER_RESERVE_BYTES = 1048576
OFFICIAL_COMMIT = "e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4"


def _array(value):
    value = value.torch if hasattr(value, "torch") else value
    value = value.detach().cpu().numpy() if hasattr(value, "detach") else value
    return np.asarray(value)


def native_labels(value, height, width):
    """Strip ONLY camera batch/channel axes; never recolor/remap raw IDs."""
    labels = _array(value)
    if labels.shape == (1, height, width, 1):
        labels = labels[0, ..., 0]
    elif labels.shape == (1, height, width):
        labels = labels[0]
    elif labels.shape == (height, width, 1):
        labels = labels[..., 0]
    if labels.shape != (height, width) or labels.dtype.kind not in "iu" or (labels < 0).any():
        raise ValueError("native segmentation must be a nonnegative integer HxW ID grid, not RGBA")
    return labels


def entity_prim_paths(graph):
    result = {n["node_id"]: f"{PRIM_ROOT}/{prim_name(n['node_id'])}" for n in graph["nodes"]}
    if len(set(result.values())) != len(result):
        raise ValueError("scene entity prim paths collide")
    return result


def native_mapping(info, paths, labels):
    """Resolve every native idToLabels entry, including zero-pixel entities.

    Paths come from the source-bound loader, never entity-name heuristics or 3D
    projection. Missing/incomplete mapping is unreliable, not invisible proof.
    """
    mapping, background, reasons = [], [], []
    native = info.get("idToLabels") if isinstance(info, Mapping) else None
    if not isinstance(native, Mapping):
        return [], [], ["NATIVE_ID_TO_LABELS_UNAVAILABLE"]
    seen = set()
    for raw_id, raw_path in native.items():
        try:
            if isinstance(raw_id, bool) or not (isinstance(raw_id, (int, np.integer)) or
                                              isinstance(raw_id, str) and raw_id.isdecimal()):
                raise ValueError()
            object_id = int(raw_id)
            if object_id < 0 or object_id in seen:
                raise ValueError()
        except (ValueError, TypeError):
            reasons.append("NATIVE_ID_INVALID_OR_DUPLICATE")
            continue
        seen.add(object_id)
        if raw_path == "BACKGROUND":
            background.append(object_id)
            continue
        if raw_path == "UNLABELLED":
            # Native reserved unlabelled pixels have no known entity. This is
            # explicit unknown ownership, never foreground identity or fabricated background.
            mapping.append({"object_id": object_id, "entity_id": None})
            continue
        if raw_path == "/World/ground" or isinstance(raw_path, str) and raw_path.startswith("/World/ground/"):
            mapping.append({"object_id": object_id, "entity_id": None})
            continue
        matches = [entity for entity, path in paths.items() if isinstance(raw_path, str)
                   and (raw_path == path or raw_path.startswith(path + "/"))]
        if len(matches) != 1:
            reasons.append("NATIVE_PRIM_ID_NOT_SOURCE_BOUND")
            continue
        mapping.append({"object_id": object_id, "entity_id": matches[0]})
    covered = {entry["entity_id"] for entry in mapping if entry["entity_id"] is not None}
    if covered != set(paths):
        reasons.append("NATIVE_ENTITY_IDS_INCOMPLETE")
    # UNLABELLED is not silently called background or assigned an invented ID.
    known = {entry["object_id"] for entry in mapping} | set(background)
    if set(np.unique(labels).tolist()) - known:
        reasons.append("VISIBLE_NATIVE_IDS_UNMAPPED")
    return mapping, background, sorted(set(reasons))



REGISTRY_SOURCE = "isaac_rtx.StableIdMapPtr+StableIdSemanticIdMapPtr"
REGISTRY_MEDIA = "application/octet-stream"
REGISTRY_KIND = "render.native-instance-registry"


def _registry_decoders():
    # Official Lab decoder; never import Isaac/warp during CPU module import.
    from isaaclab_ov.renderers.ovrtx_annotator_utils import (
        decode_stable_id_map, decode_stable_id_semantic_id_map,
    )
    return decode_stable_id_map, decode_stable_id_semantic_id_map



def _decode_registry_paths(buffer, *, aliases=None):
    """Exact current native layout for CPU recovery, NOT a legacy/runtime fallback.

    Mirrors v3.0.0 tools in source/isaaclab_ov/isaaclab_ov/renderers/
    ovrtx_annotator_utils.py. Live capture must also use the official decoders.
    """
    raw = np.ascontiguousarray(buffer).view(np.uint8).reshape(-1)
    count = int.from_bytes(raw[-4:].tobytes(), "little")
    entry_dtype = np.dtype([("id", "<u4", (4,)), ("length", "<u4"), ("offset", "<u4")])
    end = raw.size - 4
    entries_end = count * entry_dtype.itemsize
    if entries_end > end:
        raise ValueError("NATIVE_REGISTRY_IDENTIFIER_BOUNDS_INVALID")
    result = {}
    declared = {}
    for entry in raw[:entries_end].view(entry_dtype):
        key = tuple(int(word) for word in entry["id"])
        start = int(entry["offset"])
        stop = start + int(entry["length"])
        # Official decoder measures offset from the whole buffer, and does not
        # require it to follow the entry table (zero-length native entries can
        # use offset zero). Do not reinterpret offsets relative to labels.
        if stop > end:
            raise ValueError("NATIVE_REGISTRY_IDENTIFIER_BOUNDS_INVALID")
        path = raw[start:stop].tobytes().decode("utf-8").rstrip("\x00").rstrip()
        # RTX can declare a mesh and its material child under one stable ID.
        # Match official last-entry semantics ONLY for an ancestor/descendant
        # chain; unrelated paths are not aliases. Raw entries remain preserved.
        if key in result and result[key] != path:
            if not all(previous == path or
                       (previous.startswith("/") and path.startswith("/") and
                        (previous.startswith(path + "/") or path.startswith(previous + "/")))
                       for previous in declared[key]):
                raise ValueError("NATIVE_REGISTRY_IDENTIFIER_PATH_CONFLICT")
        declared.setdefault(key, []).append(path)
        result[key] = path
    if aliases is not None:
        aliases.extend({"stable_id": list(key), "paths_in_native_order": paths,
                        "selected_path": result[key]} for key, paths in declared.items() if len(paths) > 1)
    return result


def _decode_registry_instances(buffer):
    # Same native 32-byte layout as official decode_stable_id_semantic_id_map.
    entries = np.ascontiguousarray(buffer).view(np.uint8).reshape(-1).view("<u4").reshape(-1, 8)
    return [(tuple(int(word) for word in row[:4]), int(row[4])) for row in entries]

def decode_instance_registry(stable, instances, *, decoders=None):
    """Decode same-frame host snapshots; array index -> ID is the native contract."""
    if not isinstance(stable, bytes) or not isinstance(instances, bytes):
        raise ValueError("NATIVE_REGISTRY_BYTES_REQUIRED")
    if (len(stable) < 4 or not instances or len(instances) % 32
            or len(stable) + len(instances) > MAX_METADATA_BYTES):
        raise ValueError("NATIVE_REGISTRY_SIZE_INVALID")
    decode_paths, decode_instances = decoders or (_decode_registry_paths, _decode_registry_instances)
    bounded_paths = _decode_registry_paths(np.frombuffer(stable, dtype=np.uint8))
    paths = bounded_paths if decoders is None else decode_paths(np.frombuffer(stable, dtype=np.uint8))
    if paths != bounded_paths:
        raise ValueError("NATIVE_REGISTRY_IDENTIFIER_DECODE_MISMATCH")
    bounded_pairs = _decode_registry_instances(np.frombuffer(instances, dtype=np.uint8))
    pairs = bounded_pairs if decoders is None else decode_instances(np.frombuffer(instances, dtype=np.uint8))
    if pairs != bounded_pairs:
        raise ValueError("NATIVE_REGISTRY_INSTANCE_DECODE_MISMATCH")
    if len(pairs) != len(instances) // 32:
        raise ValueError("NATIVE_REGISTRY_ENTRY_COUNT_INVALID")
    result = {"0": "BACKGROUND", "1": "UNLABELLED"}
    seen = set()
    for index, (stable_id, _semantic_id) in enumerate(pairs):
        stable_id = tuple(stable_id)
        path = paths.get(stable_id)
        if stable_id in seen or not isinstance(path, str) or not path.startswith("/"):
            raise ValueError("NATIVE_REGISTRY_STABLE_ID_INVALID")
        seen.add(stable_id)
        result[str(index + 2)] = path
    return result


def copy_registry_host_buffer(attributes, *, remaining=MAX_METADATA_BYTES):
    """Validate BEFORE dereferencing the documented native host pointer; copy immediately."""
    import ctypes
    if not isinstance(attributes, Mapping):
        raise ValueError("NATIVE_REGISTRY_ATTRIBUTES_INVALID")
    # SdRenderVarPtr documents dataPtr as host OR CUDA. Its default is not proof:
    # require the actual device index (-1 for host) before ctypes dereference.
    # https://docs.omniverse.nvidia.com/kit/docs/omni.syntheticdata/latest/
    # GeneratedNodeDocumentation/OgnSdRenderVarPtr.html
    if attributes.get("outputs:cudaDeviceIndex") != -1:
        raise ValueError("NATIVE_REGISTRY_HOST_POINTER_UNCONFIRMED")
    pointer = attributes.get("outputs:dataPtr")
    size = attributes.get("outputs:bufferSize")
    if (type(size) is not int or size <= 0 or size > remaining
            or type(pointer) is not int or pointer <= 0):
        raise ValueError("NATIVE_REGISTRY_SIZE_OR_POINTER_INVALID")
    return ctypes.string_at(pointer, size)


def capture_instance_registry(camera, publish):
    """Read both map nodes for this render product only. No cross-frame ID cache."""
    try:
        from omni.syntheticdata import SyntheticData
        rp = camera._render_data.render_product.path
        decoders = _registry_decoders()
    except (ImportError, AttributeError):
        return None
    snapshots = {}
    remaining = MAX_METADATA_BYTES
    for name in ("StableIdMapPtr", "StableIdSemanticIdMapPtr"):
        try:
            attributes = SyntheticData.Get().get_node_attributes(
                name, ["outputs:dataPtr", "outputs:bufferSize", "outputs:cudaDeviceIndex"], rp)
        except KeyError:
            return None
        if not attributes or (attributes.get("outputs:dataPtr") == 0
                              and attributes.get("outputs:bufferSize") == 0):
            return None
        snapshots[name] = copy_registry_host_buffer(attributes, remaining=remaining)
        remaining -= len(snapshots[name])
    decoded = decode_instance_registry(*snapshots.values(), decoders=decoders)
    aliases = []
    _decode_registry_paths(np.frombuffer(snapshots["StableIdMapPtr"], dtype=np.uint8), aliases=aliases)
    return {"source": REGISTRY_SOURCE, "render_product": str(rp), "idToLabels": decoded,
            "memory_space": "host", "cuda_device_index": -1, "stable_id_aliases": aliases,
            "buffers": {name: {"ref": publish(REGISTRY_KIND, raw, REGISTRY_MEDIA),
                               "size_bytes": len(raw)} for name, raw in snapshots.items()}}


def registry_mapping_info(info, *, read_buffer=None, decoders=None):
    """Merge explicit native IDs only after raw/registry consistency and byte verification.

    Raw per-frame metadata remains unchanged on disk. Recovery must re-decode
    the hash-verified buffers, not trust the persisted decoded table.
    """
    if not isinstance(info, Mapping) or "instance_registry" not in info:
        return info
    registry = info["instance_registry"]
    if not isinstance(registry, Mapping) or registry.get("source") != REGISTRY_SOURCE:
        raise ValueError("NATIVE_REGISTRY_SOURCE_INVALID")
    decoded = registry.get("idToLabels")
    if read_buffer is not None:
        buffers = registry.get("buffers")
        names = ("StableIdMapPtr", "StableIdSemanticIdMapPtr")
        if not isinstance(buffers, Mapping) or set(buffers) != set(names):
            raise ValueError("NATIVE_REGISTRY_BUFFERS_INVALID")
        raw = []
        remaining = MAX_METADATA_BYTES
        for name in names:
            entry = buffers[name]
            size = entry.get("size_bytes")
            if type(size) is not int or size <= 0 or size > remaining:
                raise ValueError("NATIVE_REGISTRY_SIZE_INVALID")
            value = read_buffer(entry["ref"], size)
            if len(value) != size:
                raise ValueError("NATIVE_REGISTRY_SIZE_MISMATCH")
            raw.append(value)
            remaining -= size
        verified = decode_instance_registry(*raw, decoders=decoders)
        if "stable_id_aliases" in registry:
            aliases = []
            _decode_registry_paths(np.frombuffer(raw[0], dtype=np.uint8), aliases=aliases)
            if registry["stable_id_aliases"] != aliases:
                raise ValueError("NATIVE_REGISTRY_ALIAS_EVIDENCE_MISMATCH")
        if decoded != verified:
            raise ValueError("NATIVE_REGISTRY_DECODE_MISMATCH")
        decoded = verified
    if not isinstance(decoded, Mapping):
        raise ValueError("NATIVE_REGISTRY_MAPPING_INVALID")
    native = info.get("idToLabels", {})
    if not isinstance(native, Mapping):
        raise ValueError("NATIVE_ID_TO_LABELS_INVALID")
    seen = set()
    for key, path in native.items():
        if isinstance(key, bool) or not str(key).isdecimal() or int(key) in seen:
            raise ValueError("NATIVE_ID_INVALID_OR_DUPLICATE")
        seen.add(int(key))
        if decoded.get(str(int(key))) != path:
            raise ValueError("NATIVE_REGISTRY_ID_PATH_CONFLICT")
    return {**info, "idToLabels": dict(decoded)}

def measured_camera_world(view, graph, state, descriptor=None):
    """Physical mounts follow measured entities/links; virtual poses stay explicit."""
    if view["kind"] == "virtual":
        return plan.pose_matrix(view["pose"])
    camera = next(c for c in graph["cameras"] if c["camera_id"] == view["camera_id"])
    frames = {f["frame_id"]: f for f in graph.get("frames", [])}

    def frame(name, visited=()):
        if name in visited:
            raise ValueError("cyclic camera frame")
        if name == "world":
            return np.eye(4)
        if name in state["entities"]:
            value = state["entities"][name]
            if value.get("availability") != "available":
                raise ValueError("camera mount measurement unavailable")
            return plan.pose_matrix(value)
        if name not in frames:
            raise ValueError("camera mount is not measured or declared")
        declared = frames[name]
        return frame(declared.get("parent_frame_id") or "world", (*visited, name)) @ plan.pose_matrix(declared["pose"])

    if camera.get("link") is None:
        mount = frame(camera["mount"])
    else:
        links = state["entities"][camera["mount"]]["links"]
        link = camera["link"]
        if link in links:
            mount = plan.pose_matrix(links[link])
        elif descriptor is not None:
            body, offset = plan.link_mount(descriptor, link, list(links))
            mount = plan.pose_matrix(links[body]) @ offset
        else:
            raise ValueError("camera link missing from actual measurements")
    return mount @ plan.optical_offset(camera)


def validate_capture_spec(spec, graph):
    render_spec.validate(spec, graph)
    if spec["engine"] not in (render_spec.ENGINE, render_spec.NEWTON_ENGINE):
        raise ValueError("Isaac capture requires an Isaac renderer")
    if "capture" in spec:
        raise ValueError("offline terminal replay policy is not an online capture policy")
    camera_paths = [prim_name(v["view_id"]) for v in spec["views"]]
    if len(set(camera_paths)) != len(camera_paths):
        raise ValueError("RenderSpec view IDs collide in native camera prim paths")
    variants = spec["variants"]
    if len(variants) != len(spec["views"]) or {v["view"] for v in variants} != {v["view_id"] for v in spec["views"]}:
        raise ValueError("one baseline variant per view required for single live episode")
    if any(v["material_set"] for v in variants):
        raise ValueError("online capture retains source materials; recapture material variants separately")
    # All cameras observe ONE advancing world. RTX requires explicit lighting;
    # permit that shared baseline, never per-view lighting mutations.
    if spec["engine"] == render_spec.ENGINE:
        baseline = set(variants[0]["light_set"])
        if len({prim_name(light_id) for light_id in baseline}) != len(baseline):
            raise ValueError("baseline light IDs collide in native prim paths")
        if any(set(v["light_set"]) != baseline for v in variants):
            raise ValueError("online RTX cameras require one shared baseline light set; recapture separately")
    for view in spec["views"]:
        k = plan.view_intrinsics(spec, graph, view["view_id"])
        if any(type(k[x]) is not int or not 1 <= k[x] <= 4096 for x in ("width", "height")):
            raise ValueError("capture resolution must be bounded integer pixels")


def validate_renderer_settings(spec, settings=None):
    """Explicit runtime settings, not camera-role inference or a backend fallback."""
    if settings is None:
        return {}
    if (not isinstance(settings, dict) or set(settings) != {"enable_scene_partitioning"}
            or type(settings["enable_scene_partitioning"]) is not bool):
        raise ValueError("renderer_settings requires boolean enable_scene_partitioning")
    if spec["engine"] != render_spec.ENGINE:
        raise ValueError("scene partitioning settings require Isaac RTX")
    return deepcopy(settings)


def camera_renderer_settings(cameras, requested):
    """Read Camera.cfg only; configuration evidence is not GPU-effect evidence.

    Legacy/default cameras lacking this API stay explicitly unknown. An explicit
    override requires a readable matching config on every camera, fail-closed.
    """
    result = {}
    for view_id, camera in cameras.items():
        cfg = getattr(camera, "cfg", None)
        renderer = getattr(cfg, "renderer_cfg", None)
        value = getattr(renderer, "enable_scene_partitioning", None)
        known = type(value) is bool
        if requested and (not known or value != requested["enable_scene_partitioning"]):
            raise ValueError(f"renderer config readback differs from requested settings: {view_id}")
        result[view_id] = {
            "status": "available" if known else "unknown",
            "method": "Camera.cfg.renderer_cfg_not_GPU_effect_verification",
            "settings": {"enable_scene_partitioning": value} if known else {},
        }
    return result


def create_cameras(sim, spec, graph, *, renderer_settings=None):
    """Call before sim.reset; no unsupported fast-name or implicit backend swap."""
    validate_capture_spec(spec, graph)
    settings = validate_renderer_settings(spec, renderer_settings)
    import isaaclab.sim as sim_utils
    from isaaclab.sensors import Camera, CameraCfg
    from isaaclab.sim.spawners.sensors.sensors_cfg import OpenCvPinholeDistortionCfg
    if spec["engine"] == render_spec.NEWTON_ENGINE:
        from isaaclab_newton.renderers import NewtonWarpRendererCfg as RendererCfg
    else:
        from isaaclab_physx.renderers import IsaacRtxRendererCfg as RendererCfg
        from datafarm.adapters.render.isaac.playback import spawn_lights
        # Once before reset/capture, not once per view or measured control step.
        # This changes only explicit RenderSpec lighting, never physics or motion.
        spawn_lights(spec, spec["variants"][0]["light_set"])
    cameras = {}
    for view in spec["views"]:
        k = plan.view_intrinsics(spec, graph, view["view_id"])
        renderer = RendererCfg(colorize_instance_segmentation=False, semantic_filter="datafarm_entity:*", **settings)
        supported = {str(kind) for kind in renderer.supported_output_types()}
        data_types = ["rgb"] + ([SEGMENTATION] if SEGMENTATION in supported else [])
        spawn = sim_utils.PinholeCameraCfg.from_intrinsic_matrix(
            [k["fx"], 0., k["cx"], 0., k["fy"], k["cy"], 0., 0., 1.],
            width=k["width"], height=k["height"],
            clipping_range=(view.get("near_clip_m", render_spec.DEFAULT_NEAR_CLIP_M), render_spec.FAR_CLIP_M))
        spawn.distortion = OpenCvPinholeDistortionCfg(
            fx=k["fx"], fy=k["fy"], cx=k["cx"], cy=k["cy"],
            image_size=(k["width"], k["height"]), apply_lens_distortion=False)
        cameras[view["view_id"]] = Camera(CameraCfg(
            prim_path=f"{PRIM_ROOT}/QualificationCam{prim_name(view['view_id'])}",
            height=k["height"], width=k["width"], data_types=data_types,
            update_period=0., renderer_cfg=renderer, spawn=spawn))
    return cameras

class IsaacOnlineCapture:
    """Raw PNG+native-ID sidecars, driven by the existing EpisodeRecorder hooks.

    ``on_state`` is called only after recorder.initial/measured has validated the
    actual initialized/reset or post-step state. Render calls never step physics.
    Terminal off-stride RGB is a sidecar, NOT a fictitious CFR video frame.
    """
    def __init__(self, *, store, sim, graph, scene_ref, spec, cameras, output,
                 descriptor=None, max_frames=10000, max_artifact_bytes=1073741824,
                 max_working_set_bytes=268435456, passes=1, renderer_settings=None):
        validate_capture_spec(spec, graph)
        if set(cameras) != {v["view_id"] for v in spec["views"]}:
            raise ValueError("live camera set differs from RenderSpec")
        if any(type(v) is not int or v <= 0 for v in (max_frames, max_artifact_bytes, max_working_set_bytes, passes)):
            raise ValueError("positive explicit capture budgets required")
        self.renderer_settings = validate_renderer_settings(spec, renderer_settings)
        self.renderer_config_readback = camera_renderer_settings(cameras, self.renderer_settings)
        self.store, self.sim, self.graph = store, sim, deepcopy(graph)
        self.scene_ref, self.spec, self.cameras = deepcopy(scene_ref), deepcopy(spec), cameras
        self.output, self.descriptor = Path(output), descriptor
        if self.output.exists() and any(self.output.iterdir()):
            raise FileExistsError("fresh capture media directory required; no overwrite of prior attempts")
        self.output.mkdir(parents=True, exist_ok=True)
        self.max_frames, self.max_artifact_bytes, self.passes = max_frames, max_artifact_bytes, passes
        self.max_working_set_bytes = max_working_set_bytes
        self.resource_samples = []
        self.terminal_frames = {}
        self._terminal = False
        self.terminal_reserve_bytes = sum(self._estimate(v, terminal=True)["artifact_bytes"]
            for v in spec["views"])
        self.paths = entity_prim_paths(graph)
        self.frames = {v["view_id"]: [] for v in spec["views"]}
        self.encoders, self.intrinsics = {}, {}
        self.video_refs = {}
        self.video_reservations = {}
        self.requested_frames = {}
        self.bytes_written, self.last_step, self.last_state = 0, -1, None
        self.closed = False
        self.errors = []

    def _estimate(self, view, *, terminal):
        estimate = capture_estimate(plan.view_intrinsics(self.spec, self.graph, view["view_id"]),
                                    segmentation=True)
        # Two explicitly bounded JSON artifacts: native info and source mapping.
        estimate["artifact_bytes"] += 2 * MAX_METADATA_BYTES
        estimate["working_set_bytes"] += 2 * MAX_METADATA_BYTES
        if not terminal:
            estimate["artifact_bytes"] += estimate["rgb_raw_bytes"] + VIDEO_FRAME_OVERHEAD_BYTES
            if view["view_id"] not in getattr(self, "video_reservations", {}):
                estimate["artifact_bytes"] += VIDEO_CONTAINER_RESERVE_BYTES
        return estimate

    def _reserve_bytes(self):
        remaining_terminal = sum(self._estimate(v, terminal=True)["artifact_bytes"]
            for v in self.spec["views"] if v["view_id"] not in self.terminal_frames)
        return remaining_terminal + sum(self.video_reservations.values())

    def _metadata_file(self, value):
        descriptor, path = tempfile.mkstemp(prefix=".capture-metadata-", dir=self.output)
        count = 0
        try:
            with os.fdopen(descriptor, "wb") as stream:
                for token in json.JSONEncoder(sort_keys=True, separators=(",", ":"),
                        ensure_ascii=False, allow_nan=False).iterencode(value):
                    chunk = token.encode("utf-8")
                    count += len(chunk)
                    if count > MAX_METADATA_BYTES:
                        raise ValueError("CAPTURE_METADATA_BUDGET_EXHAUSTED "
                            f"observed_bytes={count} max_bytes={MAX_METADATA_BYTES}")
                    stream.write(chunk)
            return Path(path)
        except BaseException:
            Path(path).unlink(missing_ok=True)
            raise

    def _put_metadata(self, kind, value, *, media=None):
        path = self._metadata_file(value)
        try:
            if media is not None:
                return self._put_file(kind, path, media)
            size = path.stat().st_size
            self._check_artifact(size)
            ref = self.store.put_json(kind, value).to_dict()
            self.bytes_written += size
            return ref
        finally:
            path.unlink(missing_ok=True)

    def _check_artifact(self, size, *, release_video=None):
        reserve = self._reserve_bytes()
        if release_video is not None:
            reserve -= self.video_reservations.get(release_video, 0)
        if self.bytes_written + size + reserve > self.max_artifact_bytes:
            raise ValueError("CAPTURE_ARTIFACT_BUDGET_EXHAUSTED "
                f"observed_bytes={self.bytes_written + size + reserve} "
                f"max_bytes={self.max_artifact_bytes} reserved_finish_bytes={reserve}")

    def _put(self, kind, blob, media):
        # Small native metadata only; image/video arrays use the file publisher.
        self._check_artifact(len(blob))
        ref = self.store.put_bytes(kind, blob, media_type=media).to_dict()
        self.bytes_written += len(blob)
        return ref

    def _put_file(self, kind, path, media, *, release_video=None):
        size = Path(path).stat().st_size
        self._check_artifact(size, release_video=release_video)
        ref = self.store.put_file(kind, path, media_type=media).to_dict()
        self.bytes_written += size
        return ref

    def _array_file(self, kind, array, media, modality):
        descriptor, path = tempfile.mkstemp(prefix=".capture-", dir=self.output)
        os.close(descriptor)
        try:
            encode_capture_file(array, path, modality=modality)
            return self._put_file(kind, path, media)
        finally:
            Path(path).unlink(missing_ok=True)

    def _journal(self, view_id, row):
        index = next(i for i, v in enumerate(self.spec["views"]) if v["view_id"] == view_id)
        suffix = "-terminal" if self._terminal else ""
        atomic_write_json(self.output / f"frame-{index}-{row['control_step']}{suffix}.json", row)

    def _partial(self, error, *, stage, step=None):
        receipt = {"schema": "datafarm.capture-resource-receipt/1", "status": "partial",
            "not_admissible": True, "budget_scope": "incremental_cpu_readback_encoding_not_total_kit_gpu",
            "stage": stage, "control_step": step,
            "reason": f"{type(error).__name__}: {error}", "frames": self.frames,
            "terminal_frames": self.terminal_frames, "errors": self.errors,
            "video_refs": self.video_refs,
            "missing_video_views": sorted(set(self.cameras) - set(self.video_refs)),
            "resources": {"artifact_bytes": self.bytes_written,
                "max_artifact_bytes": self.max_artifact_bytes,
                "max_working_set_bytes": self.max_working_set_bytes,
                "terminal_reserve_bytes": self.terminal_reserve_bytes,
                "memory_samples": self.resource_samples,
                "metadata_max_bytes_per_artifact": MAX_METADATA_BYTES,
                "video_reservations": self.video_reservations,
                "video_reservation_policy": "raw_rgb_plus_bounded_overhead_actual_encoded_size_checked"},
            "missing_modalities": [{"view_id": vid, "control_step": step,
                "event_kind": kind, "modalities": [m for m, present in (
                    ("rgb", row.get("rgb_ref")),
                    ("segmentation", row.get("segmentation", {}).get("ref")),
                    ("native_info", row.get("native_info"))) if not present]}
                for (vid, step, kind), binding in self.requested_frames.items()
                for row in [next((r for r in (list(self.frames[vid]) if kind == "periodic" else
                    [self.terminal_frames.get(vid, {})]) if r.get("control_step") == step), binding)]
                if not row.get("rgb_ref") or not row.get("segmentation", {}).get("ref") or not row.get("native_info")],
            "missing_terminal_views": sorted(vid for vid in self.cameras
                if self.terminal_frames.get(vid, {}).get("status") != "complete")}
        atomic_write_json(self.output / "partial-receipt.json", receipt)
        return receipt

    def on_state(self, state, *, terminal=False):
        if self.closed:
            raise ValueError("capture already sealed")
        step = state["control_step"]
        if type(step) is not int or step < 0 or step < self.last_step:
            raise ValueError("capture state clock reversed")
        if not math.isfinite(state["time_s"]) or not math.isclose(state["time_s"], step / 120, rel_tol=0, abs_tol=1e-9):
            raise ValueError("capture timestamp differs from 120Hz measured source clock")
        if not terminal and step != self.last_step + 1:
            raise ValueError("capture callback must observe every measured control step")
        if terminal and self.last_state != {"control_step": step, "time_s": state["time_s"],
                                            "state_sha256": sha256_json(state)}:
            raise ValueError("terminal capture differs from last actual measured state")
        self.last_step, self.last_state = step, {"control_step": step, "time_s": state["time_s"],
                                                   "state_sha256": sha256_json(state)}
        self._terminal = terminal
        if terminal and self.terminal_frames:
            # Recorder.finish captures terminal evidence before publication.
            # Sealing must reuse the same complete evidence, not render twice.
            if set(self.terminal_frames) != set(self.cameras) or any(
                    row.get("status") != "complete" or
                    {key: row.get(key) for key in ("control_step", "time_s", "state_sha256")}
                    != self.last_state for row in self.terminal_frames.values()):
                raise ValueError("existing terminal capture is incomplete or differs from measured state")
            return
        wanted = [v for v in self.spec["views"] if (step % (120 // v["fps"]) == 0 or terminal)
                  and (terminal or not any(f["control_step"] == step for f in self.frames[v["view_id"]]))]
        if not wanted:
            return
        for v in wanted:
            self.requested_frames[(v["view_id"], step, "terminal" if terminal else "periodic")] = {
                "control_step": step, "time_s": state["time_s"], "state_sha256": sha256_json(state)}
        try:
            # Check every requested view before any camera.update/GPU readback.
            count = sum(len(rows) for rows in self.frames.values()) + len(self.terminal_frames)
            required = count + len(wanted) + (0 if terminal else len(self.cameras))
            if required > self.max_frames:
                raise ValueError(f"CAPTURE_FRAME_BUDGET_EXHAUSTED processing_stage=pre_readback "
                                 f"observed_frames={required} max_frames={self.max_frames}")
            estimates = [self._estimate(v, terminal=terminal) for v in wanted]
            # Publication is sequential, but all requested outputs and the fresh
            # terminal must fit, even if an early camera compresses very well.
            aggregate = {"working_set_bytes": max(e["working_set_bytes"] for e in estimates),
                         "artifact_bytes": sum(e["artifact_bytes"] for e in estimates)}
            capture_budget_check(estimate=aggregate, written=self.bytes_written,
                max_artifact_bytes=self.max_artifact_bytes,
                max_working_set_bytes=self.max_working_set_bytes,
                terminal_reserve=self._reserve_bytes())
            self.resource_samples.append(capture_memory())
            import torch
            # Renderer initialization may need a first render after reset.
            for view in wanted:
                cam = self.cameras[view["view_id"]]
                if not cam.is_initialized:
                    self.sim.render()
                    cam.update(0., force_recompute=True)
                world = measured_camera_world(view, self.graph, state, self.descriptor)
                pose = plan.matrix_pose(world)
                # IsaacLab 3.0 accepts XYZW here; do not apply the v2.x WXYZ reorder.
                cam.set_world_poses(torch.tensor([pose["position_m"]], device=self.sim.device),
                                    torch.tensor([pose["quaternion_xyzw"]], device=self.sim.device), convention="ros")
            for _ in range(self.passes):
                self.sim.render()
            for view in wanted:
                self._capture(view, state)
        except Exception as exc:
            self.errors.append({"control_step": step, "stage": "online_capture", "reason_code": type(exc).__name__, "reason": str(exc)})
            self._partial(exc, stage="online_capture", step=step)
            raise

    def _capture(self, view, state):
        view_id = view["view_id"]
        self.requested_frames[(view_id, state["control_step"], "terminal" if self._terminal else "periodic")] = {
            "control_step": state["control_step"], "time_s": state["time_s"],
            "state_sha256": sha256_json(state)}
        count = sum(len(f) for f in self.frames.values()) + len(self.terminal_frames)
        required = count + 1 + (0 if self._terminal else len(self.cameras))
        if required > self.max_frames:
            raise ValueError("CAPTURE_FRAME_BUDGET_EXHAUSTED processing_stage=pre_readback "
                             f"observed_frames={required} max_frames={self.max_frames}")
        self.requested_frames[(view_id, state["control_step"], "terminal" if self._terminal else "periodic")] = {
            "control_step": state["control_step"], "time_s": state["time_s"],
            "state_sha256": sha256_json(state)}
        estimate = self._estimate(view, terminal=self._terminal)
        capture_budget_check(estimate=estimate, written=self.bytes_written,
            max_artifact_bytes=self.max_artifact_bytes, max_working_set_bytes=self.max_working_set_bytes,
            terminal_reserve=self._reserve_bytes())
        if not self._terminal:
            self.video_reservations[view_id] = self.video_reservations.get(view_id, VIDEO_CONTAINER_RESERVE_BYTES) + (
                estimate["rgb_raw_bytes"] + VIDEO_FRAME_OVERHEAD_BYTES)
        camera = self.cameras[view_id]
        camera.update(0., force_recompute=True)
        k = plan.view_intrinsics(self.spec, self.graph, view_id)
        matrix = _array(camera.data.intrinsic_matrices)[0]
        expected = np.array([[k["fx"], 0., k["cx"]], [0., k["fy"], k["cy"]], [0., 0., 1.]])
        if not np.allclose(matrix, expected, rtol=0, atol=1e-3):
            raise ValueError("camera intrinsic readback differs from RenderSpec")
        raw = camera.data.output.get("rgb")
        if raw is None:
            raise ValueError("RGB_UNAVAILABLE")
        rgb = _array(raw)[0]
        if rgb.shape != (k["height"], k["width"], 3) or rgb.dtype != np.uint8:
            raise ValueError("renderer RGB is not raw uint8 HxWx3")
        # The pinned Lab3 ProxyArray exposes XYZW, including its .torch view.
        position, quaternion_xyzw = _array(camera.data.pos_w)[0], _array(camera.data.quat_w_ros)[0]
        actual = plan.pose_matrix({"position_m": position.tolist(), "quaternion_xyzw": quaternion_xyzw.tolist()})
        target = measured_camera_world(view, self.graph, state, self.descriptor)
        if not np.allclose(actual, target, rtol=0, atol=1e-3):
            raise ValueError("camera pose readback differs from measured mount")
        row = {"frame_index": len(self.frames[view_id]), "control_step": state["control_step"],
               "time_s": state["time_s"], "state_sha256": sha256_json(state),
               "rgb_ref": self._array_file("render.rgb", rgb, "image/png", "rgb"), "T_world_camera": plan.matrix_pose(actual),
               "native_info": None, "native_mapping": None, "segmentation": {}}
        row["event_kind"] = "terminal" if self._terminal else "periodic"
        # Persist RGB binding before segmentation conversion or video can fail.
        if self._terminal:
            self.terminal_frames[view_id] = row
        else:
            self.frames[view_id].append(row)
        self._journal(view_id, row)
        try:
            if not self._terminal and state["control_step"] % (120 // view["fps"]) == 0:
                from datafarm.adapters.render.isaac.video import Encoder
                if view_id not in self.encoders:
                    self.encoders[view_id] = Encoder(self.output / f"stream-{len(self.encoders)}.mp4",
                        width=k["width"], height=k["height"], fps=view["fps"], crf=self.spec["output"]["crf"])
                self.encoders[view_id].write(rgb)
            del rgb, raw
            raw_ids = camera.data.output.get(SEGMENTATION)
            if raw_ids is None:
                row["native_mapping"] = {"labels": [], "background_ids": [], "reliable": False,
                                         "reason_codes": ["NATIVE_SEGMENTATION_UNAVAILABLE"]}
                raise ValueError("NATIVE_SEGMENTATION_UNAVAILABLE")
            try:
                labels = native_labels(raw_ids, k["height"], k["width"])
            except (ValueError, TypeError):
                row["native_mapping"] = {"labels": [], "background_ids": [], "reliable": False,
                                         "reason_codes": ["NATIVE_SEGMENTATION_INVALID"]}
                raw = _array(raw_ids)
                if raw.dtype.kind in "iufb":
                    row["raw_invalid_segmentation_ref"] = self._array_file(
                        "render.invalid-native-buffer", raw, "application/x-npy", "segmentation")
                raise
            info = deepcopy(camera.data.info.get(SEGMENTATION) or {})
            registry = capture_instance_registry(camera, self._put)
            if registry is not None:
                info["instance_registry"] = registry
            checked_metadata = self._metadata_file(info or {})
            checked_metadata.unlink()
            row["native_info"] = self._put_metadata("render.native-segmentation-info", info,
                media="application/vnd.datafarm.native-renderer-info+json")
            row["segmentation"]["ref"] = self._array_file(
                "render.instance-labels", labels, "application/x-npy", "segmentation")
            try:
                mapping, background, reasons = native_mapping(registry_mapping_info(info), self.paths, labels)
            except ValueError as exc:
                row["native_mapping"] = {"labels": [], "background_ids": [], "reliable": False,
                                         "reason_codes": [str(exc)]}
                raise
            del labels, raw_ids
            row["native_mapping"] = {"labels": mapping, "background_ids": background,
                                     "reliable": not reasons, "reason_codes": reasons}
            self._journal(view_id, row)
            row["status"] = "complete"
        except Exception as exc:
            row.update(status="partial", reason=f"{type(exc).__name__}: {exc}")
            self._journal(view_id, row)
            self._partial(exc, stage="modality_write", step=state["control_step"])
            raise
        finally:
            self.resource_samples.append(capture_memory())
        self._journal(view_id, row)

    def finish(self, *, episode_ref, episode, engine):
        if episode.get("state_trace"):
            state = episode["state_trace"][-1]
            for vid in self.cameras:
                self.requested_frames[(vid, state["control_step"], "terminal")] = {
                    "control_step": state["control_step"], "time_s": state["time_s"],
                    "state_sha256": sha256_json(state)}
        try:
            return self._finish(episode_ref=episode_ref, episode=episode, engine=engine)
        except Exception as exc:
            self._partial(exc, stage="finish")
            raise

    def _finish(self, *, episode_ref, episode, engine):
        """Bind sealed Episode only after capture, then common RenderManifest/video."""
        if self.closed:
            raise ValueError("capture already sealed")
        if episode["setup"]["scene_ref"] != self.scene_ref:
            raise ValueError("captured scene differs from Episode")
        if not episode["termination"]["trace_complete"]:
            raise ValueError("partial Episode requires independent recovery; cannot seal complete capture")
        if self.errors or any(r.get("status") != "complete"
                              for rows in self.frames.values() for r in rows):
            raise ValueError("incomplete modality capture cannot seal complete capture")
        final_renderer_config = camera_renderer_settings(self.cameras, self.renderer_settings)
        if final_renderer_config != self.renderer_config_readback:
            raise ValueError("renderer config changed during capture")
        self.on_state(episode["state_trace"][-1], terminal=True)
        if any(self.terminal_frames.get(vid, {}).get("status") != "complete" for vid in self.cameras):
            raise ValueError("independent terminal capture incomplete")
        self.spec["episode"] = deepcopy(episode_ref)
        spec_ref = self.store.put_json("ir.render-spec", self.spec).to_dict()
        streams, frame_maps, capture_cameras = [], {}, []
        for view in self.spec["views"]:
            vid = view["view_id"]
            variant = next(v for v in self.spec["variants"] if v["view"] == vid)["variant_id"]
            cid = plan.stream_camera_id(self.spec, vid)
            intrinsic = plan.view_intrinsics(self.spec, self.graph, vid)
            intrinsic_ref = self.store.put_json("camera.intrinsics", intrinsic).to_dict()
            rows = list(self.frames[vid])
            terminal_row = self.terminal_frames[vid]
            for i, row in enumerate(rows):
                row = dict(row)
                row["frame_index"] = i
                rows[i] = row
            for row in rows + [terminal_row]:
                source = episode["state_trace"][row["control_step"]]
                if row["state_sha256"] != sha256_json(source) or row["time_s"] != source["time_s"]:
                    raise ValueError("captured frame is not bound to sealed source state")
            poses = [{key: row[key] for key in ("frame_index", "control_step", "time_s", "T_world_camera")} for row in rows]
            ext_ref = self.store.put_json("camera.extrinsics", {"convention": "opencv", "frames": poses}).to_dict()
            sidecars = []
            for row in rows + [terminal_row]:
                bound = deepcopy({key: row[key] for key in ("frame_index", "control_step", "time_s", "state_sha256", "rgb_ref", "segmentation")})
                if row["segmentation"]:
                    metadata = {"schema": MAPPING_SCHEMA, "episode_ref": episode_ref, "scene_ref": self.scene_ref,
                        "camera_id": cid, "view_id": vid, "variant_id": variant,
                        **{key: row[key] for key in ("frame_index", "control_step", "time_s", "state_sha256")},
                        "method": "instance_segmentation", "event_kind": row["event_kind"],
                        **row["native_mapping"], "native_info": row["native_info"]}
                    bound["segmentation"]["mapping_ref"] = self._put_metadata("segmentation-mapping", metadata)
                if row is terminal_row:
                    terminal_bound = {**deepcopy(bound), "event_kind": "terminal",
                        "T_world_camera": deepcopy(row["T_world_camera"]),
                        "intrinsics_ref": intrinsic_ref, "episode_ref": deepcopy(episode_ref),
                        "scene_ref": deepcopy(self.scene_ref)}
                else:
                    sidecars.append(deepcopy(bound))
            expected_steps = list(range(0, len(episode["state_trace"]), 120 // view["fps"]))
            sidecar_steps = expected_steps
            if [r["control_step"] for r in rows] != sidecar_steps:
                raise ValueError("captured frames missing expected periodic source steps")
            if terminal_row["control_step"] != episode["state_trace"][-1]["control_step"]:
                raise ValueError("terminal sidecar differs from final source step")
            periodic = self.frames[vid]
            periodic_poses = [{key: row[key] for key in ("frame_index", "control_step", "time_s", "T_world_camera")}
                              for row in periodic]
            periodic_ext_ref = self.store.put_json("camera.extrinsics", {
                "convention": "opencv", "frames": periodic_poses}).to_dict()
            encoder = self.encoders[vid]
            encoder.process.stdin.close()
            if encoder.process.wait(timeout=120) != 0:
                raise RuntimeError(f"ffmpeg failed writing {encoder.path}")
            video_size = Path(encoder.path).stat().st_size
            if video_size > self.video_reservations[vid]:
                raise ValueError("CAPTURE_VIDEO_BUDGET_EXHAUSTED "
                    f"observed_bytes={video_size} max_bytes={self.video_reservations[vid]} "
                    "processing_stage=finish_encoded_video")
            video = self._put_file("render.video", encoder.path, "video/mp4", release_video=vid)
            self.video_reservations.pop(vid)
            self.video_refs[vid] = video
            streams.append({"camera_id": cid, "view_id": vid, "variant_id": variant, "video": video,
                "intrinsics": intrinsic_ref, "extrinsics": periodic_ext_ref, "frame_count": len(periodic),
                "rgb_frames": [r["rgb_ref"] for r in periodic],
                **({"sync_group": view["sync_group"]} if "sync_group" in view else {})})
            frame_maps[variant] = [{"frame_index": i, "control_step": r["control_step"], "status": "ok", "reason": ""}
                                   for i, r in enumerate(periodic)]
            capture_cameras.append({"camera_id": cid, "view_id": vid, "variant_id": variant,
                "intrinsics_ref": intrinsic_ref, "extrinsics_ref": ext_ref, "frames": sidecars,
                "terminal_frame": terminal_bound})
        capture = {"schema": SCHEMA, "task_id": episode["setup"]["task_id"], "episode_ref": episode_ref,
                   "scene_ref": self.scene_ref, "cameras": capture_cameras, "mode": MODE,
                   "segmentation_scope": "internal_quality_sidecar_not_training_modality", "errors": self.errors, "raw_scope": "unmodified_renderer_rgb_and_native_integer_IDs",
                   "capture_code_sha256": sha256_file(__file__),
                   "terminal_frames": self.terminal_frames,
                   "resources": {"artifact_bytes": self.bytes_written,
                       "max_artifact_bytes": self.max_artifact_bytes,
                       "max_working_set_bytes": self.max_working_set_bytes,
                       "terminal_reserve_bytes": self.terminal_reserve_bytes,
                       "memory_samples": self.resource_samples,
                "metadata_max_bytes_per_artifact": MAX_METADATA_BYTES,
                "video_reservations": self.video_reservations,
                "video_reservation_policy": "raw_rgb_plus_bounded_overhead_actual_encoded_size_checked"},
                   "renderer_settings": deepcopy(self.renderer_settings),
                   "renderer_config_readback": deepcopy(final_renderer_config)}
        capture_ref = self.store.put_json("observation-capture", capture).to_dict()
        manifest = plan.manifest(spec_ref=spec_ref, spec=self.spec, engine=engine, streams=streams, frames=frame_maps,
            playback={"status": "unverified", "max_position_error_m": 0., "max_joint_error": 0., "tolerance_m": 0.,
                      "notes": "NOT replayed; raw RGB captured on advancing Isaac host. Replay/physical/task acceptance unverified."})
        manifest_ref = self.store.put_json("ir.render-manifest", manifest).to_dict()
        self.closed = True
        atomic_write_json(self.output / "capture-refs.json", {"capture_ref": capture_ref, "render_spec": spec_ref,
                                                            "render_manifest": manifest_ref, "episode_ref": episode_ref})
        return {"episode_ref": episode_ref, "render_spec": spec_ref, "render_manifest": manifest_ref,
                "capture_ref": capture_ref, "dataset_admission": "unverified"}


    def abort(self):
        """Stop only our unfinished encoders; retain partial media/raw frame journals."""
        failures = []
        for view, encoder in self.encoders.items():
            process = getattr(encoder, "process", None)
            if process is not None and process.poll() is None:
                try:
                    process.kill()
                    process.wait(timeout=10)
                except Exception as exc:
                    failures.append({"view_id": view, "reason_code": type(exc).__name__})
        self._partial(RuntimeError("capture aborted"), stage="abort")
        self.closed = True
        return failures
