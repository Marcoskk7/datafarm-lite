"""Current binary catalog contracts only; not evidence of physical Q2/Q3 runs."""
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest

from datafarm.kernel import measurement_geometry_codec as codec
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.store import ArtifactStore, ArtifactIntegrityError


def build(tmp_path, source="source_geometry", topology=None):
    store = ArtifactStore(tmp_path / "store")
    vertices = np.array([[0., -0., 0.], [1., 0., 0.], [0., 1., 0.]], dtype="<f8")
    entry = codec.publish_binary_geometry(
        store, geometry_source=source, source_identity={"body_ref": "usd:/body", "shape_index": 0},
        shape_type="mesh", vertices_local=vertices, local_transform=np.eye(4),
        topology=topology if topology is not None else {"triangle_indices": np.array([0, 1, 2], dtype="<i4")})
    catalog = {"schema": codec.BINARY_GEOMETRY_SCHEMA, "entries": {entry["geometry_id"]: entry}}
    rows = [{"control_step": 0, "substep_index": i, "time_s": (i + 1) * .05,
             "shapes": [{"geometry_id": entry["geometry_id"], "body_pose": np.eye(4).tolist(),
                         "shape_transform": np.eye(4).tolist(), "source_mapping": entry["source_identity"]}]}
            for i in range(2)]
    return store, vertices, entry, catalog, rows


def validate(store, catalog, rows, **kwargs):
    return codec.validate_binary_geometry_catalog(store, catalog, rows, action_count=1,
                                                  substeps=2, control_dt_s=.1, **kwargs)


def resolve(store, catalog, rows, gid, **kwargs):
    return codec.resolve_binary_geometry_world(store, catalog, rows, gid, control_step=0,
            substep_index=1, action_count=1, substeps=2, control_dt_s=.1, **kwargs)


def test_static_files_exact_dtype_signed_zero_topology_and_no_world_expansion(tmp_path):
    store, vertices, entry, catalog, rows = build(tmp_path)
    receipt = validate(store, catalog, rows)
    assert receipt["world_expanded"] is False
    assert receipt["dynamic_samples"] == 2
    with store.open_verified_file(ArtifactRef.from_dict(entry["arrays"]["vertices_local"]["ref"])) as handle:
        actual = np.load(handle, allow_pickle=False)
    assert actual.dtype.str == vertices.dtype.str
    assert actual.tobytes() == vertices.tobytes()
    assert np.signbit(actual[0, 1])
    with store.open_verified_file(ArtifactRef.from_dict(entry["arrays"]["triangle_indices"]["ref"])) as handle:
        assert np.load(handle, allow_pickle=False).tolist() == [0, 1, 2]


@pytest.mark.parametrize("source", sorted(codec.BINARY_GEOMETRY_SOURCES))
def test_sources_remain_distinct(tmp_path, source):
    _, _, entry, _, _ = build(tmp_path, source)
    _, _, other, _, _ = build(tmp_path, "cooked_geometry" if source != "cooked_geometry" else "source_geometry")
    assert entry["geometry_id"] != other["geometry_id"]
    assert entry["arrays"]["vertices_local"]["ref"] == other["arrays"]["vertices_local"]["ref"]


@pytest.mark.parametrize("dtype", ["<f4", "<f8", ">f8", "<i4"])
def test_dtype_not_downcast(tmp_path, dtype):
    store = ArtifactStore(tmp_path / "store")
    vertices = np.array([[1, 2, 3]], dtype=dtype)
    entry = codec.publish_binary_geometry(store, geometry_source="cooked_geometry",
        source_identity={"geom_index": 0}, shape_type="mesh", vertices_local=vertices, local_transform=np.eye(4))
    assert entry["arrays"]["vertices_local"]["dtype"] == vertices.dtype.str


