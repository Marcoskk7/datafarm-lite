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


def cooked_geometry(solver, nodes, *, backend_model=None, output=None):
    """Actual MJWarp collision geometry, not visual mesh or asset bbox proxy."""
    import numpy as np
    model, data = solver.mj_model, solver.mjw_data
    positions, rotations = plain(data.geom_xpos)[0], plain(data.geom_xmat)[0]
    recomposed = backend_model is not None and output is not None
    if recomposed:
        # Recompose compiled geom-local transforms with the actual post-step
        # Newton body output. Do not reuse stale geom_xpos from collision forward.
        import warp as wp
        mapping = plain(solver.mjc_geom_to_newton_shape)[0]
        owners = plain(backend_model.shape_body)
        bodies = plain(output.body_q)
        local_positions = plain(solver.mjw_model.geom_pos)[0]
        local_quats = plain(solver.mjw_model.geom_quat)[0]  # MuJoCo wxyz
        positions, rotations = [], []
        for i in range(model.ngeom):
            body = mapped_body(mapping, owners, i, len(bodies))
            q = local_quats[i]
            local = wp.transform(wp.vec3(*local_positions[i]), wp.quat(q[1],q[2],q[3],q[0]))
            if body >= 0:
                b = bodies[body]
                local = wp.transform_multiply(wp.transform(wp.vec3(*b[:3]),wp.quat(*b[3:])),local)
            positions.append(list(wp.transform_get_translation(local)))
            rotation = wp.quat_to_matrix(wp.transform_get_rotation(local))
            rotations.append([float(rotation[r,c]) for r in range(3) for c in range(3)])
    shapes = []
    for i in range(model.ngeom):
        kind = int(model.geom_type[i]); size = model.geom_size[i].tolist()
        vertices = None
        if kind == 6:  # MuJoCo box half-extents
            vertices = list(product(*[(-v, v) for v in size]))
        elif kind == 7:  # compiled mesh vertices (convex collision support vertices)
            mesh = int(model.geom_dataid[i]); start = int(model.mesh_vertadr[mesh]); count = int(model.mesh_vertnum[mesh])
            vertices = model.mesh_vert[start:start + count].tolist()
        entry = {"geom_index": i, "geom_type": kind, "size_m": size,
                 "body_id": int(model.geom_bodyid[i]), "position_m": positions[i],
                 "rotation_matrix": rotations[i], "boundary_kind": "compiled_collision_vertices",
                 "pose_sampling": "solver_output_body_x_compiled_geom_local" if recomposed else "solver_collision_buffer",
                 "pose_recomposed_from_solver_output": recomposed,
                 "post_integration_pose_verified": False}
        if vertices:
            rotation = np.asarray(rotations[i]).reshape(3, 3)
            world = np.asarray(vertices) @ rotation.T + positions[i]
            entry.update(vertices_world_m=world.tolist(), bbox_min_m=world.min(axis=0).tolist(),
                         bbox_max_m=world.max(axis=0).tolist(), availability="available")
        else:
            entry.update(availability="unavailable", reason_code="GEOMETRY_TYPE_NOT_IMPLEMENTED")
        shapes.append(entry)
    return {"availability": "available", "source": "MJWarp compiled geometry + solver output body pose" if recomposed else "MJWarp compiled model + geom_xpos/geom_xmat",
            "coverage": "complete" if all(s["availability"] == "available" for s in shapes) else "partial",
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
    for shape in geometry['shapes']:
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
            'rows': rows, 'tolerance_applied': False,
            'max_position_residual_m': max((r['position_residual_m'] for r in rows), default=None),
            'max_rotation_matrix_residual': max((r['rotation_matrix_residual'] for r in rows), default=None)}

