"""CPU-only contract tests; no GPU or physical/visual acceptance claims."""
import ast
from copy import deepcopy
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("light_diagnostic", ROOT / "tools/isaac_light_diagnostic.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)


def graph_spec():
    from test_isaac_qualification_contract import graph_spec as fixture
    graph, spec = fixture()
    spec["engine"] = "isaac_rtx"
    spec["lights"] = [{"light_id": "dome", "type": "dome", "intensity": 1200,
                       "color_temperature": 6500}]
    spec["variants"][0]["light_set"] = ["dome"]
    return graph, spec


def test_only_light_variable_and_source_unchanged():
    graph, spec = graph_spec()
    old = deepcopy(spec)
    pair = tool.paired_specs(spec, graph)
    assert spec == old == pair["baseline"]
    changed = deepcopy(pair["candidate"])
    assert changed["lights"][0]["intensity"] == 120
    changed["lights"][0]["intensity"] = 1200
    assert changed == old


@pytest.mark.parametrize("change", ["backend", "intensity", "two_domes", "materials", "capture"])
def test_unsupported_appearance_fail_closed(change):
    graph, spec = graph_spec()
    if change == "backend":
        spec["engine"] = "newton_warp"
    elif change == "intensity":
        spec["lights"][0]["intensity"] = 1000
    elif change == "two_domes":
        spec["lights"].append({**spec["lights"][0], "light_id": "other"})
        spec["variants"][0]["light_set"].append("other")
    elif change == "materials":
        spec["variants"][0]["material_set"] = ["unknown"]
    else:
        spec["capture"] = {}
    with pytest.raises(ValueError):
        tool.paired_specs(spec, graph)


def test_independent_outputs_no_overwrite(tmp_path):
    root = tool.fresh_output(tmp_path / "run")
    a = tool.fresh_output(root / "baseline")
    b = tool.fresh_output(root / "candidate")
    assert a != b
    (a / "failure.json").write_text("old failure")
    with pytest.raises(FileExistsError):
        tool.fresh_output(a)
    assert (a / "failure.json").read_text() == "old failure"


def test_no_online_finish_no_physics_step_no_extra_cameras():
    tree = ast.parse((ROOT / "tools/isaac_light_diagnostic.py").read_text(encoding="utf-8-sig"))
    calls = [n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]
    assert not {"finish", "step", "add_cameras", "on_state"} & set(calls)
    assert {"write_state", "readback_error", "_capture", "render"} <= set(calls)
    assert tool.MODE == "offline_state_playback_light_diagnostic"


def test_replay_same_periodic_and_offstride_terminal(monkeypatch):
    from datafarm.adapters.render.isaac import online_capture
    import sys
    import numpy as np
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(tensor=lambda value, **kw: value))
    monkeypatch.setattr(online_capture, "measured_camera_world", lambda *a: np.eye(4))
    frames = []
    calls = []
    camera = SimpleNamespace(set_world_poses=lambda *a, **kw: calls.append(kw))
    capture = SimpleNamespace(spec={"views": [{"view_id": "top", "fps": 30}]}, graph={}, descriptor={},
        cameras={"top": camera}, frames={"top": []})
    def take(view, state):
        frames.append(state["control_step"])
        capture.frames["top"].append({"segmentation": {"ref": {}}, "native_mapping": {"reliable": True}})
    capture._capture = take
    player = SimpleNamespace(write_state=lambda s, k: calls.append(k), readback_error=lambda: (0, 0, 0),
        sim=SimpleNamespace(device="cpu", render=lambda: None))
    payload = {"state_trace": [{"control_step": i, "time_s": i / 120} for i in range(6)]}
    errors = tool.replay_frames(player, capture, payload, warmup=1, passes=1)
    assert frames == [0, 4, 5]
    assert [r["control_step"] for r in errors] == frames
    assert all(c["convention"] == "ros" for c in calls if isinstance(c, dict))
    player.readback_error = lambda: (float("nan"), 0, 0)
    with pytest.raises(ValueError, match="readback"):
        tool.replay_frames(player, capture, payload, warmup=1, passes=1)


def test_missing_unsealed_source_rejected_before_scene(tmp_path):
    (tmp_path / "store").mkdir()
    episode = tmp_path / "episode.json"
    episode.write_text('{"episode_ref":null,"reason_code":"BUDGET"}')
    with pytest.raises(ValueError, match="sealed Episode"):
        tool.load_source(tmp_path, episode, tmp_path / "not-read.json")


