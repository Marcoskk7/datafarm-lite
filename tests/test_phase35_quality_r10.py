"""R10 source-bound CPU synthetic fixtures, not real Episode/physics/visual approval."""
from copy import deepcopy
import json
import os
import subprocess
import sys
from types import SimpleNamespace

import h5py
import numpy as np
import pytest

from datafarm.kernel.io import sha256_file
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.render import native_online_capture as capture
from test_hdf5_native_online import reseal_manifest, write
from test_phase35_quality_readback import READBACK, clipped_case
from test_observation_quality import fixture, evaluate


def continuous_case(tmp_path, monkeypatch, *, last=4, termination="completed"):
    original = capture.NativeOnlineCapture
    def continuous(host, request, **kwargs):
        request = deepcopy(request)
        request["every_n_steps"] = 1
        return original(host, request, **kwargs)
    monkeypatch.setattr(capture, "NativeOnlineCapture", continuous)
    return clipped_case(tmp_path, monkeypatch, last, termination)


@pytest.mark.parametrize("last", [0, 1, 4])
@pytest.mark.parametrize("termination", ["completed", "failed"])
def test_r10_continuous_external_wrist_independent_reader(tmp_path, monkeypatch, last, termination):
    case = continuous_case(tmp_path, monkeypatch, last=last, termination=termination)
    before = {p: sha256_file(p) for p in case.path.parent.rglob("*") if p.is_file()}
    receipt = write(case)
    source = tmp_path / "synthetic-source.json"
    source.write_text(json.dumps(case.episode))
    reader = subprocess.run([sys.executable, "-c", READBACK, str(case.output), str(source)],
                            capture_output=True, text=True, timeout=30)
    (tmp_path / "independent-reader.json").write_text(json.dumps({"rc": reader.returncode,
        "stdout": reader.stdout, "stderr": reader.stderr, "kind": "CPU_SYNTHETIC_NOT_NEW_TASK_CAPTURE"}))
    assert reader.returncode == 0, reader.stdout + reader.stderr
    assert json.loads(reader.stdout)["reader_pid"] != os.getpid()
    assert all(sha256_file(p) == digest for p, digest in before.items())
    assert receipt["dataset_admission"] == "unverified"
    with h5py.File(case.output, "r") as handle:
        assert set(handle["frames"]) == {"camera.head", "camera.wrist"}
        for cid in handle["frames"]:
            g = handle["frames"][cid]["online"]
            assert g["control_step"][...].tolist() == [*range(last+1), last]
            assert g["action_index"][...].tolist() == [-1, *range(last), last-1]
        ext = handle["frames/camera.head/online/T_world_camera_opencv"][...]
        wrist = handle["frames/camera.wrist/online/T_world_camera_opencv"][...]
        np.testing.assert_array_equal(ext, np.repeat(ext[:1], len(ext), axis=0))
        if last:
            assert wrist[0, 0, 3] != wrist[-1, 0, 3]
        assert handle["meta"].attrs["calibration_pixel_verification"] == "unverified"


@pytest.mark.parametrize("damage", ["camera_time", "action_index", "camera_extrinsic", "missing_terminal", "missing_periodic"])
def test_r10_negative_rejects_export_without_touching_source(tmp_path, monkeypatch, damage):
    case = continuous_case(tmp_path, monkeypatch)
    row = case.manifest["frames"][3]
    if damage == "camera_time":
        row["time_s"] += .1
    elif damage == "action_index":
        row["action_index"] += 1
    elif damage == "camera_extrinsic":
        row["T_world_camera_opencv"][0][3] += .1
    elif damage == "missing_terminal":
        case.manifest["frames"] = [r for r in case.manifest["frames"] if r["event_kind"] != "terminal"]
    else:
        case.manifest["frames"].pop(3)
    # Only this new synthetic manifest is damaged; original source Episode/PNGs are immutable.
    reseal_manifest(case)
    before = {p: sha256_file(p) for p in case.path.parent.rglob("*") if p.is_file()}
    episode_before = case.store.load_bytes(ArtifactRef.from_dict(case.epref))
    with pytest.raises(ValueError):
        write(case)
    assert not case.output.exists()
    assert all(sha256_file(p) == digest for p, digest in before.items())
    assert case.store.load_bytes(ArtifactRef.from_dict(case.epref)) == episode_before


@pytest.mark.parametrize("control,expected", [("visible", "pass"), ("both_occluded", "fail"),
    ("one_occluded", "pass"), ("shifted_clock", "fail"), ("truncated_terminal", "fail")])
def test_r10_two_view_public_quality_contract(tmp_path, control, expected):
    masks = [[False]*5, [False]*5] if control == "both_occluded" else (
        [[False]*5, [True]*5] if control == "one_occluded" else None)
    case = fixture(tmp_path, cameras=2, masks=masks, events=[{"kind": "grasp", "control_step": 2}])
    # Existing public group contract: a broken member invalidates the whole rig.
    for declared, actual in zip(case[2]["cameras"], case[3]["cameras"], strict=True):
        declared["sync_group"] = actual["sync_group"] = "rig.r10"
    if control == "shifted_clock":
        case[3]["cameras"][1]["frames"][2]["time_s"] += .1
    elif control == "truncated_terminal":
        # All required views lose tail evidence: either-view eligibility cannot mask truncation.
        for camera in case[3]["cameras"]:
            camera.pop("terminal_frame")
    result = evaluate(case)
    assert result["state_action_eligibility"]["status"] == "pass", result
    assert result["rgb_eligibility"]["status"] == expected, result
    assert len(result["per_camera_eligibility"]) == 2


def test_r10_current_native_callback_protocol_without_physics():
    """Current profile contract on a faithful CPU host stub; no mj_step/model."""
    from datafarm.adapters.sim.mujoco_runtime import NativeScene
    order = []
    host = NativeScene.__new__(NativeScene)
    host.profile = SimpleNamespace(measured_speed_policy="report")
    host._check_model_motion = lambda: order.append("motion_readback")
    host.recorder = SimpleNamespace(ensure_capacity=lambda *a: order.append("capacity"),
        input=lambda *a: order.append("input"), measured=lambda *a: order.append("measured"))
    host.control_step = host.step_attempts = 0
    host.command_pending = True
    host.dt_s = .02
    host.drives = {}
    host.set_targets = lambda *a: order.append("targets")
    host.begin = lambda *a: {}
    host._advance = lambda: order.append("advance_stub")
    host.snapshot = lambda step, dt: {"control_step": step}
    host.observe = lambda: {}
    original = {"primitive": "fixture"}
    def callback(state, event):
        assert order[-1] == "measured"
        assert state["control_step"] == 1
        event["primitive"] = "copy_only"
        order.append("callback")
    host.on_state_call = callback
    host.step({}, original)
    assert order == ["capacity", "targets", "input", "advance_stub", "motion_readback", "measured", "callback"]
    assert original == {"primitive": "fixture"}
    assert host.control_step == host.step_attempts == 1
