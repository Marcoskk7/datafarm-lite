"""Task-local contact authoring contracts; synthetic USD is not physics acceptance."""
import hashlib
import json
import pytest
from datafarm.adapters.sim.usd_assets import load_contact_config, apply_contact_config


def config(tmp_path, entry=None):
    p = tmp_path / "contact.json"
    p.write_text(json.dumps({"schema": "datafarm.contact-config/1", "backend": "newton_mjwarp",
                            "assets": {"block": entry or {"solref": [.005, 1.0], "source": "experiment59/61",
                                                           "reason": "single-variable diagnostic"}}}))
    return p


def test_absence_preserves_legacy():
    assert load_contact_config(None, backend="mujoco_native", asset_ids=[]) == {}


def test_config_bound_to_exact_bytes(tmp_path):
    p = config(tmp_path)
    result = load_contact_config(p, backend="newton_mjwarp", asset_ids=["block"])
    assert result["config_sha256"] == hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.mark.parametrize("values", [[0, 1], [-.005, 1], [True, 1], [float("nan"), 1], [.005], [.005, 0]])
def test_invalid_solref_rejected(tmp_path, values):
    p = config(tmp_path, {"solref": values, "source": "test", "reason": "test"})
    with pytest.raises(ValueError, match="positive finite"):
        load_contact_config(p, backend="newton_mjwarp", asset_ids=["block"])


@pytest.mark.parametrize("backend,ids", [("mujoco_native", ["block"]), ("newton_mjwarp", ["other"])])
def test_wrong_backend_or_asset_rejected(tmp_path, backend, ids):
    with pytest.raises(ValueError):
        load_contact_config(config(tmp_path), backend=backend, asset_ids=ids)


def test_unknown_entry_field_rejected(tmp_path):
    p = config(tmp_path, {"solref": [.005, 1], "source": "test", "reason": "test", "friction": 1})
    with pytest.raises(ValueError, match="requires"):
        load_contact_config(p, backend="newton_mjwarp", asset_ids=["block"])


def test_local_layer_only_and_readback(tmp_path):
    pytest.importorskip("pxr")
    from pxr import Usd, UsdGeom, UsdPhysics
    source = tmp_path / "source.usda"
    stage = Usd.Stage.CreateNew(str(source))
    root = UsdGeom.Xform.Define(stage, "/Root").GetPrim()
    stage.SetDefaultPrim(root)
    cube = UsdGeom.Cube.Define(stage, "/Root/Collider")
    cube.CreateSizeAttr(.047)
    UsdPhysics.CollisionAPI.Apply(cube.GetPrim())
    stage.GetRootLayer().Save()
    original = source.read_bytes()
    wrapper = tmp_path / "wrapper.usda"
    stage = Usd.Stage.CreateNew(str(wrapper))
    stage.GetRootLayer().subLayerPaths = [str(source)]
    stage.SetDefaultPrim(stage.GetPrimAtPath("/Root"))
    stage.GetRootLayer().Save()
    p = config(tmp_path)
    cfg = load_contact_config(p, backend="newton_mjwarp", asset_ids=["block"])
    report = apply_contact_config(wrapper, cfg["assets"]["block"], config_sha256=cfg["config_sha256"])
    assert source.read_bytes() == original
    actual = Usd.Stage.Open(str(wrapper))
    assert list(actual.GetPrimAtPath("/Root/Collider").GetAttribute("mjc:solref").Get()) == pytest.approx([.005, 1])
    assert actual.GetPrimAtPath("/Root/Collider").GetAttribute("size").Get() == pytest.approx(.047)
    assert report["changes"][0]["before"] is None
    assert report["effective_solver_verified"] is False
    assert report["config_sha256"] == cfg["config_sha256"]


