"""Bounded Workstream A CPU tests; fake SAPIEN hook is not a GPU qualification."""
from __future__ import annotations

import copy
import hashlib
import json
import sys
import types
from pathlib import Path

import pytest
from PIL import Image

from datafarm.adapters.sim import sapien_replay as replay
from datafarm.render.image_transforms import (
    TRANSFORM_VERSION, derive_image_file, transform_image, transform_intrinsics,
)

K = [[100.0, 3.0, 4.0], [0.0, 80.0, 2.0], [0.0, 0.0, 1.0]]
MAPPING = {"frame_index": 7, "control_step": 12, "state_index": 12, "action_index": 12, "timestamp_s": 0.2}


def spec(**kwargs):
    return {"schema": replay.SPEC_SCHEMA, **kwargs}


def test_explicit_nonwrist_camera_and_no_name_inference():
    cfg = replay.camera_fov_config(spec(camera_overrides={"camera.overhead": {"fov_scale": 0.5}}))
    assert cfg == {"camera.overhead": {"fov_scale": 0.5, "selection_source": "camera_overrides"}}
    assert replay.validate_spec(spec(camera_overrides={"camera.side": {"fov_scale": 1.2}})) == []
    assert replay.camera_fov_config(spec()) == {}
    report = {"state_log_identical": True, "camera_intrinsics": {
        "camera.overhead": {"K_original": K, "K_used": replay.scale_k(K, 0.5)},
        "camera.some_wrist_like_name": {"K_original": K, "K_used": K}}}
    assert replay.replay_ok(report, spec(camera_overrides={"camera.overhead": {"fov_scale": 0.5}}))
    assert not replay.replay_ok(report, spec(camera_overrides={"camera.side": {"fov_scale": 0.5}}))
    report["camera_intrinsics"]["camera.overhead"]["K_used"][0][2] += 1
    assert not replay.cameras_scaled(report, cfg)


@pytest.mark.parametrize("options", [
    {"camera_overrides": []}, {"camera_overrides": {"": {"fov_scale": 1}}},
    {"camera_overrides": {"c": {}}}, {"camera_overrides": {"c": {"fov_scale": True}}},
    {"camera_overrides": {"c": {"fov_scale": float("nan")}}},
    {"camera_overrides": {"c": {"fov_scale": float("inf")}}},
    {"camera_overrides": {"c": {"fov_scale": 0}}},
    {"camera_overrides": {"c": {"fov_scale": -1}}},
    {"camera_overrides": {"c": {"fov_scale": "0.5"}}},
    {"camera_overrides": {"c": {"fov_scale": 1, "role": "wrist"}}},
    {"wrist_fov_factor": 0.65}, {"wrist_fov_factor": True},
    {"wrist_fov_factor": 1.5}, {"legacy_camera_preset": "unknown"},
    {"legacy_camera_ids": ["c", "c"]}, {"legacy_camera_ids": []},
    {"legacy_camera_ids": "wrist"},
    {"legacy_camera_ids": ["c"], "legacy_camera_preset": "h3-legacy-t-layout-v1"},
    {"legacy_camera_ids": ["c"], "camera_overrides": {"c": {"fov_scale": 1}}},
])
def test_bad_fov_config_rejected_before_runtime(options):
    assert replay.validate_spec(spec(**options))
    assert not replay.replay_ok({"state_log_identical": True}, spec(**options))


def test_opt_in_legacy_exact_id_preset():
    cfg = replay.camera_fov_config(spec(wrist_fov_factor=0.65, legacy_camera_preset="h3-legacy-t-layout-v1"))
    assert set(cfg) == {"cam_left_wrist", "cam_right_wrist"}
    cfg = replay.camera_fov_config(spec(wrist_fov_factor=0.65, legacy_camera_ids=["camera.inspection"]))
    assert set(cfg) == {"camera.inspection"}
    with pytest.raises(ValueError, match="explicit camera_ids"):
        replay.wrist_cameras_scaled({}, 0.65)
    with pytest.raises(ValueError, match="requires explicit"):
        replay.install_wrist_fov(0.65, [], {})


