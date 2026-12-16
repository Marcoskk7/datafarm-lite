"""CPU contracts only: no Isaac launch, GPU, or physical-quality claim."""
from contextlib import nullcontext
from copy import deepcopy
import json
import sys
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

from datafarm.adapters.sim import isaac_scene, scene_runtime
from datafarm.entry import scene_files
from datafarm.ir.common import IRError
from datafarm.kernel.store import ArtifactStore
from datafarm.scene import layout
from datafarm.simulation.robot_binding import discover_urdf
from test_scene_layout import SPEC, URDF, records, ref
from tools import scene_assemble


DECLARED = {"gripper_master": 0.3, "left_follower": 0.2, "right_follower": -0.1}
REACH = {"checked": True, "ok": True, "notes": "CPU fixture", "targets": []}
SETTLE = {"ran": True, "steps": 1, "max_drift_m": 0.0, "stable": True,
          "new_contacts": [], "measured_joint_state": {}}
PENETRATION = {"ran": True, "max_depth_m": 0.0, "ok": True}


@pytest.fixture
def contract():
    spec = deepcopy(SPEC)
    spec["robot"]["package_asset"] = "toy"
    spec["robot"]["joint_state"] = dict(DECLARED)
    descriptor = discover_urdf(URDF)
    for name in DECLARED:
        descriptor["joints"].append({
            "name": name, "type": "revolute", "limits": {"position": [-0.5, 0.5]},
            "mimic": None if name == "gripper_master" else
            {"joint": "gripper_master", "multiplier": 1, "offset": 0}})
    return spec, descriptor, records()


def graph_for(contract, *, backend=None):
    spec, descriptor, assets = contract
    nodes = layout.resolve_nodes(spec, assets)
    return layout.build_scene_graph(
        spec=spec, nodes=nodes, records=assets,
        record_refs={k: ref("ir.asset-record", "a").to_dict() for k in assets},
        descriptor=descriptor, asset_bundle=ref("scene.asset-bundle", "b").to_dict(),
        ledger=ref("ir.physics-ledger", "c").to_dict(),
        runtime_profile=ref("sim.runtime-profile", "d").to_dict(),
        reach=REACH, settle=SETTLE, penetration=PENETRATION, backend=backend)


def test_graph_preserves_three_explicit_positions_and_episode_initialization(contract, monkeypatch):
    spec, descriptor, _ = contract
    before = deepcopy(descriptor)
    graph = graph_for(contract)
    robot = graph["nodes"][0]
    assert robot["joint_state"] == DECLARED
    assert robot["joint_state"] is not spec["robot"]["joint_state"]
    assert descriptor == before
    assert "gripper_master" in graph["robot"]["controlled_joints"]
    assert "left_follower" not in graph["robot"]["controlled_joints"]
    # Exercise the existing Episode-side initialization boundary without a simulator.
    initial = Mock()
    apply_robot = Mock(return_value=dict(DECLARED))
    monkeypatch.setattr(isaac_scene, "apply_initial_state", initial)
    monkeypatch.setattr(isaac_scene, "apply_robot_joint_state", apply_robot)
    simulation, scene, reset = Mock(), Mock(), Mock()
    scene_runtime.initialize(simulation, scene, {"graph": graph, "specs": {}, "runtime_profile": {}},
                             reset=reset, settle_steps=0)
    reset.assert_called_once()
    assert apply_robot.call_args.args[2]["joint_state"] == DECLARED


@pytest.mark.parametrize("declared, message", [
    ({"missing": 0.1}, "unknown robot joint"),
    ({"gripper_.*": 0.1}, "unknown robot joint"),
    ({"tip": 0}, "unknown robot joint"),
    ({1: 0.1}, "unknown robot joint"),
    *[({"gripper_master": value}, "finite non-bool") for value in
      (True, False, "0.3", None, float("nan"), float("inf"), -float("inf"), 10**400)],
    ({"gripper_master": 0.500001}, "outside author position limits"),
    ({"left_follower": -0.500001}, "outside author position limits"),
    ({"right_follower": 0.500001}, "outside author position limits"),
    (None, "must be an object"),
    ([], "must be an object"),
])
def test_graph_rejects_invalid_robot_initial_state(contract, declared, message):
    contract[0]["robot"]["joint_state"] = declared
    with pytest.raises(IRError, match=message):
        graph_for(contract)


@pytest.mark.parametrize("value", [-0.5, 0, 0.5])
def test_author_bounds_are_inclusive(contract, value):
    contract[0]["robot"]["joint_state"] = {name: value for name in DECLARED}
    assert graph_for(contract)["nodes"][0]["joint_state"] == {name: value for name in DECLARED}


