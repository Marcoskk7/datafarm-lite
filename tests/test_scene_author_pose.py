"""严格位姿与安装诊断回传下一轮；任务提示不包含资产 ID 或坐标。"""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from datafarm.ir.common import IRError
from datafarm.scene import layout
from datafarm.scene.authoring import asset_set_key, round_prompt
from tests.test_scene_authoring import GOOD, FakePrepare, ScriptedAgent, attempts, run
from tests.test_scene_layout import clamp_records

ROOT = Path(__file__).resolve().parents[1]
TASK = ROOT / "examples/task/block-stack"
POSE = {"frame_id": "world", "position_m": [0.35, 0.0, 0.072], "quaternion_xyzw": [0, 0, 0, 1]}


def prompt(tmp_path, **kwargs):
    return round_prompt(instructions="ROLE", request_text="REQUEST", round_index=1, max_rounds=2,
                        workspace=tmp_path, simready_command="simready", previous=None, **kwargs)


def test_pose_contract_is_explicit_without_reading_other_files(tmp_path):
    text = prompt(tmp_path)
    for term in ("robot.base_pose", '"frame_id": "world"', '"position_m"', '"quaternion_xyzw"',
                 "metres", "[x, y, z, w]", "unit quaternion", "unknown fields"):
        assert term in text


def test_valid_explicit_pose_is_preserved():
    spec = deepcopy(GOOD)
    spec["robot"]["base_pose"] = deepcopy(POSE)
    before = deepcopy(spec)
    assert layout.robot_base_pose(spec, [], {}) == POSE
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


def test_mount_contract_is_generic_and_explicit_in_every_prompt(tmp_path):
    text = prompt(tmp_path)
    for term in ('on: "floor"', 'mount_style: "tabletop"', "C-clamp", "surface", "rerun prepare"):
        assert term in text
    assert "block-stack" not in text
    assert "primitives_cube_nvidia_a01" not in text


@pytest.mark.parametrize("on,style", [("floor", None), ("floor", "tabletop"), ("object.table", "tabletop")])
@pytest.mark.parametrize("explicit", [False, True])
def test_floor_or_tabletop_mount_rejects_clamp_records_with_actionable_error(on, style, explicit):
    spec = deepcopy(GOOD)
    spec["robot"]["on"] = on
    if style:
        spec["robot"]["mount_style"] = style
    if explicit:
        spec["robot"]["base_pose"] = deepcopy(POSE)
    records = {spec["robot"]["asset_id"]: clamp_records()["robot.clamp"]}
    with pytest.raises(IRError) as caught:
        layout.robot_base_pose(spec, [], records)
    for term in ("robot.arm", "C-clamp", "surface", "mount_style", "tabletop", "rerun prepare"):
        assert term in str(caught.value)


@pytest.mark.parametrize("explicit", [False, True])
def test_floor_tabletop_mount_accepts_surface_records(explicit):
    spec = deepcopy(GOOD)
    spec["robot"].update(on="floor", mount_style="tabletop")
    if explicit:
        spec["robot"]["base_pose"] = deepcopy(POSE)
    records = FakePrepare().pool
    base = layout.robot_base_pose(spec, [], {spec["robot"]["asset_id"]: records["robot"]})
    expected = POSE if explicit else {**POSE, "position_m": [0.35, 0.0, layout.SUPPORT_CLEARANCE_M + 0.02]}
    assert base == expected


def test_mount_style_changes_prepare_key_but_position_edits_do_not():
    spec = deepcopy(GOOD)
    key = asset_set_key(spec)
    spec["robot"].update(on="floor", xy_m=[0.0, 0.0], yaw_deg=90, base_pose=deepcopy(POSE))
    assert asset_set_key(spec) == key
    spec["robot"]["mount_style"] = "tabletop"
    assert asset_set_key(spec) != key


def test_floor_mount_error_reaches_next_round_and_reprepare_removes_clamp(tmp_path):
    surface = FakePrepare().pool["robot"]

    class MountPrepare(FakePrepare):
        def __call__(self, layout_path, prep_dir):
            records = super().__call__(layout_path, prep_dir)
            robot = json.loads(layout_path.read_text())["robot"]
            record = surface if robot.get("mount_style") == "tabletop" else clamp_records()["robot.clamp"]
            records[robot["asset_id"]] = {**deepcopy(record), "asset_id": robot["asset_id"]}
            return records

    bad = deepcopy(GOOD)
    bad["robot"].update(on="floor", base_pose=deepcopy(POSE))
    fixed = deepcopy(GOOD)
    fixed["robot"]["mount_style"] = "tabletop"
    agent = ScriptedAgent([bad, fixed])
    prepare = MountPrepare()
    result = run(tmp_path, agent, prepare, max_rounds=2)
    assert result.accepted
    first, second = attempts(tmp_path)
    assert not first["accepted"] and second["accepted"]
    error = first["plan"]["error"]
    for term in ("C-clamp", "surface", "mount_style", "tabletop", "rerun prepare"):
        assert term in error
    assert error in agent.prompts[1]
    assert first["prepare"]["asset_set_sha256"] != second["prepare"]["asset_set_sha256"]
    assert len(prepare.calls) == 2


def test_one_sentence_config_routes_only_user_level_floor_mount_guidance(tmp_path):
    config = json.loads((TASK / "e2e.json").read_text())
    assert config["variables"]["sentence"] == (
        "Stack one NVIDIA cube on top of another NVIDIA cube on the floor with the AIRBOT single-arm G2 robot.")
    scene = next(s for s in config["stages"] if s["id"] == "scene")
    path = scene["command"][scene["command"].index("--guidance") + 1]
    guidance = (ROOT / path.replace("{repo}/", "")).read_text()
    assert guidance == ("# Block-stack scene requirements\n\n"
                        "The robot must be floor-mounted, with no C-clamp visible.\n"
                        "Both cubes must start on the floor within the robot's reach.\n")
    assert guidance in prompt(tmp_path, guidance_text=guidance)


def test_scene_stage_sources_the_deployment_environment():
    config = json.loads((TASK / "e2e.json").read_text())
    scene = next(s for s in config["stages"] if s["id"] == "scene")
    assert scene["command"][0] == "{repo}/examples/task/block-stack/with_env.sh"
    assert "{repo}/examples/task/block-stack/scene-author.md" in scene["inputs"]


def test_task_guidance_reaches_every_author_round(tmp_path):
    from datafarm.scene.authoring import author_layout
    from tests.test_scene_authoring import DESCRIPTOR, REQUEST, RULES, without_randomization

    guidance = "The robot must be floor-mounted, with no C-clamp visible."
    agent = ScriptedAgent([without_randomization(), GOOD])
    result = author_layout(request_path=REQUEST, work=tmp_path / "work", rules=RULES, instructions="ROLE",
                           max_rounds=2, run_agent=agent, prepare_assets=FakePrepare(),
                           load_descriptor=lambda spec, records: DESCRIPTOR, kinematic_only=True,
                           guidance_text=guidance)
    assert result.accepted
    assert len(agent.prompts) == 2
    assert all(guidance in text for text in agent.prompts)
