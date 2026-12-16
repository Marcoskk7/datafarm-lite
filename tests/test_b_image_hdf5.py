"""Exercise the B export with small real MP4s and a synthetic Episode."""
from copy import deepcopy
import json
import shutil

import pytest

from b_contract_fixtures import SETUP, state
from datafarm.adapters.export import hdf5_episode
from datafarm.adapters.render.isaac.video import Encoder
from datafarm.entry import episode_export
from datafarm.expert.episode import EpisodeRecorder
from datafarm.kernel.io import sha256_file
from datafarm.kernel.store import ArtifactStore
from datafarm.render import plan
from test_render_isaac_plan import CONFIG, IDENTITY, graph


@pytest.fixture
def source(tmp_path):
    np = pytest.importorskip("numpy")
    pytest.importorskip("h5py")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("ffmpeg and ffprobe are required for image export")
    store = ArtifactStore(tmp_path / "store")
    scene = graph()
    for camera in scene["cameras"]:
        camera["intrinsics"] = {"fx": 12, "fy": 12, "cx": 8, "cy": 8, "width": 16, "height": 16}
    scene_ref = store.put_json("ir.scene-graph", scene).to_dict()
    setup = {**deepcopy(SETUP), "scene_ref": scene_ref, "control_dt_s": 1 / 120}
    recorder = EpisodeRecorder(setup, max_steps=10, max_bytes=100000)
    recorder.initial(state(0))
    for step in range(1, 10):
        recorder.input({"joint": step / 100}, {"joint": step / 100}, {"call_id": "test"})
        recorder.measured({**state(step), "time_s": step / 120})
    payload = recorder.finish("completed", "TEST_FIXTURE")
    document = recorder.document(payload, created_at="2026-11-30T00:00:00Z")
    episode_ref = store.put_document(document).to_dict()
    spec = plan.build_spec(
        render={"engine": "isaac_rtx", "views": ["head", "left_wrist"], "materials": 1, "lights": 1},
        scene_graph=scene, scene_graph_ref=scene_ref, episode_ref=episode_ref, config=CONFIG, fps=30,
    )
    spec_ref = store.put_json("ir.render-spec", spec).to_dict()
    streams, frame_map = [], {}
    for camera_index, variant in enumerate(spec["variants"]):
        name = variant["variant_id"]
        camera = plan.stream_camera_id(spec, variant["view"])
        encoder = Encoder(tmp_path / f"{name}.mp4", width=16, height=16, fps=30, crf=18)
        for gray in (40, 90, 150):
            encoder.write(np.full((16, 16, 3), gray + 10 * camera_index, dtype=np.uint8))
        video = store.put_bytes("render.video", encoder.close(), media_type="video/mp4").to_dict()
        intrinsics = store.put_json("camera.intrinsics", plan.view_intrinsics(spec, scene, variant["view"])).to_dict()
        extrinsics = store.put_json("camera.extrinsics", {"convention": "opencv", "frames": [
            {"frame_index": index, "control_step": step,
             "T_world_camera": {**IDENTITY, "position_m": [camera_index, index / 10, 1]}}
            for index, step in enumerate((0, 4, 8))
        ]}).to_dict()
        streams.append({"variant_id": name, "view_id": variant["view"], "camera_id": camera,
                        "video": video, "intrinsics": intrinsics, "extrinsics": extrinsics, "frame_count": 3})
        frame_map[name] = [{"frame_index": i, "control_step": step, "status": "ok"}
                           for i, step in enumerate((0, 4, 8))]
    manifest = plan.manifest(spec_ref=spec_ref, spec=spec, streams=streams, frames=frame_map,
                             engine={"isaac_sim": "fixture", "isaac_lab": "fixture"}, playback={
                                 "status": "verified", "max_position_error_m": 0, "max_joint_error": 0,
                                 "tolerance_m": 0.001, "notes": "synthetic export fixture",
                             })
    return store, episode_ref, manifest


