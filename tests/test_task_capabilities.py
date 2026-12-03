"""Task-capability derivation: robot facts, gripper presence and explicit overrides."""
from copy import deepcopy
from pathlib import Path

import pytest

from b_contract_fixtures import planning_fixture
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.task.capabilities import build_capabilities

MOTION = {"max_control_steps": 600, "linear_speed_m_s": 0.25, "angular_speed_rad_s": 1.0,
          "position_tolerance_m": 0.005, "orientation_tolerance_rad": 0.05,
          "gripper_speed_m_s": 0.25, "gripper_tolerance_m": 0.005}
BUDGETS = {"max_actions": 40, "max_steps": 6000, "max_wall_s": 900}


def scene_with_gripper(tmp_path: Path, *, gripper: bool = True):
    store, _, scene, _, _, _ = planning_fixture(tmp_path)
    graph = store.load(ArtifactRef.from_dict(scene))
    robot_node = next(node for node in graph["nodes"] if node["semantic_tag"] == "robot")
    asset = next(item for item in graph["assets"] if item["asset_id"] == robot_node["asset_id"])
    record = store.load(ArtifactRef.from_dict(asset["record"]))
    if gripper:
        record = deepcopy(record)
        record["joints"].append({"name": "gripper_joint", "type": "prismatic", "axis": [1.0, 0.0, 0.0],
                                 "limits": {"lower": 0.0, "upper": 0.072},
                                 "parent": "l6", "child": "end_link"})
        graph["robot"]["controlled_joints"].append("gripper_joint")
    else:
        graph["robot"]["gripper"] = None
    asset["record"] = store.put_json("ir.asset-record", record).to_dict()
    return store, store.put_json("ir.scene-graph", graph).to_dict()


def test_gripper_observations_and_api_are_derived_from_the_robot_record(tmp_path):
    store, scene = scene_with_gripper(tmp_path)
    value = build_capabilities(store, scene, motion=MOTION, budgets=BUDGETS)
    assert "robot.move_gripper" in value["api"]
    ids = {item["id"] for item in value["observations"]}
    assert {"state.robot.tcp", "state.robot.gripper", "state.robot.joints",
            "state.contacts", "state.contacts.force"} <= ids
    assert "0.072" in value["api"]["robot.move_gripper"]
    assert "move_gripper(request)" in value["program_contract"]["signature"]


def test_missing_gripper_removes_gripper_observation_and_api(tmp_path):
    store, scene = scene_with_gripper(tmp_path, gripper=False)
    motion = {key: value for key, value in MOTION.items()
              if key not in ("gripper_speed_m_s", "gripper_tolerance_m")}
    value = build_capabilities(store, scene, motion=motion, budgets=BUDGETS)
    assert "robot.move_gripper" not in value["api"]
    ids = {item["id"] for item in value["observations"]}
    assert "state.robot.gripper" not in ids
    assert "move_gripper" not in value["program_contract"]["signature"]


def test_prismatic_rails_without_a_gripper_are_observed_per_joint(tmp_path):
    store, scene = scene_with_gripper(tmp_path, gripper=False)
    graph = store.load(ArtifactRef.from_dict(scene))
    robot_node = next(node for node in graph["nodes"] if node["semantic_tag"] == "robot")
    asset = next(item for item in graph["assets"] if item["asset_id"] == robot_node["asset_id"])
    record = deepcopy(store.load(ArtifactRef.from_dict(asset["record"])))
    for name in ("rail_x", "rail_y"):
        record["joints"].append({"name": name, "type": "prismatic", "axis": [1.0, 0.0, 0.0],
                                 "limits": {"lower": 0.0, "upper": 0.5}, "parent": "l6", "child": "end_link"})
        graph["robot"]["controlled_joints"].append(name)
    asset["record"] = store.put_json("ir.asset-record", record).to_dict()
    scene = store.put_json("ir.scene-graph", graph).to_dict()
    motion = {key: value for key, value in MOTION.items()
              if key not in ("gripper_speed_m_s", "gripper_tolerance_m")}
    value = build_capabilities(store, scene, motion=motion, budgets=BUDGETS)
    assert "robot.move_gripper" not in value["api"]
    units = {item["id"]: item["unit"] for item in value["observations"]}
    assert "state.robot.joints" not in units and "state.robot.gripper" not in units
    assert units["state.robot.joints.rail_x"] == units["state.robot.joints.rail_y"] == "m"
    revolute = next(n for n in graph["robot"]["controlled_joints"] if not n.startswith("rail_"))
    assert units[f"state.robot.joints.{revolute}"] == "rad"


def test_override_requires_a_basis_and_a_known_frame(tmp_path):
    store, scene = scene_with_gripper(tmp_path)
    with pytest.raises(ValueError, match="basis"):
        build_capabilities(store, scene, motion=MOTION, budgets=BUDGETS,
                           overrides={"state.contacts": {"availability": "unavailable"}})
    with pytest.raises(ValueError, match="unknown frame"):
        build_capabilities(store, scene, motion=MOTION, budgets=BUDGETS,
                           overrides={"state.contacts": {"frame_id": "frame.missing",
                                                         "basis": "host note"}})
    value = build_capabilities(
        store, scene, motion=MOTION, budgets=BUDGETS,
        overrides={"state.contacts": {"availability": "unavailable", "reason": "disabled by host",
                                      "basis": "host disabled the contact query for this run"}})
    contacts = next(item for item in value["observations"] if item["id"] == "state.contacts")
    assert contacts["availability"] == "unavailable" and contacts["reason"] == "disabled by host"
    with pytest.raises(ValueError, match="cannot change the observation id"):
        build_capabilities(store, scene, motion=MOTION, budgets=BUDGETS,
                           overrides={"state.contacts": {"id": "state.other", "basis": "rename"}})


def test_extra_observation_basis_must_be_a_nonempty_string(tmp_path):
    store, scene = scene_with_gripper(tmp_path)
    base = {"id": "state.entities.object.plate.joints", "availability": "available",
            "unit": "m", "frame_id": "object.plate"}
    for basis in (True, "   "):
        with pytest.raises(ValueError, match="basis"):
            build_capabilities(store, scene, motion=MOTION, budgets=BUDGETS,
                               extra_observations=[{**base, "basis": basis}])


def test_extra_observation_needs_id_fields_and_basis(tmp_path):
    store, scene = scene_with_gripper(tmp_path)
    with pytest.raises(ValueError, match="basis"):
        build_capabilities(store, scene, motion=MOTION, budgets=BUDGETS,
                           extra_observations=[{"id": "state.entities.object.plate.joints",
                                                "availability": "available", "unit": "m",
                                                "frame_id": "object.plate"}])
    value = build_capabilities(
        store, scene, motion=MOTION, budgets=BUDGETS,
        extra_observations=[{"id": "state.entities.object.plate.joints", "availability": "available",
                             "unit": "m", "frame_id": "object.plate",
                             "basis": "host measured plate joint coverage"}])
    assert any(item["id"] == "state.entities.object.plate.joints" for item in value["observations"])
