"""CPU synthetic contract tests only: NOT Isaac/GPU/physical qualification."""
from copy import deepcopy
from functools import wraps
import inspect
import os
import subprocess
import xml.etree.ElementTree as ET
import importlib.util
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
import sys

import numpy as np
import pytest

from datafarm.adapters.render.isaac import online_capture as capture
from datafarm.expert.episode import EpisodeRecorder
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import sha256_json
from datafarm.kernel.store import ArtifactStore
from b_contract_fixtures import SETUP, state

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.util.spec_from_file_location("isaac_qualification_tool", ROOT / "tools/isaac_lab_qualification.py")
runner = importlib.util.module_from_spec(loader)
loader.loader.exec_module(runner)


def graph_spec():
    k = {"width": 4, "height": 4, "fx": 3., "fy": 3., "cx": 2., "cy": 2.}
    graph = {"nodes": [{"node_id": "robot", "semantic_tag": "robot"},
                       {"node_id": "object.a", "semantic_tag": "task_object"}], "frames": [],
             "cameras": [{"camera_id": "camera.overhead", "kind": "physical", "fps": 30,
                 "intrinsics": k, "mount": "object.a", "link": None,
                 "offset": {"position_m": [0., 0., 1.], "quaternion_xyzw": [0., 0., 0., 1.]},
                 "optical_frame": {"convention": "opencv"}}]}
    spec = {"schema": "datafarm.render-spec/1", "engine": "newton_warp",
            "episode": SETUP["task_ref"], "scene_graph": SETUP["scene_ref"],
            "views": [{"view_id": "top", "kind": "physical", "camera_id": "camera.overhead", "fps": 30}],
            "materials": [], "lights": [], "variants": [{"variant_id": "top.raw", "view": "top",
                "material_set": [], "light_set": []}], "output": {"format": "mp4", "codec": "h264", "crf": 18, "pixel_format": "yuv420p"}}
    return graph, spec


@pytest.mark.parametrize("shape", [(4, 5), (1, 4, 5), (4, 5, 1), (1, 4, 5, 1)])
def test_native_id_axes_preserve_integer_pixels(shape):
    raw = np.arange(20, dtype=np.int32).reshape(shape)
    actual = capture.native_labels(raw, 4, 5)
    assert actual.dtype == raw.dtype
    assert np.array_equal(actual, raw.reshape(4, 5))


@pytest.mark.parametrize("value", [np.zeros((1, 4, 5, 4), dtype=np.uint8),
                                   -np.ones((4, 5), dtype=np.int32), np.ones((4, 5), dtype=float)])
def test_reject_colorized_negative_float_segmentation(value):
    with pytest.raises(ValueError):
        capture.native_labels(value, 4, 5)


def test_invisible_entity_id_is_explicit_native_mapping_not_invented():
    paths = {"object.a": "/World/envs/env_0/ObjectA", "robot": "/World/envs/env_0/Robot"}
    info = {"idToLabels": {"0": "BACKGROUND", "9": paths["object.a"], "12": paths["robot"] + "/finger"}}
    labels = np.full((4, 4), 12, dtype=np.int32)
    entries, background, reasons = capture.native_mapping(info, paths, labels)
    assert entries == [{"object_id": 9, "entity_id": "object.a"}, {"object_id": 12, "entity_id": "robot"}]
    assert background == [0] and reasons == []
    assert not np.any(labels == 9)


@pytest.mark.parametrize("info", [None, {"idToLabels": {"0": "BACKGROUND"}},
    {"idToLabels": {"2": "/World/envs/env_0/ObjectAB"}},
    {"idToLabels": {"2": {"class": "object.a"}}}])
def test_absent_or_semantic_name_mapping_cannot_prove_invisibility(info):
    entries, _, reasons = capture.native_mapping(info, {"object.a": "/World/envs/env_0/ObjectA"},
                                                 np.zeros((4, 4), dtype=np.int32))
    assert reasons
    assert not entries


def test_unknown_visible_id_is_not_repaired_or_backgrounded():
    _, _, reasons = capture.native_mapping({"idToLabels": {"0": "BACKGROUND", "4": "/World/A"}},
                                          {"a": "/World/A"}, np.full((2, 2), 77, dtype=np.uint32))
    assert "VISIBLE_NATIVE_IDS_UNMAPPED" in reasons


def test_physical_mount_follows_measured_entity_not_scene_initial_pose():
    graph, spec = graph_spec()
    first = state(0)
    moved = state(1)
    moved["entities"]["object.a"]["position_m"] = [1., 2., 3.]
    pose0 = capture.measured_camera_world(spec["views"][0], graph, first)
    pose1 = capture.measured_camera_world(spec["views"][0], graph, moved)
    assert pose0[:3, 3].tolist() == [0., 0., 1.]
    assert pose1[:3, 3].tolist() == [1., 2., 4.]


def test_virtual_view_does_not_require_hardware_name():
    graph, spec = graph_spec()
    view = {"view_id": "arbitrary", "kind": "virtual", "pose": {
        "frame_id": "world", "position_m": [3., 2., 1.], "quaternion_xyzw": [0., 0., 0., 1.]}}
    assert capture.measured_camera_world(view, graph, state(0))[:3, 3].tolist() == [3., 2., 1.]


def test_baseline_only_spec_no_offline_replay_policy():
    graph, spec = graph_spec()
    capture.validate_capture_spec(spec, graph)
    spec["variants"].append(deepcopy(spec["variants"][0]))
    with pytest.raises(ValueError):
        capture.validate_capture_spec(spec, graph)


def test_modules_import_without_isaac_startup():
    assert not any(key.startswith("isaaclab") for key in sys.modules)
    source = (ROOT / "src/datafarm/adapters/render/isaac/online_capture.py").read_text(encoding="utf-8-sig")
    assert "write_joint_position_to_sim" not in source
    assert "write_root_pose_to_sim" not in source
    assert "Playback(" not in source
    assert "instance_segmentation_fast" not in source


class FakeEncoder:
    """Contract sink only, NEVER a real video or GPU evidence."""
    def __init__(self, *args, **kwargs):
        self.rows = []
        self.path = args[0]
        self.path.write_bytes(b"CPU_CONTRACT_FAKE_VIDEO_NOT_GPU")
        self.process = SimpleNamespace(stdin=SimpleNamespace(close=lambda: None), wait=lambda **kw: 0)
    def write(self, rgb):
        self.rows.append(rgb.copy())
    def close(self):
        return b"CPU_CONTRACT_FAKE_VIDEO_NOT_GPU"


class FakeCamera:
    def __init__(self):
        self.is_initialized = True
        self.data = SimpleNamespace(intrinsic_matrices=np.array([[[3., 0., 2.], [0., 3., 2.], [0., 0., 1.]]]),
            pos_w=np.array([[0., 0., 1.]]), quat_w_ros=np.array([[0., 0., 0., 1.]]),
            output={"rgb": np.full((1, 4, 4, 3), 173, dtype=np.uint8),
                    "instance_segmentation": np.full((1, 4, 4, 1), 9, dtype=np.int32)},
            info={"instance_segmentation": {"idToLabels": {"0": "BACKGROUND", "9": "/World/envs/env_0/ObjectA",
                                                                     "12": "/World/envs/env_0/Robot"}}})
    def update(self, *args, **kwargs):
        pass
    def set_world_poses(self, position, orientation, **kwargs):
        self.data.pos_w = position
        self.data.quat_w_ros = orientation


def test_sidecar_source_binding_raw_ids_and_terminal_off_stride(tmp_path, monkeypatch):
    from datafarm.adapters.render.isaac import video
    monkeypatch.setattr(video, "Encoder", FakeEncoder)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(tensor=lambda value, **kw: np.array(value)))
    graph, spec = graph_spec()
    store = ArtifactStore(tmp_path / "store")
    online = capture.IsaacOnlineCapture(store=store, sim=SimpleNamespace(device="cpu", render=lambda: None),
        graph=graph, scene_ref=SETUP["scene_ref"], spec=spec, cameras={"top": FakeCamera()}, output=tmp_path / "media")
    setup = deepcopy(SETUP)
    setup["control_dt_s"] = 1 / 120
    recorder = EpisodeRecorder(setup, max_steps=10, max_bytes=100000)
    states = []
    for i in range(6):
        s = state(i)
        s["time_s"] = i / 120
        states.append(s)
        if not i:
            recorder.initial(s)
        else:
            recorder.input({"joint": i * .01}, {"joint": i * .009}, {"phase": "CPU_FIXTURE"})
            recorder.measured(s)
        online.on_state(s)
    episode = recorder.finish("completed", "CPU_FIXTURE_ONLY")
    er = store.put_document(recorder.document(episode, created_at="2026-12-10T00:00:00Z")).to_dict()
    result = online.finish(episode_ref=er, episode=episode, engine={"newton": "CPU_FIXTURE", "isaac_lab": "CPU_FIXTURE"})
    sidecar = store.load(ArtifactRef.from_dict(result["capture_ref"]))
    rows = sidecar["cameras"][0]["frames"]
    assert [r["control_step"] for r in rows] == [0, 4]
    assert sidecar["cameras"][0]["terminal_frame"]["control_step"] == 5
    assert [r["frame_index"] for r in rows] == [0, 1]
    for r in rows:
        assert r["state_sha256"] == sha256_json(states[r["control_step"]])
        mapping = store.load(ArtifactRef.from_dict(r["segmentation"]["mapping_ref"]))
        assert mapping["episode_ref"] == er and mapping["reliable"] is True
        labels = np.load(BytesIO(store.load_bytes(ArtifactRef.from_dict(r["segmentation"]["ref"]))), allow_pickle=False)
        assert np.array_equal(labels, np.full((4, 4), 9, dtype=np.int32))
    manifest = store.load(ArtifactRef.from_dict(result["render_manifest"]))
    assert [r["control_step"] for r in manifest["frame_map"]] == [0, 4]
    assert manifest["state_playback"]["status"] == "unverified"
    periodic_ext = store.load(ArtifactRef.from_dict(manifest["streams"][0]["extrinsics"]))
    sidecar_ext = store.load(ArtifactRef.from_dict(sidecar["cameras"][0]["extrinsics_ref"]))
    assert [r["control_step"] for r in periodic_ext["frames"]] == [0, 4]
    assert [r["control_step"] for r in sidecar_ext["frames"]] == [0, 4]
    assert result["dataset_admission"] == "unverified"
    original = store.load(ArtifactRef.from_dict(result["capture_ref"]))
    for mode in ("missing_segmentation", "time_corruption"):
        negative = runner.derive_negative(store, result["capture_ref"], mode)
        assert negative != result["capture_ref"]
        assert store.load(ArtifactRef.from_dict(result["capture_ref"])) == original
        assert store.load(ArtifactRef.from_dict(er))["payload"] == episode


def test_execution_requires_server_ready_before_isaac_import(tmp_path):
    with pytest.raises(SystemExit):
        runner.main(["--execute", str(tmp_path / "never-read.json"), "--output", str(tmp_path / "output")])
    assert not (tmp_path / "output").exists()


def test_fake_readiness_flag_cannot_authorize_execution(tmp_path):
    path = tmp_path / "ready.json"
    path.write_text('{"ready":true,"status":"PASS","mode":"verify","checks":[]}', encoding="utf-8")
    with pytest.raises(ValueError):
        runner.readiness(path)

def test_unlabelled_native_pixels_have_explicit_unknown_owner_not_guessed():
    mapping, background, reasons = capture.native_mapping({"idToLabels": {
        "0": "BACKGROUND", "1": "UNLABELLED", "9": "/World/A"}}, {"a": "/World/A"},
        np.full((2, 2), 1, dtype=np.int32))
    assert {"object_id": 1, "entity_id": None} in mapping
    assert background == [0] and reasons == []


def test_capture_callback_clock_gaps_fail_before_render(tmp_path):
    graph, spec = graph_spec()
    sim = SimpleNamespace(device="cpu", render=lambda: pytest.fail("must not render a skipped source state"))
    online = capture.IsaacOnlineCapture(store=ArtifactStore(tmp_path / "store"), sim=sim, graph=graph,
        scene_ref=SETUP["scene_ref"], spec=spec, cameras={"top": FakeCamera()}, output=tmp_path / "media")
    with pytest.raises(ValueError, match="every measured control step"):
        skipped = state(2)
        skipped["time_s"] = 2 / 120
        online.on_state(skipped)
    assert online.frames == {"top": []}


def quality_readback_fixture(tmp_path, *, strides=(4,), sync_group=None, segment=None, state_only=False):
    """Real quality exporter over complete CPU sources; NOT simulator evidence."""
    from PIL import Image
    from test_quality_hdf5 import sources
    from datafarm.adapters.export.quality_hdf5 import write_training_sample
    from datafarm.task.observation_quality import evaluate_observation_quality
    values = [0, .1, .2, .3, .4, .5] if segment is None else [0, .1, .2, .2, .2, .2, .3, .4]
    def revise(spec):
        if segment is not None:
            spec["segment_policy"]["context_before_steps"]["value"] = 1
    store, er, rr, receipt = sources(tmp_path, cameras=len(strides), values=values, revise_spec=revise)
    original = store.load(ArtifactRef.from_dict(receipt["capture_ref"]))
    spec = store.load(ArtifactRef.from_dict(receipt["quality_spec_ref"]))
    for camera, declared, stride in zip(original["cameras"], spec["cameras"], strides, strict=True):
        declared["sample_stride_steps"] = stride
        if sync_group is not None:
            declared["sync_group"] = camera["sync_group"] = sync_group
        n = len(values) - 1
        steps = list(range(0, n + 1, stride))
        ext = store.load(ArtifactRef.from_dict(camera["extrinsics_ref"]))["frames"]
        frames, poses = [], []
        for index, step in enumerate(steps):
            frame, pose = deepcopy(camera["frames"][step]), deepcopy(ext[step])
            frame["frame_index"] = pose["frame_index"] = index
            pose["T_world_camera"]["position_m"] = [step / 100, 0, 1]
            # Distinct real PNG fixture bytes make source swaps meaningful.
            buf = BytesIO(); Image.new("RGB", (4, 4), (100 + step, 60, 20)).save(buf, format="PNG")
            frame["rgb_ref"] = store.put_bytes("capture.rgb", buf.getvalue(), media_type="image/png").to_dict()
            mapping = store.load(ArtifactRef.from_dict(frame["segmentation"]["mapping_ref"]))
            mapping["frame_index"] = index
            frame["segmentation"]["mapping_ref"] = store.put_json("capture.mapping", mapping).to_dict()
            frames.append(frame); poses.append(pose)
        terminal = camera["terminal_frame"]
        terminal["frame_index"] = len(frames)
        terminal["T_world_camera"]["position_m"] = [n / 100, 0, 1]
        buf = BytesIO(); Image.new("RGB", (4, 4), (100 + n, 60, 20)).save(buf, format="PNG")
        terminal["rgb_ref"] = store.put_bytes("capture.rgb", buf.getvalue(), media_type="image/png").to_dict()
        mapping = store.load(ArtifactRef.from_dict(terminal["segmentation"]["mapping_ref"]))
        mapping["frame_index"] = len(frames)
        terminal["segmentation"]["mapping_ref"] = store.put_json("capture.mapping", mapping).to_dict()
        camera["frames"] = frames
        camera["extrinsics_ref"] = store.put_json("camera.extrinsics", {"frames": poses}).to_dict()
    sr = store.put_json("task-quality-spec", spec).to_dict()
    cr = store.put_json("observation-capture", original).to_dict()
    receipt = evaluate_observation_quality(store, er, sr, cr)
    rr = store.put_json("observation-quality-receipt", receipt).to_dict()
    path = tmp_path / "quality-export.h5"
    modalities = ("state_action",) if state_only else ("state_action", "rgb")
    exported = write_training_sample(store, er, rr, path, segment=segment, modalities=modalities)
    episode = store.document(ArtifactRef.from_dict(er)).payload
    kwargs = dict(store=store, episode_ref=er, receipt_ref=rr, capture_ref=cr, segment=segment, modalities=modalities)
    return path, episode, kwargs, exported


