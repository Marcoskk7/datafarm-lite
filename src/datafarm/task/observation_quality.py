"""Independent, source-bound observation admission; never edits captured Episodes.

All thresholds are task-scoped evidence, not universal hardware limits. Segmentation
is internal evidence only. This module does not render, train, or certify physics.
"""
from __future__ import annotations

from io import BytesIO
import math
from typing import Any

from datafarm.ir.episode_state import validate_state
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import is_finite_number, sha256_file, sha256_json, utc_now
from datafarm.kernel.schema import IDENTIFIER_PATTERN, validate_ref
from datafarm.kernel.store import ArtifactStore

SPEC_SCHEMA = "datafarm.task-quality-spec/1"
CAPTURE_SCHEMA = "datafarm.observation-capture/1"
RECEIPT_SCHEMA = "datafarm.observation-quality-receipt/1"


class QualityError(ValueError):
    """A fail-closed contract error with a stable machine-readable reason."""

    def __init__(self, code: str, detail: str):
        self.code = code
        super().__init__(detail)


def _need(ok: bool, code: str, detail: str) -> None:
    if not ok:
        raise QualityError(code, detail)


def _ref(value: Any) -> ArtifactRef:
    value = value.to_dict() if isinstance(value, ArtifactRef) else value
    validate_ref(value, "quality artifact reference")
    return ArtifactRef.from_dict(value)


def _load(store: ArtifactStore, value: Any) -> dict:
    return store.load(_ref(value))


def _decision(status: str, *reasons: str, **data: Any) -> dict:
    return {"status": status, "eligible": status == "pass", "reason_codes": list(reasons), **data}


def _and(decisions: list[dict]) -> dict:
    statuses = [d["status"] for d in decisions]
    status = next((s for s in ("fail", "abstain") if s in statuses),
                  "pass" if "pass" in statuses else "not_applicable")
    return _decision(status, *sorted({r for d in decisions for r in d["reason_codes"]}))


def _intervals(steps: list[int]) -> list[dict]:
    """Inclusive control-state intervals; action intervals use end_step exclusive."""
    out: list[dict] = []
    for step in sorted(set(steps)):
        if out and step == out[-1]["end_step"] + 1:
            out[-1]["end_step"] = step
        else:
            out.append({"start_step": step, "end_step": step})
    return out


def _source(store: ArtifactStore, value: dict, task_id: str, sources: dict) -> None:
    _need(isinstance(value, dict) and all(isinstance(value.get(k), str) and value[k]
          for k in ("basis", "scope")), "THRESHOLD_SOURCE_MISSING", "source needs basis/scope/ref")
    _need(value["scope"] == task_id, "THRESHOLD_SCOPE_MISMATCH", "threshold scope must equal task_id")
    ref = _ref(value["ref"])
    store.load_bytes(ref)
    sources[ref.sha256] = ref.to_dict()


def _threshold(store: ArtifactStore, value: dict, task_id: str, sources: dict,
               *, integer: bool = False, minimum: float = 0, maximum: float | None = None) -> float:
    _need(isinstance(value, dict) and is_finite_number(value.get("value")),
          "THRESHOLD_INVALID", "finite sourced threshold required")
    v = value["value"]
    _need(v >= minimum and (maximum is None or v <= maximum) and (not integer or type(v) is int),
          "THRESHOLD_INVALID", "threshold outside declared domain")
    _source(store, value.get("source"), task_id, sources)
    return v


def _spec(store: ArtifactStore, spec: dict, episode: dict, sources: dict) -> None:
    setup = episode["setup"]
    _need(spec.get("schema") == SPEC_SCHEMA, "QUALITY_SPEC_INVALID", "unsupported quality spec")
    _need(spec["task_id"] == setup["task_id"] and _ref(spec["task_ref"]) == _ref(setup["task_ref"]),
          "TASK_BINDING_MISMATCH", "quality spec task does not match Episode")
    store.load_bytes(_ref(spec["task_ref"]))
    store.load_bytes(_ref(setup["scene_ref"]))
    task = spec["task_id"]
    roles, cameras = spec["critical_roles"], spec["cameras"]
    _need(isinstance(roles, list) and roles, "CRITICAL_ROLES_MISSING", "no implicit target selection")
    _need(len({r["role"] for r in roles}) == len(roles), "ROLE_MAPPING_INVALID", "duplicate role")
    _need(isinstance(cameras, list), "CAMERA_MAPPING_INVALID", "cameras must be explicit")
    keys = [(c["camera_id"], c["view_id"], c["variant_id"]) for c in cameras]
    _need(len(set(keys)) == len(keys) and len({c["view_id"] for c in cameras}) == len(cameras),
          "CAMERA_MAPPING_INVALID", "duplicate stream or view identity")
    views = {c["view_id"] for c in cameras}
    for c in cameras:
        _need(all(isinstance(c[k], str) and c[k] for k in ("camera_id", "view_id", "variant_id"))
              and type(c["sample_stride_steps"]) is int and c["sample_stride_steps"] > 0,
              "CAMERA_MAPPING_INVALID", "stream identity/stride invalid")
    for r in roles:
        _need(isinstance(r["role"], str) and r["role"] and r["entity_id"] in setup["node_ids"]
              and isinstance(r["views"], list) and set(r["views"]) <= views and bool(r["views"] or not cameras),
              "ROLE_MAPPING_INVALID", "critical role must bind an existing entity and explicit views")
    for k in ("min_pixels", "min_visible_samples", "max_invisible_steps"):
        _threshold(store, spec["visibility"][k], task, sources, integer=True,
                   minimum=1 if k != "max_invisible_steps" else 0)
    if "min_visible_ratio" in spec["visibility"]:
        _threshold(store, spec["visibility"]["min_visible_ratio"], task, sources, maximum=1)
    for w in spec["event_windows"]:
        _need(isinstance(w["required"], bool) and isinstance(w["event_kind"], str) and w["event_kind"]
              and set(w["roles"]) <= {r["role"] for r in roles} and bool(w["roles"])
              and set(w["views"]) <= views and bool(w["views"]),
              "EVENT_WINDOW_INVALID", "window must bind declared roles and views")
        for k in ("before_steps", "after_steps"):
            _need(type(w[k]) is int and w[k] >= 0, "EVENT_WINDOW_INVALID", "integer offsets required")
        for k in ("min_visible_samples", "allow_occlusion_steps"):
            _threshold(store, w[k], task, sources, integer=True,
                       minimum=1 if k == "min_visible_samples" else 0)
    _need(len({w["id"] for w in spec["event_windows"]}) == len(spec["event_windows"]),
          "EVENT_WINDOW_INVALID", "duplicate window ID")
    m = spec["motion"]
    _need(type(m["require_task_progress"]) is bool and isinstance(m["progress_events"], list),
          "MOTION_SPEC_INVALID", "explicit progress policy required")
    _need(len({j["name"] for j in m["joints"]}) == len(m["joints"]),
          "JOINT_MAPPING_INVALID", "duplicate joint")
    for j in m["joints"]:
        _need(j["unit"] in ("rad", "m") and j["entity_id"] in setup["node_ids"]
              and len(j["range"]) == 2 and all(is_finite_number(v) for v in j["range"])
              and j["range"][1] > j["range"][0], "JOINT_MAPPING_INVALID", "explicit unit/range/owner required")
        for k in ("min_delta_normalized", "min_velocity_normalized"):
            _need(is_finite_number(j[k]) and j[k] > 0, "MOTION_SPEC_INVALID", "positive joint noise floors required")
        _source(store, j["source"], task, sources)
    for k in ("position_delta_m", "rotation_delta_rad"):
        _threshold(store, m[k], task, sources, minimum=1e-15)
    for k in ("max_static_steps", "min_useful_actions"):
        _threshold(store, m[k], task, sources, integer=True, minimum=0 if k == "max_static_steps" else 1)
    if "gripper" in m:
        g = m["gripper"]
        _need(len(g["range_m"]) == 2 and all(is_finite_number(v) for v in g["range_m"])
              and g["range_m"][1] > g["range_m"][0] >= 0
              and is_finite_number(g["min_delta_normalized"]) and g["min_delta_normalized"] > 0,
              "MOTION_SPEC_INVALID", "gripper range/noise floor required")
        _source(store, g["source"], task, sources)
    p = spec["segment_policy"]
    _need(type(p["allow_partial"]) is bool, "SEGMENT_POLICY_INVALID", "explicit partial policy required")
    for k in ("min_actions", "context_before_steps", "context_after_steps"):
        _threshold(store, p[k], task, sources, integer=True, minimum=1 if k == "min_actions" else 0)


