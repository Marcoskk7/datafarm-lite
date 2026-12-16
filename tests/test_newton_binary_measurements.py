"""Software-only source representation regression; no physics execution."""
from types import SimpleNamespace
import sys

import numpy as np
import pytest

from datafarm.adapters.sim.newton_measurements import (
    NewtonMeasurementCapture, backend_source_geometry, cooked_geometry,
)
from datafarm.kernel.store import ArtifactStore
from datafarm.kernel.measurement_geometry_codec import resolve_binary_geometry_world


@pytest.fixture(autouse=True)
def native_plane_enum(monkeypatch):
    """Isolate enum lookup; all geometry, publication and budget code is real.

    These software-only fixtures use native mesh sentinel 8. A distinct plane
    sentinel avoids needing the optional Newton runtime just to classify it.
    Actual native enum integration is tested in test_newton_geometry_planes.
    """
    monkeypatch.setitem(sys.modules, "newton", SimpleNamespace(
        GeoType=SimpleNamespace(PLANE=103)))


def capture(tmp_path):
    return NewtonMeasurementCapture([], store=ArtifactStore(tmp_path))


def transform_sample(shapes):
    return [{"control_step": 0, "substep_index": 0, "time_s": 0.1,
             "shapes": [{k: s[k] for k in ("geometry_id", "body_pose", "shape_transform", "source_mapping")}
                        for s in shapes if s["availability"] == "available"]}]


def resolve(c, shapes, gid):
    return resolve_binary_geometry_world(c.store, c.geometry_catalog, transform_sample(shapes), gid,
        control_step=0, substep_index=0, action_count=1, substeps=1, control_dt_s=0.1)["vertices_world_m"]


def test_usd_affine_and_original_arrays(tmp_path):
    c = capture(tmp_path)
    points = np.array([[-0., 1., 0.], [1., 0., 0.], [0., 0., 1.]], dtype=np.float32)
    affine = np.eye(4)
    affine[:3, :3] = [[-2, .3, 0], [0, 3, .2], [0, 0, 4]]
    entry = c._publish(("source_geometry", 0), {"body_index": 0}, "usd_mesh", points, affine,
        {"face_vertex_counts": np.array([3], dtype=np.int32),
         "face_vertex_indices": np.array([2, 0, 1], dtype=np.int32)})
    c.source_geometry = {"meshes": [{"geometry_id": entry["geometry_id"]}]}
    c._source_bindings = [0]
    output = SimpleNamespace(body_q=[[2, 3, 4, 0, 0, 0, 1]])
    shapes = c.source_world_geometry(None, output)["shapes"]
    world = resolve(c, shapes, entry["geometry_id"])
    np.testing.assert_allclose(world, points @ affine[:3, :3].T + [2, 3, 4])
    descriptor = entry["arrays"]["vertices_local"]
    from datafarm.kernel.artifacts import ArtifactRef
    with c.store.open_verified_file(ArtifactRef.from_dict(descriptor["ref"])) as handle:
        restored = np.load(handle, allow_pickle=False)
    assert restored.dtype == points.dtype
    assert restored.tobytes() == points.tobytes()
    assert "vertices_world_m" not in str(shapes)


def test_backend_scale_once_static_publication_once(tmp_path):
    c = capture(tmp_path)
    model = SimpleNamespace(body_label=[], shape_transform=[[1, 2, 3, 0, 0, 0, 1]],
        shape_scale=[[2, 3, 4]], shape_type=[8], shape_body=[-1], shape_label=["mesh"],
        shape_source=[SimpleNamespace(vertices=np.array([[1, 0, 0], [0, 1, 0], [0, 0, 1]], dtype=np.float32),
                                     indices=np.array([2, 0, 1], dtype=np.int32))])
    output = SimpleNamespace(body_q=[])
    shapes = backend_source_geometry(model, output, [], capture=c)["shapes"]
    gid = shapes[0]["geometry_id"]
    np.testing.assert_allclose(resolve(c, shapes, gid), [[3, 2, 3], [1, 5, 3], [1, 2, 7]])
    def forbidden(*args, **kwargs):
        raise AssertionError("static geometry republished")
    c._publish = forbidden
    model.shape_transform[0][0] = 5
    again = backend_source_geometry(model, output, [], capture=c)["shapes"]
    assert again[0]["geometry_id"] == gid
    assert again[0]["shape_transform"][0][3] == 5
    assert len(c.geometry_catalog["entries"]) == 1