def test_quality_readback_complete_export_terminal_offstride(tmp_path):
    path, episode, kwargs, exported = quality_readback_fixture(tmp_path)
    result = runner.readback(path, episode, **kwargs)
    assert result["status"] == "READ_BACK" and result["rgb_frames_compared_pixel_exact"] == 3
    assert result["streams"][0]["last_step"] == 4
    assert result["streams"][0]["last_action_interval"] == [4, 5]
    assert result["source_context_interval"] == exported["source_context_interval"] == [0, 5]


@pytest.mark.parametrize("strides,sync", [((2, 4), None), ((4, 4), "paired")])
def test_quality_readback_independent_clocks_and_explicit_sync(tmp_path, strides, sync):
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path, strides=strides, sync_group=sync)
    result = runner.readback(path, episode, **kwargs)
    assert [s["frames"] for s in result["streams"]] == ([3, 2] if strides == (2, 4) else [2, 2])
    assert len(result["camera_ids"]) == 2
    import h5py, json
    with h5py.File(path, "r") as h:
        assert json.loads(h["meta"].attrs["camera_sync_groups"]) == {
            "camera.0": sync or "", "camera.1": sync or ""}
        assert all(h[f"frames/{cid}/raw"].attrs["sync_group"] == (sync or "") for cid in result["camera_ids"])


def test_quality_readback_two_endpoint_frames_and_full_segment(tmp_path):
    from datafarm.adapters.export.quality_hdf5 import write_training_sample
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path, strides=(10,))
    result = runner.readback(path, episode, **kwargs)
    assert result["streams"][0]["frames"] == 1
    assert result["streams"][0]["last_action_interval"] == [0, 5]
    # Full-segment admission must actually exist in the independent receipt.
    _, episode, kwargs, _ = quality_readback_fixture(tmp_path / "full", strides=(1,))
    full = tmp_path / "full-segment.h5"
    write_training_sample(kwargs["store"], kwargs["episode_ref"], kwargs["receipt_ref"], full, segment=(0, 5))
    result = runner.readback(full, episode, **{**kwargs, "segment": (0, 5)})
    assert result["source_action_interval"] == result["source_context_interval"] == [0, 5]
    assert result["rgb_frames_compared_pixel_exact"] == 7


def test_quality_readback_rejects_mismatched_explicit_sync_source(tmp_path):
    # Group violation must fail upstream, before publishing any training sample.
    with pytest.raises(ValueError, match="(?:RGB not admitted|selected-set RGB|camera not independently admitted)"):
        quality_readback_fixture(tmp_path, strides=(2, 4), sync_group="paired")
    assert not (tmp_path / "quality-export.h5").exists()


def test_quality_readback_explicit_subset_and_missing_camera(tmp_path):
    import h5py
    from datafarm.adapters.export.quality_hdf5 import write_training_sample
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path, strides=(2, 4))
    subset = tmp_path / "subset.h5"
    write_training_sample(kwargs["store"], kwargs["episode_ref"], kwargs["receipt_ref"], subset, camera_ids=["camera.1"])
    result = runner.readback(subset, episode, **kwargs, camera_ids=["camera.1"])
    assert result["camera_ids"] == ["camera.1"] and result["rgb_frames_compared_pixel_exact"] == 3
    with pytest.raises(ValueError, match="(?:dataset|group) coverage"):
        runner.readback(subset, episode, **kwargs)
    with h5py.File(path, "r+") as h:
        del h["frames/camera.1"]
    with pytest.raises(ValueError, match="(?:dataset|group) coverage"):
        runner.readback(path, episode, **kwargs)


def test_quality_readback_nonzero_segment_context_and_state_only(tmp_path):
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path, strides=(1,), segment=(5, 7))
    result = runner.readback(path, episode, **kwargs)
    assert result["source_action_interval"] == [5, 7] and result["source_context_interval"] == [4, 7]
    assert result["streams"][0]["first_step"] == 4 and result["streams"][0]["last_action_interval"] == [6, 7]
    with pytest.raises(ValueError, match="State-Action not admitted"):
        runner.readback(path, episode, **{**kwargs, "segment": None})
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path / "states", state_only=True)
    assert runner.readback(path, episode, **kwargs)["rgb_frames_compared_pixel_exact"] == 0
    with pytest.raises(ValueError, match="(?:dataset|group) coverage"):
        runner.readback(path, episode, **{**kwargs, "modalities": ("state_action", "rgb")})


@pytest.mark.parametrize("tamper", ["terminal", "tail_missing", "tail_deleted", "tail_changed", "extrinsics",
    "frame_index", "control_step", "time_s", "state_sha256", "source_ref", "pixels", "context",
    "episode_ref", "quality_ref", "intrinsics", "training_mask", "offline_schema",
    "first_frame", "middle_frame", "selected_cameras", "extrinsics_ref", "action_tail", "action_command"])
def test_quality_readback_rejects_actual_export_tampering(tmp_path, tamper):
    import h5py
    import json
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path)
    with h5py.File(path, "r+") as h:
        group = h["frames/camera.0/raw"]
        if tamper == "terminal":
            del group["terminal"]
        elif tamper in ("first_frame", "middle_frame"):
            index = {"first_frame": 0, "middle_frame": 1}[tamper]
            for key in list(group):
                if not isinstance(group[key], h5py.Dataset):
                    continue
                rows = group[key][:]
                del group[key]
                # Remove observations and associated intervals; never alter sources.
                group.create_dataset(key, data=np.delete(rows, min(index, len(rows) - 1), axis=0))
        elif tamper in ("tail_missing", "tail_deleted"):
            rows = group["action_interval_steps"][:]
            del group["action_interval_steps"]
            if tamper == "tail_missing":
                group.create_dataset("action_interval_steps", data=rows[:-1])
        elif tamper == "tail_changed":
            group["action_interval_steps"][-1] = [4, 4]
        elif tamper == "extrinsics":
            group["T_world_camera"][-1, 0] = 99
        elif tamper in ("frame_index", "control_step", "time_s"):
            group[tamper][-1] = 99
        elif tamper == "state_sha256":
            group[tamper][-1] = "0" * 64
        elif tamper == "source_ref":
            group["rgb_frame_refs"][-1] = group["rgb_frame_refs"][0]
            group["rgb"][-1] = group["rgb"][0]  # internally consistent, wrong external source
        elif tamper == "pixels":
            group["rgb"][-1, 0, 0, 0] = 0
        elif tamper == "context":
            h["meta"].attrs["source_context_interval"] = "[0, 4]"
        elif tamper in ("episode_ref", "quality_ref"):
            key = "episode_ref" if tamper == "episode_ref" else "quality_receipt_ref"
            h["meta"].attrs[key] = json.dumps({**kwargs["episode_ref"], "sha256": "0" * 64})
        elif tamper == "intrinsics":
            k = json.loads(group.attrs["intrinsics"]); k["fx"] = 100
            group.attrs["intrinsics"] = json.dumps(k)
        elif tamper == "training_mask":
            h["action/training_mask"][-1] = False
        elif tamper == "selected_cameras":
            selection = json.loads(h["meta"].attrs["selected_camera_quality"])
            selection["camera_ids"] = []
            h["meta"].attrs["selected_camera_quality"] = json.dumps(selection)
        elif tamper == "extrinsics_ref":
            group.attrs["extrinsics_ref"] = json.dumps(kwargs["capture_ref"])
        elif tamper == "action_tail":
            h["action/interval_steps"][-1] = [4, 4]
        elif tamper == "action_command":
            h["action/command"][-1] = '{"forged":true}'
        else:
            h["meta"].attrs["export_schema"] = "datafarm.episode-hdf5/2"
    with pytest.raises(ValueError, match="HDF5"):
        runner.readback(path, episode, **kwargs)


def test_quality_readback_external_sources_cannot_be_replaced_by_file_claims(tmp_path):
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path)
    altered = deepcopy(episode); altered["state_trace"][-1]["robot"]["q"][0] += .01
    with pytest.raises(ValueError, match="external Episode"):
        runner.readback(path, altered, **kwargs)
    with pytest.raises(ValueError, match="external capture"):
        runner.readback(path, episode, **{**kwargs, "capture_ref": kwargs["episode_ref"]})


def test_quality_readback_complementary_selection_matches_exporter(tmp_path):
    from test_quality_hdf5 import sources
    from datafarm.adapters.export.quality_hdf5 import write_training_sample
    store, er, rr, receipt = sources(tmp_path, cameras=2,
        masks=[[True, False, True, False, True], [False, True, False, True, False]])
    path = tmp_path / "complementary.h5"
    write_training_sample(store, er, rr, path)
    episode = store.document(ArtifactRef.from_dict(er)).payload
    kwargs = dict(store=store, episode_ref=er, receipt_ref=rr, capture_ref=receipt["capture_ref"])
    assert set(runner.readback(path, episode, **kwargs)["camera_ids"]) == {"camera.0", "camera.1"}
    with pytest.raises(ValueError, match="selected-set RGB"):
        runner.readback(path, episode, **kwargs, camera_ids=["camera.0"])


def test_quality_readback_state_only_does_not_require_rgb_admission(tmp_path):
    from test_quality_hdf5 import sources
    from datafarm.adapters.export.quality_hdf5 import write_training_sample
    store, er, rr, receipt = sources(tmp_path, masks=[[False] * 5])
    assert receipt["rgb_eligibility"]["status"] == "fail"
    path = tmp_path / "states.h5"
    write_training_sample(store, er, rr, path, modalities=("state_action",))
    result = runner.readback(path, store.document(ArtifactRef.from_dict(er)).payload,
        store=store, episode_ref=er, receipt_ref=rr, capture_ref=receipt["capture_ref"], modalities=("state_action",))
    assert result["camera_ids"] == [] and result["rgb_frames_compared_pixel_exact"] == 0


@pytest.mark.parametrize("dataset", ["state/control_step", "action/interval_steps", "action/training_mask",
    "frames/camera.0/raw/frame_index", "frames/camera.0/raw/control_step",
    "frames/camera.0/raw/action_interval_steps", "frames/camera.0/raw/T_world_camera"])
@pytest.mark.parametrize("corruption", ["float_cast", "reshape"])
def test_quality_readback_rejects_dataset_dtype_and_shape(tmp_path, dataset, corruption):
    import h5py
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path)
    with h5py.File(path, "r+") as h:
        rows = h[dataset][:]
        del h[dataset]
        if corruption == "float_cast":
            # Exact values do not license an integer/bool -> float conversion.
            # Native float64 poses must not be silently downcast either.
            dtype = np.float32 if dataset.endswith("T_world_camera") else np.float64
            rows = rows.astype(dtype)
        else:
            rows = rows.reshape(rows.shape + (1,))
        h.create_dataset(dataset, data=rows)
    with pytest.raises(ValueError, match="shape/dtype mismatch"):
        runner.readback(path, episode, **kwargs)


@pytest.mark.parametrize("corruption", ["missing", "offline"])
def test_quality_readback_schema_check_independent_of_episode_arrays_attrs(tmp_path, monkeypatch, corruption):
    import h5py
    from datafarm.adapters.export import hdf5_episode
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path)
    original = hdf5_episode.episode_arrays
    def no_schema(payload):
        arrays = original(payload)
        arrays["attrs"].pop("export_schema")
        return arrays
    monkeypatch.setattr(hdf5_episode, "episode_arrays", no_schema)
    with h5py.File(path, "r+") as h:
        if corruption == "missing":
            del h["meta"].attrs["export_schema"]
        else:
            h["meta"].attrs["export_schema"] = "datafarm.episode-hdf5/2"
    with pytest.raises(ValueError, match="export_schema"):
        runner.readback(path, episode, **kwargs)


def test_quality_readback_rejects_duplicate_source_extrinsic_before_pose_lookup(tmp_path):
    from datafarm.adapters.export.quality_hdf5 import verified_receipt
    from datafarm.task.observation_quality import evaluate_observation_quality
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path)
    store = kwargs["store"]
    receipt = store.load(ArtifactRef.from_dict(kwargs["receipt_ref"]))
    source_capture = store.load(ArtifactRef.from_dict(kwargs["capture_ref"]))
    camera = source_capture["cameras"][0]
    ext = store.load(ArtifactRef.from_dict(camera["extrinsics_ref"]))
    ext["frames"][-1] = deepcopy(ext["frames"][-2])
    camera["extrinsics_ref"] = store.put_json("camera.extrinsics", ext).to_dict()
    changed_capture = store.put_json("observation-capture", source_capture).to_dict()
    # A re-hashed old PASS receipt still fails deterministic re-evaluation.
    forged = deepcopy(receipt)
    forged["capture_ref"] = changed_capture
    forged["capture_sha256"] = changed_capture["sha256"]
    forged.pop("receipt_sha256")
    forged["receipt_sha256"] = sha256_json(forged)
    forged_ref = store.put_json("observation-quality-receipt", forged).to_dict()
    with pytest.raises(ValueError, match="re-evaluation mismatch"):
        verified_receipt(store, forged_ref, kwargs["episode_ref"])
    # An honestly re-evaluated receipt is intact but alignment failed: no RGB pass.
    rejected = evaluate_observation_quality(store, kwargs["episode_ref"], receipt["quality_spec_ref"], changed_capture)
    assert rejected["camera_statistics"][0]["alignment"]["status"] == "fail"
    rejected_ref = store.put_json("observation-quality-receipt", rejected).to_dict()
    verified_receipt(store, rejected_ref, kwargs["episode_ref"])
    with pytest.raises(ValueError, match="RGB not admitted"):
        runner.readback(path, episode, **{**kwargs, "receipt_ref": rejected_ref, "capture_ref": changed_capture})


