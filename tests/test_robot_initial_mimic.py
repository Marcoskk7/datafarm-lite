"""CPU-only initialization regressions; no Isaac/GPU or physical success claims."""
from copy import deepcopy
from types import SimpleNamespace
import sys
from unittest.mock import Mock

import pytest

from datafarm.adapters.sim import isaac_scene, scene_runtime
from datafarm.simulation.robot_binding import discover_urdf


SOURCE = b'''<robot name="initial_fixture">
<link name="base"/><link name="arm"/><link name="master"/>
<link name="passive"/><link name="finger"/>
<joint name="arm" type="revolute"><parent link="base"/><child link="arm"/>
<limit lower="-1" upper="1" velocity="2" effort="5"/></joint>
<joint name="master" type="prismatic"><parent link="arm"/><child link="master"/>
<limit lower="0" upper=".1" velocity=".2" effort="5"/></joint>
<joint name="passive" type="prismatic"><parent link="master"/><child link="passive"/>
<limit lower="0" upper=".05" velocity=".1" effort="5"/>
<mimic joint="master" multiplier=".5"/></joint>
<joint name="finger" type="prismatic"><parent link="passive"/><child link="finger"/>
<limit lower="0" upper=".1" velocity=".2" effort="5"/>
<mimic joint="passive" multiplier="2"/></joint></robot>'''


class Tensor:
    def __init__(self, rows):
        self.rows = deepcopy(rows)

    def clone(self):
        return Tensor(self.rows)

    def __setitem__(self, key, value):
        _, index = key
        for row in self.rows:
            row[index] = value

    def __getitem__(self, index):
        return SimpleNamespace(tolist=lambda: self.rows[index][:])


class Robot:
    # Deliberately different from the descriptor order; passive has no drive.
    joint_names = ["finger", "arm", "passive", "master"]

    def __init__(self):
        self.data = SimpleNamespace(joint_pos=SimpleNamespace(torch=Tensor([[.01, .3, .01, .02]])),
                                    joint_stiffness=SimpleNamespace(torch=Tensor([[100, 100, 0, 100]])))
        self.calls = []

    def write_joint_position_to_sim_index(self, position):
        self.calls.append(("positions", deepcopy(position.rows)))
        self.data.joint_pos.torch = position.clone()

    def write_joint_velocity_to_sim_index(self, velocity):
        self.calls.append(("velocities", deepcopy(velocity.rows)))

    def set_joint_position_target_index(self, target):
        self.calls.append(("targets", deepcopy(target.rows)))


@pytest.fixture
def runtime(monkeypatch):
    robot = Robot()
    # Use a real mapping for entity(), with explicit write/update hooks.
    class Scene(dict):
        write_data_to_sim = Mock()
        update = Mock()
    scene = Scene(robot__fixture=robot)
    sim = SimpleNamespace(forward=Mock(), get_physics_dt=lambda: 1 / 120, step=Mock())
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(
        zeros_like=lambda t: Tensor([[0.] * len(r) for r in t.rows])))
    return robot, scene, sim


def restore(runtime, state, descriptor=None):
    _, scene, sim = runtime
    node = {"node_id": "robot.fixture", "joint_state": state}
    return isaac_scene.apply_robot_joint_state(sim, scene, node, descriptor=descriptor)


def test_master_only_restores_complete_chain_and_preserves_unrelated(runtime):
    result = restore(runtime, {"master": .04}, discover_urdf(SOURCE))
    robot, _, _ = runtime
    assert result == {"master": .04, "passive": .02, "finger": .04}
    assert robot.calls == [("positions", [[.04, .3, .02, .04]]),
                           ("velocities", [[0., 0., 0., 0.]]),
                           ("targets", [[.04, .3, .02, .04]])]


@pytest.mark.parametrize("with_descriptor", [False, True])
def test_no_declaration_does_not_touch_robot(runtime, with_descriptor):
    descriptor = discover_urdf(SOURCE) if with_descriptor else None
    _, scene, sim = runtime
    assert isaac_scene.apply_robot_joint_state(sim, scene, {"node_id": "robot.fixture"},
                                               descriptor=descriptor) == {}
    assert restore(runtime, {}, descriptor) == {}
    assert runtime[0].calls == []
    sim.forward.assert_not_called()
    scene.write_data_to_sim.assert_not_called()