def _episode(episode: dict) -> None:
    states, actions, setup = episode["state_trace"], episode["actions"], episode["setup"]
    _need(episode.get("profile") == "measured-scene-episode/1" and bool(states),
          "EPISODE_INVALID", "measured initial state required")
    _need(episode["termination"].get("trace_complete") is True and len(states) == len(actions) + 1,
          "EPISODE_UNCLOSED", "sealed complete N actions/N+1 states required")
    for i, s in enumerate(states):
        validate_state(s, node_ids=setup["node_ids"], step=i, dt=setup["control_dt_s"])
    for i, a in enumerate(actions):
        _need(type(a.get("control_step")) is int and a["control_step"] == i
              and a.get("application") == "actuator_readback", "ACTION_MAPPING_INVALID", "measured input clock required")
        for k in ("requested_joint_targets", "applied_joint_targets"):
            _need(isinstance(a.get(k), dict) and all(is_finite_number(v) for v in a[k].values()),
                  "ACTION_MAPPING_INVALID", "finite requested/applied targets required")
    _need(episode["contacts"] == [s["contacts"] for s in states], "CONTACT_STATE_MISMATCH",
          "Episode contacts must equal original state samples")
    for e in episode["events"]:
        _need(isinstance(e.get("kind"), str) and type(e.get("control_step")) is int
              and 0 <= e["control_step"] < len(states), "EVENT_MAPPING_INVALID", "event kind and source step required")
        if "time_s" in e:
            _need(e["time_s"] == states[e["control_step"]]["time_s"], "TIME_MAPPING_MISMATCH", "event clock mismatch")


def _labels(store: ArtifactStore, ref: Any, size: tuple[int, int]):
    """Decode native integer labels, never accept RGB colors as instance IDs."""
    import numpy as np
    r = _ref(ref)
    raw = store.load_bytes(r)
    if r.media_type == "application/json":
        value = store.load(r)
        _need(value.get("schema") == "datafarm.instance-labels/1"
              and (value["height"], value["width"]) == size,
              "SEGMENTATION_INVALID", "label dimensions/schema mismatch")
        array = np.asarray(value["labels"])
    elif r.media_type in ("application/x-npy", "application/vnd.numpy"):
        array = np.load(BytesIO(raw), allow_pickle=False)
    elif r.media_type == "image/png":
        from PIL import Image
        with Image.open(BytesIO(raw)) as image:
            _need(image.mode in ("I", "I;16", "I;16B", "I;16L", "L"),
                  "SEGMENTATION_INVALID", "integer label PNG required, not color segmentation")
            array = np.asarray(image)
    else:
        raise QualityError("SEGMENTATION_INVALID", "unsupported native label encoding")
    _need(array.shape == size and array.dtype.kind in "iu" and bool((array >= 0).all()),
          "SEGMENTATION_INVALID", "nonnegative integer 2D label map required")
    return array