@pytest.mark.parametrize("second", [False, True])
def test_prepare_stores_modified_wrapper_and_config_provenance(tmp_path, monkeypatch, second):
    """Actual prepare entry with synthetic dependencies: bytes consumed downstream are the authored bytes."""
    import importlib.util
    from types import SimpleNamespace
    from datafarm.adapters.sim import usd_assets
    from datafarm.scene import asset_records, mounts
    from datafarm.kernel.store import ArtifactStore
    from datafarm.kernel.artifacts import ArtifactRef
    path = __import__("pathlib").Path(__file__).resolve().parents[1] / "tools/scene_assemble.py"
    spec = importlib.util.spec_from_file_location("contact_prepare_test", path)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    layout = tmp_path / "layout.json"
    layout.write_text(json.dumps({"assets": [{"asset_id": "block", "simready": "block", "body": "rigid", "role": "task_object"}],
                                  "robot": {"asset_id": "robot", "package_asset": "toy"}}))
    if second:
        data = json.loads(layout.read_text())
        data["assets"].append({"asset_id": "block.other", "simready": "block", "body": "rigid", "role": "task_object"})
        layout.write_text(json.dumps(data))
    cache = tmp_path / "cache" / "block"
    cache.mkdir(parents=True)
    (cache / "asset.usda").write_bytes(b"original-source")
    (cache / "simready-fetch.json").write_text(json.dumps({"bom_sha256": "a" * 64, "revision": "b" * 40, "files": []}))
    package = tmp_path / "package"
    package.mkdir()
    for name in ("robot.usda", "robot.urdf"):
        (package / name).write_bytes(b"robot-source")
    monkeypatch.setattr(usd_assets, "inspect_asset", lambda root: {"root_usd": "asset.usda"})
    def collision(root, output, cache):
        output.mkdir(parents=True)
        (output / "block.usda").write_bytes(b"wrapper-before")
        return {"wrapper": "block.usda", "hull_bbox_min_m": [0]*3, "hull_bbox_max_m": [1]*3, "bodies": {}, "coacd": {}}
    monkeypatch.setattr(usd_assets, "prepare_collision", collision)
    def author(wrapper, entry, *, config_sha256):
        wrapper.write_bytes(b"wrapper-after")
        return {"config_sha256": config_sha256, "effective_solver_verified": False}
    monkeypatch.setattr(usd_assets, "apply_contact_config", author)
    monkeypatch.setattr(usd_assets, "fixed_base_collision_bbox", lambda path: {"bbox_min_m": [0]*3, "bbox_max_m": [1]*3})
    monkeypatch.setattr(mounts, "load", lambda *args: {})
    monkeypatch.setattr(mounts, "tabletop_calibration", lambda *args: {"support_face_z_m": 0})
    monkeypatch.setattr(tool, "robot_descriptor", lambda *args: ({}, package / "robot.urdf"))
    monkeypatch.setattr(tool, "robot_delivery", lambda *args: {"usd": "robot.usda"})
    monkeypatch.setattr(tool, "verified_robot_layer_files", lambda *args: {})
    monkeypatch.setattr(asset_records, "build_record", lambda **kw: {"collision": {"artifact": kw["collision_ref"].to_dict()}})
    monkeypatch.setattr(asset_records, "robot_record", lambda **kw: {})
    work = tmp_path / "work"
    args = SimpleNamespace(spec=layout, cache=tmp_path / "cache", work=work, robot_package=package,
                           contact_config=config(tmp_path), backend="newton_mjwarp", migrate_mujoco=False,
                           robot_retrieved_at="2026-12-13T00:00:00Z")
    assert tool.prepare(args) == 0
    prepared = json.loads((work / "prepared.json").read_text())
    digest = hashlib.sha256(b"wrapper-after").hexdigest()
    assert prepared["bundle_files"][0]["sha256"] == digest
    store = ArtifactStore(work / "store")
    record = store.load(ArtifactRef.from_dict(prepared["assets"]["block"]["record"]))
    report = store.load(ArtifactRef.from_dict(record["collision"]["artifact"]))
    assert report["wrapper_sha256"] == digest
    assert report["contact_authoring"]["config_sha256"] == hashlib.sha256(args.contact_config.read_bytes()).hexdigest()
    assert store.load_bytes(ArtifactRef.from_dict(prepared["contact_config"])) == args.contact_config.read_bytes()
    if second:
        first = prepared["assets"]["block"]["wrapper"]
        other = prepared["assets"]["block.other"]["wrapper"]
        assert first != other
        assert __import__("pathlib").Path(first).read_bytes() == b"wrapper-after"
        assert __import__("pathlib").Path(other).read_bytes() == b"wrapper-before"
    published = (work / "prepared.json").read_bytes()
    original_wrapper = __import__("pathlib").Path(prepared["assets"]["block"]["wrapper"])
    monkeypatch.setattr(tool, "robot_descriptor", lambda *args: (_ for _ in ()).throw(ValueError("late failure")))
    with pytest.raises(ValueError, match="late failure"):
        tool.prepare(args)
    assert (work / "prepared.json").read_bytes() == published
    assert original_wrapper.read_bytes() == b"wrapper-after"
    assert (cache / "asset.usda").read_bytes() == b"original-source"



