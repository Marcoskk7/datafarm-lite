"""CPU resource/protocol regressions, not real physics or RGB qualification."""
import json
from pathlib import Path

import numpy as np
import pytest

from datafarm.adapters.render.isaac import online_capture as isaac
from datafarm.render import native_online_capture as native
from datafarm.kernel.artifacts import ArtifactRef
from test_isaac_online_capture import fixture
from test_native_online_capture import fake_host, new_capture, stub_render, event, REF


def ids(camera):
    camera.data.output[isaac.SEGMENTATION] = np.ones((1, 4, 4, 1), dtype=np.uint32)
    camera.data.info[isaac.SEGMENTATION] = {"idToLabels": {"1": "/World/DataFarm/object_a"}}


def test_estimate_has_separate_terminal_artifact_and_peak_working_set():
    k = {"width": 640, "height": 480}
    plain = native.capture_estimate(k)
    multi = native.capture_estimate(k, segmentation=True)
    assert multi["segmentation_raw_bytes"] == 640 * 480 * 8
    assert plain["rgb_raw_bytes"] == multi["rgb_raw_bytes"] == 640 * 480 * 3
    assert multi["artifact_bytes"] > plain["artifact_bytes"]
    assert multi["working_set_bytes"] > multi["artifact_bytes"]


@pytest.mark.parametrize("resource", ["artifact", "working_set"])
def test_isaac_rejects_before_camera_update(tmp_path, resource):
    online, camera, view, state, _ = fixture(tmp_path)
    calls = []
    camera.update = lambda *a, **kw: calls.append(1)
    setattr(online, "max_" + resource + "_bytes", 1)
    with pytest.raises(ValueError, match="processing_stage=pre_readback.*observed_bytes=.*max_bytes=1"):
        online._capture(view, state)
    assert calls == [] and online.bytes_written == 0


def test_isaac_terminal_reserved_before_periodic_readback(tmp_path):
    online, camera, view, state, _ = fixture(tmp_path)
    estimate = native.capture_estimate({"width": 4, "height": 4}, segmentation=True)
    online.max_artifact_bytes = estimate["artifact_bytes"]
    calls = []
    camera.update = lambda *a, **kw: calls.append(1)
    with pytest.raises(ValueError, match="terminal_reserve_bytes"):
        online._capture(view, state)
    assert not calls


def test_isaac_partial_preserves_rgb_when_segmentation_publish_fails(tmp_path, monkeypatch):
    online, camera, view, state, _ = fixture(tmp_path)
    ids(camera)
    original = online.store.put_file
    def fail_ids(kind, path, *, media_type):
        if kind == "render.instance-labels":
            raise ValueError("injected ID publish failure")
        return original(kind, path, media_type=media_type)
    monkeypatch.setattr(online.store, "put_file", fail_ids)
    with pytest.raises(ValueError, match="injected ID"):
        online._capture(view, state)
    receipt = json.loads((online.output / "partial-receipt.json").read_text())
    row = receipt["frames"]["top"][0]
    assert receipt["status"] == row["status"] == "partial"
    assert "segmentation" in receipt["missing_modalities"][0]["modalities"]
    assert online.store.load_bytes(ArtifactRef.from_dict(row["rgb_ref"]))
    assert not list(online.output.glob(".capture-*"))


def test_isaac_file_encoding_roundtrip_no_bytes_image_publisher(tmp_path, monkeypatch):
    online, camera, view, state, _ = fixture(tmp_path)
    ids(camera)
    original = online.store.put_bytes
    def only_metadata(kind, blob, *, media_type):
        assert kind == "render.native-segmentation-info"
        return original(kind, blob, media_type=media_type)
    monkeypatch.setattr(online.store, "put_bytes", only_metadata)
    online._capture(view, state)
    row = online.frames["top"][0]
    from PIL import Image
    from io import BytesIO
    rgb = np.array(Image.open(BytesIO(online.store.load_bytes(ArtifactRef.from_dict(row["rgb_ref"])))))
    np.testing.assert_array_equal(rgb, camera.data.output["rgb"][0])
    labels = np.load(BytesIO(online.store.load_bytes(ArtifactRef.from_dict(row["segmentation"]["ref"]))), allow_pickle=False)
    np.testing.assert_array_equal(labels, camera.data.output[isaac.SEGMENTATION][0, ..., 0])
    assert row["status"] == "complete" and online.resource_samples
    assert not list(online.output.glob(".capture-*"))


