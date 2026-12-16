"""Analytic infinite plane software contracts; not real Newton qualification."""
from copy import deepcopy
import numpy as np
import pytest
from datafarm.kernel import measurement_geometry_codec as codec
from datafarm.kernel.store import ArtifactStore


def plane(**changes):
    return {"schema": "analytic-plane/1", "normal_local": [0., 0., 1.],
            "offset_local_m": 0., "extent": "unbounded", **changes}


def publish(store, **kwargs):
    return codec.publish_binary_geometry(store, geometry_source="cooked_geometry",
        source_identity={"geom_index": 0, "body_index": -1}, shape_type="plane",
        local_transform=np.eye(4), analytic=plane(), **kwargs)


def bundle(tmp_path):
    store = ArtifactStore(tmp_path / "store")
    entry = publish(store)
    catalog = {"schema": codec.BINARY_GEOMETRY_SCHEMA, "entries": {entry["geometry_id"]: entry}}
    rows = [{"control_step": 0, "substep_index": i, "time_s": (i+1)*.05,
             "shapes": [{"geometry_id": entry["geometry_id"], "body_pose": np.eye(4).tolist(),
                         "shape_transform": np.eye(4).tolist(), "source_mapping": entry["source_identity"]}]}
            for i in range(2)]
    return store, entry, catalog, rows


def resolve(store, entry, catalog, rows, **kw):
    return codec.resolve_binary_geometry_plane_world(store, catalog, rows, entry["geometry_id"],
        control_step=0, substep_index=1, action_count=1, substeps=2, control_dt_s=.1, **kw)


def test_plane_no_fake_vertices_files_or_bounds(tmp_path):
    store, entry, catalog, rows = bundle(tmp_path)
    assert catalog["schema"] == "binary-geometry-catalog/2"
    assert "arrays" not in entry
    assert "vertices" not in str(entry) and "aabb" not in str(entry).lower()
    assert not list(store.root.rglob("*.blob"))
    result = codec.validate_binary_geometry_catalog(store, catalog, rows,
        action_count=1, substeps=2, control_dt_s=.1)
    assert result["artifact_bytes"] == 0 and result["binary_verified"]
    assert entry["geometry_id"] == entry["geometry_hash"]
    with pytest.raises(codec.BinaryGeometryError, match="ANALYTIC_GEOMETRY_HAS_NO_VERTICES"):
        codec.resolve_binary_geometry_world(store, catalog, rows, entry["geometry_id"],
            control_step=0, substep_index=1, action_count=1, substeps=2, control_dt_s=.1)


@pytest.mark.parametrize("bad", [plane(normal_local=[0.,0.,0.]), plane(normal_local=[0.,0.,2.]),
    plane(normal_local=[False,0.,1.]), plane(offset_local_m=True), plane(offset_local_m=np.inf),
    plane(normal_local=[np.nan,0.,1.]), plane(extent="finite"), plane(aabb=[0,1]),
    plane(schema="analytic-plane/0")])
def test_bad_plane_rejected_before_publication(tmp_path, bad):
    store = ArtifactStore(tmp_path)
    with pytest.raises(ValueError):
        codec.publish_binary_geometry(store, geometry_source="cooked_geometry", source_identity={"id":0},
            shape_type="plane", local_transform=np.eye(4), analytic=bad)
    assert not list(tmp_path.rglob("*.blob"))


@pytest.mark.parametrize("extra", [{"vertices_local": np.eye(3)}, {"topology": {}},
                                  {"topology": {"triangle_indices": np.array([0,1,2])}}])
def test_mutually_exclusive(tmp_path, extra):
    with pytest.raises(ValueError, match="mutually exclusive"):
        publish(ArtifactStore(tmp_path), **extra)


def test_hash_source_coefficients_and_transform_bound(tmp_path):
    store, entry, catalog, rows = bundle(tmp_path)
    for change in ("source", "offset", "normal", "transform"):
        args = dict(geometry_source="cooked_geometry", source_identity=entry["source_identity"],
                    shape_type="plane", local_transform=np.eye(4), analytic=plane())
        if change == "source": args["geometry_source"] = "backend_source_geometry"
        elif change == "offset": args["analytic"]["offset_local_m"] = 1.
        elif change == "normal": args["analytic"]["normal_local"] = [0.,0.,-1.]
        else: args["local_transform"][0,3] = 2.
        other = codec.publish_binary_geometry(store, **args)
        assert other["geometry_id"] != entry["geometry_id"]
    entry["analytic"]["offset_local_m"] = 3.
    with pytest.raises(ValueError, match="identity/hash"):
        resolve(store, entry, catalog, rows)


