"""Derive a `datafarm.task-capabilities/1` record from one accepted SceneGraph.

The derivation is strict: observations come from the robot node, its
AssetRecord and the other scene nodes. A field that cannot be derived fails
the build. Robot-specific motion limits and control budgets are explicit
inputs; a task may override an observation only with a stated basis.
"""
from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from datafarm.ir import asset_record, scene_graph
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import is_finite_number
from datafarm.kernel.store import ArtifactStore
from datafarm.task.planning import validate_capabilities

MOTION_KEYS = {"max_control_steps", "linear_speed_m_s", "angular_speed_rad_s",
               "position_tolerance_m", "orientation_tolerance_rad"}
GRIPPER_KEYS = {"gripper_speed_m_s", "gripper_tolerance_m"}
BUDGET_KEYS = {"max_actions", "max_steps", "max_wall_s"}
OBSERVATION_KEYS = {"id", "availability", "unit", "frame_id"}
OVERRIDE_KEYS = OBSERVATION_KEYS | {"reason", "basis"}
PROGRAM_CONTRACT = {
    "entry_point": "TaskExpert.run",
    "return": "None; the host records every primitive and measured state",
    "allowed_imports": ["math"],
    "action_semantics": "Each primitive runs synchronously to completion or failure on the host-owned "
                        "physics clock; requested targets are not achieved states.",
    "observation_mode": "privileged_state",
}


def _positive(value: Any, label: str, *, integer: bool = False) -> None:
    if integer and (type(value) is not int or value <= 0):
        raise ValueError(f"{label} must be a positive integer")
    if not integer and (not is_finite_number(value) or value <= 0):
        raise ValueError(f"{label} must be a positive finite number")


def _motion(value: Mapping[str, Any], *, gripper: bool) -> dict[str, Any]:
    allowed = MOTION_KEYS | (GRIPPER_KEYS if gripper else set())
    if not isinstance(value, Mapping) or set(value) != allowed:
        raise ValueError(f"motion needs exactly {sorted(allowed)}")
    _positive(value["max_control_steps"], "motion.max_control_steps", integer=True)
    for key in MOTION_KEYS - {"max_control_steps"}:
        _positive(value[key], f"motion.{key}")
    if gripper:
        for key in GRIPPER_KEYS:
            _positive(value[key], f"motion.{key}")
    return deepcopy(dict(value))


def _budgets(value: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping) or set(value) != BUDGET_KEYS:
        raise ValueError(f"control budgets need exactly {sorted(BUDGET_KEYS)}")
    _positive(value["max_actions"], "control_budgets.max_actions", integer=True)
    _positive(value["max_steps"], "control_budgets.max_steps", integer=True)
    _positive(value["max_wall_s"], "control_budgets.max_wall_s")
    return deepcopy(dict(value))


def _gripper(record: Mapping[str, Any], controlled: list[str], requested: str | None) -> tuple[str, float] | None:
    by_name = {joint["name"]: joint for joint in record["joints"]}
    if requested is not None:
        joint = by_name.get(requested)
        if joint is None or joint["type"] != "prismatic" or requested not in controlled:
            raise ValueError(f"gripper_joint {requested!r} is not a controlled prismatic robot joint")
        return requested, float(joint["limits"]["upper"])
    candidates = [name for name in controlled if by_name.get(name, {}).get("type") == "prismatic"]
    if not candidates:
        return None
    if len(candidates) != 1:
        raise ValueError(f"cannot choose one gripper joint from {candidates}; set gripper_joint explicitly")
    name = candidates[0]
    return name, float(by_name[name]["limits"]["upper"])


