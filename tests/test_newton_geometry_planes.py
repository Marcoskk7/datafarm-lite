"""CPU-only analytic ground regression; enum sentinels test native-name lookup."""
from types import SimpleNamespace
import sys
import numpy as np
import pytest
from datafarm.adapters.sim.newton_measurements import NewtonMeasurementCapture, cooked_geometry, backend_source_geometry
from datafarm.kernel.store import ArtifactStore

@pytest.fixture
def enums(monkeypatch):
    monkeypatch.setitem(sys.modules, 'mujoco', SimpleNamespace(mjtGeom=SimpleNamespace(mjGEOM_PLANE=101)))
    monkeypatch.setitem(sys.modules, 'newton', SimpleNamespace(GeoType=SimpleNamespace(PLANE=103)))


def test_cooked_plane_native_enum_and_dynamic_pose(tmp_path, enums):
    c=NewtonMeasurementCapture([],store=ArtifactStore(tmp_path))
    model=SimpleNamespace(ngeom=1,geom_bodyid=[0],geom_type=[101],geom_size=[[0,0,0]])
    solver=SimpleNamespace(mj_model=model,mjc_geom_to_newton_shape=[[0]],
        mjw_model=SimpleNamespace(geom_pos=[[[1,2,3]]],geom_quat=[[[1,0,0,0]]]))
    backend=SimpleNamespace(shape_body=[-1],body_label=[])
    row=cooked_geometry(solver,[],backend_model=backend,output=SimpleNamespace(body_q=[]),capture=c)
    assert row['coverage']=='complete'
    shape=row['shapes'][0];entry=c.geometry_catalog['entries'][shape['geometry_id']]
    assert entry['analytic']['extent']=='unbounded'
    assert 'arrays' not in entry
    np.testing.assert_allclose(np.array(shape['shape_transform'])[:3,3],[1,2,3])
    assert entry['geometry_source']=='cooked_geometry'
    assert not list(tmp_path.rglob('*.npy'))
    old=shape['geometry_id'];solver.mjw_model.geom_pos[0][0][2]=4
    row=cooked_geometry(solver,[],backend_model=backend,output=SimpleNamespace(body_q=[]),capture=c)
    assert row['shapes'][0]['geometry_id']==old
    assert row['shapes'][0]['position_m']==[1,2,4]


def test_backend_plane_enum_scale_and_body_motion(tmp_path,enums):
    c=NewtonMeasurementCapture([],store=ArtifactStore(tmp_path))
    model=SimpleNamespace(body_label=['/World/ground'],shape_body=[0],shape_label=['plane'],
        shape_transform=[[1,0,0,0,0,0,1]],shape_scale=[[0,0,0]],shape_type=[103])
    output=SimpleNamespace(body_q=[[0,0,1,0,0,0,1]])
    row=backend_source_geometry(model,output,[],capture=c)
    assert row['coverage']=='complete'
    gid=row['shapes'][0]['geometry_id'];entry=c.geometry_catalog['entries'][gid]
    assert entry['geometry_source']=='backend_source_geometry'
    np.testing.assert_array_equal(entry['local_transform'],np.eye(4))
    assert entry['source_identity']['native_shape_scale']==[0,0,0]
    assert entry['source_identity']['native_plane_normal_axis']=='local_z'
    output.body_q[0][2]=2
    other=backend_source_geometry(model,output,[],capture=c)['shapes'][0]
    assert other['geometry_id']==gid
    assert other['body_pose'][2][3]==2


@pytest.mark.parametrize('scale,reason', [([2,3,0],'FINITE_NATIVE_PLANE_EXTENT_NOT_IMPLEMENTED'),
    ([0,1,0],'FINITE_NATIVE_PLANE_EXTENT_NOT_IMPLEMENTED'),
    ([0,0,1],'NATIVE_PLANE_EXTENT_INVALID'),([-1,0,0],'NATIVE_PLANE_EXTENT_INVALID')])
def test_finite_or_invalid_plane_not_published(tmp_path,enums,scale,reason):
    c=NewtonMeasurementCapture([],store=ArtifactStore(tmp_path))
    model=SimpleNamespace(body_label=[],shape_body=[-1],shape_label=['plane'],
        shape_transform=[[0,0,0,0,0,0,1]],shape_scale=[scale],shape_type=[103])
    row=backend_source_geometry(model,SimpleNamespace(body_q=[]),[],capture=c)
    assert row['coverage']=='partial'
    assert not c.geometry_catalog['entries']
    assert row['shapes'][0]['reason_code']==reason
    assert row['shapes'][0]['source_mapping']['native_shape_scale']==scale