def test_isaac_terminal_always_fresh_without_overwriting_periodic(tmp_path):
    online, camera, view, state, _ = fixture(tmp_path)
    ids(camera)
    online._capture(view, state)
    initial = online.frames["top"][0]["rgb_ref"]
    camera.data.output["rgb"][:] = 42
    online._terminal = True
    online._capture(view, state)
    assert online.frames["top"][0]["rgb_ref"] == initial
    assert online.terminal_frames["top"]["rgb_ref"] != initial
    assert (online.output / "frame-0-1.json").exists()
    assert (online.output / "frame-0-1-terminal.json").exists()


@pytest.mark.parametrize("resource", ["artifact", "working_set"])
def test_native_rejects_before_render_and_records_terminal_failure(tmp_path, monkeypatch, resource):
    host = fake_host()
    calls = stub_render(monkeypatch)
    c = new_capture(host, tmp_path, **{"max_" + resource + "_bytes": 1})
    c.on_state(host.snapshot(0, host.dt_s), {})
    e = event(host)
    c.on_terminal(e, host.snapshot(0, host.dt_s))
    c.bind_episode(REF, e)
    result = c.close()
    assert calls == [] and result["completion_status"] == "failed"
    assert len(result["missing_frames"]) == 4
    assert all("observed_bytes=" in f["reason"] for f in result["missing_frames"])


def test_native_partial_keeps_prior_camera_image(tmp_path, monkeypatch):
    host = fake_host()
    stub_render(monkeypatch, fail="camera.wrist")
    c = new_capture(host, tmp_path)
    c.on_state(host.snapshot(0, host.dt_s), {})
    e = event(host)
    c.on_terminal(e, host.snapshot(0, host.dt_s))
    c.bind_episode(REF, e)
    result = c.close()
    assert result["status"] == "failed" and result["completion_status"] == "partial"
    assert Path(result["frames"][0]["image"]["path"]).is_file()
    assert len(result["missing_frames"]) == 2
    assert result["resources"]["artifact_bytes"] > 0


def test_native_old_budget_rejected_not_adapted(tmp_path):
    with pytest.raises(ValueError, match="unsupported"):
        new_capture(fake_host(), tmp_path, max_bytes=1234)