def test_full_affine_reflection_shear_scale_and_dynamic_transform(tmp_path):
    store, vertices, entry, catalog, rows = build(tmp_path)
    local = np.array([[-2., .3, 0, 2], [0, 3, .2, 1], [0, 0, 4, -2], [0, 0, 0, 1]])
    entry = codec.publish_binary_geometry(store, geometry_source="source_geometry", source_identity=entry["source_identity"],
        shape_type="mesh", vertices_local=vertices, local_transform=local)
    catalog["entries"] = {entry["geometry_id"]: entry}
    for row in rows:
        row["shapes"][0]["geometry_id"] = entry["geometry_id"]
    body = np.array([[0., -1, 0, 5], [1, 0, 0, 6], [0, 0, 1, 7], [0, 0, 0, 1]])
    shape = np.eye(4); shape[0, 3] = 2
    rows[-1]["shapes"][0].update(body_pose=body.tolist(), shape_transform=shape.tolist())
    actual = resolve(store, catalog, rows, entry["geometry_id"])
    expected = (np.c_[vertices, np.ones(3)] @ (body @ shape @ local).T)[:, :3]
    np.testing.assert_array_equal(actual["vertices_world_m"], expected)
    assert actual["time_s"] == .1


@pytest.mark.parametrize("mutation", ["missing_tail", "clock", "duplicate_clock", "missing_shape", "bad_source", "bad_affine", "unknown_id"])
def test_dynamic_coverage_and_mapping_reject(tmp_path, mutation):
    store, _, _, catalog, rows = build(tmp_path)
    if mutation == "missing_tail": rows.pop()
    elif mutation == "clock": rows[1]["time_s"] = .11
    elif mutation == "duplicate_clock": rows[1]["substep_index"] = 0
    elif mutation == "missing_shape": rows[1]["shapes"] = []
    elif mutation == "bad_source": rows[1]["shapes"][0]["source_mapping"] = {"other": 0}
    elif mutation == "bad_affine": rows[1]["shapes"][0]["body_pose"][3][0] = 1
    else: rows[1]["shapes"][0]["geometry_id"] = "f" * 64
    with pytest.raises(ValueError): validate(store, catalog, rows)


@pytest.mark.parametrize("mutation", ["hash", "dtype", "shape", "nbytes", "source", "topology"])
def test_descriptor_tamper_reject(tmp_path, mutation):
    store, _, entry, catalog, rows = build(tmp_path)
    if mutation == "hash": entry["geometry_hash"] = "f" * 64
    elif mutation == "source": entry["geometry_source"] = "merged"
    elif mutation == "topology": entry["arrays"]["triangle_indices"]["dtype"] = "<f8"
    else: entry["arrays"]["vertices_local"][mutation] = {"dtype": "<f4", "shape": [2, 3], "nbytes": 1}[mutation]
    with pytest.raises(ValueError): validate(store, catalog, rows)


@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
def test_nonfinite_vertices_not_published(tmp_path, bad):
    store = ArtifactStore(tmp_path / "store")
    with pytest.raises(ValueError, match="nonfinite"):
        codec.publish_binary_geometry(store, geometry_source="source_geometry", source_identity={"id": "x"},
            shape_type="mesh", vertices_local=np.array([[bad, 0, 0]]), local_transform=np.eye(4))
    assert not list(store.root.glob("**/*.blob"))


@pytest.mark.parametrize("topology", [
    {"triangle_indices": np.array([0, 1, 3])}, {"triangle_indices": np.array([0, 1])},
    {"face_vertex_counts": np.array([3]), "face_vertex_indices": np.array([0, 1])},
    {"face_vertex_counts": np.array([2]), "face_vertex_indices": np.array([0, 1])},
])
def test_invalid_topology_reject(tmp_path, topology):
    with pytest.raises(ValueError): build(tmp_path, topology=topology)


def test_polygon_topology_not_triangulated(tmp_path):
    topology = {"face_vertex_counts": np.array([3], dtype="<i8"),
                "face_vertex_indices": np.array([2, 1, 0], dtype="<i8")}
    store, _, entry, catalog, rows = build(tmp_path, topology=topology)
    validate(store, catalog, rows)
    assert "triangle_indices" not in entry["arrays"]


def test_local_resolution_budget_before_any_read(tmp_path, monkeypatch):
    store, _, entry, catalog, rows = build(tmp_path)
    monkeypatch.setattr(store, "open_verified_file", lambda *_: pytest.fail("read before budget"))
    with pytest.raises(codec.BinaryGeometryError) as error:
        resolve(store, catalog, rows, entry["geometry_id"], limits={"max_expanded_bytes": 1})
    diag = error.value.diagnostics
    assert diag["geometry_source"] == "source_geometry"
    assert diag["geometry_id"] == entry["geometry_id"]
    assert diag["control_step"] == 0 and diag["substep"] == 1
    assert diag["expanded_bytes"] > diag["max_expanded_bytes"]
    assert diag["processing_stage"] == "world_resolution"


