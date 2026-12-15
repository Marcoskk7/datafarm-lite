"""CPU lighting-contract regressions; no Isaac startup or rendered-pixel claims."""
from copy import deepcopy
from types import ModuleType, SimpleNamespace
import sys

import pytest

from datafarm.adapters.render.isaac import online_capture as capture
from datafarm.adapters.render.isaac.playback import spawn_lights
from datafarm.ir import render_spec
from test_isaac_qualification_contract import graph_spec


def rtx_spec(*, second=False):
    graph, spec = graph_spec()
    spec["engine"] = "isaac_rtx"
    spec["lights"] = [{"light_id": "light.baseline", "type": "dome", "intensity": 1000.,
                       "color_temperature": 6500.}]
    spec["variants"][0]["light_set"] = ["light.baseline"]
    if second:
        camera = deepcopy(graph["cameras"][0])
        camera["camera_id"] = "camera.side"
        graph["cameras"].append(camera)
        spec["views"].append({"view_id": "side", "kind": "physical", "camera_id": "camera.side", "fps": 30})
        spec["variants"].append({"variant_id": "side.raw", "view": "side", "material_set": [],
                                 "light_set": ["light.baseline"]})
    return graph, spec


def test_legal_rtx_baseline_passes_existing_ir_and_online_contract():
    graph, spec = rtx_spec(second=True)
    before = deepcopy(spec)
    render_spec.validate(spec, graph)
    capture.validate_capture_spec(spec, graph)
    assert spec == before


def test_rtx_shared_light_set_is_order_independent():
    graph, spec = rtx_spec(second=True)
    spec["lights"].append({"light_id": "light.fill", "type": "dome", "intensity": 250.,
                           "color_temperature": 5000.})
    spec["variants"][0]["light_set"] = ["light.baseline", "light.fill"]
    spec["variants"][1]["light_set"] = ["light.fill", "light.baseline"]
    capture.validate_capture_spec(spec, graph)


@pytest.mark.parametrize("engine", ["isaac_rtx", "newton_warp"])
def test_empty_light_set_contract_is_backend_specific(engine):
    graph, spec = graph_spec()
    spec["engine"] = engine
    if engine == "isaac_rtx":
        with pytest.raises(ValueError, match="light_set must be non-empty"):
            capture.validate_capture_spec(spec, graph)
    else:
        capture.validate_capture_spec(spec, graph)


def stub_isaac(monkeypatch, *, expected_renderer_settings=None):
    """Expose only exact public light/camera APIs; all output is CPU contract data."""
    calls = []
    class RendererCfg:
        def __init__(self, **kwargs):
            assert kwargs == {"colorize_instance_segmentation": False, "semantic_filter": "datafarm_entity:*",
                              **(expected_renderer_settings or {})}
            self.settings = kwargs
        def supported_output_types(self):
            return {"rgb": None, "instance_segmentation": None}
    class Pinhole:
        @staticmethod
        def from_intrinsic_matrix(matrix, **kwargs):
            return SimpleNamespace(distortion=None)
    def light_cfg(kind):
        return lambda **kwargs: {"kind": kind, **kwargs}
    def camera(cfg):
        calls.append(("camera", cfg))
        return cfg
    values = {
        "isaaclab": {},
        "isaaclab.sim": {"PinholeCameraCfg": Pinhole,
            "DomeLightCfg": light_cfg("dome"), "DistantLightCfg": light_cfg("distant"),
            "SphereLightCfg": light_cfg("sphere"),
            "spawn_light": lambda path, cfg, **kwargs: calls.append(("light", path, cfg, kwargs))},
        "isaaclab.sensors": {"CameraCfg": lambda **kwargs: kwargs, "Camera": camera},
        "isaaclab.sim.spawners": {}, "isaaclab.sim.spawners.sensors": {},
        "isaaclab.sim.spawners.sensors.sensors_cfg": {"OpenCvPinholeDistortionCfg": lambda **kwargs: kwargs},
        "isaaclab_physx": {}, "isaaclab_physx.renderers": {"IsaacRtxRendererCfg": RendererCfg},
        "isaaclab_newton": {}, "isaaclab_newton.renderers": {"NewtonWarpRendererCfg": RendererCfg}}
    modules = {}
    for name, attrs in values.items():
        module = ModuleType(name)
        module.__path__ = []
        module.__dict__.update(attrs)
        modules[name] = module
        monkeypatch.setitem(sys.modules, name, module)
    for name, module in modules.items():
        if "." in name:
            parent, child = name.rsplit(".", 1)
            setattr(modules[parent], child, module)
    return calls