def test_quality_readback_single_source_frame_rejected_before_interval_indexing(tmp_path):
    from datafarm.task.observation_quality import evaluate_observation_quality
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path)
    store = kwargs["store"]
    receipt = store.load(ArtifactRef.from_dict(kwargs["receipt_ref"]))
    source_capture = store.load(ArtifactRef.from_dict(kwargs["capture_ref"]))
    source_capture["cameras"][0]["frames"] = source_capture["cameras"][0]["frames"][:1]
    cr = store.put_json("observation-capture", source_capture).to_dict()
    rejected = evaluate_observation_quality(store, kwargs["episode_ref"], receipt["quality_spec_ref"], cr)
    assert rejected["camera_statistics"][0]["alignment"]["status"] == "fail"
    rr = store.put_json("observation-quality-receipt", rejected).to_dict()
    with pytest.raises(ValueError, match="RGB not admitted"):
        runner.readback(path, episode, **{**kwargs, "receipt_ref": rr, "capture_ref": cr})


@pytest.mark.parametrize("delta", [5e-10, 2e-9])
def test_quality_readback_capture_time_matches_quality_tolerance(tmp_path, delta):
    import h5py
    from datafarm.adapters.export.quality_hdf5 import write_training_sample
    from datafarm.task.observation_quality import evaluate_observation_quality
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path)
    store = kwargs["store"]
    receipt = store.load(ArtifactRef.from_dict(kwargs["receipt_ref"]))
    source_capture = store.load(ArtifactRef.from_dict(kwargs["capture_ref"]))
    for camera in source_capture["cameras"]:
        ext = store.load(ArtifactRef.from_dict(camera["extrinsics_ref"]))
        for frame, pose in zip(camera["frames"], ext["frames"], strict=True):
            frame["time_s"] += delta
            pose["time_s"] = frame["time_s"]
            mapping = store.load(ArtifactRef.from_dict(frame["segmentation"]["mapping_ref"]))
            mapping["time_s"] = frame["time_s"]
            frame["segmentation"]["mapping_ref"] = store.put_json("capture.mapping", mapping).to_dict()
        camera["extrinsics_ref"] = store.put_json("camera.extrinsics", ext).to_dict()
    cr = store.put_json("observation-capture", source_capture).to_dict()
    evaluated = evaluate_observation_quality(store, kwargs["episode_ref"], receipt["quality_spec_ref"], cr)
    rr = store.put_json("observation-quality-receipt", evaluated).to_dict()
    shifted = tmp_path / "shifted-time.h5"
    bound = {**kwargs, "receipt_ref": rr, "capture_ref": cr}
    if delta > 1e-9:
        assert evaluated["rgb_eligibility"]["status"] == "fail"
        with pytest.raises(ValueError, match="RGB not admitted"):
            write_training_sample(store, kwargs["episode_ref"], rr, shifted)
        with pytest.raises(ValueError, match="RGB not admitted"):
            runner.readback(path, episode, **bound)
        return
    assert evaluated["rgb_eligibility"]["status"] == "pass"
    write_training_sample(store, kwargs["episode_ref"], rr, shifted)
    assert runner.readback(shifted, episode, **bound)["status"] == "READ_BACK"
    # HDF5 -> capture stays EXACT: rounding accepted capture times to Episode is wrong.
    with h5py.File(shifted, "r+") as h:
        h["frames/camera.0/raw/time_s"][-1] = episode["state_trace"][-1]["time_s"]
    with pytest.raises(ValueError, match="source dataset mismatch.*time_s"):
        runner.readback(shifted, episode, **bound)


@pytest.mark.parametrize("entry", ["rgb_alias", "group_alias", "dangling_soft", "external", "cycle", "empty_group"])
def test_quality_readback_link_entries_cannot_hide_from_object_visit(tmp_path, entry):
    import h5py
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path)
    with h5py.File(path, "r+") as h:
        group = h["frames/camera.0/raw"]
        if entry == "rgb_alias":
            h["extra_rgb"] = group["rgb"]
        elif entry == "group_alias":
            h["extra_camera"] = group
        elif entry == "dangling_soft":
            h["extra_rgb"] = h5py.SoftLink("/does-not-exist")
        elif entry == "external":
            h["extra_rgb"] = h5py.ExternalLink("must-not-open.h5", "/rgb")
        elif entry == "cycle":
            group["cycle"] = h["/"]
        else:
            h.create_group("extra_empty_group")
    with pytest.raises(ValueError, match="HDF5.*(link|alias|group coverage)"):
        runner.readback(path, episode, **kwargs)


def test_quality_finish_pipeline_actual_review_export_and_bound_readback(tmp_path):
    # Real software subprocesses, no simulator/encoder fixture posing as a GPU run.
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path)
    store = kwargs["store"]
    receipt = store.load(ArtifactRef.from_dict(kwargs["receipt_ref"]))
    output = tmp_path / "pipeline"
    output.mkdir()
    report = {"capture": {"capture_ref": kwargs["capture_ref"], "episode_ref": kwargs["episode_ref"]}}
    runner.finish_pipeline(report, {"quality_spec_ref": receipt["quality_spec_ref"], "export": True}, store, output)
    assert report["export"]["status"] == "QUALITY_GATED_EXPORTED"
    actual = report["hdf5_readback"]
    assert actual["episode_ref"] == kwargs["episode_ref"] and actual["capture_ref"] == kwargs["capture_ref"]
    assert actual["quality_receipt_ref"] == report["quality_receipt"]["quality_receipt_ref"]
    assert actual["streams"][0]["last_action_interval"] == [4, 5]


def test_quality_export_tool_called_without_archival_replay_bypass(tmp_path, monkeypatch):
    from test_quality_hdf5 import sources
    store, er, rr, _ = sources(tmp_path / "source")
    receipt = store.load(ArtifactRef.from_dict(rr))
    out = tmp_path / "out"
    out.mkdir()
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        if "--review" in command:
            quality = out / "quality"
            quality.mkdir()
            (quality / "quality-ref.json").write_text(__import__("json").dumps({"quality_receipt_ref": rr}))
            return SimpleNamespace(returncode=0)
        return SimpleNamespace(returncode=2, stdout="", stderr="CPU_FIXTURE_GATE_REJECTION")

    monkeypatch.setattr(runner.subprocess, "run", run)
    report = {"capture": {"capture_ref": receipt["capture_ref"], "episode_ref": er,
                          "render_manifest": SETUP["scene_ref"]}}
    runner.finish_pipeline(report, {"quality_spec_ref": receipt["quality_spec_ref"], "export": True}, store, out)
    assert commands[-1][1].endswith("export_quality_sample.py")
    assert report["export"]["status"] == "BLOCKED"
    assert "render_manifest_ref" not in commands[-1]
    assert store.document(ArtifactRef.from_dict(er)).payload["replay"]["state_playback"] == "unverified"


def test_existing_recorder_hook_is_scoped_and_restored(tmp_path, monkeypatch):
    from datafarm.entry import scene_rollout
    from datafarm.adapters.agent_harness import scene_execution
    original = scene_rollout.EpisodeRecorder
    seen = []

    def record_scene_episode(**kwargs):
        r = scene_rollout.EpisodeRecorder(deepcopy(SETUP), max_steps=8, max_bytes=100000)
        r.initial(state(0))
        r.input({"joint": .1}, {"joint": .09}, {"phase": "CPU_FIXTURE"})
        r.measured(state(1))
        r.event({"kind": "expert_execution_end", "status": "completed"})
        assert r.events[-1]["control_step"] == 1 and r.events[-1]["time_s"] == .1
        kwargs["expert_executor"]("actions-port", b"pinned-expert")
        r.finish("completed", "CPU_FIXTURE")
        return {"episode_ref": SETUP["scene_ref"]}

    monkeypatch.setattr(scene_rollout, "record_scene_episode", record_scene_episode)
    monkeypatch.setattr(scene_execution, "run_expert", lambda *a, **kw: seen.append((a, kw)))
    fake = SimpleNamespace(on_state=lambda s, **kw: seen.append((s["control_step"], kw)))
    config = {"attempt_id": "attempt.a", "expert": "explicit-manual.py",
              "expert_budget": {"timeout_s": 1, "max_calls": 2}}
    runner.record_online({}, fake, config)
    assert seen[0] == (0, {}) and seen[1] == (1, {}) and seen[-1] == (1, {"terminal": True})
    assert seen[2][1]["expected_source"] == b"pinned-expert"
    assert scene_rollout.EpisodeRecorder is original

def test_invalid_runner_config_has_no_implicit_task_registry_or_motion_defaults():
    with pytest.raises(ValueError, match="request missing"):
        runner.validate_config({"schema": runner.SCHEMA, "camera_case": "C1", "quality_case": "Q1"})
    with pytest.raises(ValueError, match="schema"):
        runner.validate_config({"task_name": "grasp", "steps": 3})


def test_capture_rejects_nonfresh_media_before_encoder(tmp_path):
    graph, spec = graph_spec()
    folder = tmp_path / "media"
    folder.mkdir()
    existing = folder / "prior-frame.png"
    existing.write_bytes(b"preserve-original")
    with pytest.raises(FileExistsError):
        capture.IsaacOnlineCapture(store=ArtifactStore(tmp_path / "store"), sim=None, graph=graph,
            scene_ref=SETUP["scene_ref"], spec=spec, cameras={"top": FakeCamera()}, output=folder)
    assert existing.read_bytes() == b"preserve-original"


def test_unsupported_segmentation_stays_missing_not_zero_ids(tmp_path, monkeypatch):
    from datafarm.adapters.render.isaac import video
    monkeypatch.setattr(video, "Encoder", FakeEncoder)
    graph, spec = graph_spec()
    camera = FakeCamera()
    camera.data.output.pop("instance_segmentation")
    online = capture.IsaacOnlineCapture(store=ArtifactStore(tmp_path / "store"), sim=None, graph=graph,
        scene_ref=SETUP["scene_ref"], spec=spec, cameras={"top": camera}, output=tmp_path / "media")
    with pytest.raises(ValueError, match="NATIVE_SEGMENTATION_UNAVAILABLE"):
        online._capture(spec["views"][0], state(0))
    row = online.frames["top"][0]
    assert row["segmentation"] == {} and row["native_mapping"]["reliable"] is False
    assert row["native_mapping"]["reason_codes"] == ["NATIVE_SEGMENTATION_UNAVAILABLE"]
    journal = __import__("json").loads((tmp_path / "media/frame-0-0.json").read_text())
    assert journal["rgb_ref"] == row["rgb_ref"] and journal["segmentation"] == {}


def test_actual_source_mismatch_cannot_seal_capture(tmp_path):
    graph, spec = graph_spec()
    online = capture.IsaacOnlineCapture(store=ArtifactStore(tmp_path / "store"), sim=None, graph=graph,
        scene_ref=SETUP["scene_ref"], spec=spec, cameras={"top": FakeCamera()}, output=tmp_path / "media")
    episode = {"setup": {"scene_ref": {**SETUP["scene_ref"], "sha256": "c" * 64}}}
    with pytest.raises(ValueError, match="scene differs"):
        online.finish(episode_ref=SETUP["scene_ref"], episode=episode, engine={})

@pytest.mark.parametrize("supported,expected", [(True, ["rgb", "instance_segmentation"]), (False, ["rgb"])])
def test_official_v3_camera_config_uses_native_ids_or_explicit_missing(tmp_path, monkeypatch, supported, expected):
    graph, spec = graph_spec()
    calls = []

    class RendererCfg:
        def __init__(self, **kw):
            assert kw == {"colorize_instance_segmentation": False, "semantic_filter": "datafarm_entity:*"}
        def supported_output_types(self):
            return {"rgb": None, **({"instance_segmentation": None} if supported else {})}

    class Pinhole:
        @staticmethod
        def from_intrinsic_matrix(matrix, **kw):
            assert matrix == [3., 0., 2., 0., 3., 2., 0., 0., 1.]
            return SimpleNamespace(distortion=None)

    fake_modules = {
        "isaaclab": SimpleNamespace(), "isaaclab.sim": SimpleNamespace(PinholeCameraCfg=Pinhole),
        "isaaclab.sensors": SimpleNamespace(CameraCfg=lambda **kw: kw, Camera=lambda cfg: calls.append(cfg) or cfg),
        "isaaclab.sim.spawners": SimpleNamespace(), "isaaclab.sim.spawners.sensors": SimpleNamespace(),
        "isaaclab.sim.spawners.sensors.sensors_cfg": SimpleNamespace(OpenCvPinholeDistortionCfg=lambda **kw: kw),
        "isaaclab_newton": SimpleNamespace(), "isaaclab_newton.renderers": SimpleNamespace(NewtonWarpRendererCfg=RendererCfg)}
    from types import ModuleType
    modules = {}
    for name, values in fake_modules.items():
        module = ModuleType(name)
        module.__dict__.update(vars(values))
        module.__path__ = []
        modules[name] = module
        monkeypatch.setitem(sys.modules, name, module)
    for name, module in modules.items():
        if "." in name:
            parent, child = name.rsplit(".", 1)
            setattr(modules[parent], child, module)
    cameras = capture.create_cameras(None, spec, graph)
    assert cameras["top"]["data_types"] == expected
    assert calls[0]["prim_path"] == "/World/envs/env_0/QualificationCamTop"
    assert isinstance(calls[0]["renderer_cfg"], RendererCfg)
    assert calls[0]["spawn"].distortion == {"fx": 3., "fy": 3., "cx": 2., "cy": 2.,
                                           "image_size": (4, 4), "apply_lens_distortion": False}


def test_clockless_boundary_event_is_bound_without_inventing_task_progress(monkeypatch):
    from datafarm.entry import scene_rollout
    from datafarm.adapters.agent_harness import scene_execution
    saved = scene_rollout.EpisodeRecorder
    fake = SimpleNamespace(on_state=lambda *a, **kw: None)

    def record_scene_episode(**kw):
        r = scene_rollout.EpisodeRecorder(deepcopy(SETUP), max_steps=8, max_bytes=100000)
        r.setup["source_sha256"] = {"original": "a" * 64}  # actual existing measurement branch refresh
        r.initial(state(0))
        assert "tools.isaac_lab_qualification" in r.setup["source_sha256"]
        r.event({"kind": "expert_execution_end", "status": "failed"})
        assert r.events == [{"kind": "expert_execution_end", "status": "failed", "control_step": 0, "time_s": 0.0}]
        return {}

    monkeypatch.setattr(scene_rollout, "record_scene_episode", record_scene_episode)
    monkeypatch.setattr(scene_execution, "run_expert", lambda *a, **kw: None)
    runner.record_online({}, fake, {"attempt_id": "attempt.a", "expert": "explicit.py", "expert_budget": {}})
    assert scene_rollout.EpisodeRecorder is saved


@pytest.mark.parametrize("engine,backend_key,backend_version", [
    ("newton_warp", "newton", "1.6.1"), ("isaac_rtx", "isaac_sim", "6.2.0")])