def backend_source_geometry(model, output, nodes):
    """Newton's retained pre-MJWarp source shapes, distinct from compiled hulls.

    This is the imported simulation source, not an assertion that original
    authoring visual geometry survived import without changes.
    """
    import numpy as np
    from datafarm.render.plan import pose_matrix
    labels = list(model.body_label)
    owners = _body_owner(labels, nodes)
    bodies = plain(output.body_q)
    local = plain(model.shape_transform)
    scales, types, body_ids = plain(model.shape_scale), plain(model.shape_type), plain(model.shape_body)
    shapes = []
    for i, kind in enumerate(types):
        body = body_ids[i]
        entry = {'shape_index': i, 'shape_type': kind,
                 'shape_ref': body_ref(model.shape_label[i]),
                 'node_id': owners[body] if body >= 0 else None,
                 'body_ref': body_ref(labels[body]) if body >= 0 else 'world'}
        points = None
        if kind in (8, 10):
            source = model.shape_source[i]
            if source is not None:
                points = np.asarray(source.vertices) * scales[i]
                entry['triangle_indices'] = np.asarray(source.indices).tolist()
        elif kind == 7:
            points = np.asarray(list(product(*[(-v, v) for v in scales[i]])))
        if points is None or len(points) == 0:
            entry.update(availability='unavailable',reason_code='SOURCE_SHAPE_TYPE_NOT_IMPLEMENTED')
        else:
            t = local[i]
            transform = pose_matrix({'position_m':t[:3],'quaternion_xyzw':t[3:]})
            if body >= 0:
                b = bodies[body]
                transform = pose_matrix({'position_m':b[:3],'quaternion_xyzw':b[3:]}) @ transform
            world = (np.c_[points,np.ones(len(points))] @ transform.T)[:,:3]
            entry.update(availability='available',vertices_world_m=world.tolist(),
                         bbox_min_m=world.min(axis=0).tolist(),bbox_max_m=world.max(axis=0).tolist())
        shapes.append(entry)
    node_coverage = {n: ('complete' if any(s['node_id']==n for s in shapes) and
                                  all(s['availability']=='available' for s in shapes if s['node_id']==n)
                                  else 'partial' if any(s['node_id']==n and s['availability']=='available' for s in shapes)
                                  else 'unavailable') for n in nodes}
    return {'availability':'available','source':'Newton retained imported shape_source before MJWarp cooking',
            'coverage':'complete' if shapes and all(s['availability']=='available' for s in shapes) else 'partial',
            'node_coverage':node_coverage,'shapes':shapes}