class Prim:
    def __init__(self,parent=None,rigid=False,articulation=False):
        self.parent=parent;self.rigid=rigid;self.articulation=articulation
    def IsValid(self):return True
    def HasAPI(self,api):return self.rigid if api=='rigid' else self.articulation
    def GetParent(self):return self.parent

@pytest.mark.parametrize('rigid,articulation,animated,expected',[(False,False,False,True),(True,False,False,False),(False,True,False,False),(False,False,True,False)])
def test_unmapped_static_requires_ancestor_authority(monkeypatch,rigid,articulation,animated,expected):
    monkeypatch.setitem(sys.modules,'pxr',SimpleNamespace(UsdPhysics=SimpleNamespace(RigidBodyAPI='rigid',ArticulationRootAPI='articulation')))
    monkeypatch.setattr(NewtonMeasurementCapture,'_usd_time_sampled',staticmethod(lambda mesh,prim:animated))
    assert NewtonMeasurementCapture._usd_world_static(None,Prim(Prim(rigid=rigid,articulation=articulation))) is expected


def test_verified_static_source_keeps_affine_topology(tmp_path):
    c=NewtonMeasurementCapture([],store=ArtifactStore(tmp_path))
    vertices=np.array([[0,0,0],[1,0,0],[0,1,0]],dtype=np.float32)
    affine=np.eye(4);affine[:3,:3]=[[2,.3,0],[0,3,0],[0,0,4]];affine[:3,3]=[1,2,3]
    entry=c._publish(('source_geometry',0),{'body_index':-1,'world_static_basis':'verified'},'usd_mesh',vertices,affine,
        {'face_vertex_counts':np.array([3],dtype=np.int32),'face_vertex_indices':np.array([2,0,1],dtype=np.int32)})
    c.source_geometry={'meshes':[{'geometry_id':entry['geometry_id'],'availability':'available','world_transform_availability':'verified_world_static'}]};c._source_bindings=[-1]
    row=c.source_world_geometry(None,SimpleNamespace(body_q=[]))
    assert row['coverage']=='complete'
    np.testing.assert_array_equal(row['shapes'][0]['body_pose'],np.eye(4))
    assert entry['arrays']['face_vertex_indices']['dtype']=='<i4'
    np.testing.assert_array_equal(entry['local_transform'],affine)


def test_static_authority_loss_retains_diagnostic(tmp_path):
    c=NewtonMeasurementCapture([],store=ArtifactStore(tmp_path))
    entry=c._publish(('source_geometry',0),{'body_index':-1,'world_static_basis':'verified'},'mesh',np.ones((1,3)),np.eye(4))
    c.source_geometry={'meshes':[{'availability':'available','world_transform_availability':'verified_world_static'}]};c._source_bindings=[-1]
    def fail():raise ValueError('SOURCE_WORLD_STATIC_AUTHORITY_CHANGED')
    c._source_readers={0:fail}
    row=c.source_world_geometry(None,SimpleNamespace(body_q=[]))
    assert row['coverage']=='partial'
    assert row['shapes'][0]['geometry_id']==entry['geometry_id']
    assert row['shapes'][0]['reason_code']=='SOURCE_WORLD_STATIC_AUTHORITY_CHANGED'

def test_actual_newton_plane_enum_zero_extent(tmp_path):
    newton = pytest.importorskip('newton')
    c=NewtonMeasurementCapture([],store=ArtifactStore(tmp_path))
    model=SimpleNamespace(body_label=[],shape_body=[-1],shape_label=['ground'],
        shape_transform=[[0,0,0,0,0,0,1]],shape_scale=[[0.,0.,0.]],
        shape_type=[int(newton.GeoType.PLANE)])
    row=backend_source_geometry(model,SimpleNamespace(body_q=[]),[],capture=c)
    assert row['coverage']=='complete'
    entry=c.geometry_catalog['entries'][row['shapes'][0]['geometry_id']]
    np.testing.assert_array_equal(entry['local_transform'],np.eye(4))
    assert entry['analytic']['normal_local']==[0.,0.,1.]
    assert entry['source_identity']['native_shape_scale']==[0.,0.,0.]