def test_missing_unrelated_file_does_not_trigger_full_expansion(tmp_path, monkeypatch):
    store, _, entry, catalog, rows = build(tmp_path)
    other = codec.publish_binary_geometry(store, geometry_source="backend_source_geometry",
        source_identity={"id": "other"}, shape_type="mesh", vertices_local=np.array([[8., 9., 10.]]), local_transform=np.eye(4))
    catalog["entries"][other["geometry_id"]] = other
    for row in rows:
        row["shapes"].append({"geometry_id": other["geometry_id"], "body_pose": np.eye(4).tolist(),
            "shape_transform": np.eye(4).tolist(), "source_mapping": other["source_identity"]})
    other_ref = ArtifactRef.from_dict(other["arrays"]["vertices_local"]["ref"])
    store._path(other_ref.sha256, other_ref.media_type).unlink()
    monkeypatch.setattr(store, "load_bytes", lambda *_: pytest.fail("raw bytes path used"))
    resolve(store, catalog, rows, entry["geometry_id"])
    with pytest.raises(ArtifactIntegrityError): validate(store, catalog, rows)


def test_binary_hash_tamper_rejected(tmp_path):
    store, _, entry, catalog, rows = build(tmp_path)
    ref = ArtifactRef.from_dict(entry["arrays"]["vertices_local"]["ref"])
    path = store._path(ref.sha256, ref.media_type)
    with path.open("r+b") as handle: handle.seek(-1, 2); handle.write(b"x")
    with pytest.raises(ArtifactIntegrityError): validate(store, catalog, rows)


def test_new_api_rejects_old_transport(tmp_path):
    store = ArtifactStore(tmp_path / "store")
    with pytest.raises(ValueError, match="current binary"):
        validate(store, {"geometry_encoding": codec.ENCODING}, [])


def test_descriptor_budget_diagnostics(tmp_path):
    store, _, _, catalog, rows = build(tmp_path)
    for limits in ({"max_wire_bytes": 1}, {"max_nodes": 1}, {"max_depth": 1}, {"max_artifact_bytes": 1}):
        with pytest.raises(codec.BinaryGeometryError) as error: validate(store, catalog, rows, limits=limits)
        assert error.value.diagnostics["processing_stage"]


def test_no_catalog_or_input_mutation(tmp_path):
    store, _, entry, catalog, rows = build(tmp_path)
    before = deepcopy((catalog, rows))
    validate(store, catalog, rows)
    resolve(store, catalog, rows, entry["geometry_id"])
    assert (catalog, rows) == before


def test_header_checked_before_array_allocation(tmp_path):
    store, _, entry, catalog, rows = build(tmp_path)
    descriptor = entry["arrays"]["vertices_local"]
    # A valid content hash with metadata claiming a different dtype must still fail.
    descriptor["dtype"] = "<i8"
    body = {k: v for k, v in entry.items() if k not in ("geometry_id", "geometry_hash")}
    digest = codec._binary_json_digest(body)
    entry.update(geometry_id=digest, geometry_hash=digest)
    catalog["entries"] = {digest: entry}
    for row in rows: row["shapes"][0]["geometry_id"] = digest
    with pytest.raises(ValueError, match="header dtype/shape"):
        validate(store, catalog, rows)


def test_duplicate_dynamic_shape_rejected(tmp_path):
    store, _, entry, catalog, rows = build(tmp_path)
    other = codec.publish_binary_geometry(store, geometry_source="cooked_geometry",
        source_identity={"geom_index": 1}, shape_type="mesh", vertices_local=np.array([[0., 0., 0.]]), local_transform=np.eye(4))
    catalog["entries"][other["geometry_id"]] = other
    for row in rows: row["shapes"].append(deepcopy(row["shapes"][0]))
    with pytest.raises(ValueError, match="duplicate"): validate(store, catalog, rows)