def test_manifest_release_and_component_metadata_are_distinct(engine, backend_key, backend_version):
    from datafarm.render import plan
    from datafarm.ir import render_spec
    provenance = {"lab_source_release": "3.0.0", "lab_source_commit": capture.OFFICIAL_COMMIT,
                  "versions": {"isaaclab": "28.0.0", "newton": "1.6.1", "isaacsim": "6.2.0"}}
    before = deepcopy(provenance)
    metadata = runner.manifest_engine_versions(provenance, engine)
    assert metadata == {"isaac_lab": "3.0.0", "isaac_lab_component_version": "28.0.0",
                        backend_key: backend_version}
    graph, spec = graph_spec()
    spec["engine"] = engine
    ref = SETUP["scene_ref"]
    stream = {"camera_id": "camera.overhead", "view_id": "top", "variant_id": "top.raw",
              "video": {**ref, "media_type": "video/mp4"}, "intrinsics": ref,
              "extrinsics": ref, "frame_count": 1}
    manifest = plan.manifest(spec_ref=ref, spec=spec, engine=metadata, streams=[stream],
        frames={"top.raw": [{"frame_index": 0, "control_step": 0, "status": "ok"}]},
        playback={"status": "unverified", "max_position_error_m": 0., "max_joint_error": 0.,
                  "tolerance_m": 0., "notes": "CPU manifest contract fixture only"})
    render_spec.validate_manifest(manifest, spec)
    assert manifest["engine"]["isaac_lab"] == "3.0.0"
    # The existing IR validator only requires nonempty strings: 28 was NOT rejected.
    # The repair removes semantic ambiguity, rather than relaxing the validator.
    manifest["engine"]["isaac_lab"] = "28.0.0"
    render_spec.validate_manifest(manifest, spec)
    assert provenance == before


@pytest.mark.parametrize("change", ["release", "pin", "component", "backend", "engine"])
def test_manifest_version_provenance_missing_or_wrong_is_not_invented(change):
    provenance = {"lab_source_release": "3.0.0", "lab_source_commit": capture.OFFICIAL_COMMIT,
                  "versions": {"isaaclab": "28.0.0", "newton": "1.6.1"}}
    engine = "newton_warp"
    if change == "release": provenance["lab_source_release"] = "28.0.0"
    if change == "pin": provenance["lab_source_commit"] = "f" * 40
    if change == "component": provenance["versions"]["isaaclab"] = None
    if change == "backend": provenance["versions"]["newton"] = None
    if change == "engine": engine = "mujoco"
    with pytest.raises(ValueError):
        runner.manifest_engine_versions(provenance, engine)


# Exact run-local reused strategy snapshot: audit-only CPU regression. This does
# NOT execute the strategy/physics or declare a successful manipulation Episode.
REUSED_MANUAL_SOURCE = b'class TaskExpert:\n    def move(self, robot, position, quat):\n        result = robot.move_tcp({"schema_version":"tcp-motion-request/1", "target_pose":{"frame_id":"world","position_m":position,"quaternion_xyzw":quat}, "mode":"position", "linear_speed_m_s":0.03,"angular_speed_rad_s":0.5,"max_control_steps":2400,"settle_steps":12,"position_tolerance_m":0.002,"orientation_tolerance_rad":0.08})\n        if result["status"] != "completed":\n            raise ValueError("motion stage failed")\n    def grip(self, robot, width):\n        result = robot.move_gripper({"schema_version":"gripper-motion-request/1","width_m":width,"speed_m_s":0.002,"tolerance_m":0.0007,"settle_steps":12,"max_control_steps":2400})\n        if result["status"] not in ("completed","blocked"):\n            raise ValueError("gripper stage failed")\n    def run(self, robot):\n        state = robot.observe()\n        initial = state["entities"]["object.block.0"]["position_m"]\n        quat = state["robot"]["tcp"]["quaternion_xyzw"]\n        self.move(robot,[initial[0],initial[1],initial[2]+0.055],quat)\n        self.move(robot,[initial[0],initial[1],initial[2]+0.020],quat)\n        self.grip(robot,0.044)\n        state = robot.observe()\n        p = state["robot"]["tcp"]["position_m"]\n        self.move(robot,[p[0],p[1],p[2]+0.060],quat)\n        state = robot.observe()\n        if state["entities"]["object.block.0"]["position_m"][2]-initial[2]<0.05:\n            raise ValueError("actual lift failed")\n        p = state["robot"]["tcp"]["position_m"]\n        self.move(robot,[p[0]+0.04,p[1],p[2]],quat)\n        state = robot.observe();p = state["robot"]["tcp"]["position_m"]\n        self.move(robot,[p[0],p[1],initial[2]+0.020],quat)\n        self.grip(robot,0.060)\n        state = robot.observe();p = state["robot"]["tcp"]["position_m"]\n        self.move(robot,[p[0],p[1],p[2]+0.12],quat)\n        state = robot.observe()\n        retreat_step=state["control_step"]\n        tail=robot.move_tcp({"schema_version":"tcp-motion-request/1","target_pose":state["robot"]["tcp"],"mode":"position","linear_speed_m_s":0.03,"angular_speed_rad_s":0.5,"max_control_steps":2400,"settle_steps":121,"position_tolerance_m":0.002,"orientation_tolerance_rad":0.08})\n        if tail["status"]!="completed":\n            raise ValueError("tail failed")\n        state=robot.observe()\n        if (state["control_step"]-retreat_step)/120.0<1.0:\n            raise ValueError("tail shorter than 1s")\n'
REUSED_MANUAL_SHA256 = "4027ed63be3ec40f7c0d79478c41145ee282a162841026936e264de612ccbda6"


def test_actual_reused_manual_strategy_requires_explicit_class_audit():
    import hashlib
    from datafarm.adapters.agent_harness.scene_execution import precheck_expert, ExpertAuditRejected
    assert hashlib.sha256(REUSED_MANUAL_SOURCE).hexdigest() == REUSED_MANUAL_SHA256
    with pytest.raises(ExpertAuditRejected, match="module-level run"):
        precheck_expert(REUSED_MANUAL_SOURCE)
    assert runner.expert_class_name({"expert_class": "TaskExpert"}) == "TaskExpert"
    precheck_expert(REUSED_MANUAL_SOURCE, class_name="TaskExpert")


@pytest.mark.parametrize("name", [None, "", "_TaskExpert", "TaskExpert.run", "a-b", "class", "a/b", "9Class", "A"*129, 3, True])
def test_invalid_explicit_expert_class_rejected_before_source_reads(name):
    assert runner.expert_class_name({}) is None
    with pytest.raises(ValueError, match="safe public Python identifier"):
        runner.expert_class_name({"expert_class": name})


def test_resolve_inputs_binds_explicit_class_to_original_source_audit(tmp_path, monkeypatch):
    from datafarm.adapters.sim import scene_runtime
    from datafarm.task import request_profile
    from datafarm.adapters.agent_harness import scene_execution
    class Audited(Exception):
        pass
    expert = tmp_path / "unchanged-manual.py"
    expert.write_bytes(REUSED_MANUAL_SOURCE)
    config = {"store": str(tmp_path / "store"), "prepared": str(tmp_path),
              "scene_ref": SETUP["scene_ref"], "task_ref": SETUP["task_ref"],
              "expert": str(expert), "expert_class": "TaskExpert",
              "strategy_provenance": {"source_ref": SETUP["task_ref"]}}
    monkeypatch.setattr(runner, "validate_config", lambda value: value)
    monkeypatch.setattr(runner, "read_json", lambda path: {})
    monkeypatch.setattr(runner, "ArtifactStore", lambda path: SimpleNamespace(
        load=lambda ref: {"schema": "datafarm.task-ir", "artifact_id": "task.a_v1",
                          "payload": {}, "evidence": [SETUP["scene_ref"]],
                          "predecessors": [SETUP["request_ref"]]}
            if ref.kind == "task-ir" else {
                "schema": "datafarm.task-request/1", "request_id": "request.a",
                "demand": "CPU provenance fixture", "original_request_ref": SETUP["original_request_ref"]},
        load_bytes=lambda ref: REUSED_MANUAL_SOURCE))
    monkeypatch.setattr(scene_runtime, "asset_roots", lambda prepared: {})
    monkeypatch.setattr(scene_runtime, "load_scene", lambda *a, **kw: {"graph": {"scene_id": "scene.a"}})
    monkeypatch.setattr(request_profile, "validate_task_payload", lambda payload: {"scene_id": "scene.a", "task_revision": "task.a_v1", "request_id": "request.a"})
    original = scene_execution.precheck_expert
    seen = []
    def audit(source, class_name=None):
        original(source, class_name=class_name)
        seen.append((source, class_name))
        raise Audited()  # stop before ControlProfile/Isaac/runtime creation
    monkeypatch.setattr(scene_execution, "precheck_expert", audit)
    with pytest.raises(Audited):
        runner.resolve_inputs(config)
    assert seen == [(REUSED_MANUAL_SOURCE, "TaskExpert")]


@pytest.mark.parametrize("class_name", [None, "TaskExpert"])
def test_recorder_executor_preserves_explicit_class_and_source_binding(monkeypatch, class_name):
    from datafarm.entry import scene_rollout
    from datafarm.adapters.agent_harness import scene_execution
    seen = []
    original = scene_rollout.EpisodeRecorder
    def record(**kwargs):
        kwargs["expert_executor"]("actual-actions-port", REUSED_MANUAL_SOURCE)
        return {"episode_ref": SETUP["scene_ref"]}
    monkeypatch.setattr(scene_rollout, "record_scene_episode", record)
    monkeypatch.setattr(scene_execution, "run_expert", lambda *a, **kw: seen.append((a, kw)))
    config = {"attempt_id": "attempt.a", "expert": "unchanged-manual.py",
              "expert_budget": {"timeout_s": 17, "max_calls": 19}, "expert_runtime": {"explicit": True}}
    if class_name is not None:
        config["expert_class"] = class_name
    runner.record_online({}, SimpleNamespace(on_state=lambda *a, **kw: None), config)
    assert seen == [(("unchanged-manual.py", "actual-actions-port"), {
        "expected_source": REUSED_MANUAL_SOURCE, "runtime": {"explicit": True},
        "class_name": class_name, "timeout_s": 17, "max_calls": 19})]
    assert scene_rollout.EpisodeRecorder is original


def official_launcher_parser_fixture(parser, *, headless=False):
    """CPU parser shape from pinned KitLauncher: no native module/startup."""
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--visualizer", "--viz", dest="visualizer", default=None)
    parser.add_argument("--kit_args", default=None)
    if headless:
        parser.add_argument("--headless", action="store_true")


@pytest.mark.parametrize("declared", [False, True])
def test_launcher_default_headless_works_with_current_and_legacy_parser(declared):
    args = runner.parse_launcher_args(lambda p: official_launcher_parser_fixture(p, headless=declared))
    assert args.headless is True and args.device == "cuda:0" and args.visualizer is None


@pytest.mark.parametrize("declared", [False, True])
def test_launcher_explicit_headless_preserves_other_official_arguments(declared):
    argv = ["--device", "cuda:2", "--headless", "--viz", "none", "--kit_args=--/app/quitAfter=32"]
    before = list(argv)
    args = runner.parse_launcher_args(lambda p: official_launcher_parser_fixture(p, headless=declared), argv)
    assert args.headless is True and args.device == "cuda:2" and args.visualizer == "none"
    assert args.kit_args == "--/app/quitAfter=32" and argv == before


def test_launcher_viz_none_without_legacy_flag_stays_official():
    args = runner.parse_launcher_args(official_launcher_parser_fixture, ["--viz", "none"])
    assert args.visualizer == "none" and not hasattr(args, "headless")
    assert not hasattr(runner.parse_launcher_args(official_launcher_parser_fixture, []), "headless")


@pytest.mark.parametrize("declared", [False, True])
@pytest.mark.parametrize("extra", [["--unknown"], ["--headless=true"], ["--dev", "cuda:1"], ["--", "--headless"]])
def test_launcher_never_drops_unknowns_or_abbreviates(declared, extra):
    with pytest.raises(SystemExit) as exc:
        runner.parse_launcher_args(lambda p: official_launcher_parser_fixture(p, headless=declared),
                                   ["--headless", "--viz", "none", *extra])
    assert exc.value.code == 2


# Process-launch and filesystem spies only; no native Isaac/USD imports or GPU claims.
# These contracts model a fresh RTX worker, not the interpreter shared by a full
# suite (which legitimately imports usd-core elsewhere). Execute the ORIGINAL
# test body in a new interpreter; never delete sys.modules entries, reload USD,
# spoof /proc/self/maps, or replace the production read-only guard to isolate it.
def _usd_process_state():
    modules = {name: module for name, module in sys.modules.copy().items()
               if name == "pxr" or name.startswith("pxr.")}
    maps = Path("/proc/self/maps")
    libraries = tuple(line for line in maps.read_text(encoding="utf-8").splitlines()
                      if "libusd" in line) if maps.is_file() else ()
    return modules, libraries


_FRESH_RTX_BOOTSTRAP = """
import os
from pathlib import Path
import sys
root, node_id, receipt = sys.argv[1:]
sys.path[:0] = [str(Path(root) / 'src'), str(Path(root) / 'tests')]
import pytest
class FreshRTXContract:
    def pytest_configure(self, config):
        config._datafarm_fresh_rtx_contract = (os.getpid(), node_id)
raise SystemExit(pytest.main(
    [node_id, '-q', '-o', 'addopts=', '--junitxml=' + receipt],
    plugins=[FreshRTXContract()]))
"""


def _run_fresh_rtx_contract(request, tmp_path):
    receipt = tmp_path / "fresh-rtx-contract.xml"
    env = dict(os.environ)
    # Child-only pytest controls: do not inherit parent suite selection/options
    # or third-party startup plugins; the parent's environment stays unchanged.
    env.pop("PYTEST_ADDOPTS", None)
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    command = [sys.executable, "-I", "-B", "-c", _FRESH_RTX_BOOTSTRAP,
               str(ROOT), request.node.nodeid, str(receipt)]
    try:
        result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True,
                                text=True, encoding="utf-8", timeout=120)
    except subprocess.TimeoutExpired as exc:
        pytest.fail(f"Fresh CPU RTX contract timed out (no retry): {exc}", pytrace=False)
    (tmp_path / "fresh-rtx-contract.stdout.log").write_text(result.stdout, encoding="utf-8")
    (tmp_path / "fresh-rtx-contract.stderr.log").write_text(result.stderr, encoding="utf-8")
    if result.returncode != 0:
        pytest.fail(f"Fresh CPU RTX contract exited {result.returncode}\n"
                    f"{result.stdout}\n{result.stderr}", pytrace=False)
    # A successful exit without one executed, non-skipped test is not success.
    suites = list(ET.parse(receipt).getroot().iter("testsuite"))
    assert len(suites) == 1 and suites[0].get("tests") == "1"
    assert all(suites[0].get(key) == "0" for key in ("failures", "errors", "skipped"))
    cases = list(suites[0].iter("testcase"))
    assert len(cases) == 1 and cases[0].get("name") == request.node.name


def fresh_rtx_contract(test):
    """Preserve parametrization and assertions, with a PID/node-bound child mode.

    The child plugin token exists only in that pytest Config; it is not inherited
    through environment variables, and only the exact selected test may use it.
    CPU isolated fixture evidence is NOT Isaac startup or GPU qualification.
    """
    @wraps(test)
    def isolated(*args, request, **kwargs):
        child = getattr(request.config, "_datafarm_fresh_rtx_contract", None)
        if child is not None:
            assert child == (os.getpid(), request.node.nodeid)
            assert _usd_process_state() == ({}, ()), "CPU RTX child must start without native USD"
            return test(*args, **kwargs)
        before = _usd_process_state()
        _run_fresh_rtx_contract(request, kwargs["tmp_path"])
        after = _usd_process_state()
        assert before[1] == after[1], "Parent native USD libraries must remain untouched"
        assert before[0].keys() == after[0].keys()
        assert all(after[0][name] is module for name, module in before[0].items())
    signature = inspect.signature(test)
    isolated.__signature__ = signature.replace(parameters=[
        *signature.parameters.values(), inspect.Parameter("request", inspect.Parameter.KEYWORD_ONLY)])
    return isolated