def test_explicit_state_requires_descriptor_before_write(runtime):
    with pytest.raises(ValueError, match="requires a source-bound descriptor"):
        restore(runtime, {"master": .04})
    assert runtime[0].calls == []


@pytest.mark.parametrize("state", [{"missing": 0.}, {1: 0.}, {"": 0.},
                                   {"master": True}, {"master": "0.04"},
                                   {"master": float("nan")}, {"master": float("inf")},
                                   {"master": -.00000001}, {"master": .10000001},
                                   {"passive": .051}, {"arm": 2.}])
def test_invalid_initial_state_rejected_without_writes(runtime, state):
    with pytest.raises(ValueError):
        restore(runtime, state, discover_urdf(SOURCE))
    assert runtime[0].calls == []


def test_consistent_explicit_follower_is_accepted(runtime):
    result = restore(runtime, {"master": .04, "finger": .04}, discover_urdf(SOURCE))
    assert result["finger"] == .04
    assert result["passive"] == .02


def test_conflicting_explicit_follower_rejected(runtime):
    with pytest.raises(ValueError, match="explicit follower conflicts"):
        restore(runtime, {"master": .04, "finger": .03}, discover_urdf(SOURCE))
    assert runtime[0].calls == []


def test_follower_only_expands_descendants_not_ancestors(runtime):
    result = restore(runtime, {"passive": .01}, discover_urdf(SOURCE))
    assert result == {"passive": .01, "finger": .02}
    assert runtime[0].calls[0] == ("positions", [[.02, .3, .01, .02]])


def test_negative_multiplier_offset_and_reverse_descriptor_order(runtime):
    source = SOURCE.replace(b'multiplier=".5"', b'multiplier="-.5" offset=".05"')
    descriptor = discover_urdf(source)
    descriptor["joints"].reverse()
    result = restore(runtime, {"master": .04}, descriptor)
    assert result["passive"] == pytest.approx(.03)
    assert result["finger"] == pytest.approx(.06)


def test_effective_master_limit_from_follower_is_not_clipped(runtime):
    descriptor = discover_urdf(SOURCE.replace(b'upper=".05"', b'upper=".03"'))
    with pytest.raises(ValueError, match="exceeds position limits"):
        restore(runtime, {"master": .08}, descriptor)
    assert runtime[0].calls == []


@pytest.mark.parametrize("bad", [.03, float("nan"), float("inf")])
def test_derived_follower_readback_checked(runtime, bad):
    robot, _, sim = runtime
    sim.forward.side_effect = lambda: robot.data.joint_pos.torch.rows[0].__setitem__(0, bad)
    with pytest.raises(RuntimeError, match="robot.fixture.finger"):
        restore(runtime, {"master": .04}, discover_urdf(SOURCE))


def test_returns_actual_readback_without_rounding(runtime):
    robot, _, sim = runtime
    sim.forward.side_effect = lambda: robot.data.joint_pos.torch.rows[0].__setitem__(0, .040000123)
    assert restore(runtime, {"master": .04}, discover_urdf(SOURCE))["finger"] == .040000123


def test_initialize_passes_resolved_descriptor_and_restores_after_reset(runtime, monkeypatch):
    robot, scene, sim = runtime
    monkeypatch.setattr(isaac_scene, "apply_initial_state", Mock())
    resolved = {"graph": {"nodes": [{"node_id": "robot.fixture", "semantic_tag": "robot",
                                    "joint_state": {"master": .04}}]},
                "specs": {}, "descriptor": discover_urdf(SOURCE)}
    reset = Mock(side_effect=lambda: robot.data.joint_pos.torch.rows[0].__setitem__(1, .7))
    result = scene_runtime.initialize(sim, scene, resolved, reset=reset, settle_steps=1)
    reset.assert_called_once()
    assert robot.calls[0] == ("positions", [[.04, .7, .02, .04]])
    sim.step.assert_called_once_with(render=False)
    assert result["state_restore"] == "unverified"


