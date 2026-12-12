"""严格位姿与安装诊断回传下一轮；任务提示不包含资产 ID 或坐标。"""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from datafarm.ir.common import IRError
from datafarm.scene import layout
from datafarm.scene.authoring import asset_set_key, round_prompt
from tests.test_scene_authoring import GOOD, FakePrepare, ScriptedAgent, attempts, run

ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "examples/task/block-stack"
POSE = {"frame_id": "world", "position_m": [0.35, 0.0, 0.072], "quaternion_xyzw": [0, 0, 0, 1]}


def prompt(tmp_path, **kwargs):
    return round_prompt(instructions="ROLE", request_text="REQUEST", round_index=1, max_rounds=2,
                        workspace=tmp_path, simready_command="simready", previous=None, docs_root=ROOT, **kwargs)


def test_pose_contract_is_explicit_without_reading_other_files(tmp_path):
    text = prompt(tmp_path)
    for term in ("robot.base_pose", '"frame_id": "world"', '"position_m"', '"quaternion_xyzw"',
                 "metres", "[x, y, z, w]", "unit quaternion", "unknown fields"):
        assert term in text


def test_valid_explicit_pose_is_preserved():
    spec = deepcopy(GOOD)
    spec["robot"]["base_pose"] = deepcopy(POSE)
    before = deepcopy(spec)
    assert layout.robot_base_pose(spec, [], {spec["robot"]["asset_id"]: FakePrepare().pool["robot"]}) == POSE
    assert spec == before


@pytest.mark.parametrize("bad,field", [
    ({"frame_id": "world", "xyz_m": [0, 0, 0], "quat_zwyz": [0, 0, 0, 1]}, "xyz_m"),
    ({**POSE, "xyz_m": [0, 0, 0]}, "xyz_m"),
    ({k: v for k, v in POSE.items() if k != "position_m"}, "position_m"),
    ({**POSE, "position_m": [0, 0]}, "position_m"),
    ({**POSE, "position_m": [0, 0, float("nan")]}, "position_m"),
    ({**POSE, "quaternion_xyzw": [0, 0, 0, 2]}, "quaternion_xyzw"),
    ({**POSE, "frame_id": "robot.base"}, "frame_id"),
    ({**POSE, "frame_id": ""}, "frame_id"),
    ({k: v for k, v in POSE.items() if k != "quaternion_xyzw"}, "quaternion_xyzw"),
    ({**POSE, "position_m": [True, 0, 0]}, "position_m"),
    (None, "robot.base_pose"),
])
def test_invalid_pose_names_field_and_expected_units_order_without_repair(bad, field):
    spec = deepcopy(GOOD)
    spec["robot"]["base_pose"] = bad
    with pytest.raises(IRError) as caught:
        layout.robot_base_pose(spec, [], {})
    text = str(caught.value)
    for term in (field, "robot.base_pose", "frame_id", "position_m", "quaternion_xyzw", "metres", "[x, y, z, w]"):
        assert term in text
    assert spec["robot"]["base_pose"] is bad


def test_bad_pose_feedback_is_actionable_and_agent_repairs_next_round(tmp_path):
    bad = deepcopy(GOOD)
    bad["robot"]["base_pose"] = {"frame_id": "world", "xyz_m": POSE["position_m"], "quat_zwyz": [0, 0, 0, 1]}
    agent = ScriptedAgent([bad, GOOD])
    result = run(tmp_path, agent)
    assert result.accepted
    first, second = attempts(tmp_path)
    assert not first["accepted"] and second["accepted"]
    error = first["plan"]["error"]
    for term in ("robot.base_pose", "xyz_m", "quat_zwyz", "position_m", "quaternion_xyzw", "metres", "[x, y, z, w]"):
        assert term in error
    assert error in agent.prompts[1]
    kept = tmp_path / "work" / first["layout"]["kept"]
    assert json.loads(kept.read_text())["robot"]["base_pose"] == bad["robot"]["base_pose"]
    assert len(agent.prompts) == 2