@pytest.mark.parametrize("role", ["wrapper", "simready", "robot_layer"])
def test_preimport_dependency_tampering_rejected(tmp_path, role):
    from datafarm.entry.scene_files import verify_prepared_files
    p = tmp_path / "layer.usda"
    p.write_bytes(b"before")
    prepared = {"assets": {"block": {"wrapper": str(p), "source_root": str(tmp_path), "package": str(tmp_path)}},
                "bundle_files": [{"asset_id": "block", "role": role, "member": "layer.usda",
                                  "sha256": hashlib.sha256(b"before").hexdigest()}]}
    verify_prepared_files(prepared)
    p.write_bytes(b"after")
    with pytest.raises(ValueError, match="bytes changed"):
        verify_prepared_files(prepared)


@pytest.mark.parametrize("failure", ["missing", "stale", "backend", "wrapper", "source"])
def test_check_rejects_bad_provenance_before_isaac_import(tmp_path, monkeypatch, failure):
    import importlib.util
    from types import SimpleNamespace
    from datafarm.kernel.io import sha256_file
    path = __import__("pathlib").Path(__file__).resolve().parents[1] / "tools/scene_assemble.py"
    spec = importlib.util.spec_from_file_location("contact_check_test", path)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    layout = tmp_path / "layout.json"
    layout.write_text("{}")
    (tmp_path / "prepared.json").write_text("{}")
    layer = tmp_path / "layer.usda"
    layer.write_bytes(b"before")
    prepared = {"preparation_backend": "newton_mjwarp", "contact_config": {"sha256": "a"*64},
                "assets": {"block": {"wrapper": str(layer), "source_root": str(tmp_path)}},
                "bundle_files": [{"asset_id": "block", "role": "wrapper", "sha256": hashlib.sha256(b"before").hexdigest()}]}
    plan = {"prepared_sha256": sha256_file(tmp_path / "prepared.json"), "spec_sha256": sha256_file(layout)}
    if failure == "missing":
        del plan["prepared_sha256"]
    elif failure == "stale":
        plan["prepared_sha256"] = "b"*64
    elif failure in ("wrapper", "source"):
        layer.write_bytes(b"tampered")
        if failure == "source":
            prepared["bundle_files"][0].update(role="simready", member="layer.usda")
    (tmp_path / "plan.json").write_text(json.dumps(plan))
    monkeypatch.setattr(tool, "_records", lambda work: (None, prepared, {}))
    args = SimpleNamespace(spec=layout, work=tmp_path, backend="mujoco_native" if failure == "backend" else "newton_mjwarp")
    # No isaaclab is available here: guards must reject BEFORE any import/launch.
    with pytest.raises((SystemExit, ValueError), match="preparation changed|backend mismatch|bytes changed"):
        tool.check(args)


def test_plan_rejects_preparation_replaced_during_planning(tmp_path, monkeypatch):
    import importlib.util
    from types import SimpleNamespace
    path = __import__("pathlib").Path(__file__).resolve().parents[1] / "tools/scene_assemble.py"
    spec = importlib.util.spec_from_file_location("contact_plan_test", path)
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    from datafarm.scene import planning
    layout = tmp_path / "layout.json"
    layout.write_text(json.dumps({"robot": {"asset_id": "robot", "package_asset": "toy"}}))
    prepared_file = tmp_path / "prepared.json"
    prepared_file.write_text("original")
    prepared = {"spec_sha256": tool.sha256_file(layout), "assets": {"robot": {"package": str(tmp_path)}}}
    monkeypatch.setattr(tool, "_records", lambda work: (None, prepared, {}))
    monkeypatch.setattr(tool, "robot_descriptor", lambda *args: ({}, None))
    def replace(*args, **kwargs):
        prepared_file.write_text("replacement")
        return {"ok": True}
    monkeypatch.setattr(planning, "run_plan", replace)
    with pytest.raises(ValueError, match="changed while planning"):
        tool.plan(SimpleNamespace(work=tmp_path, spec=layout))
    assert not (tmp_path / "plan.json").exists()