def _observations(graph: Mapping[str, Any], record: Mapping[str, Any], *,
                  gripper: tuple[str, float] | None) -> list[dict[str, Any]]:
    robot = graph["robot"]
    robot_node = next(node for node in graph["nodes"] if node["semantic_tag"] == "robot")
    controlled = list(robot["controlled_joints"])
    gripper_name = gripper[0] if gripper else None
    arm_joints = [name for name in controlled if name != gripper_name]
    by_name = {joint["name"]: joint for joint in record["joints"]}
    observations = [
        {"id": "state.robot.tcp", "availability": "available", "unit": "m", "frame_id": "world"},
    ]
    if gripper:
        observations.append({"id": "state.robot.gripper", "availability": "available", "unit": "m",
                             "frame_id": "world"})
    if all(by_name[name]["type"] == "revolute" for name in arm_joints):
        observations.append({"id": "state.robot.joints", "availability": "available", "unit": "rad",
                             "frame_id": robot_node["node_id"]})
    else:
        # 混合关节类型（如直线导轨）没有统一单位，逐关节给出观测。
        observations += [{"id": f"state.robot.joints.{name}", "availability": "available",
                          "unit": "m" if by_name[name]["type"] == "prismatic" else "rad",
                          "frame_id": robot_node["node_id"]} for name in arm_joints]
    observations += [
        {"id": "state.contacts", "availability": "available", "unit": "m", "frame_id": "world"},
        {"id": "state.contacts.force", "availability": "unavailable", "unit": "N", "frame_id": "world",
         "reason": "Newton contact query returns signed distance and bodies only; forces and normals are unavailable."},
    ]
    for node in graph["nodes"]:
        if node["semantic_tag"] == "robot":
            continue
        node_id = node["node_id"]
        observations.append({"id": f"state.entities.{node_id}.pose", "availability": "available",
                             "unit": "m", "frame_id": "world"})
    return observations


def _entity_observations(store: ArtifactStore, graph: Mapping[str, Any]) -> list[dict[str, Any]]:
    assets = {item["asset_id"]: item for item in graph["assets"]}
    observations = []
    for node in graph["nodes"]:
        if node["semantic_tag"] == "robot":
            continue
        node_id = node["node_id"]
        record = store.load(ArtifactRef.from_dict(assets[node["asset_id"]]["record"]))
        joints = [joint for joint in record["joints"] if joint["type"] != "fixed"]
        if joints:
            types = {joint["type"] for joint in joints}
            if types == {"prismatic"}:
                observations.append({"id": f"state.entities.{node_id}.joints", "availability": "available",
                                     "unit": "m", "frame_id": node_id})
            elif types == {"revolute"}:
                observations.append({"id": f"state.entities.{node_id}.joints", "availability": "available",
                                     "unit": "rad", "frame_id": node_id})
            else:
                for joint in joints:
                    unit = "m" if joint["type"] == "prismatic" else "rad"
                    observations.append({"id": f"state.entities.{node_id}.joints.{joint['name']}",
                                         "availability": "available", "unit": unit, "frame_id": node_id})
        if record["frames"].get("link_frame_ids"):
            observations.append({"id": f"state.entities.{node_id}.links", "availability": "available",
                                 "unit": "m", "frame_id": "world"})
    return observations


def _api(graph: Mapping[str, Any], motion: Mapping[str, Any], gripper: tuple[str, float] | None) -> dict[str, str]:
    tcp_frame = graph["robot"]["tcp"]["frame_id"]
    api = {
        "robot.observe": "Measured one Episode IR state_trace entry: world-frame node poses, typed joint q/dq, "
                         "robot joint q/dq, TCP pose and gripper width when declared, and contact rows. "
                         "Does not advance physics.",
        "robot.move_tcp": (
            "Bounded Newton differential-IK tracking of the " + tcp_frame + " TCP, not collision-checked. "
            "request = {schema_version: 'tcp-motion-request/1', target_pose: {frame_id: 'world' | a scene node id | '"
            + tcp_frame + "', position_m, quaternion_xyzw}, mode: 'pose' | 'position', max_control_steps <= "
            + str(motion["max_control_steps"]) + ", settle_steps >= 5, linear_speed_m_s <= "
            + str(motion["linear_speed_m_s"]) + ", angular_speed_rad_s <= " + str(motion["angular_speed_rad_s"])
            + ", position_tolerance_m <= " + str(motion["position_tolerance_m"])
            + ", orientation_tolerance_rad <= " + str(motion["orientation_tolerance_rad"])
            + "}. Returns tcp-motion-result/1; a non-completed result is recorded, not hidden."),
    }
    if gripper:
        api["robot.move_gripper"] = (
            "Two-finger gripper opening in metres, 0.." + f"{gripper[1]:g}" + ". request = "
            "{schema_version: 'gripper-motion-request/1', width_m, speed_m_s <= "
            + str(motion["gripper_speed_m_s"]) + ", tolerance_m <= " + str(motion["gripper_tolerance_m"])
            + ", settle_steps >= 5, max_control_steps <= " + str(motion["max_control_steps"])
            + "}. Completes when the measured width stays within tolerance; a blocked finger is reported as blocked.")
    return api


