"""CPU contract tests with real ArtifactStore, PNG, H.264 and HDF5 bytes.

These fixtures do not run a simulator or qualify physical/visual task success.
"""
from copy import deepcopy
from io import BytesIO
import json
import shutil
from types import SimpleNamespace

import pytest

from b_contract_fixtures import SETUP, state
from datafarm.adapters.export.hdf5_episode import write_episode_hdf5
from datafarm.adapters.export.hdf5_frames import load_streams, write_frames
from datafarm.expert.episode import EpisodeRecorder
from datafarm.ir import render_spec
from datafarm.kernel.artifacts import ArtifactDocument, ArtifactRef
from datafarm.kernel.store import ArtifactIntegrityError, ArtifactStore
from datafarm.render import plan, terminal_capture
from test_render_isaac_plan import IDENTITY, graph


@pytest.fixture
def case_factory(tmp_path):
    np = pytest.importorskip("numpy")
    pytest.importorskip("h5py")
    image_module = pytest.importorskip("PIL.Image")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("real H.264 export fixtures require ffmpeg and ffprobe")
    from datafarm.adapters.render.isaac.video import Encoder

    def build(engine="isaac_rtx", *, count=2, mixed_fps=True, raw=True, variants=1, sync=False, last=12):
        store = ArtifactStore(tmp_path / "store")
        scene = graph()
        template = deepcopy(scene["cameras"][0])
        scene["cameras"] = []
        views = []
        for index in range(count):
            view = {"view_id": f"observer{index}", "fps": 60 if mixed_fps and index else 30}
            calibration = {"fx": 12 + index, "fy": 13 + index, "cx": 7, "cy": 5,
                           "width": 16 + index * 8, "height": 12 + index * 4}
            if index == 1:
                view.update(kind="virtual", pose=deepcopy(IDENTITY), intrinsics=calibration)
            else:
                cid = "camera.overhead" if index == 0 else f"camera.side{index}"
                scene["cameras"].append({**deepcopy(template), "camera_id": cid, "intrinsics": calibration})
                view.update(kind="physical", camera_id=cid)
            if sync:
                view["sync_group"] = "rig.main"
            views.append(view)
        scene_ref = store.put_json("ir.scene-graph", scene).to_dict()
        recorder = EpisodeRecorder({**deepcopy(SETUP), "scene_ref": scene_ref, "control_dt_s": 1 / 120},
                                   max_steps=20, max_bytes=200000)
        recorder.initial(state(0))
        for step in range(1, last + 1):
            recorder.input({"joint": step / 100}, {"joint": step / 100}, {"call_id": "cpu-fixture"})
            recorder.measured({**state(step), "time_s": step / 120})
        episode = recorder.finish("completed", "CPU_CAMERA_FIXTURE_ONLY")
        episode_ref = store.put_document(recorder.document(episode, created_at="2026-12-10T00:00:00Z")).to_dict()
        spec = {"schema": render_spec.SCHEMA, "engine": engine, "episode": episode_ref,
                "scene_graph": scene_ref, "views": views, "materials": [],
                "lights": [{"light_id": "light.main", "type": "dome", "intensity": 1000,
                            "color_temperature": 6500}] if engine == "isaac_rtx" else [],
                "variants": [{"variant_id": f"{view['view_id']}.v{v}", "view": view["view_id"],
                              "material_set": [], "light_set": ["light.main"] if engine == "isaac_rtx" else []}
                             for view in views for v in range(variants)],
                "output": {"format": "mp4", "codec": "h264", "crf": 37}}
        render_spec.validate(spec, scene)
        spec_ref = store.put_json("ir.render-spec", spec).to_dict()
        streams, frame_map, pixels = [], {}, {}
        for variant in spec["variants"]:
            name, vid = variant["variant_id"], variant["view"]
            view = next(view for view in views if view["view_id"] == vid)
            calibration = plan.view_intrinsics(spec, scene, vid)
            grid = render_spec.frame_steps(list(range(last + 1)), view["fps"])
            encoder = Encoder(tmp_path / f"{name}.mp4", width=calibration["width"],
                              height=calibration["height"], fps=view["fps"], crf=37)
            arrays, raw_refs = [], []
            for index, step in enumerate(grid):
                # Fine RGB detail intentionally differs from lossy YUV420 H.264.
                image = ((np.arange(calibration["height"] * calibration["width"] * 3).reshape(
                    calibration["height"], calibration["width"], 3) * 17 + step * 13) % 256).astype(np.uint8)
                arrays.append(image)
                encoder.write(image)
                buffer = BytesIO()
                image_module.fromarray(image).save(buffer, format="PNG")
                raw_refs.append(store.put_bytes("render.rgb", buffer.getvalue(), media_type="image/png").to_dict())
            pixels[name] = np.stack(arrays)
            stream = {"variant_id": name, "view_id": vid, "camera_id": plan.stream_camera_id(spec, vid),
                      "video": store.put_bytes("render.video", encoder.close(), media_type="video/mp4").to_dict(),
                      "intrinsics": store.put_json("camera.intrinsics", calibration).to_dict(),
                      "extrinsics": store.put_json("camera.extrinsics", {"convention": "opencv", "frames": [
                          {"frame_index": i, "control_step": step,
                           "T_world_camera": {**deepcopy(IDENTITY), "position_m": [i / 10, 0, 1]}}
                          for i, step in enumerate(grid)]}).to_dict(), "frame_count": len(grid)}
            if raw:
                stream["rgb_frames"] = raw_refs
            streams.append(stream)
            frame_map[name] = [{"frame_index": i, "control_step": step, "status": "ok"}
                               for i, step in enumerate(grid)]
        versions = {"isaac_rtx": {"isaac_sim": "cpu-fixture", "isaac_lab": "cpu-fixture"},
                    "mujoco_native": {"mujoco": "cpu-fixture"},
                    "newton_warp": {"newton": "cpu-fixture", "isaac_lab": "cpu-fixture"}}[engine]
        manifest = plan.manifest(spec_ref=spec_ref, spec=spec, streams=streams, frames=frame_map,
                                 engine=versions, playback={"status": "verified", "max_position_error_m": 0,
                                     "max_joint_error": 0, "tolerance_m": .001, "notes": "CPU fixture only"})
        if engine == "mujoco_native":
            event, origin = terminal_capture.source_event(episode)
            rows = []
            for stream in streams:
                calibration = store.load(ArtifactRef.from_dict(stream["intrinsics"]))
                name = stream["variant_id"]
                rows.append(terminal_capture.capture_view(event, stream["camera_id"], name,
                    stream["intrinsics"], calibration, ["rgb"],
                    lambda name=name: ({"rgb": pixels[name][-1]}, deepcopy(IDENTITY)), store))
            manifest["terminal_capture"] = terminal_capture.receipt(event=event, origin=origin,
                episode_ref=episode_ref, scene_ref=scene_ref, spec_ref=spec_ref, views=rows,
                encode_complete=True, write_complete=True)
        return SimpleNamespace(store=store, episode=episode, episode_ref=episode_ref, scene=scene,
                               spec=spec, manifest=manifest, pixels=pixels, output=tmp_path / "episode.h5")
    return build