def fake_runtime(monkeypatch, targets):
    class RenderCameraComponent:
        def __init__(self, name):
            self.name, self.width, self.height = name, 10, 6
            self.K, self.calls = copy.deepcopy(K), []
        def get_intrinsic_matrix(self):
            return self.K
        def set_focal_lengths(self, fx, fy):
            self.K[0][0], self.K[1][1] = fx, fy
            self.calls.append((fx, fy))
    class Scene:
        def __init__(self, cameras):
            self.entities = [types.SimpleNamespace(name="body", components=cameras)]
        def update_render(self):
            return "rendered"
    monkeypatch.setitem(sys.modules, "sapien", types.SimpleNamespace(Scene=Scene))
    patched, provenance = [], {}
    replay.install_camera_fov(replay.camera_fov_config(spec(camera_overrides=targets)), patched, provenance)
    return RenderCameraComponent, Scene, patched, provenance


def test_runtime_targets_only_exact_id_preserves_and_reapplies_baseline(monkeypatch):
    Camera, Scene, patched, provenance = fake_runtime(monkeypatch, {"camera.inspection": {"fov_scale": 0.5}})
    selected, misleading = Camera("camera.inspection"), Camera("arbitrary_wrist_suffix")
    scene = Scene([selected, misleading])
    assert scene.update_render() == "rendered"
    assert scene.update_render() == "rendered"
    assert selected.calls == [(50.0, 40.0)]  # no compounding on repeated render
    assert misleading.calls == [] and misleading.K == K
    rec = provenance["camera.inspection"]
    assert rec["K_original"] == K and rec["K_effective"] == replay.scale_k(K, 0.5)
    assert rec["K_used"] == rec["K_effective"] and rec["applied"] == 1
    assert rec["camera_id"] == "camera.inspection" and rec["selection_source"] == "camera_overrides"
    assert rec["transform_version"] == replay.FOV_TRANSFORM_VERSION
    assert patched == ["camera.inspection"]
    selected.K = copy.deepcopy(K)  # task reset
    scene.update_render()
    assert rec["applied"] == 2 and len(selected.calls) == 2
    selected.K[1][1] = 79
    with pytest.raises(ValueError, match="changed calibration"):
        scene.update_render()


@pytest.mark.parametrize("name", ["camera.same", ""])
def test_runtime_rejects_duplicate_or_missing_ids_without_patching(monkeypatch, name):
    Camera, Scene, patched, provenance = fake_runtime(monkeypatch, {"camera.same": {"fov_scale": 0.5}})
    cameras = [Camera(name), Camera(name)]
    if not name:
        scene = Scene(cameras)
        scene.entities[0].name = ""
    else:
        scene = Scene(cameras)
    with pytest.raises(ValueError, match="unique non-empty"):
        scene.update_render()
    assert not patched and not provenance and not cameras[0].calls


def test_runtime_missing_target_not_accepted_and_size_change_rejected(monkeypatch):
    Camera, Scene, _, provenance = fake_runtime(monkeypatch, {"camera.inspection": {"fov_scale": 0.5}})
    scene = Scene([Camera("wrist")])
    scene.update_render()
    assert not replay.cameras_scaled({"camera_intrinsics": provenance}, {"camera.inspection": {"fov_scale": 0.5}})
    c = Camera("camera.inspection")
    scene.entities[0].components = [c]
    scene.update_render()
    c.width = 20
    with pytest.raises(ValueError, match="dimensions changed"):
        scene.update_render()


