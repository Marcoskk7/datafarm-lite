"""Explicit measured Episode projection; structured paths keep dotted node IDs intact."""
from copy import deepcopy
import json
from datafarm.expert.episode import assert_episode_valid
from datafarm.kernel.schema import canonical_json_bytes
from datafarm.kernel.measurement_transport import current_limits, require_binding, KEY

PROFILE = "judge-episode/1"


def evidence_path(parts):
    if not isinstance(parts, list) or not parts or any(not isinstance(v, str) or not v for v in parts):
        raise ValueError("nonempty structured path segments required")
    return json.dumps(parts, separators=(",", ":"))


def logical_episode_view(value):
    """Decode source-checked compact geometry for legacy Judge evidence paths.

    Transport hashes remain those of the compact envelope. This is an execution
    view only, never a replacement stored Episode or rewritten source digest.
    """
    require_binding(value)
    measurement = value.get("episode_measurements") if isinstance(value, dict) else None
    from datafarm.kernel.episode_measurements import has_geometry_codec
    if isinstance(measurement, dict):
        require_binding(measurement.get("source_binding", {}))
    if isinstance(measurement, dict) and has_geometry_codec(measurement):
        from datafarm.kernel.measurement_geometry_codec import logical_geometry_view
        return {**value, "episode_measurements": logical_geometry_view(measurement, limits=current_limits())}
    return value


def path_exists(value, encoded):
    try:
        parts = json.loads(encoded)
    except (TypeError, ValueError):
        return False
    if not isinstance(parts, list) or not parts or not all(isinstance(v, str) and v for v in parts):
        return False
    if parts[0] == "episode_measurements":
        value = logical_episode_view(value)
    def visit(obj, segments):
        if not segments:
            return obj is not None
        if isinstance(obj, list):
            return bool(obj) and all(visit(v, segments) for v in obj)
        if isinstance(obj, dict) and (obj.get("availability") == "unavailable" or
                obj.get("profile") == "episode-measurements/1" and obj.get("coverage") != "complete" or
                segments[0] == "rows" and obj.get("coverage") != "complete"):
            return False
        return isinstance(obj, dict) and segments[0] in obj and visit(obj[segments[0]], segments[1:])
    return visit(value, parts)


def project_episode(payload):
    # Caller must keep the owned input stable during validation/projection.
    # This is not snapshot isolation against concurrent mutation.
    # Validate in place, then detach only projected fields. The public return
    # remains independent, without retaining an extra complete Episode copy.
    assert_episode_valid(payload)
    setup = payload["setup"]
    value = {"schema_version": PROFILE, "task_id": setup["task_id"], "task_revision": setup["task_revision"],
             "scene_ref": deepcopy(setup["scene_ref"]), "units": {"length":"m", "angle":"rad", "time":"s"},
             "frame_id":"world", "control_dt_s": setup["control_dt_s"], "state_trace": deepcopy(payload["state_trace"]),
             "actions": deepcopy(payload["actions"]), "contacts": deepcopy(payload["contacts"]),
             "events": deepcopy(payload["events"]),
             "termination": {k: deepcopy(payload["termination"][k]) for k in
                             ("status", "reason_code", "trace_complete")},
             "node_ids": deepcopy(setup["node_ids"])}
    if KEY in setup:
        value[KEY] = setup[KEY]
    if "event" in payload["termination"]:
        # assert_episode_valid above verifies the seal before projection. Keep its
        # provenance separately, never add capture fields to Judge termination.
        value["episode_id"] = setup["episode_id"]
        value["source_termination_event"] = deepcopy(payload["termination"]["event"])
    if "episode_measurements" in payload:
        from .protocol import sha
        value["episode_id"] = setup["episode_id"]
        value["episode_measurements"] = deepcopy(payload["episode_measurements"])
        value["episode_measurements_sha256"] = sha(value["episode_measurements"])
    from datafarm.kernel.schema import _validate_portable_value
    _validate_portable_value(value)
    from .protocol import finite_tree
    finite_tree(value)
    return value