def export(case, **kwargs):
    manifest_ref = case.store.put_json("ir.render-manifest", case.manifest).to_dict()
    return write_episode_hdf5(case.episode, case.output, episode_ref=case.episode_ref,
                             store=case.store, render_manifest_ref=manifest_ref, **kwargs)


@pytest.mark.parametrize("engine", ["isaac_rtx", "mujoco_native", "newton_warp"])
@pytest.mark.parametrize("count", [1, 2, 3])
def test_dynamic_cameras_raw_pixels_and_independent_clocks(case_factory, engine, count):
    import h5py
    import numpy as np
    case = case_factory(engine, count=count)
    report = export(case)
    with h5py.File(case.output, "r") as handle:
        expected_ids = {s["camera_id"] for s in case.manifest["streams"]}
        assert set(handle["frames"]) == expected_ids
        assert len(handle["state/control_step"]) == 13
        assert len(handle["action/interval_steps"]) == 12
        for stream in case.manifest["streams"]:
            group = handle[f"frames/{stream['camera_id']}/{stream['variant_id']}"]
            view = next(v for v in case.spec["views"] if v["view_id"] == stream["view_id"])
            steps = render_spec.frame_steps(list(range(13)), view["fps"])
            assert group["control_step"][:].tolist() == steps
            assert group["frame_index"][:].tolist() == list(range(len(steps)))
            assert group["action_interval_steps"][:].tolist() == [[a, b] for a, b in zip(steps, steps[1:])]
            np.testing.assert_array_equal(group["time_s"][:], handle["state/time_s"][steps])
            np.testing.assert_array_equal(group["rgb"][:], case.pixels[stream["variant_id"]])
            assert group.attrs["fps"] == view["fps"]
            assert group.attrs["view_id"] == view["view_id"] and group.attrs["camera_kind"] == view["kind"]
            assert group.attrs["sync_group"] == ""
            assert group.attrs["rgb_source"] == "raw_png"
            assert group.attrs["rgb_fidelity"] == "exact_source_pixels"
            assert [json.loads(ref) for ref in group["rgb_frame_refs"].asstr()[:]] == stream["rgb_frames"]
            assert dict(group["intrinsics"].attrs) == case.store.load(ArtifactRef.from_dict(stream["intrinsics"]))
            assert report["datasets"][group["rgb"].name.lstrip("/")] == list(case.pixels[stream["variant_id"]].shape)
            if engine == "mujoco_native":
                assert group["terminal/control_step"][()] == 12
                np.testing.assert_array_equal(group["terminal/rgb"][:], case.pixels[stream["variant_id"]][-1])
        assert set(json.loads(handle["meta"].attrs["camera_rgb_sources"]).values()) == {"raw_png"}