def test_compiled_original_topology_slice(tmp_path):
    c = capture(tmp_path)
    compiled = SimpleNamespace(ngeom=1, nmesh=1, geom_bodyid=np.array([0]), geom_type=np.array([7]),
        geom_size=np.ones((1, 3)), geom_dataid=np.array([0]), mesh_vertadr=np.array([1]),
        mesh_vertnum=np.array([3]), mesh_vert=np.array([[99, 99, 99], [1, 0, 0], [0, 1, 0], [0, 0, 1]], dtype=np.float32),
        mesh_faceadr=np.array([1]), mesh_facenum=np.array([1]), mesh_face=np.array([[99, 99, 99], [2, 0, 1]], dtype=np.int32))
    solver = SimpleNamespace(mj_model=compiled, mjc_geom_to_newton_shape=[[0]],
        mjw_model=SimpleNamespace(geom_pos=[[[0, 0, 0]]], geom_quat=[[[1, 0, 0, 0]]]))
    model = SimpleNamespace(shape_body=[-1], body_label=[])
    shapes = cooked_geometry(solver, [], backend_model=model, output=SimpleNamespace(body_q=[]), capture=c)["shapes"]
    entry = next(iter(c.geometry_catalog["entries"].values()))
    from datafarm.kernel.artifacts import ArtifactRef
    with c.store.open_verified_file(ArtifactRef.from_dict(entry["arrays"]["triangle_indices"]["ref"])) as handle:
        indices = np.load(handle, allow_pickle=False)
    np.testing.assert_array_equal(indices, [2, 0, 1])
    assert indices.dtype == np.int32
    assert not shapes[0]["post_integration_pose_verified"]
    np.testing.assert_allclose(resolve(c, shapes, entry["geometry_id"]), compiled.mesh_vert[1:])


@pytest.mark.parametrize("binding", [None, -1, 1])
def test_source_missing_mapping_retained_each_substep(tmp_path, binding):
    c = capture(tmp_path)
    c.source_geometry = {"meshes": [{}]}
    c._source_bindings = [binding]
    shape = c.source_world_geometry(None, SimpleNamespace(body_q=[[0, 0, 0, 0, 0, 0, 1]]))
    assert shape["coverage"] == "partial"
    c.count = 2
    c.rows = [{"control_step": 0, "substep_index": i, "time_s": (i + 1) * .05,
               "source_geometry": shape, "cooked_geometry": {"shapes": []},
               "backend_source_geometry": {"shapes": []}} for i in range(2)]
    result = c.export({"actions": [{}], "setup": {"control_dt_s": .1}})
    assert result["coverage"] == "partial"
    diagnostics = [r for r in result["geometry_unavailable"] if "body_index" in r["source_mapping"]]
    assert len(diagnostics) == 2
    assert [r["substep_index"] for r in diagnostics] == [0, 1]
    assert all(r["geometry_source"] == "source_geometry" for r in diagnostics)
    assert all(r["source_mapping"]["body_index"] == binding for r in diagnostics)


def test_sources_not_merged_and_export_does_not_copy_vertices(tmp_path):
    c = capture(tmp_path)
    vertices = np.array([[0., 0., 0.]])
    shapes = {}
    for source in ("source_geometry", "backend_source_geometry", "cooked_geometry"):
        entry = c._publish((source, 0), {"body_index": -1}, "support", vertices, np.eye(4))
        shapes[source] = {"shapes": [{**c._transform(entry, np.eye(4), np.eye(4)), "availability": "available"}]}
    c.rows = [{"control_step": 0, "substep_index": 0, "time_s": .1, **shapes}]
    result = c.export({"actions": [{}], "setup": {"control_dt_s": .1}})
    assert result["coverage"] == "complete"
    assert len(result["geometry_catalog"]["entries"]) == 3
    assert len(result["geometry_transforms"]["samples"][0]["geometry_indices"]) == 3
    assert "vertices_world_m" not in str(result)


