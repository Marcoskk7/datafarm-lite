"""Mass frame relocation regression; synthetic USD, not task acceptance."""
import json
from unittest.mock import patch
import numpy as np
import pytest


@pytest.mark.parametrize("parent_mass_frame", [False, True])
def test_collision_wrapper_preserves_single_coincident_mass_frame(tmp_path, parent_mass_frame):
    pytest.importorskip("pxr")
    from pxr import Gf, Usd, UsdGeom, UsdPhysics
    from datafarm.adapters.sim import usd_assets
    root = tmp_path / "source"
    root.mkdir()
    stage = Usd.Stage.CreateNew(str(root / "asset.usda"))
    top = UsdGeom.Xform.Define(stage, "/Root").GetPrim()
    stage.SetDefaultPrim(top)
    body = UsdGeom.Xform.Define(stage, "/Root/Body").GetPrim()
    UsdPhysics.RigidBodyAPI.Apply(body)
    if parent_mass_frame:
        parent = UsdPhysics.MassAPI.Apply(body)
        parent.CreateMassAttr(10)
        parent.CreateCenterOfMassAttr(Gf.Vec3f(.4,.5,.6))
        parent.CreateDiagonalInertiaAttr(Gf.Vec3f(8,9,10))
        parent.CreatePrincipalAxesAttr(Gf.Quatf(1))
    mesh = UsdGeom.Mesh.Define(stage, "/Root/Body/Collider")
    vertices = np.array([[-1,-1,-1],[-1,-1,1],[-1,1,-1],[-1,1,1],[1,-1,-1],[1,-1,1],[1,1,-1],[1,1,1]], dtype=float)
    mesh.CreatePointsAttr([Gf.Vec3f(*v) for v in vertices])
    mesh.CreateFaceVertexCountsAttr([3,3,3,3])
    mesh.CreateFaceVertexIndicesAttr([0,1,2,1,3,2,4,6,5,5,6,7])
    UsdPhysics.CollisionAPI.Apply(mesh.GetPrim())
    mass = UsdPhysics.MassAPI.Apply(mesh.GetPrim())
    mass.CreateMassAttr(2)
    mass.CreateCenterOfMassAttr(Gf.Vec3f(.1,.2,.3))
    mass.CreateDiagonalInertiaAttr(Gf.Vec3f(1,1.5,2))
    mass.CreatePrincipalAxesAttr(Gf.Quatf(1))
    stage.GetRootLayer().Save()
    (root / "simready-fetch.json").write_text(json.dumps({"asset":"test", "root_usds":["asset.usda"]}))
    source = (root / "asset.usda").read_bytes()
    with patch.object(usd_assets, "decompose", return_value=[vertices]):
        report = usd_assets.prepare_collision(root, tmp_path / "out", tmp_path / "cache")
    composed = Usd.Stage.Open(str(tmp_path / "out" / report["wrapper"]))
    relocated = UsdPhysics.MassAPI(composed.GetPrimAtPath("/Root/Body"))
    disabled = UsdPhysics.MassAPI(composed.GetPrimAtPath("/Root/Body/Collider"))
    assert relocated.GetMassAttr().Get() == (10 if parent_mass_frame else 2)
    assert relocated.GetDiagonalInertiaAttr().Get() == (Gf.Vec3f(8,9,10) if parent_mass_frame else Gf.Vec3f(1,1.5,2))
    assert relocated.GetCenterOfMassAttr().Get() == (Gf.Vec3f(.4,.5,.6) if parent_mass_frame else Gf.Vec3f(.1,.2,.3))
    assert disabled.GetMassAttr().Get() == 0
    assert disabled.GetDiagonalInertiaAttr().Get() == Gf.Vec3f(0)
    assert (root / "asset.usda").read_bytes() == source


def test_mass_only_mass_api_ignores_schema_fallbacks():
    pytest.importorskip("pxr")
    from pxr import Usd, UsdGeom, UsdPhysics
    from datafarm.adapters.sim import usd_assets
    stage = Usd.Stage.CreateInMemory()
    body = UsdGeom.Xform.Define(stage, "/Body").GetPrim()
    UsdPhysics.MassAPI.Apply(body).CreateMassAttr(2)
    props = usd_assets._mass_properties(body, UsdPhysics)
    # 未写入的 COM / 惯量 / 主轴是 schema 回退值（-inf、0、零四元数），不能当作 usd-physics 数据
    assert props["mass_kg"] == 2
    assert props["center_of_mass_m"] is None
    assert props["diagonal_inertia_kg_m2"] is None
    assert props["properties_source"] is None


def test_authored_center_of_mass_without_inertia_is_rejected():
    pytest.importorskip("pxr")
    from pxr import Gf, Usd, UsdGeom, UsdPhysics
    from datafarm.adapters.sim import usd_assets
    stage = Usd.Stage.CreateInMemory()
    body = UsdGeom.Xform.Define(stage, "/Body").GetPrim()
    mass = UsdPhysics.MassAPI.Apply(body)
    mass.CreateMassAttr(2)
    mass.CreateCenterOfMassAttr(Gf.Vec3f(.1, 0, 0))
    # 聚合碰撞体会用聚合质心覆盖写入的质心，因此拒绝这种半写的 MassAPI
    with pytest.raises(ValueError, match="centerOfMass without diagonalInertia"):
        usd_assets._mass_properties(body, UsdPhysics)
