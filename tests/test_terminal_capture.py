"""Six terminal capture regressions. All physics/renderer calls are software doubles.

Real PNG/MP4/HDF5 encoding tests exercise production export, not physical qualification.
"""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import numpy as np
import pytest

from b_contract_fixtures import SETUP, state
from datafarm.expert.episode import EpisodeRecorder, validate_episode
from datafarm.ir import render_spec
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.store import ArtifactStore
from datafarm.render import plan, terminal_capture as tc
from test_b_image_hdf5 import source  # real tiny MP4 + HDF5 fixture; no simulator
from test_render_isaac_plan import IDENTITY


def episode(n=9, status="completed", partial=False):
    r = EpisodeRecorder({**deepcopy(SETUP), "control_dt_s": 1/120}, max_steps=150, max_bytes=1000000)
    r.initial({**state(0), "time_s": 0.})
    for k in range(n):
        r.input({}, {}, {"call_id": "software"})
        if not (partial and k == n-1):
            r.measured({**state(k+1), "time_s": (k+1)/120})
    return r.finish(status, "SOFTWARE_FIXTURE")


def rendered_view(payload, store, name="camera.head", *, depth=False, callback=None):
    event, _ = tc.source_event(payload)
    intrinsics = {"fx": 12, "fy": 12, "cx": 8, "cy": 8, "width": 16, "height": 16}
    reference = store.put_json("camera.intrinsics", intrinsics).to_dict()
    def pixels():
        return {"rgb": np.full((16, 16, 3), 207, dtype=np.uint8),
                "depth": np.full((16, 16), .4, dtype=np.float32)}, deepcopy(IDENTITY)
    return tc.capture_view(event, name, name, reference, intrinsics,
                           ["rgb", "depth"] if depth else ["rgb"], callback or pixels, store)


# 1. Normal completion; all residue classes, zero actions and grid hit.
@pytest.mark.parametrize("n", [0, 1, 4, 9, 116, 117, 118, 119, 120])
def test_normal_complete_event_and_tail(n, tmp_path):
    p = episode(n)
    event, origin = tc.source_event(p)
    assert origin == "recorded" and event["control_step"] == n and event["time_s"] == n/120
    row = rendered_view(p, ArtifactStore(tmp_path / "store"))
    assert row["status"] == "ok" and row["state_sha256"] == event["state_sha256"]
    steps = render_spec.frame_steps(list(range(n+1)), 30)
    intervals = tc.observation_intervals(steps, n)
    assert [k for i in intervals for k in range(i["start_step"], i["end_step"])] == list(range(n))
    assert all(i["start_step"] < i["end_step"] for i in intervals)
    if n:
        assert intervals[-1]["end_kind"] == "terminal"
    assert steps == list(range(0, n+1, 4))  # no CFR padding


# 2. Early stop still has an honest end; no planned-duration extrapolation.
@pytest.mark.parametrize("status", ["aborted", "timeout", "failed"])
def test_early_stop_actual_end_not_planned_end(status, tmp_path):
    p = episode(3, status)
    event, _ = tc.source_event(p)
    assert event["termination_status"] == status and event["control_step"] == 3
    assert rendered_view(p, ArtifactStore(tmp_path / "store"))["status"] == "ok"
    assert tc.observation_intervals([0], 3)[-1]["end_step"] == 3
    assert p["judgement"] == "unverified"  # capture does not certify task


# 3. Failure with/without a measured end; rejected/missing state is never repaired.
@pytest.mark.parametrize("partial", [False, True])
def test_execution_failure_never_fabricates_terminal(partial, tmp_path):
    p = episode(3, "error", partial)
    seen = []
    def render():
        seen.append(True)
        return {"rgb": np.zeros((16, 16, 3), np.uint8)}, deepcopy(IDENTITY)
    row = rendered_view(p, ArtifactStore(tmp_path / "store"), callback=render)
    event, _ = tc.source_event(p)
    if partial:
        assert row["status"] == "missing" and row["reason"] == "TERMINAL_STATE_UNAVAILABLE"
        assert row["images"] == {} and not seen and event["control_step"] is None
        assert event["unclosed_action_interval_steps"] == [2, 3]
    else:
        assert row["status"] == "ok" and seen == [True]


