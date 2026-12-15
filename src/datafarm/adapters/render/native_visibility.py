"""Native MuJoCo internal object-ID evidence; never a VLA input or depth modality."""
from __future__ import annotations
from copy import deepcopy
from io import BytesIO
import math
from pathlib import Path

from datafarm.kernel.io import sha256_file, sha256_json
from datafarm.render.native_online_capture import live_state, render_rgb


def _check(value, message):
    if not value:
        raise ValueError("native visibility: " + message)


def segmentation(host, camera, state, renderer):
    """Render occluded geom IDs from the same advancing MjData as RGB.

    This does not estimate visibility from geometric projection. Returned labels
    reserve zero for background and map compiled geom IDs to explicit scene nodes.
    No model/body/physics/collision geometry is changed.
    """
    import mujoco
    import numpy as np
    before = live_state(host)
    renderer.enable_segmentation_rendering()
    try:
        pixels, transform = render_rgb(host, camera, state, renderer)
    finally:
        renderer.disable_segmentation_rendering()
    _check(live_state(host) == before, "segmentation mutated physics")
    _check(pixels.ndim == 3 and pixels.shape[2] == 2 and pixels.dtype.kind in "iu",
           "renderer did not return native ID/type segmentation")
    ids, types = pixels[..., 0], pixels[..., 1]
    is_geom = types == int(mujoco.mjtObj.mjOBJ_GEOM)
    _check(not np.any((ids >= 0) & ~is_geom), "non-geometry renderer IDs cannot be mapped")
    _check(not np.any(is_geom & ((ids < 0) | (ids >= host.model.ngeom))), "out-of-range geometry ID")
    labels = np.where(is_geom, ids + 1, 0).astype(np.int32)
    owners, background = [], [0]
    known = [n["node_id"] for n in host.graph["nodes"]]
    for geom in range(host.model.ngeom):
        body = host.model.body(int(host.model.geom_bodyid[geom])).name
        matches = [node for node in known if body.startswith(node + "/")]
        _check(len(matches) <= 1, "ambiguous scene body prefix")
        if matches:
            owners.append({"object_id": geom + 1, "entity_id": matches[0]})
        else:
            background.append(geom + 1)
    return labels, {"method": "native_object_id", "reliable": True,
                    "labels": owners, "background_ids": background}, transform


class VisibilityCapture:
    """Explicit adjunct callback chained with NativeOnlineCapture by the host.

    raw RGB is left unchanged; internal integer label maps are persisted separately.
    Failures are retained and cause subsequent RGB gate abstention, never a pass.
    """
    def __init__(self, host, cameras, *, output, every_n_steps=4, max_frames=10000,
                 renderer_factory=None):
        _check(type(every_n_steps) is int and every_n_steps > 0, "positive stride required")
        _check(type(max_frames) is int and max_frames > 0, "positive frame budget required")
        self.host, self.cameras = host, deepcopy(cameras)
        self.output = Path(output)
        self.output.mkdir(parents=True, exist_ok=False)
        self.stride, self.max_frames = every_n_steps, max_frames
        self.renderers, self.factory, self.rows, self.errors = {}, renderer_factory, [], []

    def on_state(self, state, event=None, *, terminal=False):
        import numpy as np
        from datafarm.kernel.io import atomic_write_bytes
        if not terminal and state["control_step"] % self.stride:
            return
        for camera in self.cameras:
            row = {"camera_id": camera["camera_id"], "control_step": state["control_step"],
                   "time_s": state["time_s"], "state_sha256": sha256_json(state),
                   "terminal": terminal, "status": "abstain"}
            try:
                _check(len(self.rows) < self.max_frames, "frame budget exhausted")
                size = (camera["intrinsics"]["height"], camera["intrinsics"]["width"])
                if size not in self.renderers:
                    factory = self.factory
                    if factory is None:
                        import mujoco
                        factory = mujoco.Renderer
                    self.renderers[size] = factory(self.host.model, height=size[0], width=size[1])
                labels, mapping, transform = segmentation(self.host, camera, state, self.renderers[size])
                buf = BytesIO(); np.save(buf, labels, allow_pickle=False)
                path = self.output / ("ids-%08d.npy" % len(self.rows))
                atomic_write_bytes(path, buf.getvalue(), fsync_dir=True)
                row.update(status="pass", segmentation_path=str(path), segmentation_sha256=sha256_file(path),
                           mapping=mapping, T_world_camera=transform)
            except Exception as exc:
                row["reason"] = type(exc).__name__ + ": " + str(exc)
                self.errors.append(deepcopy(row))
            self.rows.append(row)

    def close(self):
        from datafarm.kernel.io import atomic_write_json
        for renderer in self.renderers.values():
            try:
                renderer.close()
            except Exception as exc:
                self.errors.append({"stage": "close", "reason": str(exc)})
        value = {"schema": "datafarm.native-visibility-capture/1", "method": "native_object_id",
                 "source_sha256": sha256_file(__file__), "frames": self.rows, "errors": self.errors,
                 "status": "pass" if not self.errors else "abstain", "internal_only": True}
        atomic_write_json(self.output / "manifest.json", value, fsync_dir=True)
        return value