def test_static_vertices_not_duplicated_for_dynamic_samples(tmp_path):
    store, _, entry, catalog, _ = build(tmp_path)
    rows = [{"control_step": step, "substep_index": sub, "time_s": (step + (sub + 1) / 2) * .1,
             "shapes": [{"geometry_id": entry["geometry_id"], "body_pose": np.eye(4).tolist(),
                         "shape_transform": np.eye(4).tolist(), "source_mapping": entry["source_identity"]}]}
            for step in range(20) for sub in range(2)]
    receipt = codec.validate_binary_geometry_catalog(store, catalog, rows, action_count=20,
                                                      substeps=2, control_dt_s=.1)
    assert len(catalog["entries"]) == 1
    assert receipt["artifact_bytes"] == sum(d["file_bytes"] for d in entry["arrays"].values())
    assert receipt["dynamic_samples"] == 40


def test_unknown_local_sample_and_geometry_rejected(tmp_path):
    store, _, _, catalog, rows = build(tmp_path)
    with pytest.raises(ValueError, match="not in current catalog"):
        resolve(store, catalog, rows, "f" * 64)
    with pytest.raises(ValueError, match="outside clock"):
        codec.resolve_binary_geometry_world(store, catalog, rows, next(iter(catalog["entries"])),
            control_step=1, substep_index=0, action_count=1, substeps=2, control_dt_s=.1)


def metadata(catalog, rows, **kwargs):
    return codec.validate_binary_geometry_metadata(catalog, rows, action_count=1,
        substeps=2, control_dt_s=.1, **kwargs)


def test_metadata_never_reads_binary_even_when_missing(tmp_path, monkeypatch):
    store, _, entry, catalog, rows = build(tmp_path)
    ref = ArtifactRef.from_dict(entry["arrays"]["vertices_local"]["ref"])
    store._path(ref.sha256, ref.media_type).unlink()
    monkeypatch.setattr(codec, "_read_binary_array", lambda *_: pytest.fail("metadata read binary"))
    receipt = metadata(catalog, rows)
    assert receipt["coverage"] == "complete"
    assert receipt["binary_verified"] is False
    assert receipt["world_expanded"] is False


@pytest.mark.parametrize("mutation", ["missing_tail", "missing_shape", "hash", "mapping", "clock"])
def test_metadata_rejects_incomplete_or_tampered_complete(tmp_path, mutation):
    _, _, entry, catalog, rows = build(tmp_path)
    if mutation == "missing_tail": rows.pop()
    elif mutation == "missing_shape": rows[-1]["shapes"] = []
    elif mutation == "hash": entry["geometry_hash"] = "0" * 64
    elif mutation == "mapping": rows[-1]["shapes"][0]["source_mapping"] = {"wrong": 1}
    else: rows[-1]["time_s"] += 1
    with pytest.raises(ValueError): metadata(catalog, rows)


@pytest.mark.parametrize("missing", ["tail", "shape", "early_sample", "all_samples"])
def test_explicit_partial_can_be_saved_not_promoted(tmp_path, missing):
    store, _, _, catalog, rows = build(tmp_path)
    if missing == "tail": rows.pop()
    elif missing == "shape": rows[-1]["shapes"] = []
    elif missing == "early_sample": rows.pop(0)
    else: rows.clear()
    args = {"coverage": "partial", "unavailable_reason": "GEOMETRY_UNAVAILABLE"}
    receipt = metadata(catalog, rows, **args)
    assert receipt["coverage"] == "partial" and not receipt["binary_verified"]
    receipt = validate(store, catalog, rows, **args)
    assert receipt["coverage"] == "partial" and receipt["binary_verified"]
    with pytest.raises(ValueError): metadata(catalog, rows)


@pytest.mark.parametrize("reason", [None, "", " ", False])
def test_partial_requires_explicit_reason(tmp_path, reason):
    _, _, _, catalog, rows = build(tmp_path)
    with pytest.raises(ValueError, match="unavailable_reason"):
        metadata(catalog, rows, coverage="partial", unavailable_reason=reason)