def test_translated_rotated_plane_expected_without_inverse_transpose(tmp_path):
    store, entry, catalog, rows = bundle(tmp_path)
    # z=0 -> x=5 under 90deg y rotation and translation; independent analytic expected.
    body = np.array([[0.,0.,1.,5.], [0.,1.,0.,6.], [-1.,0.,0.,7.], [0.,0.,0.,1.]])
    rows[1]["shapes"][0]["body_pose"] = body.tolist()
    value = resolve(store, entry, catalog, rows)
    np.testing.assert_allclose(value["normal_world"], [1.,0.,0.], atol=1e-15)
    assert value["offset_world_m"] == 5. and value["time_s"] == .1
    assert value["extent"] == "unbounded" and "vertices_world_m" not in value


def test_full_affine_shear_reflection_scale_once(tmp_path):
    store, entry, catalog, rows = bundle(tmp_path)
    # Transform original plane points directly; do not reuse inverse transpose as oracle.
    affine = np.array([[-2.,.3,.7,2.], [0.,3.,.2,1.], [.4,.5,4.,-2.], [0.,0.,0.,1.]])
    replacement = codec.publish_binary_geometry(store, geometry_source=entry["geometry_source"],
        source_identity=entry["source_identity"], shape_type="plane", local_transform=affine, analytic=plane())
    catalog["entries"] = {replacement["geometry_id"]: replacement}
    shape = np.eye(4); shape[2,3] = 3.
    for row in rows:
        row["shapes"][0].update(geometry_id=replacement["geometry_id"], shape_transform=shape.tolist())
    out = resolve(store, replacement, catalog, rows)
    original = np.array([[0.,0.,0.,1.], [1.,0.,0.,1.], [0.,1.,0.,1.], [-10.,3.,0.,1.]])
    world = (original @ affine.T @ shape.T)[:,:3]
    np.testing.assert_allclose(world @ out["normal_world"], out["offset_world_m"], atol=1e-14)
    assert np.linalg.norm(out["normal_world"]) == pytest.approx(1.)
    # Preserve oriented side, including reflected affine.
    above = (np.array([0.,0.,1.,1.]) @ affine.T @ shape.T)[:3]
    assert above @ out["normal_world"] - out["offset_world_m"] > 0


@pytest.mark.parametrize("mutation", ["missing", "clock", "mapping", "old_schema", "singular"])
def test_dynamic_and_schema_rejections(tmp_path, mutation):
    store, entry, catalog, rows = bundle(tmp_path)
    if mutation == "missing": rows[1]["shapes"] = []
    elif mutation == "clock": rows[1]["time_s"] = .11
    elif mutation == "mapping": rows[1]["shapes"][0]["source_mapping"] = {"bad":0}
    elif mutation == "old_schema": catalog["schema"] = "binary-geometry-catalog/1"
    else: rows[1]["shapes"][0]["shape_transform"][0][0] = 0.
    with pytest.raises(ValueError): resolve(store, entry, catalog, rows)


def test_budget_and_no_artifact_read(tmp_path, monkeypatch):
    store, entry, catalog, rows = bundle(tmp_path)
    monkeypatch.setattr(store, "open_verified_file", lambda *a, **k: pytest.fail("plane read files"))
    resolve(store, entry, catalog, rows)
    with pytest.raises(codec.BinaryGeometryError) as err:
        resolve(store, entry, catalog, rows, limits={"max_expanded_bytes": 1023})
    assert err.value.diagnostics["processing_stage"] == "plane_world_resolution"
    assert err.value.diagnostics["control_step"] == 0
    for limits in ({"max_expanded_bytes": 159}, {"max_wire_bytes":1}, {"max_nodes":1}, {"max_depth":1}):
        with pytest.raises(codec.BinaryGeometryError):
            publish(store, limits=limits)
    assert not list(store.root.rglob("*.blob"))


def test_mixed_mesh_plane_keeps_mesh_interface_and_array_hashes(tmp_path):
    store, entry, catalog, rows = bundle(tmp_path)
    vertices = np.array([[0.,-0.,0.], [1.,0.,0.], [0.,1.,0.]], dtype=np.float32)
    mesh = codec.publish_binary_geometry(store, geometry_source="source_geometry", source_identity={"prim_ref":"usd:/ground"},
        shape_type="usd_mesh", vertices_local=vertices, local_transform=np.eye(4),
        topology={"face_vertex_counts":np.array([3],dtype=np.int32), "face_vertex_indices":np.array([2,0,1],dtype=np.int32)})
    assert "analytic" not in mesh and "arrays" in mesh
    catalog["entries"][mesh["geometry_id"]] = mesh
    for row in rows:
        row["shapes"].append({"geometry_id":mesh["geometry_id"], "body_pose":np.eye(4).tolist(),
            "shape_transform":np.eye(4).tolist(), "source_mapping":mesh["source_identity"]})
    result = codec.validate_binary_geometry_catalog(store, catalog, rows, action_count=1,substeps=2,control_dt_s=.1)
    assert result["catalog_entries"] == 2
    actual = codec.resolve_binary_geometry_world(store,catalog,rows,mesh["geometry_id"],
        control_step=0,substep_index=1,action_count=1,substeps=2,control_dt_s=.1)
    np.testing.assert_array_equal(actual["vertices_world_m"], vertices)
    with pytest.raises(codec.BinaryGeometryError,match="GEOMETRY_IS_NOT_ANALYTIC_PLANE"):
        resolve(store,mesh,catalog,rows)


