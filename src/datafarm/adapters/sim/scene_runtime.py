"""Resolve A artifacts and local bundles; reuse A construction and initialization."""
from __future__ import annotations
from copy import deepcopy
from pathlib import Path

from datafarm.adapters.sim import isaac_scene
from datafarm.ir import asset_record, scene_graph
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import sha256_file, read_json
from datafarm.kernel.schema import canonical_json_bytes


def _local(root, member):
    root = Path(root).resolve(strict=True)
    if not isinstance(member, str) or Path(member).is_absolute() or ".." in Path(member).parts:
        raise ValueError("bundle member must be relative")
    path = (root/member).resolve(strict=True)
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError("bundle member outside root")
    return path


def asset_roots(prepared):
    """`asset_roots` for `load_scene`: the SimReady fetch directory `prepare` recorded for each non-robot asset.

    The collision wrapper already references the source USD by this absolute path, so the cache cannot move
    independently of `prepared.json`; reading it from there keeps a single host-path index.
    """
    roots = {}
    for asset, spec in prepared["assets"].items():
        if spec["body"] != "robot":
            if "source_root" not in spec:
                raise ValueError(f"prepared.json lacks source_root for {asset}; rerun `scene_assemble.py prepare`")
            roots[asset] = spec["source_root"]
    return roots


def load_scene(store, scene_ref, prepared, *, asset_roots):
    if scene_ref.get("kind") != "ir.scene-graph":
        raise ValueError("expected A SceneGraph reference")
    for reference in (scene_ref,):
        from datafarm.kernel.schema import validate_ref
        validate_ref(reference, "scene_ref")
    graph = store.load(ArtifactRef.from_dict(scene_ref))
    scene_graph.validate(graph)
    if graph['backend'] != scene_graph.BACKEND:
        raise ValueError('Isaac runtime requires an Isaac SceneGraph')
    ids = [n["node_id"] for n in graph["nodes"]]
    prims = [isaac_scene.prim_name(n) for n in ids]
    keys = [n.replace(".", "__") for n in ids]
    if len(set(prims)) != len(ids) or len(set(keys)) != len(ids) or any(k in ("ground",) for k in keys):
        raise ValueError("A runtime node/prim mapping collision")
    bundle = store.load(ArtifactRef.from_dict(graph["asset_bundle"]))
    if bundle.get("schema") != "datafarm.asset-bundle/1" or canonical_json_bytes(bundle["files"]) != canonical_json_bytes(prepared["bundle_files"]):
        raise ValueError("prepared bundle differs from immutable A bundle")
    entries = graph["assets"]
    bundle_ids = {i["asset_id"] for i in bundle["files"]}
    if not bundle["files"] or bundle_ids != {e["asset_id"] for e in entries}:
        raise ValueError("bundle coverage incomplete")
    runtime_profile = store.load(ArtifactRef.from_dict(graph["runtime_profile"]))
    store.load(ArtifactRef.from_dict(graph["physics_parameter_ledger"]))
    if set(prepared["assets"]) != {e["asset_id"] for e in entries}:
        raise ValueError("prepared assets differ from scene")
    records, specs, wrappers = {}, {}, {}
    descriptor = None
    for entry in entries:
        asset = entry["asset_id"]
        record = store.load(ArtifactRef.from_dict(entry["record"]))
        asset_record.validate(record)
        spec = prepared["assets"][asset]
        if record["asset_id"] != asset or spec["record"] != entry["record"]:
            raise ValueError("asset source mismatch")
        if spec["body"] not in ("robot", "kinematic", "rigid", "articulation"):
            raise ValueError("unsupported asset body")
        if (record["role"] == "robot") != (spec["body"] == "robot"):
            raise ValueError("robot body/record mismatch")
        records[asset], specs[asset] = record, {"body": spec["body"]}
        if "wrapper" in spec:  # 机器人只在关掉夹具五金碰撞时才有包装层
            wrappers[asset] = str(Path(spec["wrapper"]).resolve(strict=True))
        for item in [i for i in bundle["files"] if i["asset_id"] == asset]:
            if item["role"] == "wrapper":
                path = Path(wrappers[asset])
            elif item["role"] in ("robot_layer", "simready"):
                root = spec["package"] if item["role"] == "robot_layer" else asset_roots[asset]
                path = _local(root, item["member"])
            else:
                raise ValueError("unsupported bundle member role")
            if sha256_file(path) != item["sha256"]:
                raise ValueError("asset bundle bytes changed")
        if spec["body"] == "robot":
            delivery = read_json(Path(spec["package"])/"delivery_manifest.json")["assets"][spec["package_asset"]]
            for file in record["files"]:
                if file["format"] not in ("urdf", "usd"):
                    raise ValueError("unsupported robot source file")
                local = _local(spec["package"], delivery[file["format"]])
                if sha256_file(local) != file["artifact"]["sha256"]:
                    raise ValueError("robot source bytes changed")
                if file["format"] == "urdf":
                    from datafarm.simulation.robot_binding import discover_urdf
                    if descriptor is not None:
                        raise ValueError("exactly one source robot URDF descriptor required")
                    descriptor = discover_urdf(local.read_bytes())
                    if descriptor["source_sha256"] != file["artifact"]["sha256"]:
                        raise ValueError("robot source bytes changed while loading descriptor")
            collision = record.get("collision", {})
            if "artifact" in collision:
                matches = [i for i in bundle["files"] if i["asset_id"] == asset and i["role"] == "wrapper"]
                if len(matches) != 1 or sha256_file(Path(wrappers[asset])) != matches[0]["sha256"]:
                    raise ValueError("unbound robot collision wrapper")
                report = store.load(ArtifactRef.from_dict(collision["artifact"]))
                if report.get("wrapper_sha256") != matches[0]["sha256"]:
                    raise ValueError("robot collision wrapper not bound to AssetRecord")
        if spec["body"] != "robot":
            wrapper = Path(wrappers[asset])
            matches = [i for i in bundle["files"] if i["asset_id"] == asset and i["role"] == "wrapper"]
            if len(matches) != 1 or sha256_file(wrapper) != matches[0]["sha256"]:
                raise ValueError("unbound collision wrapper")
            collision = record.get("collision", {}).get("artifact")
            if collision is not None:
                report = store.load(ArtifactRef.from_dict(collision))
                if report.get("wrapper_sha256") != matches[0]["sha256"]:
                    raise ValueError("collision wrapper not bound to AssetRecord")
    return {"graph": graph, "records": records, "specs": specs, "wrappers": wrappers,
            "scene_ref": deepcopy(scene_ref), "asset_refs": [deepcopy(e["record"]) for e in entries],
            "runtime_profile": runtime_profile, "descriptor": descriptor}