def test_isaac_finish_does_not_read_complete_video_into_bytes(tmp_path, monkeypatch):
    from types import SimpleNamespace
    online, camera, view, state, _ = fixture(tmp_path)
    ids(camera)
    state["control_step"], state["time_s"] = 0, 0.
    path = online.output / "video.mp4"
    path.write_bytes(b"cpu-video-fixture-not-real-render")
    stdin = SimpleNamespace(close=lambda: None)
    process = SimpleNamespace(stdin=stdin, wait=lambda **kw: 0)
    online.encoders["top"] = SimpleNamespace(path=path, process=process, write=lambda rgb: None)
    online._capture(view, state)
    online.last_step = 0
    online.last_state = {"control_step": 0, "time_s": 0., "state_sha256": isaac.sha256_json(state)}
    camera.set_world_poses = lambda *a, **kw: None
    import sys
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(
        tensor=lambda value, **kw: np.array(value)))
    original = online.store.put_file
    kinds = []
    def publish(kind, path, *, media_type):
        kinds.append(kind)
        return original(kind, path, media_type=media_type)
    monkeypatch.setattr(online.store, "put_file", publish)
    read_bytes = Path.read_bytes
    def reject_video_buffer(self):
        if self.suffix == ".mp4":
            raise AssertionError("complete video must not be buffered")
        return read_bytes(self)
    monkeypatch.setattr(Path, "read_bytes", reject_video_buffer)
    episode_ref = {"kind": "ir.episode", "sha256": "e" * 64, "media_type": "application/json"}
    periodic_rgb = online.frames["top"][0]["rgb_ref"]
    camera.data.output["rgb"][:] = 42
    result = online.finish(episode_ref=episode_ref, episode={
        "setup": {"scene_ref": online.scene_ref, "task_id": "task.fixture"},
        "termination": {"trace_complete": True}, "state_trace": [state]}, engine={"newton": "cpu-fixture", "isaac_lab": "cpu-fixture"})
    assert result["capture_ref"] and "render.video" in kinds
    document = online.store.load(ArtifactRef.from_dict(result["capture_ref"]))
    cam = document["cameras"][0]
    assert len(cam["frames"]) == 1 and cam["frames"][0]["rgb_ref"] == periodic_rgb
    assert cam["terminal_frame"]["rgb_ref"] != periodic_rgb
    assert cam["terminal_frame"]["segmentation"]["mapping_ref"] != cam["frames"][0]["segmentation"]["mapping_ref"]
    manifest = online.store.load(ArtifactRef.from_dict(result["render_manifest"]))
    assert manifest["streams"][0]["rgb_frames"] == [periodic_rgb]
    assert len(online.frames["top"]) == 1 and len(online.terminal_frames) == 1
    assert (online.output / "frame-0-0-terminal.json").exists()


def test_isaac_frame_cap_reserves_independent_terminal_before_readback(tmp_path):
    online, camera, view, state, _ = fixture(tmp_path)
    online.max_frames = 1
    calls = []
    camera.update = lambda *a, **kw: calls.append(1)
    with pytest.raises(ValueError, match="observed_frames=2 max_frames=1"):
        online._capture(view, state)
    assert calls == []


def test_isaac_finish_failed_modality_retains_partial_receipt(tmp_path):
    online, camera, view, state, _ = fixture(tmp_path)
    with pytest.raises(ValueError, match="NATIVE_SEGMENTATION_UNAVAILABLE"):
        online._capture(view, state)
    with pytest.raises(ValueError, match="incomplete modality"):
        online.finish(episode_ref=REF, episode={"setup": {"scene_ref": online.scene_ref},
            "termination": {"trace_complete": True}, "state_trace": [state]}, engine={})
    receipt = json.loads((online.output / "partial-receipt.json").read_text())
    assert receipt["stage"] == "finish" and receipt["not_admissible"]
    assert receipt["frames"]["top"][0]["rgb_ref"]
    assert not (online.output / "capture-refs.json").exists()

def test_isaac_metadata_budget_failure_is_partial_not_invalid_segmentation(tmp_path):
    online, camera, view, state, _ = fixture(tmp_path)
    ids(camera)
    camera.data.info[isaac.SEGMENTATION]["padding"] = "x" * (isaac.MAX_METADATA_BYTES + 1)
    with pytest.raises(ValueError, match="CAPTURE_METADATA_BUDGET_EXHAUSTED"):
        online._capture(view, state)
    receipt = json.loads((online.output / "partial-receipt.json").read_text())
    assert receipt["frames"]["top"][0]["rgb_ref"]
    assert "CAPTURE_METADATA" in receipt["reason"]
    assert "segmentation" in receipt["missing_modalities"][0]["modalities"]
    assert not list(online.output.glob(".capture-*"))