def validate_input(value, contract):
    if value.get("schema_version") != PROFILE or contract.get("schema_version") != "task-contract/1":
        raise ValueError("current Judge Episode/contract /1 required")
    require_binding(value)
    source_trace = value
    if "source_termination_event" in value:
        from datafarm.render.terminal_capture import source_event
        source_trace = {**value, "setup": {"episode_id": value.get("episode_id")},
                        "termination": {**value["termination"], "event": value["source_termination_event"]}}
        source_event(source_trace)
    if "episode_measurements" in value:
        from datafarm.kernel.io import sha256_json
        from datafarm.kernel.episode_measurements import trace_digest
        measurement = value["episode_measurements"]
        binding = measurement.get("source_binding", {})
        if binding.get(KEY) != value.get(KEY):
            raise ValueError("projected transport binding differs")
        from datafarm.kernel.episode_measurements import validate_sample_clock
        validate_sample_clock(measurement, len(value["actions"]), value["control_dt_s"])
        if (sha256_json(measurement) != value.get("episode_measurements_sha256") or
                binding.get("episode_id") != value.get("episode_id") or
                binding.get("scene_ref") != value.get("scene_ref") or
                measurement.get("trace_sha256") != trace_digest(source_trace)):
            raise ValueError("projected measurement binding differs")
    validate_observation_spec(contract["observations"])
    if contract["source_binding"] != contract["observations"]["source_binding"]:
        raise ValueError("contract observation source differs")
    original = contract["source_binding"]
    if any(value.get(k) != original[k] for k in ("task_id", "task_revision", "scene_ref", "node_ids")):
        raise ValueError("Judge Episode source binding differs")
    if value["units"] != {"length":"m", "angle":"rad", "time":"s"} or value["frame_id"] != "world":
        raise ValueError("Judge Episode units/frame differ")
    from datafarm.ir.episode_state import validate_state
    dt = value["control_dt_s"]
    import math
    if type(dt) not in (int, float) or not math.isfinite(dt) or dt <= 0:
        raise ValueError("positive finite physics dt required")
    nodes = value["node_ids"]
    from datafarm.kernel.identifiers import logical_id
    if not isinstance(nodes, list) or not nodes or len(nodes) != len(set(nodes)):
        raise ValueError("complete unique scene nodes required")
    for node in nodes:
        logical_id(node)
    states, actions = value["state_trace"], value["actions"]
    if not isinstance(states, list) or not isinstance(actions, list):
        raise ValueError("states/actions must be arrays")
    terminal = value["termination"]
    if not isinstance(terminal,dict) or set(terminal) != {"status","reason_code","trace_complete"}:
        raise ValueError("exact current termination fields required")
    status = terminal.get("status")
    if status not in ("completed", "failed", "aborted", "error", "timeout"):
        raise ValueError("execution status/reason differs")
    complete = terminal.get("trace_complete")
    if type(complete) is not bool or not states:
        raise ValueError("explicit trace completeness and initial state required")
    if complete:
        if len(states) != len(actions)+1:
            raise ValueError("expected N inputs and N+1 states")
    elif status == "completed" or len(states) not in (len(actions), len(actions)+1):
        raise ValueError("invalid partial execution trace")
    for i, state in enumerate(states):
        validate_state(state, node_ids=value["node_ids"], step=i, dt=value["control_dt_s"])
    if any(type(a.get("control_step")) is not int or a["control_step"] != i for i, a in enumerate(actions)):
        raise ValueError("action clock differs")
    coverage = {n: [(j["name"], j["type"]) for j in states[0]["entities"][n]["joints"]] for n in nodes}
    links = {n: set(states[0]["entities"][n]["links"]) for n in nodes}
    for state in states:
        if coverage != {n:[(j["name"], j["type"]) for j in state["entities"][n]["joints"]] for n in nodes} or links != {n:set(state["entities"][n]["links"]) for n in nodes}:
            raise ValueError("joint/link coverage differs across trajectory")
    for action in actions:
        if action.get("application") != "actuator_readback":
            raise ValueError("actual applied actuator readback required")
        for key in ("requested_joint_targets", "applied_joint_targets"):
            targets = action.get(key)
            if not isinstance(targets, dict) or any(not isinstance(n,str) or not n or type(v) not in (int,float) or not math.isfinite(v) for n,v in targets.items()):
                raise ValueError("finite named actuator targets required")
    if value["contacts"] != [s["contacts"] for s in states]:
        raise ValueError("contact source differs")
    for i, sample in enumerate(value["contacts"]):
        if not isinstance(sample, dict) or type(sample.get("control_step")) is not int or sample["control_step"] != i or sample.get("sampling") != "cycle_end_snapshot":
            raise ValueError("contact clock/sampling differs")
        if sample.get("availability") not in ("available", "unavailable") or sample.get("coverage") not in ("unknown", "complete", "truncated"):
            raise ValueError("contact availability/coverage missing")
        if sample["availability"] == "unavailable" and sample.get("rows") is not None:
            raise ValueError("unavailable contact is not empty contact")
    # An interrupted execution is classified by the host, never scored as failure.
    # Its existing measurements and source must still be valid; absent tail data is
    # not synthesized to make a completed Episode.
    logical_value = logical_episode_view(value) if status == "completed" else value
    for condition in contract["conditions"] if status == "completed" else []:
        for field in condition["evidence_fields"]:
            if field not in contract["observations"]["available_fields"]:
                raise ValueError("undeclared measurement evidence")
            if not path_exists(logical_value, field):
                raise ValueError("required full-trajectory evidence unavailable")
    canonical_json_bytes(value)
    return deepcopy(value)


