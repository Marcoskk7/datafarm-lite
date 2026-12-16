"""Scoped eager Newton/MJWarp diagnostics. Never claim CUDA graph callbacks are online reads.

Installed manager/model/solver are resolved on every control step (including after reset).
Raw solver coordinates are preserved with labels/address maps, not confused with robot q.
"""
from copy import deepcopy
from contextlib import contextmanager
from itertools import product
from datafarm.adapters.sim.isaac_scene import contacts_with_coverage, _body_owner, body_ref


def plain(value):
    return value.numpy().tolist() if hasattr(value, "numpy") else deepcopy(value)


def _detached_json_clone(value, _active=None):
    """Copy plain JSON per occurrence without deepcopy's geometry-sized memo.

    Numeric rows contain only immutable scalars: shallow row copies preserve
    types, ordering and signed zero. Shared containers are deliberately copied
    separately at every output position. Non-JSON objects retain deepcopy
    compatibility; cyclic plain containers are explicitly unsupported.
    """
    scalar_types = (str, int, float, bool, type(None))
    numeric_types = (int, float, bool, type(None))
    if type(value) in scalar_types:
        return value
    if type(value) not in (dict, list):
        return deepcopy(value)
    active = set() if _active is None else _active
    identity = id(value)
    if identity in active:
        raise ValueError("cyclic plain JSON measurement is unsupported")
    if type(value) is list:
        if all(type(v) in numeric_types for v in value):
            return value.copy()
        if all(type(row) is list and all(type(v) in numeric_types for v in row)
               for row in value):
            return [row.copy() for row in value]
    active.add(identity)
    try:
        if type(value) is dict:
            return {deepcopy(k): _detached_json_clone(v, active) for k, v in value.items()}
        return [_detached_json_clone(v, active) for v in value]
    finally:
        active.remove(identity)


def rigid_affine(matrix):
    """Extract right-handed rigid pose; retain affine residual in mesh binding.

    SVD handles scale/shear without silently canceling them as inverse(full body)
    would. Reflections stay in the residual geometry, never the rigid rotation.
    """
    import numpy as np
    value = np.asarray(matrix, dtype=float)
    if value.shape != (4,4) or not np.isfinite(value).all():
        raise ValueError('finite 4x4 body transform required')
    u, _, vh = np.linalg.svd(value[:3,:3])
    rotation = u @ vh
    if np.linalg.det(rotation) < 0:
        u[:,-1] *= -1
        rotation = u @ vh
    out = np.eye(4)
    out[:3,:3] = rotation
    out[:3,3] = value[:3,3]
    return out


def mapped_body(mapping, body_ids, geom, body_count):
    """An unavailable compiled mapping must not use Python's negative indexing."""
    if not 0 <= geom < len(mapping):
        raise ValueError('compiled geom mapping missing')
    shape = int(mapping[geom])
    if not 0 <= shape < len(body_ids):
        raise ValueError('compiled geom mapping unavailable')
    body = int(body_ids[shape])
    if not -1 <= body < body_count:
        raise ValueError('compiled body mapping unavailable')
    return body


def _pose_matrix(pose):
    from datafarm.render.plan import pose_matrix
    return pose_matrix({"position_m": pose[:3], "quaternion_xyzw": pose[3:]})