class NewtonMeasurementCapture:
    def __init__(self, nodes, *, max_samples=100000, verify_geometry_pose=False):
        self.nodes = list(nodes); self.rows = []; self.max_samples = max_samples
        if type(verify_geometry_pose) is not bool:
            raise ValueError('explicit boolean pose verification option required')
        self.verify_geometry_pose = verify_geometry_pose
        self.count = 1; self.reason = None
        self.source_geometry = None
        self._source_bindings = []
        self.backend_identity = None

    def capture_source(self, graph):
        """Read composed USD mesh topology at reset; keep local points + transforms separate."""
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
        meshes = []
        for prim in stage.Traverse():
            if prim.IsA(UsdGeom.Mesh):
                mesh = UsdGeom.Mesh(prim)
                locator = str(prim.GetPath())
                candidates = [i for i,label in enumerate(labels) if locator == label or locator.startswith(label + '/')]
                binding = max(candidates,key=lambda i:len(labels[i])) if candidates else None
                item = {"prim_ref": body_ref(str(prim.GetPath())),
                               "points_local_m": [list(p) for p in mesh.GetPointsAttr().Get()],
                               "face_vertex_counts": list(mesh.GetFaceVertexCountsAttr().Get()),
                               "face_vertex_indices": list(mesh.GetFaceVertexIndicesAttr().Get())}
                if binding is not None:
                    world_body = np.array(cache.GetLocalToWorldTransform(stage.GetPrimAtPath(labels[binding]))).T
                    world_mesh = np.array(cache.GetLocalToWorldTransform(prim)).T
                    item.update(node_id=owners[binding], body_ref=body_ref(labels[binding]),
                                geometry_role='collision_wrapper' if '/datafarm_collision/' in locator else 'source_mesh',
                                mesh_to_body_matrix=(np.linalg.inv(rigid_affine(world_body)) @ world_mesh).tolist(),
                                body_affine_residual_retained=True,
                                imported_body_frame_equivalence='unverified')
                else:
                    item.update(availability='unavailable',reason_code='SOURCE_BODY_MAPPING_UNAVAILABLE')
                meshes.append(item)
                self._source_bindings.append(binding)
        self.source_geometry = {"availability": "available", "source": "composed USD mesh topology at reset",
                                "online_world_bounds": True, "meshes": meshes,
                                "assets": deepcopy(graph["assets"]),
                                "coverage": "partial",
                                "world_transform_availability": "body_mapped_meshes_only"}

    def source_world_geometry(self, model, output):
        import numpy as np
        from datafarm.render.plan import pose_matrix
        bodies = plain(output.body_q)
        shapes = []
        for item,binding in zip(self.source_geometry['meshes'],self._source_bindings):
            shape = {k:deepcopy(v) for k,v in item.items() if k not in ('points_local_m','mesh_to_body_matrix')}
            if binding is None:
                shapes.append(shape);continue
            pose = bodies[binding]
            world_body = pose_matrix({'position_m':pose[:3],'quaternion_xyzw':pose[3:]})
            transform = world_body @ np.asarray(item['mesh_to_body_matrix'])
            points = np.asarray(item['points_local_m'])
            world = np.c_[points,np.ones(len(points))] @ transform.T
            shape.update(availability='available',vertices_world_m=world[:,:3].tolist(),
                         bbox_min_m=world[:,:3].min(axis=0).tolist(),bbox_max_m=world[:,:3].max(axis=0).tolist())
            shapes.append(shape)
        return {'availability':'available','source':'USD topology reset binding + current solver body output',
                'coverage':'complete' if shapes and all(s.get('availability')=='available' for s in shapes) else 'partial',
                'shapes':shapes}

    def read(self, manager, output):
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
        geometry = cooked_geometry(solver, self.nodes, backend_model=model, output=output)
        if self.verify_geometry_pose:
            geometry['independent_pose_comparison'] = verify_compiled_pose(solver, geometry)
        mapping = plain(solver.mjc_geom_to_newton_shape)[0]
        bodies = plain(model.shape_body)
        for shape in geometry["shapes"]:
            body = mapped_body(mapping, bodies, shape["geom_index"], len(labels))
            shape["node_id"] = owners[body] if body >= 0 else None
            shape["body_label"] = body_ref(labels[body]) if body >= 0 else "world"
        return {"availability": "available", "contacts": contacts, "joints": joint,
                "body_com_world_m": [{"body": body_ref(label), "node_id": owner, "position_m": c}
                                     for label, owner, c in zip(labels, owners, centres)],
                "cooked_geometry": geometry, "source_geometry": self.source_world_geometry(model, output),
                "backend_source_geometry": backend_source_geometry(model, output, self.nodes)}

    @contextmanager
    def control_cycle(self, step, dt):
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
        return {"units": {"length": "m", "angle": "rad", "time": "s"},
                "configured_substeps": self.count, "backend_identity": _detached_json_clone(self.backend_identity), "hard_substeps": _detached_json_clone(self.rows),
                "geometry_samples": [{"control_step": r["control_step"], "substep_index": r["substep_index"],
                                      "time_s": r["time_s"], "hard_substep_row": i}
                                     for i,r in enumerate(self.rows)],
                "geometry_sample_semantics": "index into immutable hard_substeps; no duplicated geometry payload",
                "source_geometry": _detached_json_clone(self.source_geometry) or {"availability": "unavailable", "reason_code": "SOURCE_BOUNDARY_NOT_CAPTURED"},
                "coverage": "complete" if self.reason is None and len(self.rows) == len(episode["actions"]) * self.count else "partial",
                "unavailable_reason": self.reason or ("SOLVER_SUBSTEP_COVERAGE_INCOMPLETE" if len(self.rows) != len(episode["actions"]) * self.count else None), "capture_config": {"mode": "eager_scoped_post_solver", "max_samples": self.max_samples, "verify_geometry_pose": self.verify_geometry_pose}}