def test_initialize_legacy_no_descriptor_no_declaration(runtime, monkeypatch):
    monkeypatch.setattr(isaac_scene, "apply_initial_state", Mock())
    resolved = {"graph": {"nodes": [{"node_id": "robot.fixture", "semantic_tag": "robot"}]}, "specs": {}}
    scene_runtime.initialize(runtime[2], runtime[1], resolved, reset=Mock(), settle_steps=0)
    assert runtime[0].calls == []


def test_load_scene_descriptor_is_from_verified_urdf(tmp_path):
    # Existing source-bound fixture exercises the real loader, not a mocked key.
    from test_scene_load import build_work
    from test_scene_layout import URDF
    _, store, prepared, ref = build_work(tmp_path)
    resolved = scene_runtime.load_scene(store, ref, prepared,
                                        asset_roots=scene_runtime.asset_roots(prepared))
    assert resolved["descriptor"] == discover_urdf(URDF)


@pytest.mark.parametrize("state", [None, [], [("master", .04)]])
def test_nonmapping_declaration_rejected(runtime, state):
    with pytest.raises(ValueError, match="named mapping"):
        restore(runtime, state, discover_urdf(SOURCE))
    assert runtime[0].calls == []


def test_runtime_descriptor_names_must_match(runtime):
    descriptor = discover_urdf(SOURCE)
    runtime[0].joint_names = ["finger", "arm", "passive", "wrong"]
    with pytest.raises(ValueError, match="Runtime/source"):
        restore(runtime, {"arm": .2}, descriptor)
    assert runtime[0].calls == []


def test_overflow_in_derived_value_rejected(runtime):
    descriptor = discover_urdf(SOURCE)
    for joint in descriptor["joints"]:
        if joint["name"] == "passive":
            joint["mimic"]["multiplier"] = 1e308
        if joint["type"] != "fixed":
            joint["limits"]["position"] = None
    with pytest.raises(ValueError, match="finite number"):
        restore(runtime, {"master": 10.}, descriptor)
    assert runtime[0].calls == []


def test_consistent_explicit_intermediate_is_canonicalized_before_descendants(runtime):
    descriptor = discover_urdf(SOURCE)
    descriptor["joints"].reverse()
    result = restore(runtime, {"master": .04, "passive": .0200000000001}, descriptor)
    assert result == {"master": .04, "passive": .02, "finger": .04}


@pytest.mark.parametrize("state", [{"passive": .03}, {"finger": .03},
                                   {"passive": .03, "finger": .06}])
def test_follower_only_conflicts_with_preserved_parent_rejected(runtime, state):
    with pytest.raises(ValueError, match="explicit follower conflicts"):
        restore(runtime, state, discover_urdf(SOURCE))
    assert runtime[0].calls == []
    assert runtime[0].data.joint_pos.torch.rows == [[.01, .3, .01, .02]]


def test_leaf_only_consistent_with_retained_parent_preserves_master(runtime):
    assert restore(runtime, {"finger": .02}, discover_urdf(SOURCE)) == {"finger": .02}
    assert runtime[0].calls[0] == ("positions", [[.02, .3, .01, .02]])


@pytest.mark.parametrize("value", [10**1000, -(10**1000)])
def test_huge_integer_rejected_as_value_error_without_writes(runtime, value):
    with pytest.raises(ValueError, match="finite number"):
        restore(runtime, {"master": value}, discover_urdf(SOURCE))
    assert runtime[0].calls == []


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_follower_only_nonfinite_retained_parent_rejected(runtime, value):
    runtime[0].data.joint_pos.torch.rows[0][2] = value
    with pytest.raises(ValueError, match="finite number"):
        restore(runtime, {"finger": .02}, discover_urdf(SOURCE))
    assert runtime[0].calls == []



def test_follower_only_retained_parent_limit_is_strict(runtime):
    runtime[0].data.joint_pos.torch.rows[0][2] = -.00000001
    with pytest.raises(ValueError, match="retained parent exceeds position limits"):
        restore(runtime, {"finger": 0.}, discover_urdf(SOURCE))
    assert runtime[0].calls == []