def cooked_geometry(solver, nodes, *, backend_model, output, capture):
    """Compiled local support geometry once; actual post-step poses each read."""
    import numpy as np
    model = solver.mj_model
    mapping = plain(solver.mjc_geom_to_newton_shape)[0]
    owners = plain(backend_model.shape_body)
    bodies = plain(output.body_q)
    local_positions = plain(solver.mjw_model.geom_pos)[0]
    local_quats = plain(solver.mjw_model.geom_quat)[0]  # wxyz
    import mujoco
    shapes = []
    for i in range(model.ngeom):
        identity = {"geom_index": i, "compiled_body_id": int(model.geom_bodyid[i])}
        try:
            body = mapped_body(mapping, owners, i, len(bodies))
            identity.update(body_index=body, shape_index=int(mapping[i]),
                            body_ref=body_ref(backend_model.body_label[body]) if body >= 0 else "world")
            q = local_quats[i]
            local = _pose_matrix([*local_positions[i], q[1], q[2], q[3], q[0]])
            key = ("cooked_geometry", i)
            kind = int(model.geom_type[i])
            if kind == 7:
                mesh = int(model.geom_dataid[i])
                if not 0 <= mesh < model.nmesh:
                    raise ValueError("COMPILED_MESH_MAPPING_UNAVAILABLE")
                va, vn = int(model.mesh_vertadr[mesh]), int(model.mesh_vertnum[mesh])
                fa, fn = int(model.mesh_faceadr[mesh]), int(model.mesh_facenum[mesh])
                changed = capture._lock_static(key, identity, [kind, mesh], model.mesh_vert[va:va + vn],
                                               model.mesh_face[fa:fa + fn])
            else:
                changed = capture._lock_static(key, identity, [kind], model.geom_size[i])
            if changed or key not in capture._entries:
                topology = None
                if kind == int(mujoco.mjtGeom.mjGEOM_PLANE):
                    capture._publish_plane(key, identity, np.eye(4))
                elif kind == 6:
                    vertices = np.asarray(list(product(*[(-v, v) for v in model.geom_size[i]])))
                elif kind == 7:
                    mesh = int(model.geom_dataid[i])
                    if not 0 <= mesh < model.nmesh:
                        raise ValueError("COMPILED_MESH_MAPPING_UNAVAILABLE")
                    start, count = int(model.mesh_vertadr[mesh]), int(model.mesh_vertnum[mesh])
                    vertices = np.asarray(model.mesh_vert[start:start + count])
                    start, count = int(model.mesh_faceadr[mesh]), int(model.mesh_facenum[mesh])
                    topology = {"triangle_indices": np.asarray(model.mesh_face[start:start + count]).reshape(-1)}
                else:
                    raise ValueError("GEOMETRY_TYPE_NOT_IMPLEMENTED")
                if kind != int(mujoco.mjtGeom.mjGEOM_PLANE):
                    capture._publish(key, identity, str(kind), vertices, np.eye(4), topology)
            body_pose = _pose_matrix(bodies[body]) if body >= 0 else np.eye(4)
            # Local transform is recorded dynamically, so it is applied exactly once.
            entry = capture._entries[key]
            dynamic = local
            world_pose = body_pose @ local
            shapes.append({**capture._transform(entry, body_pose, dynamic),
                           "geom_index": i, "position_m": world_pose[:3, 3].tolist(),
                           "rotation_matrix": world_pose[:3, :3].reshape(-1).tolist(),
                           "availability": "available", "boundary_kind": "compiled_collision_vertices",
                           "pose_sampling": "solver_output_body_x_compiled_geom_local",
                           "pose_recomposed_from_solver_output": True,
                           "post_integration_pose_verified": False})
        except (ValueError, IndexError, AttributeError) as exc:
            from datafarm.kernel.measurement_geometry_codec import BinaryGeometryError
            if isinstance(exc, BinaryGeometryError):
                raise
            shapes.append(capture._unavailable("cooked_geometry", identity, str(exc)))
    return {"availability": "available", "source": "MJWarp compiled geometry + solver output body pose",
            "coverage": "complete" if shapes and all(s["availability"] == "available" for s in shapes) else "partial",
            "shapes": shapes}


def verify_compiled_pose(solver, geometry):
    """Independent CPU kinematics on copied post-step qpos; no physics advance.

    The live MJWarp data/model is never changed. This checks only compiled
    geom world poses against recorded recomposition, not asset surface fidelity.
    """
    import numpy as np
    import mujoco
    from datafarm.kernel.io import sha256_json
    qpos = np.asarray(plain(solver.mjw_data.qpos), dtype=float)
    if qpos.shape != (1, solver.mj_model.nq) or not np.isfinite(qpos).all():
        raise ValueError('single-world compiled qpos required for pose verification')
    copied = mujoco.MjData(solver.mj_model)
    copied.qpos[:] = qpos[0]
    mujoco.mj_kinematics(solver.mj_model, copied)
    rows = []
    skipped = []
    for shape in geometry['shapes']:
        if shape.get('availability') == 'unavailable':
            skipped.append(shape.copy())
            continue
        i = shape['geom_index']
        position = np.asarray(shape['position_m'])
        rotation = np.asarray(shape['rotation_matrix']).reshape(3, 3)
        rows.append({'geom_index': i,
                     'reference_position_m': copied.geom_xpos[i].tolist(),
                     'reference_rotation_matrix': copied.geom_xmat[i].tolist(),
                     'position_residual_m': float(np.max(np.abs(position-copied.geom_xpos[i]))),
                     'rotation_matrix_residual': float(np.max(np.abs(rotation-copied.geom_xmat[i].reshape(3, 3))))})
    return {'availability': 'available', 'source': 'MuJoCo CPU mj_kinematics on copied post-step MJWarp qpos',
            'physics_advanced': False, 'live_solver_mutated': False,
            'qpos_sha256': sha256_json(qpos.tolist()), 'qpos': qpos.tolist(),
            'rows': rows, 'geometry_unavailable': skipped,
            'coverage': 'partial' if skipped or not rows else 'complete', 'tolerance_applied': False,
            'max_position_residual_m': max((r['position_residual_m'] for r in rows), default=None),
            'max_rotation_matrix_residual': max((r['rotation_matrix_residual'] for r in rows), default=None)}