def test_event_immutable_and_legacy_explicit():
    p = episode()
    p["termination"]["event"]["time_s"] += .01
    with pytest.raises(ValueError, match="terminal event differs"):
        validate_episode(p)
    p = episode()
    del p["termination"]["event"]
    with pytest.raises(ValueError, match="explicit legacy"):
        tc.source_event(p)
    assert tc.source_event(p, allow_legacy=True)[1] == "legacy_derived"


# 4. Adjacent last action + manifest/clock/camera/source negatives, real HDF5 readback.
def capture_manifest(source, *, depth=False):
    store, episode_ref, manifest = source
    payload = store.document(ArtifactRef.from_dict(episode_ref)).payload
    spec = store.load(ArtifactRef.from_dict(manifest["render_spec"]))
    spec["engine"] = "mujoco_native"
    spec["capture"] = {"schema": "datafarm.capture-policy/1", "terminal_required": True}
    for variant in spec["variants"]:
        variant["light_set"] = []
    for view in spec["views"]:
        view["modalities"] = ["rgb", "depth"] if depth else ["rgb"]
    manifest["render_spec"] = store.put_json("ir.render-spec", spec).to_dict()
    manifest["engine"] = {"name": "mujoco_native", "mujoco": "software-double"}
    rows = []
    for stream in manifest["streams"]:
        row = rendered_view(payload, store, stream["camera_id"], depth=depth)
        row.update(variant_id=stream["variant_id"], intrinsics=stream["intrinsics"])
        rows.append(row)
        if depth:
            stream["depth_frames"] = [row["images"]["depth"] for _ in range(stream["frame_count"])]
    event, origin = tc.source_event(payload)
    manifest["terminal_capture"] = tc.receipt(event=event, origin=origin, episode_ref=episode_ref,
        scene_ref=spec["scene_graph"], spec_ref=manifest["render_spec"], views=rows,
        encode_complete=True, write_complete=True)
    return store, episode_ref, manifest


@pytest.mark.parametrize("depth", [False, True])
def test_last_action_hdf5_entry_real_readback(source, tmp_path, depth):
    import h5py
    from datafarm.entry.episode_export import main
    store, ep, manifest = capture_manifest(source, depth=depth)
    er = tmp_path / "source.json"; er.write_text(json.dumps({"episode_ref": ep}))
    mr = tmp_path / "render.json"; mr.write_text(json.dumps({"render_manifest": store.put_json("ir.render-manifest", manifest).to_dict()}))
    out = tmp_path / "terminal.h5"
    assert main(["--store", str(store.root), "--episode-ref", str(er), "--render-manifest", str(mr),
                 "--output", str(out)]) == 0
    with h5py.File(out, "r") as h:
        assert h["meta"].attrs["image_completeness"] == "complete"
        assert len(h["state/control_step"]) == 10 and len(h["action/interval_steps"]) == 9
        for s in manifest["streams"]:
            group = h[f"frames/{s['camera_id']}/{s['variant_id']}"]
            assert group["control_step"][:].tolist() == [0, 4, 8] and len(group["rgb"]) == 3
            assert group["terminal/control_step"][()] == 9
            assert group["terminal/time_s"][()] == h["state/time_s"][9]
            np.testing.assert_array_equal(group["terminal/rgb"][:], np.full((16, 16, 3), 207, np.uint8))
            assert group["observation_intervals/start_step"][:].tolist() == [0, 4, 8]
            assert group["observation_intervals/end_step"][:].tolist() == [4, 8, 9]
            assert group["observation_intervals/end_kind"].asstr()[:].tolist() == ["periodic", "periodic", "terminal"]
            assert ("depth" in group["terminal"]) == depth
            if depth:
                assert group["depth"].shape == (3, 16, 16)
                np.testing.assert_allclose(group["terminal/depth"][:], .4)