def test_missing_channel_cannot_be_complete(tmp_path):
    c = capture(tmp_path)
    c.rows = [{"control_step": 0, "substep_index": 0, "time_s": .1}]
    result = c.export({"actions": [{}], "setup": {"control_dt_s": .1}})
    assert result["coverage"] == "partial"
    assert len(result["geometry_unavailable"]) == 3


@pytest.mark.parametrize("change", ["scale", "vertices", "topology"])
def test_backend_static_change_new_revision_not_stale(tmp_path, change):
    c = capture(tmp_path)
    source = SimpleNamespace(vertices=np.array([[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]], dtype=np.float32),
                             indices=np.array([0, 1, 2], dtype=np.int32))
    model = SimpleNamespace(body_label=[], shape_transform=[[0, 0, 0, 0, 0, 0, 1]],
        shape_scale=[[1., 1., 1.]], shape_type=[8], shape_body=[-1], shape_label=["mesh"], shape_source=[source])
    first = backend_source_geometry(model, SimpleNamespace(body_q=[]), [], capture=c)
    old_catalog = dict(c.geometry_catalog["entries"])
    if change == "scale": model.shape_scale[0][0] = 2
    elif change == "vertices": source.vertices[0, 0] = 3
    else: source.indices[:] = [2, 1, 0]
    second = backend_source_geometry(model, SimpleNamespace(body_q=[]), [], capture=c)
    assert first["coverage"] == second["coverage"] == "complete"
    old_id = first["shapes"][0]["geometry_id"]
    new_id = second["shapes"][0]["geometry_id"]
    assert old_id != new_id
    assert c.geometry_catalog["entries"][old_id] == old_catalog[old_id]
    assert len(c.geometry_catalog["entries"]) == 2
    c.count = 2
    c.rows = [{"control_step": 0, "substep_index": i, "time_s": (i + 1) * .05,
               "backend_source_geometry": value} for i, value in enumerate((first, second))]
    exported = c.export({"actions": [{}], "setup": {"control_dt_s": .1}})
    stream = exported["geometry_transforms"]
    assert [stream["geometry_ids"][r["geometry_indices"][0]]
            for r in stream["samples"]] == [old_id, new_id]


def test_cooked_mesh_mutation_static_lock(tmp_path):
    c = capture(tmp_path)
    identity = {"geom_index": 0, "body_index": -1}
    vertices = np.array([[0., 0., 0.]], dtype=np.float64)
    faces = np.array([], dtype=np.int32)
    c._lock_static(("cooked_geometry", 0), identity, [7, 0], vertices, faces)
    vertices[0, 0] = -0.
    assert c._lock_static(("cooked_geometry", 0), identity, [7, 0], vertices, faces)
    # A staged fingerprint is not reusable until its publication succeeds.
    assert c._lock_static(("cooked_geometry", 0), identity, [7, 0], vertices, faces)
    c._publish(("cooked_geometry", 0), identity, "7", vertices, np.eye(4),
               {"triangle_indices": faces})
    assert not c._lock_static(("cooked_geometry", 0), identity, [7, 0], vertices, faces)


def test_empty_sources_and_partial_channel_never_complete(tmp_path):
    c = capture(tmp_path)
    c.rows = [{"control_step": 0, "substep_index": 0, "time_s": .1,
               **{source: {"coverage": "complete", "shapes": []} for source in
                  ("cooked_geometry", "source_geometry", "backend_source_geometry")}}]
    result = c.export({"actions": [{}], "setup": {"control_dt_s": .1}})
    assert result["coverage"] == "partial"
    assert len(result["geometry_unavailable"]) == 3