def _frame_visibility(store: ArtifactStore, frame: dict, camera: dict, episode: dict,
                      episode_ref: dict, roles: list[dict], visibility: dict,
                      size: tuple[int, int]) -> dict:
    import numpy as np
    binding = {"episode_ref": episode_ref, "scene_ref": episode["setup"]["scene_ref"],
               **{k: camera[k] for k in ("camera_id", "view_id", "variant_id")},
               **{k: frame[k] for k in ("frame_index", "control_step", "time_s", "state_sha256")}}
    segmentation = frame.get("segmentation")
    if not segmentation:
        return {r["role"]: _decision("abstain", "SEGMENTATION_MISSING", pixel_count=None) for r in roles}
    try:
        mapping = _load(store, segmentation["mapping_ref"])
        _need(mapping.get("schema") == "datafarm.segmentation-mapping/1"
              and all(mapping.get(k) == v for k, v in binding.items()),
              "SEGMENTATION_BINDING_MISMATCH", "native label mapping is not bound to this frame")
        _need(mapping.get("reliable") is True and mapping.get("method") in
              ("native_object_id", "instance_segmentation"), "SEGMENTATION_UNRELIABLE",
              "reliable native Object-ID/instance evidence required")
        entries, background = mapping["labels"], mapping["background_ids"]
        ids = [e["object_id"] for e in entries]
        _need(all(type(i) is int and i >= 0 for i in ids + background)
              and len(ids) == len(set(ids)) and len(background) == len(set(background)),
              "SEGMENTATION_MAPPING_INVALID", "duplicate or invalid Object-ID")
        _need(all(e["entity_id"] is None or e["entity_id"] in episode["setup"]["node_ids"] for e in entries)
              and not any(e["object_id"] in background and e["entity_id"] is not None for e in entries),
              "SEGMENTATION_MAPPING_INVALID", "unknown owner or foreground/background collision")
        array = _labels(store, segmentation["ref"], size)
        _need(set(np.unique(array).tolist()) <= set(ids + background), "SEGMENTATION_UNKNOWN_ID",
              "unmapped observed labels cannot establish target visibility")
        result = {}
        for role in roles:
            entity_ids = [e["object_id"] for e in entries if e["entity_id"] == role["entity_id"]]
            _need(bool(entity_ids), "SEGMENTATION_ENTITY_UNMAPPED",
                  "critical entity IDs must be present even when invisible")
            count = int(np.isin(array, entity_ids).sum())
            ratio, ratio_reason = None, None
            if "min_visible_ratio" in visibility:
                area_ref = segmentation.get("unobstructed_area_ref")
                if area_ref is None:
                    ratio_reason = "UNOBSTRUCTED_AREA_MISSING"
                else:
                    area = _load(store, area_ref)
                    _need(area.get("schema") == "datafarm.unobstructed-area/1"
                          and all(area.get(k) == v for k, v in binding.items()),
                          "UNOBSTRUCTED_AREA_BINDING_MISMATCH", "area evidence frame binding mismatch")
                    denom = area.get("areas", {}).get(role["entity_id"])
                    if area.get("reliable") is not True or area.get("method") != "native_unobstructed_render":
                        ratio_reason = "UNOBSTRUCTED_AREA_UNRELIABLE"
                    elif not is_finite_number(denom) or not count <= denom <= size[0] * size[1] or denom <= 0:
                        ratio_reason = "UNOBSTRUCTED_AREA_INVALID"
                    else:
                        ratio = count / denom
            if count < visibility["min_pixels"]["value"]:
                d = _decision("fail", "ENTITY_NOT_VISIBLE")
            elif ratio_reason:
                d = _decision("abstain", ratio_reason)
            elif ratio is not None and ratio < visibility["min_visible_ratio"]["value"]:
                d = _decision("fail", "VISIBLE_RATIO_TOO_SMALL")
            else:
                d = _decision("pass")
            result[role["role"]] = {**d, "pixel_count": count, "visible_ratio": ratio,
                                    "segmentation_ref": segmentation["ref"],
                                    "mapping_ref": segmentation["mapping_ref"]}
        return result
    except QualityError as exc:
        status = "fail" if "BINDING_MISMATCH" in exc.code else "abstain"
        return {r["role"]: _decision(status, exc.code, pixel_count=None, detail=str(exc)) for r in roles}
    except (OSError, RuntimeError) as exc:
        return {r["role"]: _decision("fail", "SEGMENTATION_ARTIFACT_INTEGRITY", pixel_count=None,
                                    detail=str(exc)) for r in roles}
    except (ValueError, KeyError, TypeError) as exc:
        return {r["role"]: _decision("abstain", "SEGMENTATION_INVALID", pixel_count=None,
                                    detail=str(exc)) for r in roles}


def _capture_camera(store: ArtifactStore, camera: dict, declared: dict, episode: dict,
                    episode_ref: dict, spec: dict) -> dict:
    """RGB identity/clock failures affect this stream, never destroy state/action."""
    roles = [r for r in spec["critical_roles"] if declared["view_id"] in r["views"]]
    output = {**{k: declared[k] for k in ("camera_id", "view_id", "variant_id")},
              "frames": [], "roles": {}, "alignment": _decision("pass")}
    try:
        intrinsics = _load(store, camera["intrinsics_ref"])
        size = (intrinsics["height"], intrinsics["width"])
        _need(all(type(v) is int and v > 0 for v in size), "CAMERA_GEOMETRY_INVALID", "positive dimensions required")
        _need(all(is_finite_number(intrinsics[k]) for k in ("fx", "fy", "cx", "cy"))
              and intrinsics["fx"] > 0 and intrinsics["fy"] > 0,
              "CAMERA_GEOMETRY_INVALID", "finite native intrinsics required")
        extrinsics = _load(store, camera["extrinsics_ref"])["frames"]
        n = len(episode["actions"])
        expected = list(range(0, n + 1, declared["sample_stride_steps"]))
        frames = list(camera["frames"])
        terminal = camera.get("terminal_frame")
        _need(isinstance(terminal, dict), "FRAME_MAPPING_INVALID", "explicit independent terminal required")
        _need([f["control_step"] for f in frames] == expected and
              [f["frame_index"] for f in frames] == list(range(len(frames)))
              and len(extrinsics) == len(frames), "FRAME_MAPPING_INVALID", "stride/index/terminal coverage mismatch")
        _need(terminal.get("event_kind") == "terminal"
              and type(terminal.get("control_step")) is int and terminal["control_step"] == n
              and type(terminal.get("frame_index")) is int and terminal["frame_index"] == len(frames)
              and terminal.get("episode_ref") == episode_ref
              and terminal.get("scene_ref") == episode["setup"]["scene_ref"]
              and terminal.get("intrinsics_ref") == camera["intrinsics_ref"],
              "FRAME_MAPPING_INVALID", "terminal identity/source binding mismatch")
        pairs = list(zip(frames, extrinsics, strict=True))
        pairs.append((terminal, {**{k: terminal[k] for k in ("frame_index", "control_step", "time_s")},
                                "T_world_camera": terminal["T_world_camera"]}))
        for f, e in pairs:
            step = f["control_step"]
            _need(type(step) is int and type(f["frame_index"]) is int,
                  "FRAME_MAPPING_INVALID", "integer indices required")
            state = episode["state_trace"][step]
            _need(is_finite_number(f["time_s"]) and abs(f["time_s"] - state["time_s"]) <= 1e-9
                  and f["state_sha256"] == sha256_json(state), "TIME_MAPPING_MISMATCH", "frame source clock/state mismatch")
            _need(all(e.get(k) == f[k] for k in ("frame_index", "control_step", "time_s")),
                  "TIME_MAPPING_MISMATCH", "extrinsics and RGB clocks differ")
            transform = e["T_world_camera"]
            _need(isinstance(transform, dict) and len(transform["position_m"]) == 3
                  and len(transform["quaternion_xyzw"]) == 4
                  and all(is_finite_number(v) for v in transform["position_m"] + transform["quaternion_xyzw"])
                  and math.isclose(math.hypot(*transform["quaternion_xyzw"]), 1, abs_tol=1e-6),
                  "CAMERA_GEOMETRY_INVALID", "finite world pose with unit quaternion required")
            from PIL import Image
            rgb_ref = _ref(f["rgb_ref"])
            _need(rgb_ref.media_type in ("image/png", "image/jpeg"), "RGB_ARTIFACT_INVALID", "original PNG/JPEG RGB required")
            with Image.open(BytesIO(store.load_bytes(rgb_ref))) as image:
                image.load()
                _need(image.mode == "RGB" and (image.height, image.width) == size,
                      "RGB_ARTIFACT_INVALID", "raw RGB dimensions/mode mismatch")
            observation = {**{k: f[k] for k in ("frame_index", "control_step", "time_s", "state_sha256", "rgb_ref")},
                "event_kind": "terminal" if f is terminal else "periodic",
                "role_visibility": _frame_visibility(store, f, camera, episode, episode_ref, roles, spec["visibility"], size)}
            if f is terminal:
                output["terminal_frame"] = observation
                if terminal["control_step"] not in expected:
                    output["frames"].append(observation)
            else:
                output["frames"].append(observation)
        output["intrinsics_ref"], output["extrinsics_ref"] = camera["intrinsics_ref"], camera["extrinsics_ref"]
    except QualityError as exc:
        output["alignment"] = _decision("fail", exc.code, detail=str(exc))
    except (OSError, RuntimeError, ValueError, KeyError, TypeError) as exc:
        output["alignment"] = _decision("fail", "CAPTURE_ARTIFACT_INVALID", detail=str(exc))
    return output