@pytest.mark.parametrize("engine", ["isaac_rtx", "mujoco_native"])
def test_legacy_video_remains_compatible_and_explicitly_lossy(case_factory, engine):
    import h5py
    import numpy as np
    case = case_factory(engine, raw=False)
    export(case)
    with h5py.File(case.output, "r") as handle:
        for stream in case.manifest["streams"]:
            group = handle[f"frames/{stream['camera_id']}/{stream['variant_id']}"]
            assert group.attrs["rgb_source"] == "legacy_decoded_mp4"
            assert group.attrs["rgb_fidelity"] == "lossy_video_decode"
            assert "rgb_frame_refs" not in group
            assert not np.array_equal(group["rgb"][:], case.pixels[stream["variant_id"]])


@pytest.mark.parametrize("selector", ["camera", "variant", "both"])
def test_camera_or_variant_subset(case_factory, selector):
    import h5py
    case = case_factory(count=3)
    stream = case.manifest["streams"][1]
    kwargs = {}
    if selector in ("camera", "both"):
        kwargs["camera_ids"] = [stream["camera_id"]]
    if selector in ("variant", "both"):
        kwargs["variants"] = [stream["variant_id"]]
    export(case, **kwargs)
    with h5py.File(case.output, "r") as handle:
        assert set(handle["frames"]) == {"view.observer1"}


@pytest.mark.parametrize("selector", ["default", "camera", "two_variants"])
def test_ambiguous_variants_rejected_then_explicit_choice_succeeds(case_factory, selector):
    import h5py
    case = case_factory(count=1, variants=2)
    kwargs = {"camera_ids": ["camera.overhead"]} if selector == "camera" else {}
    if selector == "two_variants":
        kwargs["variants"] = [s["variant_id"] for s in case.manifest["streams"]]
    with pytest.raises(ValueError, match="exactly one render variant per camera"):
        export(case, **kwargs)
    assert not case.output.exists()
    chosen = case.manifest["streams"][1]
    export(case, camera_ids=["camera.overhead"], variants=[chosen["variant_id"]])
    with h5py.File(case.output, "r") as handle:
        assert set(handle["frames/camera.overhead"]) == {chosen["variant_id"]}


@pytest.mark.parametrize("kwargs", [
    {"camera_ids": ["camera.missing"]}, {"variants": ["missing.v0"]},
    {"camera_ids": ["camera.overhead", "camera.overhead"]},
    {"variants": ["observer0.v0", "observer0.v0"]}, {"camera_ids": "camera.overhead"},
    {"variants": "observer0.v0"}, {"camera_ids": ["../escape"]},
    {"variants": ["observer1.v0"], "camera_ids": ["camera.overhead"]},
])
def test_missing_duplicate_illegal_and_conflicting_selection(case_factory, kwargs):
    case = case_factory()
    with pytest.raises(ValueError):
        export(case, **kwargs)
    assert not case.output.exists() and not list(case.output.parent.glob("*.partial"))


