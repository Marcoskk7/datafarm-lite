"""Scoped online-capture protocol fixtures + explicit EGL pixel calibration.

No API/production rerun; actual small advancing MjData for renderer tests.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from datafarm.render import native_online_capture as capture
from datafarm.render.terminal_capture import terminal_event
from datafarm.kernel.io import sha256_file, sha256_json

REF = {"kind": "fixture", "sha256": "a" * 64, "media_type": "application/json"}


def camera(cid="camera.head", *, mount="world", link=None):
    return {"camera_id": cid, "mount": mount, "link": link,
            "offset": {"frame_id": link or mount, "position_m": [0., 0., 0.],
                       "quaternion_xyzw": [0., 0., 0., 1.]},
            "optical_frame": {"convention": "opencv"},
            "distortion": {"model": "none", "coefficients": []},
            "intrinsics": {"width": 200, "height": 140, "fx": 150., "fy": 120., "cx": 91., "cy": 67.}}


def request(tmp_path, **kw):
    return {"schema": capture.REQUEST_SCHEMA, "output": str(tmp_path / "rgb"),
            "cameras": [camera(), camera("camera.wrist", mount="robot", link="wrist")],
            "every_n_steps": 2, **kw}


def fake_host():
    data = SimpleNamespace(time=2., qpos=np.array([0.]), qvel=np.array([0.]),
                           act=np.array([]), ctrl=np.array([0.]))
    host = SimpleNamespace(data=data, model=object(), dt_s=1/120, control_step=0,
                           graph={"frames": [], "cameras": [camera()]})
    def snapshot(step, dt):
        pose = {"position_m": [float(data.qpos[0]), 0., 0.], "quaternion_xyzw": [0., 0., 0., 1.]}
        return {"control_step": step, "time_s": step*dt, "entities": {
            "robot": {**pose, "links": {"wrist": deepcopy(pose)}}}, "robot": {"q": data.qpos.tolist()}}
    host.snapshot = snapshot
    return host


def event(host, *, complete=True):
    state = host.snapshot(host.control_step, host.dt_s)
    return terminal_event({"setup": {"episode_id": "episode.fixture"}, "state_trace": [state],
                           "actions": [{}]*host.control_step,
                           "termination": {"status": "completed" if complete else "error",
                                           "reason_code": "fixture", "trace_complete": complete}})


def new_capture(host, tmp_path, **kw):
    return capture.NativeOnlineCapture(host, request(tmp_path, **kw),
        episode_id="episode.fixture", scene_ref=REF, runtime_ref=REF,
        expert_ref=REF, source_sha256={"fixture": "b" * 64})


def stub_render(monkeypatch, *, fail=None, mutate=False):
    calls = []
    def render(host, cam, state, renderer):
        calls.append((host.data, cam["camera_id"], state["control_step"]))
        if fail == cam["camera_id"]:
            raise RuntimeError("fixture render failure")
        if mutate:
            host.data.qpos[0] += 1
        k = cam["intrinsics"]
        return np.full((k["height"], k["width"], 3), state["control_step"] % 255, dtype=np.uint8), np.eye(4).tolist()
    monkeypatch.setattr(capture, "render_rgb", render)
    monkeypatch.setattr(capture.NativeOnlineCapture, "_renderer", lambda *args: object())
    return calls


@pytest.mark.parametrize("override", [
    {"schema": "offline"}, {"every_n_steps": True}, {"max_frames": 0}, {"max_artifact_bytes": -1},
    {"cameras": []}, {"cameras": ["camera.a", "camera.a"]}, {"output": ""}, {"extra": 1},
])
def test_request_rejects_invalid_before_io(tmp_path, override):
    with pytest.raises(ValueError):
        capture.validate_request(request(tmp_path, **override))
    assert not (tmp_path / "rgb").exists()


@pytest.mark.parametrize("field,value", [("fx", 0), ("fy", float("nan")), ("width", 1.5), ("cx", float("inf"))])
def test_invalid_calibration(tmp_path, field, value):
    r = request(tmp_path); r["cameras"][0]["intrinsics"][field] = value
    with pytest.raises(ValueError): capture.validate_request(r)


def test_duplicate_missing_distorted_and_invalid_pose(tmp_path):
    r = request(tmp_path); r["cameras"][0]["offset"]["frame_id"] = "wrong"
    with pytest.raises(ValueError): capture.validate_request(r)
    r = request(tmp_path); r["cameras"][0]["distortion"]["model"] = "radtan"
    with pytest.raises(ValueError): capture.validate_request(r)
    with pytest.raises(KeyError):
        capture.NativeOnlineCapture(fake_host(), request(tmp_path, cameras=["missing"]),
            episode_id="episode.fixture", scene_ref=REF, runtime_ref=REF, expert_ref=REF, source_sha256={})
    with pytest.raises(ValueError):
        capture.NativeOnlineCapture(fake_host(), request(tmp_path), episode_id="../escape",
            scene_ref=REF, runtime_ref=REF, expert_ref=REF, source_sha256={})
    assert not (tmp_path / "rgb").exists()


def test_periodic_terminal_same_data_hashes_and_fresh_render(tmp_path, monkeypatch):
    host = fake_host(); calls = stub_render(monkeypatch); c = new_capture(host, tmp_path)
    for step in range(5):
        host.control_step = step; host.data.time = 2+step/120; host.data.qpos[0] = step/100
        c.on_state(host.snapshot(step, host.dt_s), {"kind": "control", "targets": {"joint": step/100}})
    e = event(host); c.on_terminal(e, host.snapshot(4, host.dt_s)); c.bind_episode(REF, e)
    m = c.close()
    assert m["status"] == "complete" and m["mode"] == capture.MODE and m["write_finished"]
    assert len(calls) == 8 and all(d is host.data for d, _, _ in calls)
    assert [s for _, _, s in calls] == [0, 0, 2, 2, 4, 4, 4, 4]
    assert [r["sequence"] for r in m["frames"]] == list(range(8))
    assert m["frames"][-1]["callback_id"] != m["frames"][-3]["callback_id"]
    assert m["frames"][-1]["state_sha256"] == m["frames"][-3]["state_sha256"]
    for f in m["frames"]:
        assert f["image"]["sha256"] == sha256_file(f["image"]["path"])
        saved = json.loads(Path(f["callback_source"]["path"]).read_text())
        assert f["callback_source"]["sha256"] == sha256_file(f["callback_source"]["path"])
        assert saved["callback_id"] == sha256_json({k: v for k, v in saved.items() if k != "callback_id"})
        assert saved["state_sha256"] == sha256_json(saved["measured_state"]) == f["state_sha256"]
        assert saved["live_state_sha256"] == sha256_json(saved["live_state"])
        assert f["source_sha256"]["datafarm.render.native_online_capture"] == sha256_file(capture.__file__)
    disk = json.loads(Path(m["manifest_path"]).read_text())
    assert disk["frames"] == m["frames"] and m["manifest_sha256"] == sha256_file(m["manifest_path"])
    assert c.close() == m
    with pytest.raises(FileExistsError): new_capture(host, tmp_path)


@pytest.mark.parametrize("kind", ["renderer", "write", "frame_cap", "byte_cap", "state", "mutation", "partial", "seal", "order"])
def test_failure_retention_not_online_certification(tmp_path, monkeypatch, kind):
    host = fake_host(); stub_render(monkeypatch, fail="camera.wrist" if kind == "renderer" else None,
                                   mutate=kind == "mutation")
    c = new_capture(host, tmp_path, **({"max_frames": 1} if kind == "frame_cap" else
                                      {"max_artifact_bytes": 1} if kind == "byte_cap" else {}))
    if kind == "write":
        real_replace = capture.os.replace
        def fail_image(source, target):
            if str(target).endswith(".png"):
                raise OSError("write failure")
            return real_replace(source, target)
        monkeypatch.setattr(capture.os, "replace", fail_image)
    state = host.snapshot(0, host.dt_s)
    if kind == "state": state["robot"]["q"] = [999.]
    c.on_state(state, {"kind": "initial"})
    if kind == "order": c.on_state(state, {})
    e = event(host, complete=kind != "partial"); c.on_terminal(e, host.snapshot(0, host.dt_s))
    c.bind_episode(REF, {**e, "event_id": "wrong"} if kind == "seal" else e)
    m = c.close()
    assert m["status"] == "failed" and m["frames"]
    assert any(f["status"] == "error" for f in m["frames"]) or m["errors"]
    assert Path(m["manifest_path"]).exists()
    assert json.loads(Path(m["manifest_path"]).read_text())["status"] == "failed"
    assert e["schema"] == "datafarm.terminal-event/1"


def test_terminal_required_duplicate_and_renderer_close_failure(tmp_path, monkeypatch):
    host = fake_host(); stub_render(monkeypatch); c = new_capture(host, tmp_path)
    c.on_state(host.snapshot(0, host.dt_s), {})
    assert c.close()["status"] == "failed"
    c = new_capture(host, tmp_path / "second"); e = event(host)
    c.on_terminal(e, host.snapshot(0, host.dt_s)); c.on_terminal(e, host.snapshot(0, host.dt_s)); c.bind_episode(REF, e)
    c.renderers[(1, 1)] = SimpleNamespace(close=lambda: (_ for _ in ()).throw(RuntimeError("close failed")))
    m = c.close(); assert m["status"] == "failed" and not m["render_closed"]
    assert len([x for x in m["frames"] if x["event_kind"] == "terminal"]) == 2


def test_camera_world_dynamic_link_and_frames():
    h = fake_host(); state = h.snapshot(0, h.dt_s)
    state["entities"]["robot"]["links"]["wrist"]["position_m"] = [1, 2, 3]
    cam = camera("camera.wrist", mount="robot", link="wrist")
    np.testing.assert_allclose(capture.camera_world(cam, h.graph, state)[:3, 3], [1, 2, 3])
    h.graph["frames"] = [{"frame_id": "head.mount", "parent_frame_id": "robot",
                           "pose": {"position_m": [0, 0, 1], "quaternion_xyzw": [0, 0, 0, 1]}}]
    cam = camera(mount="head.mount")
    np.testing.assert_allclose(capture.camera_world(cam, h.graph, state)[:3, 3], [0, 0, 1])
    h.graph["frames"][0]["parent_frame_id"] = "head.mount"
    with pytest.raises(ValueError, match="cyclic"): capture.camera_world(cam, h.graph, state)


def test_native_callback_after_measured_and_optin_only():
    from datafarm.adapters.sim.mujoco_runtime import NativeScene
    order = []
    host = NativeScene.__new__(NativeScene)
    host.recorder = SimpleNamespace(ensure_capacity=lambda *a: order.append("capacity"),
                                   input=lambda *a: order.append("input"), measured=lambda *a: order.append("measured"))
    host.control_step = host.step_attempts = 0; host.command_pending = True; host.dt_s = 1/120
    host.set_targets = lambda t: order.append("targets"); host.begin = lambda n: {}; host.drives = {}
    host._advance = lambda: order.append("advance"); host.snapshot = lambda s, dt: {"control_step": s}
    host.observe = lambda: {}; metadata = {"primitive": "fixture"}
    def callback(state, event):
        assert order[-1] == "measured" and state["control_step"] == 1
        event["primitive"] = "mutated copy"; order.append("callback")
    host.on_state_call = callback; host.step({}, metadata)
    assert order == ["capacity", "targets", "input", "advance", "measured", "callback"]
    assert metadata == {"primitive": "fixture"}
    host.on_state_call = None; host.step({}, metadata); assert order.count("callback") == 1


def _production_fixture(tmp_path, monkeypatch):
    """Admission mocked; exercise actual EpisodeRecorder + entry lifecycle only."""
    from datafarm.entry import native_scene_rollout as entry
    from datafarm.kernel.store import ArtifactStore
    from datafarm.ir import scene_graph
    from b_contract_fixtures import state
    store = ArtifactStore(tmp_path / "store")
    ref = lambda kind: store.put_json(kind, {}).to_dict()
    urdf = store.put_bytes("robot.urdf", b"<robot/>", media_type="application/xml").to_dict()
    record = store.put_json("ir.asset-record", {"files": [{"format": "urdf", "artifact": urdf}]}).to_dict()
    source = store.put_bytes("request-source", b"fixture", media_type="text/plain").to_dict()
    rr = store.put_json("task-request", {"request_id": "request.a", "original_request_ref": source}).to_dict()
    profile = SimpleNamespace(max_total_control_steps=10, to_dict=lambda: {"max_total_control_steps": 10})
    package = store.put_json("sim.mujoco-asset-manifest", {"identity": {"record": record, "mujoco": "fixture"}}).to_dict()
    bundle = store.put_json("sim.mujoco-asset-bundle", {"assets": {"asset.a": package}}).to_dict()
    evidence = store.put_json("scene.check-evidence", {"ok": True, "asset_bundle": bundle}).to_dict()
    runtime = {"version": "fixture", "binding_sha256": "b"*64, "control_dt_s": 1/120,
               "control_profile": profile.to_dict(), "solver": {}, "physics_dt_s": 1/960,
               "initial_joint_positions": {}, "settle_steps": 0, "assembly_evidence": evidence}
    rt = store.put_json("sim.runtime-profile", runtime).to_dict()
    graph = {"backend": scene_graph.NATIVE_MUJOCO_BACKEND, "runtime_profile": rt, "asset_bundle": bundle,
             "assets": [{"asset_id": "asset.a", "record": record}], "scene_id": "scene.a",
             "checks": {"settle": {"stable": True}, "penetration": {"ok": True}, "reachability": {"ok": True}},
             "nodes": [{"node_id": n} for n in ["robot", "object.a"]]}
    sr = store.put_json("ir.scene-graph", graph).to_dict()
    task = store.put_json("task-ir", {"payload": {"task_id": "task.a", "task_revision": "rev.a",
        "request_id": "request.a", "scene_id": "scene.a", "roles": [], "demand": "fixture",
        "stage_graph": {}, "predicates": [], "forbidden_shortcuts": [], "skill_evidence": []}, "schema": "datafarm.task-ir",
        "artifact_id": "rev.a", "schema_version": "1.0.0", "created_at": "2026-12-10T00:00:00Z",
        "producer": "fixture", "evidence": [sr], "predecessors": [rr]}).to_dict()
    er = store.put_bytes("expert", b"fixture expert", media_type="text/x-python").to_dict()
    monkeypatch.setattr(scene_graph, "validate", lambda g: None)
    monkeypatch.setattr(entry, "verify_contract", lambda *a, **kw: None)
    monkeypatch.setattr(entry, "validate_task_payload", lambda p: p)
    monkeypatch.setattr(entry, "validate_request", lambda r: r)
    monkeypatch.setattr("datafarm.simulation.robot_binding.verify_binding", lambda b: None)
    host = SimpleNamespace(graph=graph, manifest={"version": "fixture"}, binding={"binding_sha256": "b"*64,
        "descriptor": {"source_sha256": urdf["sha256"]}}, profile=profile, solver_config={},
        model=SimpleNamespace(opt=SimpleNamespace(timestep=1/960)), record_refs={"asset.a": record},
        nodes={"robot": "asset.a", "object.a": "asset.a"}, robot_node="robot", control_step=0,
        step_attempts=0, healthy=True, step_outcome_unknown=False, dt_s=1/120, reset=lambda *a: None)
    def snapshot(step, dt):
        result = state(step); result["time_s"] = step*dt; return result
    host.snapshot = snapshot
    args = dict(store=store, task_ref=task, scene_ref=sr, runtime_ref=rt, expert_ref=er,
        task_contract_ref=ref("task-contract"), native_host=host, control_profile=profile,
        initial_joint_positions={}, settle_steps=0, max_bytes=100000, attempt_id="attempt.a")
    return entry, host, args


@pytest.mark.parametrize("enabled,expert_fails", [(False, False), (True, False), (True, True)])
def test_entry_terminal_before_recorder_close_and_legacy_compatibility(tmp_path, monkeypatch, enabled, expert_fails):
    entry, host, args = _production_fixture(tmp_path, monkeypatch)
    order = []
    class Capture:
        def __init__(self, h, req, **kw): self.host = h
        def on_state(self, state, event):
            assert not self.host.recorder.closed; order.append("initial")
        def on_terminal(self, event, state):
            assert not self.host.recorder.closed; order.append("terminal")
        def bind_episode(self, ref, event):
            assert self.host.recorder.closed; order.append("bind")
        def close(self):
            order.append("close"); return {"status": "complete", "manifest_path": "fixture", "manifest_sha256": "c"*64}
    monkeypatch.setattr(capture, "NativeOnlineCapture", Capture)
    def expert(actions, source):
        order.append("expert")
        if expert_fails: raise RuntimeError("fixture error")
    result = entry.record_native_episode(**args, expert_executor=expert,
                                       **({"online_capture": request(tmp_path)} if enabled else {}))
    assert result["task_success"] is None and result["judgement"] == "unverified"
    assert ("online_capture" in result) == enabled
    assert order == (["initial", "expert", "terminal", "bind", "close"] if enabled else ["expert"])
    assert result["execution_status"] == ("error" if expert_fails else "completed")
    if enabled: assert host.on_state_call is None
    else: assert not hasattr(host, "on_state_call")


@pytest.mark.skipif(os.environ.get("MUJOCO_GL") != "egl", reason="explicit EGL runtime required")
@pytest.mark.parametrize("fx", [100., 120., 150.])
def test_real_same_advancing_mjdata_freecamera_pixel_calibration(tmp_path, fx):
    """Real RGB pinhole calibration and dynamic wrist mount; not production visual admission."""
    mj = pytest.importorskip("mujoco")
    model = mj.MjModel.from_xml_string('''<mujoco><option gravity="0 0 0" timestep="0.008333333333333333"/>
    <visual><global offwidth="200" offheight="140"/></visual><worldbody>
    <body name="marker" pos=".1 -.06 1"><freejoint/><geom type="sphere" size=".035" rgba="1 0 0 1" mass="1"/></body>
    <body name="wrist" pos="0 0 0"><joint type="slide" axis="1 0 0"/><geom type="sphere" size=".001" rgba="0 0 0 0" mass="1"/></body>
    </worldbody></mujoco>''')
    data = mj.MjData(model); mj.mj_forward(model, data)
    host = SimpleNamespace(model=model, data=data, control_step=0, dt_s=1/120, graph={"cameras": [], "frames": []})
    def snapshot(step, dt):
        p = data.xpos[model.body("wrist").id].tolist()
        return {"control_step": step, "time_s": step*dt, "entities": {"robot": {
            "position_m": [0, 0, 0], "quaternion_xyzw": [0, 0, 0, 1], "links": {"wrist": {
            "position_m": p, "quaternion_xyzw": [0, 0, 0, 1]}}}}}
    host.snapshot = snapshot
    arrays = {k: getattr(model, k).copy() for k in ("geom_pos", "geom_size", "geom_rgba", "geom_contype", "geom_conaffinity", "geom_friction", "geom_solref", "geom_solimp", "body_mass", "body_inertia", "jnt_range", "dof_damping", "dof_armature", "eq_data", "actuator_gainprm", "actuator_biasprm")}
    original_options = {k: deepcopy(getattr(model.opt, k)) for k in ("timestep", "integrator", "solver", "cone", "impratio", "disableflags", "enableflags", "gravity") }
    r = request(tmp_path, every_n_steps=1)
    for cam in r["cameras"]: cam["intrinsics"]["fx"] = fx
    c = capture.NativeOnlineCapture(host, r, episode_id="episode.fixture", scene_ref=REF,
        runtime_ref=REF, expert_ref=REF, source_sha256={"fixture": "b"*64})
    for step in range(3):
        if step:
            data.qvel[0] = .1; data.qvel[6] = .03
            mj.mj_step(model, data); mj.mj_forward(model, data); host.control_step += 1
        q, v, clock = data.qpos.copy(), data.qvel.copy(), data.time
        c.on_state(snapshot(step, host.dt_s), {"kind": "fixture_step"})
        np.testing.assert_array_equal(q, data.qpos); np.testing.assert_array_equal(v, data.qvel); assert data.time == clock
    e = event(host); c.on_terminal(e, snapshot(2, host.dt_s)); c.bind_episode(REF, e); m = c.close()
    assert m["status"] == "complete", m["frames"]
    assert model.ncam == 0 and host.data is data
    from PIL import Image
    for f in m["frames"]:
        rgb = np.array(Image.open(f["image"]["path"]))
        mask = ((rgb[:, :, 0].astype(int) > rgb[:, :, 1].astype(int)*2+15) &
                (rgb[:, :, 0].astype(int) > rgb[:, :, 2].astype(int)*2+15))
        y, x = np.nonzero(mask); assert len(x) > 10
        world = np.array(f["T_world_camera_opencv"])
        point = np.array([.1 + f["control_step"]*.1/120, -.06, 1.])
        optical = world[:3, :3].T @ (point-world[:3, 3])
        k = f["intrinsics"]
        assert x.mean() == pytest.approx(k["fx"]*optical[0]/optical[2]+k["cx"], abs=2)
        assert y.mean() == pytest.approx(k["fy"]*optical[1]/optical[2]+k["cy"], abs=2)
    for k, v in arrays.items(): np.testing.assert_array_equal(v, getattr(model, k))
    for k, v in original_options.items(): np.testing.assert_array_equal(v, getattr(model.opt, k))
    wrist = [f["T_world_camera_opencv"][0][3] for f in m["frames"] if f["camera_id"] == "camera.wrist"]
    assert wrist[0] != wrist[1]


@pytest.mark.parametrize("failure", ["init", "initial", "terminal", "bind", "close", "occupied"])
def test_entry_capture_failure_cleanup_preserves_physics_verdict(tmp_path, monkeypatch, failure):
    entry, host, args = _production_fixture(tmp_path, monkeypatch)
    original = lambda *a: None
    if failure == "occupied": host.on_state_call = original
    closed = []
    class Failing:
        def __init__(self, h, r, **kw):
            if failure == "init": raise RuntimeError("init fail")
        def on_state(self, *args):
            if failure == "initial": raise RuntimeError("initial fail")
        def on_terminal(self, *args):
            if failure == "terminal": raise RuntimeError("terminal fail")
        def bind_episode(self, *args):
            if failure == "bind": raise RuntimeError("bind fail")
        def close(self):
            closed.append(True)
            if failure == "close": raise RuntimeError("close fail")
            return {"status": "failed", "manifest_path": "fixture", "manifest_sha256": "c"*64}
    monkeypatch.setattr(capture, "NativeOnlineCapture", Failing)
    seen = []
    result = entry.record_native_episode(**args, expert_executor=lambda *a: seen.append(True),
                                       online_capture=request(tmp_path))
    assert seen == [True] and result["execution_status"] == "completed" and result["reason_code"] == "EXPERT_RETURNED"
    assert result["online_capture"]["status"] == "failed" and result["trace_complete"]
    assert getattr(host, "on_state_call", None) is (original if failure == "occupied" else None)
    if failure not in ("init", "occupied"): assert closed
    report = Path(result["online_capture"]["manifest_path"])
    assert report.exists() and sha256_file(report) == result["online_capture"]["manifest_sha256"]
    assert json.loads(report.read_text())["status"] == "failed"


def test_entry_actual_capture_protocol_episode_binding(tmp_path, monkeypatch):
    entry, host, args = _production_fixture(tmp_path, monkeypatch)
    host.data = fake_host().data
    stub_render(monkeypatch)
    result = entry.record_native_episode(**args, expert_executor=lambda *a: None,
                                       online_capture=request(tmp_path))
    assert result["execution_status"] == "completed" and result["online_capture"]["status"] == "complete"
    m = json.loads(Path(result["online_capture"]["manifest_path"]).read_text())
    assert m["episode_ref"] == result["episode_ref"] and m["terminal_event"]["episode_id"] == result["episode_id"]
    assert [f["event_kind"] for f in m["frames"]] == ["periodic", "periodic", "terminal", "terminal"]
    assert host.on_state_call is None


def test_unavailable_output_failure_receipt_explicit(tmp_path):
    blocked = tmp_path / "file"; blocked.write_text("not directory")
    r = request(tmp_path, output=str(blocked))
    m = capture.capture_failure(fake_host(), r, episode_id="episode.fixture", scene_ref=REF,
        runtime_ref=REF, expert_ref=REF, source_sha256={}, stage="setup", error=OSError("fixture"))
    assert m["status"] == "failed" and not m["write_finished"] and m["manifest_path"] is None
    assert [e["stage"] for e in m["errors"]] == ["setup", "failure_receipt_write"]


def test_missing_periodic_gap_and_model_clock_error(tmp_path, monkeypatch):
    stub_render(monkeypatch)
    for name in ("missing", "gap", "clock"):
        host = fake_host(); c = new_capture(host, tmp_path / name)
        if name != "missing": c.on_state(host.snapshot(0, host.dt_s), {})
        host.control_step = 2; host.data.time = 2+2/120 if name != "clock" else 500.
        if name != "missing": c.on_state(host.snapshot(2, host.dt_s), {})
        e = event(host); c.on_terminal(e, host.snapshot(2, host.dt_s)); c.bind_episode(REF, e)
        assert c.close()["status"] == "failed"


@pytest.mark.parametrize("artifact", ["image", "callback"])
def test_close_rehash_detects_changed_artifact(tmp_path, monkeypatch, artifact):
    host = fake_host(); stub_render(monkeypatch); c = new_capture(host, tmp_path)
    c.on_state(host.snapshot(0, host.dt_s), {}); e = event(host)
    c.on_terminal(e, host.snapshot(0, host.dt_s)); c.bind_episode(REF, e)
    path = c.frames[0]["image"]["path"] if artifact == "image" else c.callbacks[0]["path"]
    Path(path).write_bytes(b"corrupt fixture")
    m = c.close(); assert m["status"] == "failed"
    assert any(x["stage"] == "write_readback" for x in m["errors"])


def test_renderer_init_failure_retained_and_does_not_retry_existing_experiment(tmp_path):
    host = fake_host()
    c = capture.NativeOnlineCapture(host, request(tmp_path), episode_id="episode.fixture",
        scene_ref=REF, runtime_ref=REF, expert_ref=REF, source_sha256={},
        renderer_factory=lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("EGL init fixture")))
    c.on_state(host.snapshot(0, host.dt_s), {}); e = event(host)
    c.on_terminal(e, host.snapshot(0, host.dt_s)); c.bind_episode(REF, e)
    m = c.close()
    assert m["status"] == "failed" and all("EGL init fixture" in f["reason"] for f in m["frames"])
    assert host.control_step == 0 and host.data.time == 2.


def test_real_native_scene_step_same_host_callback_and_measured_order(tmp_path, monkeypatch):
    from test_native_control_governor import host as make_host
    h = make_host(tmp_path); calls = stub_render(monkeypatch)
    c = capture.NativeOnlineCapture(h, request(tmp_path, cameras=[camera()], every_n_steps=1),
        episode_id="episode.fixture", scene_ref=REF, runtime_ref=REF, expert_ref=REF, source_sha256={})
    measured = []
    h.recorder = SimpleNamespace(ensure_capacity=lambda *a: None, input=lambda *a: None,
        measured=lambda state: measured.append(state))
    def callback(state, action):
        assert measured[-1] == state
        c.on_state(state, action)
    h.on_state_call = callback
    c.on_state(h.snapshot(0, h.dt_s), {"kind": "initial"})
    for _ in range(2): h.step({"slide": .001}, {"primitive": "fixture"})
    e = event(h); c.on_terminal(e, h.snapshot(2, h.dt_s)); c.bind_episode(REF, e); m = c.close()
    assert m["status"] == "complete" and len(measured) == 2
    assert all(data is h.data for data, _, _ in calls)
    assert h.control_step == 2 and h.step_attempts == 2 and h.data.time == pytest.approx(2/120)


@pytest.mark.parametrize("failure", ["seal", "store"])
def test_entry_cleanup_even_on_episode_seal_or_store_failure(tmp_path, monkeypatch, failure):
    entry, host, args = _production_fixture(tmp_path, monkeypatch)
    closed = []
    class Capture:
        def __init__(self, *a, **kw): pass
        def on_state(self, *a): pass
        def on_terminal(self, *a): pass
        def bind_episode(self, *a): pass
        def close(self):
            closed.append(True); return {"status": "failed", "manifest_path": None, "manifest_sha256": None}
    monkeypatch.setattr(capture, "NativeOnlineCapture", Capture)
    if failure == "seal":
        monkeypatch.setattr(entry.EpisodeRecorder, "finish", lambda *a: (_ for _ in ()).throw(ValueError("seal fixture")))
    else:
        monkeypatch.setattr(args["store"], "put_document", lambda *a: (_ for _ in ()).throw(ValueError("store fixture")))
    with pytest.raises(ValueError, match=failure+" fixture"):
        entry.record_native_episode(**args, expert_executor=lambda *a: None, online_capture=request(tmp_path))
    assert closed == [True] and host.on_state_call is None



def test_entry_unexpected_callback_exception_is_manifest_only(tmp_path, monkeypatch):
    entry, host, args = _production_fixture(tmp_path, monkeypatch)
    closed = []
    class Capture:
        def __init__(self, *a, **kw): pass
        def on_state(self, state, action):
            if action.get("kind") != "native_initial_state": raise RuntimeError("unexpected callback fault")
        def on_terminal(self, *a): pass
        def bind_episode(self, *a): pass
        def close(self):
            closed.append(True); return {"status": "complete", "manifest_path": "fixture", "manifest_sha256": "c"*64}
    monkeypatch.setattr(capture, "NativeOnlineCapture", Capture)
    def expert(*a): host.on_state_call(host.snapshot(0, host.dt_s), {"kind": "unexpected_fixture"})
    result = entry.record_native_episode(**args, expert_executor=expert, online_capture=request(tmp_path))
    assert result["execution_status"] == "completed" and result["reason_code"] == "EXPERT_RETURNED"
    assert result["online_capture"]["status"] == "failed" and closed == [True] and host.on_state_call is None
    m = json.loads(Path(result["online_capture"]["manifest_path"]).read_text())
    assert m["errors"][0]["stage"] == "on_state"



def _assert_host_interval(interval):
    from datetime import datetime
    start, end = interval["start"], interval["end"]
    assert start["monotonic_ns"] <= end["monotonic_ns"]
    assert start["pid"] == end["pid"] == os.getpid()
    for stamp in (start, end):
        assert stamp["utc"].endswith("Z")
        utc = datetime.fromisoformat(stamp["utc"].replace("Z", "+00:00"))
        assert utc.utcoffset().total_seconds() == 0
        assert abs(utc.timestamp() - stamp["unix_time_ns"] / 1e9) < 1e-5
    assert interval["latency_s"] == (end["monotonic_ns"]-start["monotonic_ns"])/1e9
    assert interval["latency_s"] >= 0


def test_actual_host_utc_monotonic_frame_callback_and_close_flush(tmp_path, monkeypatch):
    import time
    host = fake_host(); stub_render(monkeypatch)
    started_wall_ns, started_mono_ns = time.time_ns(), time.monotonic_ns()
    c = new_capture(host, tmp_path)
    for step in range(3):
        host.control_step = step; host.data.time = 2+step/120
        c.on_state(host.snapshot(step, host.dt_s), {"kind": "measured"})
    e = event(host); c.on_terminal(e, host.snapshot(2, host.dt_s)); c.bind_episode(REF, e); m = c.close()
    finished_wall_ns, finished_mono_ns = time.time_ns(), time.monotonic_ns()
    assert m["status"] == "complete" and len(m["callback_invocations"]) == 4
    assert m["host_clock"]["simulation_time"] == "separate_not_host_time"
    for invocation in m["callback_invocations"]:
        _assert_host_interval(invocation["host_timing"])
    for f in m["frames"]:
        for stage in ("capture", "render", "png_encode", "image_write", "frame_record_write", "frame_completion_write"):
            interval = f["host_timing"][stage]; _assert_host_interval(interval)
            assert started_mono_ns <= interval["start"]["monotonic_ns"] <= interval["end"]["monotonic_ns"] <= finished_mono_ns
            assert started_wall_ns <= interval["start"]["unix_time_ns"] <= finished_wall_ns
        assert f["host_timing"]["render"]["end"]["monotonic_ns"] <= f["host_timing"]["image_write"]["start"]["monotonic_ns"]
        assert f["write_finished"] and f["host_timing"]["image_write"]["status"] == "complete"
        assert f["time_s"] == f["control_step"]/120 and f["model_time_s"] == 2+f["time_s"]
        receipt = f["write_receipt"]; assert sha256_file(receipt["path"]) == receipt["sha256"]
        saved = json.loads(Path(receipt["path"]).read_text())
        assert saved["image_write_finished"] and saved["host_timing"]["frame_record_write"]["status"] == "complete"
        _assert_host_interval(saved["host_timing"]["image_write"])
    for reference in m["callbacks"]:
        for stage in ("capture", "render", "write", "source_state_write", "completion_write"):
            _assert_host_interval(reference["host_timing"][stage])
        receipt = reference["completion"]; assert sha256_file(receipt["path"]) == receipt["sha256"]
        saved = json.loads(Path(receipt["path"]).read_text()); assert saved["write_finished"]
        _assert_host_interval(saved["host_timing"]["capture"])
        _assert_host_interval(saved["host_timing"]["render"])
        _assert_host_interval(saved["host_timing"]["write"])
    for stage in ("manifest_write", "close_flush", "close_receipt_write"):
        _assert_host_interval(m["host_timing"][stage])
    close = m["close_flush_receipt"]; assert sha256_file(close["path"]) == close["sha256"]
    saved = json.loads(Path(close["path"]).read_text())
    assert saved["write_finished"] and saved["pending_writes"] == 0
    assert saved["manifest_sha256"] == sha256_file(saved["manifest_path"])
    _assert_host_interval(saved["host_timing"]["manifest_write"])
    assert m["host_timing"]["close_flush"]["end"]["monotonic_ns"] >= saved["host_timing"]["manifest_write"]["end"]["monotonic_ns"]
    assert c.close() == m


@pytest.mark.parametrize("failure", ["render", "image_write", "frame_record_write", "renderer_close"])
def test_failed_operations_keep_host_end_and_latency(tmp_path, monkeypatch, failure):
    host = fake_host(); stub_render(monkeypatch, fail="camera.wrist" if failure == "render" else None)
    c = new_capture(host, tmp_path)
    if failure == "image_write":
        real_replace = capture.os.replace
        def fail_image(source, target):
            if str(target).endswith(".png"):
                raise OSError("imagewrite fixture")
            return real_replace(source, target)
        monkeypatch.setattr(capture.os, "replace", fail_image)
    if failure == "frame_record_write" and os.name == "nt":
        pytest.skip("Linux /proc fd inspection")
    if failure == "frame_record_write":
        real_fsync = capture.os.fsync
        calls = []
        def fsync(fd):
            path = os.readlink(f"/proc/self/fd/{fd}")
            if path.endswith("frames.jsonl"):
                calls.append(path); raise OSError("record fsync fixture")
            return real_fsync(fd)
        monkeypatch.setattr(capture.os, "fsync", fsync)
    c.on_state(host.snapshot(0, host.dt_s), {}); e = event(host)
    c.on_terminal(e, host.snapshot(0, host.dt_s)); c.bind_episode(REF, e)
    if failure == "renderer_close":
        c.renderers[(1, 1)] = SimpleNamespace(close=lambda: (_ for _ in ()).throw(RuntimeError("closefixture")))
    m = c.close(); assert m["status"] == "failed"
    if failure == "renderer_close":
        interval = m["renderer_close_flush"][0]["renderer_close_flush"]
        assert interval["status"] == "failed"; _assert_host_interval(interval)
    else:
        bad = [f for f in m["frames"] if f["host_timing"][failure]["status"] == "failed"]
        assert bad
        for row in bad: _assert_host_interval(row["host_timing"][failure])
    assert host.control_step == 0 and host.data.time == 2.


def test_wall_clock_reversal_does_not_corrupt_monotonic_latency(monkeypatch):
    wall = iter([2_000_000_000, 1_000_000_000]); mono = iter([123_000_000_000, 123_100_000_000])
    monkeypatch.setattr(capture.time, "time_ns", lambda: next(wall))
    monkeypatch.setattr(capture.time, "monotonic_ns", lambda: next(mono))
    a, b = capture.host_stamp(), capture.host_stamp(); interval = capture.host_interval(a, b)
    assert b["unix_time_ns"] < a["unix_time_ns"]
    assert interval["latency_s"] == .1


def test_no_render_attempt_explicit_timing_and_failed_write_receipt(tmp_path, monkeypatch):
    host = fake_host(); stub_render(monkeypatch); c = new_capture(host, tmp_path)
    wrong = host.snapshot(0, host.dt_s); wrong["time_s"] = 999.
    c.on_state(wrong, {}); e = event(host); c.on_terminal(e, host.snapshot(0, host.dt_s)); c.bind_episode(REF, e)
    m = c.close(); assert m["status"] == "failed"
    first = m["frames"][0]
    assert first["host_timing"]["render"] == {"status": "not_attempted", "start": None, "end": None, "latency_s": None}
    assert first["host_timing"]["image_write"]["status"] == "not_attempted"
    _assert_host_interval(first["host_timing"]["capture"])
    f = capture.capture_failure(host, request(tmp_path / "failure"), episode_id="episode.fixture",
        scene_ref=REF, runtime_ref=REF, expert_ref=REF, source_sha256={}, stage="setup", error=OSError("fixture"))
    assert f["write_finished"] and f["status"] == "failed"
    _assert_host_interval(f["host_timing"]["failure_receipt_write"])



@pytest.mark.parametrize("receipt_type", ["frame.write_receipt", "callback.completion"])
@pytest.mark.parametrize("damage", ["delete", "tamper"])
def test_close_rejects_missing_or_corrupt_completion_receipts(tmp_path, monkeypatch, receipt_type, damage):
    """B1: intact PNG/source state cannot substitute for detached write evidence."""
    host = fake_host(); stub_render(monkeypatch); c = new_capture(host, tmp_path)
    c.on_state(host.snapshot(0, host.dt_s), {})
    e = event(host); c.on_terminal(e, host.snapshot(0, host.dt_s)); c.bind_episode(REF, e)
    assert not c.errors and all(f["status"] == "ok" for f in c.frames)
    reference = c.frames[0]["write_receipt"] if receipt_type == "frame.write_receipt" else c.callbacks[0]["completion"]
    path = Path(reference["path"])
    assert sha256_file(path) == reference["sha256"]
    if damage == "delete":
        path.unlink()  # Only this test's own temporary receipt, never source artifacts.
    else:
        path.write_bytes(path.read_bytes() + b"\ncorrupt B1 test receipt\n")
    assert all(sha256_file(f["image"]["path"]) == f["image"]["sha256"] for f in c.frames)
    assert all(sha256_file(r["path"]) == r["sha256"] for r in c.callbacks)
    m = c.close()
    assert m["status"] == "failed"
    errors = [r for r in m["errors"] if r.get("artifact_type") == receipt_type]
    assert errors and all(r["stage"] == "write_readback" for r in errors)
    assert ("FileNotFoundError" if damage == "delete" else "HASH_MISMATCH") in errors[0]["reason"]
    disk = json.loads(Path(m["manifest_path"]).read_text())
    assert disk["status"] == "failed" and disk["errors"] == m["errors"]
    close = json.loads(Path(m["close_flush_receipt"]["path"]).read_text())
    assert close["status"] == "failed" and close["manifest_sha256"] == sha256_file(m["manifest_path"])
    assert m["terminal_event"] == e and host.control_step == 0 and host.data.time == 2.
