"""CPU source fixtures and real HDF5 I/O; not physical/render qualification."""
from copy import deepcopy
from io import BytesIO
import json

import h5py
import numpy as np
from PIL import Image
import pytest

from datafarm.adapters.export.quality_hdf5 import write_training_sample
from datafarm.adapters.render.isaac.journal_recovery import recover_observation_capture
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import sha256_json
from datafarm.task.observation_quality import evaluate_observation_quality
from test_quality_hdf5 import sources
from test_isaac_journal_recovery import fixture as old_fixture, pin, load


def export_sources(tmp_path):
    store, er, rr, receipt = sources(tmp_path)
    capture = store.load(ArtifactRef.from_dict(receipt["capture_ref"]))
    for camera in capture["cameras"]:
        terminal = deepcopy(camera["frames"][-1])
        terminal.update(frame_index=len(camera["frames"]), event_kind="terminal",
                        episode_ref=er, scene_ref=capture["scene_ref"],
                        intrinsics_ref=camera["intrinsics_ref"],
                        T_world_camera={"position_m": [0., 0., 2.], "quaternion_xyzw": [0., 0., 0., 1.]})
        buf = BytesIO(); Image.new("RGB", (4, 4), (42, 43, 44)).save(buf, format="PNG")
        terminal["rgb_ref"] = store.put_bytes("render.rgb", buf.getvalue(), media_type="image/png").to_dict()
        mapping = store.load(ArtifactRef.from_dict(terminal["segmentation"]["mapping_ref"]))
        mapping["frame_index"] = terminal["frame_index"]
        terminal["segmentation"]["mapping_ref"] = store.put_json("capture.mapping", mapping).to_dict()
        camera["terminal_frame"] = terminal
    return store, er, receipt, capture


def republish(store, er, receipt, capture):
    cr = store.put_json("observation-capture", capture).to_dict()
    result = evaluate_observation_quality(store, er, receipt["quality_spec_ref"], cr)
    return store.put_json("observation-quality-receipt", result).to_dict()


def test_periodic_and_coincident_terminal_are_distinct_hdf5_pixels(tmp_path):
    store, er, receipt, capture = export_sources(tmp_path)
    rr = republish(store, er, receipt, capture)
    out = tmp_path / "sample.h5"
    write_training_sample(store, er, rr, out)
    with h5py.File(out, "r") as h:
        group = h["frames/camera.0/raw"]
        assert group["rgb"].shape == (5, 4, 4, 3)
        np.testing.assert_array_equal(group["rgb"][-1, 0, 0], [120, 60, 20])
        np.testing.assert_array_equal(group["terminal/rgb"][0, 0], [42, 43, 44])
        assert group["terminal/control_step"][()] == 4
        assert group["terminal/time_s"][()] == .4
        np.testing.assert_array_equal(group["terminal/T_world_camera"][:], [0, 0, 2, 0, 0, 0, 1])
        assert group["observation_intervals/end_step"][-1] == 4
        assert group["observation_intervals/start_step"][-1] == 3
        assert group["observation_intervals/end_kind"][-1] == b"terminal"
        assert group["action_interval_steps"][:].tolist() == [[0, 1], [1, 2], [2, 3], [3, 4]]


@pytest.mark.parametrize("bad", ["missing", "time", "state", "pose", "mapping", "pixels"])
def test_terminal_corruption_rejected_before_export(tmp_path, bad):
    store, er, receipt, capture = export_sources(tmp_path)
    row = capture["cameras"][0]["terminal_frame"]
    if bad == "missing": del capture["cameras"][0]["terminal_frame"]
    if bad == "time": row["time_s"] += .01
    if bad == "state": row["state_sha256"] = "a" * 64
    if bad == "pose": row["T_world_camera"]["quaternion_xyzw"] = [0, 0, 0, 0]
    if bad == "mapping": row["segmentation"] = {}
    if bad == "pixels": row["rgb_ref"]["sha256"] = "a" * 64
    rr = republish(store, er, receipt, capture)
    with pytest.raises((ValueError, RuntimeError)):
        write_training_sample(store, er, rr, tmp_path / "bad.h5")
    assert not (tmp_path / "bad.h5").exists()


def recovery_sources(tmp_path, terminal):
    args = old_fixture(tmp_path, terminal=terminal)
    periodic = list(range(0, terminal + 1, 4))
    original = args["journal_dir"] / f"frame-0-{terminal}-terminal.json"
    row = json.loads(original.read_text())
    row.update(event_kind="terminal", frame_index=len(periodic))
    (args["journal_dir"] / f"frame-0-{terminal}-terminal.json").write_text(json.dumps(row))

    for path in args["journal_dir"].glob("frame-*.json"):
        if "-terminal" not in path.name:
            data = json.loads(path.read_text()); data["event_kind"] = "periodic"
            path.write_text(json.dumps(data))
    pin(args)
    return args