@pytest.mark.parametrize("fault", ["tail", "clock", "camera", "source", "event", "pending", "artifact", "depth"])
def test_last_action_missing_or_mismatched_rejects_export(source, tmp_path, fault):
    from datafarm.entry.episode_export import export_episode
    store, ep, manifest = capture_manifest(source, depth=fault == "depth")
    c = manifest["terminal_capture"]; row = c["views"][0]
    if fault == "tail":
        del manifest["terminal_capture"]
    elif fault == "clock":
        row["time_s"] -= .01
    elif fault == "camera":
        row["camera_id"] = "camera.wrong"
    elif fault == "source":
        c["episode"] = {**ep, "sha256": "0"*64}
    elif fault == "event":
        c["event"]["state_sha256"] = "0"*64
        for v in c["views"]:
            v["state_sha256"] = "0"*64
    elif fault == "pending":
        c["flush"].update(write="pending", pending=1)
    elif fault == "depth":
        del row["images"]["depth"]
    else:
        # A readable but invalid byte artifact cannot pass on a ref alone.
        row["images"]["rgb"] = store.put_bytes("render.terminal-rgb", b"bad", media_type="image/png").to_dict()
    out = tmp_path / "rejected.h5"
    ref = store.put_json("ir.render-manifest", manifest).to_dict()
    with pytest.raises((ValueError, RuntimeError, OSError)):
        export_episode(store, ep, out, render_manifest_ref=ref)
    assert not out.exists() and not list(tmp_path.glob("*.partial"))


# 5. Delayed cameras resolve at same source time; exception yields explicit row.
def test_delayed_camera_completion_and_render_failure(tmp_path):
    store = ArtifactStore(tmp_path / "store"); p = episode(9)
    seen = []
    def delayed():
        seen.append("render_completed")
        return {"rgb": np.full((16, 16, 3), 40, np.uint8)}, deepcopy(IDENTITY)
    row = rendered_view(p, store, "camera.left_wrist", callback=delayed)
    other = rendered_view(p, store)
    assert seen == ["render_completed"] and row["time_s"] == other["time_s"] == 9/120
    def fail():
        raise TimeoutError("CAMERA_RENDER_TIMEOUT")
    failed = rendered_view(p, store, callback=fail)
    assert failed["status"] == "error" and "CAMERA_RENDER_TIMEOUT" in failed["reason"]
    assert failed["images"] == {} and failed["time_s"] == 9/120


# 6. encode/write flush must finish before complete; failures cannot publish HDF5.
@pytest.mark.parametrize("failure", ["encode", "write"])
def test_close_before_flush_is_not_complete(failure, tmp_path):
    store = ArtifactStore(tmp_path / "store"); p = episode(); event, origin = tc.source_event(p)
    row = rendered_view(p, store)
    c = tc.receipt(event=event, origin=origin, episode_ref=SETUP["task_ref"], scene_ref=SETUP["scene_ref"],
                   spec_ref=SETUP["task_ref"], views=[row], encode_complete=failure != "encode",
                   write_complete=failure != "write")
    assert c["status"] == "failed" and c["flush"][failure] == "failed"


@pytest.mark.parametrize("failure", ["none", "timeout", "nonzero"])
def test_encode_wait_contract(tmp_path, failure):
    seen = []; path = tmp_path / "stream.mp4"; path.write_bytes(b"encoded")
    class Process:
        stdin = SimpleNamespace(close=lambda: seen.append("stdin_closed"))
        killed = False
        def wait(self, timeout=None):
            seen.append(("wait", timeout))
            if failure == "timeout" and not self.killed:
                raise subprocess.TimeoutExpired("encoder", timeout)
            return 1 if failure == "nonzero" else 0
        def kill(self):
            self.killed = True; seen.append("kill")
    encoder = SimpleNamespace(process=Process(), path=path)
    if failure == "none":
        assert tc.flush_encoder(encoder, 4) == b"encoded"
    else:
        with pytest.raises(ValueError if failure == "nonzero" else RuntimeError):
            tc.flush_encoder(encoder, 4)
    assert seen[:2] == ["stdin_closed", ("wait", 4)]
    if failure == "timeout":
        assert "kill" in seen


def test_artifact_write_failure_explicit(tmp_path):
    p = episode()
    class FailedStore:
        def put_bytes(self, *args, **kwargs):
            raise OSError("WRITE_FLUSH_FAILED")
    event, _ = tc.source_event(p)
    row = tc.capture_view(event, "head", "head", SETUP["task_ref"], {"width": 16, "height": 16}, ["rgb"],
                          lambda: ({"rgb": np.zeros((16, 16, 3), np.uint8)}, deepcopy(IDENTITY)), FailedStore())
    assert row["status"] == "error" and "WRITE_FLUSH_FAILED" in row["reason"]