def test_verify_partial_shapes_keeps_valid_pose_and_unavailable(monkeypatch):
    import sys
    from datafarm.adapters.sim.newton_measurements import verify_compiled_pose
    def data(model):
        return SimpleNamespace(qpos=np.zeros(1), geom_xpos=np.zeros((1, 3)), geom_xmat=np.eye(3).reshape(1, 9))
    monkeypatch.setitem(sys.modules, "mujoco", SimpleNamespace(MjData=data, mj_kinematics=lambda m, d: None))
    solver = SimpleNamespace(mj_model=SimpleNamespace(nq=1), mjw_data=SimpleNamespace(qpos=[[0.]]))
    missing = {"availability": "unavailable", "reason_code": "MAPPING_MISSING"}
    geometry = {"shapes": [missing, {"availability": "available", "geom_index": 0,
                                   "position_m": [0, 0, 0], "rotation_matrix": np.eye(3).reshape(-1).tolist()}]}
    result = verify_compiled_pose(solver, geometry)
    assert len(result["rows"]) == 1 and result["coverage"] == "partial"
    assert result["geometry_unavailable"] == [missing]
    assert geometry["shapes"][0] == missing


def test_usd_source_revision_retains_old_catalog_and_dynamic_id(tmp_path):
    c = capture(tmp_path)
    points = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]], dtype=np.float32)
    affine = np.eye(4)
    topology = {"face_vertex_counts": np.array([3], dtype=np.int32),
                "face_vertex_indices": np.array([0, 1, 2], dtype=np.int32)}
    identity = {"body_index": 0}
    key = ("source_geometry", 0)
    c._lock_static(key, identity, points, affine, *topology.values())
    old = c._publish(key, identity, "usd_mesh", points, affine, topology)
    c.source_geometry = {"meshes": [{"geometry_id": old["geometry_id"]}]}
    c._source_bindings = [0]
    c._source_readers[0] = lambda: (points, affine, topology)
    output = SimpleNamespace(body_q=[[0, 0, 0, 0, 0, 0, 1]])
    before = c.source_world_geometry(None, output)
    points[0, 2] = 2
    affine[0, 1] = .5
    after = c.source_world_geometry(None, output)
    old_id, new_id = before["shapes"][0]["geometry_id"], after["shapes"][0]["geometry_id"]
    assert old_id != new_id
    assert c.geometry_catalog["entries"][old_id] == old
    assert c._entries[key]["geometry_id"] == new_id
    assert len(c.geometry_catalog["entries"]) == 2
    assert "vertices_world_m" not in str(after)


@pytest.mark.parametrize("reason,binding", [("SOURCE_BODY_MAPPING_UNAVAILABLE", None),
    ("USD_TIME_SAMPLED_GEOMETRY_UNSUPPORTED", 0)])
def test_unavailable_usd_retains_static_binary_without_world_pose(tmp_path, reason, binding):
    c = capture(tmp_path)
    points = np.array([[-0., 0., 0.], [1., 0., 0.], [0., 1., 0.]], dtype=np.float32)
    topology = {"face_vertex_counts": np.array([3], dtype=np.int32),
                "face_vertex_indices": np.array([2, 0, 1], dtype=np.int32)}
    entry = c._publish(("source_geometry", 0), {"body_index": binding, "local_frame": "raw_usd_mesh"},
                       "usd_mesh", points, np.eye(4), topology)
    c.source_geometry = {"meshes": [{"geometry_id": entry["geometry_id"], "availability": "unavailable",
                                   "reason_code": reason}]}
    c._source_bindings = [binding]
    channel = c.source_world_geometry(None, SimpleNamespace(body_q=[[0, 0, 0, 0, 0, 0, 1]]))
    shape = channel["shapes"][0]
    assert shape["geometry_id"] == entry["geometry_id"]
    assert shape["static_geometry_availability"] == "available"
    assert shape["world_transform_availability"] == "unavailable"
    assert "body_pose" not in shape and channel["coverage"] == "partial"
    from datafarm.kernel.artifacts import ArtifactRef
    for name, original in {"vertices_local": points, **topology}.items():
        with c.store.open_verified_file(ArtifactRef.from_dict(entry["arrays"][name]["ref"])) as handle:
            actual = np.load(handle, allow_pickle=False)
        assert actual.dtype == original.dtype and actual.tobytes() == original.tobytes()