def observation_capture(store, episode, episode_ref, online_manifest, visibility_manifest,
                        *, views=None):
    """Convert authenticated original online PNGs and object-ID rows into gate input.

    Content-addressed output is additive. Missing segmentation remains absent
    evidence and yields RGB abstention. Periodic and independent terminal records
    retain distinct identities even at the same source step; no pixel replacement.
    """
    import numpy as np
    _check(online_manifest["episode_ref"] == episode_ref, "Episode binding differs")
    _check(online_manifest.get("status") == "complete" and online_manifest.get("write_finished") is True,
           "online RGB manifest is not complete")
    cameras, seen = [], set()
    camera_rows = online_manifest["render_request"]["cameras"]
    camera_ids = {c["camera_id"] for c in camera_rows}
    states = episode["state_trace"]

    def check_clock(row):
        step, timestamp = row.get("control_step"), row.get("time_s")
        _check(type(step) is int and 0 <= step < len(states), "invalid source control_step")
        _check(type(timestamp) in (int, float) and math.isfinite(timestamp)
               and abs(timestamp - states[step]["time_s"]) <= 1e-9, "source time_s differs")
        _check(row.get("state_sha256") == sha256_json(states[step]), "source state differs")
        return step

    visibility = {}
    for row in visibility_manifest.get("frames", []):
        _check(row.get("camera_id") in camera_ids, "undeclared visibility camera")
        step = check_clock(row)
        terminal = row.get("terminal", False)
        _check(type(terminal) is bool, "invalid visibility terminal flag")
        _check(not terminal or step == len(states)-1, "visibility terminal step differs")
        key = (row["camera_id"], step, terminal)
        _check(key not in visibility, "duplicate visibility frame")
        visibility[key] = row
    rgb_seen = set()
    for row in online_manifest["frames"]:
        _check(row.get("camera_id") in camera_ids, "undeclared RGB camera")
        step = check_clock(row)
        kind = row.get("event_kind")
        _check(kind in ("periodic", "terminal"), "invalid RGB event kind")
        _check(kind != "terminal" or step == len(states)-1, "RGB terminal step differs")
        key = (row["camera_id"], step, kind)
        _check(key not in rgb_seen, "duplicate RGB frame")
        rgb_seen.add(key)
        _check(row["status"] == "ok" and row["write_finished"] is True, "invalid RGB frame")
        # Authenticate both independent observations, including coincident clocks.
        _check(sha256_file(row["image"]["path"]) == row["image"]["sha256"], "RGB changed")
    for camera in camera_rows:
        cid = camera["camera_id"]
        _check(cid not in seen, "duplicate camera")
        seen.add(cid)
        view_id = (views or {}).get(cid, cid)
        selected = [r for r in online_manifest["frames"] if r["camera_id"] == cid
                    and r["event_kind"] == "periodic"]
        selected.sort(key=lambda r: r["control_step"])
        terminals = [r for r in online_manifest["frames"] if r["camera_id"] == cid
                     and r["event_kind"] == "terminal"]
        _check(len(terminals) == 1, "independent terminal RGB missing or ambiguous")
        stride = online_manifest["render_request"]["every_n_steps"]
        _check(type(stride) is int and stride > 0, "invalid periodic capture stride")
        _check([r["control_step"] for r in selected] == list(range(0, len(states), stride)),
               "periodic source coverage differs")
        intrinsic = store.put_json("camera.intrinsics", camera["intrinsics"]).to_dict()
        terminal_frame = None
        frames, extrinsics = [], []
        for i, row in enumerate(selected + terminals):
            step = row["control_step"]
            image = row["image"]; path = Path(image["path"])
            _check(sha256_file(path) == image["sha256"], "RGB changed")
            rgb_ref = store.put_file("capture.rgb", path, media_type="image/png").to_dict()
            _check(rgb_ref["sha256"] == image["sha256"], "RGB changed during publication")
            frame = {"frame_index": i, "control_step": step, "time_s": episode["state_trace"][step]["time_s"],
                     "state_sha256": row["state_sha256"], "rgb_ref": rgb_ref}
            v = visibility.get((cid, step, row["event_kind"] == "terminal"))
            if v is not None and v.get("status") == "pass":
                p = Path(v["segmentation_path"])
                _check(sha256_file(p) == v["segmentation_sha256"] and v["state_sha256"] == row["state_sha256"],
                       "segmentation state/file binding differs")
                _check(np.allclose(v["T_world_camera"], row["T_world_camera_opencv"], rtol=0, atol=1e-12),
                       "RGB and segmentation camera transforms differ")
                seg_ref = store.put_file("capture.internal-segmentation", p,
                                          media_type="application/x-npy").to_dict()
                _check(seg_ref["sha256"] == v["segmentation_sha256"], "segmentation changed during publication")
                binding = {"schema": "datafarm.segmentation-mapping/1", "episode_ref": deepcopy(episode_ref),
                           "scene_ref": deepcopy(episode["setup"]["scene_ref"]), "camera_id": cid,
                           "view_id": view_id, "variant_id": "raw", "frame_index": i,
                           "control_step": step, "time_s": frame["time_s"], "state_sha256": frame["state_sha256"],
                           **{k: deepcopy(v["mapping"][k]) for k in
                              ("method", "reliable", "labels", "background_ids")}}
                frame["segmentation"] = {"ref": seg_ref,
                    "mapping_ref": store.put_json("capture.segmentation-mapping", binding).to_dict()}
            from datafarm.render.plan import matrix_pose
            transform = matrix_pose(np.array(row["T_world_camera_opencv"]))
            if row["event_kind"] == "terminal":
                terminal_frame = {**frame, "event_kind": "terminal", "T_world_camera": transform,
                    "episode_ref": deepcopy(episode_ref), "scene_ref": deepcopy(episode["setup"]["scene_ref"]),
                    "intrinsics_ref": intrinsic}
            else:
                frames.append(frame)
                extrinsics.append({"frame_index": i, "control_step": step, "time_s": frame["time_s"],
                                   "T_world_camera": transform})
        cameras.append({"camera_id": cid, "view_id": view_id, "variant_id": "raw",
                        "intrinsics_ref": intrinsic, "terminal_frame": terminal_frame,
                        "extrinsics_ref": store.put_json("camera.extrinsics", {
                            "convention": "opencv", "frames": extrinsics}).to_dict(), "frames": frames})
    result = {"schema": "datafarm.observation-capture/1", "task_id": episode["setup"]["task_id"],
              "episode_ref": deepcopy(episode_ref), "scene_ref": deepcopy(episode["setup"]["scene_ref"]),
              "cameras": cameras}
    return store.put_json("observation-capture", result).to_dict()