def test_cli_exports_aligned_dual_camera_frames(tmp_path, source):
    import h5py
    import numpy as np

    store, episode_ref, manifest = source
    render_ref = store.put_json("ir.render-manifest", manifest).to_dict()
    episode_file = tmp_path / "episode-ref.json"
    episode_file.write_text(json.dumps({"episode_ref": episode_ref}), encoding="utf-8")
    render_file = tmp_path / "manifest.json"
    render_file.write_text(json.dumps({"render_manifest": render_ref}), encoding="utf-8")
    output = tmp_path / "episode.h5"
    output_manifest = tmp_path / "episode.h5.json"
    assert episode_export.main(["--store", str(store.root), "--episode-ref", str(episode_file),
                                "--render-manifest", str(render_file), "--output", str(output),
                                "--manifest", str(output_manifest)]) == 0
    report = json.loads(output_manifest.read_text(encoding="utf-8"))
    assert report["schema"] == "datafarm.episode-hdf5/2"
    assert report["render_manifest_ref"] == render_ref
    with h5py.File(output, "r") as handle:
        assert json.loads(handle["meta"].attrs["episode_ref"]) == episode_ref
        assert handle["state/control_step"].shape == (10,)
        assert handle["action/interval_steps"].shape == (9, 2)
        np.testing.assert_allclose(handle["action/robots/robot/applied"][:, 0], np.arange(1, 10) / 100)
        for camera_index, stream in enumerate(manifest["streams"]):
            prefix = f"frames/{stream['camera_id']}/{stream['variant_id']}"
            group = handle[prefix]
            assert report["datasets"][f"{prefix}/rgb"] == [3, 16, 16, 3]
            assert group["frame_index"][:].tolist() == [0, 1, 2]
            assert group["control_step"][:].tolist() == [0, 4, 8]
            assert group["action_interval_steps"][:].tolist() == [[0, 4], [4, 8]]
            np.testing.assert_array_equal(group["time_s"][:], handle["state/time_s"][[0, 4, 8]])
            np.testing.assert_allclose(group["T_world_camera"][2], [camera_index, 0.2, 1, 0, 0, 0, 1])
            np.testing.assert_allclose(group["rgb"][:, 8, 8, 0], np.array([40, 90, 150]) + 10 * camera_index, atol=3)


@pytest.mark.parametrize("manifest_failure", ["missing_parent", "destination_race"])
def test_cli_can_retry_after_manifest_failure(tmp_path, source, monkeypatch, manifest_failure):
    store, episode_ref, manifest = source
    episode_file = tmp_path / "episode-ref.json"
    episode_file.write_text(json.dumps(episode_ref), encoding="utf-8")
    render_file = tmp_path / "render-ref.json"
    render_file.write_text(json.dumps(store.put_json("ir.render-manifest", manifest).to_dict()), encoding="utf-8")
    output = tmp_path / "episode.h5"
    output_manifest = tmp_path / "reports" / "episode.json"
    args = ["--store", str(store.root), "--episode-ref", str(episode_file),
            "--render-manifest", str(render_file), "--output", str(output), "--manifest", str(output_manifest)]

    publish_fresh = hdf5_episode._publish_fresh

    def publish_with_competing_manifest(temporary, destination):
        if destination == output_manifest:
            destination.write_text("competing export", encoding="utf-8")
        publish_fresh(temporary, destination)

    with monkeypatch.context() as patch:
        if manifest_failure == "destination_race":
            output_manifest.parent.mkdir()
            patch.setattr(hdf5_episode, "_publish_fresh", publish_with_competing_manifest)
        with pytest.raises(SystemExit) as exc:
            episode_export.main(args)
    assert exc.value.code == 2
    assert not output.exists()
    assert not list(tmp_path.rglob("*.partial"))
    if manifest_failure == "destination_race":
        assert output_manifest.read_text(encoding="utf-8") == "competing export"
        output_manifest.unlink()
    else:
        assert not output_manifest.exists()
        output_manifest.parent.mkdir()

    assert episode_export.main(args) == 0
    report = json.loads(output_manifest.read_text(encoding="utf-8"))
    assert report["sha256"] == sha256_file(output)


