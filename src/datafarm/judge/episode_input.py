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
    """Current descriptor view; world geometry requires explicit host resolution."""
    require_binding(value)
    return value


def path_exists(value, encoded, *, geometry_catalog=None):
    try:
        parts = json.loads(encoded)
    except (TypeError, ValueError):
        return False
    if not isinstance(parts, list) or not parts or not all(isinstance(v, str) and v for v in parts):
        return False
    from datafarm.kernel.episode_measurements import PROFILE as MEASUREMENT_PROFILE
    measurement = value.get("episode_measurements") if isinstance(value, dict) else None
    if (parts[0] == "episode_measurements" and isinstance(measurement, dict) and
            (measurement.get("availability") == "unavailable" or
             measurement.get("profile") == MEASUREMENT_PROFILE and measurement.get("coverage") != "complete")):
        return False
    if parts[0] == "episode_measurements" and is_binary_measurement(value.get("episode_measurements")):
        # World vertices require verified ArtifactStore resolution. Metadata
        # cannot masquerade as the requested numeric geometric evidence.
        if any(p in {"vertices_world_m", "vertices_world", "world_vertices", "body_pose",
                     "shape_transform", "matrices_world", "normal_world"} for p in parts):
            return False
    if parts[0] == "episode_measurements" and geometry_catalog is None:
        geometry_catalog = validated_geometry_catalog(value)
    from datafarm.kernel.episode_measurements import PROFILE as MEASUREMENT_PROFILE
    def visit(obj, segments):
        if isinstance(obj, dict) and "$geometry_ref" in obj:
            if set(obj) != {"$geometry_ref"} or geometry_catalog is None:
                return False
            obj = geometry_catalog.get(obj["$geometry_ref"])
        if isinstance(obj, dict) and (obj.get("availability") == "unavailable" or
                obj.get("profile") == MEASUREMENT_PROFILE and obj.get("coverage") != "complete" or
                segments and segments[0] == "rows" and obj.get("coverage") != "complete"):
            return False
        if not segments:
            return obj is not None
        if isinstance(obj, list):
            return bool(obj) and all(visit(v, segments) for v in obj)
        return isinstance(obj, dict) and segments[0] in obj and visit(obj[segments[0]], segments[1:])
    return visit(value, parts)


def is_binary_measurement(measurement):
    from datafarm.kernel.measurement_geometry_codec import BINARY_GEOMETRY_SCHEMA
    return (isinstance(measurement, dict) and
            isinstance(measurement.get("geometry_catalog"), dict) and
            measurement["geometry_catalog"].get("schema") == BINARY_GEOMETRY_SCHEMA)


def validate_binary_measurement_metadata(value):
    """Descriptor/clock verification only; never claim binary/world evidence."""
    from datafarm.kernel.measurement_geometry_codec import validate_binary_transform_metadata
    m = value["episode_measurements"]
    return validate_binary_transform_metadata(
        m["geometry_catalog"], m["geometry_transforms"],
        action_count=len(value["actions"]), substeps=m["configured_substeps"],
        control_dt_s=value["control_dt_s"], coverage=m["coverage"],
        unavailable_reason=m.get("unavailable_reason"))


def validated_geometry_catalog(value):
    """Verify codec integrity once, then borrow immutable entries for path checks.

    No world-geometry tree is expanded or copied merely to test availability.
    The codec remains the authority for reference scope, seals and budgets.
    """
    require_binding(value)
    measurement = value.get("episode_measurements")
    if not isinstance(measurement, dict):
        return {}
    require_binding(measurement.get("source_binding", {}))
    from datafarm.kernel.episode_measurements import validate_sample_clock
    validate_sample_clock(measurement, len(value["actions"]), value["control_dt_s"])
    return {}