def test_two_online_cameras_spawn_shared_lights_once_before_camera_creation(monkeypatch):
    graph, spec = rtx_spec(second=True)
    before = deepcopy((graph, spec))
    calls = stub_isaac(monkeypatch)
    cameras = capture.create_cameras(None, spec, graph)
    assert [c[0] for c in calls] == ["light", "camera", "camera"]
    assert calls[0] == ("light", "/World/RenderLights/LightBaseline", {
        "kind": "dome", "intensity": 1000., "enable_color_temperature": True,
        "color_temperature": 6500.}, {})
    assert set(cameras) == {"top", "side"}
    assert all(c["data_types"] == ["rgb", "instance_segmentation"] for c in cameras.values())
    assert (graph, spec) == before


def test_different_per_view_lights_rejected_before_any_simulator_api(monkeypatch):
    graph, spec = rtx_spec(second=True)
    spec["lights"].append({"light_id": "light.other", "type": "dome", "intensity": 500.,
                           "color_temperature": 4500.})
    spec["variants"][1]["light_set"] = ["light.other"]
    calls = stub_isaac(monkeypatch)
    with pytest.raises(ValueError, match="one shared baseline light set"):
        capture.create_cameras(None, spec, graph)
    assert calls == []


def test_material_overrides_still_rejected_before_any_simulator_api(monkeypatch):
    graph, spec = rtx_spec()
    spec["materials"] = [{"material_id": "material.robot", "slot": "robot", "params": {
        "base_color": [1., 0., 0.], "metallic": 0., "roughness": .5}}]
    spec["variants"][0]["material_set"] = ["material.robot"]
    calls = stub_isaac(monkeypatch)
    with pytest.raises(ValueError, match="retains source materials"):
        capture.create_cameras(None, spec, graph)
    assert calls == []


def test_newton_capture_never_spawns_implicit_lights(monkeypatch):
    graph, spec = graph_spec()
    calls = stub_isaac(monkeypatch)
    capture.create_cameras(None, spec, graph)
    assert [c[0] for c in calls] == ["camera"]


def test_shared_spawner_preserves_declared_dome_distant_and_sphere_parameters(monkeypatch):
    calls = stub_isaac(monkeypatch)
    pose = {"frame_id": "world", "position_m": [1., 2., 3.], "quaternion_xyzw": [0., 0., 0., 1.]}
    spec = {"lights": [
        {"light_id": "dome", "type": "dome", "intensity": 12., "color_temperature": 6000.},
        {"light_id": "key", "type": "distant", "intensity": 25., "color_temperature": 4500., "pose": pose},
        {"light_id": "fill", "type": "sphere", "intensity": 8., "color_temperature": 5000., "pose": pose, "radius_m": .2}]}
    before = deepcopy(spec)
    spawn_lights(spec, ["key", "dome", "fill"])
    assert [c[1] for c in calls] == ["/World/RenderLights/Key", "/World/RenderLights/Dome", "/World/RenderLights/Fill"]
    assert calls[0][2] == {"kind": "distant", "intensity": 25., "enable_color_temperature": True,
                           "color_temperature": 4500.}
    assert calls[0][3] == {"translation": (1., 2., 3.), "orientation": (0., 0., 0., 1.)}
    assert calls[1][3] == {}
    assert calls[2][2]["radius"] == .2 and calls[2][3] == calls[0][3]
    assert spec == before