def test_mount_contract_is_clamp_free_and_task_independent(tmp_path):
    text = prompt(tmp_path)
    for term in ("always surface-mounted without a clamp", "on + xy_m + yaw_deg", "host derives the height"):
        assert term in text
    assert "block-stack" not in text
    assert "primitives_cube_nvidia_a01" not in text


@pytest.mark.parametrize("on", ["floor", "object.table"])
@pytest.mark.parametrize("explicit", [False, True])
def test_non_surface_records_are_rejected_with_actionable_error(on, explicit):
    spec = deepcopy(GOOD)
    spec["robot"]["on"] = on
    if explicit:
        spec["robot"]["base_pose"] = deepcopy(POSE)
    record = deepcopy(FakePrepare().pool["robot"])
    record["collision"]["base_mount"] = {"kind": "edge_clamp"}
    with pytest.raises(IRError) as caught:
        layout.robot_base_pose(spec, [], {spec["robot"]["asset_id"]: record})
    for term in ("robot.arm", "surface", "clamp-free", "rerun prepare"):
        assert term in str(caught.value)


@pytest.mark.parametrize("explicit", [False, True])
def test_floor_mount_accepts_surface_records(explicit):
    spec = deepcopy(GOOD)
    spec["robot"]["on"] = "floor"
    if explicit:
        spec["robot"]["base_pose"] = deepcopy(POSE)
    records = FakePrepare().pool
    base = layout.robot_base_pose(spec, [], {spec["robot"]["asset_id"]: records["robot"]})
    expected = POSE if explicit else {**POSE, "position_m": [0.35, 0.0, layout.SUPPORT_CLEARANCE_M + 0.02]}
    assert base == expected


@pytest.mark.parametrize("field,value", [("mount_style", "tabletop"), ("mount", {"edge": "+x", "along_m": 0.0})])
@pytest.mark.parametrize("explicit", [False, True])
def test_removed_mount_fields_are_rejected_even_with_explicit_pose(field, value, explicit):
    spec = deepcopy(GOOD)
    spec["robot"][field] = value
    if explicit:
        spec["robot"]["base_pose"] = deepcopy(POSE)
    with pytest.raises(ValueError, match=rf"robot\.{field} was removed; clamp-free surface mounting is always used"):
        layout.robot_base_pose(spec, [], {})


def test_position_edits_do_not_change_prepare_key():
    spec = deepcopy(GOOD)
    key = asset_set_key(spec)
    spec["robot"].update(on="floor", xy_m=[0.0, 0.0], yaw_deg=90, base_pose=deepcopy(POSE))
    assert asset_set_key(spec) == key


def test_scene_stage_keeps_sentence_and_deployment_environment():
    config = json.loads((TASK / "e2e.json").read_text())
    assert config["variables"]["sentence"] == (
        "Stack one NVIDIA cube on top of another NVIDIA cube on the floor with the AIRBOT single-arm G2 robot.")
    scene = next(s for s in config["stages"] if s["id"] == "scene")
    assert scene["command"][0] == "{repo}/examples/task/block-stack/with_env.sh"
    assert "--guidance" not in scene["command"]
    assert scene["inputs"] == ["request.yaml"]
    assert not (TASK / "scene-author.md").exists()