def _sync_groups(cameras: list[dict], declared: list[dict], actual: dict) -> None:
    """Validate whole authoritative groups BEFORE pooling or selecting streams.

    No group declaration means an independent clock. Capture echo is optional
    for old producers, but never overrides the quality spec. A broken member
    invalidates every member of its declared group, including singleton subsets.
    This RGB-only validation runs after independent state/action evaluation.
    """
    grouped: dict[str, list[dict]] = {}
    for camera, spec_camera in zip(cameras, declared, strict=True):
        group = spec_camera.get("sync_group", "")
        camera["sync_group"] = group
        key = tuple(spec_camera[k] for k in ("camera_id", "view_id", "variant_id"))
        capture = actual.get(key, {})
        invalid = "sync_group" in spec_camera and not (
            isinstance(group, str) and IDENTIFIER_PATTERN.fullmatch(group))
        if invalid:
            camera["alignment"] = _and([camera["alignment"], _decision("fail", "SYNC_GROUP_INVALID")])
        elif group:
            grouped.setdefault(group, []).append(camera)
        if "sync_group" in capture and (not isinstance(capture["sync_group"], str)
                                      or capture["sync_group"] != group):
            camera["alignment"] = _and([camera["alignment"], _decision("fail", "SYNC_GROUP_BINDING_MISMATCH")])
        # An explicit empty echo is invalid, even for an independent stream:
        # independent producers must omit it rather than declare a group.
        elif "sync_group" in capture and not capture["sync_group"]:
            camera["alignment"] = _and([camera["alignment"], _decision("fail", "SYNC_GROUP_INVALID")])
    for members in grouped.values():
        specs = [c for c in declared if c.get("sync_group") == members[0]["sync_group"]]
        strides = {c["sample_stride_steps"] for c in specs}
        clocks = [[(f["control_step"], f["time_s"]) for f in c["frames"]] for c in members]
        base = clocks[0]
        same_clock = all(len(clock) == len(base) and
                         [step for step, _ in clock] == [step for step, _ in base]
                         for clock in clocks[1:])
        if same_clock:
            same_clock = all(max(times) - min(times) <= 1e-9 for times in
                             zip(*[[time for _, time in clock] for clock in clocks], strict=True))
        failures = [c["alignment"] for c in members if c["alignment"]["status"] != "pass"]
        if len(strides) != 1 or not same_clock:
            failures.append(_decision("fail", "SYNC_GROUP_CLOCK_MISMATCH"))
        if failures:
            failure = _and([*failures, _decision("fail", "SYNC_GROUP_MEMBER_INVALID")])
            for camera in members:
                camera["alignment"] = _and([camera["alignment"], failure])


