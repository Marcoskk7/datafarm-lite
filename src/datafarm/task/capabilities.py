"""Derive a `datafarm.task-capabilities/1` record from one accepted SceneGraph.

The derivation is strict: observations come from the robot node, its
AssetRecord and the other scene nodes. A field that cannot be derived fails
the build. Robot-specific motion limits and control budgets are explicit
inputs; a task may override an observation only with a stated basis.
"""
from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from datafarm.ir import asset_record, scene_graph
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import is_finite_number
from datafarm.kernel.store import ArtifactStore
from datafarm.task.planning import validate_capabilities

MOTION_KEYS = {"max_control_steps", "linear_speed_m_s", "angular_speed_rad_s",
               "position_tolerance_m", "orientation_tolerance_rad"}
GRIPPER_KEYS = {"gripper_speed_m_s", "gripper_tolerance_m"}
BUDGET_KEYS = {"max_actions", "max_steps", "max_wall_s"}
OBSERVATION_KEYS = {"id", "availability", "unit", "frame_id"}
OVERRIDE_KEYS = OBSERVATION_KEYS | {"reason", "basis"}
PROGRAM_CONTRACT = {
    "entry_point": "TaskExpert.run",
    "return": "None; the host records every primitive and measured state",
    "allowed_imports": ["math"],
    "action_semantics": "Each primitive runs synchronously to completion or failure on the host-owned "
                        "physics clock; requested targets are not achieved states.",
    "observation_mode": "privileged_state",
}


def _positive(value: Any, label: str, *, integer: bool = False) -> None:
    if integer and (type(value) is not int or value <= 0):
        raise ValueError(f"{label} must be a positive integer")
    if not integer and (not is_finite_number(value) or value <= 0):
        raise ValueError(f"{label} must be a positive finite number")


def _motion(value: Mapping[str, Any], *, gripper: bool) -> dict[str, Any]:
    allowed = MOTION_KEYS | (GRIPPER_KEYS if gripper else set())
    if not isinstance(value, Mapping) or set(value) != allowed:
        raise ValueError(f"motion needs exactly {sorted(allowed)}")
    _positive(value["max_control_steps"], "motion.max_control_steps", integer=True)
    for key in MOTION_KEYS - {"max_control_steps"}:
        _positive(value[key], f"motion.{key}")
    if gripper:
        for key in GRIPPER_KEYS:
            _positive(value[key], f"motion.{key}")
    return deepcopy(dict(value))


def _budgets(value: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping) or set(value) != BUDGET_KEYS:
        raise ValueError(f"control budgets need exactly {sorted(BUDGET_KEYS)}")
    _positive(value["max_actions"], "control_budgets.max_actions", integer=True)
    _positive(value["max_steps"], "control_budgets.max_steps", integer=True)
    _positive(value["max_wall_s"], "control_budgets.max_wall_s")
    return deepcopy(dict(value))


def _gripper(record: Mapping[str, Any], controlled: list[str], requested: str | None) -> tuple[str, float] | None:
    by_name = {joint["name"]: joint for joint in record["joints"]}
    if requested is not None:
        joint = by_name.get(requested)
        if joint is None or joint["type"] != "prismatic" or requested not in controlled:
            raise ValueError(f"gripper_joint {requested!r} is not a controlled prismatic robot joint")
        return requested, float(joint["limits"]["upper"])
    candidates = [name for name in controlled if by_name.get(name, {}).get("type") == "prismatic"]
    if not candidates:
        return None
    if len(candidates) != 1:
        raise ValueError(f"cannot choose one gripper joint from {candidates}; set gripper_joint explicitly")
    name = candidates[0]
    return name, float(by_name[name]["limits"]["upper"])