def backend_source_geometry(model, output, nodes, *, capture):
    """Retained imported local arrays; scale lives only in catalog affine."""
    import numpy as np
    labels = list(model.body_label)
    owners = _body_owner(labels, nodes)
    bodies = plain(output.body_q)
    local = plain(model.shape_transform)
    scales, types, body_ids = plain(model.shape_scale), plain(model.shape_type), plain(model.shape_body)
    shapes = []
    import newton
    for i, kind in enumerate(types):
        body = int(body_ids[i])
        identity = {"shape_index": i, "body_index": body, "shape_ref": body_ref(model.shape_label[i])}
        try:
            if not -1 <= body < len(bodies):
                raise ValueError("SOURCE_BODY_MAPPING_UNAVAILABLE")
            identity.update(node_id=owners[body] if body >= 0 else None,
                            body_ref=body_ref(labels[body]) if body >= 0 else "world")
            key = ("backend_source_geometry", i)
            if kind == int(newton.GeoType.PLANE):
                # Native plane scale encodes extents, NOT a vertex affine.
                # Zero width/length denotes infinity; z is the zero sentinel.
                native_scale = np.asarray(scales[i], dtype=float)
                identity.update(native_shape_scale=plain(scales[i]),
                                native_plane_scale_semantics="width_length_zero_sentinel",
                                native_plane_normal_axis="local_z")
                if (native_scale.shape != (3,) or not np.isfinite(native_scale).all()
                        or (native_scale < 0).any() or native_scale[2] != 0):
                    raise ValueError("NATIVE_PLANE_EXTENT_INVALID")
                if native_scale[0] != 0 or native_scale[1] != 0:
                    raise ValueError("FINITE_NATIVE_PLANE_EXTENT_NOT_IMPLEMENTED")
            if kind in (8, 10):
                source = model.shape_source[i]
                if source is None:
                    raise ValueError("SOURCE_SHAPE_UNAVAILABLE")
                changed = capture._lock_static(key, identity, [kind], scales[i], source.vertices, source.indices)
            else:
                changed = capture._lock_static(key, identity, [kind], scales[i])
            if changed or key not in capture._entries:
                topology = None
                if kind == int(newton.GeoType.PLANE):
                    capture._publish_plane(key, identity, np.eye(4))
                elif kind in (8, 10):
                    source = model.shape_source[i]
                    if source is None:
                        raise ValueError("SOURCE_SHAPE_UNAVAILABLE")
                    vertices = np.asarray(source.vertices)
                    topology = {"triangle_indices": np.asarray(source.indices).reshape(-1)}
                elif kind == 7:
                    vertices = np.asarray(list(product((-1., 1.), repeat=3)))
                else:
                    raise ValueError("SOURCE_SHAPE_TYPE_NOT_IMPLEMENTED")
                if kind != int(newton.GeoType.PLANE):
                    affine = np.eye(4)
                    affine[:3, :3] = np.diag(scales[i])
                    capture._publish(key, identity, str(kind), vertices, affine, topology)
            shapes.append({**capture._transform(capture._entries[key],
                           _pose_matrix(bodies[body]) if body >= 0 else np.eye(4), _pose_matrix(local[i])),
                           "availability": "available"})
        except (ValueError, IndexError, AttributeError) as exc:
            from datafarm.kernel.measurement_geometry_codec import BinaryGeometryError
            if isinstance(exc, BinaryGeometryError):
                raise
            shapes.append(capture._unavailable("backend_source_geometry", identity, str(exc)))
    return {"availability": "available", "source": "Newton retained imported shape_source before MJWarp cooking",
            "coverage": "complete" if shapes and all(s["availability"] == "available" for s in shapes) else "partial",
            "shapes": shapes}