def _motion(episode: dict, spec: dict) -> dict:
    states, actions, policy = episode["state_trace"], episode["actions"], spec["motion"]
    roles = spec["critical_roles"]
    rows = []
    for i, action in enumerate(actions):
        a, b = states[i:i + 2]
        moving, changed_entity, gripper_delta = False, False, None
        joint_stats = {}
        for j in policy["joints"]:
            ja = {x["name"]: x for x in a["entities"][j["entity_id"]]["joints"]}.get(j["name"])
            jb = {x["name"]: x for x in b["entities"][j["entity_id"]]["joints"]}.get(j["name"])
            _need(ja is not None and jb is not None and ja["unit"] == jb["unit"] == j["unit"],
                  "JOINT_MAPPING_INVALID", "sourced joint unit does not match actual entity joint")
            names = a["robot"]["joint_names"]
            if j["name"] in names:
                k = names.index(j["name"])
                _need(b["robot"]["joint_names"] == names and a["robot"]["q"][k] == ja["q"]
                      and b["robot"]["q"][k] == jb["q"] and a["robot"]["dq"][k] == ja["dq"]
                      and b["robot"]["dq"][k] == jb["dq"], "JOINT_STATE_MISMATCH", "robot/entity readbacks disagree")
            width = j["range"][1] - j["range"][0]
            delta = abs(jb["q"] - ja["q"]) / width
            velocity = max(abs(ja["dq"]), abs(jb["dq"])) / width
            requested = action["requested_joint_targets"].get(j["name"])
            applied = action["applied_joint_targets"].get(j["name"])
            _need(requested is not None and applied is not None, "ACTION_MAPPING_INVALID", "joint input coverage missing")
            joint_stats[j["name"]] = {"unit": j["unit"], "range": j["range"], "delta_normalized": delta,
                "velocity_normalized_per_s": velocity, "requested": requested, "applied": applied,
                "requested_applied_error_normalized": abs(requested - applied) / width,
                "applied_state_error_normalized": abs(applied - jb["q"]) / width,
                "within_declared_range": all(j["range"][0] <= q <= j["range"][1] for q in (ja["q"], jb["q"]))}
            # dq alone can be noise or a blocked target. Require actual q displacement.
            moving |= delta >= j["min_delta_normalized"] and velocity >= j["min_velocity_normalized"]
        pose_stats = {}
        for entity in sorted({r["entity_id"] for r in roles}):
            ea, eb = a["entities"][entity], b["entities"][entity]
            delta = math.dist(ea["position_m"], eb["position_m"])
            dot = abs(sum(x * y for x, y in zip(ea["quaternion_xyzw"], eb["quaternion_xyzw"], strict=True)))
            rotation = 2 * math.acos(min(1.0, max(0.0, dot)))
            changed = delta >= policy["position_delta_m"]["value"] or rotation >= policy["rotation_delta_rad"]["value"]
            changed_entity |= changed
            pose_stats[entity] = {"position_delta_m": delta, "rotation_delta_rad": rotation}
        if "gripper" in policy:
            ga, gb = a["robot"].get("gripper"), b["robot"].get("gripper")
            _need(ga is not None and gb is not None and ga["state_source"] and gb["state_source"]
                  and ga["verification"] == gb["verification"] and ga["verification"] in ("verified", "explicit_profile"), "GRIPPER_EVIDENCE_UNRELIABLE",
                  "declared gripper requires verified actual width")
            g = policy["gripper"]
            _need(ga["width_range_m"] == gb["width_range_m"] == g["range_m"],
                  "GRIPPER_RANGE_MISMATCH", "actual and declared gripper ranges differ")
            gripper_delta = abs(gb["width_m"] - ga["width_m"]) / (g["range_m"][1] - g["range_m"][0])
            moving |= gripper_delta >= g["min_delta_normalized"]
        events = [e for e in episode["events"] if e["control_step"] == i + 1 and e["kind"] in policy["progress_events"]]
        contacts = b["contacts"]
        contact_change = (contacts["availability"] == a["contacts"]["availability"] == "available"
                          and contacts["coverage"] == a["contacts"]["coverage"] == "complete"
                          and contacts["rows"] != a["contacts"]["rows"])
        progressed = changed_entity or bool(events)
        active = moving or changed_entity or bool(events)
        rows.append({"start_step": i, "end_step": i + 1, "joints": joint_stats, "entities": pose_stats,
                     "gripper_delta_normalized": gripper_delta, "progress_events": events,
                     "contact_change": contact_change, "active": active, "task_progress": progressed,
                     "useful": active and (progressed or not policy["require_task_progress"])})
    static = _intervals([r["start_step"] for r in rows if not r["active"]])
    long_static = [{"start_step": r["start_step"], "end_step": r["end_step"] + 1} for r in static
                   if r["end_step"] - r["start_step"] + 1 > policy["max_static_steps"]["value"]]
    invalid = set(i for r in long_static for i in range(r["start_step"], r["end_step"]))
    invalid.update(r["start_step"] for r in rows if r["active"] and not r["useful"])
    for r in rows:
        r["reason_codes"] = (["EMPTY_APPLIED_ACTION"] if not actions[r["start_step"]]["applied_joint_targets"] else
                             ["LONG_STATIC_INTERVAL"] if r["start_step"] in invalid and not r["active"] else
                             ["NO_TASK_PROGRESS"] if r["start_step"] in invalid else [])
    return {"intervals": rows, "long_static_intervals": long_static, "invalid_action_steps": sorted(invalid),
            "useful_actions": sum(r["useful"] for r in rows),
            "requested_actions": len(actions), "actual_progress_actions": sum(r["task_progress"] for r in rows)}


def _state_decision(motion: dict, spec: dict, start: int, end: int) -> dict:
    rows = motion["intervals"][start:end]
    if not rows:
        return _decision("fail", "EMPTY_ACTION_EPISODE")
    useful = sum(r["useful"] for r in rows)
    reasons = sorted({reason for r in rows for reason in r["reason_codes"]})
    if useful < spec["motion"]["min_useful_actions"]["value"]:
        reasons.append("NO_USEFUL_MOTION" if not useful else "INSUFFICIENT_USEFUL_ACTIONS")
    return _decision("fail" if reasons else "pass", *reasons, useful_actions=useful)


def _any(decisions: list[dict]) -> dict:
    """Alternative cameras: a known good view survives other camera failure."""
    if any(d["status"] == "pass" for d in decisions):
        return _decision("pass")
    if any(d["status"] == "abstain" for d in decisions):
        return _decision("abstain", *sorted({r for d in decisions for r in d["reason_codes"]}))
    return _and(decisions) if decisions else _decision("abstain", "VISUAL_SAMPLES_MISSING")