def project_episode(payload, *, detach=True):
    # Caller must keep the owned input stable during validation/projection.
    # This is not snapshot isolation against concurrent mutation.
    # Validate in place, then detach only projected fields. The public return
    # remains independent, without retaining an extra complete Episode copy.
    assert_episode_valid(payload)
    copy_field = deepcopy if detach else lambda value: value
    setup = payload["setup"]
    value = {"schema_version": PROFILE, "task_id": setup["task_id"], "task_revision": setup["task_revision"],
             "scene_ref": copy_field(setup["scene_ref"]), "units": {"length":"m", "angle":"rad", "time":"s"},
             "frame_id":"world", "control_dt_s": setup["control_dt_s"], "state_trace": copy_field(payload["state_trace"]),
             "actions": copy_field(payload["actions"]), "contacts": copy_field(payload["contacts"]),
             "events": copy_field(payload["events"]),
             "termination": {k: copy_field(payload["termination"][k]) for k in
                             ("status", "reason_code", "trace_complete")},
             "node_ids": copy_field(setup["node_ids"])}
    from datafarm.kernel.measurement_geometry_codec import BINARY_GEOMETRY_POLICY_KEY
    if BINARY_GEOMETRY_POLICY_KEY in setup:
        value[BINARY_GEOMETRY_POLICY_KEY] = setup[BINARY_GEOMETRY_POLICY_KEY]
    if KEY in setup:
        value[KEY] = setup[KEY]
    if "event" in payload["termination"]:
        # assert_episode_valid above verifies the seal before projection. Keep its
        # provenance separately, never add capture fields to Judge termination.
        value["episode_id"] = setup["episode_id"]
        value["source_termination_event"] = copy_field(payload["termination"]["event"])
    if "episode_measurements" in payload:
        from .protocol import sha
        value["episode_id"] = setup["episode_id"]
        value["episode_measurements"] = copy_field(payload["episode_measurements"])
        value["episode_measurements_sha256"] = sha(value["episode_measurements"])
    from datafarm.kernel.schema import _validate_portable_value
    _validate_portable_value(value)
    from .protocol import finite_tree
    finite_tree(value)
    return value


def validate_input(value, contract, *, geometry_evidence=None):
    """Validate the caller-owned input in place; never snapshot a full Episode.

    Callers must keep it stable while validating/executing. Use project_episode
    when a detached public projection is required.
    """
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
        if 'geometry_catalog' in measurement:
            from datafarm.kernel.measurement_geometry_codec import (
                require_binary_geometry_binding, BINARY_GEOMETRY_POLICY_KEY)
            require_binary_geometry_binding(value)
            require_binary_geometry_binding(binding)
            if binding.get(BINARY_GEOMETRY_POLICY_KEY) != value.get(BINARY_GEOMETRY_POLICY_KEY):
                raise ValueError('projected binary geometry policy binding differs')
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
    catalog = validated_geometry_catalog(value) if status == "completed" else {}
    if geometry_evidence is not None:
        validate_geometry_receipt(geometry_evidence, value)
    deferred = 'requirement_owners' in contract
    if deferred:
        from .protocol import validate_requirement_owners
        validate_requirement_owners(contract['requirement_owners'], {'requirements':contract['requirements']})
    for condition in contract["conditions"] if status == "completed" else []:
        for field in condition["evidence_fields"]:
            if field not in contract["observations"]["available_fields"]:
                raise ValueError("undeclared measurement evidence")
            parts = json.loads(field)
            if parts[0] == 'geometry':
                if (len(parts) != 4 or geometry_evidence is None or
                        not any(parts == ['geometry', r['geometry_id'], str(r['control_step']),
                                          str(r['substep_index'])] for r in geometry_evidence['records'])):
                    if not deferred:
                        raise ValueError('required requested numeric geometry unavailable')
                continue
            if not path_exists(value, field, geometry_catalog=catalog) and not deferred:
                raise ValueError("required full-trajectory evidence unavailable")
    from .protocol import finite_tree
    finite_tree(value)
    return value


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
        if parts[0] == 'geometry' and (len(parts) != 4 or not all(v.isdecimal() for v in parts[2:])):
            raise ValueError('geometry evidence requires identity/control/substep path')
        if parts[0] not in ("state_trace","contacts","episode_measurements", "geometry"):
            raise ValueError("measurement evidence only; targets/termination are not score authority")
    canonical_json_bytes(value)
    return deepcopy(value)