@pytest.mark.parametrize("engine", ["isaac_rtx", "mujoco_native"])
def test_explicit_group_accepts_equal_clocks_and_echo(case_factory, engine):
    import h5py
    case = case_factory(engine, mixed_fps=False, sync=True)
    for stream in case.manifest["streams"]:
        stream["sync_group"] = "rig.main"
    export(case)
    with h5py.File(case.output, "r") as handle:
        assert set(json.loads(handle["meta"].attrs["camera_sync_groups"]).values()) == {"rig.main"}
        for stream in case.manifest["streams"]:
            assert handle[f"frames/{stream['camera_id']}/{stream['variant_id']}"].attrs["sync_group"] == "rig.main"


def test_groups_are_independent_and_manifest_cannot_add_or_change_group(case_factory):
    case = case_factory()
    for index, view in enumerate(case.spec["views"]):
        view["sync_group"] = f"rig.{index}"
    case.manifest["render_spec"] = case.store.put_json("ir.render-spec", case.spec).to_dict()
    render_spec.validate(case.spec, case.scene)
    render_spec.validate_manifest(case.manifest, case.spec)
    case.manifest["streams"][0]["sync_group"] = "rig.other"
    with pytest.raises(ValueError, match="sync_group differs"):
        export(case)


@pytest.mark.parametrize("bad_group", [None, "", True, "../rig"])
def test_invalid_group_identifier(case_factory, bad_group):
    case = case_factory()
    case.spec["views"][0]["sync_group"] = bad_group
    with pytest.raises(ValueError, match="sync_group"):
        render_spec.validate(case.spec, case.scene)


def test_explicit_group_rejects_different_fps_and_partial_grid(case_factory):
    case = case_factory()
    for view in case.spec["views"]:
        view["sync_group"] = "rig.main"
    with pytest.raises(ValueError, match="identical fps"):
        render_spec.validate(case.spec, case.scene)
    case = case_factory(mixed_fps=False, sync=True)
    short = case.manifest["streams"][1]
    short["frame_count"] -= 1
    short["rgb_frames"].pop()
    case.manifest["frame_map"] = [f for f in case.manifest["frame_map"]
                                 if not (f["variant_id"] == short["variant_id"] and f["frame_index"] == 3)]
    with pytest.raises(ValueError, match="not synchronized"):
        export(case)
    assert not case.output.exists()


def test_write_frames_rechecks_sync_before_writing(case_factory):
    import h5py
    case = case_factory(mixed_fps=False, sync=True)
    manifest_ref = case.store.put_json("ir.render-manifest", case.manifest).to_dict()
    streams = load_streams(case.store, case.episode, case.episode_ref, manifest_ref)
    streams[1][1].pop()
    with h5py.File(case.output, "w") as handle:
        with pytest.raises(ValueError, match="not synchronized"):
            write_frames(handle, case.store, streams, case.episode["state_trace"])
        assert "frames" not in handle


@pytest.mark.parametrize("fault", ["raw_count", "raw_type", "raw_size", "raw_mode", "raw_bytes", "raw_digest",
    "video_digest", "video_count", "intrinsics", "extrinsics", "episode_payload", "camera", "duplicate_stream",
    "missing_stream", "illegal_view", "frame_index", "frame_step"])