def _visibility_summary(samples: list[tuple[int, dict]], visibility: dict, windows: list[dict],
                        episode: dict, role: str, start: int, end: int) -> dict:
    samples = sorted((s, d) for s, d in samples if start <= s <= end)
    visible = [s for s, d in samples if d["status"] == "pass"]
    invisible = [s for s, d in samples if d["status"] == "fail"]
    unknown = [s for s, d in samples if d["status"] == "abstain"]
    allowed: set[int] = set()
    event_results = []
    for w in windows:
        if role not in w["roles"]:
            continue
        events = [e for e in episode["events"] if e["kind"] == w["event_kind"]]
        if not events:
            event_results.append({"id": w["id"], **_decision("fail" if w["required"] else "not_applicable",
                                  "REQUIRED_EVENT_MISSING" if w["required"] else "OPTIONAL_EVENT_ABSENT")})
        for e in events:
            step = e["control_step"]
            low, high = step - w["before_steps"], step + w["after_steps"]
            if high < start or low > end:
                continue
            if low < start or high > end:
                event_results.append({"id": w["id"], "event_step": step,
                                      **_decision("fail", "EVENT_CONTEXT_INCOMPLETE")})
                continue
            local = [(s, d) for s, d in w.get("_samples", samples) if low <= s <= high]
            seen = [s for s, d in local if d["status"] == "pass"]
            unseen = [s for s, d in local if d["status"] == "fail"]
            uncertain = any(d["status"] == "abstain" for _, d in local)
            # Short manipulation occlusion needs actual pre/post visible context.
            bracketed = any(s < step for s in seen) and any(s > step for s in seen)
            # Every blackout needs visible evidence before and after that run.
            # Bracketing only the event admits leading/trailing unrecovered loss.
            tolerated = bracketed and all(
                run[-1] - run[0] + 1 <= w["allow_occlusion_steps"]["value"]
                and any(s < run[0] for s in seen)
                and any(s > run[-1] for s in seen)
                for run in _sample_runs(local, "fail"))
            passed = len(seen) >= w["min_visible_samples"]["value"] and (not unseen or tolerated)
            status = "pass" if passed and not uncertain else "abstain" if uncertain else "fail"
            event_results.append({"id": w["id"], "event_step": step, "start_step": low, "end_step": high,
                                  "visible_samples": len(seen), "occlusion_tolerated": tolerated and bool(unseen),
                                  **_decision(status, *([] if status == "pass" else ["EVENT_VISUAL_COVERAGE_MISSING"]))})
            if status == "pass" and tolerated:
                allowed.update(unseen)
    # Runs are sampled evidence; gaps span the actual control-step distance.
    bad_runs = []
    run: list[int] = []
    for step, d in samples:
        if d["status"] == "fail" and step not in allowed:
            run.append(step)
        elif run:
            bad_runs.append({"start_step": run[0], "end_step": run[-1]}); run = []
    if run:
        bad_runs.append({"start_step": run[0], "end_step": run[-1]})
    reasons = sorted({reason for _, d in samples for reason in d["reason_codes"]
                      if "BINDING_MISMATCH" in reason or "ARTIFACT_INTEGRITY" in reason
                      or d["status"] == "abstain"})
    if not visible and not unknown:
        reasons.append("ENTITY_INVISIBLE_ALL_SAMPLES")
    if len(visible) < visibility["min_visible_samples"]["value"] and not unknown:
        reasons.append("INSUFFICIENT_VISIBLE_SAMPLES")
    if any(r["end_step"] - r["start_step"] + 1 > visibility["max_invisible_steps"]["value"] for r in bad_runs):
        reasons.append("LONG_INVISIBLE_INTERVAL")
    fatal = any("BINDING_MISMATCH" in r or "ARTIFACT_INTEGRITY" in r for r in reasons)
    known_failure = bool(not visible and not unknown) or bool(
        len(visible) < visibility["min_visible_samples"]["value"] and not unknown) or any(
        r["end_step"] - r["start_step"] + 1 > visibility["max_invisible_steps"]["value"] for r in bad_runs)
    status = "fail" if fatal or known_failure else "abstain" if unknown or not samples else "pass"
    decision = _and([_decision(status, *reasons, *(["VISIBILITY_EVIDENCE_INCOMPLETE"] if status == "abstain" else [])),
                     *event_results])
    return {**decision, "first_visible_step": visible[0] if visible else None,
            "last_visible_step": visible[-1] if visible else None, "visible_samples": len(visible),
            "invisible_intervals": [{"start_step": r[0], "end_step": r[-1]} for r in _sample_runs(samples, "fail")],
            "untolerated_invisible_intervals": bad_runs, "tolerated_invisible_steps": sorted(allowed), "unknown_steps": unknown,
            "pixels": [{"control_step": s, "pixel_count": d.get("pixel_count"),
                        "visible_ratio": d.get("visible_ratio")} for s, d in samples],
            "event_windows": event_results}


def _sample_runs(samples: list[tuple[int, dict]], status: str) -> list[list[int]]:
    runs: list[list[int]] = []
    current: list[int] = []
    for step, d in samples:
        if d["status"] == status:
            current.append(step)
        elif current:
            runs.append(current); current = []
    if current:
        runs.append(current)
    return runs


def _rgb_decision(cameras: list[dict], spec: dict, episode: dict, start: int, end: int,
                  *, require_endpoints: bool = False) -> tuple[dict, list[dict]]:
    if not spec["cameras"]:
        return _decision("not_applicable", "NO_RGB_REQUESTED"), []
    if require_endpoints:
        cameras = [c if {start, end} <= {f["control_step"] for f in c["frames"]} else
                   {**c, "alignment": _decision("fail", "SEGMENT_ENDPOINT_OBSERVATION_MISSING")}
                   for c in cameras]
    per_camera, pooled = [], []
    for c in cameras:
        summaries = []
        for role in spec["critical_roles"]:
            if c["view_id"] not in role["views"]:
                continue
            windows = [w for w in spec["event_windows"] if c["view_id"] in w["views"]]
            summary = _visibility_summary([(f["control_step"], f["role_visibility"][role["role"]]) for f in c["frames"]],
                                          spec["visibility"], windows, episode, role["role"], start, end)
            summaries.append({"role": role["role"], "entity_id": role["entity_id"], **summary})
        per_camera.append({**{k: c[k] for k in ("camera_id", "view_id", "variant_id")},
                           "sync_group": c.get("sync_group", ""), "roles": summaries,
                           **_and([c["alignment"], *summaries])})
    for role in spec["critical_roles"]:
        selected = [c for c in cameras if c["view_id"] in role["views"]]
        by_step: dict[int, list[dict]] = {}
        for c in selected:
            for f in c["frames"]:
                d = f["role_visibility"][role["role"]]
                if c["alignment"]["status"] == "pass":
                    by_step.setdefault(f["control_step"], []).append(d)
        # Event-specific view restrictions cannot borrow a disallowed good view.
        windows = [dict(w) for w in spec["event_windows"] if role["role"] in w["roles"]]
        for w in windows:
            restricted = {}
            for c in selected:
                if c["view_id"] not in w["views"] or c["alignment"]["status"] != "pass":
                    continue
                for f in c["frames"]:
                    restricted.setdefault(f["control_step"], []).append(f["role_visibility"][role["role"]])
            w["_samples"] = [(s, _any(ds)) for s, ds in restricted.items()]
        summary = _visibility_summary([(s, _any(ds)) for s, ds in by_step.items()], spec["visibility"],
                    windows, episode, role["role"], start, end)
        # A failed selected stream cannot supply evidence. No stream means known capture failure.
        if not by_step and all(c["alignment"]["status"] == "fail" for c in selected):
            summary = {**summary, **_and([c["alignment"] for c in selected])}
        pooled.append({"role": role["role"], "entity_id": role["entity_id"], **summary})
    return {**_and(pooled), "roles": pooled}, per_camera