@pytest.mark.parametrize("source", ["cooked_geometry", "source_geometry", "backend_source_geometry"])
def test_mesh_publication_after_analytic_plane(tmp_path, source):
    """Ground may precede mesh publication in the shared runtime catalog."""
    c = NewtonMeasurementCapture([], store=ArtifactStore(tmp_path))
    plane = c._publish_plane(("backend_source_geometry", 0), {"id": "ground"}, np.eye(4))
    vertices = np.eye(3, dtype=np.float32)
    mesh = c._publish((source, 1), {"id": "mesh"}, "mesh", vertices, np.eye(4))
    assert c.geometry_catalog["entries"] == {
        plane["geometry_id"]: plane, mesh["geometry_id"]: mesh,
    }
    assert "arrays" not in plane and "analytic" not in mesh
    assert mesh["arrays"]["vertices_local"]["nbytes"] == vertices.nbytes
    # Repeated publication must reuse the exact catalog entry.
    assert c._publish((source, 1), {"id": "mesh"}, "mesh", vertices, np.eye(4)) == mesh


def test_mixed_plane_mesh_catalog_preserves_artifact_budget(tmp_path, monkeypatch):
    """Planes cost no array bytes; all retained mesh revisions still count."""
    from datafarm.kernel import measurement_geometry_codec as codec
    vertices = np.eye(3, dtype=np.float32)
    limits = codec.current_binary_geometry_limits()
    limits["max_artifact_bytes"] = vertices.nbytes + 128
    with codec.binary_geometry_scope(limits):
        c = NewtonMeasurementCapture([], store=ArtifactStore(tmp_path))
        plane = c._publish_plane(("cooked_geometry", 0), {"id": "ground"}, np.eye(4))
        mesh = c._publish(("source_geometry", 1), {"id": "mesh"}, "mesh", vertices, np.eye(4))
        before = c.geometry_catalog["entries"].copy()
        monkeypatch.setattr(c.store, "put_file", lambda *a, **kw: pytest.fail("write before aggregate cap"))
        with pytest.raises(codec.BinaryGeometryError) as error:
            c._publish(("source_geometry", 2), {"id": "another mesh"}, "mesh", vertices, np.eye(4))
        diagnostics = error.value.diagnostics
        assert diagnostics["processing_stage"] == "aggregate_publication_preflight"
        assert diagnostics["artifact_bytes"] == 2 * limits["max_artifact_bytes"]
        assert diagnostics["max_artifact_bytes"] == limits["max_artifact_bytes"]
        assert c.geometry_catalog["entries"] == before
        assert c.geometry_catalog["entries"][plane["geometry_id"]] == plane
        assert c.geometry_catalog["entries"][mesh["geometry_id"]] == mesh

@pytest.mark.parametrize("budget,resource", [
    ("max_catalog_entries", "catalog_entries"),
    ("max_nodes", "nodes"),
    ("max_wire_bytes", "wire_bytes"),
])
def test_analytic_plane_counts_toward_catalog_metadata_budget(tmp_path, monkeypatch, budget, resource):
    from datafarm.kernel import measurement_geometry_codec as codec
    vertices = np.eye(3, dtype=np.float32)
    probe = NewtonMeasurementCapture([], store=ArtifactStore(tmp_path / "probe"))
    plane = probe._publish_plane(("cooked_geometry", 0), {"id": "ground"}, np.eye(4))
    mesh = probe._publication_preflight(("source_geometry", 1), {"id": "mesh"}, "mesh", vertices, np.eye(4), None)
    limits = codec.current_binary_geometry_limits()
    if budget == "max_catalog_entries":
        limits[budget] = 1
    else:
        index = 0 if budget == "max_nodes" else 1
        # Both entries and either singleton catalog fit, but their combined
        # catalog must charge the plane's analytic coefficients and metadata.
        limits[budget] = max(codec._binary_structure(value, limits)[index] for value in (
            plane, mesh,
            {"schema": probe.geometry_catalog["schema"], "entries": {plane["geometry_id"]: plane}},
            {"schema": probe.geometry_catalog["schema"], "entries": {mesh["geometry_id"]: mesh}},
        ))
    with codec.binary_geometry_scope(limits):
        c = NewtonMeasurementCapture([], store=ArtifactStore(tmp_path / "bounded"))
        retained = c._publish_plane(("cooked_geometry", 0), {"id": "ground"}, np.eye(4))
        monkeypatch.setattr(c.store, "put_file", lambda *a, **kw: pytest.fail("write before metadata cap"))
        with pytest.raises(codec.BinaryGeometryError) as error:
            c._publish(("source_geometry", 1), {"id": "mesh"}, "mesh", vertices, np.eye(4))
        assert error.value.diagnostics[resource] > limits[budget]
        assert c.geometry_catalog["entries"] == {retained["geometry_id"]: retained}
        assert not list(c.store.root.rglob("*.npy"))