def test_hdf5_flush_failure_no_publication(source, tmp_path, monkeypatch):
    import h5py
    from datafarm.entry.episode_export import export_episode
    store, ep, manifest = capture_manifest(source)
    ref = store.put_json("ir.render-manifest", manifest).to_dict()
    def fail(*args):
        raise OSError("HDF5_FLUSH_FAILED")
    monkeypatch.setattr(h5py.File, "flush", fail)
    out = tmp_path / "rejected.h5"
    with pytest.raises(OSError, match="HDF5_FLUSH_FAILED"):
        export_episode(store, ep, out, render_manifest_ref=ref)
    assert not out.exists() and not list(tmp_path.glob("*.partial"))


@pytest.mark.parametrize("n", [0, 4, 9])
@pytest.mark.parametrize("fault", ["none", "terminal_render", "encode", "artifact_write"])
def test_production_render_cli_offline_and_hdf5(source, tmp_path, monkeypatch, n, fault):
    """Real CLI/encode/store/export, fake MuJoCo playback+camera; zero physics/API."""
    import sys
    import h5py
    store, old_ep, old_manifest = source
    graph = store.load(ArtifactRef.from_dict(old_manifest["scene_graph"]))
    runtime_ref = store.put_json("sim.runtime-profile", {"version": "software-double", "solver": {}}).to_dict()
    from datafarm.ir.scene_graph import NATIVE_MUJOCO_BACKEND
    graph.update(backend=NATIVE_MUJOCO_BACKEND, runtime_profile=runtime_ref, assets=[])
    graph_ref = store.put_json("ir.scene-graph", graph).to_dict()
    p = episode(n)
    p["setup"].update(scene_ref=graph_ref, runtime_ref=runtime_ref)
    r = EpisodeRecorder(p["setup"], max_steps=150, max_bytes=1000000)
    ep = store.put_document(r.document(p, created_at="2026-12-10T00:00:00Z")).to_dict()
    ep_file = tmp_path / "native-episode.json"; ep_file.write_text(json.dumps({"episode_ref": ep}))
    spec = store.load(ArtifactRef.from_dict(old_manifest["render_spec"]))
    spec.update(engine="mujoco_native", episode=ep, scene_graph=graph_ref)
    for v in spec["variants"]:
        v["light_set"] = []
    spec_file = tmp_path / "spec.json"; spec_file.write_text(json.dumps(spec))
    location = Path(__file__).parents[1] / "tools/render_native_mujoco.py"
    module_spec = importlib.util.spec_from_file_location("terminal_native_cli", location)
    module = importlib.util.module_from_spec(module_spec); module_spec.loader.exec_module(module)
    calls = []
    class Player:
        TOLERANCE = 1e-5
        def __init__(self, *args, **kw):
            self.data = SimpleNamespace(step=0); self.worst = {"position_m": 0., "angle_rad": 0., "joint": 0.}
        def restore(self, source):
            self.data.step = source["control_step"]
        def place_camera(self, *args):
            return deepcopy(IDENTITY)
    class Renderer:
        def __init__(self, model, height, width):
            self.height, self.width, self.depth = height, width, False
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def update_scene(self, data, camera):
            self.step, self.camera = data.step, camera
        def render(self):
            calls.append((self.camera, self.step, self.depth))
            grid = list(range(0, n+1, 4))
            if fault == "terminal_render" and sum(c == self.camera and not d for c, k, d in calls) > len(grid):
                raise TimeoutError("TERMINAL_RENDER_TIMEOUT")
            return (np.full((self.height, self.width), .5, np.float32) if self.depth else
                    np.full((self.height, self.width, 3), 50+self.step, np.uint8))
        def enable_depth_rendering(self):
            self.depth = True
        def disable_depth_rendering(self):
            self.depth = False
    def forbidden(*args, **kwargs):
        pytest.fail("physics/API must not run in capture software test")
    monkeypatch.setitem(sys.modules, "mujoco", SimpleNamespace(__version__="software-double", Renderer=Renderer, mj_step=forbidden))
    monkeypatch.setattr(module.scene_graph, "validate", lambda g: None)
    monkeypatch.setattr(__import__("datafarm.render.episode_binding", fromlist=["check_resolved"]), "check_resolved", lambda *a: None)
    monkeypatch.setattr(module, "build_scene", lambda *a, **kw: object())
    monkeypatch.setattr(module, "load_packages", lambda *a: {})
    monkeypatch.setattr(module, "robot_root_aliases", lambda *a: {})
    monkeypatch.setattr(module, "Playback", Player)
    if fault == "encode":
        def encode_fail(*args):
            raise RuntimeError("ENCODE_FLUSH_FAILED")
        monkeypatch.setattr(module.terminal, "flush_encoder", encode_fail)
    if fault == "artifact_write":
        original = ArtifactStore.put_bytes
        def write_fail(self, kind, *args, **kwargs):
            if kind == "render.video":
                raise OSError("ARTIFACT_WRITE_FAILED")
            return original(self, kind, *args, **kwargs)
        monkeypatch.setattr(ArtifactStore, "put_bytes", write_fail)
    output = tmp_path / "native-render"; h5 = tmp_path / "native.h5"
    argv = ["--work", str(tmp_path), "--episode-ref", str(ep_file), "--output", str(output),
            "--spec", str(spec_file), "--hdf5", str(h5), "--depth"]
    if fault != "none":
        with pytest.raises((ValueError, RuntimeError, OSError)):
            module.main(argv)
        assert not h5.exists()
        diagnostic = json.loads((output / "capture-error.json").read_text())
        assert diagnostic["episode"] == ep and diagnostic["image_completeness"] == "failed"
        if fault == "terminal_render":
            failed = json.loads((output / "capture.json").read_text())
            assert failed["status"] == "failed" and "TERMINAL_RENDER_TIMEOUT" in failed["views"][0]["reason"]
        return
    module.main(argv)
    manifest_ref = json.loads((output / "manifest.json").read_text())["render_manifest"]
    manifest = store.load(ArtifactRef.from_dict(manifest_ref))
    assert manifest["terminal_capture"]["status"] == "complete"
    assert manifest["terminal_capture"]["mode"] == tc.MODE
    with h5py.File(h5, "r") as handle:
        for stream in manifest["streams"]:
            camera = stream["camera_id"]
            group = handle[f"frames/{camera}/{stream['variant_id']}"]
            expected = list(range(0, n+1, 4))
            assert group["control_step"][:].tolist() == expected
            assert group["terminal/time_s"][()] == n/120
            assert np.all(group["terminal/rgb"][:] == 50+n)
            assert np.all(group["terminal/depth"][:] == .5)
            assert [(c, k) for c, k, d in calls if c == camera and not d] == [(camera, k) for k in expected]+[(camera, n)]
            # Real RGB render invoked again at grid hit; video frame count never grows.
            assert stream["frame_count"] == len(expected)