def _segments(cameras: list[dict], spec: dict, episode: dict, motion: dict) -> list[dict]:
    if not spec["segment_policy"]["allow_partial"]:
        return []
    n = len(episode["actions"])
    # Split on measured bad motion or sampled visual intervals, never stitch.
    edge_decisions = []
    local_spec = {**spec, "event_windows": [], "visibility": {**spec["visibility"],
                  "min_visible_samples": {**spec["visibility"]["min_visible_samples"], "value": 1}}}
    # Each critical role has its own permitted evidence clock. A dense stream
    # for another role (or a forbidden view) must not turn a sparse role's
    # unsampled steps into failures. Event-restricted views get separate clocks
    # too, so an unrestricted good view cannot hide their bad/unknown samples.
    visual_edges: list[list[dict]] = [[] for _ in range(n)]
    scopes = [(role, role["views"]) for role in spec["critical_roles"]]
    scopes.extend((role, [v for v in role["views"] if v in window["views"]])
                  for window in spec["event_windows"]
                  if any(e["kind"] == window["event_kind"] for e in episode["events"])
                  for role in spec["critical_roles"] if role["role"] in window["roles"])
    for role, views in scopes:
        selected = [c for c in cameras if c["view_id"] in views]
        scoped_spec = {**local_spec, "critical_roles": [{**role, "views": views}]}
        sample_bounds = sorted({0, n} | {f["control_step"] for c in selected
                                for f in c["frames"] if 0 <= f["control_step"] <= n})
        for start, end in zip(sample_bounds, sample_bounds[1:]):
            rgb, _ = _rgb_decision(selected, scoped_spec, episode, start, end)
            for i in range(start, end):
                visual_edges[i].append(rgb)
    for i in range(n):
        state = _state_decision(motion, {**spec, "motion": {**spec["motion"],
                     "min_useful_actions": {"value": 1}}}, i, i + 1)
        edge_decisions.append((state, *visual_edges[i]))
    # Boundaries from every modality preserve a common contiguous interval partition.
    bounds = [0] + [i for i in range(1, n) if
                   tuple(d["status"] for d in edge_decisions[i]) !=
                   tuple(d["status"] for d in edge_decisions[i - 1])] + ([n] if n else [])
    out = []
    for start, end in zip(bounds, bounds[1:]):
        p = spec["segment_policy"]
        context_start = start - p["context_before_steps"]["value"]
        context_end = end + p["context_after_steps"]["value"]
        state = _state_decision(motion, spec, start, end)
        # A partial attempt need not accomplish an absent later terminal event.
        # Existing events touching the context still require full configured brackets.
        segment_spec = {**spec, "event_windows": [w for w in spec["event_windows"]
                        if any(e["kind"] == w["event_kind"] and
                               e["control_step"] + w["after_steps"] >= context_start and
                               e["control_step"] - w["before_steps"] <= context_end for e in episode["events"])]}
        if context_start < 0 or context_end > n:
            context = _decision("fail", "SEGMENT_CONTEXT_INCOMPLETE")
            rgb, per_camera = _decision("fail", "SEGMENT_CONTEXT_INCOMPLETE"), []
        else:
            context = _decision("pass")
            rgb, per_camera = _rgb_decision(cameras, segment_spec, episode, context_start, context_end,
                                            require_endpoints=True)
        if end - start < p["min_actions"]["value"]:
            context = _and([context, _decision("fail", "SEGMENT_TOO_SHORT")])
        state = _and([state, context])
        rgb = _and([rgb, state]) if rgb["status"] != "not_applicable" else rgb
        out.append({"start_step": start, "end_step": end, "action_interval": "half_open",
                    "context_start_step": context_start, "context_end_step": context_end,
                    "observation_interval": "inclusive", "state_action_eligibility": state,
                    "rgb_eligibility": rgb, "per_camera_eligibility": per_camera,
                    **_and([state, rgb])})
    return out


def evaluate_observation_quality(store: ArtifactStore, episode_ref: Any,
                                 quality_spec_ref: Any, capture_ref: Any) -> dict:
    """Re-read sealed bytes and evaluate; standard ArtifactRef objects/dicts accepted.

    No producer score is trusted. Invocation in a separate review process is the
    host's responsibility; this receipt never self-asserts execution isolation.
    Structural/integrity errors produce a fail receipt rather than auto-pass.
    """
    receipt = {"schema": RECEIPT_SCHEMA, "created_at": utc_now(timespec="microseconds"),
               "verifier": "datafarm.task.observation_quality", "version": 1,
               "independence": "deterministic re-evaluation; host must attest separate execution",
               "qualification": "software_evaluation_not_dynamic_gpu_qualification",
               "segmentation_internal_only": True, "original_episode_immutable": True,
               "episode_ref": episode_ref.to_dict() if isinstance(episode_ref, ArtifactRef) else episode_ref,
               "quality_spec_ref": quality_spec_ref.to_dict() if isinstance(quality_spec_ref, ArtifactRef) else quality_spec_ref,
               "capture_ref": capture_ref.to_dict() if isinstance(capture_ref, ArtifactRef) else capture_ref,
               "source_code_hashes": {"datafarm.task.observation_quality": sha256_file(__file__)},
               "threshold_sources": [], "per_camera_eligibility": [], "segment_eligibility": []}
    sources: dict = {}
    try:
        er, sr, cr = _ref(episode_ref), _ref(quality_spec_ref), _ref(capture_ref)
        _need(er.kind == "episode-ir", "EPISODE_REFERENCE_INVALID", "sealed Episode IR ref required")
        episode_doc, spec = store.load(er), store.load(sr)
        episode = episode_doc["payload"]
        from datafarm.kernel.measurement_transport import require_binding
        require_binding(episode["setup"])
        if "episode_measurements" in episode:
            from datafarm.kernel.episode_measurements import assert_measurements_valid
            assert_measurements_valid(episode["episode_measurements"], episode)
        receipt.update(episode_sha256=er.sha256, spec_sha256=sr.sha256, capture_sha256=cr.sha256,
                       task_id=episode["setup"]["task_id"], episode_id=episode["setup"]["episode_id"],
                       critical_roles=spec.get("critical_roles"), thresholds=spec,
                       termination=episode.get("termination"))
        _episode(episode)
        _spec(store, spec, episode, sources)
        motion = _motion(episode, spec)
        state = _state_decision(motion, spec, 0, len(episode["actions"]))
        receipt.update(motion_statistics=motion, state_action_eligibility=state)
        capture = store.load(cr)
        _need(capture.get("schema") == CAPTURE_SCHEMA and capture["task_id"] == spec["task_id"]
              and _ref(capture["episode_ref"]) == er
              and _ref(capture["scene_ref"]) == _ref(episode["setup"]["scene_ref"]),
              "CAPTURE_BINDING_MISMATCH", "capture Episode/task/scene binding differs")
        declared = {(c["camera_id"], c["view_id"], c["variant_id"]): c for c in spec["cameras"]}
        actual = {}
        for c in capture["cameras"]:
            key = (c["camera_id"], c["view_id"], c["variant_id"])
            _need(key not in actual and key in declared, "CAMERA_MAPPING_INVALID", "duplicate/undeclared capture stream")
            actual[key] = c
        cameras = []
        for key, c in declared.items():
            if key not in actual:
                cameras.append({**{k: c[k] for k in ("camera_id", "view_id", "variant_id")}, "frames": [],
                                "alignment": _decision("fail", "CAMERA_CAPTURE_MISSING")})
            else:
                cameras.append(_capture_camera(store, actual[key], c, episode, er.to_dict(), spec))
        _sync_groups(cameras, list(declared.values()), actual)
        rgb, per_camera = _rgb_decision(cameras, spec, episode, 0, len(episode["actions"]))
        # Modality cannot rescue an empty/useless state/action sample.
        if rgb["status"] != "not_applicable":
            rgb = {**rgb, **_and([rgb, state])}
        receipt.update(rgb_eligibility=rgb, per_camera_eligibility=per_camera, camera_statistics=cameras,
                       segment_eligibility=_segments(cameras, spec, episode, motion))
        receipt.update(_and([state, rgb]))
    except QualityError as exc:
        failure = _decision("fail", exc.code, detail=str(exc))
        receipt.setdefault("state_action_eligibility", failure)
        receipt.update(rgb_eligibility=failure, **failure)
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, IndexError) as exc:
        failure = _decision("fail", "INPUT_CONTRACT_OR_INTEGRITY_FAILURE", detail=f"{type(exc).__name__}: {exc}")
        receipt.setdefault("state_action_eligibility", failure)
        receipt.update(rgb_eligibility=failure, **failure)
    receipt["threshold_sources"] = list(sources.values())
    receipt["invalid_intervals"] = [
        {"start_step": s["start_step"], "end_step": s["end_step"], "reason_codes": s["reason_codes"]}
        for s in receipt["segment_eligibility"] if not s["eligible"]]
    receipt["receipt_sha256"] = sha256_json(receipt)
    return receipt