@pytest.mark.parametrize("terminal", [4, 5])
def test_recovery_preserves_both_events_and_offstride_tail(tmp_path, terminal):
    args = recovery_sources(tmp_path, terminal)
    before = {p.name: p.read_bytes() for p in args["journal_dir"].iterdir()}
    result = recover_observation_capture(**args)
    camera = load(args, result["capture_ref"])["cameras"][0]
    assert [f["control_step"] for f in camera["frames"]] == [0, 4]
    assert camera["terminal_frame"]["control_step"] == terminal
    assert camera["terminal_frame"]["frame_index"] == 2
    assert len(load(args, camera["extrinsics_ref"])["frames"]) == 2
    mapping = load(args, camera["terminal_frame"]["segmentation"]["mapping_ref"])
    assert mapping["control_step"] == terminal and mapping["frame_index"] == 2
    assert {p.name: p.read_bytes() for p in args["journal_dir"].iterdir()} == before


@pytest.mark.parametrize("bad", ["missing", "kind", "index", "time"])
def test_recovery_rejects_missing_or_false_terminal(tmp_path, bad):
    args = recovery_sources(tmp_path, 5)
    path = args["journal_dir"] / "frame-0-5-terminal.json"
    if bad == "missing": path.unlink()
    else:
        row = json.loads(path.read_text())
        if bad == "kind": row["event_kind"] = "periodic"
        if bad == "index": row["frame_index"] = 0
        if bad == "time": row["time_s"] += .1
        path.write_text(json.dumps(row))
    pin(args)
    with pytest.raises(ValueError): recover_observation_capture(**args)
    assert not args["output_dir"].exists()


def test_offstride_terminal_writes_final_action_interval_without_fake_periodic(tmp_path):
    from datafarm.adapters.export.quality_hdf5 import _write_terminal, _terminal_source
    store, er, receipt, capture = export_sources(tmp_path)
    camera = capture["cameras"][0]
    camera["frames"] = camera["frames"][:4]
    camera["terminal_frame"]["frame_index"] = 4
    mapping = store.load(ArtifactRef.from_dict(camera["terminal_frame"]["segmentation"]["mapping_ref"]))
    mapping["frame_index"] = 4
    camera["terminal_frame"]["segmentation"]["mapping_ref"] = store.put_json("capture.mapping", mapping).to_dict()
    episode = store.document(ArtifactRef.from_dict(er)).payload
    row = _terminal_source(store, camera, episode, er)
    calibration = store.load(ArtifactRef.from_dict(camera["intrinsics_ref"]))
    path = tmp_path / "tail.h5"
    with h5py.File(path, "w") as h:
        _write_terminal(h.create_group("camera"), store, row, calibration, camera["frames"], episode)
    with h5py.File(path, "r") as h:
        g = h["camera"]
        assert g["observation_intervals/start_step"][-1] == 3
        assert g["observation_intervals/end_step"][-1] == 4
        assert g["observation_intervals/end_kind"][-1] == b"terminal"
        assert g["terminal/control_step"][()] == 4
    assert [f["control_step"] for f in camera["frames"]] == [0, 1, 2, 3]


@pytest.mark.parametrize("fault", [None, "missing_terminal", "pixels", "time", "pose", "tail"])
def test_online_terminal_independent_audit(tmp_path, fault):
    from test_isaac_qualification_contract import runner
    store, er, receipt, capture = export_sources(tmp_path)
    rr = republish(store, er, receipt, capture)
    cr = store.load(ArtifactRef.from_dict(rr))["capture_ref"]
    path = tmp_path / "audit.h5"
    write_training_sample(store, er, rr, path)
    if fault:
        with h5py.File(path, "r+") as h:
            g = h["frames/camera.0/raw"]
            if fault == "missing_terminal": del g["terminal"]
            if fault == "pixels": g["terminal/rgb"][0, 0, 0] = 99
            if fault == "time": g["terminal/time_s"][()] = 99.
            if fault == "pose": g["terminal/T_world_camera"][0] = 99.
            if fault == "tail": del g["observation_intervals/end_step"]
    bound = dict(store=store, episode_ref=er, receipt_ref=rr, capture_ref=cr)
    if fault:
        with pytest.raises(ValueError): runner.readback(path, None, **bound)
    else:
        result = runner.readback(path, None, **bound)
        assert result["rgb_frames_compared_pixel_exact"] == 6
        assert result["streams"][0]["last_action_interval"] == [3, 4]