def test_shared_lighting_retained_in_sealed_spec_without_per_frame_respawn(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import numpy as np
    from b_contract_fixtures import SETUP, state
    from datafarm.adapters.render.isaac import video
    from datafarm.expert.episode import EpisodeRecorder
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.kernel.store import ArtifactStore
    from test_isaac_qualification_contract import FakeCamera, FakeEncoder

    graph, spec = rtx_spec()
    before = deepcopy(spec)
    calls = stub_isaac(monkeypatch)
    capture.create_cameras(None, spec, graph)
    monkeypatch.setitem(sys.modules, "torch", SimpleNamespace(tensor=lambda value, **kwargs: np.array(value)))
    monkeypatch.setattr(video, "Encoder", FakeEncoder)
    store = ArtifactStore(tmp_path / "store")
    online = capture.IsaacOnlineCapture(store=store, sim=SimpleNamespace(device="cpu", render=lambda: None),
        graph=graph, scene_ref=SETUP["scene_ref"], spec=spec, cameras={"top": FakeCamera()}, output=tmp_path / "media")
    setup = deepcopy(SETUP)
    setup["control_dt_s"] = 1 / 120
    recorder = EpisodeRecorder(setup, max_steps=10, max_bytes=100000)
    for i in range(6):
        actual = state(i)
        actual["time_s"] = i / 120
        if not i:
            recorder.initial(actual)
        else:
            recorder.input({"joint": i * .01}, {"joint": i * .009}, {"phase": "CPU_FIXTURE"})
            recorder.measured(actual)
        online.on_state(actual)
    episode = recorder.finish("completed", "CPU_FIXTURE_ONLY")
    er = store.put_document(recorder.document(episode, created_at="2026-12-10T00:00:00Z")).to_dict()
    result = online.finish(episode_ref=er, episode=episode, engine={"isaac_sim": "CPU_FIXTURE", "isaac_lab": "CPU_FIXTURE"})
    sealed = store.load(ArtifactRef.from_dict(result["render_spec"]))
    assert sealed == {**before, "episode": er}
    assert [c[0] for c in calls] == ["light", "camera"]
    sidecar = store.load(ArtifactRef.from_dict(result["capture_ref"]))
    assert [f["control_step"] for f in sidecar["cameras"][0]["frames"]] == [0, 4]
    assert sidecar["cameras"][0]["terminal_frame"]["control_step"] == 5
    assert result["dataset_admission"] == "unverified"
    assert spec == before


def test_colliding_light_ids_rejected_before_any_simulator_api(monkeypatch):
    graph, spec = rtx_spec(second=True)
    alias = {**spec["lights"][0], "light_id": "light_baseline"}
    spec["lights"].append(alias)
    for variant in spec["variants"]:
        variant["light_set"].append("light_baseline")
    render_spec.validate(spec, graph)  # Distinct IR IDs, same native prim path.
    calls = stub_isaac(monkeypatch)
    with pytest.raises(ValueError, match="light IDs collide"):
        capture.create_cameras(None, spec, graph)
    assert calls == []
    with pytest.raises(ValueError, match="light IDs collide"):
        spawn_lights(spec, spec["variants"][0]["light_set"])
    assert calls == []


def test_shared_spawner_rejects_unknown_light_before_partial_stage_writes(monkeypatch):
    _, spec = rtx_spec()
    calls = stub_isaac(monkeypatch)
    with pytest.raises(ValueError, match="undeclared lights"):
        spawn_lights(spec, ["light.baseline", "light.missing"])
    assert calls == []


@pytest.mark.parametrize("enabled", [False, True])
def test_explicit_rtx_partition_setting_forwarded_without_source_mutation(monkeypatch, enabled):
    graph, spec = rtx_spec(second=True)
    settings = {"enable_scene_partitioning": enabled}
    before = deepcopy((graph, spec, settings))
    calls = stub_isaac(monkeypatch, expected_renderer_settings=settings)
    cameras = capture.create_cameras(None, spec, graph, renderer_settings=settings)
    assert len(cameras) == 2
    assert all(c["renderer_cfg"].settings["enable_scene_partitioning"] is enabled for c in cameras.values())
    assert (graph, spec, settings) == before


@pytest.mark.parametrize("settings", [{}, {"enable_scene_partitioning": 0},
    {"enable_scene_partitioning": "false"}, {"other": False},
    {"enable_scene_partitioning": False, "semantic_filter": "*:*"}])
def test_invalid_partition_settings_rejected_before_isaac_api(monkeypatch, settings):
    graph, spec = rtx_spec()
    calls = stub_isaac(monkeypatch)
    with pytest.raises(ValueError, match="renderer_settings"):
        capture.create_cameras(None, spec, graph, renderer_settings=settings)
    assert calls == []


def test_newton_does_not_silently_accept_rtx_partition_settings(monkeypatch):
    graph, spec = graph_spec()
    calls = stub_isaac(monkeypatch)
    with pytest.raises(ValueError, match="require Isaac RTX"):
        capture.create_cameras(None, spec, graph, renderer_settings={"enable_scene_partitioning": False})
    assert calls == []


@pytest.mark.parametrize("enabled", [False, True])
def test_renderer_config_reads_each_camera_without_mutating_request(enabled):
    requested = {"enable_scene_partitioning": enabled}
    cameras = {name: SimpleNamespace(cfg=SimpleNamespace(renderer_cfg=SimpleNamespace(
        enable_scene_partitioning=enabled))) for name in ("top", "side")}
    observed = capture.camera_renderer_settings(cameras, requested)
    assert set(observed) == {"top", "side"}
    assert all(v["settings"] == requested and v["status"] == "available" for v in observed.values())
    requested["enable_scene_partitioning"] = not enabled
    assert observed["top"]["settings"]["enable_scene_partitioning"] is enabled
    with pytest.raises(ValueError, match="readback differs"):
        capture.camera_renderer_settings(cameras, requested)


@pytest.mark.parametrize("value", [None, 0, 1, "false", True])
def test_explicit_renderer_override_rejects_missing_nonboolean_or_mismatch(value):
    camera = SimpleNamespace(cfg=SimpleNamespace(renderer_cfg=SimpleNamespace(enable_scene_partitioning=value)))
    with pytest.raises(ValueError, match="readback differs"):
        capture.camera_renderer_settings({"top": camera}, {"enable_scene_partitioning": False})


def test_default_legacy_camera_is_unknown_not_fabricated_effective_default():
    assert capture.camera_renderer_settings({"top": SimpleNamespace()}, {})["top"]["status"] == "unknown"
    camera = SimpleNamespace(cfg=SimpleNamespace(renderer_cfg=SimpleNamespace(enable_scene_partitioning=False)))
    result = capture.camera_renderer_settings({"top": camera}, {})
    assert result["top"]["settings"] == {"enable_scene_partitioning": False}


@pytest.mark.parametrize("actual", [True, None])
def test_capture_constructor_rejects_unverified_override_before_writing(tmp_path, actual):
    from datafarm.kernel.store import ArtifactStore
    graph, spec = rtx_spec()
    camera = SimpleNamespace(cfg=SimpleNamespace(renderer_cfg=SimpleNamespace(enable_scene_partitioning=actual)))
    with pytest.raises(ValueError, match="readback differs"):
        capture.IsaacOnlineCapture(store=ArtifactStore(tmp_path / "store"), sim=None,
            graph=graph, scene_ref=spec["scene_graph"], spec=spec, cameras={"top": camera},
            output=tmp_path / "media", renderer_settings={"enable_scene_partitioning": False})
    assert not (tmp_path / "media").exists()


def test_capture_seal_rejects_config_change_before_render_or_artifact(tmp_path):
    from datafarm.kernel.store import ArtifactStore
    graph, spec = rtx_spec()
    renderer = SimpleNamespace(enable_scene_partitioning=False)
    camera = SimpleNamespace(cfg=SimpleNamespace(renderer_cfg=renderer))
    online = capture.IsaacOnlineCapture(store=ArtifactStore(tmp_path / "store"), sim=None,
        graph=graph, scene_ref=spec["scene_graph"], spec=spec, cameras={"top": camera},
        output=tmp_path / "media")
    renderer.enable_scene_partitioning = True
    episode = {"setup": {"scene_ref": spec["scene_graph"]}, "termination": {"trace_complete": True}}
    with pytest.raises(ValueError, match="changed during capture"):
        online.finish(episode_ref={}, episode=episode, engine={})
    assert not online.closed
    assert [p.name for p in (tmp_path / "media").iterdir()] == ["partial-receipt.json"]
    import json
    partial = json.loads((tmp_path / "media/partial-receipt.json").read_text())
    assert partial["status"] == "partial"
    assert not list(online.store.root.glob("sha256/*/*.blob"))