def test_corrupted_store_rejected(tmp_path):
    from datafarm.kernel.store import ArtifactIntegrityError, ArtifactStore
    from datafarm.kernel.artifacts import ArtifactRef
    store = ArtifactStore(tmp_path / "store")
    ref = ArtifactRef(kind="episode-ir", sha256="a" * 64)
    path = store._path(ref.sha256, ref.media_type)
    path.parent.mkdir(parents=True)
    path.write_text("{}")
    episode = tmp_path / "episode.json"
    episode.write_text(__import__("json").dumps({"episode_ref": ref.to_dict()}))
    with pytest.raises(ArtifactIntegrityError, match="digest mismatch"):
        tool.load_source(tmp_path, episode, tmp_path / "not-read.json")


def test_actual_runtime_pair_detects_other_changes():
    usd = {"lights": {"dome": {"type": "DomeLight", "attributes": {
        "inputs:intensity": 1200, "inputs:exposure": 0}}}, "cameras": {"top": {"focalLength": 24}}}
    base = {"source_pin": {}, "renderer_settings": {}, "renderer_config_readback": {},
            "tone_settings": {"exposureMode": None}, "usd_before": usd, "usd_after": deepcopy(usd)}
    candidate = deepcopy(base)
    for phase in ("usd_before", "usd_after"):
        candidate[phase]["lights"]["dome"]["attributes"]["inputs:intensity"] = 120
    reports = {"baseline": base, "candidate": candidate}
    tool.compare_runtime(reports)
    candidate["usd_after"]["cameras"]["top"]["focalLength"] = 25
    with pytest.raises(ValueError, match="properties differ"):
        tool.compare_runtime(reports)


def test_legal_sealed_source_uses_existing_validators(tmp_path, monkeypatch):
    from datafarm.expert.episode import EpisodeRecorder
    from datafarm.kernel.store import ArtifactStore
    from b_contract_fixtures import SETUP, state
    import render_episode
    import json
    setup = deepcopy(SETUP)
    setup["control_dt_s"] = 1 / 120
    r = EpisodeRecorder(setup, max_steps=8, max_bytes=50000)
    r.initial(state(0))
    payload = r.finish("completed", "DONE")
    store = ArtifactStore(tmp_path / "store")
    ref = store.put_document(r.document(payload, created_at="2026-12-13T00:00:00Z")).to_dict()
    graph, spec = graph_spec()
    spec["episode"] = ref
    spec_ref = store.put_json("ir.render-spec", spec).to_dict()
    (tmp_path / "episode.json").write_text(json.dumps({"episode_ref": ref}))
    (tmp_path / "spec.json").write_text(json.dumps({"render_spec": spec_ref}))
    (tmp_path / "prepared.json").write_text("{}")
    observed = []
    def bound(store, value, prepared, **kw):
        observed.append((value, kw))
        return {"graph": graph, "scene_ref": setup["scene_ref"]}
    monkeypatch.setattr(render_episode, "load_bound_scene", bound)
    result = tool.load_source(tmp_path, tmp_path / "episode.json", tmp_path / "spec.json")
    assert result[1] == ref
    assert observed[0][0] == payload
    assert observed[0][1]["claimed"] == setup["scene_ref"]
    spec["episode"]["sha256"] = "c" * 64
    wrong = store.put_json("ir.render-spec", spec).to_dict()
    (tmp_path / "spec.json").write_text(json.dumps({"render_spec": wrong}))
    with pytest.raises(ValueError, match="another Episode"):
        tool.load_source(tmp_path, tmp_path / "episode.json", tmp_path / "spec.json")


@pytest.mark.parametrize("value,bound", [(1200, 600), (True, True), (0, 0), (1200, None)])
def test_timeout_binding_fail_closed(value, bound):
    with pytest.raises(ValueError, match="timeout binding"):
        tool.validate_timeout_binding({"child_timeout_s": value}, {"timeout_s": bound})