def test_readback_tolerance_uses_raw_not_rounded_values(runtime):
    robot, _, sim = runtime
    sim.forward.side_effect = lambda: robot.data.joint_pos.torch.rows[0].__setitem__(0, .0401001)
    with pytest.raises(RuntimeError, match="robot.fixture.finger"):
        restore(runtime, {"master": .04}, discover_urdf(SOURCE))


@pytest.fixture
def float32_runtime(runtime, monkeypatch):
    # Real IEEE float32 CPU storage/arithmetic, not the list-based Tensor fixture.
    # Torch is unavailable locally; only its finfo/zeros_like surface is substituted.
    import numpy as np

    class Float32Tensor:
        dtype = np.dtype("float32")

        def __init__(self, rows):
            self.rows = np.array(rows, dtype=self.dtype)

        def clone(self):
            return Float32Tensor(self.rows.copy())

        def __getitem__(self, index):
            return self.rows[index]

        def __setitem__(self, index, value):
            self.rows[index] = value

    robot, _, _ = runtime
    robot.data.joint_pos.torch = Float32Tensor([[.01, .3, .01, .02]])
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(
        finfo=np.finfo, zeros_like=lambda t: Float32Tensor(np.zeros_like(t.rows))))
    return runtime


def test_real_float32_follower_only_accepts_representation_error(float32_runtime):
    import numpy as np
    robot, _, _ = float32_runtime
    original = robot.data.joint_pos.torch.rows.copy()
    assert float(original[0, 3]) == .019999999552965164
    result = restore(float32_runtime, {"passive": .01}, discover_urdf(SOURCE))
    assert result["passive"] == float(np.float32(.01))
    assert result["finger"] == float(np.float32(.02))
    # Neither master nor unrelated arm is inferred or rewritten.
    assert robot.data.joint_pos.torch.rows[0, 3] == original[0, 3]
    assert robot.data.joint_pos.torch.rows[0, 1] == original[0, 1]


@pytest.mark.parametrize("value", [.0100001, .0099999, .03])
def test_real_float32_significant_follower_error_rejected(float32_runtime, value):
    with pytest.raises(ValueError, match="explicit follower conflicts"):
        restore(float32_runtime, {"passive": value}, discover_urdf(SOURCE))
    assert float32_runtime[0].calls == []


def test_real_float32_explicit_parent_comparison_remains_strict(float32_runtime):
    with pytest.raises(ValueError, match="explicit follower conflicts"):
        restore(float32_runtime, {"master": .02, "passive": .0100000001}, discover_urdf(SOURCE))
    assert float32_runtime[0].calls == []


def test_real_float32_limit_not_relaxed_by_representation_bound(float32_runtime):
    float32_runtime[0].data.joint_pos.torch.rows[0, 3] = -.00000001
    with pytest.raises(ValueError, match="retained parent exceeds position limits"):
        restore(float32_runtime, {"passive": 0.}, discover_urdf(SOURCE))
    assert float32_runtime[0].calls == []



def test_real_float32_combined_intermediate_leaf_propagates_runtime_error(float32_runtime):
    robot, _, _ = float32_runtime
    original = robot.data.joint_pos.torch.rows.copy()
    descriptor = discover_urdf(SOURCE)
    descriptor["joints"].reverse()
    result = restore(float32_runtime, {"passive": .01, "finger": .02}, descriptor)
    assert result["passive"] == float(original[0, 2])
    assert result["finger"] == float(original[0, 3])
    assert robot.data.joint_pos.torch.rows[0, 3] == original[0, 3]
    assert robot.data.joint_pos.torch.rows[0, 1] == original[0, 1]


@pytest.mark.parametrize("leaf", [.0200001, .0199999, .03])
def test_real_float32_combined_leaf_significant_error_rejected(float32_runtime, leaf):
    with pytest.raises(ValueError, match="explicit follower conflicts"):
        restore(float32_runtime, {"passive": .01, "finger": leaf}, discover_urdf(SOURCE))
    assert float32_runtime[0].calls == []


def test_real_float32_all_explicit_root_chain_remains_strict(float32_runtime):
    with pytest.raises(ValueError, match="explicit follower conflicts"):
        restore(float32_runtime, {"master": .02, "passive": .01, "finger": .0200000001},
                discover_urdf(SOURCE))
    assert float32_runtime[0].calls == []