def test_crop_resize_pad_geometry_intrinsics_and_mapping():
    image = Image.new("RGB", (10, 6), (10, 20, 30))
    before, mapping, kin = image.tobytes(), copy.deepcopy(MAPPING), copy.deepcopy(K)
    result, receipt = transform_image(image, camera_id="camera.inspection", view_id="view.detail",
                                      frame_mapping=mapping, intrinsics=kin,
                                      crop=(2, 1, 8, 5), resize=(12, 4), pad=(1, 2, 3, 4), interpolation="nearest")
    assert result.size == (16, 10) and result is not image
    assert result.getpixel((0, 0)) == (0, 0, 0) and result.getpixel((1, 2)) == (10, 20, 30)
    assert image.tobytes() == before and mapping == MAPPING and kin == K
    assert receipt["K_original"] == K
    assert receipt["K_effective"] == [[200.0, 6.0, 5.5], [0.0, 80.0, 3.0], [0.0, 0.0, 1.0]]
    assert receipt["pixel_affine"] == [[2.0, 0.0, -2.5], [0.0, 1.0, 1.0], [0.0, 0.0, 1.0]]
    assert receipt["frame_mapping"] == MAPPING and receipt["temporal_transform"] == "identity"
    assert receipt["transform_version"] == TRANSFORM_VERSION
    assert receipt["crop_xyxy"] == [2, 1, 8, 5] and receipt["pad_ltrb"] == [1, 2, 3, 4]
    assert receipt["original_width"] == 10 and receipt["output_width"] == 16
    assert receipt["original_hash_kind"] == "decoded-rgb-dimensions-and-pixels"
    assert receipt["original_sha256"] == hashlib.sha256(b"RGB:10x6:" + before).hexdigest()
    json.dumps(receipt, allow_nan=False)


def test_projected_rays_follow_affine_including_skew_and_anisotropic_resize():
    out = transform_intrinsics(K, width=10, height=6, crop=(1, 1, 9, 5), resize=(4, 12), pad=(2, 3, 0, 0))
    ray = [0.1, -0.2, 1.0]
    original = [sum(K[i][j] * ray[j] for j in range(3)) for i in range(3)]
    transformed = [sum(out[i][j] * ray[j] for j in range(3)) for i in range(3)]
    assert transformed == pytest.approx([0.5 * (original[0] - 1 + 0.5) - 0.5 + 2,
                                         3 * (original[1] - 1 + 0.5) - 0.5 + 3, 1])
    assert transform_intrinsics(K, width=10, height=6) == K


def test_file_derivation_preserves_original_and_binds_encoded_hash(tmp_path):
    source, target = tmp_path / "raw.png", tmp_path / "derived.png"
    Image.new("RGB", (10, 6), (1, 2, 3)).save(source)
    before = source.read_bytes()
    receipt = derive_image_file(source, target, camera_id="camera.side", view_id="view.side", frame_mapping=MAPPING,
                                 intrinsics=K, resize=(5, 3), interpolation="bilinear")
    assert source.read_bytes() == before and receipt["original_sha256"] == hashlib.sha256(before).hexdigest()
    assert receipt["output_sha256"] == hashlib.sha256(target.read_bytes()).hexdigest()
    assert receipt["original_hash_kind"] == "encoded-file-bytes"
    with Image.open(target) as image:
        assert image.size == (5, 3)
    for path in (source, target):
        with pytest.raises(ValueError, match="new path"):
            derive_image_file(source, path)
    alias = tmp_path / "alias.png"
    alias.symlink_to(source)
    with pytest.raises(ValueError, match="new path"):
        derive_image_file(source, alias)
    with pytest.raises(ValueError, match="lossless"):
        derive_image_file(source, tmp_path / "lossy.jpg")