def test_source_becomes_time_sampled_preserves_static_and_partial(tmp_path):
    c = capture(tmp_path)
    entry = c._publish(("source_geometry", 0), {"body_index": 0}, "usd_mesh",
                       np.array([[0., 0., 0.]]), np.eye(4))
    c.source_geometry = {"meshes": [{}]}
    c._source_bindings = [0]
    def reader():
        raise ValueError("USD_TIME_SAMPLED_GEOMETRY_UNSUPPORTED")
    c._source_readers[0] = reader
    channel = c.source_world_geometry(None, SimpleNamespace(body_q=[[0, 0, 0, 0, 0, 0, 1]]))
    assert channel["coverage"] == "partial"
    assert channel["shapes"][0]["geometry_id"] == entry["geometry_id"]
    assert channel["shapes"][0]["reason_code"] == "USD_TIME_SAMPLED_GEOMETRY_UNSUPPORTED"


def test_usd_snapshot_explicit_sample_time_not_current_claim():
    from datafarm.adapters.sim.newton_measurements import NewtonMeasurementCapture
    class Attr:
        def Get(self, time=None):
            return None if time is None else np.array([[1., 2., 3.]], dtype=np.float32)
        def GetTimeSamples(self): return [5., 10.]
    points, time = NewtonMeasurementCapture._usd_snapshot_array(Attr())
    assert time == 5.
    assert points.dtype == np.float32


@pytest.mark.parametrize("animated", ["points", "counts", "indices", "ancestor", "none"])
def test_usd_time_sampling_checks_topology_and_ancestor(monkeypatch, animated):
    import sys
    class Attr:
        def __init__(self, name): self.name = name
        def GetNumTimeSamples(self): return int(self.name == animated)
    class Prim:
        def __init__(self, name, parent=None): self.name, self.parent = name, parent
        def IsValid(self): return True
        def GetParent(self): return self.parent
    parent = Prim("ancestor")
    prim = Prim("mesh", parent)
    class Xform:
        def __init__(self, prim): self.prim = prim
        def GetOrderedXformOps(self):
            return [SimpleNamespace(GetAttr=lambda: Attr(self.prim.name))]
    monkeypatch.setitem(sys.modules, "pxr", SimpleNamespace(UsdGeom=SimpleNamespace(Xformable=Xform)))
    mesh = SimpleNamespace(GetPointsAttr=lambda: Attr("points"), GetFaceVertexCountsAttr=lambda: Attr("counts"),
                           GetFaceVertexIndicesAttr=lambda: Attr("indices"))
    assert NewtonMeasurementCapture._usd_time_sampled(mesh, prim) == (animated != "none")


def test_export_locks_effective_context_policy_and_detaches_snapshot(tmp_path):
    from datafarm.kernel.measurement_geometry_codec import (
        binary_geometry_scope, binary_geometry_binding, current_binary_geometry_limits,
    )
    limits = current_binary_geometry_limits()
    limits["max_nodes"] -= 1
    with binary_geometry_scope(limits):
        c = capture(tmp_path)
        exported = c.export({"actions": [], "setup": {"control_dt_s": .1}})
        assert all(exported[k] == v for k, v in binary_geometry_binding().items())
        assert exported["effective_binary_geometry_limits"] == limits
        assert exported["coverage"] == "partial"
        assert exported["unavailable_reason"] == "GEOMETRY_UNAVAILABLE"
        assert exported["geometry_catalog"]["entries"] == {}
        assert exported["geometry_transforms"]["samples"] == []
        exported["effective_binary_geometry_limits"]["max_nodes"] = 1
        assert c.export({"actions": [], "setup": {"control_dt_s": .1}})["effective_binary_geometry_limits"] == limits
    with pytest.raises(ValueError, match="policy binding"):
        c.export({"actions": [], "setup": {"control_dt_s": .1}})


def test_policy_change_rejects_publication_without_writing(tmp_path):
    from datafarm.kernel.measurement_geometry_codec import binary_geometry_scope, current_binary_geometry_limits
    c = capture(tmp_path)
    limits = current_binary_geometry_limits()
    limits["max_nodes"] -= 1
    with binary_geometry_scope(limits):
        with pytest.raises(ValueError, match="policy binding"):
            c._publish(("source_geometry", 0), {"body_index": 0}, "mesh",
                       np.array([[0., 0., 0.]]), np.eye(4))
    assert c.geometry_catalog["entries"] == {}