def test_timeout_and_underlying_source_pins(tmp_path):
    tool.validate_timeout_binding({"child_timeout_s": 1800}, {"timeout_s": 1800})
    for name in ("episode", "spec", "ready"):
        (tmp_path / name).write_text("{}")
    (tmp_path / "prepared.json").write_text("{}")
    config = {"work": str(tmp_path), "episode": str(tmp_path / "episode"),
              "spec": str(tmp_path / "spec"), "server_ready": str(tmp_path / "ready")}
    pins = tool.source_pin(config)
    assert "src/datafarm/adapters/render/isaac/playback.py" in pins["checkout_python"]
    assert "src/datafarm/adapters/sim/scene_runtime.py" in pins["checkout_python"]
    assert "tools/isaac_lab_qualification.py" in pins["checkout_python"]
    assert pins["readiness"]


@pytest.mark.parametrize("value", [None, {}])
def test_no_renderer_override_preserves_absence(value):
    graph, spec = graph_spec()
    assert tool.renderer_override(spec, value) is None


def test_explicit_renderer_override_preserved():
    graph, spec = graph_spec()
    assert tool.renderer_override(spec, {"enable_scene_partitioning": False}) == {"enable_scene_partitioning": False}
    with pytest.raises(ValueError):
        tool.renderer_override(spec, {"enable_scene_partitioning": 0})


def test_paired_camera_noise_only_not_source_mutation():
    row = {"control_step": 0, "time_s": 0.0, "state_sha256": "a" * 64,
           "T_world_camera": {"position_m": [0., 0., 0.], "quaternion_xyzw": [0., 0., 0., 1.]}}
    reports = {arm: {"frames": {"top": [deepcopy(row)]}} for arm in ("baseline", "candidate")}
    reports["candidate"]["frames"]["top"][0]["T_world_camera"]["position_m"][0] = 1e-8
    assert tool.compare_frame_sources(reports)["max_pose_matrix_abs_delta"] == 1e-8
    reports["candidate"]["frames"]["top"][0]["time_s"] = 1e-8
    with pytest.raises(ValueError, match="clocks/states"):
        tool.compare_frame_sources(reports)
    reports["candidate"]["frames"]["top"][0]["time_s"] = 0.
    reports["candidate"]["frames"]["top"][0]["T_world_camera"]["position_m"][0] = 1e-4
    with pytest.raises(ValueError, match="optical readback"):
        tool.compare_frame_sources(reports)


@pytest.mark.parametrize("mutation,accepted", [("noise", True), ("large", False),
    ("focal", False), ("clip", False), ("order", False), ("reset", False), ("unknown", False)])
def test_usd_transform_noise_only(mutation, accepted):
    import numpy as np
    camera = {"attributes": {"xformOp:translate": {"usd_type": "double3", "value": "(0.1, 0, 1)"},
        "xformOpOrder": {"usd_type": "token[]", "value": "[xformOp:translate]"},
        "focalLength": 24., "clippingRange": {"usd_type": "float2", "value": "(0.1, 100)"}},
        "local_transform": np.eye(4).tolist(), "reset_xform_stack": False}
    usd = {"lights": {"dome": {"type": "DomeLight", "attributes": {"inputs:intensity": 1200}}},
           "cameras": {"top": camera}}
    base = {"source_pin": {}, "renderer_settings": {}, "renderer_config_readback": {},
            "tone_settings": {}, "usd_before": usd, "usd_after": deepcopy(usd)}
    candidate = deepcopy(base)
    for phase in ("usd_before", "usd_after"):
        candidate[phase]["lights"]["dome"]["attributes"]["inputs:intensity"] = 120
    c = candidate["usd_after"]["cameras"]["top"]
    c["attributes"]["xformOp:translate"]["value"] = "(0.10000001, 0, 1)"
    c["local_transform"][3][0] = 1e-8
    if mutation == "large": c["local_transform"][3][0] = 1e-4
    if mutation == "focal": c["attributes"]["focalLength"] = 25.
    if mutation == "clip": c["attributes"]["clippingRange"]["value"] = "(0.2, 100)"
    if mutation == "order": c["attributes"]["xformOpOrder"]["value"] = "[]"
    if mutation == "reset": c["reset_xform_stack"] = True
    if mutation == "unknown":
        for row in (camera, c): row["attributes"]["xformOp:rotateXYZ"] = {"usd_type": "float3", "value": "(0,0,0)"}
    reports = {"baseline": base, "candidate": candidate}
    if accepted:
        assert tool.compare_runtime(reports)["max_transform_matrix_abs_delta"] == 1e-8
        assert c["attributes"]["xformOp:translate"]["value"] == "(0.10000001, 0, 1)"
    else:
        with pytest.raises(ValueError): tool.compare_runtime(reports)