def test_detached_and_singular_static(tmp_path):
    store = ArtifactStore(tmp_path)
    source = plane()
    entry = codec.publish_binary_geometry(store,geometry_source="backend_source_geometry",source_identity={"id":1},
        shape_type="plane",local_transform=np.eye(4),analytic=source)
    before = deepcopy(entry)
    source["offset_local_m"] = 7.
    assert entry == before
    bad = np.eye(4); bad[2,2] = 0.
    with pytest.raises(ValueError,match="singular"):
        codec.publish_binary_geometry(store,geometry_source="backend_source_geometry",source_identity={"id":1},
            shape_type="plane",local_transform=bad,analytic=plane())


def test_validator_rejects_mixed_branch_even_with_rehashed_metadata(tmp_path):
    store, entry, catalog, rows = bundle(tmp_path)
    entry["arrays"] = {}
    body = {k:v for k,v in entry.items() if k not in ("geometry_id","geometry_hash")}
    entry["geometry_id"] = entry["geometry_hash"] = codec._binary_json_digest(body)
    catalog["entries"] = {entry["geometry_id"]:entry}
    for row in rows: row["shapes"][0]["geometry_id"] = entry["geometry_id"]
    with pytest.raises(ValueError,match="exact current binary"):
        resolve(store,entry,catalog,rows)


def test_static_budget_validator_and_catalog_count(tmp_path):
    store, entry, catalog, rows = bundle(tmp_path)
    with pytest.raises(codec.BinaryGeometryError) as exc:
        codec.validate_binary_geometry_catalog(store,catalog,rows,action_count=1,substeps=2,control_dt_s=.1,
            limits={"max_expanded_bytes":159})
    assert exc.value.diagnostics["processing_stage"] == "static_validation"
    other = codec.publish_binary_geometry(store,geometry_source="backend_source_geometry",source_identity={"id":1},
        shape_type="plane",local_transform=np.eye(4),analytic=plane())
    catalog["entries"][other["geometry_id"]] = other
    for row in rows:
        row["shapes"].append({"geometry_id":other["geometry_id"],"body_pose":np.eye(4).tolist(),
            "shape_transform":np.eye(4).tolist(),"source_mapping":other["source_identity"]})
    with pytest.raises(codec.BinaryGeometryError) as exc:
        codec.validate_binary_geometry_metadata(catalog,rows,action_count=1,substeps=2,control_dt_s=.1,
            limits={"max_catalog_entries":1})
    assert exc.value.diagnostics["catalog_entries"] == 2


def test_inactive_historical_plane_not_resolved(tmp_path):
    store, entry, catalog, rows = bundle(tmp_path)
    other = codec.publish_binary_geometry(store,geometry_source=entry["geometry_source"],
        source_identity=entry["source_identity"],shape_type="plane",local_transform=np.eye(4),
        analytic=plane(offset_local_m=2.))
    catalog["entries"][other["geometry_id"]] = other
    with pytest.raises(codec.BinaryGeometryError,match="GEOMETRY_REVISION_NOT_ACTIVE"):
        resolve(store,other,catalog,rows)
    assert resolve(store,entry,catalog,rows)["offset_world_m"] == 0.


def test_native_convenience_publisher_same_schema_and_hash(tmp_path):
    store = ArtifactStore(tmp_path)
    expected = publish(store)
    actual = codec.publish_analytic_plane(store,geometry_source="cooked_geometry",
        source_identity={"geom_index":0,"body_index":-1},local_transform=np.eye(4))
    assert actual == expected
    with pytest.raises(ValueError,match="unit"):
        codec.publish_analytic_plane(store,geometry_source="cooked_geometry",source_identity={"id":1},
            local_transform=np.eye(4),normal_local=[0,0,2])


def test_judge_vertex_receipt_rejects_plane_before_array_access(tmp_path):
    from datafarm.judge.episode_input import geometry_receipt
    from datafarm.kernel.measurement_geometry_codec import binary_geometry_scope
    from datafarm.kernel.measurement_transport import transport_scope
    store, entry, catalog, rows = bundle(tmp_path)
    episode = {"actions": [None], "control_dt_s": .1, "episode_measurements": {
        "geometry_catalog": catalog, "geometry_transforms": rows,
        "configured_substeps": 2, "coverage": "complete"}}
    with transport_scope(), binary_geometry_scope(), pytest.raises(ValueError, match="numeric vertex receipt"):
        geometry_receipt(store, episode, [{"geometry_id": entry["geometry_id"],
            "control_step": 0, "substep_index": 0}])