@pytest.mark.parametrize("mismatch,reason", [
    ("episode", "episode differs"),
    ("scene", "scene differs"),
    ("frame", "invalid frame 1"),
    ("camera", "streams must cover"),
    ("count", "frame map does not cover"),
    ("decode", "incomplete decode"),
])
def test_image_export_rejects_mismatch_without_publishing(tmp_path, source, mismatch, reason):
    store, episode_ref, manifest = source
    stream = manifest["streams"][0]
    name = stream["variant_id"]
    if mismatch == "episode":
        manifest["episode"]["sha256"] = "0" * 64
    elif mismatch == "scene":
        manifest["scene_graph"]["sha256"] = "0" * 64
    elif mismatch == "frame":
        manifest["frame_map"][1].update(status="missing", reason="fixture missing frame")
    elif mismatch == "camera":
        manifest["streams"].pop(0)
        manifest["frame_map"] = [f for f in manifest["frame_map"] if f["variant_id"] != name]
    elif mismatch == "count":
        stream["frame_count"] = 2
        manifest["frame_map"].pop(2)
    else:
        import numpy as np

        encoder = Encoder(tmp_path / "short.mp4", width=16, height=16, fps=30, crf=18)
        encoder.write(np.zeros((16, 16, 3), dtype=np.uint8))
        stream["video"] = store.put_bytes("render.video", encoder.close(), media_type="video/mp4").to_dict()
        for frame in manifest["frame_map"]:
            if frame["variant_id"] == name:
                frame["image"] = stream["video"]
    render_ref = store.put_json("ir.render-manifest", manifest).to_dict()
    output = tmp_path / "rejected.h5"
    with pytest.raises(ValueError, match=reason):
        episode_export.export_episode(store, episode_ref, output, render_manifest_ref=render_ref)
    assert not output.exists()
    assert not list(tmp_path.glob("*.partial"))



def _native_terminal(store, episode_ref, manifest):
    """Explicit synthetic terminal pixels; does not qualify real renderer behavior."""
    import numpy as np
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.render import terminal_capture as tc
    payload = store.document(ArtifactRef.from_dict(episode_ref)).payload
    event, origin = tc.source_event(payload)
    rows = []
    for stream in manifest["streams"]:
        calibration = store.load(ArtifactRef.from_dict(stream["intrinsics"]))
        row = tc.capture_view(event, stream["camera_id"], stream["variant_id"], stream["intrinsics"],
                              calibration, ["rgb"], lambda: ({"rgb": np.zeros(
                                  (calibration["height"], calibration["width"], 3), np.uint8)}, deepcopy(IDENTITY)), store)
        rows.append(row)
    manifest["terminal_capture"] = tc.receipt(event=event, origin=origin, episode_ref=episode_ref,
        scene_ref=manifest["scene_graph"], spec_ref=manifest["render_spec"], views=rows,
        encode_complete=True, write_complete=True)


def test_native_export_supports_arbitrary_camera_and_single_stream(source, tmp_path):
    from datafarm.adapters.export.hdf5_frames import load_streams
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.ir import render_spec
    store, episode_ref, manifest = source
    spec=store.load(ArtifactRef.from_dict(manifest['render_spec']))
    spec['engine']='mujoco_native'
    spec['views']=spec['views'][:1]
    spec['variants']=spec['variants'][:1]
    spec['variants'][0]['light_set']=[]
    spec_ref=store.put_json('ir.render-spec', spec).to_dict()
    variant=spec['variants'][0]['variant_id']
    manifest['render_spec']=spec_ref
    manifest['engine']={'name':'mujoco_native','mujoco':'3.12.0'}
    manifest['streams']=[s for s in manifest['streams'] if s['variant_id']==variant]
    manifest['frame_map']=[f for f in manifest['frame_map'] if f['variant_id']==variant]
    _native_terminal(store, episode_ref, manifest)
    new_ref=store.put_json('ir.render-manifest',manifest).to_dict()
    episode=store.document(ArtifactRef.from_dict(episode_ref)).payload
    streams=load_streams(store,episode,episode_ref,new_ref)
    assert len(streams)==1 and streams[0][0]['camera_id']=='camera.head'