def _observations(graph: Mapping[str, Any], record: Mapping[str, Any], *,
                  gripper: tuple[str, float] | None) -> list[dict[str, Any]]:
    robot = graph["robot"]
    robot_node = next(node for node in graph["nodes"] if node["semantic_tag"] == "robot")
    controlled = list(robot["controlled_joints"])
    gripper_name = gripper[0] if gripper else None
    arm_joints = [name for name in controlled if name != gripper_name]
    by_name = {joint["name"]: joint for joint in record["joints"]}
    observations = [
        {"id": "state.robot.tcp", "availability": "available", "unit": "m", "frame_id": "world"},
    ]
    if gripper:
        observations.append({"id": "state.robot.gripper", "availability": "available", "unit": "m",
                             "frame_id": "world"})
    if all(by_name[name]["type"] == "revolute" for name in arm_joints):
        observations.append({"id": "state.robot.joints", "availability": "available", "unit": "rad",
                             "frame_id": robot_node["node_id"]})
    else:
        # 混合关节类型（如直线导轨）没有统一单位，逐关节给出观测。
        observations += [{"id": f"state.robot.joints.{name}", "availability": "available",
                          "unit": "m" if by_name[name]["type"] == "prismatic" else "rad",
                          "frame_id": robot_node["node_id"]} for name in arm_joints]
    observations += [
        {"id": "state.contacts", "availability": "available", "unit": "m", "frame_id": "world"},
        {"id": "state.contacts.force", "availability": "unavailable", "unit": "N", "frame_id": "world",
         "reason": "Newton contact query returns signed distance and bodies only; forces and normals are unavailable."},
    ]
    for node in graph["nodes"]:
        if node["semantic_tag"] == "robot":
            continue
        node_id = node["node_id"]
        observations.append({"id": f"state.entities.{node_id}.pose", "availability": "available",
                             "unit": "m", "frame_id": "world"})
    return observations


def _entity_observations(store: ArtifactStore, graph: Mapping[str, Any]) -> list[dict[str, Any]]:
    assets = {item["asset_id"]: item for item in graph["assets"]}
    observations = []
    for node in graph["nodes"]:
        if node["semantic_tag"] == "robot":
            continue
        node_id = node["node_id"]
        record = store.load(ArtifactRef.from_dict(assets[node["asset_id"]]["record"]))
        joints = [joint for joint in record["joints"] if joint["type"] != "fixed"]
        if joints:
            types = {joint["type"] for joint in joints}
            if types == {"prismatic"}:
                observations.append({"id": f"state.entities.{node_id}.joints", "availability": "available",
                                     "unit": "m", "frame_id": node_id})
            elif types == {"revolute"}:
                observations.append({"id": f"state.entities.{node_id}.joints", "availability": "available",
                                     "unit": "rad", "frame_id": node_id})
            else:
                for joint in joints:
                    unit = "m" if joint["type"] == "prismatic" else "rad"
                    observations.append({"id": f"state.entities.{node_id}.joints.{joint['name']}",
                                         "availability": "available", "unit": unit, "frame_id": node_id})
        if record["frames"].get("link_frame_ids"):
            observations.append({"id": f"state.entities.{node_id}.links", "availability": "available",
                                 "unit": "m", "frame_id": "world"})
    return observations


def _api(graph: Mapping[str, Any], motion: Mapping[str, Any], gripper: tuple[str, float] | None) -> dict[str, str]:
    tcp_frame = graph["robot"]["tcp"]["frame_id"]
    api = {
        "robot.observe": "Measured one Episode IR state_trace entry: world-frame node poses, typed joint q/dq, "
                         "robot joint q/dq, TCP pose and gripper width when declared, and contact rows. "
                         "Does not advance physics.",
        "robot.move_tcp": (
            "Bounded Newton differential-IK tracking of the " + tcp_frame + " TCP, not collision-checked. "
            "request = {schema_version: 'tcp-motion-request/1', target_pose: {frame_id: 'world' | a scene node id | '"
            + tcp_frame + "', position_m, quaternion_xyzw}, mode: 'pose' | 'position', max_control_steps <= "
            + str(motion["max_control_steps"]) + ", settle_steps >= 5, linear_speed_m_s <= "
            + str(motion["linear_speed_m_s"]) + ", angular_speed_rad_s <= " + str(motion["angular_speed_rad_s"])
            + ", position_tolerance_m <= " + str(motion["position_tolerance_m"])
            + ", orientation_tolerance_rad <= " + str(motion["orientation_tolerance_rad"])
            + "}. Returns tcp-motion-result/1; a non-completed result is recorded, not hidden."),
    }
    if gripper:
        api["robot.move_gripper"] = (
            "Two-finger gripper opening in metres, 0.." + f"{gripper[1]:g}" + ". request = "
            "{schema_version: 'gripper-motion-request/1', width_m, speed_m_s <= "
            + str(motion["gripper_speed_m_s"]) + ", tolerance_m <= " + str(motion["gripper_tolerance_m"])
            + ", settle_steps >= 5, max_control_steps <= " + str(motion["max_control_steps"])
            + "}. Completes when the measured width stays within tolerance; a blocked finger is reported as blocked.")
    return api