def test_newton_export_actual_binary_binding(tmp_path):
    from b_contract_fixtures import recorder, state
    from datafarm.kernel.episode_measurements import bind_measurements, validate_measurements
    from datafarm.kernel.measurement_geometry_codec import binary_geometry_binding
    r = recorder()
    r.setup.update(binary_geometry_binding())
    r.input({}, {}, {})
    r.measured(state(1))
    ep = r.finish("completed", "done")
    c = capture(tmp_path)
    channels = {}
    for source in ("cooked_geometry", "source_geometry", "backend_source_geometry"):
        entry = c._publish((source, 0), {"body_index": -1}, "support", np.array([[0., 0., 0.]]), np.eye(4))
        channels[source] = {"availability": "available", "coverage": "complete", "shapes": [
            {**c._transform(entry, np.eye(4), np.eye(4)), "availability": "available"}]}
    c.rows = [{"control_step": 0, "substep_index": 0, "time_s": ep["setup"]["control_dt_s"],
               "sampling": "post_solver_step", "contacts": {"coverage": "complete", "rows": []},
               "joints": {}, "body_com_world_m": [], **channels}]
    exported = c.export(ep)
    assert exported["coverage"] == "complete"
    bound = bind_measurements(ep, exported, store=c.store)
    validate_measurements(bound, ep)
    assert bound["effective_binary_geometry_limits"] == exported["effective_binary_geometry_limits"]


def backend_fixture():
    source = SimpleNamespace(vertices=np.array([[1., 0., 0.], [0., 1., 0.], [0., 0., 1.]], dtype=np.float32),
                             indices=np.array([0, 1, 2], dtype=np.int32))
    model = SimpleNamespace(body_label=[], shape_transform=[[0, 0, 0, 0, 0, 0, 1]],
        shape_scale=[[1., 1., 1.]], shape_type=[8], shape_body=[-1], shape_label=["mesh"], shape_source=[source])
    return source, model, SimpleNamespace(body_q=[])


@pytest.mark.parametrize("source_kind", ["backend", "usd"])
@pytest.mark.parametrize("failure", ["nonfinite", "publication"])
def test_failed_revision_never_commits_or_reuses_old_geometry(tmp_path, monkeypatch, source_kind, failure):
    from copy import deepcopy
    from datafarm.kernel import measurement_geometry_codec as codec
    c = capture(tmp_path)
    source, model, output = backend_fixture()
    if source_kind == "backend":
        key = ("backend_source_geometry", 0)
        read = lambda: backend_source_geometry(model, output, [], capture=c)
        first = read()
    else:
        key = ("source_geometry", 0)
        identity = {"body_index": 0}
        affine = np.eye(4)
        topology = {"face_vertex_counts": np.array([3], dtype=np.int32),
                    "face_vertex_indices": source.indices}
        c._lock_static(key, identity, source.vertices, affine, *topology.values())
        entry = c._publish(key, identity, "usd_mesh", source.vertices, affine, topology)
        c.source_geometry = {"meshes": [{"geometry_id": entry["geometry_id"]}]}
        c._source_bindings = [0]
        c._source_readers[0] = lambda: (source.vertices, affine, topology)
        output.body_q = [[0, 0, 0, 0, 0, 0, 1]]
        read = lambda: c.source_world_geometry(model, output)
        first = read()
    old = deepcopy(c.geometry_catalog)
    fingerprints = c._static_fingerprints.copy()
    publisher = codec.publish_binary_geometry
    source.vertices[0, 0] = np.nan if failure == "nonfinite" else 9
    calls = []
    if failure == "publication":
        def fail(*args, **kwargs):
            calls.append(1)
            raise ValueError("injected publication failure")
        monkeypatch.setattr(codec, "publish_binary_geometry", fail)
    for _ in range(2):
        if source_kind == "usd":
            with pytest.raises(ValueError):
                read()
        else:
            result = read()
            assert result["coverage"] == "partial"
            assert result["shapes"][0]["availability"] == "unavailable"
        assert c.geometry_catalog == old
        assert c._static_fingerprints == fingerprints
        assert c._entries[key]["geometry_id"] == first["shapes"][0]["geometry_id"]
    if failure == "publication":
        assert len(calls) == 2
        monkeypatch.setattr(codec, "publish_binary_geometry", publisher)
    source.vertices[0, 0] = 9
    repaired = read()
    assert repaired["coverage"] == "complete"
    assert repaired["shapes"][0]["geometry_id"] != first["shapes"][0]["geometry_id"]
    assert c._static_fingerprints != fingerprints
    assert len(c.geometry_catalog["entries"]) == 2
    assert all(c.geometry_catalog["entries"][gid] == entry for gid, entry in old["entries"].items())