def test_source_and_stream_faults_never_publish(case_factory, fault):
    from PIL import Image
    import numpy as np
    case = case_factory()
    stream = case.manifest["streams"][0]
    if fault == "raw_count":
        stream["rgb_frames"].pop()
    elif fault == "raw_type":
        stream["rgb_frames"][0] = stream["video"]
    elif fault in ("raw_size", "raw_mode", "raw_bytes"):
        buffer = BytesIO()
        if fault == "raw_bytes":
            buffer.write(b"invalid PNG bytes")
        else:
            Image.fromarray(np.zeros((4, 4, 3) if fault == "raw_size" else (12, 16), np.uint8)).save(buffer, format="PNG")
        stream["rgb_frames"][0] = case.store.put_bytes("render.rgb", buffer.getvalue(), media_type="image/png").to_dict()
    elif fault in ("raw_digest", "video_digest"):
        reference = stream["rgb_frames"][0] if fault == "raw_digest" else stream["video"]
        case.store._path(reference["sha256"], reference["media_type"]).write_bytes(b"tampered source")
    elif fault == "video_count":
        from datafarm.adapters.render.isaac.video import Encoder
        encoder = Encoder(case.output.parent / "short.mp4", width=16, height=12, fps=30, crf=37)
        encoder.write(case.pixels[stream["variant_id"]][0])
        stream["video"] = case.store.put_bytes("render.video", encoder.close(), media_type="video/mp4").to_dict()
        for frame in case.manifest["frame_map"]:
            if frame["variant_id"] == stream["variant_id"]:
                frame["image"] = stream["video"]
    elif fault == "intrinsics":
        calibration = case.store.load(ArtifactRef.from_dict(stream["intrinsics"]))
        calibration["fx"] += 1
        stream["intrinsics"] = case.store.put_json("camera.intrinsics", calibration).to_dict()
        for frame in case.manifest["frame_map"]:
            if frame["variant_id"] == stream["variant_id"]:
                frame["intrinsics"] = stream["intrinsics"]
    elif fault == "extrinsics":
        poses = case.store.load(ArtifactRef.from_dict(stream["extrinsics"]))
        poses["frames"][1]["control_step"] += 1
        stream["extrinsics"] = case.store.put_json("camera.extrinsics", poses).to_dict()
        for frame in case.manifest["frame_map"]:
            if frame["variant_id"] == stream["variant_id"]:
                frame["extrinsics"] = stream["extrinsics"]
    elif fault == "episode_payload":
        case.episode["actions"][0]["applied_joint_targets"]["joint"] += .01
    elif fault == "camera":
        stream["camera_id"] = "camera.fake"
        for frame in case.manifest["frame_map"]:
            if frame["variant_id"] == stream["variant_id"]:
                frame["camera_id"] = stream["camera_id"]
    elif fault == "duplicate_stream":
        case.manifest["streams"].append(deepcopy(stream))
    elif fault == "missing_stream":
        case.manifest["streams"].pop(0)
        case.manifest["frame_map"] = [f for f in case.manifest["frame_map"] if f["variant_id"] != stream["variant_id"]]
    elif fault == "illegal_view":
        stream["view_id"] = "../observer"
    elif fault == "frame_index":
        case.manifest["frame_map"][0]["frame_index"] = False
    else:
        case.manifest["frame_map"][0]["control_step"] = False
    with pytest.raises((ValueError, ArtifactIntegrityError, OSError)):
        export(case)
    assert not case.output.exists() and not list(case.output.parent.glob("*.partial"))


def test_state_only_export_rejects_camera_selection(case_factory):
    case = case_factory(count=1)
    with pytest.raises(ValueError, match="require a RenderManifest"):
        write_episode_hdf5(case.episode, case.output, camera_ids=["camera.overhead"])


@pytest.mark.parametrize("fault", ["scene_duplicate", "identity_collision", "empty_streams", "unknown_stream",
    "unselected_raw_count", "frame_missing", "video_fps", "video_size", "unbound_group"])