def test_no_mimic_expansion_or_effective_limit_substitution(contract):
    # A follower's narrower author limits must not replace the master's own bounds here.
    contract[1]["joints"][-1]["limits"]["position"] = [-0.1, 0.1]
    contract[0]["robot"]["joint_state"] = {"gripper_master": 0.4}
    assert graph_for(contract)["nodes"][0]["joint_state"] == {"gripper_master": 0.4}


def test_continuous_joint_has_no_author_position_bounds(contract):
    joint = contract[1]["joints"][-1]
    joint.update(type="continuous", limits={"position": None})
    contract[0]["robot"]["joint_state"] = {joint["name"]: 123.0}
    assert graph_for(contract)["nodes"][0]["joint_state"] == {joint["name"]: 123.0}


def test_undeclared_default_graph_is_unchanged(contract):
    spec, descriptor, _ = contract
    del spec["robot"]["joint_state"]
    assert layout.robot_joint_state(spec["robot"], {}) == {}
    default = graph_for(contract)
    assert "joint_state" not in default["nodes"][0]
    spec["robot"]["joint_state"] = {}
    empty = graph_for(contract)
    assert empty["nodes"][0].pop("joint_state") == {}
    assert empty == default
    assert descriptor["joints"][-1]["limits"]["position"] == [-0.5, 0.5]


@pytest.fixture
def check_host(contract, tmp_path, monkeypatch):
    spec, descriptor, assets = contract
    spec_path = tmp_path / "spec.json"
    spec_path.write_text(json.dumps(spec), encoding="utf-8")
    (tmp_path / "prepared.json").write_text("{}", encoding="utf-8")
    nodes = layout.resolve_nodes(spec, assets)
    planned = {"spec_sha256": scene_assemble.sha256_file(spec_path), "nodes": nodes,
               "robot_base_pose": layout.robot_base_pose(spec, nodes, assets),
               "reachability": deepcopy(REACH), "footprint": {"ok": True}}
    (tmp_path / "plan.json").write_text(json.dumps(planned), encoding="utf-8")
    prepared = {"assets": {k: {"body": "robot" if k == "robot.toy" else "rigid",
                              "record": ref("ir.asset-record", "a").to_dict()}
                           for k in assets}, "bundle_files": []}
    prepared["assets"]["robot.toy"]["package"] = str(tmp_path)
    store = ArtifactStore(tmp_path / "store")
    monkeypatch.setattr(scene_assemble, "_records", lambda work: (store, prepared, assets))
    descriptor_loader = Mock(return_value=(descriptor, tmp_path / "toy.urdf"))
    monkeypatch.setattr(scene_assemble, "robot_descriptor", descriptor_loader)
    monkeypatch.setattr(scene_files, "verify_prepared_files", Mock())
    solver = SimpleNamespace(integrator="fixture", use_mujoco_contacts=True)
    sim_cfg = SimpleNamespace(physics=SimpleNamespace(solver_cfg=solver, num_substeps=1))
    simulation = Mock()
    simulation.get_physics_dt.return_value = 1 / 120
    scene = Mock()
    launch = Mock(return_value=nullcontext())
    for name, members in {
        "warp": {"config": SimpleNamespace(enable_backward=True)},
        "isaaclab": {},
        "isaaclab.app": {"add_launcher_args": Mock(), "launch_simulation": launch},
        "isaaclab.sim": {"SimulationContext": Mock(return_value=simulation)},
        "isaaclab.scene": {"InteractiveScene": Mock(return_value=scene)},
        "robot_profiles": {"make_robot_cfg": Mock(), "make_simulation_cfg": Mock(return_value=sim_cfg)},
    }.items():
        module = ModuleType(name)
        module.__dict__.update(members)
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(scene_runtime, "verify_solver_substeps", Mock())
    build = Mock(return_value=Mock())
    initial = Mock(return_value={"object.cabinet": [0.2]})
    # Deliberately distinct readback: evidence must store the function result, not intent.
    readback = {name: value + 0.000001 for name, value in DECLARED.items()}
    apply_robot = Mock(return_value=readback)
    settle = Mock(return_value=(deepcopy(SETTLE), deepcopy(PENETRATION)))
    for name, function in (("build_scene_cfg", build), ("apply_initial_state", initial),
                           ("apply_robot_joint_state", apply_robot), ("settle", settle)):
        monkeypatch.setattr(isaac_scene, name, function)
    calls = Mock()
    for name, function in (("reset_sim", simulation.reset), ("reset_scene", scene.reset),
                           ("initial", initial), ("robot", apply_robot), ("settle", settle)):
        calls.attach_mock(function, name)
    args = SimpleNamespace(work=tmp_path, spec=spec_path, backend="newton_mjwarp", launcher=[],
                           solver_substeps=None, nconmax=4096, njmax=8192, settle_s=0,
                           drift_tol=0.005, speed_tol=0.01, joint_tol_active=0.02,
                           joint_tol_passive=0.005, penetration_tol=0.003)
    yield SimpleNamespace(args=args, build=build, initial=initial, robot=apply_robot, settle=settle,
                          calls=calls, readback=readback, launch=launch, loader=descriptor_loader,
                          descriptor=descriptor, store=store)