class NewtonMeasurementCapture:
    def __init__(self, nodes, *, store, max_samples=100000, verify_geometry_pose=False):
        from datafarm.kernel.measurement_geometry_codec import (
            BINARY_GEOMETRY_SCHEMA, binary_geometry_binding, current_binary_geometry_limits,
        )
        self._binary_policy_binding = binary_geometry_binding()
        self._binary_policy_limits = current_binary_geometry_limits()
        self.store = store
        self._entries = {}
        self._static_fingerprints = {}
        self._pending_fingerprints = {}
        self.publication_diagnostics = []
        self.geometry_catalog = {"schema": BINARY_GEOMETRY_SCHEMA, "entries": {}}
        self.nodes = list(nodes); self.rows = []; self.max_samples = max_samples
        if type(verify_geometry_pose) is not bool:
            raise ValueError('explicit boolean pose verification option required')
        self.verify_geometry_pose = verify_geometry_pose
        self.count = 1; self.reason = None
        self.source_geometry = None
        self._source_bindings = []
        self._source_readers = {}
        self.backend_identity = None

    def _assert_binary_policy(self):
        from datafarm.kernel.measurement_geometry_codec import require_binary_geometry_binding
        actual = require_binary_geometry_binding(self._binary_policy_binding)
        if actual != self._binary_policy_limits:
            raise ValueError("capture binary geometry policy changed during runtime")

    def _lock_static(self, key, identity, *arrays):
        """Detect static revisions with bounded binary hashing, not JSON.

        nditer bounds conversion even for strided arrays and preserves dtype/order.
        Older catalog entries remain immutable when the active revision changes.
        """
        import hashlib
        import json
        import numpy as np
        digest = hashlib.sha256(json.dumps(identity, sort_keys=True, allow_nan=False).encode())
        for value in arrays:
            array = np.asarray(value)
            if array.dtype.hasobject:
                raise ValueError("STATIC_GEOMETRY_OBJECT_DTYPE")
            digest.update(str((array.dtype.str, array.shape)).encode())
            with np.nditer(array, flags=["external_loop", "buffered", "zerosize_ok"],
                           op_flags=["readonly"], order="C", buffersize=65536) as iterator:
                for chunk in iterator:
                    digest.update(chunk.tobytes(order="C"))
        fingerprint = digest.hexdigest()
        previous = self._static_fingerprints.get(key)
        self._pending_fingerprints[key] = fingerprint
        return previous != fingerprint

    def _publication_preflight(self, key, identity, shape_type, vertices, affine, topology):
        """Hash exact NPY output to a bounded sink before creating any files.

        Charge retained catalog revisions, including entries with shared blobs,
        exactly as catalog validation does. Returning to an existing revision
        consumes no additional catalog/artifact budget.
        """
        import hashlib
        import numpy as np
        from datafarm.kernel.measurement_geometry_codec import (
            BINARY_GEOMETRY_MEDIA, _binary_affine, _binary_cap, _binary_entry,
            _binary_json_digest, _binary_structure, _binary_topology,
        )
        limits = self._binary_policy_limits
        arrays = {"vertices_local": np.asarray(vertices), **(topology or {})}
        descriptors = {}
        for name, array in arrays.items():
            if not isinstance(array, np.ndarray) or array.dtype.hasobject or array.dtype.kind not in ("f", "i", "u"):
                raise ValueError("numeric numpy arrays required")
            descriptors[name] = {"ref": {"kind": "measurement.geometry-array", "sha256": "0" * 64,
                "media_type": BINARY_GEOMETRY_MEDIA}, "dtype": array.dtype.str,
                "shape": list(array.shape), "nbytes": array.nbytes, "file_bytes": array.nbytes + 1}
        entry = {"geometry_source": key[0], "source_identity": identity, "shape_type": shape_type,
                 "local_transform": _binary_affine(affine).tolist(), "arrays": descriptors}
        digest = _binary_json_digest(entry)
        entry.update(geometry_id=digest, geometry_hash=digest)
        _binary_structure(entry, limits)
        _binary_entry(entry)
        _binary_cap(sum(a.nbytes for a in arrays.values()), limits["max_expanded_bytes"],
                    "expanded_bytes", "publish_preflight", entry)
        _binary_topology(arrays)

        class NpyDigestSink:
            def __init__(self):
                self.digest = hashlib.sha256()
                self.size = 0

            def write(self, chunk):
                self.digest.update(chunk)
                self.size += len(chunk)
                return len(chunk)

        for name, array in arrays.items():
            sink = NpyDigestSink()
            np.save(sink, array, allow_pickle=False)
            descriptors[name]["ref"]["sha256"] = sink.digest.hexdigest()
            descriptors[name]["file_bytes"] = sink.size
        digest = _binary_json_digest({k: v for k, v in entry.items()
                                      if k not in ("geometry_id", "geometry_hash")})
        entry.update(geometry_id=digest, geometry_hash=digest)
        entries = self.geometry_catalog["entries"]
        if digest not in entries:
            _binary_cap(len(entries) + 1, limits["max_catalog_entries"], "catalog_entries",
                        "aggregate_publication_preflight", entry)
            # The current catalog contains both mesh arrays and analytic planes.
            # Reuse schema validation: planes return no array descriptors, while
            # every retained mesh revision remains charged to the artifact cap.
            total = sum(d["file_bytes"] for e in entries.values()
                        for d in _binary_entry(e).values())
            total += sum(d["file_bytes"] for d in descriptors.values())
            _binary_cap(total, limits["max_artifact_bytes"], "artifact_bytes",
                        "aggregate_publication_preflight", entry)
            _binary_structure({"schema": self.geometry_catalog["schema"],
                               "entries": {**entries, digest: entry}}, limits)
        return entry

    def _publish(self, key, identity, shape_type, vertices, affine, topology=None):
        self._assert_binary_policy()
        from datafarm.kernel.measurement_geometry_codec import publish_binary_geometry, BinaryGeometryError
        try:
            candidate = self._publication_preflight(key, identity, shape_type, vertices, affine, topology)
            entry = self.geometry_catalog["entries"].get(candidate["geometry_id"])
            if entry is None:
                entry = publish_binary_geometry(self.store, geometry_source=key[0],
                    source_identity=identity, shape_type=shape_type, vertices_local=vertices,
                    local_transform=affine, topology=topology, limits=self._binary_policy_limits)
                if entry != candidate:
                    raise ValueError("geometry changed after publication preflight")
        except BinaryGeometryError as exc:
            self.publication_diagnostics.append(deepcopy(exc.diagnostics))
            raise
        self._entries[key] = entry
        self.geometry_catalog["entries"][entry["geometry_id"]] = entry
        if key in self._pending_fingerprints:
            self._static_fingerprints[key] = self._pending_fingerprints.pop(key)
        return entry

    def _publish_plane(self, key, identity, affine):
        """Analytic infinite plane, no invented finite collision vertices."""
        self._assert_binary_policy()
        from datafarm.kernel.measurement_geometry_codec import (
            publish_binary_geometry, _binary_cap, _binary_structure, BinaryGeometryError,
        )
        try:
            entry = publish_binary_geometry(self.store, geometry_source=key[0],
                source_identity=identity, shape_type="plane", local_transform=affine,
                analytic={"schema": "analytic-plane/1", "normal_local": [0., 0., 1.],
                          "offset_local_m": 0., "extent": "unbounded"}, limits=self._binary_policy_limits)
            entries = self.geometry_catalog["entries"]
            if entry["geometry_id"] not in entries:
                _binary_cap(len(entries) + 1, self._binary_policy_limits["max_catalog_entries"],
                    "catalog_entries", "aggregate_publication_preflight", entry)
                _binary_structure({"schema": self.geometry_catalog["schema"],
                    "entries": {**entries, entry["geometry_id"]: entry}}, self._binary_policy_limits)
        except BinaryGeometryError as exc:
            self.publication_diagnostics.append(deepcopy(exc.diagnostics))
            raise
        self._entries[key] = entry
        entries[entry["geometry_id"]] = entry
        if key in self._pending_fingerprints:
            self._static_fingerprints[key] = self._pending_fingerprints.pop(key)
        return entry

    @classmethod
    def _usd_world_static(cls, mesh, prim):
        """World-static only after checking full ancestor physics/time authority."""
        from pxr import UsdPhysics
        if cls._usd_time_sampled(mesh, prim):
            return False
        current = prim
        while current and current.IsValid():
            if (current.HasAPI(UsdPhysics.RigidBodyAPI) or
                    current.HasAPI(UsdPhysics.ArticulationRootAPI)):
                return False
            current = current.GetParent()
        return True

    @staticmethod
    def _transform(entry, body_pose, shape_transform):
        return {"geometry_id": entry["geometry_id"], "body_pose": body_pose.tolist(),
                "shape_transform": shape_transform.tolist(), "source_mapping": entry["source_identity"].copy()}

    @staticmethod
    def _unavailable(source, mapping, reason):
        return {"availability": "unavailable", "geometry_source": source,
                "source_mapping": mapping.copy(), "reason_code": reason}

    @staticmethod
    def _usd_time_sampled(mesh, prim):
        """Default-time USD reads cannot certify a solver-time animated surface."""
        from pxr import UsdGeom
        attributes = [mesh.GetPointsAttr(), mesh.GetFaceVertexCountsAttr(), mesh.GetFaceVertexIndicesAttr()]
        current = prim
        while current and current.IsValid():
            xform = UsdGeom.Xformable(current)
            if xform:
                attributes.extend(op.GetAttr() for op in xform.GetOrderedXformOps())
            current = current.GetParent()
        return any(attr.GetNumTimeSamples() > 0 for attr in attributes)

    @staticmethod
    def _usd_snapshot_array(attr):
        """Preserve a labelled static snapshot, not a purported current-time read."""
        import numpy as np
        value = attr.Get()
        time = None
        if value is None:
            times = attr.GetTimeSamples()
            if not times:
                raise ValueError("USD_STATIC_VALUE_UNAVAILABLE")
            time = times[0]
            value = attr.Get(time)
        return np.asarray(value), time

    def capture_source(self, graph):
        """Read composed USD mesh topology at reset; keep local points + transforms separate."""
        self._assert_binary_policy()
        from pxr import UsdGeom
        import isaaclab.sim as sim_utils
        stage = sim_utils.get_current_stage()
        import numpy as np
        from isaaclab_newton.physics import NewtonManager
        model = NewtonManager.get_model()
        import importlib, importlib.metadata
        from datafarm.kernel.io import sha256_file
        modules = ("isaaclab_newton.physics.newton_manager", "newton._src.solvers.mujoco.solver_mujoco", "mujoco_warp._src.forward")
        self.backend_identity = {"module_sha256": {n:sha256_file(importlib.import_module(n).__file__) for n in modules},
                                 "versions": {n:importlib.metadata.version(n) for n in ("newton", "mujoco-warp", "warp-lang")}}
        labels = list(model.body_label)
        owners = _body_owner(labels, self.nodes)
        cache = UsdGeom.XformCache()
        self._source_bindings = []
        self._entries.clear()
        self._static_fingerprints.clear()
        self._pending_fingerprints.clear()
        self._source_readers.clear()
        self.geometry_catalog["entries"].clear()
        meshes = []
        for prim in stage.Traverse():
            if prim.IsA(UsdGeom.Mesh):
                mesh = UsdGeom.Mesh(prim)
                locator = str(prim.GetPath())
                candidates = [i for i,label in enumerate(labels) if locator == label or locator.startswith(label + '/')]
                binding = max(candidates,key=lambda i:len(labels[i])) if candidates else None
                points, point_time = self._usd_snapshot_array(mesh.GetPointsAttr())
                counts, count_time = self._usd_snapshot_array(mesh.GetFaceVertexCountsAttr())
                indices, index_time = self._usd_snapshot_array(mesh.GetFaceVertexIndicesAttr())
                topology = {"face_vertex_counts": counts, "face_vertex_indices": indices}
                sampled = self._usd_time_sampled(mesh, prim)
                identity = {"prim_ref": body_ref(locator), "body_index": binding,
                            "snapshot_times": {"points": point_time, "counts": count_time, "indices": index_time},
                            "local_frame": "raw_usd_mesh" if binding is None or sampled else "solver_body_bound_mesh",
                            "usd_time_sampling": "unsupported" if sampled else "static"}
                world_static = binding is None and self._usd_world_static(mesh, prim)
                index = len(meshes)
                affine = np.eye(4)
                if world_static:
                    binding = -1
                    identity.update(body_index=-1, body_ref="world", local_frame="verified_world_static_mesh",
                                    world_static_basis="no_rigid_or_articulation_ancestor_no_time_samples")
                    affine = np.array(cache.GetLocalToWorldTransform(prim)).T
                    def reader(mesh=mesh, prim=prim):
                        if not self._usd_world_static(mesh, prim):
                            raise ValueError("SOURCE_WORLD_STATIC_AUTHORITY_CHANGED")
                        current = UsdGeom.XformCache()
                        return (np.asarray(mesh.GetPointsAttr().Get()),
                            np.array(current.GetLocalToWorldTransform(prim)).T,
                            {"face_vertex_counts": np.asarray(mesh.GetFaceVertexCountsAttr().Get()),
                             "face_vertex_indices": np.asarray(mesh.GetFaceVertexIndicesAttr().Get())})
                    self._source_readers[index] = reader
                if binding is not None and binding >= 0 and not sampled:
                    world_body = np.array(cache.GetLocalToWorldTransform(stage.GetPrimAtPath(labels[binding]))).T
                    world_mesh = np.array(cache.GetLocalToWorldTransform(prim)).T
                    identity.update(node_id=owners[binding], body_ref=body_ref(labels[binding]),
                                    geometry_role='collision_wrapper' if '/datafarm_collision/' in locator else 'source_mesh')
                    affine = np.linalg.inv(rigid_affine(world_body)) @ world_mesh
                    def reader(mesh=mesh, prim=prim, body_prim=stage.GetPrimAtPath(labels[binding])):
                        if self._usd_time_sampled(mesh, prim):
                            raise ValueError("USD_TIME_SAMPLED_GEOMETRY_UNSUPPORTED")
                        current = UsdGeom.XformCache()
                        body_matrix = np.array(current.GetLocalToWorldTransform(body_prim)).T
                        mesh_matrix = np.array(current.GetLocalToWorldTransform(prim)).T
                        return (np.asarray(mesh.GetPointsAttr().Get()),
                                np.linalg.inv(rigid_affine(body_matrix)) @ mesh_matrix,
                                {"face_vertex_counts": np.asarray(mesh.GetFaceVertexCountsAttr().Get()),
                                 "face_vertex_indices": np.asarray(mesh.GetFaceVertexIndicesAttr().Get())})
                    self._source_readers[index] = reader
                self._lock_static(("source_geometry", index), identity, points, affine, counts, indices)
                entry = self._publish(("source_geometry", index), identity, "usd_mesh", points, affine, topology)
                reason = ("USD_TIME_SAMPLED_GEOMETRY_UNSUPPORTED" if sampled else
                          "SOURCE_BODY_MAPPING_UNAVAILABLE" if binding is None else None)
                item = {"geometry_id": entry["geometry_id"], "availability": "unavailable" if reason else "available",
                        "static_geometry_availability": "available", "world_transform_availability": "unavailable" if reason else "body_mapped",
                        "body_affine_residual_retained": binding is not None and not sampled,
                        "imported_body_frame_equivalence": "unverified"}
                if world_static:
                    item.update(world_transform_availability="verified_world_static", body_affine_residual_retained=False)
                if reason:
                    item.update(geometry_source="source_geometry", source_mapping=identity.copy(), reason_code=reason)
                meshes.append(item)
                self._source_bindings.append(binding)
        self.source_geometry = {"availability": "available", "source": "composed USD mesh topology at reset",
                                "online_world_bounds": False, "meshes": meshes,
                                "assets": deepcopy(graph["assets"]),
                                "coverage": "partial",
                                "world_transform_availability": "body_mapped_meshes_only"}

    def source_world_geometry(self, model, output):
        """Record body affine only; never expand source vertices at a substep."""
        import numpy as np
        bodies = plain(output.body_q)
        shapes = []
        for i, (item, binding) in enumerate(zip(self.source_geometry["meshes"], self._source_bindings)):
            world_static = (binding == -1 and item.get("world_transform_availability") == "verified_world_static"
                            and ("source_geometry", i) in self._entries
                            and self._entries[("source_geometry", i)]["source_identity"].get("world_static_basis") is not None)
            if (item.get("availability") == "unavailable" or binding is None
                    or not (world_static or 0 <= binding < len(bodies))):
                entry = self._entries.get(("source_geometry", i))
                mapping = entry["source_identity"] if entry else {"mesh_index": i, "body_index": binding}
                diagnostic = self._unavailable("source_geometry", mapping,
                    item.get("reason_code", "SOURCE_BODY_MAPPING_UNAVAILABLE"))
                if entry:
                    diagnostic.update(geometry_id=entry["geometry_id"], static_geometry_availability="available",
                                      world_transform_availability="unavailable")
                shapes.append(diagnostic)
                continue
            key = ("source_geometry", i)
            entry = self._entries[key]
            if i in self._source_readers:
                try:
                    points, affine, topology = self._source_readers[i]()
                except ValueError as exc:
                    diagnostic = self._unavailable("source_geometry", entry["source_identity"], str(exc))
                    diagnostic.update(geometry_id=entry["geometry_id"], static_geometry_availability="available",
                                      world_transform_availability="unavailable")
                    shapes.append(diagnostic)
                    continue
                changed = self._lock_static(key, entry["source_identity"], points, affine,
                    topology["face_vertex_counts"], topology["face_vertex_indices"])
                if changed:
                    entry = self._publish(key, entry["source_identity"], "usd_mesh", points, affine, topology)
            shapes.append({**self._transform(entry, np.eye(4) if binding == -1 else _pose_matrix(bodies[binding]), np.eye(4)),
                           "availability": "available", "body_affine_residual_retained": True,
                           "imported_body_frame_equivalence": "unverified"})
        return {"availability": "available", "source": "USD topology reset binding + current solver body output",
                "coverage": "complete" if shapes and all(s["availability"] == "available" for s in shapes) else "partial",
                "shapes": shapes}

    def read(self, manager, output):
        self._assert_binary_policy()
        solver, model = manager._solver, manager.get_model()
        contacts = contacts_with_coverage(self.nodes)
        for row in contacts["rows"]:
            for key in ("body_a", "body_b"):
                row[key] = body_ref(row[key])
        labels = list(model.body_label)
        owners = _body_owner(labels, self.nodes)
        # Transform body-local COM by the *solver output* state, not a cached USD pose.
        import warp as wp
        com = plain(model.body_com); transforms = plain(output.body_q)
        centres = [list(wp.transform_point(wp.transform(wp.vec3(*p[:3]), wp.quat(*p[3:])), wp.vec3(*c))) for p, c in zip(transforms, com)]
        joint = {"source": "Newton solver output", "joint_labels": [body_ref(v) for v in model.joint_label],
                 "joint_type_codes": plain(model.joint_type),
                 "joint_type_semantics": {"0":"prismatic","1":"revolute","2":"ball","3":"fixed","4":"free","5":"distance","6":"d6","7":"rod"},
                 "q_start": plain(model.joint_q_start), "qd_start": plain(model.joint_qd_start),
                 "q": plain(output.joint_q), "dq": plain(output.joint_qd),
                 "limits_lower": plain(model.joint_limit_lower), "limits_upper": plain(model.joint_limit_upper),
                 "coordinate_semantics": "raw solver q/qd; q_start and qd_start differ for free joints"}
        geometry = cooked_geometry(solver, self.nodes, backend_model=model, output=output, capture=self)
        if self.verify_geometry_pose:
            try:
                geometry['independent_pose_comparison'] = verify_compiled_pose(solver, geometry)
            except Exception as exc:
                geometry['independent_pose_comparison'] = {'availability': 'unavailable',
                    'reason_code': 'COMPILED_POSE_VERIFICATION_UNAVAILABLE', 'error_type': type(exc).__name__}
                geometry['coverage'] = 'partial'
        return {"availability": "available", "contacts": contacts, "joints": joint,
                "body_com_world_m": [{"body": body_ref(label), "node_id": owner, "position_m": c}
                                     for label, owner, c in zip(labels, owners, centres)],
                "cooked_geometry": geometry, "source_geometry": self.source_world_geometry(model, output),
                "backend_source_geometry": backend_source_geometry(model, output, self.nodes, capture=self)}

    @contextmanager
    def control_cycle(self, step, dt):
        self._assert_binary_policy()
        from isaaclab_newton.physics import NewtonManager as manager
        from isaaclab.physics.physics_manager import PhysicsManager
        cfg = PhysicsManager._cfg
        self.count = manager._num_substeps
        # Python reads inside graph capture only run at graph construction, NOT replay.
        if cfg.use_cuda_graph or manager._graph_capture_pending or manager._decimation != 1:
            self.reason = "EAGER_SINGLE_DECIMATION_REQUIRED"
            yield
            return
        original = manager.__dict__["_step_solver"]
        call = manager._step_solver
        index = 0
        def measured(cls, state0, state1, control, contacts, subdt):
            nonlocal index
            call(state0, state1, control, contacts, subdt)
            if len(self.rows) >= self.max_samples:
                self.reason = "MEASUREMENT_SAMPLE_BUDGET"; return
            row = {"control_step": step, "substep_index": index,
                   "time_s": (step + (index + 1) / self.count) * dt, "sampling": "post_solver_step"}
            try:
                row.update(self.read(cls, state1))
            except Exception as exc:
                row.update(availability="unavailable", reason_code="BACKEND_READ_UNAVAILABLE",
                           error_type=type(exc).__name__)
                if getattr(exc, "diagnostics", None) is not None:
                    row["diagnostics"] = deepcopy(exc.diagnostics)
                self.reason = "BACKEND_READ_UNAVAILABLE"
            self.rows.append(row); index += 1
        manager._step_solver = classmethod(measured)
        try:
            yield
        finally:
            manager._step_solver = original
            if index != self.count:
                self.reason = self.reason or "SOLVER_SUBSTEP_COVERAGE_INCOMPLETE"

    def export(self, episode):
        self._assert_binary_policy()
        sources = ("cooked_geometry", "source_geometry", "backend_source_geometry")
        transforms, unavailable = [], []
        for row in self.rows:
            shapes = []
            for source in sources:
                channel = row.get(source)
                if channel is None:
                    unavailable.append({"control_step": row["control_step"], "substep_index": row["substep_index"],
                                        "time_s": row["time_s"], "geometry_source": source,
                                        "source_mapping": {}, "availability": "unavailable",
                                        "reason_code": row.get("reason_code", "GEOMETRY_SOURCE_NOT_CAPTURED")})
                    continue
                if channel.get("coverage") == "partial" or not channel.get("shapes"):
                    unavailable.append({"control_step": row["control_step"], "substep_index": row["substep_index"],
                                        "time_s": row["time_s"], "geometry_source": source,
                                        "source_mapping": {}, "availability": "unavailable",
                                        "reason_code": "GEOMETRY_SOURCE_PARTIAL_OR_EMPTY"})
                for shape in channel.get("shapes", []):
                    if shape.get("availability") != "available":
                        unavailable.append({"control_step": row["control_step"], "substep_index": row["substep_index"],
                                            "time_s": row["time_s"], **shape})
                    else:
                        shapes.append({k: shape[k] for k in ("geometry_id", "body_pose", "shape_transform", "source_mapping")})
            transforms.append({"control_step": row["control_step"], "substep_index": row["substep_index"],
                               "time_s": row["time_s"], "shapes": shapes})
        has_geometry = bool(self.geometry_catalog["entries"])
        complete = (has_geometry and self.reason is None and not unavailable
                    and len(self.rows) == len(episode["actions"]) * self.count)
        reason = self.reason or ("GEOMETRY_UNAVAILABLE" if unavailable or not has_geometry else
            "SOLVER_SUBSTEP_COVERAGE_INCOMPLETE" if not complete else None)
        from datafarm.kernel.measurement_geometry_codec import publish_binary_transform_stream
        stream = publish_binary_transform_stream(self.store, self.geometry_catalog, transforms,
            action_count=len(episode["actions"]), substeps=self.count,
            control_dt_s=episode["setup"]["control_dt_s"], limits=self._binary_policy_limits,
            coverage="complete" if complete else "partial", unavailable_reason=reason)
        # Preserve raw capture ownership and every non-transform observation.
        # Matrix occurrences are retained in the binary stream in exactly this
        # source/sample order, rather than duplicated in the JSON hard evidence.
        hard_rows = []
        record_index = 0
        for row in self.rows:
            hard = row.copy()
            for source in sources:
                if source not in row:
                    continue
                channel = row[source].copy()
                channel_shapes = []
                for shape in row[source].get("shapes", []):
                    compact = shape.copy()
                    if shape.get("availability") == "available":
                        compact.pop("body_pose")
                        compact.pop("shape_transform")
                        compact["transform_record_index"] = record_index
                        record_index += 1
                    channel_shapes.append(compact)
                channel["shapes"] = channel_shapes
                hard[source] = channel
            hard_rows.append(hard)
        return {**self._binary_policy_binding,
                "effective_binary_geometry_limits": self._binary_policy_limits.copy(),
                "units": {"length": "m", "angle": "rad", "time": "s"},
                "configured_substeps": self.count, "backend_identity": self.backend_identity,
                "hard_substeps": hard_rows, "geometry_catalog": self.geometry_catalog,
                "geometry_transforms": stream, "geometry_unavailable": unavailable,
                "publication_diagnostics": deepcopy(self.publication_diagnostics),
                "source_geometry": self.source_geometry or {"availability": "unavailable", "reason_code": "SOURCE_BOUNDARY_NOT_CAPTURED"},
                "coverage": "complete" if complete else "partial",
                "unavailable_reason": reason,
                "capture_config": {"mode": "eager_scoped_post_solver", "max_samples": self.max_samples,
                                   "verify_geometry_pose": self.verify_geometry_pose}}