def rtx_layout(tmp_path, monkeypatch):
    root = tmp_path / "isaacsim"
    extension = root / "extscache" / "omni.usd.libs-test"
    library = extension / "bin/libusd_tf.so"
    tf = extension / "pxr/Tf/__init__.py"
    usd = extension / "pxr/Usd/__init__.py"
    plugins = root / "kit/kernel/plugins"
    for path in (library, tf, usd):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"filesystem contract only not native USD")
    plugins.mkdir(parents=True)
    def dist(name):
        assert name == "isaacsim-kernel"
        def locate(path):
            assert path == "isaacsim"
            return root
        return SimpleNamespace(version="6.2.0.0", locate_file=locate)
    monkeypatch.setattr(runner.importlib.metadata, "distribution", dist)
    monkeypatch.setattr(runner.importlib.metadata, "version", lambda name: "6.2.0.0")
    return SimpleNamespace(root=root, extension=extension, library=library, tf=tf, usd=usd, plugins=plugins)


@fresh_rtx_contract
def test_rtx_binding_exact_metadata_and_hashes(tmp_path, monkeypatch):
    layout = rtx_layout(tmp_path, monkeypatch)
    binding = runner.rtx_usd_binding()
    assert binding["paths"] == [str(layout.library.parent), str(layout.plugins)]
    assert binding["tf_source_sha256"] == runner.sha256_file(layout.tf)
    assert binding["usd_tf_sha256"] == runner.sha256_file(layout.library)
    assert binding["lab_source_commit"] == runner.OFFICIAL_COMMIT


@pytest.mark.parametrize("change", ["missing_lib", "missing_tf", "multi_lib", "multi_tf", "different_root",
                                    "missing_plugins", "wrong_backend", "foreign_pxr"])
@fresh_rtx_contract
def test_rtx_binding_negative_inputs_fail_before_native_import(tmp_path, monkeypatch, change):
    layout = rtx_layout(tmp_path, monkeypatch)
    if change == "missing_lib": layout.library.unlink()
    elif change == "missing_tf": layout.tf.unlink()
    elif change == "missing_plugins": layout.plugins.rmdir()
    elif change == "wrong_backend": monkeypatch.setattr(runner.importlib.metadata, "version", lambda n:"6.1.0")
    elif change == "foreign_pxr": monkeypatch.setitem(sys.modules,"pxr",SimpleNamespace(__file__=str(tmp_path/"foreign")))
    else:
        path = layout.root / "extscache/omni.usd.libs-other" / ("bin/libusd_tf.so" if change == "multi_lib" else "pxr/Tf/__init__.py")
        path.parent.mkdir(parents=True); path.write_bytes(b"alternate")
        if change == "different_root": layout.tf.unlink()
    before = _usd_process_state()
    if change == "foreign_pxr":
        with pytest.raises(RuntimeError, match="FOREIGN_USD_ALREADY_LOADED: pxr"):
            runner.rtx_usd_binding()
    else:
        with pytest.raises((ValueError, RuntimeError, FileNotFoundError)):
            runner.rtx_usd_binding()
    assert _usd_process_state() == before  # guard only inspects, never unloads


def rtx_parent_inputs(tmp_path, monkeypatch, engine="isaac_rtx"):
    config = {"schema":"CPU_spy"}
    args = SimpleNamespace(output=tmp_path/"output", execute=tmp_path/"config.json",
                           server_ready=tmp_path/"ready.json", rtx_worker_binding=None)
    args.output.mkdir(); args.execute.write_text("{}"); args.server_ready.write_text("{}")
    monkeypatch.setattr(runner,"resolve_inputs",lambda c:(c,None,None,None,{"engine":engine}))
    return config,args,{"path":str(args.server_ready),"sha256":"a"*64}


@pytest.mark.parametrize("original", [None,"","/driver::/path with spaces:/tail/"])
@fresh_rtx_contract
def test_rtx_parent_launch_preserves_env_and_provenance_before_single_child(tmp_path, monkeypatch, original):
    rtx_layout(tmp_path,monkeypatch)
    config,args,ready=rtx_parent_inputs(tmp_path,monkeypatch)
    if original is None: monkeypatch.delenv("LD_LIBRARY_PATH",raising=False)
    else: monkeypatch.setenv("LD_LIBRARY_PATH",original)
    before=dict(runner.os.environ); calls=[]
    def run(command,env,stdout,stderr,timeout):
        assert timeout == 600
        binding=runner.read_json(args.output/"rtx-process-binding.json")
        assert env is not runner.os.environ and dict(runner.os.environ)==before
        assert env["LD_LIBRARY_PATH"]==binding["child_ld_library_path"]
        assert binding["original_ld_library_path"]==original
        assert env["LD_LIBRARY_PATH"]==":".join(binding["selected"]["paths"]+([original] if original else []))
        assert command.count("--rtx-worker-binding")==1 and command[1:3]==["-I","-B"]
        assert binding["server_ready"]==ready and binding["config_sha256"]==sha256_json(config)
        runner.atomic_write_json(args.output/"isaac-lab-e2e.json",{"provenance":{"rtx_process":{"process_binding":binding}}})
        calls.append(command)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(runner,"_run_owned_rtx_worker",run)
    runner.execute_request(config,ready,args)
    assert len(calls)==1 and dict(runner.os.environ)==before


def test_newton_path_never_locates_preloads_or_launches_rtx(tmp_path,monkeypatch):
    config,args,ready=rtx_parent_inputs(tmp_path,monkeypatch,"newton_warp")
    monkeypatch.setattr(runner,"rtx_usd_binding",lambda:pytest.fail("Newton must not bind Kit"))
    monkeypatch.setattr(runner.subprocess,"run",lambda *a,**kw:pytest.fail("no RTX child"))
    monkeypatch.setattr(runner,"live_run",lambda *a:{"unchanged_newton":True})
    assert runner.execute_request(config,ready,args)=={"unchanged_newton":True}
    args.rtx_worker_binding=args.output/"rtx-process-binding.json"
    with pytest.raises(ValueError,match="NON_RTX"): runner.execute_request(config,ready,args)


@fresh_rtx_contract
def test_rtx_worker_failure_never_retries(tmp_path,monkeypatch):
    rtx_layout(tmp_path,monkeypatch);config,args,ready=rtx_parent_inputs(tmp_path,monkeypatch)
    calls=[]
    def run(*a,**kw): calls.append(a);return SimpleNamespace(returncode=127)
    monkeypatch.setattr(runner,"_run_owned_rtx_worker",run)
    with pytest.raises(RuntimeError,match="exit 127"): runner.execute_request(config,ready,args)
    assert len(calls)==1 and runner.read_json(args.output/"rtx-worker-process.json")["returncode"]==127


def rtx_worker_inputs(tmp_path,monkeypatch):
    from datafarm.kernel.measurement_geometry_codec import binary_geometry_binding
    from datafarm.kernel.measurement_transport import binding as transport_binding
    layout=rtx_layout(tmp_path,monkeypatch);selected=runner.rtx_usd_binding()
    config={"CPU_spy":True};ready={"path":"actual-ready","sha256":"a"*64}
    binding={"schema":"datafarm.isaac-rtx-process-binding/1","selected":selected,
             "binary_geometry_binding":binary_geometry_binding(),
             "measurement_transport_binding":transport_binding(),
             "parent_pid":runner.os.getppid(),"config_sha256":sha256_json(config),
             "runner_sha256":runner.sha256_file(runner.__file__),"server_ready":ready,
             "original_ld_library_path":"/driver","child_ld_library_path":":".join(selected["paths"]+["/driver"])}
    monkeypatch.setenv("LD_LIBRARY_PATH",binding["child_ld_library_path"])
    return layout,config,ready,binding


@pytest.mark.parametrize("change", ["schema","selected","parent_pid","config_sha256","runner_sha256","server_ready","env"])
@fresh_rtx_contract
def test_rtx_worker_sentinel_rejects_mismatch_before_import_or_loop(tmp_path,monkeypatch,change):
    _,config,ready,binding=rtx_worker_inputs(tmp_path,monkeypatch)
    if change=="env": monkeypatch.setenv("LD_LIBRARY_PATH","/wrong")
    else: binding[change]=None
    before=list(sys.path)
    with pytest.raises(ValueError): runner.preload_rtx_usd(binding,config,ready)
    assert sys.path==before


@fresh_rtx_contract
def test_rtx_worker_preloads_verified_sources_and_never_respawns(tmp_path,monkeypatch):
    import builtins
    layout,config,ready,binding=rtx_worker_inputs(tmp_path,monkeypatch)
    _,args,_=rtx_parent_inputs(tmp_path,monkeypatch)
    args.rtx_worker_binding=args.output/"rtx-process-binding.json"
    runner.atomic_write_json(args.rtx_worker_binding,binding)
    monkeypatch.setattr(sys,"path",list(sys.path));original_import=builtins.__import__;calls=[]
    def importer(name,globals=None,locals=None,fromlist=(),level=0):
        if name=="pxr":
            assert sys.path[0]==str(layout.extension)
            calls.append(name)
            return SimpleNamespace(Tf=SimpleNamespace(__file__=str(layout.tf)),Usd=SimpleNamespace(__file__=str(layout.usd)))
        return original_import(name,globals,locals,fromlist,level)
    monkeypatch.setattr(builtins,"__import__",importer)
    monkeypatch.setattr(runner.subprocess,"run",lambda *a,**kw:pytest.fail("worker cannot spawn again"))
    monkeypatch.setattr(runner,"live_run",lambda *a,**kw:kw)
    actual=runner.execute_request(config,ready,args)
    assert actual["rtx_process"]["actual_Tf"]["file"]==str(layout.tf) and calls==["pxr"]


def test_failed_readiness_blocks_before_any_rtx_binding(tmp_path,monkeypatch):
    config=tmp_path/"config.json";config.write_text("{}")
    ready=tmp_path/"ready.json";ready.write_text('{"status":"FAIL","mode":"verify"}')
    monkeypatch.setattr(runner,"rtx_usd_binding",lambda:pytest.fail("readiness must be first"))
    with pytest.raises(ValueError,match="passing environment"):
        runner.main(["--execute",str(config),"--server-ready",str(ready),"--output",str(tmp_path/"out")])


def test_rtx_worker_marker_cannot_be_used_for_validate(tmp_path):
    with pytest.raises(SystemExit):
        runner.main(["--validate",str(tmp_path/"config"),"--output",str(tmp_path/"out"),
                     "--rtx-worker-binding",str(tmp_path/"binding")])


@pytest.mark.parametrize("kind",["missing_distribution","wrong_kernel"])
@fresh_rtx_contract
def test_rtx_kernel_metadata_missing_or_wrong_is_not_guessed(tmp_path,monkeypatch,kind):
    layout=rtx_layout(tmp_path,monkeypatch)
    if kind=="missing_distribution":
        def missing(name): raise runner.importlib.metadata.PackageNotFoundError(name)
        monkeypatch.setattr(runner.importlib.metadata,"distribution",missing)
    else:
        monkeypatch.setattr(runner.importlib.metadata,"distribution",lambda n:SimpleNamespace(version="7.0",locate_file=lambda p:layout.root))
    with pytest.raises((ValueError,runner.importlib.metadata.PackageNotFoundError)):
        runner.rtx_usd_binding()


@pytest.mark.parametrize("wrong",["Tf","Usd"])
@fresh_rtx_contract
def test_rtx_actual_wrong_loaded_source_fails_without_simulator_import(tmp_path,monkeypatch,wrong):
    import builtins
    layout,config,ready,binding=rtx_worker_inputs(tmp_path,monkeypatch)
    foreign=tmp_path/"foreign.py";foreign.write_text("wrong source")
    original=builtins.__import__;monkeypatch.setattr(sys,"path",list(sys.path))
    def importer(name,globals=None,locals=None,fromlist=(),level=0):
        if name=="pxr":
            return SimpleNamespace(Tf=SimpleNamespace(__file__=str(foreign if wrong=="Tf" else layout.tf)),
                                   Usd=SimpleNamespace(__file__=str(foreign if wrong=="Usd" else layout.usd)))
        return original(name,globals,locals,fromlist,level)
    monkeypatch.setattr(builtins,"__import__",importer)
    with pytest.raises(RuntimeError,match="WRONG_LOADED_KIT_USD"):
        runner.preload_rtx_usd(binding,config,ready)


@fresh_rtx_contract
def test_rtx_already_loaded_foreign_usd_library_fails_readonly(tmp_path,monkeypatch):
    layout=rtx_layout(tmp_path,monkeypatch)
    original=Path.is_file;read=Path.read_text
    def is_file(path): return True if path.as_posix()=="/proc/self/maps" else original(path)
    def read_text(path,*a,**kw):
        return "0000-1111 r-xp 0000 00:00 1 /foreign/usd_exchange.libs/libusd_tf.so" if path.as_posix()=="/proc/self/maps" else read(path,*a,**kw)
    monkeypatch.setattr(Path,"is_file",is_file);monkeypatch.setattr(Path,"read_text",read_text)
    with pytest.raises(RuntimeError,match="FOREIGN_USD_LIBRARY"):
        runner.rtx_usd_binding()


def test_readiness_wrong_source_pin_blocks_child(tmp_path,monkeypatch):
    config=tmp_path/"config.json";config.write_text("{}")
    ready=tmp_path/"ready.json"
    ready.write_text('{"status":"PASS","mode":"verify","checks":[{"check":"lab_source_pin","status":"PASS","actual_commit":"wrong","actual_release":"3.0.0"}]}')
    monkeypatch.setattr(runner,"rtx_usd_binding",lambda:pytest.fail("pin must be first"))
    with pytest.raises(ValueError,match="source commit"):
        runner.main(["--execute",str(config),"--server-ready",str(ready),"--output",str(tmp_path/"out")])



def test_direct_rtx_live_entry_cannot_bypass_fresh_process(tmp_path,monkeypatch):
    monkeypatch.setattr(runner,"resolve_inputs",lambda c:(c,None,None,None,{"engine":"isaac_rtx"}))
    monkeypatch.setattr(runner,"runtime_provenance",lambda *a:pytest.fail("must not import runtime"))
    with pytest.raises(ValueError,match="VERIFIED_FRESH_PROCESS"):
        runner.live_run({}, {}, tmp_path)