def _iter_requested_geometry(store, episode, requests, *, limits, phase_check=None):
    """Trusted host-only, bounded resolution of explicitly requested samples.

    Does not mutate the Episode or ship all world geometry to the Worker.
    Returned arrays are current evidence products, never a replacement seal.
    The caller must bind them to a new source-pinned execution interface before
    exposing them to generated predicates; metadata paths alone are insufficient.
    """
    from datafarm.kernel.measurement_geometry_codec import (
        resolve_binary_geometry_stream_world, _binary_limits, BinaryGeometryError,
    )
    policy = _binary_limits(limits)
    from datafarm.kernel.measurement_geometry_codec import current_binary_geometry_limits
    trusted = current_binary_geometry_limits()
    if any(policy[k] > trusted[k] for k in trusted):
        raise ValueError('requested geometry budget exceeds trusted binary policy')
    if type(requests) is not list or not requests:
        raise ValueError('explicit nonempty geometry requests required')
    if len(requests) > policy['max_catalog_entries']:
        raise ValueError('geometry request count exceeds catalog budget')
    measurement = episode['episode_measurements']
    if not is_binary_measurement(measurement) or measurement['coverage'] != 'complete':
        raise ValueError('complete current binary geometry required')
    total, seen = 0, set()
    for request in requests:
        if phase_check is not None:
            phase_check()
        if type(request) is not dict or set(request) != {'geometry_id', 'control_step', 'substep_index'}:
            raise ValueError('exact geometry identity and sample request required')
        identity = tuple(request[k] for k in ('geometry_id', 'control_step', 'substep_index'))
        if identity in seen:
            raise ValueError('duplicate geometry evidence request')
        seen.add(identity)
        remaining = policy['max_expanded_bytes'] - total
        if remaining <= 0:
            raise BinaryGeometryError('GEOMETRY_BUDGET_EXCEEDED', stage='judge_requested_geometry',
                                      expanded_bytes=total + 1,
                                      max_expanded_bytes=policy['max_expanded_bytes'])
        evidence = resolve_binary_geometry_stream_world(
            store, measurement['geometry_catalog'], measurement['geometry_transforms'],
            request['geometry_id'], control_step=request['control_step'],
            substep_index=request['substep_index'], action_count=len(episode['actions']),
            substeps=measurement['configured_substeps'], control_dt_s=episode['control_dt_s'],
            limits={**policy, 'max_expanded_bytes': remaining})
        if phase_check is not None:
            phase_check()
        total += evidence['expanded_bytes']
        yield evidence
        del evidence


def resolve_requested_geometry(store, episode, requests, *, limits):
    """Explicit array-returning host API; receipt production uses the iterator."""
    return list(_iter_requested_geometry(store, episode, requests, limits=limits))


