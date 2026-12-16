"""CPU-only Lab3 quaternion contracts; no Isaac/GPU or pixel-quality evidence.

Pinned official source (e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4):
source/isaaclab/isaaclab/sensors/camera/camera.py:498-542 (setter XYZW),
camera_data.py:217-228 (readback XYZW), and
source/isaaclab/isaaclab/utils/math.py:166-197 (matrix_from_quat XYZW).
No qualification tool, retained-scene code, or qualification fixtures imported.
"""
from copy import deepcopy
from types import SimpleNamespace
import sys

import numpy as np
import pytest

from datafarm.adapters.render.isaac import online_capture as capture
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.store import ArtifactStore
from datafarm.render import plan


# All components differ and are nonzero; neither identity nor a symmetric rotation
# can mask a scalar-first/scalar-last mix-up. Matrix below is independently fixed.
Q_XYZW = np.array([1., 2., 3., 4.]) / np.sqrt(30.)
ROTATION = np.array([[2., -10., 11.], [14., 5., 2.], [-5., 10., 10.]]) / 15.


def fixture(tmp_path):
    ref = {"kind": "ir.scene-graph", "sha256": "a" * 64, "media_type": "application/json"}
    k = {"width": 4, "height": 4, "fx": 3., "fy": 3., "cx": 2., "cy": 2.}
    graph = {"nodes": [{"node_id": "object.a", "semantic_tag": "task_object"}], "frames": [], "cameras": [{
        "camera_id": "camera.top", "kind": "physical", "fps": 30,
        "intrinsics": k, "mount": "object.a", "link": None,
        "offset": {"position_m": [.1, -.2, .7], "quaternion_xyzw": Q_XYZW.tolist()},
        "optical_frame": {"convention": "opencv"}}]}
    spec = {"schema": "datafarm.render-spec/1", "engine": "newton_warp",
        "episode": ref, "scene_graph": ref,
        "views": [{"view_id": "top", "kind": "physical", "camera_id": "camera.top", "fps": 30}],
        "materials": [], "lights": [], "variants": [{"variant_id": "top.raw", "view": "top",
            "material_set": [], "light_set": []}],
        "output": {"format": "mp4", "codec": "h264", "crf": 18, "pixel_format": "yuv420p"}}
    state = {"control_step": 1, "time_s": 1 / 120, "entities": {"object.a": {
        "availability": "available", "position_m": [1., 2., 3.],
        "quaternion_xyzw": [0., 0., 0., 1.]}}}
    target = np.eye(4)
    target[:3, :3] = ROTATION
    target[:3, 3] = [1.1, 1.8, 3.7]
    data = SimpleNamespace(
        intrinsic_matrices=np.array([[[3., 0., 2.], [0., 3., 2.], [0., 0., 1.]]]),
        pos_w=np.array([target[:3, 3]]), quat_w_ros=np.array([Q_XYZW]),
        output={"rgb": np.full((1, 4, 4, 3), 173, dtype=np.uint8)}, info={})
    camera = SimpleNamespace(is_initialized=True, data=data, update=lambda *a, **kw: None)
    online = capture.IsaacOnlineCapture(store=ArtifactStore(tmp_path / "store"),
        sim=SimpleNamespace(device="cpu", render=lambda: None), graph=graph,
        scene_ref=ref, spec=spec, cameras={"top": camera}, output=tmp_path / "media")
    return online, camera, spec["views"][0], state, target


def test_on_state_writes_non_symmetric_xyzw_to_lab3(tmp_path, monkeypatch):
    online, camera, view, state, target = fixture(tmp_path)
    state["control_step"], state["time_s"] = 0, 0.
    calls = []
    def set_world_poses(position, orientation, *, convention):
        calls.append((position.copy(), orientation.copy(), convention))
        # Independent API-boundary assertion, NOT setter/readback echo.
        np.testing.assert_allclose(orientation, [Q_XYZW], rtol=0, atol=1e-6)
    camera.set_world_poses = set_world_poses
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(
        tensor=lambda values, *, device: np.asarray(values, dtype=np.float32)))
    monkeypatch.setattr(online, "_capture", lambda *a: None)
    before = deepcopy(state)
    online.on_state(state)
    assert len(calls) == 1 and calls[0][2] == "ros"
    assert calls[0][1].shape == (1, 4)
    np.testing.assert_allclose(calls[0][0], [target[:3, 3]], rtol=0, atol=1e-6)
    assert state == before


@pytest.mark.parametrize("sign", [1., -1.])
@pytest.mark.parametrize("proxy", [False, True])
def test_capture_reads_xyzw_independently_and_keeps_extrinsics(tmp_path, sign, proxy):
    online, camera, view, state, target = fixture(tmp_path)
    camera.data.quat_w_ros = np.array([sign * Q_XYZW], dtype=np.float32)
    if proxy:
        camera.data.quat_w_ros = SimpleNamespace(torch=camera.data.quat_w_ros)
        camera.data.pos_w = SimpleNamespace(torch=camera.data.pos_w)
    # No set_world_poses call: readback is an independent fixture of the Lab3 API.
    with pytest.raises(ValueError, match="NATIVE_SEGMENTATION_UNAVAILABLE"):
        online._capture(view, state)
    row = online.frames["top"][0]
    np.testing.assert_allclose(plan.pose_matrix(row["T_world_camera"]), target, rtol=0, atol=2e-6)
    assert row["control_step"] == 1 and row["time_s"] == 1 / 120
    assert online.store.load_bytes(ArtifactRef.from_dict(row["rgb_ref"]))
    assert (online.output / "frame-0-1.json").exists()
    assert row["native_mapping"]["reliable"] is False
    assert row["native_mapping"]["reason_codes"] == ["NATIVE_SEGMENTATION_UNAVAILABLE"]


@pytest.mark.parametrize("corruption", ["wxyz", "rotation", "position", "intrinsics"])
def test_capture_strictly_rejects_wrong_readback(tmp_path, corruption):
    online, camera, view, state, _ = fixture(tmp_path)
    message = "camera pose readback differs from measured mount"
    if corruption == "wxyz":
        camera.data.quat_w_ros = np.array([Q_XYZW[[3, 0, 1, 2]]])
    elif corruption == "rotation":
        camera.data.quat_w_ros = np.array([[0., 0., 0., 1.]])
    elif corruption == "position":
        camera.data.pos_w[0, 0] += .01
    else:
        camera.data.intrinsic_matrices[0, 0, 0] += .01
        message = "camera intrinsic readback differs from RenderSpec"
    with pytest.raises(ValueError, match=message):
        online._capture(view, state)
    assert online.frames["top"] == []
    assert online.bytes_written == 0
    assert not (online.output / "frame-0-1.json").exists()
