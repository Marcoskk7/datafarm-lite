"""Software-only source-bound online export fixtures; no GL/API/physics calls."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
from types import SimpleNamespace

import h5py
import numpy as np
import pytest
from PIL import Image

from b_contract_fixtures import SETUP, planning_fixture, reading, state
from datafarm.adapters.export import hdf5_native_online as export
from datafarm.adapters.export.hdf5_episode import episode_arrays
from datafarm.expert.episode import EpisodeRecorder
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import atomic_write_json, sha256_file, sha256_json
from datafarm.render import native_online_capture as capture


def camera(cid, mount="world", link=None):
    return {"camera_id": cid, "mount": mount, "link": link,
            "offset": {"frame_id": link or mount, "position_m": [.01, .02, .03],
                       "quaternion_xyzw": [0., 0., 0., 1.]},
            "optical_frame": {"convention": "opencv"},
            "distortion": {"model": "none", "coefficients": []},
            "intrinsics": {"width": 5, "height": 3, "fx": 4.1, "fy": 4.2, "cx": 2.1, "cy": 1.1}}


def make_case(tmp_path, monkeypatch, last=4, termination="completed"):
    store, _, scene_ref, *_ = planning_fixture(tmp_path)
    graph = store.load(ArtifactRef.from_dict(scene_ref))
    runtime_ref = store.put_json("sim.runtime-profile", {"fixture": "no physics"}).to_dict()
    graph["runtime_profile"] = runtime_ref
    scene_ref = store.put_json("ir.scene-graph", graph).to_dict()
    setup = deepcopy(SETUP)
    setup.update(scene_ref=scene_ref, runtime_ref=runtime_ref,
                 expert_ref=store.put_bytes("expert", b"# synthetic fixture", media_type="text/x-python").to_dict(),
                 node_ids=[n["node_id"] for n in graph["nodes"]])
    def measurement(step):
        result = state(step)
        result["entities"] = {n["node_id"]: {**reading(), "asset_id": n["asset_id"]} for n in graph["nodes"]}
        robot = result["entities"]["robot.arm"]
        robot["position_m"] = [step*.123456789012345, .2, .3]
        robot["joints"] = [{"name": "joint", "q": step*.111111111111111, "dq": .02, "type": "revolute", "unit": "rad"}]
        robot["links"] = {"wrist": {"position_m": [step*.123456789012345, .4, .5], "quaternion_xyzw": [0., 0., 0., 1.]}}
        result["robot"].update(q=[robot["joints"][0]["q"]], dq=[.02])
        return result
    data = SimpleNamespace(time=2., qpos=np.array([0.]), qvel=np.array([.02]), act=np.array([]), ctrl=np.array([0.]))
    host = SimpleNamespace(model=object(), data=data, control_step=0, dt_s=.1, graph=graph,
                           snapshot=lambda step, dt: measurement(step))
    pixels, calls = {}, []
    def render(h, cam, current, renderer):
        assert h is host and h.data is data
        calls.append((cam["camera_id"], current["control_step"]))
        # Different pixels for coincident terminal invocation; no inequality gate.
        array = (np.arange(45).reshape(3, 5, 3) + len(calls)*7).astype(np.uint8)
        pixels[len(calls)-1] = array.copy()
        return array, capture.camera_world(cam, graph, current).tolist()
    monkeypatch.setattr(capture, "render_rgb", render)
    request = {"schema": capture.REQUEST_SCHEMA, "output": str(tmp_path / "rgb"), "every_n_steps": 2,
               "cameras": [camera("camera.head"), camera("camera.wrist", "robot.arm", "wrist")],
               "max_artifact_bytes": 1048576, "max_working_set_bytes": 2097152}
    online = capture.NativeOnlineCapture(host, request, episode_id=setup["episode_id"], scene_ref=scene_ref,
        runtime_ref=runtime_ref, expert_ref=setup["expert_ref"], source_sha256=setup["source_sha256"],
        renderer_factory=lambda *a, **kw: SimpleNamespace(close=lambda: None))
    recorder = EpisodeRecorder(setup, max_steps=10, max_bytes=200000)
    recorder.initial(measurement(0)); online.on_state(measurement(0), {"kind": "initial"})
    for step in range(1, last+1):
        command = {"primitive": "fixture", "call_id": "call.fixture", "nonrounded": .123456789012345}
        recorder.input({"joint": step*.01}, {"joint": step*.012345678901234}, command)
        host.control_step = step; data.time = 2+step*.1; data.qpos[0] = measurement(step)["robot"]["q"][0]
        recorder.measured(measurement(step)); online.on_state(measurement(step), command)
    episode = recorder.finish(termination, "FIXTURE_ONLY")
    event = episode["termination"]["event"]
    online.on_terminal(event, measurement(last))
    epref = store.put_document(recorder.document(episode, created_at="2026-12-10T00:00:00Z")).to_dict()
    online.bind_episode(epref, event)
    result = online.close()
    assert result["status"] == "complete", result
    manifest_path = Path(result["manifest_path"])
    return SimpleNamespace(episode=episode, epref=epref, store=store, path=manifest_path,
                           manifest=json.loads(manifest_path.read_text()), pixels=pixels, calls=calls,
                           output=tmp_path / "dataset.h5")


def write(case, **overrides):
    args = dict(episode_ref=case.epref, store=case.store, online_manifest_path=case.path,
                online_manifest_sha256=sha256_file(case.path))
    args.update(overrides)
    return export.write_native_online_hdf5(case.episode, case.output, **args)


def reseal_manifest(case):
    # Test-only mutations never modify production/old run artifacts.
    atomic_write_json(case.path, case.manifest)
    close_path = Path(case.manifest["close_flush_receipt_path"])
    close = json.loads(close_path.read_text()); close["manifest_sha256"] = sha256_file(case.path)
    atomic_write_json(close_path, close)


@pytest.mark.parametrize("last", [0, 1, 3, 4])
@pytest.mark.parametrize("termination", ["completed", "failed"])
def test_exact_rgb_state_actions_full_tail_and_no_offline_claim(tmp_path, monkeypatch, last, termination):
    case = make_case(tmp_path, monkeypatch, last, termination)
    calls_before = deepcopy(case.calls)
    result = write(case)
    assert result["schema"] == export.EXPORT_SCHEMA and result["sha256"] == sha256_file(case.output)
    assert result["dataset_admission"] == "unverified" and result["data_kind"] == "simulation_synthetic"
    assert case.calls == calls_before  # Export never calls renderer/simulator.
    with h5py.File(case.output) as h5:
        attrs = h5["meta"].attrs
        assert attrs["state_export_schema"] == "datafarm.episode-hdf5/1"
        assert attrs["export_schema"] == export.EXPORT_SCHEMA and "render_manifest_ref" not in attrs
        assert json.loads(h5["provenance/online_manifest_json"].asstr()[()]) == case.manifest
        assert json.loads(attrs["modalities"]) == ["rgb"]
        assert attrs["calibration_pixel_verification"] == attrs["dataset_admission"] == "unverified"
        assert json.loads(attrs["episode_ref"]) == case.epref
        assert attrs["online_manifest_path"] == str(case.path.resolve())
        for path, (values, dtype) in episode_arrays(case.episode)["datasets"].items():
            if dtype == "utf8": assert h5[path].asstr()[...].tolist() == values
            else: np.testing.assert_array_equal(h5[path][...], np.asarray(values, dtype=dtype))
        for cid in ("camera.head", "camera.wrist"):
            group = h5[f"frames/{cid}/online"]
            rows = [r for r in case.manifest["frames"] if r["camera_id"] == cid]
            np.testing.assert_array_equal(group["rgb"], np.stack([case.pixels[r["sequence"]] for r in rows]))
            steps = [r["control_step"] for r in rows]
            assert group["current_state_index"][...].tolist() == steps
            assert group["initial_state_index"][...].tolist() == [0]*len(rows)
            assert group["action_interval_steps"][...].tolist() == [[s-1, s] if s else [-1, -1] for s in steps]
            assert group["event_kind"].asstr()[-1] == "terminal"
            assert group["control_step"][-1] == last
            assert group["callback_id"].asstr()[-1] != group["callback_id"].asstr()[-2]
            np.testing.assert_array_equal(group["observation_interval_steps"], np.asarray(list(zip(steps[:-1], steps[1:]))))
            assert "depth" not in group
            times = [r["time_s"] for r in rows]
            np.testing.assert_array_equal(group["time_s"], times)
            assert np.all(np.diff(group["host_capture_start_monotonic_ns"]) > 0)
            assert np.all(np.diff(group["T_world_camera_opencv"][:, 0, 3]) >= 0)
    original = case.output.read_bytes()
    with pytest.raises(FileExistsError): write(case)
    assert original == case.output.read_bytes()


@pytest.mark.parametrize("field,value", [
    ("schema", "datafarm.render-manifest/1"), ("mode", "offline"), ("episode_id", "other"),
    ("scene_ref", SETUP["scene_ref"]), ("runtime_ref", SETUP["runtime_ref"]), ("expert_ref", SETUP["expert_ref"]),
    ("status", "failed"), ("errors", [{"reason": "failure preserved"}]), ("same_host", False),
    ("write_finished", False), ("render_closed", False), ("capture_coverage_complete", False),
    ("source_sha256", {"host": "f"*64}), ("model_time_offset_s", 6.),
])
def test_manifest_binding_rejections_preserve_inputs_and_failure_receipt(tmp_path, monkeypatch, field, value):
    case = make_case(tmp_path, monkeypatch)
    case.manifest[field] = deepcopy(value); reseal_manifest(case)
    before = case.path.read_bytes()
    with pytest.raises(ValueError): write(case)
    assert not case.output.exists() and case.path.read_bytes() == before
    failures = list(tmp_path.glob("dataset.h5.failure-*.json"))
    assert len(failures) == 1 and json.loads(failures[0].read_text())["status"] == "failed"


@pytest.mark.parametrize("mutation", ["missing_periodic", "missing_terminal", "duplicate_terminal", "terminal_invocation",
    "frame_time", "frame_step", "frame_action", "frame_source", "frame_intrinsics", "frame_extrinsics", "frame_calibration",
    "frame_status", "frame_write", "frame_event", "frame_callback", "invocation_hash", "invocation_order", "terminal_event",
    "callback_hash", "image_hash", "frame_receipt", "callback_receipt", "close_pending", "close_hash", "jsonl"])
def test_per_frame_callback_terminal_calibration_and_durable_write_tamper(tmp_path, monkeypatch, mutation):
    case = make_case(tmp_path, monkeypatch)
    m = case.manifest; row = m["frames"][0]
    if mutation == "missing_periodic": m["frames"].pop(0)
    elif mutation == "missing_terminal": m["frames"].pop()
    elif mutation == "duplicate_terminal": m["frames"].append(deepcopy(m["frames"][-1]))
    elif mutation == "terminal_invocation": m["frames"][-1]["invocation_id"] = m["frames"][-3]["invocation_id"]
    elif mutation == "frame_time": row["time_s"] = .0001
    elif mutation == "frame_step": row["control_step"] = 1
    elif mutation == "frame_action": row["action_index"] = 0
    elif mutation == "frame_source": row["source_sha256"]["host"] = "e"*64
    elif mutation == "frame_intrinsics": row["intrinsics"]["fx"] += 1
    elif mutation == "frame_extrinsics": row["T_world_camera_opencv"][0][3] += .01
    elif mutation == "frame_calibration": row["raster_calibration"]["resampling"] = "linear"
    elif mutation == "frame_status": row["status"] = "error"
    elif mutation == "frame_write": row["write_finished"] = False
    elif mutation == "frame_event": row["event_id"] = "other"
    elif mutation == "frame_callback": row["callback_id"] = "e"*64
    elif mutation == "invocation_hash": m["callback_invocations"][0]["invocation_id"] = "f"*64
    elif mutation == "invocation_order": m["callback_invocations"][1]["sequence"] = 0
    elif mutation == "terminal_event": m["terminal_event"]["event_id"] = "f"*64
    elif mutation in ("callback_hash", "image_hash", "frame_receipt", "callback_receipt"):
        ref = {"callback_hash": row["callback_source"], "image_hash": row["image"],
               "frame_receipt": row["write_receipt"], "callback_receipt": row["callback_source"]["completion"]}[mutation]
        Path(ref["path"]).write_bytes(b"fixture tamper")
    elif mutation == "jsonl": (case.path.parent / "frames.jsonl").write_text("{}\n")
    reseal_manifest(case)
    if mutation.startswith("close_"):
        p = Path(m["close_flush_receipt_path"]); close = json.loads(p.read_text())
        close["pending_writes" if mutation == "close_pending" else "manifest_sha256"] = 1 if mutation == "close_pending" else "f"*64
        atomic_write_json(p, close)
    with pytest.raises((ValueError, KeyError)): write(case)
    assert not case.output.exists()


@pytest.mark.parametrize("mutation", ["payload", "epref", "manifest_sha", "source_symlink", "image_escape", "missing_close"])
def test_external_source_integrity_and_path_boundary(tmp_path, monkeypatch, mutation):
    case = make_case(tmp_path, monkeypatch)
    args = {}
    if mutation == "payload": case.episode["actions"][0]["applied_joint_targets"]["joint"] += .01
    elif mutation == "epref": args["episode_ref"] = SETUP["scene_ref"]
    elif mutation == "manifest_sha": args["online_manifest_sha256"] = "f"*64
    elif mutation == "source_symlink":
        p = Path(case.manifest["frames"][0]["image"]["path"])
        target = tmp_path / "outside.png"; target.write_bytes(p.read_bytes()); p.unlink(); p.symlink_to(target)
    elif mutation == "image_escape":
        p = tmp_path / "outside.png"; p.write_bytes(Path(case.manifest["frames"][0]["image"]["path"]).read_bytes())
        case.manifest["frames"][0]["image"]["path"] = str(p); reseal_manifest(case)
    elif mutation == "missing_close": Path(case.manifest["close_flush_receipt_path"]).unlink()
    with pytest.raises((ValueError, OSError)): write(case, **args)
    assert not case.output.exists()


def test_recheck_race_does_not_publish(tmp_path, monkeypatch):
    case = make_case(tmp_path, monkeypatch)
    real = export.write_episode_hdf5
    def racing(*a, **kw):
        result = real(*a, **kw)
        Path(case.manifest["frames"][0]["image"]["path"]).write_bytes(b"changed during hdf5")
        return result
    monkeypatch.setattr(export, "write_episode_hdf5", racing)
    with pytest.raises(ValueError, match="SHA-256 mismatch"): write(case)
    assert not case.output.exists() and list(tmp_path.glob("dataset.h5.failure-*.json"))
    assert not list(tmp_path.glob("dataset.h5.*.partial"))


def test_partial_episode_and_unsealed_event_rejected(tmp_path, monkeypatch):
    case = make_case(tmp_path, monkeypatch)
    del case.episode["termination"]["event"]
    with pytest.raises(ValueError, match="sealed Episode terminal"): write(case)
    assert not case.output.exists()


def test_failed_state_writer_is_not_state_only_success(tmp_path, monkeypatch):
    case = make_case(tmp_path, monkeypatch)
    def broken(*a, **kw): raise RuntimeError("state writer fixture failure")
    monkeypatch.setattr(export, "write_episode_hdf5", broken)
    with pytest.raises(RuntimeError, match="state writer"): write(case)
    assert not case.output.exists() and len(list(tmp_path.glob("dataset.h5.failure-*.json"))) == 1

@pytest.mark.parametrize("artifact", ["frame", "callback"])
@pytest.mark.parametrize("mode", ["missing", "unfinished", "wrong_identity"])
def test_completion_required_even_when_manifest_claims_complete(tmp_path, monkeypatch, artifact, mode):
    case = make_case(tmp_path, monkeypatch)
    row = case.manifest["frames"][0]
    ref = row["write_receipt"] if artifact == "frame" else row["callback_source"]["completion"]
    if mode == "missing":
        Path(ref["path"]).unlink()
    else:
        saved = json.loads(Path(ref["path"]).read_text())
        if mode == "unfinished":
            saved["image_write_finished" if artifact == "frame" else "write_finished"] = False
        else:
            saved["callback_id"] = "f"*64
        atomic_write_json(ref["path"], saved)
        ref["sha256"] = sha256_file(ref["path"])
        reseal_manifest(case)
    with pytest.raises((ValueError, OSError)): write(case)
    assert not case.output.exists()


@pytest.mark.parametrize("mode", ["latency", "missing_stage", "reversed_monotonic", "utc"])
def test_host_timestamp_and_operation_timing_failclosed(tmp_path, monkeypatch, mode):
    case = make_case(tmp_path, monkeypatch)
    timing = case.manifest["frames"][0]["host_timing"]
    if mode == "latency": timing["render"]["latency_s"] = -1
    elif mode == "missing_stage": del timing["frame_completion_write"]
    elif mode == "reversed_monotonic": timing["capture"]["end"]["monotonic_ns"] = 0
    else: timing["capture"]["start"]["utc"] = "invalidZ"
    reseal_manifest(case)
    with pytest.raises((ValueError, KeyError)): write(case)
    assert not case.output.exists()


def test_png_decode_without_conversion_rejects_hash_valid_greyscale(tmp_path, monkeypatch):
    case = make_case(tmp_path, monkeypatch)
    row = case.manifest["frames"][0]
    output = BytesIO(); Image.fromarray(np.zeros((3, 5), dtype=np.uint8)).save(output, format="PNG")
    p = Path(row["image"]["path"]); p.write_bytes(output.getvalue())
    row["image"].update(sha256=sha256_file(p), bytes=len(output.getvalue()))
    receipt = json.loads(Path(row["write_receipt"]["path"]).read_text())
    receipt["image"] = deepcopy(row["image"])
    atomic_write_json(row["write_receipt"]["path"], receipt)
    row["write_receipt"]["sha256"] = sha256_file(row["write_receipt"]["path"])
    lines = (case.path.parent / "frames.jsonl").read_text().splitlines()
    entry = json.loads(lines[0]); entry["image"] = deepcopy(row["image"])
    lines[0] = json.dumps(entry)
    (case.path.parent / "frames.jsonl").write_text("\n".join(lines)+"\n")
    reseal_manifest(case)
    with pytest.raises(ValueError, match="RGB PNG required"): write(case)
    assert not case.output.exists()


def test_streaming_rgb_does_not_stack_or_retain_decoded_frames(tmp_path, monkeypatch):
    import weakref

    case = make_case(tmp_path, monkeypatch)
    real_decode, real_write = export._decode_rgb, h5py.Dataset.__setitem__
    live, decodes, writes = [], [], []

    def decode(files, image, camera):
        assert all(ref() is None for ref in live), "previous RGB array retained"
        pixels = real_decode(files, image, camera)
        live.append(weakref.ref(pixels))
        decodes.append(image["path"])
        return pixels

    def write_frame(dataset, index, value):
        if dataset.name.endswith("/online/rgb"):
            assert type(index) is int and value.shape == (3, 5, 3)
            writes.append((dataset.name, index, decodes[-1]))
        return real_write(dataset, index, value)

    def no_stack(*args, **kwargs):
        raise AssertionError("export must not np.stack the RGB cohort")

    monkeypatch.setattr(export, "_decode_rgb", decode)
    monkeypatch.setattr(h5py.Dataset, "__setitem__", write_frame)
    monkeypatch.setattr(np, "stack", no_stack)
    result = write(case)
    rows = case.manifest["frames"]
    assert len(decodes) == 2*len(rows) and len(writes) == len(rows)
    assert all(ref() is None for ref in live)
    assert result["frames"] == len(rows)
    with h5py.File(case.output) as h5:
        for camera_id in ("camera.head", "camera.wrist"):
            camera_rows = [r for r in rows if r["camera_id"] == camera_id]
            dataset = h5[f"frames/{camera_id}/online/rgb"]
            assert dataset.shape == (len(camera_rows), 3, 5, 3) and dataset.dtype == np.uint8
            for index, row in enumerate(camera_rows):
                np.testing.assert_array_equal(dataset[index], case.pixels[row["sequence"]])
            assert [i for name, i, _ in writes if name == dataset.name] == list(range(len(camera_rows)))


@pytest.mark.parametrize("when", ["before_write_decode", "after_last_frame_write"])
def test_streaming_source_tamper_still_refuses_fresh_publication(tmp_path, monkeypatch, when):
    case = make_case(tmp_path, monkeypatch)
    target = Path(case.manifest["frames"][0]["image"]["path"])
    real_decode, real_write = export._decode_rgb, h5py.Dataset.__setitem__
    reads, writes = [], []

    def decode(files, image, camera):
        reads.append(image["path"])
        if when == "before_write_decode" and len(reads) == len(case.manifest["frames"])+1:
            target.write_bytes(b"tamper after validation before streaming write")
        return real_decode(files, image, camera)

    def write_frame(dataset, index, value):
        result = real_write(dataset, index, value)
        if dataset.name.endswith("/online/rgb"):
            writes.append(index)
            if when == "after_last_frame_write" and len(writes) == len(case.manifest["frames"]):
                target.write_bytes(b"tamper after all RGB writes before final recheck")
        return result

    monkeypatch.setattr(export, "_decode_rgb", decode)
    monkeypatch.setattr(h5py.Dataset, "__setitem__", write_frame)
    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        write(case)
    assert not case.output.exists() and target.read_bytes().startswith(b"tamper")
    failures = list(tmp_path.glob("dataset.h5.failure-*.json"))
    assert len(failures) == 1 and json.loads(failures[0].read_text())["status"] == "failed"
    assert not list(tmp_path.glob("dataset.h5.*.partial"))


def test_staged_hdf5_fsync_uses_writable_descriptor(tmp_path, monkeypatch):
    case = make_case(tmp_path, monkeypatch)
    real_open, real_fsync = Path.open, export.os.fsync
    descriptors = {}
    synced = []

    def tracked_open(path, *args, **kwargs):
        stream = real_open(path, *args, **kwargs)
        if path.name == "episode.h5" and path.parent.name.startswith("dataset.h5."):
            descriptors[stream.fileno()] = stream
        return stream

    def require_writable(fd):
        stream = descriptors.get(fd)
        if stream is not None and not stream.closed:
            assert stream.writable(), "staged HDF5 fsync requires a writable descriptor"
            synced.append(fd)
        return real_fsync(fd)

    monkeypatch.setattr(Path, "open", tracked_open)
    monkeypatch.setattr(export.os, "fsync", require_writable)
    result = write(case)
    assert synced and case.output.exists()
    assert result["source_alignment"] == "verified"