def geometry_receipt(store, episode, requests, *, limits=None,
                     max_receipt_working_bytes=None, max_receipt_wire_bytes=None,
                     phase_check=None):
    """Complete numeric receipt with pre-allocation Python/JSON accounting.

    Conservative incremental bounds include retained Python rows, numbers,
    request copies and the peak resolver arrays. No vertices are sampled away.
    These are not total-process RSS guarantees; the caller-owned Episode remains
    resident. Checks bracket native operations and stream all receipt hashes.
    """
    import hashlib
    from .execution import ingest_budget, worker_limits
    from .protocol import canonical_chunks, check
    from datafarm.kernel.measurement_geometry_codec import _binary_limits, current_binary_geometry_limits
    import time
    policy = _binary_limits(limits)
    trusted = current_binary_geometry_limits()
    if any(policy[k] > trusted[k] for k in trusted):
        raise ValueError('requested geometry budget exceeds trusted binary policy')
    working_cap = min(policy['max_expanded_bytes'], max_receipt_working_bytes
                      if max_receipt_working_bytes is not None else policy['max_expanded_bytes'])
    wire_cap = min(worker_limits()[0], max_receipt_wire_bytes
                   if max_receipt_wire_bytes is not None else worker_limits()[0])
    if type(working_cap) is not int or working_cap <= 0 or type(wire_cap) is not int or wire_cap <= 0:
        raise ValueError('positive receipt budgets required')
    cpu, wall = time.process_time(), time.monotonic()
    cpu_budget, wall_budget = ingest_budget()
    def guard():
        check(time.process_time() - cpu <= cpu_budget, 'GEOMETRY_PREPARATION_CPU_TIME_EXCEEDED')
        check(time.monotonic() - wall <= wall_budget, 'GEOMETRY_PREPARATION_WALL_TIME_EXCEEDED')
        if phase_check is not None:
            phase_check()
    def digest(value):
        result = hashlib.sha256()
        for chunk in canonical_chunks(value):
            guard()
            result.update(chunk)
        return result.hexdigest()
    guard()
    if type(requests) is not list or not requests or len(requests) > policy['max_catalog_entries']:
        raise ValueError('explicit bounded nonempty geometry requests required')
    measurement = episode['episode_measurements']
    if not is_binary_measurement(measurement) or measurement['coverage'] != 'complete':
        raise ValueError('complete current binary geometry required')
    catalog = measurement['geometry_catalog']['entries']
    # Charge the fixed envelope and request/record dicts generously. float64
    # tolist gives Python floats; 256 bytes/vertex exceeds list+3 float+slots.
    retained, wire, nodes, peak_arrays = 4096, 4096, 0, 0
    seen = set()
    for request in requests:
        guard()
        if type(request) is not dict or set(request) != {'geometry_id', 'control_step', 'substep_index'}:
            raise ValueError('exact geometry identity and sample request required')
        gid, step, sub = (request[k] for k in ('geometry_id', 'control_step', 'substep_index'))
        if type(gid) is not str or type(step) is not int or type(sub) is not int:
            raise ValueError('exact geometry request types required')
        identity = (gid, step, sub)
        if identity in seen:
            raise ValueError('duplicate geometry evidence request')
        seen.add(identity)
        entry = catalog[gid]
        if 'analytic' in entry:
            raise ValueError('numeric vertex receipt does not support analytic planes; use explicit plane resolver')
        count = entry['arrays']['vertices_local']['shape'][0]
        if type(count) is not int or count <= 0:
            raise ValueError('positive numeric vertex count required')
        metadata_bytes = 0
        for chunk in canonical_chunks({'request': request, 'entry': entry}):
            guard()
            metadata_bytes += len(chunk)
            check(metadata_bytes <= wire_cap, 'GEOMETRY_RECEIPT_WIRE_BUDGET_EXCEEDED')
        retained += count * 256 + metadata_bytes * 16 + 4096
        # 128 bytes/row covers three finite float64 JSON numbers and punctuation.
        wire += count * 128 + metadata_bytes * 2 + 4096
        nodes += count * 4 + 1
        peak_arrays = max(peak_arrays, sum(d['nbytes'] for d in entry['arrays'].values()) + count * 3 * 8 * 2)
        check(retained + peak_arrays <= working_cap, 'GEOMETRY_RECEIPT_WORKING_BUDGET_EXCEEDED')
        check(wire <= wire_cap, 'GEOMETRY_RECEIPT_WIRE_BUDGET_EXCEEDED')
        check(nodes <= policy['max_nodes'], 'GEOMETRY_RECEIPT_NODE_BUDGET_EXCEEDED')
    records = []
    for row in _iter_requested_geometry(store, episode, requests, limits=limits, phase_check=guard):
        guard()
        numeric = row['vertices_world_m']
        record = {**row, 'vertices_world_m': numeric.tolist()}
        guard()
        record['geometry_hash'] = catalog[row['geometry_id']]['geometry_hash']
        records.append(record)
        del numeric, row
    body = {'schema_version': 'judge-derived-geometry/1', 'episode_sha256': digest(episode),
            'measurement_sha256': episode['episode_measurements_sha256'],
            'requests': deepcopy(requests), 'records': records}
    guard()
    receipt = {**body, 'receipt_sha256': digest(body)}
    # Conservative preflight must not waive the actual serialized cap.
    actual = 0
    for chunk in canonical_chunks(receipt):
        guard()
        actual += len(chunk)
        check(actual <= wire_cap, 'GEOMETRY_RECEIPT_WIRE_BUDGET_EXCEEDED')
    return receipt