def build_capabilities(store: ArtifactStore, scene_ref: Mapping[str, Any], *,
                       motion: Mapping[str, Any], budgets: Mapping[str, Any],
                       gripper_joint: str | None = None,
                       overrides: Mapping[str, Mapping[str, Any]] | None = None,
                       extra_observations: list[Mapping[str, Any]] | None = None) -> dict[str, Any]:
    graph = store.load(ArtifactRef.from_dict(scene_ref))
    scene_graph.validate(graph)
    robot_node = next((node for node in graph["nodes"] if node["semantic_tag"] == "robot"), None)
    if robot_node is None:
        raise ValueError("SceneGraph has no robot node")
    record_ref = next((item["record"] for item in graph["assets"]
                       if item["asset_id"] == robot_node["asset_id"]), None)
    if record_ref is None:
        raise ValueError("robot node has no AssetRecord reference")
    record = store.load(ArtifactRef.from_dict(record_ref))
    asset_record.validate(record)
    declared_gripper = graph["robot"].get("gripper")
    if not declared_gripper:
        if gripper_joint is not None:
            raise ValueError("gripper joint supplied but the SceneGraph robot declares no gripper")
        gripper = None
    else:
        gripper = _gripper(record, list(graph["robot"]["controlled_joints"]), gripper_joint)
        if gripper is None:
            raise ValueError("SceneGraph robot declares a gripper but no controlled prismatic joint was found")
    observations = _observations(graph, record, gripper=gripper) + _entity_observations(store, graph)
    frames = {item["frame_id"] for item in graph["frames"]} | {node["node_id"] for node in graph["nodes"]}
    frames.add(graph["robot"]["tcp"]["frame_id"])
    seen = set()
    for observation in observations:
        if observation["id"] in seen:
            raise ValueError(f"duplicate observation {observation['id']}")
        seen.add(observation["id"])
        if observation["frame_id"] not in frames:
            raise ValueError(f"observation {observation['id']} uses unknown frame {observation['frame_id']}")
    for observation_id, override in (overrides or {}).items():
        target = next((item for item in observations if item["id"] == observation_id), None)
        if target is None:
            raise ValueError(f"override for unknown observation {observation_id}")
        if not isinstance(override, Mapping) or set(override) - OVERRIDE_KEYS or "basis" not in override:
            raise ValueError(f"override {observation_id} needs a basis and only observation fields")
        if override.get("id", observation_id) != observation_id:
            raise ValueError(f"override {observation_id} cannot change the observation id")
        if not isinstance(override["basis"], str) or not override["basis"].strip():
            raise ValueError(f"override {observation_id} needs a nonempty basis")
        for key, value in override.items():
            if key != "basis":
                target[key] = value
        if target["availability"] == "unavailable" and not target.get("reason"):
            raise ValueError(f"unavailable override {observation_id} needs a reason")
        if target["frame_id"] not in frames:
            raise ValueError(f"override {observation_id} uses unknown frame {target['frame_id']}")
    for observation in extra_observations or []:
        if not isinstance(observation, Mapping) or set(observation) - OVERRIDE_KEYS:
            raise ValueError("extra observations need observation fields plus a basis")
        if (not isinstance(observation.get("basis"), str) or not observation["basis"].strip()
                or not OBSERVATION_KEYS <= set(observation)):
            raise ValueError("extra observation needs id, availability, unit, frame_id and basis")
        if observation["id"] in seen:
            raise ValueError(f"duplicate observation {observation['id']}")
        if observation["frame_id"] not in frames:
            raise ValueError(f"extra observation {observation['id']} uses unknown frame {observation['frame_id']}")
        seen.add(observation["id"])
        observations.append({key: value for key, value in observation.items() if key != "basis"})
    motion = _motion(motion, gripper=gripper is not None)
    methods = "observe(), move_tcp(request)" + (", move_gripper(request)" if gripper else "")
    result = {
        "schema": "datafarm.task-capabilities/1",
        "scene_ref": deepcopy(dict(scene_ref)),
        "api": _api(graph, motion, gripper),
        "program_contract": {
            **PROGRAM_CONTRACT,
            "signature": f"class TaskExpert with def run(self, robot) -> None; robot exposes {methods}",
        },
        "observations": observations,
        "control_budgets": _budgets(budgets),
    }
    validate_capabilities(result, scene_ref)
    return result