def test_isaac_preflight_includes_metadata_and_final_video(tmp_path):
    online, camera, view, state, _ = fixture(tmp_path)
    raw = native.capture_estimate({"width": 4, "height": 4}, segmentation=True)
    full = online._estimate(view, terminal=False)
    terminal = online._estimate(view, terminal=True)
    assert terminal["artifact_bytes"] == raw["artifact_bytes"] + 2 * isaac.MAX_METADATA_BYTES
    assert full["artifact_bytes"] == terminal["artifact_bytes"] + 48 + isaac.VIDEO_FRAME_OVERHEAD_BYTES + isaac.VIDEO_CONTAINER_RESERVE_BYTES
    online.max_artifact_bytes = raw["artifact_bytes"] + online.terminal_reserve_bytes
    calls = []
    camera.update = lambda *a, **kw: calls.append(1)
    with pytest.raises(ValueError, match="pre_readback"):
        online._capture(view, state)
    assert calls == []
    receipt = online._partial(ValueError("preflight"), stage="test")
    assert receipt["missing_modalities"][0]["modalities"] == ["rgb", "segmentation", "native_info"]


def test_isaac_failed_finish_lists_requested_unwritten_terminal_modalities(tmp_path):
    online, camera, view, state, _ = fixture(tmp_path)
    with pytest.raises(ValueError, match="NATIVE_SEGMENTATION_UNAVAILABLE"):
        online._capture(view, state)
    with pytest.raises(ValueError, match="incomplete modality"):
        online.finish(episode_ref=REF, episode={"setup": {"scene_ref": online.scene_ref},
            "termination": {"trace_complete": True}, "state_trace": [state]}, engine={})
    receipt = json.loads((online.output / "partial-receipt.json").read_text())
    terminal = [r for r in receipt["missing_modalities"] if r["event_kind"] == "terminal"]
    assert terminal == [{"view_id": "top", "control_step": 1, "event_kind": "terminal",
                         "modalities": ["rgb", "segmentation", "native_info"]}]

def test_video_final_size_checked_against_reserved_budget_preserves_partial(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import sys
    online, camera, view, state, _ = fixture(tmp_path)
    ids(camera)
    state["control_step"], state["time_s"] = 0, 0.
    path = online.output / "oversize.mp4"
    path.write_bytes(b"x")
    process = SimpleNamespace(stdin=SimpleNamespace(close=lambda: None), wait=lambda **kw: 0)
    online.encoders["top"] = SimpleNamespace(path=path, process=process, write=lambda rgb: None)
    online._capture(view, state)
    with path.open("wb") as stream:
        stream.truncate(online.video_reservations["top"] + 1)
    online.last_state = {"control_step": 0, "time_s": 0., "state_sha256": isaac.sha256_json(state)}
    camera.set_world_poses = lambda *a, **kw: None
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(tensor=lambda value, **kw: np.array(value)))
    with pytest.raises(ValueError, match="CAPTURE_VIDEO_BUDGET_EXHAUSTED.*observed_bytes=.*max_bytes="):
        online.finish(episode_ref=REF, episode={"setup": {"scene_ref": online.scene_ref},
            "termination": {"trace_complete": True}, "state_trace": [state]}, engine={})
    receipt = json.loads((online.output / "partial-receipt.json").read_text())
    assert receipt["terminal_frames"]["top"]["rgb_ref"]
    assert receipt["frames"]["top"][0]["rgb_ref"]
    assert receipt["missing_video_views"] == ["top"] and path.exists()
    assert not (online.output / "capture-refs.json").exists()


def test_terminal_recorder_then_seal_reuses_complete_same_state(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import sys
    online, camera, view, state, _ = fixture(tmp_path)
    ids(camera)
    online.max_frames = 2
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(tensor=lambda value, **kw: np.array(value)))
    camera.set_world_poses = lambda *a, **kw: None
    state["control_step"], state["time_s"] = 0, 0.
    online.on_state(state)
    online.on_state(state, terminal=True)
    terminal = dict(online.terminal_frames["top"])
    before = online.bytes_written
    camera.update = lambda *a, **kw: pytest.fail("terminal rendered twice")
    online.on_state(state, terminal=True)
    assert online.terminal_frames["top"] == terminal
    assert online.bytes_written == before
    online.terminal_frames["top"]["status"] = "partial"
    with pytest.raises(ValueError, match="incomplete or differs"):
        online.on_state(state, terminal=True)