def test_additional_identity_coverage_and_video_checks(case_factory, fault):
    case = case_factory()
    stream = case.manifest["streams"][0]
    if fault == "scene_duplicate":
        case.scene["cameras"].append(deepcopy(case.scene["cameras"][0]))
        with pytest.raises(ValueError, match="duplicate camera_id"):
            render_spec.validate(case.spec, case.scene)
        return
    if fault == "identity_collision":
        # A physical ID and virtual derived ID can collide; never overwrite one.
        scene = case.scene
        scene["cameras"][0]["camera_id"] = "view.observer1"
        case.spec["views"][0]["camera_id"] = "view.observer1"
        scene_ref = case.store.put_json("ir.scene-graph", scene).to_dict()
        case.episode["setup"]["scene_ref"] = scene_ref
        doc = case.store.document(ArtifactRef.from_dict(case.episode_ref)).to_dict()
        doc["payload"] = case.episode
        case.episode_ref = case.store.put_document(
            ArtifactDocument.from_dict(doc)).to_dict()
        case.spec.update(episode=case.episode_ref, scene_graph=scene_ref)
        case.manifest.update(episode=case.episode_ref, scene_graph=scene_ref)
        case.manifest["render_spec"] = case.store.put_json("ir.render-spec", case.spec).to_dict()
        stream["camera_id"] = "view.observer1"
        for frame in case.manifest["frame_map"]:
            if frame["variant_id"] == stream["variant_id"]:
                frame["camera_id"] = stream["camera_id"]
    elif fault == "empty_streams":
        case.manifest["streams"] = []
        case.manifest["frame_map"] = []
    elif fault == "unknown_stream":
        new = deepcopy(stream)
        new["variant_id"] = "unexpected.v0"
        case.manifest["streams"].append(new)
        case.manifest["frame_map"].extend({**frame, "variant_id": new["variant_id"]}
            for frame in list(case.manifest["frame_map"]) if frame["variant_id"] == stream["variant_id"])
    elif fault == "unselected_raw_count":
        case.manifest["streams"][1]["rgb_frames"].pop()
    elif fault == "frame_missing":
        case.manifest["frame_map"][0].update(status="missing", reason="missing source frame")
    elif fault in ("video_fps", "video_size"):
        import numpy as np
        from datafarm.adapters.render.isaac.video import Encoder
        width = 24 if fault == "video_size" else 16
        encoder = Encoder(case.output.parent / "mismatch.mp4", width=width, height=12,
                          fps=60 if fault == "video_fps" else 30, crf=37)
        for _ in range(stream["frame_count"]):
            encoder.write(np.zeros((12, width, 3), np.uint8))
        stream["video"] = case.store.put_bytes("render.video", encoder.close(), media_type="video/mp4").to_dict()
        for frame in case.manifest["frame_map"]:
            if frame["variant_id"] == stream["variant_id"]:
                frame["image"] = stream["video"]
    else:
        stream["sync_group"] = "rig.invented"
    with pytest.raises(ValueError):
        export(case, variants=[stream["variant_id"]] if fault == "unselected_raw_count" else ())
    assert not case.output.exists() and not list(case.output.parent.glob("*.partial"))


def test_raw_and_legacy_streams_can_coexist(case_factory):
    import h5py
    import numpy as np
    case = case_factory()
    case.manifest["streams"][1].pop("rgb_frames")
    export(case)
    with h5py.File(case.output, "r") as handle:
        source_map = json.loads(handle["meta"].attrs["camera_rgb_sources"])
        assert source_map == {"camera.overhead": "raw_png", "view.observer1": "legacy_decoded_mp4"}
        raw = handle["frames/camera.overhead/observer0.v0/rgb"][:]
        np.testing.assert_array_equal(raw, case.pixels["observer0.v0"])


def test_raw_refs_identical_pixels_are_not_a_missing_frame_heuristic(case_factory):
    import h5py
    import numpy as np
    case = case_factory(count=1)
    stream = case.manifest["streams"][0]
    stream["rgb_frames"] = [stream["rgb_frames"][0]] * stream["frame_count"]
    export(case)
    with h5py.File(case.output, "r") as handle:
        group = handle["frames/camera.overhead/observer0.v0"]
        for image in group["rgb"][:]:
            np.testing.assert_array_equal(image, case.pixels["observer0.v0"][0])
        assert len(group["control_step"]) == stream["frame_count"]


@pytest.mark.parametrize("engine", ["isaac_rtx", "mujoco_native"])
def test_single_initial_frame_preserves_zero_action_episode(case_factory, engine):
    import h5py
    import numpy as np
    case = case_factory(engine, count=1, last=0)
    export(case)
    with h5py.File(case.output, "r") as handle:
        group = handle["frames/camera.overhead/observer0.v0"]
        assert group["control_step"][:].tolist() == [0]
        assert group["action_interval_steps"].shape == (0, 2)
        np.testing.assert_array_equal(group["rgb"][:], case.pixels["observer0.v0"])


@pytest.mark.parametrize("bad_list", [None, {}, "not-a-list"])
def test_raw_frame_list_must_be_explicit(case_factory, bad_list):
    case = case_factory(count=1)
    case.manifest["streams"][0]["rgb_frames"] = bad_list
    with pytest.raises(ValueError, match="one raw PNG ref per periodic frame"):
        export(case)
    assert not case.output.exists()