def test_complete_rejects_unavailable_reason(tmp_path):
    _, _, _, catalog, rows = build(tmp_path)
    with pytest.raises(ValueError, match="cannot carry"):
        metadata(catalog, rows, unavailable_reason="GEOMETRY_UNAVAILABLE")


def test_partial_does_not_relax_integrity_or_clock(tmp_path):
    _, _, _, catalog, rows = build(tmp_path)
    rows[-1]["shapes"] = []
    rows[-1]["substep_index"] = 0
    with pytest.raises(ValueError, match="clock"):
        metadata(catalog, rows, coverage="partial", unavailable_reason="MISSING_GEOMETRY")


def test_static_revisions_keep_history_and_one_active_per_sample(tmp_path):
    store, vertices, entry, catalog, rows = build(tmp_path)
    revised = codec.publish_binary_geometry(store, geometry_source=entry["geometry_source"],
        source_identity=entry["source_identity"], shape_type="mesh", vertices_local=vertices * 2,
        local_transform=np.eye(4), topology={"triangle_indices": np.array([0, 1, 2], dtype="<i4")})
    assert revised["geometry_id"] != entry["geometry_id"]
    catalog["entries"][revised["geometry_id"]] = revised
    rows[1]["shapes"][0] = {"geometry_id": revised["geometry_id"], "body_pose": np.eye(4).tolist(),
        "shape_transform": np.eye(4).tolist(), "source_mapping": revised["source_identity"]}
    receipt = validate(store, catalog, rows)
    assert receipt["catalog_entries"] == 2
    result = resolve(store, catalog, rows, revised["geometry_id"])
    assert np.array_equal(result["vertices_world_m"], vertices * 2)
    rows[1]["shapes"].append({**rows[0]["shapes"][0]})
    with pytest.raises(ValueError, match="mapping|duplicate"):
        validate(store, catalog, rows)


def test_inactive_geometry_revision_has_structured_failure(tmp_path):
    store, vertices, entry, catalog, rows = build(tmp_path)
    other = codec.publish_binary_geometry(store, geometry_source=entry["geometry_source"],
        source_identity=entry["source_identity"], shape_type="mesh", vertices_local=vertices * 2,
        local_transform=np.eye(4), topology={"triangle_indices": np.array([0, 1, 2], dtype="<i4")})
    catalog["entries"][other["geometry_id"]] = other
    with pytest.raises(codec.BinaryGeometryError) as error:
        resolve(store, catalog, rows, other["geometry_id"])
    assert error.value.diagnostics["reason_code"] == "GEOMETRY_REVISION_NOT_ACTIVE"
    assert error.value.diagnostics["control_step"] == 0
    assert error.value.diagnostics["substep"] == 1



def test_binary_actual_file_budget_rejected_before_snapshot_payload(tmp_path, monkeypatch):
    store, _, entry, catalog, rows = build(tmp_path)
    descriptor = entry["arrays"]["vertices_local"]
    # Hash-valid but oversized content cannot use a small declared descriptor
    # to force a large disk snapshot before its header/size is checked.
    ref = store.put_bytes("measurement.geometry-array", b"X" * (descriptor["file_bytes"] + 4096),
                          media_type=codec.BINARY_GEOMETRY_MEDIA)
    descriptor["ref"] = ref.to_dict()
    body = {k:v for k,v in entry.items() if k not in ("geometry_id", "geometry_hash")}
    digest = codec._binary_json_digest(body)
    entry.update(geometry_id=digest, geometry_hash=digest)
    catalog["entries"] = {digest:entry}
    for sample in rows: sample["shapes"][0]["geometry_id"] = digest
    original = Path.open
    target = store._path(ref.sha256, ref.media_type)
    class Guard:
        def __init__(self, handle): self.handle = handle
        def __enter__(self): return self
        def __exit__(self, *args): self.handle.close()
        def fileno(self): return self.handle.fileno()
        def read(self, *args): pytest.fail("oversized binary copied before byte-budget check")
    def guarded(path, *args, **kwargs):
        handle = original(path, *args, **kwargs)
        return Guard(handle) if path == target and args == ("rb",) else handle
    monkeypatch.setattr(Path, "open", guarded)
    with pytest.raises(ArtifactIntegrityError, match="snapshot byte budget exceeded"):
        validate(store, catalog, rows)