def validate_observation_spec(value):
    """A single current /1 with required full-scene source and public semantics."""
    from datafarm.task.request_profile import object_fields
    from datafarm.kernel.identifiers import logical_id
    from datafarm.kernel.schema import validate_ref
    from datafarm.cap.public_task import validate_public_task
    object_fields(value, {"profile","source_binding","public_task","available_fields","capabilities"}, label="Judge observations")
    if value["profile"] != PROFILE:
        raise ValueError("current Judge observations /1 required")
    binding = value["source_binding"]
    object_fields(binding, {"node_ids","task_id","task_revision","task_ref","scene_ref","request_ref","original_request_ref"}, label="Judge source binding")
    for k in ("task_id","task_revision"):
        logical_id(binding[k])
    for k, kind in (("task_ref","task-ir"),("scene_ref","ir.scene-graph"),("request_ref","task-request"),("original_request_ref","task-request-source")):
        validate_ref(binding[k], k)
        if binding[k]["kind"] != kind:
            raise ValueError("wrong source reference kind")
    if not isinstance(binding["node_ids"],list) or not binding["node_ids"] or len(binding["node_ids"])!=len(set(binding["node_ids"])):
        raise ValueError("unique source node IDs required")
    for n in binding["node_ids"]:
        logical_id(n)
    public = validate_public_task(value["public_task"])
    if public["task_id"] != binding["task_id"] or public["task_revision"] != binding["task_revision"] or public["request_sha256"] != binding["request_ref"]["sha256"]:
        raise ValueError("public task source differs")
    known_nodes = set(binding["node_ids"])
    if any(role["node_id"] not in known_nodes for role in public["roles"]):
        raise ValueError("public task role differs from source scene nodes")
    if any(joint["node_id"] not in known_nodes for joint in public["joint_facts"]):
        raise ValueError("public joint fact differs from source scene nodes")
    for key in ("available_fields","capabilities"):
        if not isinstance(value[key],list) or any(not isinstance(v,str) or not v for v in value[key]) or len(set(value[key]))!=len(value[key]):
            raise ValueError("unique observation fields/capabilities required")
    actual_caps = {o["id"] for o in public["observations"] if o["availability"] == "available"}
    if set(value["capabilities"]) != actual_caps:
        raise ValueError("capability claims differ from public observations")
    for field in value["available_fields"]:
        try:
            parts = json.loads(field)
        except (TypeError, ValueError):
            raise ValueError("structured evidence path required") from None
        evidence_path(parts)
        if parts[0] not in ("state_trace","contacts","episode_measurements"):
            raise ValueError("measurement evidence only; targets/termination are not score authority")
    canonical_json_bytes(value)
    return deepcopy(value)