@pytest.mark.parametrize("budget", ["max_catalog_entries", "max_artifact_bytes"])
@pytest.mark.parametrize("revision", [False, True])
def test_aggregate_publication_rejected_before_files_and_retains_old(tmp_path, monkeypatch, budget, revision):
    from copy import deepcopy
    from datafarm.kernel import measurement_geometry_codec as codec
    limits = codec.current_binary_geometry_limits()
    vertices = np.array([[1., 2., 3.]], dtype=np.float32)
    # NPY v1 header for this array is 128 bytes; exact boundary allows one entry.
    limits[budget] = 1 if budget == "max_catalog_entries" else vertices.nbytes + 128
    with codec.binary_geometry_scope(limits):
        c = capture(tmp_path)
        key = ("source_geometry", 0)
        identity = {"mesh_index": 0}
        c._lock_static(key, identity, vertices)
        old_entry = c._publish(key, identity, "mesh", vertices, np.eye(4))
        old = deepcopy(c.geometry_catalog)
        fingerprints = c._static_fingerprints.copy()
        paths = {p.relative_to(c.store.root): p.read_bytes() for p in c.store.root.rglob('*') if p.is_file()}
        writer = c.store.put_file
        candidate_key = key if revision else ("source_geometry", 1)
        candidate_identity = identity if revision else {"mesh_index": 1}
        vertices[0, 0] = 4
        def forbidden(*args, **kwargs):
            pytest.fail("new file publication reached despite aggregate budget")
        monkeypatch.setattr(codec, "publish_binary_geometry", forbidden)
        monkeypatch.setattr(c.store, "put_file", forbidden)
        for _ in range(2):
            assert c._lock_static(candidate_key, candidate_identity, vertices)
            with pytest.raises(codec.BinaryGeometryError) as error:
                c._publish(candidate_key, candidate_identity, "mesh", vertices, np.eye(4))
            diag = error.value.diagnostics
            resource = "catalog_entries" if budget == "max_catalog_entries" else "artifact_bytes"
            assert diag["reason_code"] == "GEOMETRY_BUDGET_EXCEEDED"
            assert diag["processing_stage"] == "aggregate_publication_preflight"
            assert diag["geometry_source"] == "source_geometry" and diag["geometry_id"]
            assert diag[resource] > diag["max_" + resource]
            assert c.geometry_catalog == old and c._static_fingerprints == fingerprints
            assert c._entries[key] == old_entry
        assert len(c.publication_diagnostics) == 2
        assert paths == {p.relative_to(c.store.root): p.read_bytes() for p in c.store.root.rglob('*') if p.is_file()}
        monkeypatch.setattr(c.store, "put_file", writer)
        if budget == "max_artifact_bytes":
            # The new stream's NPY header is real artifact storage, even empty.
            # A cap fully consumed by static geometry cannot admit that export.
            with pytest.raises(codec.BinaryGeometryError, match="transform_metadata"):
                c.export({"actions": [], "setup": {"control_dt_s": .1}})
            assert len(c.publication_diagnostics) == 2
        else:
            exported = c.export({"actions": [], "setup": {"control_dt_s": .1}})
            assert exported["publication_diagnostics"] == c.publication_diagnostics
            exported["publication_diagnostics"].clear()
            assert len(c.publication_diagnostics) == 2
        # Exact existing revision is allowed at capacity, without any publication.
        vertices[0, 0] = 1
        c._lock_static(key, identity, vertices)
        assert c._publish(key, identity, "mesh", vertices, np.eye(4)) == old_entry


