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


def cooked_geometry(solver, nodes):
    """Actual MJWarp collision geometry, not visual mesh or asset bbox proxy."""
    import numpy as np
    model, data = solver.mj_model, solver.mjw_data
    positions, rotations = plain(data.geom_xpos)[0], plain(data.geom_xmat)[0]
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
                 "pose_sampling": "solver_collision_buffer", "post_integration_pose_verified": False}
        if vertices:
            rotation = np.asarray(rotations[i]).reshape(3, 3)
            world = np.asarray(vertices) @ rotation.T + positions[i]
            entry.update(vertices_world_m=world.tolist(), bbox_min_m=world.min(axis=0).tolist(),
                         bbox_max_m=world.max(axis=0).tolist(), availability="available")
        else:
            entry.update(availability="unavailable", reason_code="GEOMETRY_TYPE_NOT_IMPLEMENTED")
        shapes.append(entry)
    return {"availability": "available", "source": "MJWarp compiled model + geom_xpos/geom_xmat",
            "coverage": "complete" if all(s["availability"] == "available" for s in shapes) else "partial",
            "shapes": shapes}


class NewtonMeasurementCapture:
    def __init__(self, nodes, *, max_samples=100000):
        self.nodes = list(nodes); self.rows = []; self.max_samples = max_samples
        self.count = 1; self.reason = None
        self.source_geometry = None

    def capture_source(self, graph):
        """Read composed USD mesh topology at reset; keep local points + transforms separate."""
        from pxr import UsdGeom
        import isaaclab.sim as sim_utils
        stage = sim_utils.get_current_stage()
        meshes = []
        for prim in stage.Traverse():
            if prim.IsA(UsdGeom.Mesh):
                mesh = UsdGeom.Mesh(prim)
                meshes.append({"prim_ref": body_ref(str(prim.GetPath())),
                               "points_local_m": [list(p) for p in mesh.GetPointsAttr().Get()],
                               "face_vertex_counts": list(mesh.GetFaceVertexCountsAttr().Get()),
                               "face_vertex_indices": list(mesh.GetFaceVertexIndicesAttr().Get())})
        self.source_geometry = {"availability": "available", "source": "composed USD mesh topology at reset",
                                "online_world_bounds": False, "meshes": meshes,
                                "assets": deepcopy(graph["assets"]),
                                "coverage": "mesh_topology_only",
                                "world_transform_availability": "unavailable"}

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
                 "q_start": plain(model.joint_q_start), "qd_start": plain(model.joint_qd_start),
                 "q": plain(output.joint_q), "dq": plain(output.joint_qd),
                 "limits_lower": plain(model.joint_limit_lower), "limits_upper": plain(model.joint_limit_upper),
                 "coordinate_semantics": "raw solver q/qd; q_start and qd_start differ for free joints"}
        geometry = cooked_geometry(solver, self.nodes)
        mapping = plain(solver.mjc_geom_to_newton_shape)[0]
        bodies = plain(model.shape_body)
        for shape in geometry["shapes"]:
            body = bodies[mapping[shape["geom_index"]]]
            shape["node_id"] = owners[body] if body >= 0 else None
            shape["body_label"] = body_ref(labels[body]) if body >= 0 else "world"
        return {"availability": "available", "contacts": contacts, "joints": joint,
                "body_com_world_m": [{"body": body_ref(label), "node_id": owner, "position_m": c}
                                     for label, owner, c in zip(labels, owners, centres)],
                "cooked_geometry": geometry}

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
                "configured_substeps": self.count, "hard_substeps": deepcopy(self.rows),
                "geometry_samples": [{"control_step": r["control_step"], "substep_index": r["substep_index"],
                                      "time_s": r["time_s"], "cooked_geometry": r.get("cooked_geometry")}
                                     for r in self.rows],
                "source_geometry": self.source_geometry or {"availability": "unavailable", "reason_code": "SOURCE_BOUNDARY_NOT_CAPTURED"},
                "coverage": "complete" if self.reason is None and len(self.rows) == len(episode["actions"]) * self.count else "partial",
                "unavailable_reason": self.reason or ("SOLVER_SUBSTEP_COVERAGE_INCOMPLETE" if len(self.rows) != len(episode["actions"]) * self.count else None), "capture_config": {"mode": "eager_scoped_post_solver", "max_samples": self.max_samples}}