def evaluate_camera_selection(receipt: dict, episode: dict, camera_ids: Any, *,
                              start_step: int, end_step: int,
                              require_endpoints: bool = False, segment: bool = False) -> dict:
    """Re-evaluate RGB coverage of an exact subset of VERIFIED receipt streams.

    The caller must first verify/re-evaluate the receipt against its ArtifactStore
    sources (this helper has no store). This is RGB-only: callers separately check
    state/action and core segment eligibility. Bounds include both observations
    and are the actual contiguous context interval, never a reindexed trajectory.
    Original spec, receipt and Episode are not modified. Camera IDs must identify
    one stream each; ambiguous variants are rejected rather than guessed.
    """
    result = {"camera_ids": [], "start_step": start_step, "end_step": end_step,
              "require_endpoints": require_endpoints, "segment": segment,
              "per_camera_eligibility": []}
    try:
        _need(receipt.get("schema") == RECEIPT_SCHEMA and receipt.get("receipt_sha256") ==
              sha256_json({k: v for k, v in receipt.items() if k != "receipt_sha256"}),
              "SELECTION_RECEIPT_INVALID", "verified intact observation receipt required")
        _need(not isinstance(camera_ids, (str, bytes)) and isinstance(camera_ids, (list, tuple))
              and all(isinstance(cid, str) and cid for cid in camera_ids)
              and len(set(camera_ids)) == len(camera_ids), "CAMERA_SELECTION_INVALID",
              "distinct explicit camera IDs required")
        _need(type(start_step) is int and type(end_step) is int and
              0 <= start_step < end_step <= len(episode["actions"])
              and type(require_endpoints) is bool and type(segment) is bool,
              "SELECTION_INTERVAL_INVALID", "bounded contiguous context and boolean flags required")
        spec = receipt["thresholds"]
        _need(receipt["task_id"] == spec["task_id"] == episode["setup"]["task_id"]
              and _ref(spec["task_ref"]) == _ref(episode["setup"]["task_ref"]),
              "SELECTION_SOURCE_MISMATCH", "Episode task differs from verified receipt")
        result["camera_ids"] = list(camera_ids)
        selected = []
        for cid in camera_ids:
            matches = [c for c in receipt["camera_statistics"] if c["camera_id"] == cid]
            _need(len(matches) == 1, "CAMERA_SELECTION_AMBIGUOUS_OR_MISSING",
                  "each selected camera must identify exactly one verified stream")
            c = matches[0]
            _need(any(all(c[k] == declared[k] for k in ("camera_id", "view_id", "variant_id"))
                      for declared in spec["cameras"]), "CAMERA_SELECTION_UNDECLARED", "stream not in original spec")
            for frame in c["frames"]:
                step = frame["control_step"]
                _need(type(step) is int and 0 <= step < len(episode["state_trace"])
                      and frame["state_sha256"] == sha256_json(episode["state_trace"][step]),
                      "SELECTION_SOURCE_MISMATCH", "statistics do not belong to supplied Episode")
            selected.append(c)
        windows = spec["event_windows"]
        if segment:
            windows = [w for w in windows if any(e["kind"] == w["event_kind"] and
                       e["control_step"] + w["after_steps"] >= start_step and
                       e["control_step"] - w["before_steps"] <= end_step for e in episode["events"])]
        # Preserve ALL critical roles and their permitted views. Only windows
        # outside a segment's actual context may be omitted, never required roles.
        selected_spec = {**spec, "event_windows": windows}
        rgb, per_camera = _rgb_decision(selected, selected_spec, episode, start_step, end_step,
                                        require_endpoints=require_endpoints)
        failures = []
        views = {c["view_id"] for c in selected}
        for role in spec["critical_roles"]:
            if not set(role["views"]) & views:
                failures.append(_decision("fail", "CRITICAL_ROLE_VIEW_MISSING", role=role["role"]))
            for w in windows:
                relevant = w["required"] or any(e["kind"] == w["event_kind"] and
                    start_step <= e["control_step"] + w["after_steps"] and
                    e["control_step"] - w["before_steps"] <= end_step for e in episode["events"])
                if role["role"] in w["roles"] and relevant and not (set(role["views"]) & set(w["views"]) & views):
                    failures.append(_decision("fail", "EVENT_VIEW_MISSING", role=role["role"], window_id=w["id"]))
        if failures:
            rgb = {**rgb, **_and([rgb, *failures]), "selection_failures": failures}
        result.update(rgb_eligibility=rgb, per_camera_eligibility=per_camera)
    except QualityError as exc:
        result["rgb_eligibility"] = _decision("fail", exc.code, detail=str(exc))
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        result["rgb_eligibility"] = _decision("fail", "CAMERA_SELECTION_CONTRACT_INVALID", detail=str(exc))
    return result