def _solver_substeps(runtime_profile):
    solver = runtime_profile.get("solver", {})
    if not isinstance(solver, dict):
        raise ValueError("runtime solver must be an object")
    if "num_substeps" not in solver:
        return None
    count = solver["num_substeps"]
    if type(count) is not int or count <= 0:
        raise ValueError("solver.num_substeps must be a positive integer")
    return count


def configure_solver_substeps(sim_cfg, runtime_profile):
    """Apply a qualified scene's solver substeps before constructing its simulation."""
    count = _solver_substeps(runtime_profile)
    if count is not None:
        sim_cfg.physics.num_substeps = count


def verify_solver_substeps(simulation, runtime_profile):
    count = _solver_substeps(runtime_profile)
    if count is None:
        return
    manager = getattr(simulation, "physics_manager", None)
    actual = getattr(manager, "_num_substeps", None)
    if actual != count:
        raise ValueError(f"active Newton solver substeps differ from runtime profile: expected {count}, got {actual}")


def scene_config(resolved, robot_cfg, *, drawer_damping):
    graph = resolved["graph"]
    robots = [n for n in graph["nodes"] if n["semantic_tag"] == "robot"]
    if len(robots) != 1:
        raise ValueError("exactly one source-bound robot required")
    return isaac_scene.build_scene_cfg(nodes=[n for n in graph["nodes"] if n not in robots],
        assets=resolved["specs"], wrappers=resolved["wrappers"], robot_cfg=robot_cfg,
        robot_node=robots[0], drawer_damping=drawer_damping)


def initialize(simulation, scene, resolved, *, reset, settle_steps):
    if not callable(reset) or type(settle_steps) is not int or settle_steps < 0:
        raise ValueError("explicit owned reset and settle count required")
    reset()
    verify_solver_substeps(simulation, resolved.get("runtime_profile", {}))
    nodes = [n for n in resolved["graph"]["nodes"] if n["semantic_tag"] != "robot"]
    isaac_scene.apply_initial_state(simulation, scene, nodes=nodes, assets=resolved["specs"])
    for robot in (n for n in resolved["graph"]["nodes"] if n["semantic_tag"] == "robot"):
        isaac_scene.apply_robot_joint_state(simulation, scene, robot,
                                            descriptor=resolved.get("descriptor"))
    for _ in range(settle_steps):
        scene.write_data_to_sim()
        simulation.step(render=False)
        scene.update(simulation.get_physics_dt())
    return {"reset": "host_owned", "settle_steps": settle_steps, "state_restore": "unverified"}