@pytest.mark.parametrize("kwargs", [
    {"crop": (-1, 0, 5, 5)}, {"crop": (0, 0, 11, 6)}, {"crop": (2, 1, 2, 3)},
    {"crop": (0.5, 0, 5, 5)}, {"crop": (False, 0, 5, 5)}, {"crop": "bad"},
    {"resize": (0, 2)}, {"resize": (2.5, 2)}, {"pad": (-1, 0, 0, 0)}, {"pad": (0, 0)},
    {"interpolation": "invalid"}, {"interpolation": []}, {"camera_id": ""}, {"view_id": " "},
    {"pad_color": (256, 0, 0)}, {"intrinsics": [[1, 2]]},
    {"intrinsics": [[0, 0, 2], [0, 1, 2], [0, 0, 1]]},
    {"intrinsics": [[1, 0, 2], [0, float("nan"), 2], [0, 0, 1]]},
    {"intrinsics": [[1, 0, 2], [0, 1, 2], [0, 0, 2]]},
    {"frame_mapping": {}}, {"frame_mapping": {**MAPPING, "action_index": None}},
    {"frame_mapping": {**MAPPING, "state_index": -1}},
    {"frame_mapping": {**MAPPING, "timestamp_s": float("inf")}},
])
def test_invalid_transforms_reject_without_mutating_input(kwargs):
    image = Image.new("RGB", (10, 6))
    args = dict(camera_id="camera.side", view_id="view.side", frame_mapping=MAPPING, intrinsics=K)
    args.update(kwargs)
    with pytest.raises(ValueError):
        transform_image(image, **args)
    assert image.size == (10, 6)


def test_identity_and_terminal_mapping_are_explicit():
    image = Image.new("RGB", (10, 6))
    mapping = {**MAPPING, "action_index": None, "action_status": "terminal_observation"}
    output, receipt = transform_image(image, camera_id="arbitrary", view_id="another", frame_mapping=mapping, intrinsics=K)
    assert output is not image and output.tobytes() == image.tobytes()
    assert receipt["K_effective"] == K and receipt["frame_mapping"] == mapping


def test_non_rgb_and_exif_orientation_not_silently_converted(tmp_path):
    with pytest.raises(ValueError, match="RGB"):
        transform_image(Image.new("L", (10, 6)), camera_id="c", view_id="v", frame_mapping=MAPPING, intrinsics=K)
    exif = Image.Exif()
    exif[274] = 6
    source = tmp_path / "rotated.jpg"
    Image.new("RGB", (10, 6)).save(source, exif=exif)
    with pytest.raises(ValueError, match="EXIF orientation"):
        derive_image_file(source, tmp_path / "derived.png", camera_id="c", view_id="v", frame_mapping=MAPPING, intrinsics=K)
    assert not (tmp_path / "derived.png").exists()

# Legacy H3 adapter-only preset regressions; no model/provider calls.
def load_h3(name):
    folder = Path(__file__).resolve().parents[1] / "src/datafarm/adapters/render/h3"
    monkey_path = str(folder)
    if monkey_path not in sys.path:
        sys.path.insert(0, monkey_path)
    return __import__(name)


def test_h3_legacy_layout_stays_adapter_specific():
    spatial = load_h3("h3_spatial")
    crop = load_h3("h3_wrist_crop")
    assert spatial.SPATIAL.to_dict()["layout_preset"] == "h3-legacy-t-layout-v1"
    assert spatial.SPATIAL.to_dict()["scope"] == "h3-adapter-only"
    assert spatial.T_LAYOUT_PANELS["left_wrist"] == (720, 1080, 0, 640)
    assert crop.crop_window(0.65, [640, 360]) == pytest.approx((112, 63, 416, 234))
    assert crop.filter_graph(0.65, {"left": [640, 360], "right": [600, 380]}).count("scale=640:360") == 2


@pytest.mark.parametrize("args", [(True, [640, 360]), (float("nan"), [640, 360]),
                                  (0.65, [float("nan"), 360]), (0.65, [640]),
                                  (0.65, [640, 360], 0, 720)])
def test_h3_crop_negative_geometry(args):
    with pytest.raises(ValueError):
        load_h3("h3_wrist_crop").crop_window(*args)