def test_internal_worker_also_rechecks_strict_readiness_before_preload(tmp_path,monkeypatch):
    output=tmp_path/"output";output.mkdir()
    binding=output/"rtx-process-binding.json";binding.write_text("{}")
    config=tmp_path/"config.json";config.write_text("{}")
    ready=tmp_path/"ready.json";ready.write_text('{"status":"FAIL","mode":"verify"}')
    monkeypatch.setattr(runner,"preload_rtx_usd",lambda *a:pytest.fail("strict readiness must run first"))
    with pytest.raises(ValueError,match="passing environment"):
        runner.main(["--execute",str(config),"--server-ready",str(ready),"--output",str(output),
                     "--rtx-worker-binding",str(binding)])


def test_production_source_preload_precedes_live_imports_and_no_worker_env_write():
    import ast
    text=Path(runner.__file__).read_text(encoding="utf-8");tree=ast.parse(text)
    functions={n.name:ast.get_source_segment(text,n) for n in tree.body if isinstance(n,ast.FunctionDef)}
    assert functions["main"].index("with transport_scope(") < functions["main"].index("_main_scoped(")
    assert functions["_main_scoped"].index("ready = readiness(") < functions["_main_scoped"].index("execute_request(")
    assert functions["execute_request"].index("preload_rtx_usd(") < functions["execute_request"].index("rtx_process=proof")
    assert "os.environ[" not in functions["preload_rtx_usd"]
    assert "sys.modules.pop" not in functions["preload_rtx_usd"]
    assert functions["execute_request"].count("_run_owned_rtx_worker(")==1
    assert "subprocess.run(" not in functions["execute_request"]
    assert functions["_run_owned_rtx_worker"].count("subprocess.Popen(") == 1
    assert "start_new_session=True" in functions["_run_owned_rtx_worker"]



@fresh_rtx_contract
def test_rtx_child_timeout_has_durable_error_no_retry_no_progress_overwrite(tmp_path,monkeypatch):
    rtx_layout(tmp_path,monkeypatch);config,args,ready=rtx_parent_inputs(tmp_path,monkeypatch)
    progress={"status":"CAPTURED_UNQUALIFIED","actual_progress":"CPU test marker not native evidence"}
    runner.atomic_write_json(args.output/"isaac-lab-e2e.json",progress)
    calls=[]
    def run(command,**kw):
        assert kw["timeout"] == 600 and runner.RTX_CHILD_TIMEOUT_S == 600
        assert kw["stdout"].name.endswith("rtx-worker.stdout.log")
        calls.append(command)
        raise runner.subprocess.TimeoutExpired(command,kw["timeout"])
    monkeypatch.setattr(runner,"_run_owned_rtx_worker",run)
    with pytest.raises(RuntimeError,match="RTX_WORKER_TIMEOUT"):
        runner.execute_request(config,ready,args)
    error=runner.read_json(args.output/"rtx-worker-process.json")
    assert error["status"]=="RTX_WORKER_TIMEOUT" and error["timeout_s"]==600
    assert error["method"]=="single_child_no_retry" and len(calls)==1
    assert runner.read_json(args.output/"isaac-lab-e2e.json")==progress


@pytest.mark.parametrize("group", [None, "rig.main"])
def test_camera_quality_contract_binds_render_spec_sync(group):
    _, spec = graph_spec()
    cameras = [{"camera_id": "camera.overhead", "view_id": "top", "variant_id": "top.raw",
                "sample_stride_steps": 4}]
    if group is not None:
        spec["views"][0]["sync_group"] = cameras[0]["sync_group"] = group
    runner.validate_quality_camera_contract(spec, {"cameras": cameras})


@pytest.mark.parametrize("corruption", ["omitted", "unexpected", "changed", "null", "empty", "illegal",
                                        "stride", "bool_stride", "duplicate"])
def test_camera_quality_contract_rejects_render_spec_drift(corruption):
    _, spec = graph_spec()
    spec["views"][0]["sync_group"] = "rig.main"
    cameras = [{"camera_id": "camera.overhead", "view_id": "top", "variant_id": "top.raw",
                "sample_stride_steps": 4, "sync_group": "rig.main"}]
    if corruption == "omitted":
        cameras[0].pop("sync_group")
    elif corruption == "unexpected":
        spec["views"][0].pop("sync_group")
    elif corruption in ("changed", "null", "empty", "illegal"):
        cameras[0]["sync_group"] = {"changed": "other", "null": None, "empty": "", "illegal": "../bad"}[corruption]
    elif corruption == "stride":
        cameras[0]["sample_stride_steps"] = 2
    elif corruption == "bool_stride":
        cameras[0]["sample_stride_steps"] = True
    else:
        cameras.append(deepcopy(cameras[0]))
    with pytest.raises(ValueError, match="(?:sync|stride)"):
        runner.validate_quality_camera_contract(spec, {"cameras": cameras})


@pytest.mark.parametrize("corruption", ["missing_stream", "changed_stream", "missing_map", "changed_map"])
def test_quality_readback_rejects_sync_metadata_loss_or_tamper(tmp_path, corruption):
    import h5py
    import json
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path, strides=(4, 4), sync_group="rig.main")
    with h5py.File(path, "r+") as h:
        group = h["frames/camera.0/raw"]
        if corruption == "missing_stream":
            if "sync_group" in group.attrs:
                del group.attrs["sync_group"]
        elif corruption == "changed_stream":
            group.attrs["sync_group"] = "other"
        elif corruption == "missing_map":
            if "camera_sync_groups" in h["meta"].attrs:
                del h["meta"].attrs["camera_sync_groups"]
        else:
            h["meta"].attrs["camera_sync_groups"] = json.dumps({"camera.0": "other", "camera.1": "rig.main"})
    with pytest.raises(ValueError, match="(?:sync|metadata)"):
        runner.readback(path, episode, **kwargs)


def test_quality_readback_legacy_independent_group_metadata_optional(tmp_path):
    import h5py
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path, strides=(2, 4))
    with h5py.File(path, "r+") as h:
        if "camera_sync_groups" in h["meta"].attrs:
            del h["meta"].attrs["camera_sync_groups"]
        for cid in ("camera.0", "camera.1"):
            attrs = h[f"frames/{cid}/raw"].attrs
            if "sync_group" in attrs:
                del attrs["sync_group"]
    assert runner.readback(path, episode, **kwargs)["status"] == "READ_BACK"


def test_quality_readback_independent_metadata_cannot_claim_sync(tmp_path):
    import h5py
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path, strides=(2, 4))
    with h5py.File(path, "r+") as h:
        h["frames/camera.0/raw"].attrs["sync_group"] = "invented"
    with pytest.raises(ValueError, match="(?:sync|metadata)"):
        runner.readback(path, episode, **kwargs)

@pytest.mark.parametrize('ambient_regular', [False, True])
@fresh_rtx_contract
def test_rtx_first_namespace_binding_excludes_second_site_packages(tmp_path, monkeypatch, ambient_regular):
    layout = rtx_layout(tmp_path, monkeypatch)
    # Both roots are PEP 420 namespaces; ordinary import would merge their paths.
    layout.tf.write_text('VALUE = "official Tf"\n', encoding='utf-8')
    layout.usd.write_text('VALUE = "official Usd"\n', encoding='utf-8')
    foreign = tmp_path / 'site-packages'
    (foreign / 'pxr' / 'Foreign').mkdir(parents=True)
    (foreign / 'pxr' / 'Foreign' / '__init__.py').write_text('VALUE = "foreign"\n')
    fixture_paths = [str(layout.extension), str(foreign)]
    # Discover only the two synthetic namespaces. A fresh process can still have
    # an unimported regular pxr installed; it wins over namespaces on full sys.path.
    merged = runner.importlib.machinery.PathFinder.find_spec('pxr', fixture_paths)
    assert merged.origin is None
    assert {Path(p).resolve() for p in merged.submodule_search_locations} == {
        (layout.extension/'pxr').resolve(), (foreign/'pxr').resolve()}
    ambient = []
    if ambient_regular:
        regular = tmp_path/'ambient-installed'
        (regular/'pxr').mkdir(parents=True)
        init = regular/'pxr'/'__init__.py'
        init.write_text('raise AssertionError("ambient pxr must never execute")\n', encoding='utf-8')
        ambient = [str(regular)]
        candidate = runner.importlib.machinery.PathFinder.find_spec('pxr', fixture_paths + ambient)
        assert Path(candidate.origin).resolve() == init.resolve()
        assert 'pxr' not in sys.modules  # search is not a module import
    monkeypatch.setattr(sys, 'path', [*fixture_paths, *ambient, *sys.path])
    selected = runner.rtx_usd_binding()
    config, ready = {'cpu': True}, {'source': 'fixture'}
    expected = ':'.join(selected['paths'])
    binding = {'schema': 'datafarm.isaac-rtx-process-binding/1', 'selected': selected,
               'parent_pid': os.getppid(), 'config_sha256': sha256_json(config),
               'runner_sha256': runner.sha256_file(runner.__file__), 'server_ready': ready,
               'original_ld_library_path': None, 'child_ld_library_path': expected}
    monkeypatch.setenv('LD_LIBRARY_PATH', expected)
    proof = runner.preload_rtx_usd(binding, config, ready)
    namespace = sys.modules['pxr']
    assert namespace.__file__ is None
    assert list(namespace.__path__) == [str(layout.extension/'pxr')]
    assert list(namespace.__spec__.submodule_search_locations) == list(namespace.__path__)
    assert sys.modules['pxr.Tf'].VALUE == 'official Tf'
    assert sys.modules['pxr.Usd'].VALUE == 'official Usd'
    assert proof['actual_Usd']['sha256'] == selected['usd_source_sha256']
    with pytest.raises(ModuleNotFoundError):
        runner.importlib.import_module('pxr.Foreign')
    runner.reject_foreign_usd(layout.extension)


@pytest.mark.parametrize('kind', ['foreign_namespace', 'merged_namespace', 'foreign_child'])
@fresh_rtx_contract
def test_rtx_preexisting_foreign_namespace_never_repaired(tmp_path, monkeypatch, kind):
    layout, config, ready, binding = rtx_worker_inputs(tmp_path, monkeypatch)
    foreign = tmp_path/'site-packages'/'pxr'
    foreign.mkdir(parents=True)
    if kind == 'foreign_child':
        monkeypatch.setitem(sys.modules, 'pxr', SimpleNamespace(__file__=None, __path__=[str(layout.extension/'pxr')]))
        monkeypatch.setitem(sys.modules, 'pxr.Foreign', SimpleNamespace(__file__=str(foreign/'Foreign.py')))
    else:
        paths = [str(foreign)] if kind == 'foreign_namespace' else [str(layout.extension/'pxr'), str(foreign)]
        monkeypatch.setitem(sys.modules, 'pxr', SimpleNamespace(__file__=None, __path__=paths))
    before = {name: module for name, module in sys.modules.items() if name == 'pxr' or name.startswith('pxr.')}
    path_before = list(sys.path)
    monkeypatch.setattr(runner.importlib.machinery.PathFinder, 'find_spec',
                        lambda *a, **kw: pytest.fail('foreign modules must be rejected before selection'))
    with pytest.raises(RuntimeError, match='FOREIGN_USD_ALREADY_LOADED'):
        runner.preload_rtx_usd(binding, config, ready)
    assert all(sys.modules[name] is module for name, module in before.items())
    assert sys.path == path_before


def test_private_binder_diagnostic_preserves_exception_and_arguments(tmp_path):
    error = ValueError('actual binder failure')
    calls = []
    def binder(*args, **kwargs):
        calls.append((args, kwargs))
        raise error
    wrapped = runner.diagnostic_binder(binder, tmp_path)
    with pytest.raises(ValueError) as caught:
        wrapped('api', scene='scene')
    assert caught.value is error and calls == [(('api',), {'scene': 'scene'})]
    path = tmp_path/'diagnostic'/'bind-isaac-tcp-control.json'
    record = runner.read_json(path)
    assert record['type'] == 'ValueError' and record['message'] == str(error)
    assert 'ValueError: actual binder failure' in record['traceback']
    assert 'private host' in record['scope']
    if os.name == 'posix':
        assert path.stat().st_mode & 0o777 == 0o600
        assert path.parent.stat().st_mode & 0o777 == 0o700


@pytest.mark.parametrize('logging_failure', [False, True])
def test_private_binder_diagnostic_does_not_overwrite_or_mask(tmp_path, logging_failure):
    directory = tmp_path/'diagnostic'
    if logging_failure:
        directory.write_bytes(b'not a directory')
    else:
        directory.mkdir()
        (directory/'bind-isaac-tcp-control.json').write_bytes(b'previous failure')
    error = RuntimeError('original exception')
    def binder():
        raise error
    with pytest.raises(RuntimeError) as caught:
        runner.diagnostic_binder(binder, tmp_path)()
    assert caught.value is error
    if not logging_failure:
        assert (directory/'bind-isaac-tcp-control.json').read_bytes() == b'previous failure'


def test_private_binder_success_creates_no_diagnostic(tmp_path):
    result = object()
    assert runner.diagnostic_binder(lambda: result, tmp_path)() is result
    assert not (tmp_path/'diagnostic').exists()


@pytest.mark.parametrize('escapes', [False, True])
def test_record_online_binder_patch_restores_and_keeps_episode_result(tmp_path, monkeypatch, escapes):
    from datafarm.entry import scene_rollout
    original_recorder = scene_rollout.EpisodeRecorder
    error = ValueError('binder reason retained only privately')
    def binder(*args, **kwargs):
        raise error
    monkeypatch.setattr(scene_rollout, 'bind_isaac_tcp_control', binder)
    result = {'execution_status': 'error', 'reason_code': 'RUNTIME_BINDING_ERROR'}
    def record(**kwargs):
        assert scene_rollout.bind_isaac_tcp_control is not binder
        try:
            scene_rollout.bind_isaac_tcp_control('api')
        except ValueError as exc:
            assert exc is error
            if escapes:
                raise
        return result
    monkeypatch.setattr(scene_rollout, 'record_scene_episode', record)
    config = {'attempt_id': 'attempt.cpu', 'expert': 'unused.py', 'expert_budget': {}}
    if escapes:
        with pytest.raises(ValueError) as caught:
            runner.record_online({}, None, config, diagnostic_output=tmp_path)
        assert caught.value is error
    else:
        assert runner.record_online({}, None, config, diagnostic_output=tmp_path) is result
        assert set(result) == {'execution_status', 'reason_code'}
    assert scene_rollout.bind_isaac_tcp_control is binder
    assert scene_rollout.EpisodeRecorder is original_recorder
    assert runner.read_json(tmp_path/'diagnostic'/'bind-isaac-tcp-control.json')['message'] == str(error)