def test_check_passes_descriptor_preserves_intent_and_records_actual_readback(check_host):
    host = check_host
    assert scene_assemble.check(host.args) == 0
    assert host.build.call_args.kwargs["robot_node"]["joint_state"] == DECLARED
    assert host.robot.call_args.args[2]["joint_state"] == DECLARED
    assert host.robot.call_args.kwargs == {"descriptor": host.descriptor}
    host.loader.assert_called_once_with(host.args.work, "toy")
    assert [c[0] for c in host.calls.mock_calls] == ["reset_sim", "reset_scene", "initial", "robot", "settle"]
    evidence = scene_assemble.load_json(host.args.work / "check.json")
    assert evidence["initial_robot_joint_state"] == host.readback
    assert evidence["initial_robot_joint_state"] != DECLARED
    assert evidence["initial_joint_state"] == {"object.cabinet": [0.2]}
    from datafarm.kernel.artifacts import ArtifactRef
    stored = host.store.load(ArtifactRef.from_dict(evidence["evidence"]))
    assert stored["initial_robot_joint_state"] == host.readback
    graph = scene_assemble.load_json(host.args.work / "scene-graph.json")
    assert graph["nodes"][0]["joint_state"] == DECLARED


def test_check_readback_failure_does_not_publish_graph_or_evidence(check_host):
    host = check_host
    host.robot.side_effect = RuntimeError("robot.arm.gripper_master: simulator readback mismatch")
    with pytest.raises(RuntimeError, match="readback mismatch"):
        scene_assemble.check(host.args)
    host.settle.assert_not_called()
    assert not (host.args.work / "check.json").exists()
    assert not (host.args.work / "scene-graph.json").exists()


@pytest.mark.parametrize("declared", [{"typo": 0.1}, {"left_follower": float("nan")},
                                     {"right_follower": 0.6}, {"gripper_master": True}])
def test_check_rejects_invalid_state_before_launch(check_host, declared):
    host = check_host
    spec = scene_assemble.load_json(host.args.spec)
    spec["robot"]["joint_state"] = declared
    host.args.spec.write_text(json.dumps(spec), encoding="utf-8")
    planned = scene_assemble.load_json(host.args.work / "plan.json")
    planned["spec_sha256"] = scene_assemble.sha256_file(host.args.spec)
    (host.args.work / "plan.json").write_text(json.dumps(planned), encoding="utf-8")
    with pytest.raises(IRError):
        scene_assemble.check(host.args)
    host.launch.assert_not_called()
    host.robot.assert_not_called()
    assert not (host.args.work / "check.json").exists()


def test_check_undeclared_defaults_remain_untouched(check_host):
    host = check_host
    spec = scene_assemble.load_json(host.args.spec)
    del spec["robot"]["joint_state"]
    host.args.spec.write_text(json.dumps(spec), encoding="utf-8")
    planned = scene_assemble.load_json(host.args.work / "plan.json")
    planned["spec_sha256"] = scene_assemble.sha256_file(host.args.spec)
    (host.args.work / "plan.json").write_text(json.dumps(planned), encoding="utf-8")
    host.robot.return_value = {}
    assert scene_assemble.check(host.args) == 0
    assert "joint_state" not in host.robot.call_args.args[2]
    assert scene_assemble.load_json(host.args.work / "check.json")["initial_robot_joint_state"] == {}
    assert "joint_state" not in scene_assemble.load_json(host.args.work / "scene-graph.json")["nodes"][0]


def test_real_helper_undeclared_state_does_not_access_simulator():
    simulation, scene = Mock(), Mock()
    assert isaac_scene.apply_robot_joint_state(simulation, scene, {"node_id": "robot.arm"}) == {}
    assert not simulation.mock_calls
    assert not scene.mock_calls


