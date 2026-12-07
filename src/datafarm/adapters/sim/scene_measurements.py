"""Full-scene snapshots using A node queries, without a physics step or rounding."""
from __future__ import annotations
from copy import deepcopy
from itertools import product
import math
from datafarm.adapters.sim import isaac_scene
from datafarm.ir.episode_state import UNITS, validate_state


def array(value):
    value = value.torch if hasattr(value, "torch") else value
    value = value.detach().cpu() if hasattr(value, "detach") else value
    return value.tolist() if hasattr(value, "tolist") else deepcopy(value)


def row(data, name):
    value = array(getattr(data, name))
    if len(value) != 1:
        raise ValueError("exactly one simulation environment required")
    return value[0]


class SceneMeasurements:
    def __init__(self, scene, graph, records, api, *, contact_query=None, rejected_sink=None):
        self.scene, self.graph, self.records, self.api = scene, deepcopy(graph), deepcopy(records), api
        self.nodes = [n["node_id"] for n in graph["nodes"]]
        # 默认查询带覆盖度证明；注入的旧式查询若只返回 list，则覆盖度记 unknown。
        self.contact_query = contact_query or isaac_scene.contacts_with_coverage
        self.rejected_sink = rejected_sink
        self.robot_node = next(n["node_id"] for n in graph["nodes"] if n["semantic_tag"] == "robot")

    def snapshot(self, step, dt):
        entities = {}
        for node in self.graph["nodes"]:
            handle = isaac_scene.entity(self.scene, node["node_id"])
            data = handle.data
            entry = {"availability": "available", "asset_id": node["asset_id"],
                     "position_m": row(data, "root_pos_w"), "quaternion_xyzw": row(data, "root_quat_w"),
                     "linear_velocity_m_s": row(data, "root_lin_vel_w"),
                     "angular_velocity_rad_s": row(data, "root_ang_vel_w"), "joints": [], "links": {}}
            names = list(getattr(handle, "joint_names", []))
            source = {j["name"]: j for j in self.records[node["asset_id"]]["joints"]}
            active = {n: j for n, j in source.items() if j["type"] != "fixed"}
            if set(names) != set(active):
                raise ValueError("source/runtime joint coverage mismatch")
            if names:
                q, dq = row(data, "joint_pos"), row(data, "joint_vel")
                if len(q) != len(names) or len(dq) != len(names):
                    raise ValueError("joint state dimension mismatch")
                entry["joints"] = [{"name": n, "type": active[n]["type"],
                    "unit": "m" if active[n]["type"] == "prismatic" else "rad", "q": q[i], "dq": dq[i]}
                    for i, n in enumerate(names)]
            body_names = list(getattr(handle, "body_names", []))
            if body_names:
                positions, rotations = row(data, "body_pos_w"), row(data, "body_quat_w")
                if len(body_names) != len(set(body_names)) or len(positions) != len(body_names) or len(rotations) != len(body_names):
                    raise ValueError("link state dimension mismatch")
                entry["links"] = {n: {"position_m": positions[i], "quaternion_xyzw": rotations[i]}
                                  for i, n in enumerate(body_names)}
            entities[node["node_id"]] = entry
        try:
            reply = self.contact_query(self.nodes)
            coverage = "unknown"
            if isinstance(reply, dict):
                rows, coverage = reply.get("rows"), reply.get("coverage")
                if coverage not in ("complete", "truncated"):
                    raise ValueError("contact coverage proof missing")
            else:
                rows = reply
            if not isinstance(rows, list):
                raise ValueError("contact query did not return rows")
            for item in rows:
                if set(item) != {"a", "b", "body_a", "body_b", "dist_m"} or not math.isfinite(item["dist_m"]):
                    raise ValueError("invalid contact row")
                if any(item[end] is not None and item[end] not in self.nodes for end in ("a", "b")):
                    raise ValueError("unknown contact endpoint")
            # complete 仅当求解器原始计数 nacon <= naconmax；缓冲区溢出记 truncated，无计数证明记 unknown。
            contact = {"availability": "available", "rows": [{**i, **{k: "usd:"+i[k] if i[k].startswith("/") else i[k] for k in ("body_a", "body_b")}} for i in rows], "coverage": coverage,
                       "force_availability": "unavailable", "normal_availability": "unavailable"}
        except Exception:
            contact = {"availability": "unavailable", "rows": None, "coverage": "unknown",
                       "force_availability": "unavailable", "normal_availability": "unavailable",
                       "reason_code": "CONTACT_QUERY_UNAVAILABLE"}
        contact.update(control_step=step, sampling="cycle_end_snapshot")
        robot = self.api.observe()
        value = {"control_step": step, "time_s": step*dt, "units": UNITS, "frame_id": "world",
                 "entities": entities, "robot": robot, "contacts": contact}
        try:
            return validate_state(value, node_ids=self.nodes, step=step, dt=dt)
        except ValueError:
            if self.rejected_sink is not None:
                self.rejected_sink(value)
            raise

    def resolve_frame(self, frame_id, step, dt):
        """Resolve named A frames using current measurements, not cached node layout."""
        return self._resolve_frame_from_state(frame_id, self.snapshot(step, dt))

    def _resolve_frame_from_state(self, frame_id, state):
        from datafarm.simulation.robot_semantics import compose
        if frame_id == self.graph.get("robot", {}).get("tcp", {}).get("frame_id"):
            if "tcp" not in state["robot"]:
                raise ValueError("TCP observation unavailable")
            return deepcopy(state["robot"]["tcp"])
        frames = {f["frame_id"]: f for f in self.graph["frames"]}
        def resolve(name, seen):
            if name == "world":
                return {"frame_id": "world", "position_m": [0, 0, 0], "quaternion_xyzw": [0, 0, 0, 1]}
            if name in state["entities"]:
                value = state["entities"][name]
                return {"frame_id": "world", "position_m": value["position_m"], "quaternion_xyzw": value["quaternion_xyzw"]}
            if name in seen or name not in frames:
                raise ValueError("frame not observable")
            frame = frames[name]
            # scene_graph 允许 parent 为 null，与 render/plan.py 一致视为挂在 world 上
            parent = frame["parent_frame_id"] or "world"
            return {"frame_id": "world", **compose(resolve(parent, seen | {name}), frame["pose"])}
        return resolve(frame_id, set())

    def projection_camera_ids(self):
        return sorted(camera["camera_id"] for camera in self.graph.get("cameras", [])
                      if camera["kind"] == "physical" and camera["distortion"]["model"] == "none")

    def project_target(self, request, step, dt):
        """Project asset-local points using a single measured scene snapshot."""
        import numpy as np
        from datafarm.kernel.io import is_finite_number
        from datafarm.render.plan import link_mount, optical_offset, pose_matrix
        from datafarm.simulation.tcp_control import ControlFault

        if (not isinstance(request, dict) or set(request) - {"camera_id", "target_id", "points_m"}
                or any(not isinstance(request.get(key), str) or not 0 < len(request[key]) <= 128
                       for key in ("camera_id", "target_id"))):
            raise ControlFault("INVALID_ARGUMENT")
        camera_id, target_id = request["camera_id"], request["target_id"]
        result = {"camera_id": camera_id, "target_id": target_id, "control_step": step,
                  "status": "unavailable", "in_frame": None, "occlusion_evaluated": False}
        camera = next((c for c in self.graph.get("cameras", []) if c["camera_id"] == camera_id), None)
        if camera is None or camera["kind"] != "physical":
            return {**result, "reason_code": "CAMERA_UNAVAILABLE"}
        if camera["distortion"]["model"] != "none":
            return {**result, "reason_code": "UNSUPPORTED_CAMERA_DISTORTION"}
        target = next((node for node in self.graph["nodes"] if node["node_id"] == target_id), None)
        if target is None:
            return {**result, "reason_code": "TARGET_UNAVAILABLE"}

        if "points_m" in request:
            points = request["points_m"]
            if (not isinstance(points, list) or not 1 <= len(points) <= 16
                    or any(not isinstance(point, list) or len(point) != 3
                           or not all(is_finite_number(value) for value in point) for point in points)):
                raise ControlFault("INVALID_ARGUMENT")
            point_source = "target_local_points"
        else:
            record = self.records[target["asset_id"]]
            bounds = next((source for source in (record.get("collision", {}), record.get("frames", {}))
                           if "bbox_min_m" in source and "bbox_max_m" in source), None)
            if bounds is None:
                return {**result, "reason_code": "TARGET_BOUNDS_UNAVAILABLE"}
            lower, upper = bounds["bbox_min_m"], bounds["bbox_max_m"]
            if (not all(isinstance(edge, list) and len(edge) == 3 and all(map(is_finite_number, edge))
                        for edge in (lower, upper)) or any(a > b for a, b in zip(lower, upper))):
                return {**result, "reason_code": "TARGET_BOUNDS_UNAVAILABLE"}
            points = list(product(*zip(lower, upper)))
            point_source = "asset_bbox_corners"

        state = self.snapshot(step, dt)
        try:
            if camera.get("link") is not None:
                links = state["entities"][camera["mount"]]["links"]
                body, body_to_link = link_mount(self.api.binding["descriptor"], camera["link"], tuple(links))
                world_mount = pose_matrix(links[body]) @ body_to_link
            else:
                world_mount = pose_matrix(self._resolve_frame_from_state(camera["mount"], state))
        except (ValueError, KeyError):
            return {**result, "reason_code": "CAMERA_MOUNT_UNAVAILABLE"}
        world_camera = world_mount @ optical_offset(camera)
        world_target = pose_matrix(state["entities"][target_id])
        camera_target = np.linalg.inv(world_camera) @ world_target
        intrinsics = camera["intrinsics"]
        width, height = intrinsics["width"], intrinsics["height"]
        projected = []
        for point in points:
            x, y, z = map(float, (camera_target @ [*point, 1])[:3])
            pixel = [intrinsics["fx"] * (x / z) + intrinsics["cx"],
                     intrinsics["fy"] * (y / z) + intrinsics["cy"]] if z > 0 else None
            if not math.isfinite(z) or (pixel is not None and not all(map(math.isfinite, pixel))):
                return {**result, "reason_code": "PROJECTION_NONFINITE"}
            inside = pixel is not None and 0 <= pixel[0] < width and 0 <= pixel[1] < height
            projected.append({"pixel_px": pixel, "depth_m": z, "in_frame": inside})
        in_frame = all(point["in_frame"] for point in projected)
        return {**result, "status": "projected", "in_frame": in_frame,
                "reason_code": "IN_FRAME" if in_frame else "OUT_OF_FRAME",
                "image_size_px": [width, height], "point_source": point_source, "points": projected}