@pytest.mark.parametrize("fault", ["schema", "revision", "missing_scene", "old_scene"])
def test_resolve_task_binding_rejected_before_expert_or_isaac(tmp_path, monkeypatch, fault):
    from datafarm.adapters.sim import scene_runtime
    from datafarm.task import request_profile
    from datafarm.adapters.agent_harness import scene_execution
    document = {"schema": "datafarm.task-ir", "artifact_id": "task.a_v1",
                "payload": {}, "evidence": [SETUP["scene_ref"]]}
    if fault == "schema":
        document["schema"] = "datafarm.other"
    elif fault == "revision":
        document["artifact_id"] = "task.a_v0"
    elif fault == "missing_scene":
        document.pop("evidence")
    else:
        document["evidence"] = [{**SETUP["scene_ref"], "sha256": "0" * 64}]
    config = {"store": str(tmp_path), "prepared": str(tmp_path),
              "scene_ref": SETUP["scene_ref"], "task_ref": SETUP["task_ref"]}
    monkeypatch.setattr(runner, "validate_config", lambda value: value)
    monkeypatch.setattr(runner, "read_json", lambda path: {})
    monkeypatch.setattr(runner, "ArtifactStore", lambda path: SimpleNamespace(load=lambda ref: document))
    monkeypatch.setattr(scene_runtime, "asset_roots", lambda prepared: {})
    monkeypatch.setattr(scene_runtime, "load_scene", lambda *a, **kw: {"graph": {"scene_id": "scene.a"}})
    monkeypatch.setattr(request_profile, "validate_task_payload",
                        lambda payload: {"scene_id": "scene.a", "task_revision": "task.a_v1"})
    def unexpected(*a, **kw):
        pytest.fail("expert or Isaac execution must not begin with an unbound task")
    monkeypatch.setattr(scene_execution, "precheck_expert", unexpected)
    monkeypatch.setattr(runner, "record_online", unexpected)
    with pytest.raises(ValueError, match="task revision or scene digest mismatch"):
        runner.resolve_inputs(config)


@fresh_rtx_contract
@pytest.mark.parametrize("timeout_s", [1200, 3600, 7200, 21600])
def test_explicit_rtx_timeout_reaches_child_and_failure_receipt(tmp_path, monkeypatch, timeout_s):
    rtx_layout(tmp_path, monkeypatch)
    config, args, ready = rtx_parent_inputs(tmp_path, monkeypatch)
    args.rtx_child_timeout_s = timeout_s
    calls = []
    def run(command, **kw):
        binding = runner.read_json(args.output / "rtx-process-binding.json")
        assert kw["timeout"] == binding["timeout_s"] == timeout_s
        assert command[command.index("--rtx-child-timeout-s") + 1] == str(timeout_s)
        calls.append(command)
        raise runner.subprocess.TimeoutExpired(command, kw["timeout"])
    monkeypatch.setattr(runner, "_run_owned_rtx_worker", run)
    with pytest.raises(RuntimeError, match="RTX_WORKER_TIMEOUT"):
        runner.execute_request(config, ready, args)
    receipt = runner.read_json(args.output / "rtx-worker-process.json")
    assert receipt["timeout_s"] == timeout_s and len(calls) == 1
    assert receipt["method"] == "single_child_no_retry"


@pytest.mark.parametrize("value", [None, True, 0, -1, 21601, 600.0, "1200"])
def test_rtx_timeout_invalid_before_resolution(tmp_path, monkeypatch, value):
    args = SimpleNamespace(rtx_child_timeout_s=value)
    monkeypatch.setattr(runner, "resolve_inputs", lambda *a: pytest.fail("invalid budget must not resolve"))
    with pytest.raises(ValueError, match="RTX child timeout"):
        runner.execute_request({}, {}, args)


def test_rtx_worker_timeout_binding_mismatch_rejected_before_preload(tmp_path, monkeypatch):
    config, args, ready = rtx_parent_inputs(tmp_path, monkeypatch)
    args.rtx_child_timeout_s = 1200
    args.rtx_worker_binding = tmp_path / "binding.json"
    from datafarm.kernel.measurement_geometry_codec import binary_geometry_binding
    from datafarm.kernel.measurement_transport import binding as transport_binding
    runner.atomic_write_json(args.rtx_worker_binding, {"timeout_s": 600,
        "binary_geometry_binding": binary_geometry_binding(),
        "measurement_transport_binding": transport_binding()})
    monkeypatch.setattr(runner, "preload_rtx_usd", lambda *a: pytest.fail("mismatch must not preload"))
    with pytest.raises(ValueError, match="TIMEOUT_BINDING_MISMATCH"):
        runner.execute_request(config, ready, args)


@pytest.mark.parametrize("argv", [
    ["--execute", "unused.json", "--rtx-child-timeout-s", "0"],
    ["--execute", "unused.json", "--rtx-child-timeout-s", "21601"],
    ["--validate", "unused.json", "--rtx-child-timeout-s", "1200"],
])
def test_rtx_timeout_cli_rejects_invalid_or_nonexecute(tmp_path, argv):
    with pytest.raises(SystemExit) as exc:
        runner.main([*argv, "--output", str(tmp_path / "new")])
    assert exc.value.code == 2 and not (tmp_path / "new").exists()


@pytest.mark.parametrize("bound", [True, 600.0, "600"])
def test_rtx_worker_budget_binding_requires_integer(tmp_path, monkeypatch, bound):
    config, args, ready = rtx_parent_inputs(tmp_path, monkeypatch)
    args.rtx_worker_binding = tmp_path / "binding.json"
    from datafarm.kernel.measurement_geometry_codec import binary_geometry_binding
    from datafarm.kernel.measurement_transport import binding as transport_binding
    runner.atomic_write_json(args.rtx_worker_binding, {"timeout_s": bound,
        "binary_geometry_binding": binary_geometry_binding(),
        "measurement_transport_binding": transport_binding()})
    monkeypatch.setattr(runner, "preload_rtx_usd", lambda *a: pytest.fail("invalid binding must not preload"))
    with pytest.raises(ValueError, match="TIMEOUT_BINDING_MISMATCH"):
        runner.execute_request(config, ready, args)


@pytest.mark.parametrize("fault, error", [
    ("multiple", "one normalized request predecessor required"),
    ("wrongkind", "one normalized request predecessor required"),
    ("identity", "request identity differs from task"),
    ("missingoriginal", "missing artifact"),
    ("corruptoriginal", "artifact digest mismatch"),
    ("missingrequest", "missing artifact"),
    ("invalidrequest", "unsupported request schema"),
    ("wrongoriginalkind", "original request must reference task-request-source"),
    ("none", "one normalized request predecessor required"),
    ("missingpredecessors", "one normalized request predecessor required"),
    (None, None),
])
def test_resolve_inputs_request_provenance_before_expert_or_isaac(tmp_path, monkeypatch, fault, error):
    from datafarm.adapters.sim import scene_runtime
    from datafarm.adapters.agent_harness import scene_execution
    from datafarm.kernel.store import ArtifactIntegrityError

    store = ArtifactStore(tmp_path / "store")
    original = store.put_bytes("task-request-source", b"demand: CPU provenance fixture\n", media_type="text/yaml")
    request = {"schema": "datafarm.task-request/1", "request_id": "request.a",
               "demand": "CPU provenance fixture", "original_request_ref": original.to_dict()}
    if fault == "identity":
        request["request_id"] = "request.other"
    elif fault == "invalidrequest":
        request["schema"] = "datafarm.task-request/unsupported"
    elif fault == "wrongoriginalkind":
        request["original_request_ref"]["kind"] = "expert"
    request_ref = store.put_json("task-request", request).to_dict()
    payload = {"profile": "request-task/1", "task_id": "task.a", "task_revision": "task.a_v1",
               "request_id": "request.a", "demand": "CPU provenance fixture", "scene_id": "scene.a",
               "roles": [{"role": "block", "node_id": "object.a", "frame_id": "world"}],
               "stage_graph": {"stages": [], "sync": []}, "predicates": [],
               "forbidden_shortcuts": [], "skill_evidence": [], "requirement_ids": [], "parameters": []}
    document = {"schema": "datafarm.task-ir", "artifact_id": "task.a_v1", "payload": payload,
                "evidence": [SETUP["scene_ref"], SETUP["task_ref"]], "predecessors": [request_ref]}
    if fault == "multiple":
        document["predecessors"].append(SETUP["task_ref"])
    elif fault == "wrongkind":
        document["predecessors"] = [SETUP["task_ref"]]
    elif fault == "none":
        document["predecessors"] = []
    elif fault == "missingpredecessors":
        document.pop("predecessors")
    if fault in ("missingoriginal", "corruptoriginal"):
        path = store._path(original.sha256, original.media_type)
        if fault == "missingoriginal":
            path.unlink()
        else:
            path.write_bytes(b"changed source")
    elif fault == "missingrequest":
        store._path(request_ref["sha256"], request_ref["media_type"]).unlink()

    # Only scene resolution and the TaskIR envelope are synthetic; normalized
    # request validation and source-byte integrity use the real ArtifactStore.
    load = store.load
    monkeypatch.setattr(store, "load", lambda ref: document if ref.kind == "task-ir" else load(ref))
    expert_source = b"def run(actions):\n    pass\n"
    expert = tmp_path / "expert.py"
    expert.write_bytes(expert_source)
    expert_ref = store.put_bytes("expert", expert_source, media_type="text/x-python")
    config = {"store": str(store.root), "prepared": str(tmp_path), "scene_ref": SETUP["scene_ref"],
              "task_ref": SETUP["task_ref"], "expert": str(expert),
              "strategy_provenance": {"source_ref": expert_ref.to_dict()}}
    monkeypatch.setattr(runner, "validate_config", lambda value: value)
    monkeypatch.setattr(runner, "read_json", lambda path: {})
    monkeypatch.setattr(runner, "ArtifactStore", lambda path: store)
    monkeypatch.setattr(scene_runtime, "asset_roots", lambda prepared: {})
    monkeypatch.setattr(scene_runtime, "load_scene", lambda *a, **kw: {"graph": {"scene_id": "scene.a"}})
    monkeypatch.setattr(runner, "record_online", lambda *a, **kw: pytest.fail("Isaac must not start"))
    class Audited(Exception):
        pass
    def audit(source, class_name=None):
        if error:
            pytest.fail("invalid request must not reach expert execution")
        assert source == expert_source and class_name is None
        raise Audited()  # Legal legacy request reaches the next CPU check.
    monkeypatch.setattr(scene_execution, "precheck_expert", audit)
    with pytest.raises((ValueError, ArtifactIntegrityError) if error else Audited, match=error):
        runner.resolve_inputs(config)


@fresh_rtx_contract
def test_explicit_transport_policy_parent_child_identity(tmp_path, monkeypatch):
    from datafarm.kernel.measurement_transport import transport_scope, binding
    from datafarm.kernel.measurement_geometry_codec import validate_transport_limits
    rtx_layout(tmp_path, monkeypatch)
    config, args, ready = rtx_parent_inputs(tmp_path, monkeypatch)
    policy = tmp_path / "transport.json"
    limits = validate_transport_limits()
    runner.atomic_write_json(policy, {"schema": "measurement-transport-limits/1", "limits": limits})
    args.measurement_transport_policy = policy
    calls = []
    def run(command, **kwargs):
        saved = runner.read_json(args.output / "rtx-process-binding.json")
        assert saved["measurement_transport_binding"] == binding()
        assert command[command.index("--measurement-transport-policy") + 1] == str(policy.resolve())
        runner.atomic_write_json(args.output / "isaac-lab-e2e.json",
            {"provenance": {"rtx_process": {"process_binding": saved}}})
        calls.append(command)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(runner, "_run_owned_rtx_worker", run)
    with transport_scope(limits):
        runner.execute_request(config, ready, args)
    assert len(calls) == 1
    args.rtx_worker_binding = args.output / "rtx-process-binding.json"
    monkeypatch.setattr(runner, "preload_rtx_usd", lambda *a: pytest.fail("must reject before native load"))
    with pytest.raises(ValueError, match="TRANSPORT_BINDING"):
        runner.execute_request(config, ready, args)


# Synthetic native registry fixtures: no GPU/physical qualification claims.
def registry_fixture(store):
    paths = {"object.a": "/World/A", "robot": "/World/Robot"}
    import struct
    labels = [path.encode() for path in paths.values()]
    stable = (struct.pack("<6I", 1, 0, 0, 0, len(labels[0]), 48)
              + struct.pack("<6I", 2, 0, 0, 0, len(labels[1]), 48 + len(labels[0]))
              + b"".join(labels) + struct.pack("<I", 2))
    instances = struct.pack("<16I", 1, 0, 0, 0, 2, 0, 0, 0, 2, 0, 0, 0, 3, 0, 0, 0)
    decoders = (lambda buf: {(1, 0, 0, 0): paths["object.a"],
                              (2, 0, 0, 0): paths["robot"]},
                lambda buf: [((1, 0, 0, 0), 2), ((2, 0, 0, 0), 3)])
    decoded = capture.decode_instance_registry(stable, instances, decoders=decoders)
    buffers = {name: {"ref": store.put_bytes(capture.REGISTRY_KIND, value,
                  media_type=capture.REGISTRY_MEDIA).to_dict(), "size_bytes": len(value)}
               for name, value in zip(("StableIdMapPtr", "StableIdSemanticIdMapPtr"),
                                      (stable, instances))}
    info = {"idToLabels": {"0": "BACKGROUND", "3": paths["robot"]},
            "instance_registry": {"source": capture.REGISTRY_SOURCE,
                "render_product": "/Render/Product", "idToLabels": decoded, "buffers": buffers}}
    return info, paths, decoders


def registry_reader(store):
    def read(ref, size):
        with store.open_verified_file(ArtifactRef.from_dict(ref), max_bytes=size) as handle:
            return handle.read(size + 1)
    return read


def test_registry_proves_fully_occluded_target_with_verified_native_id(tmp_path):
    store = ArtifactStore(tmp_path / "store")
    info, paths, decoders = registry_fixture(store)
    resolved = capture.registry_mapping_info(info, read_buffer=registry_reader(store), decoders=decoders)
    entries, _, reasons = capture.native_mapping(resolved, paths, np.full((2, 2), 3, dtype=np.uint32))
    assert not reasons
    assert {"object_id": 2, "entity_id": "object.a"} in entries
    assert "2" not in info["idToLabels"]  # Original raw metadata unchanged.


def test_registry_visible_ids_agree_and_conflict_is_closed(tmp_path):
    info, paths, decoders = registry_fixture(ArtifactStore(tmp_path / "store"))
    info["idToLabels"]["2"] = paths["object.a"]
    resolved = capture.registry_mapping_info(info)
    assert not capture.native_mapping(resolved, paths, np.full((2, 2), 2, dtype=np.uint32))[2]
    info["idToLabels"]["2"] = "/World/Wrong"
    with pytest.raises(ValueError, match="ID_PATH_CONFLICT"):
        capture.registry_mapping_info(info)


def test_missing_registry_keeps_missing_id_abstention():
    info = {"idToLabels": {"0": "BACKGROUND"}}
    assert capture.registry_mapping_info(info) is info
    assert "NATIVE_ENTITY_IDS_INCOMPLETE" in capture.native_mapping(
        info, {"a": "/World/A"}, np.zeros((2, 2), dtype=np.uint32))[2]


@pytest.mark.parametrize("stable,instances", [(b"", bytes(32)), (bytes(4), b""),
    (bytes(4), bytes(33)), (bytes(capture.MAX_METADATA_BYTES), bytes(32))])