def build_capabilities(store: ArtifactStore, scene_ref: Mapping[str, Any], *,
                       motion: Mapping[str, Any], budgets: Mapping[str, Any],
                       gripper_joint: str | None = None,
                       overrides: Mapping[str, Mapping[str, Any]] | None = None,
                       extra_observations: list[Mapping[str, Any]] | None = None) -> dict[str, Any]:
    graph = store.load(ArtifactRef.from_dict(scene_ref))
    scene_graph.validate(graph)
    robot_node = next((node for node in graph["nodes"] if node["semantic_tag"] == "robot"), None)
    if robot_node is None:
        raise ValueError("SceneGraph has no robot node")
    record_ref = next((item["record"] for item in graph["assets"]
                       if item["asset_id"] == robot_node["asset_id"]), None)
    if record_ref is None:
        raise ValueError("robot node has no AssetRecord reference")
    record = store.load(ArtifactRef.from_dict(record_ref))
    asset_record.validate(record)
    declared_gripper = graph["robot"].get("gripper")
    if not declared_gripper:
        if gripper_joint is not None:
            raise ValueError("gripper joint supplied but the SceneGraph robot declares no gripper")
        gripper = None
    else:
        gripper = _gripper(record, list(graph["robot"]["controlled_joints"]), gripper_joint)
        if gripper is None:
            raise ValueError("SceneGraph robot declares a gripper but no controlled prismatic joint was found")
    observations = _observations(graph, record, gripper=gripper) + _entity_observations(store, graph)
    frames = {item["frame_id"] for item in graph["frames"]} | {node["node_id"] for node in graph["nodes"]}
    frames.add(graph["robot"]["tcp"]["frame_id"])
    seen = set()
    for observation in observations:
        if observation["id"] in seen:
            raise ValueError(f"duplicate observation {observation['id']}")
        seen.add(observation["id"])
        if observation["frame_id"] not in frames:
            raise ValueError(f"observation {observation['id']} uses unknown frame {observation['frame_id']}")
    for observation_id, override in (overrides or {}).items():
        target = next((item for item in observations if item["id"] == observation_id), None)
        if target is None:
            raise ValueError(f"override for unknown observation {observation_id}")
        if not isinstance(override, Mapping) or set(override) - OVERRIDE_KEYS or "basis" not in override:
            raise ValueError(f"override {observation_id} needs a basis and only observation fields")
        if override.get("id", observation_id) != observation_id:
            raise ValueError(f"override {observation_id} cannot change the observation id")
        if not isinstance(override["basis"], str) or not override["basis"].strip():
            raise ValueError(f"override {observation_id} needs a nonempty basis")
        for key, value in override.items():
            if key != "basis":
                target[key] = value
        if target["availability"] == "unavailable" and not target.get("reason"):
            raise ValueError(f"unavailable override {observation_id} needs a reason")
        if target["frame_id"] not in frames:
            raise ValueError(f"override {observation_id} uses unknown frame {target['frame_id']}")
    for observation in extra_observations or []:
        if not isinstance(observation, Mapping) or set(observation) - OVERRIDE_KEYS:
            raise ValueError("extra observations need observation fields plus a basis")
        if (not isinstance(observation.get("basis"), str) or not observation["basis"].strip()
                or not OBSERVATION_KEYS <= set(observation)):
            raise ValueError("extra observation needs id, availability, unit, frame_id and basis")
        if observation["id"] in seen:
            raise ValueError(f"duplicate observation {observation['id']}")
        if observation["frame_id"] not in frames:
            raise ValueError(f"extra observation {observation['id']} uses unknown frame {observation['frame_id']}")
        seen.add(observation["id"])
        observations.append({key: value for key, value in observation.items() if key != "basis"})
    motion = _motion(motion, gripper=gripper is not None)
    methods = "observe(), move_tcp(request)" + (", move_gripper(request)" if gripper else "")
    result = {
        "schema": "datafarm.task-capabilities/1",
        "scene_ref": deepcopy(dict(scene_ref)),
        "api": _api(graph, motion, gripper),
        "program_contract": {
            **PROGRAM_CONTRACT,
            "signature": f"class TaskExpert with def run(self, robot) -> None; robot exposes {methods}",
        },
        "observations": observations,
        "control_budgets": _budgets(budgets),
    }
    validate_capabilities(result, scene_ref)
    return result