def validate_geometry_receipt(receipt, episode):
    """Verify transported derived evidence before generated code can read it.

    Hashes establish integrity and source binding, not independent authenticity;
    only run_source's explicit host store constructs this receipt.
    """
    from .protocol import sha
    from datafarm.kernel.io import is_sha256
    if type(receipt) is not dict or set(receipt) != {
            'schema_version', 'episode_sha256', 'measurement_sha256', 'requests', 'records', 'receipt_sha256'}:
        raise ValueError('exact derived geometry receipt required')
    if (receipt['schema_version'] != 'judge-derived-geometry/1' or
            receipt['receipt_sha256'] != sha({k:v for k,v in receipt.items() if k != 'receipt_sha256'}) or
            receipt['episode_sha256'] != sha(episode) or
            receipt['measurement_sha256'] != episode.get('episode_measurements_sha256')):
        raise ValueError('derived geometry source/hash differs')
    requests, records = receipt['requests'], receipt['records']
    if type(requests) is not list or not requests or type(records) is not list or len(requests) != len(records):
        raise ValueError('derived geometry request coverage differs')
    m = episode['episode_measurements']
    catalog = m['geometry_catalog']['entries']
    from datafarm.kernel.measurement_geometry_codec import validate_binary_transform_metadata
    validate_binary_transform_metadata(m['geometry_catalog'], m['geometry_transforms'],
        action_count=len(episode['actions']), substeps=m['configured_substeps'],
        control_dt_s=episode['control_dt_s'], coverage=m['coverage'],
        unavailable_reason=m.get('unavailable_reason'))
    samples = {(s['control_step'], s['substep_index']): s
               for s in m['geometry_transforms']['samples']}
    seen = set()
    for request, record in zip(requests, records):
        if type(request) is not dict or set(request) != {'geometry_id','control_step','substep_index'}:
            raise ValueError('exact derived request required')
        identity = tuple(request[k] for k in ('geometry_id','control_step','substep_index'))
        if identity in seen or any(record.get(k) != v for k,v in request.items()):
            raise ValueError('derived geometry identity/coverage differs')
        seen.add(identity)
        entry = catalog[request['geometry_id']]
        if 'analytic' in entry:
            raise ValueError('numeric vertex receipt does not support analytic planes')
        if not is_sha256(record.get('geometry_hash')) or record['geometry_hash'] != entry['geometry_hash']:
            raise ValueError('derived geometry catalog hash differs')
        step, sub = request['control_step'], request['substep_index']
        m = episode['episode_measurements']
        if (type(step) is not int or type(sub) is not int or not 0 <= step < len(episode['actions'])
                or not 0 <= sub < m['configured_substeps']):
            raise ValueError('derived geometry sample outside clock')
        sample = samples.get((step, sub))
        if sample is None or request['geometry_id'] not in [
                m['geometry_transforms']['geometry_ids'][i] for i in sample['geometry_indices']]:
            raise ValueError('derived geometry revision/sample unavailable')
        if record.get('time_s') != sample['time_s'] or record.get('geometry_source') != entry['geometry_source']:
            raise ValueError('derived geometry source/time differs')
        vertices = record.get('vertices_world_m')
        import math
        if (type(vertices) is not list or not vertices or len(vertices) != entry['arrays']['vertices_local']['shape'][0] or
                any(type(v) is not list or len(v) != 3 or
                    any(type(x) not in (int,float) or not math.isfinite(x) for x in v) for v in vertices)):
            raise ValueError('derived geometry requires finite numeric vertices')
    return receipt


def unavailable_conditions(value, contract, geometry_evidence=None):
    """After source validation, locate missing condition prerequisites.

    Only explicit responsibility enables this. Legacy contracts remain strict.
    Missing data never proves success; independent measured False survives.
    """
    if 'requirement_owners' not in contract:
        return {}
    catalog = validated_geometry_catalog(value)
    unavailable = {}
    for condition in contract['conditions']:
        missing = []
        for field in condition['evidence_fields']:
            parts = json.loads(field)
            if parts[0] == 'geometry':
                present = geometry_evidence is not None and any(parts ==
                    ['geometry',r['geometry_id'],str(r['control_step']),str(r['substep_index'])]
                    for r in geometry_evidence['records'])
            else:
                present = path_exists(value,field,geometry_catalog=catalog)
            if not present:
                missing.append(field)
        if missing:
            unavailable[condition['id']] = missing
    return unavailable
