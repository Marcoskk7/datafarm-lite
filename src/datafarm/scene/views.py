"""场景视觉闸门的固定视角：由 SceneGraph 与 AssetRecord 推导 3 个虚拟相机，不由 agent 指定。

纯 numpy。聚焦范围是非 background 节点的世界系包围盒并上机器人基座；距离按范围缩放。
视角都避开机器人本体的遮挡（lab30 实测：正俯视时夹爪悬在物体上方、侧视时臂身挡住物体）：
`overhead`（从机器人对面高位斜俯视，机器人在画面上方）、`front`（从机器人对面低位平视，机器人在物体后方）、
`behind_robot`（从机器人身后斜上方看向物体）。
相机位姿是世界系 OpenCV 光学系（z 朝前、y 朝下），与 `render.plan.look_at` 一致。
"""
from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from datafarm.render.plan import look_at
from datafarm.scene.kinematics import pose_matrix
from datafarm.scene.layout import _record_bbox as record_bbox

VIEW_IDS = ("overhead", "front", "behind_robot")
FOV_DEG = 60.0
MIN_DISTANCE_M = 0.6
MAX_DISTANCE_M = 3.0


def _world_box(node: Mapping[str, Any], record: Mapping[str, Any]) -> np.ndarray:
    lo, hi = record_bbox(record)
    corners = np.array([[x, y, z, 1.0] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    return (pose_matrix(node["pose"]) @ corners.T).T[:, :3]


def focus(graph: Mapping[str, Any], records: Mapping[str, Mapping[str, Any]]) -> tuple[np.ndarray, float, np.ndarray]:
    """返回 (聚焦中心, 水平范围 m, 机器人基座 xyz)。没有非 background 节点时退回全部非机器人节点。"""
    robot = next(n for n in graph["nodes"] if n["semantic_tag"] == "robot")
    base = np.asarray(robot["pose"]["position_m"], float)
    others = [n for n in graph["nodes"] if n["semantic_tag"] != "robot"]
    chosen = [n for n in others if records[n["asset_id"]].get("role") != "background"] or others
    points = np.vstack([_world_box(n, records[n["asset_id"]]) for n in chosen] + [base[None, :]])
    lo, hi = points.min(axis=0), points.max(axis=0)
    return (lo + hi) / 2.0, float(max(hi[0] - lo[0], hi[1] - lo[1])), base


def intrinsics(width: int, height: int, fov_deg: float = FOV_DEG) -> dict[str, float]:
    fx = width / 2.0 / math.tan(math.radians(fov_deg) / 2.0)
    return {"width": int(width), "height": int(height), "fx": fx, "fy": fx, "cx": width / 2.0, "cy": height / 2.0}


def fixed_views(graph: Mapping[str, Any], records: Mapping[str, Mapping[str, Any]], *,
                width: int = 640, height: int = 480) -> list[dict[str, Any]]:
    """3 个虚拟视角，形如 RenderSpec 的 `views[]`（`kind: virtual`、`intrinsics`、世界系 `pose`）。"""
    target, extent, base = focus(graph, records)
    distance = min(max(1.6 * extent + 0.3, MIN_DISTANCE_M), MAX_DISTANCE_M)
    forward = target[:2] - base[:2]
    forward = forward / np.linalg.norm(forward) if np.linalg.norm(forward) > 1e-6 else np.array([1.0, 0.0])
    up = (0.0, 0.0, 1.0)

    def eye(along: float, height: float) -> Sequence[float]:
        """沿机器人→物体方向偏移 `along`×distance（正值在机器人对面），高 `height`×distance。"""
        return (target[0] + forward[0] * along * distance, target[1] + forward[1] * along * distance,
                target[2] + height * distance)

    eyes: dict[str, tuple[Sequence[float], Sequence[float]]] = {
        "overhead": (eye(0.45, 1.2), up),
        "front": (eye(1.0, 0.45), up),
        "behind_robot": (eye(-1.0, 0.7), up),
    }
    k = intrinsics(width, height)
    return [{"view_id": view_id, "kind": "virtual", "intrinsics": dict(k),
             "pose": look_at([float(v) for v in eyes[view_id][0]], target.tolist(), eyes[view_id][1])}
            for view_id in VIEW_IDS]