def native_from_host(store, scene_ref, host, actions, *, budgets, class_name=None):
    """Project a checked native host onto the existing Actor capability schema.

    Read-only: no reset, physics step, model tuning or private config publication.
    The trusted caller supplies approved budgets; they are bounded here by the
    remaining native call/step envelope, not granted by this function. Whole-program
    wall budget is independent of the per-motion profile deadline. NativeScene
    stores its SceneGraph in ``graph``. Source compatibility is not task success.
    """
    import keyword
    import math

    from datafarm.adapters.sim.mujoco_runtime import NativeScene
    from datafarm.entry.scene_rollout import SceneActions
    from datafarm.simulation.robot_binding import verify_binding

    if (not isinstance(host, NativeScene) or not isinstance(actions, SceneActions)
            or actions._host is not host or actions._api is not host
            or actions._measurements is not host):
        raise ValueError('native capabilities require SceneActions bound to this NativeScene')
    if class_name is not None and (not isinstance(class_name, str) or not class_name.isidentifier()
            or keyword.iskeyword(class_name) or class_name.startswith('_') or len(class_name) > 128):
        raise ValueError('invalid native executor class_name')
    # Validate kind/shape before loading; ArtifactStore.load verifies file bytes.
    from datafarm.task.request_profile import reference
    reference(scene_ref, 'native capability scene', kind='ir.scene-graph')
    graph = store.load(ArtifactRef.from_dict(scene_ref))
    scene_graph.validate(graph)
    if graph != host.graph or graph['backend'] != scene_graph.NATIVE_MUJOCO_BACKEND:
        raise ValueError('native capability scene differs from the executing host')
    if not host.healthy or host.step_outcome_unknown:
        raise ValueError('native capability host requires requalification')
    verify_binding(host.binding)
    robot_node = next(n for n in graph['nodes'] if n['semantic_tag'] == 'robot')
    if robot_node['node_id'] != host.robot_node:
        raise ValueError('native robot node differs from capability source')
    record_ref = next(a['record'] for a in graph['assets'] if a['asset_id'] == robot_node['asset_id'])
    robot_record = store.load(ArtifactRef.from_dict(record_ref))
    asset_record.validate(robot_record)
    urdf_hashes = [f['artifact']['sha256'] for f in robot_record['files'] if f['format'] == 'urdf']
    if urdf_hashes != [host.binding['descriptor']['source_sha256']]:
        raise ValueError('native descriptor differs from source robot AssetRecord')
    controlled = set(graph['robot']['controlled_joints'])
    if not controlled <= set(host.binding['controllable_joints']):
        raise ValueError('native controlled joint source differs')
    if (host.manifest.get('backend') != 'mujoco_native'
            or host.manifest.get('binding_sha256') != host.binding['binding_sha256']):
        raise ValueError('native runtime binding differs')
    profile = host.profile
    live = actions.capabilities()
    if (any(type(live.get(k)) is not bool for k in ('move_tcp', 'move_gripper'))
            or not is_finite_number(live.get('control_dt_s'))
            or not math.isclose(live['control_dt_s'], profile.dt_s, rel_tol=0, abs_tol=1e-12)
            or not math.isclose(host.dt_s, profile.dt_s, rel_tol=0, abs_tol=1e-12)
            or live.get('measured_speed_policy') != profile.measured_speed_policy):
        raise ValueError('native live capabilities/profile differ or are incomplete')
    approved = _budgets(budgets)
    remaining = live.get('remaining_control_steps')
    if (type(remaining) is not int or remaining < 0
            or approved['max_steps'] > remaining
            or approved['max_actions'] > profile.max_calls - host.service.calls):
        raise ValueError('public budgets exceed remaining native envelope')
    # scene_execution.run_expert bounds the entire program to <=3600 seconds.
    # profile.max_wall_time_s bounds EACH motion from its own start timestamp.
    # Caller must supply the stricter approved run/executor deadline; never
    # substitute the per-motion value or enlarge an approved run budget here.
    if approved['max_wall_s'] > 3600:
        raise ValueError('public wall budget exceeds native program executor ceiling')
    bound_gripper = host.binding['semantics'].get('gripper')
    master = bound_gripper['master_joint'] if bound_gripper else None
    if bound_gripper and (not graph['robot'].get('gripper') or master not in controlled):
        raise ValueError('native gripper differs from declared scene')
    width_range = None
    if live['move_gripper']:
        width_range = live.get('gripper_width_range_m')
        if (bound_gripper is None or master not in host.binding.get('position_driven_joints', [])
                or not isinstance(width_range, list) or len(width_range) != 2
                or not all(is_finite_number(v) for v in width_range)
                or not 0 <= width_range[0] < width_range[1]
                or width_range != bound_gripper['width_range_m']):
            raise ValueError('native live gripper range/binding differs')
    motion = dict(max_control_steps=profile.max_control_steps,
                  linear_speed_m_s=profile.max_linear_speed_m_s,
                  angular_speed_rad_s=profile.max_angular_speed_rad_s,
                  position_tolerance_m=profile.position_tolerance_m,
                  orientation_tolerance_rad=profile.orientation_tolerance_rad)
    if graph['robot'].get('gripper'):
        motion.update(gripper_speed_m_s=profile.max_linear_speed_m_s,
                      gripper_tolerance_m=profile.position_tolerance_m)
    result = build_capabilities(store, scene_ref, motion=motion, budgets=approved,
                                gripper_joint=master if graph['robot'].get('gripper') else None)
    state = actions.observe()
    if not isinstance(state, Mapping):
        raise ValueError('native observation must be a state mapping')
    robot = state.get('robot', {})
    entities = state.get('entities', {})
    contacts = state.get('contacts', {})
    if not all(isinstance(v, Mapping) for v in (robot, entities, contacts)):
        raise ValueError('native observation sections invalid')

    def vector(value, length):
        return isinstance(value, (list, tuple)) and len(value) == length and all(is_finite_number(v) for v in value)

    def observed_pose(value):
        return (isinstance(value, Mapping) and vector(value.get('position_m'), 3)
                and vector(value.get('quaternion_xyzw'), 4)
                and math.isclose(sum(v*v for v in value['quaternion_xyzw']), 1, abs_tol=1e-6))

    def joint_coverage(value, expected, *, native_robot=False):
        if native_robot:
            names = value.get('joint_names')
            q, dq = value.get('q'), value.get('dq')
            return (isinstance(names, list) and len(names) == len(set(names)) and set(expected) <= set(names)
                    and vector(q, len(names)) and vector(dq, len(names)))
        rows = value.get('joints')
        return (value.get('availability') == 'available' and isinstance(rows, list)
                and set(expected) <= {r.get('name') for r in rows if isinstance(r, Mapping)
                                     and is_finite_number(r.get('q')) and is_finite_number(r.get('dq'))})

    contact_ok = (contacts.get('availability') == 'available'
                  and contacts.get('coverage') in ('complete', 'truncated')
                  and isinstance(contacts.get('rows'), list)
                  and all(isinstance(r, Mapping) and {'a', 'b', 'body_a', 'body_b', 'dist_m'} <= set(r)
                          and is_finite_number(r['dist_m'])
                          and all(r[k] is None or r[k] in {n['node_id'] for n in graph['nodes']} for k in ('a', 'b'))
                          and all(isinstance(r[k], str) for k in ('body_a', 'body_b'))
                          for r in contacts.get('rows', [])))
    source_joints = {j['name']: j for j in host.binding['descriptor']['joints'] if j['type'] != 'fixed'}
    native_names = list(host.binding['joint_names'])
    if (len(native_names) != len(set(native_names)) or any(n not in source_joints
            or source_joints[n]['type'] not in ('revolute', 'prismatic') for n in native_names)):
        raise ValueError('native named joint type/unit coverage differs')
    units = {n: 'm' if source_joints[n]['type'] == 'prismatic' else 'rad' for n in native_names}
    # Native robot.q/dq include master AND passive/mimic joints. An arm-only
    # revolute check must not assign rad to that mixed-unit raw vector.
    result['observations'] = [o for o in result['observations']
                              if o['id'] != 'state.robot.joints' and not o['id'].startswith('state.robot.joints.')]
    uniform_units = bool(native_names) and len(set(units.values())) == 1
    result['observations'].append(dict(id='state.robot.joints', availability='available',
        unit=units[native_names[0]] if uniform_units else 'per_joint: rad or m; dq rad/s or m/s',
        frame_id=host.robot_node))
    if not uniform_units:
        result['observations'].extend(dict(id='state.robot.joints.'+n, availability='available',
                                          unit=units[n], frame_id=host.robot_node) for n in native_names)
    for obs in result['observations']:
        oid = obs['id']
        ok = False
        if oid == 'state.robot.tcp':
            ok = observed_pose(robot.get('tcp')) and robot['tcp'].get('frame_id') == 'world'
        elif oid == 'state.robot.gripper':
            g = robot.get('gripper')
            ok = (bound_gripper is not None and isinstance(g, Mapping) and is_finite_number(g.get('width_m'))
                  and g.get('width_range_m') == bound_gripper['width_range_m'])
        elif oid == 'state.robot.joints':
            # Aggregate covers every actual native joint, including passive/mimic
            # readback; unknown extras lack a source type/unit and are not covered.
            ok = (bool(native_names) and joint_coverage(robot, native_names, native_robot=True)
                  and set(robot['joint_names']) == set(native_names))
        elif oid.startswith('state.robot.joints.'):
            ok = joint_coverage(robot, [oid.removeprefix('state.robot.joints.')], native_robot=True)
        elif oid == 'state.contacts':
            ok = contact_ok
        elif oid == 'state.contacts.force':
            obs.update(availability='unavailable', reason='NativeScene.snapshot exposes body pairs/dist_m; no contact force field.')
            continue
        else:
            for node in graph['nodes']:
                prefix = 'state.entities.' + node['node_id'] + '.'
                if not oid.startswith(prefix):
                    continue
                entity = entities.get(node['node_id'], {})
                suffix = oid[len(prefix):]
                if not isinstance(entity, Mapping):
                    break
                available = entity.get('availability') == 'available'
                if suffix == 'pose':
                    ok = available and entity.get('asset_id') == node['asset_id'] and observed_pose(entity)
                elif suffix == 'links':
                    rec = store.load(ArtifactRef.from_dict(next(a['record'] for a in graph['assets']
                                     if a['asset_id'] == node['asset_id'])))
                    names = rec['frames'].get('link_frame_ids', [])
                    links = entity.get('links', {})
                    ok = available and isinstance(links, Mapping) and bool(names) and all(observed_pose(links.get(n)) for n in names)
                else:
                    rec = store.load(ArtifactRef.from_dict(next(a['record'] for a in graph['assets']
                                     if a['asset_id'] == node['asset_id'])))
                    names = [j['name'] for j in rec['joints'] if j['type'] != 'fixed']
                    if suffix == 'joints':
                        ok = joint_coverage(entity, names)
                    elif suffix.startswith('joints.'):
                        ok = joint_coverage(entity, [suffix.removeprefix('joints.')])
                break
        obs['availability'] = 'available' if ok else 'unavailable'
        if ok:
            obs.pop('reason', None)
        else:
            obs['reason'] = 'Current native snapshot lacks a complete finite source field for ' + oid
    result['observations'].extend([
        dict(id='state.contacts.position', availability='unavailable', unit='m', frame_id='world',
             reason='NativeScene.snapshot contact rows have no contact position field.'),
        dict(id='state.contacts.normal', availability='unavailable', unit='dimensionless', frame_id='world',
             reason='NativeScene.snapshot contact rows have no contact normal field.'),
    ])
    api = {
        'robot.observe': (
            'observe() is read-only; returns current Episode IR snapshot. Semantic observation aliases map to real paths: '
            'state.robot.tcp -> robot.tcp; state.robot.gripper -> robot.gripper.width_m/width_range_m; '
            'state.robot.joints[.name] -> robot.joint_names/q/dq by name; '
            'state.entities.<node>.pose -> entities[node].position_m/quaternion_xyzw; '
            'state.entities.<node>.joints[.name] -> entities[node].joints rows(name,q,dq,unit); '
            'state.entities.<node>.links -> entities[node].links[name]; state.contacts -> contacts.availability/coverage/rows '
            '(a,b,body_a,body_b,dist_m). Missing fields are unavailable, not zero. Contact coverage=' + str(contacts.get('coverage', 'unknown'))
            + '. Named joint q units from source descriptor=' + str(units)
            + '; corresponding dq uses rad/s or m/s. Source joint types by joint_names='
            + str({n: source_joints[n]['type'] for n in native_names})
            + '. Mixed raw q/dq arrays are not uniformly rad; aggregate state.robot.joints covers '
            + 'robot.joint_names/q/dq only when all native joint names and finite q/dq are complete; '
            + 'per-joint observation aliases select by joint_names, including mimic/master readback. '
            + 'Snapshot time_s=control_step*control_dt_s, not necessarily absolute physics time after settling.'),
        'robot.capabilities': (
            'capabilities() reads live SceneActions availability/remaining_control_steps, TCP model frame, '
            'effective gripper width interval and speed policy. control_dt_s=' + str(live['control_dt_s'])
            + '; measured_speed_policy=' + live['measured_speed_policy']
            + f'; control_budgets.max_wall_s={approved["max_wall_s"]} is whole-program wall allowance, '
            + f'not per-motion max_wall_time_s={profile.max_wall_time_s}. '
            + 'Caller enforces its approved run deadline independently. Does not grant task qualification or collection.'),
    }
    common = (f'max_control_steps <= {profile.max_control_steps}; settle_steps >= {profile.settle_steps}; '
              f'position_tolerance_m <= {profile.position_tolerance_m}; model position/velocity/numerical protections remain hard. ')
    if live['move_tcp']:
        api['robot.move_tcp'] = (
            "move_tcp({target_pose:{frame_id,position_m,quaternion_xyzw},mode:'position'|'pose'}) uses native MuJoCo differential IK; "
            "optional schema_version='tcp-motion-request/1'. " + common
            + f'linear_speed_m_s <= {profile.max_linear_speed_m_s}; angular_speed_rad_s <= {profile.max_angular_speed_rad_s}; '
            + f'orientation_tolerance_rad <= {profile.orientation_tolerance_rad}; max_wall_time_s <= {profile.max_wall_time_s}. '
            + 'World or registered scene frames; not collision-checked planning. Requested target is not achieved state; failures retained.')
    if live['move_gripper']:
        api['robot.move_gripper'] = (
            "move_gripper({'width_m':w}) controls measured two-finger width; effective width_range_m=" + str(width_range) + '. '
            + f'Simplified request speed default={min(.02, profile.max_linear_speed_m_s)} m/s; '
            + f'tolerance default={min(.001, profile.position_tolerance_m)} m; settle_steps >= {profile.settle_steps}. '
            + "Full request requires schema_version='gripper-motion-request/1', width_m,speed_m_s,tolerance_m,settle_steps,max_control_steps; "
            + f'speed_m_s <= {profile.max_linear_speed_m_s}; tolerance_m <= {profile.position_tolerance_m}; '
            + f'max_control_steps <= {profile.max_control_steps}; per-motion wall limit={profile.max_wall_time_s} s. '
            + 'Request speeds are not model velocity limits. SETTLED/BLOCKED is not stable grasp/task success; original model protections retained.')
    result['api'] = api
    result['program_contract'] = dict(
        entry_point='run' if class_name is None else class_name + '.run',
        signature=('def run(actions) -> None' if class_name is None else 'class ' + class_name + ' with def run(self, actions) -> None')
                  + '; actions exposes ' + ', '.join(k.removeprefix('robot.') for k in api),
        **{'return': 'None; the trusted host records actions and measured states'},
        allowed_imports=['math'], observation_mode='privileged_state',
        action_semantics='Synchronous native SceneActions; requested targets are not achieved states; failures retained. Host reset/record/render are not Actor callables.')
    if not host.healthy or host.step_outcome_unknown or host.graph != graph:
        raise ValueError('native source/health changed during capability read')
    return validate_capabilities(result, scene_ref)