def test_native_export_keeps_virtual_camera_and_each_sampling_clock(source, tmp_path):
    """Real MP4/HDF5 software fixture; distinct clocks are source-state aligned."""
    import h5py
    import numpy as np
    from datafarm.kernel.artifacts import ArtifactRef
    store, episode_ref, manifest = source
    spec = store.load(ArtifactRef.from_dict(manifest['render_spec']))
    spec['engine'] = 'mujoco_native'
    spec['lights'] = []
    custom = spec['views'][1]
    custom.update(view_id='observer', kind='virtual', pose=deepcopy(IDENTITY),
                  intrinsics={'fx': 12, 'fy': 12, 'cx': 8, 'cy': 8, 'width': 16, 'height': 16}, fps=60)
    custom.pop('camera_id')
    for variant in spec['variants']:
        variant['light_set'] = []
    variant = spec['variants'][1]
    old_variant = variant['variant_id']
    variant.update(view='observer', variant_id='observer.native')
    manifest['render_spec'] = store.put_json('ir.render-spec', spec).to_dict()
    manifest['engine'] = {'name': 'mujoco_native', 'mujoco': '3.12.0'}
    stream = manifest['streams'][1]
    stream.update(view_id='observer', camera_id='view.observer', variant_id=variant['variant_id'], frame_count=5)
    steps = [0, 2, 4, 6, 8]
    encoder = Encoder(tmp_path / 'observer.mp4', width=16, height=16, fps=60, crf=18)
    for gray in [30, 50, 70, 90, 110]:
        encoder.write(np.full((16, 16, 3), gray, dtype=np.uint8))
    stream['video'] = store.put_bytes('render.video', encoder.close(), media_type='video/mp4').to_dict()
    stream['extrinsics'] = store.put_json('camera.extrinsics', {'convention': 'opencv', 'frames': [
        {'frame_index': i, 'control_step': step, 'T_world_camera': deepcopy(IDENTITY)}
        for i, step in enumerate(steps)]}).to_dict()
    manifest['frame_map'] = [row for row in manifest['frame_map'] if row['variant_id'] != old_variant]
    manifest['frame_map'].extend({'variant_id': variant['variant_id'], 'view_id': 'observer',
        'camera_id': 'view.observer', 'frame_index': i, 'control_step': step, 'status': 'ok',
        'image': stream['video'], 'intrinsics': stream['intrinsics'],
        'extrinsics': stream['extrinsics']} for i, step in enumerate(steps))
    render_ref = store.put_json('ir.render-manifest', manifest).to_dict()
    _native_terminal(store, episode_ref, manifest)
    render_ref = store.put_json('ir.render-manifest', manifest).to_dict()
    output = tmp_path / 'native-distinct-clocks.h5'
    episode_export.export_episode(store, episode_ref, output, render_manifest_ref=render_ref)
    with h5py.File(output, 'r') as handle:
        assert set(handle['frames']) == {'camera.head', 'view.observer'}
        for camera, name, grid in [('camera.head', spec['variants'][0]['variant_id'], [0, 4, 8]),
                                   ('view.observer', variant['variant_id'], steps)]:
            group = handle[f'frames/{camera}/{name}']
            assert group['control_step'][:].tolist() == grid
            assert len(group['rgb']) == len(grid)
            np.testing.assert_array_equal(group['time_s'][:], handle['state/time_s'][grid])
            assert group['action_interval_steps'][:].tolist() == [[a, b] for a, b in zip(grid, grid[1:])]