def test_h3_explicit_reference_mapping_keeps_legacy_default(tmp_path):
    refs = load_h3("h3_episode_references")
    real = {}
    for side in ("head", "left", "right"):
        p = tmp_path / f"{side}.mp4"
        p.write_bytes(b"fixture-path-only")
        real[side] = str(p)
    p = tmp_path / "spec.json"
    obj = {"schema": refs.SPEC_SCHEMA, "real": real, "out_dir": str(tmp_path / "refs")}
    p.write_text(json.dumps(obj))
    assert refs.load_spec(p) == obj
    obj["layout_preset"] = "h3-legacy-t-layout-v1"
    p.write_text(json.dumps(obj))
    assert refs.load_spec(p) == obj
    obj["layout_preset"] = "arbitrary-camera-layout"
    p.write_text(json.dumps(obj))
    with pytest.raises(SystemExit, match="supports only"):
        refs.load_spec(p)
    with pytest.raises(ValueError, match="supports only"):
        refs.build(obj)


def test_legacy_scalar_fixture_needs_only_explicit_migration():
    # Keep old test fixture unedited; intentional rejection is verified separately.
    from test_h3_carrier_quality import cams, good_spec
    original = good_spec()
    assert replay.validate_spec(original)
    migrated = {**original, "legacy_camera_preset": "h3-legacy-t-layout-v1"}
    assert replay.validate_spec(migrated) == []
    report = {"state_log_identical": True, "camera_intrinsics": cams(), "recoloured_entities": {"link1": 3},
              "image_stride": [48, 2], "shaped": {"apple": {}, "proxy": {}}, "extras_added": {"wall": "box"}}
    assert replay.replay_ok(report, migrated)


def test_file_hardlink_and_failed_validation_preserve_raw(tmp_path):
    import os
    source = tmp_path / "raw.png"
    Image.new("RGB", (10, 6)).save(source)
    alias = tmp_path / "hardlink.png"
    os.link(source, alias)
    with pytest.raises(ValueError, match="new path"):
        derive_image_file(source, alias)
    target = tmp_path / "new.png"
    with pytest.raises(ValueError, match="crop"):
        derive_image_file(source, target, camera_id="c", view_id="v", frame_mapping=MAPPING,
                          intrinsics=K, crop=(-1, 0, 5, 5))
    assert not target.exists() and source.read_bytes() == alias.read_bytes()


def test_h3_rejects_nonlegacy_layout_before_output_creation(tmp_path):
    crop = load_h3("h3_wrist_crop")
    src = tmp_path / "pkgs" / "recipe" / "task" / "tag"
    src.mkdir(parents=True)
    (src / "package.json").write_text(json.dumps({"layout": "single-camera", "wide_wrist": {
        "factor": 0.65, "principal_points": {"left": [640, 360], "right": [640, 360]}}}))
    with pytest.raises(ValueError, match="legacy t3"):
        crop.crop_back(src, tmp_path / "run")
    assert not (tmp_path / "run").exists()


def test_runtime_camera_that_ignores_focal_setting_fails(monkeypatch):
    Camera, Scene, _, _ = fake_runtime(monkeypatch, {"camera.inspection": {"fov_scale": 0.5}})
    camera = Camera("camera.inspection")
    camera.set_focal_lengths = lambda fx, fy: None
    with pytest.raises(ValueError, match="failed to apply"):
        Scene([camera]).update_render()


def test_independent_transform_camera_dimensions_and_hashes():
    a = Image.new("RGB", (10, 6))
    b = Image.new("RGB", (8, 4))
    ka = K
    kb = [[50, 0, 3], [0, 40, 1], [0, 0, 1]]
    out_a, rec_a = transform_image(a, camera_id="camera.first", view_id="view.first", frame_mapping=MAPPING,
                                   intrinsics=ka, resize=(5, 3))
    out_b, rec_b = transform_image(b, camera_id="camera.second", view_id="view.second", frame_mapping=MAPPING,
                                   intrinsics=kb, pad=(1, 1, 1, 1))
    assert out_a.size == (5, 3) and out_b.size == (10, 6)
    assert rec_a["original_sha256"] != rec_b["original_sha256"]
    assert rec_a["K_original"] == ka and rec_b["K_original"] == kb
    assert rec_b["K_effective"] == [[50, 0, 4], [0, 40, 2], [0, 0, 1]]
    assert rec_a["frame_mapping"] == rec_b["frame_mapping"] == MAPPING