@pytest.mark.parametrize("declared", [DECLARED, {"gripper_master": 0}, {"unknown": 0.1}])
def test_native_graph_rejects_nonempty_robot_state(contract, declared):
    from datafarm.ir.scene_graph import NATIVE_MUJOCO_BACKEND
    contract[0]["robot"]["joint_state"] = declared
    with pytest.raises(IRError, match="mujoco_native.*robot.joint_state.*initial_joint_positions"):
        graph_for(contract, backend=NATIVE_MUJOCO_BACKEND)


@pytest.mark.parametrize("empty", [False, True])
def test_native_graph_without_robot_state_remains_compatible(contract, empty):
    from datafarm.ir.scene_graph import NATIVE_MUJOCO_BACKEND
    if empty:
        contract[0]["robot"]["joint_state"] = {}
    else:
        del contract[0]["robot"]["joint_state"]
    graph = graph_for(contract, backend=NATIVE_MUJOCO_BACKEND)
    assert graph["backend"] == NATIVE_MUJOCO_BACKEND
    assert "joint_state" not in graph["nodes"][0]
    contract[0]["robot"].pop("joint_state", None)
    assert graph == graph_for(contract, backend=NATIVE_MUJOCO_BACKEND)


@pytest.mark.parametrize("declared", [DECLARED, {"gripper_master": 0}, {"unknown": 0.1}])
def test_native_direct_check_rejects_before_artifact_or_config_access(tmp_path, declared):
    from datafarm.entry import mujoco_scene_check
    report = tmp_path / "check.json"
    report.write_text("preserve existing evidence", encoding="utf-8")
    with pytest.raises(ValueError, match="mujoco_native.*robot.joint_state.*initial_joint_positions"):
        mujoco_scene_check.check(SimpleNamespace(work=tmp_path), {"robot": {"joint_state": declared}},
                                 None, None, None, None)
    assert report.read_text(encoding="utf-8") == "preserve existing evidence"


def test_native_cli_check_rejects_before_prepared_loading(tmp_path, monkeypatch):
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps({"robot": {"joint_state": {"gripper_master": 0}}}), encoding="utf-8")
    load = Mock(side_effect=AssertionError("must not load prepared assets"))
    monkeypatch.setattr(scene_assemble, "_records", load)
    with pytest.raises(ValueError, match="mujoco_native.*robot.joint_state.*initial_joint_positions"):
        scene_assemble.check(SimpleNamespace(work=tmp_path, spec=spec, backend="mujoco_native"))
    load.assert_not_called()


@pytest.mark.parametrize("empty", [False, True])
def test_native_config_initial_positions_still_reach_reset(tmp_path, monkeypatch, empty):
    from datafarm.entry import mujoco_scene_check as native_check
    robot = {"node_id": "robot.arm", "asset_id": "robot.toy"}
    if empty:
        robot["joint_state"] = {}
    config = {"initial_joint_positions": {"j1": 0.25}, "robot_profile": {}, "control_profile": {}}
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    args = SimpleNamespace(work=tmp_path, mujoco_config=config_path, launcher=[], solver_substeps=None,
                           settle_s=1 / 120, probe_s=1 / 120, drift_tol=0.005, speed_tol=0.01,
                           joint_tol_active=0.02, joint_tol_passive=0.005, penetration_tol=0.003,
                           spec=config_path)
    monkeypatch.setattr(native_check, "robot_descriptor", Mock(return_value=({}, None)))
    monkeypatch.setattr(native_check, "validate_current_plan", Mock())
    monkeypatch.setattr(native_check, "load_migrated", Mock(return_value=({}, {})))
    monkeypatch.setattr(native_check.native, "build_scene", Mock())
    monkeypatch.setattr(native_check.ControlProfile, "from_dict", Mock(return_value=object()))
    runtime = Mock()
    # Stop immediately after observing reset; no native simulation or functionality expansion.
    runtime.reset.side_effect = RuntimeError("CPU reset boundary reached")
    monkeypatch.setattr(native_check.native, "NativeScene", Mock(return_value=runtime))
    prepared = {"assets": {"robot.toy": {"package": str(tmp_path), "package_asset": "toy"}}}
    with pytest.raises(RuntimeError, match="CPU reset boundary reached"):
        native_check.check(args, {"robot": robot}, None, prepared, {},
                           {"nodes": [], "robot_base_pose": {}})
    runtime.reset.assert_called_once_with(config["initial_joint_positions"], 0)
    assert json.loads(config_path.read_text(encoding="utf-8")) == config