def test_native_legacy_without_tail_rejected(source, tmp_path):
    from datafarm.entry.episode_export import export_episode
    store, ep, manifest = capture_manifest(source)
    spec = store.load(ArtifactRef.from_dict(manifest["render_spec"]))
    del spec["capture"]
    manifest["render_spec"] = store.put_json("ir.render-spec", spec).to_dict()
    del manifest["terminal_capture"]
    ref = store.put_json("ir.render-manifest", manifest).to_dict()
    with pytest.raises(ValueError, match="no full tail"):
        export_episode(store, ep, tmp_path / "no-tail.h5", render_manifest_ref=ref)


@pytest.mark.parametrize("bad", [0, -1, float("nan"), float("inf"), True])
def test_encode_timeout_invalid(bad):
    with pytest.raises(ValueError, match="positive"):
        tc.flush_encoder(object(), bad)


def test_ir_does_not_import_render():
    import ast
    source = Path(render_spec.__file__).read_text(encoding="utf-8")
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom):
            assert not (node.module or "").startswith("datafarm.render")


def test_capture_output_fresh_guard(tmp_path):
    path = Path(__file__).parents[1] / "tools/render_native_mujoco.py"
    spec = importlib.util.spec_from_file_location("native_fresh_guard", path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    out = tmp_path / "existing"; out.mkdir(); marker = out / "manifest.json"; marker.write_text("original")
    with pytest.raises(FileExistsError, match="fresh"):
        module.render(tmp_path, tmp_path / "does-not-exist.json", out)
    assert marker.read_text() == "original"