def test_aggregate_repeated_blobs_charged_per_catalog_entry(tmp_path, monkeypatch):
    from datafarm.kernel import measurement_geometry_codec as codec
    vertices = np.array([[1., 2., 3.]])
    limits = codec.current_binary_geometry_limits()
    limits["max_artifact_bytes"] = vertices.nbytes + 128
    with codec.binary_geometry_scope(limits):
        c = capture(tmp_path)
        c._publish(("source_geometry", 0), {"id": 0}, "mesh", vertices, np.eye(4))
        monkeypatch.setattr(c.store, "put_file", lambda *a, **kw: pytest.fail("publication before cap"))
        with pytest.raises(codec.BinaryGeometryError, match="aggregate_publication_preflight"):
            c._publish(("backend_source_geometry", 0), {"id": 0}, "mesh", vertices, np.eye(4))
        assert len(c.geometry_catalog["entries"]) == 1


def test_cooked_failed_revision_retries_without_stale_available_shape(tmp_path):
    from copy import deepcopy
    c = capture(tmp_path)
    compiled = SimpleNamespace(ngeom=1, nmesh=1, geom_bodyid=np.array([0]), geom_type=np.array([7]),
        geom_size=np.ones((1, 3)), geom_dataid=np.array([0]), mesh_vertadr=np.array([0]),
        mesh_vertnum=np.array([3]), mesh_vert=np.eye(3, dtype=np.float32),
        mesh_faceadr=np.array([0]), mesh_facenum=np.array([1]), mesh_face=np.array([[0, 1, 2]], dtype=np.int32))
    solver = SimpleNamespace(mj_model=compiled, mjc_geom_to_newton_shape=[[0]],
        mjw_model=SimpleNamespace(geom_pos=[[[0, 0, 0]]], geom_quat=[[[1, 0, 0, 0]]]))
    model, output = SimpleNamespace(shape_body=[-1], body_label=[]), SimpleNamespace(body_q=[])
    read = lambda: cooked_geometry(solver, [], backend_model=model, output=output, capture=c)
    first = read()
    old, fingerprints = deepcopy(c.geometry_catalog), c._static_fingerprints.copy()
    compiled.mesh_face[0, 2] = 3
    for _ in range(2):
        current = read()
        assert current["coverage"] == "partial"
        assert current["shapes"][0]["availability"] == "unavailable"
        assert c.geometry_catalog == old and c._static_fingerprints == fingerprints
    compiled.mesh_face[0] = [2, 1, 0]
    second = read()
    assert second["coverage"] == "complete"
    assert first["shapes"][0]["geometry_id"] != second["shapes"][0]["geometry_id"]
    assert len(c.geometry_catalog["entries"]) == 2


def test_aggregate_topology_headers_exact_boundary_no_temporary_file(tmp_path, monkeypatch):
    import tempfile
    from datafarm.kernel import measurement_geometry_codec as codec
    limits = codec.current_binary_geometry_limits()
    vertices = np.eye(3, dtype=np.float32)
    topology = {"triangle_indices": np.array([0, 1, 2], dtype=np.int32)}
    entry_size = vertices.nbytes + topology["triangle_indices"].nbytes + 256
    limits["max_artifact_bytes"] = entry_size * 2 - 1
    with codec.binary_geometry_scope(limits):
        c = capture(tmp_path)
        first = c._publish(("source_geometry", 0), {"id": 0}, "mesh", vertices, np.eye(4), topology)
        assert sum(d["file_bytes"] for d in first["arrays"].values()) == entry_size
        monkeypatch.setattr(tempfile, "TemporaryDirectory", lambda *a, **kw: pytest.fail("temporary file before cap"))
        monkeypatch.setattr(tempfile, "mkstemp", lambda *a, **kw: pytest.fail("snapshot before cap"))
        with pytest.raises(codec.BinaryGeometryError) as error:
            c._publish(("source_geometry", 1), {"id": 1}, "mesh", vertices, np.eye(4), topology)
        assert error.value.diagnostics["artifact_bytes"] == entry_size * 2
        assert error.value.diagnostics["max_artifact_bytes"] == entry_size * 2 - 1
        assert c.geometry_catalog["entries"] == {first["geometry_id"]: first}