@pytest.fixture
def prepared_robot(tmp_path, monkeypatch):
    """模拟 USD 操作，直接执行 prepare 并保留真实的记录校验。"""
    from types import SimpleNamespace

    from datafarm.adapters.sim import usd_assets
    from datafarm.scene import mounts
    from tests.test_scene_authoring import DESCRIPTOR
    from tools import scene_assemble

    package = tmp_path / "package"
    package.mkdir()
    usd = package / "robot.usda"
    urdf = package / "robot.urdf"
    usd.write_text("#usda 1.0\n")
    urdf.write_text("<robot/>")
    monkeypatch.setattr(scene_assemble, "robot_descriptor", lambda *a: (DESCRIPTOR, urdf))
    monkeypatch.setattr(scene_assemble, "robot_delivery", lambda *a: {"usd": usd.name})
    monkeypatch.setattr(scene_assemble, "verified_robot_layer_files", lambda *a: {})
    calls = []
    measured = {"bbox_min_m": [-0.1, -0.1, -0.02], "bbox_max_m": [0.1, 0.1, 0.08]}

    def wrapper(source, target, hardware):
        calls.append(("wrapper", source, target, hardware))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("#usda 1.0\n# clamp removed\n")
        return {"wrapper": target.name}

    def bbox(source):
        calls.append(("bbox", source))
        return measured

    monkeypatch.setattr(usd_assets, "robot_collision_wrapper", wrapper)
    monkeypatch.setattr(usd_assets, "fixed_base_collision_bbox", bbox)
    spec = tmp_path / "scene-layout.json"
    args = SimpleNamespace(spec=spec, work=tmp_path / "work", cache=tmp_path / "cache",
                           robot_package=package, robot_retrieved_at="2026-12-12T00:00:00Z",
                           backend="newton_mjwarp", migrate_mujoco=False)
    return scene_assemble, mounts, args, calls, measured, usd


@pytest.mark.parametrize("package_asset", ["airbot_single", "airbot_dual", "dualxarm"])
def test_prepare_always_removes_clamp_and_calibrates_remaining_surface(prepared_robot, package_asset):
    tool, mounts, args, calls, measured, usd = prepared_robot
    args.spec.write_text(json.dumps({"assets": [], "robot": {"asset_id": "robot.arm",
                                                           "package_asset": package_asset}}))
    hardware = mounts.load(tool.ROBOT_MOUNTS, package_asset).get("tabletop_hardware_prims", [])
    assert tool.prepare(args) == 0
    _, prepared, records = tool._records(args.work)
    collision = records["robot.arm"]["collision"]
    assert collision["base_mount"] == {"kind": "surface"}
    assert collision["base_support_z_m"] == measured["bbox_min_m"][2]
    assert collision["base_footprint_min_m"] == measured["bbox_min_m"][:2]
    assert collision["base_footprint_max_m"] == measured["bbox_max_m"][:2]
    if hardware:
        target = Path(prepared["assets"]["robot.arm"]["wrapper"])
        assert target.parent.parent == (args.work / "collision").resolve()
        assert target.parent.name.startswith("generation-")
        assert target.name == f"{package_asset}-tabletop.usda"
        assert calls == [("wrapper", usd, target, hardware), ("bbox", target)]
        assert prepared["assets"]["robot.arm"]["wrapper"] == str(target.resolve())
    else:
        assert calls == [("bbox", usd)]
        assert "wrapper" not in prepared["assets"]["robot.arm"]


@pytest.mark.parametrize("marker", [{"edge_clamp": {"axis": "-x", "edge_plane_m": -0.121}},
                                   {"hardware_collider_prims": ["Geometry/clamp"]}])
def test_prepare_rejects_clamp_calibration_without_removal_prims(prepared_robot, monkeypatch, marker):
    tool, mounts, args, calls, _, _ = prepared_robot
    monkeypatch.setattr(mounts, "load", lambda *a: marker)
    args.spec.write_text(json.dumps({"assets": [], "robot": {"asset_id": "robot.arm",
                                                           "package_asset": "airbot_single"}}))
    with pytest.raises(ValueError, match="clamp-free surface mounting requires explicit tabletop_hardware_prims"):
        tool.prepare(args)
    assert calls == []


@pytest.mark.parametrize("field,value", [("mount_style", "tabletop"), ("mount", {"edge": "+x", "along_m": 0})])
def test_prepare_rejects_removed_layout_fields_before_asset_io(prepared_robot, field, value):
    tool, _, args, calls, _, _ = prepared_robot
    args.spec.write_text(json.dumps({"assets": [], "robot": {"asset_id": "robot.arm",
                                                           "package_asset": "airbot_single", field: value}}))
    with pytest.raises(ValueError, match=rf"robot\.{field} was removed; clamp-free surface mounting is always used"):
        tool.prepare(args)
    assert calls == []