def test_registry_rejects_illegal_sizes_before_decoder(stable, instances):
    def forbidden(*args):
        pytest.fail("decoder called before byte bound check")
    with pytest.raises(ValueError, match="SIZE_INVALID"):
        capture.decode_instance_registry(stable, instances, decoders=(forbidden, forbidden))


@pytest.mark.parametrize("size,pointer", [(0, 1), (-1, 1), (1048577, 1), (True, 1), (4, 0), (4, True)])
def test_registry_rejects_invalid_native_host_pointer_before_read(size, pointer, monkeypatch):
    import ctypes
    monkeypatch.setattr(ctypes, "string_at", lambda *args: pytest.fail("unsafe pointer read"))
    with pytest.raises(ValueError, match="SIZE_OR_POINTER_INVALID"):
        capture.copy_registry_host_buffer({"outputs:dataPtr": pointer, "outputs:bufferSize": size, "outputs:cudaDeviceIndex": -1})


def test_registry_host_snapshot_does_not_alias_native_memory():
    import ctypes
    original = ctypes.create_string_buffer(b"abcd")
    copied = capture.copy_registry_host_buffer({"outputs:dataPtr": ctypes.addressof(original),
                                                "outputs:bufferSize": 4, "outputs:cudaDeviceIndex": -1})
    original[0] = b"z"
    assert copied == b"abcd"


def test_registry_recovery_redecodes_and_rejects_metadata_tampering(tmp_path):
    store = ArtifactStore(tmp_path / "store")
    info, _, decoders = registry_fixture(store)
    info["instance_registry"]["idToLabels"]["2"] = "/World/Wrong"
    with pytest.raises(ValueError, match="DECODE_MISMATCH"):
        capture.registry_mapping_info(info, read_buffer=registry_reader(store), decoders=decoders)


def test_registry_recovery_rejects_corrupt_binary_hash(tmp_path):
    store = ArtifactStore(tmp_path / "store")
    info, _, decoders = registry_fixture(store)
    ref = ArtifactRef.from_dict(info["instance_registry"]["buffers"]["StableIdMapPtr"]["ref"])
    store._path(ref.sha256, ref.media_type).write_bytes(b"corrupted")
    with pytest.raises(Exception, match="hash|integrity|digest|SHA|mismatch"):
        capture.registry_mapping_info(info, read_buffer=registry_reader(store), decoders=decoders)


def test_registry_offline_decoder_needs_no_isaac(tmp_path):
    store = ArtifactStore(tmp_path / "store")
    info, _, _ = registry_fixture(store)
    assert capture.registry_mapping_info(info, read_buffer=registry_reader(store))["idToLabels"] == (
        info["instance_registry"]["idToLabels"])


def test_registry_identifier_bounds_rejected():
    import struct
    with pytest.raises(ValueError, match="IDENTIFIER_BOUNDS"):
        capture.decode_instance_registry(struct.pack("<I", 100), bytes(32))


def test_registry_journal_recovery_consumes_binary_sources(tmp_path):
    import json
    from test_isaac_journal_recovery import fixture, pin
    from datafarm.adapters.render.isaac.journal_recovery import recover_observation_capture
    args = fixture(tmp_path)
    store = args["store"]
    info, _, _ = registry_fixture(store)
    # Fixture IDs follow the actual same-ID registry, with invisible target and visible robot.
    import struct
    paths = capture.entity_prim_paths(args["graph"])
    blobs = [paths["object.a"].encode(), paths["robot"].encode()]
    stable = (struct.pack("<6I", 1, 0, 0, 0, len(blobs[0]), 48)
              + struct.pack("<6I", 2, 0, 0, 0, len(blobs[1]), 48 + len(blobs[0]))
              + b"".join(blobs) + struct.pack("<I", 2))
    entry = info["instance_registry"]["buffers"]["StableIdMapPtr"]
    entry.update(ref=store.put_bytes(capture.REGISTRY_KIND, stable,
                                   media_type=capture.REGISTRY_MEDIA).to_dict(), size_bytes=len(stable))
    info["instance_registry"]["idToLabels"] = {"0": "BACKGROUND", "1": "UNLABELLED",
                                              "2": paths["object.a"], "3": paths["robot"]}
    info["idToLabels"] = {"0": "BACKGROUND", "3": paths["robot"]}
    native_ref = store.put_bytes("render.native-segmentation-info", json.dumps(info).encode(),
        media_type="application/vnd.datafarm.native-renderer-info+json").to_dict()
    buf = BytesIO()
    labels = np.full((4, 4), 3, dtype=np.uint32)
    np.save(buf, labels, allow_pickle=False)
    seg = store.put_bytes("render.instance-labels", buf.getvalue(), media_type="application/x-npy").to_dict()
    mapping, background, reasons = capture.native_mapping(capture.registry_mapping_info(info), paths, labels)
    assert not reasons
    for journal in args["journal_dir"].glob("frame-*.json"):
        row = json.loads(journal.read_text())
        row.update(native_info=native_ref, segmentation={"ref": seg}, native_mapping={
            "labels": mapping, "background_ids": background, "reliable": True, "reason_codes": []})
        journal.write_text(json.dumps(row))
    pin(args)  # Synthetic fixture only; never repin actual evidence.
    result = recover_observation_capture(**args)
    assert result["capture_ref"]


def test_live_registry_reads_same_render_product_and_publishes_snapshots(tmp_path, monkeypatch):
    import ctypes
    import types
    store = ArtifactStore(tmp_path / "store")
    info, _, decoders = registry_fixture(store)
    memory = {}
    for name, entry in info["instance_registry"]["buffers"].items():
        memory[name] = ctypes.create_string_buffer(store.load_bytes(ArtifactRef.from_dict(entry["ref"])))
    calls = []
    class Native:
        @staticmethod
        def Get():
            return Native()
        def get_node_attributes(self, template, attributes, rp):
            calls.append((template, attributes, rp))
            return {"outputs:dataPtr": ctypes.addressof(memory[template]),
                    "outputs:bufferSize": info["instance_registry"]["buffers"][template]["size_bytes"],
                    "outputs:cudaDeviceIndex": -1}
    module = types.ModuleType("omni.syntheticdata")
    module.SyntheticData = Native
    monkeypatch.setitem(sys.modules, "omni.syntheticdata", module)
    monkeypatch.setattr(capture, "_registry_decoders", lambda: decoders)
    camera = SimpleNamespace(_render_data=SimpleNamespace(render_product=SimpleNamespace(path="/Render/SameFrame")))
    def publish(kind, raw, media):
        return store.put_bytes(kind, raw, media_type=media).to_dict()
    result = capture.capture_instance_registry(camera, publish)
    assert result["idToLabels"] == info["instance_registry"]["idToLabels"]
    assert all(c[2] == "/Render/SameFrame" for c in calls)
    assert [c[0] for c in calls] == ["StableIdMapPtr", "StableIdSemanticIdMapPtr"]
    assert len(result["buffers"]) == 2


def test_live_registry_unavailable_does_not_invent_mapping(monkeypatch):
    camera = SimpleNamespace()
    assert capture.capture_instance_registry(camera, lambda *args: pytest.fail("no bytes to publish")) is None


@pytest.mark.parametrize("pairs", [[((99, 0, 0, 0), 2), ((2, 0, 0, 0), 3)],
                                    [((1, 0, 0, 0), 2), ((1, 0, 0, 0), 3)]])
def test_registry_unknown_or_duplicate_stable_identity_is_rejected(tmp_path, pairs):
    store = ArtifactStore(tmp_path / "store")
    info, _, decoders = registry_fixture(store)
    buffers = info["instance_registry"]["buffers"]
    raw = [store.load_bytes(ArtifactRef.from_dict(entry["ref"])) for entry in buffers.values()]
    import struct
    raw[1] = b"".join(struct.pack("<8I", *key, semantic, 0, 0, 0) for key, semantic in pairs)
    with pytest.raises(ValueError, match="STABLE_ID_INVALID"):
        capture.decode_instance_registry(*raw, decoders=(decoders[0], lambda buf: pairs))


def test_registry_duplicate_numeric_raw_ids_are_rejected(tmp_path):
    info, paths, _ = registry_fixture(ArtifactStore(tmp_path / "store"))
    info["idToLabels"].update({"2": paths["object.a"], "02": paths["object.a"]})
    with pytest.raises(ValueError, match="INVALID_OR_DUPLICATE"):
        capture.registry_mapping_info(info)


@pytest.mark.parametrize("offset,length", [(24, 100), (25, 1), (100, 0)])
def test_registry_identifier_label_offsets_are_bounded(offset, length):
    import struct
    stable = struct.pack("<6I", 1, 0, 0, 0, length, offset) + b"x" + struct.pack("<I", 1)
    with pytest.raises(ValueError, match="BOUNDS_INVALID"):
        capture.decode_instance_registry(stable, bytes(32))


def test_registry_duplicate_identical_identifier_entries_are_native_declarations():
    import struct
    stable = (struct.pack("<6I", 1, 0, 0, 0, 2, 48) * 2 + b"/A" + struct.pack("<I", 2))
    instances = struct.pack("<8I", 1, 0, 0, 0, 2, 0, 0, 0)
    assert capture.decode_instance_registry(stable, instances)["2"] == "/A"


def test_registry_conflicting_duplicate_identifier_entries_rejected():
    import struct
    stable = (struct.pack("<6I", 1, 0, 0, 0, 2, 48)
              + struct.pack("<6I", 1, 0, 0, 0, 2, 50) + b"/A/Z" + struct.pack("<I", 2))
    with pytest.raises(ValueError, match="IDENTIFIER_PATH_CONFLICT"):
        capture.decode_instance_registry(stable, bytes(32))


def test_native_zero_length_identifier_offset_zero_matches_official_layout():
    import struct
    # Native placeholder + real path; the instance table references only real ID.
    stable = (struct.pack("<6I", 0, 0, 0, 0, 0, 0)
              + struct.pack("<6I", 1, 0, 0, 0, 2, 48) + b"/A" + struct.pack("<I", 2))
    assert capture._decode_registry_paths(np.frombuffer(stable, dtype=np.uint8)) == {
        (0, 0, 0, 0): "", (1, 0, 0, 0): "/A"}
    instances = struct.pack("<8I", 1, 0, 0, 0, 2, 0, 0, 0)
    assert capture.decode_instance_registry(stable, instances)["2"] == "/A"


def test_identifier_offsets_use_buffer_base_not_label_region():
    import struct
    stable = struct.pack("<6I", 1, 0, 0, 0, 2, 24) + b"/A" + struct.pack("<I", 1)
    instances = struct.pack("<8I", 1, 0, 0, 0, 2, 0, 0, 0)
    assert capture.decode_instance_registry(stable, instances)["2"] == "/A"


def test_registry_empty_stable_table_cannot_label_instance():
    with pytest.raises(ValueError, match="STABLE_ID_INVALID"):
        capture.decode_instance_registry(bytes(4), bytes(32))


def test_official_instance_decoder_disagreement_is_rejected(tmp_path):
    store = ArtifactStore(tmp_path / "store")
    info, _, decoders = registry_fixture(store)
    raw = [store.load_bytes(ArtifactRef.from_dict(entry["ref"]))
           for entry in info["instance_registry"]["buffers"].values()]
    with pytest.raises(ValueError, match="INSTANCE_DECODE_MISMATCH"):
        capture.decode_instance_registry(*raw, decoders=(decoders[0], lambda buf: []))


@pytest.mark.parametrize("device", [None, 0, 1])
def test_registry_nonhost_or_unconfirmed_pointer_not_dereferenced(device, monkeypatch):
    import ctypes
    monkeypatch.setattr(ctypes, "string_at", lambda *args: pytest.fail("nonhost dereference"))
    with pytest.raises(ValueError, match="HOST_POINTER_UNCONFIRMED"):
        capture.copy_registry_host_buffer({"outputs:dataPtr": 1, "outputs:bufferSize": 32,
                                          "outputs:cudaDeviceIndex": device})


@pytest.mark.parametrize("paths", [("/World/ObjectTable/mesh_00", "/World/ObjectTable/mesh_00/opaque__plastic__black_a"),
                                  ("/World/ObjectTable/mesh_00/opaque__plastic__black_a", "/World/ObjectTable/mesh_00")])
def test_registry_native_parent_material_alias_follows_official_last_entry(paths):
    import struct
    encoded = [path.encode() for path in paths]
    stable_id = (2598161775, 121397373, 1387644653, 0)
    stable = (struct.pack("<6I", *stable_id, len(encoded[0]), 48)
              + struct.pack("<6I", *stable_id, len(encoded[1]), 48 + len(encoded[0]))
              + b"".join(encoded) + struct.pack("<I", 2))
    instances = struct.pack("<8I", *stable_id, 2, 0, 0, 0)
    def official_paths(buf):
        return {stable_id: paths[-1]}
    def official_instances(buf):
        return [(stable_id, 2)]
    decoded = capture.decode_instance_registry(stable, instances,
        decoders=(official_paths, official_instances))
    assert decoded["2"] == paths[-1]
    entries, _, reasons = capture.native_mapping({"idToLabels": decoded},
        {"table": "/World/ObjectTable"}, np.full((2, 2), 2, dtype=np.uint32))
    assert reasons == [] and {"object_id": 2, "entity_id": "table"} in entries


@pytest.mark.parametrize("paths", [("/World/A", "/World/AB"), ("/World/A/mesh", "/World/B/material"),
                                  ("/World/A/mesh/a", "/World/A/mesh/b")])
def test_registry_duplicate_foreign_or_sibling_paths_are_not_aliases(paths):
    import struct
    encoded = [path.encode() for path in paths]
    stable = (struct.pack("<6I", 1, 0, 0, 0, len(encoded[0]), 48)
              + struct.pack("<6I", 1, 0, 0, 0, len(encoded[1]), 48 + len(encoded[0]))
              + b"".join(encoded) + struct.pack("<I", 2))
    with pytest.raises(ValueError, match="IDENTIFIER_PATH_CONFLICT"):
        capture.decode_instance_registry(stable, bytes(32))


def test_registry_alias_chain_cannot_bridge_siblings_via_parent():
    import struct
    paths = [b"/World/A/a", b"/World/A", b"/World/A/b"]
    offset = 72
    entries = []
    for path in paths:
        entries.append(struct.pack("<6I", 1, 0, 0, 0, len(path), offset))
        offset += len(path)
    stable = b"".join(entries + paths) + struct.pack("<I", 3)
    with pytest.raises(ValueError, match="IDENTIFIER_PATH_CONFLICT"):
        capture.decode_instance_registry(stable, bytes(32))


def test_registry_retains_alias_order_and_selected_leaf():
    import struct
    stable = (struct.pack("<6I", 1, 0, 0, 0, 2, 48)
              + struct.pack("<6I", 1, 0, 0, 0, 4, 50) + b"/A/A/b" + struct.pack("<I", 2))
    aliases = []
    decoded = capture._decode_registry_paths(np.frombuffer(stable, dtype=np.uint8), aliases=aliases)
    assert decoded[(1, 0, 0, 0)] == "/A/b"
    assert aliases == [{"stable_id": [1, 0, 0, 0], "paths_in_native_order": ["/A", "/A/b"],
                        "selected_path": "/A/b"}]
