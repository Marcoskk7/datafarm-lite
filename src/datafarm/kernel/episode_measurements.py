"""Source-bound optional measurement envelope; absence never means safe geometry."""
from copy import deepcopy
from datafarm.kernel.io import sha256_json
from datafarm.kernel.schema import canonical_json_bytes
from datafarm.kernel.measurement_transport import current_limits, require_binding, KEY

PROFILE = "episode-measurements/1"


def _consume_canonical_json(value):
    """Validate/consume canonical UTF-8 without retaining whole-envelope bytes.

    Same JSON options as the public byte API. iterencode avoids joining the
    envelope; UTF-8 conversion is bounded to 64 Ki characters per chunk. A single
    JSON string token may still be large; this is not a total process-memory cap.
    Portable validation is independent and must precede this encoding check.
    """
    import json
    from datafarm.kernel.schema import SchemaError
    encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"),
                               ensure_ascii=False, allow_nan=False)
    try:
        for token in encoder.iterencode(value):
            for start in range(0, len(token), 65536):
                token[start:start + 65536].encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise SchemaError(f"value is not canonical JSON: {exc}") from exc


def episode_digest(episode):
    return sha256_json({k: v for k, v in episode.items() if k != "episode_measurements"})


def trace_digest(value):
    return sha256_json({k: value[k] for k in ("state_trace", "actions", "contacts", "events", "termination")})


def bind_measurements(episode, capture, *, compact_geometry=False):
    require_binding(episode["setup"])
    if type(compact_geometry) is not bool:
        raise ValueError("explicit compact geometry option required")
    # Detach the compact representation, not a redundant full geometry copy.
    # Binding is included in the codec's expanded seal below.
    value = {**(capture if compact_geometry else deepcopy(capture)), "trace_sha256": trace_digest(episode), "profile": PROFILE, "source_episode_sha256": episode_digest(episode),
             "source_binding": {k: deepcopy(episode["setup"][k]) for k in
                                ("episode_id", "scene_ref", "asset_refs", "runtime_ref", "source_sha256")}}
    if KEY in episode["setup"]:
        value["source_binding"][KEY] = episode["setup"][KEY]
    if compact_geometry:
        from datafarm.kernel.measurement_geometry_codec import compress_geometry
        value = compress_geometry(value, limits=current_limits())
    _validate_measurements(value, episode)
    return value


def assert_measurements_valid(value, episode):
    """Internal assertion-style check; return None without a detached copy.

    Performs the same source, trace, clock, coverage, geometry codec, cap and
    portable canonical checks as validate_measurements. Never mutates either
    input. For callers that discard validation's result, not a public copy API.
    """
    _validate_measurements(value, episode)


def validate_measurements(value, episode):
    assert_measurements_valid(value, episode)
    return deepcopy(value)


def _validate_measurements(value, episode):
    """Validate without copying an already detached bound envelope."""
    require_binding(episode["setup"])
    if value.get("profile") != PROFILE or value.get("source_episode_sha256") != episode_digest(episode):
        raise ValueError("measurement Episode digest differs")
    if value.get("trace_sha256") != trace_digest(episode):
        raise ValueError("measurement trace digest differs")
    expected = {k: episode["setup"][k] for k in
                ("episode_id", "scene_ref", "asset_refs", "runtime_ref", "source_sha256")}
    if KEY in episode["setup"]:
        expected[KEY] = episode["setup"][KEY]
    if value.get("source_binding") != expected:
        raise ValueError("measurement source binding differs")
    validate_sample_clock(value, len(episode["actions"]), episode["setup"]["control_dt_s"])


def has_geometry_codec(value):
    """Find reserved codec markers, including stripped-header references."""
    if isinstance(value, dict):
        if any(k in value for k in ("geometry_encoding", "geometry_catalog", "geometry_codec", "$geometry_ref")):
            return True
        return any(has_geometry_codec(v) for v in value.values() if isinstance(v, (dict, list)))
    if isinstance(value, list):
        if all(type(v) not in (dict, list) for v in value):
            return False
        if all(type(row) is list and all(type(v) not in (dict, list) for v in row) for row in value):
            return False
        return any(has_geometry_codec(v) for v in value if isinstance(v, (dict, list)))
    return False


def validate_sample_clock(value, action_count, dt):
    require_binding(value.get("source_binding", {}))
    if value.get("units") != {"length": "m", "angle": "rad", "time": "s"}:
        raise ValueError("measurement units differ")
    count = value.get("configured_substeps")
    if type(count) is not int or count <= 0:
        raise ValueError("positive substep count required")
    rows = value.get("hard_substeps")
    if not isinstance(rows, list):
        raise ValueError("substep rows required")
    import math
    if type(dt) not in (int,float) or not math.isfinite(dt) or dt <= 0:
        raise ValueError('positive finite measurement dt required')
    previous = -1
    for i, row in enumerate(rows):
        step, sub = row.get("control_step"), row.get("substep_index")
        if type(step) is not int or type(sub) is not int or step < 0 or not 0 <= sub < count:
            raise ValueError("substep clock gap")
        absolute = step * count + sub
        if absolute <= previous or (value.get("coverage") == "complete" and absolute != i):
            raise ValueError("substep clock gap")
        previous = absolute
        if type(row.get("time_s")) not in (int,float) or not math.isfinite(row["time_s"]):
            raise ValueError('finite substep time required')
        if abs(row["time_s"] - (step + (sub + 1) / count) * dt) > 1e-10:
            raise ValueError("substep time differs")
        if row.get("sampling") != "post_solver_step":
            raise ValueError("actual solver sampling required")
    expected_count = action_count * count
    if previous >= expected_count or len(rows) > expected_count or (value.get("coverage") == "complete" and len(rows) != expected_count):
        raise ValueError("substep coverage differs")
    if value.get("coverage") == "complete" and any(r.get("availability") == "unavailable" for r in rows):
        raise ValueError("unavailable substeps cannot claim complete coverage")
    if value.get("coverage") not in ("complete", "partial", "unavailable"):
        raise ValueError("explicit measurement coverage required")
    if value["coverage"] != "complete" and not value.get("unavailable_reason"):
        raise ValueError("missing measurement reason required")
    if value.get("coverage") == "complete" and any(not all(k in r for k in ("contacts", "joints", "body_com_world_m", "cooked_geometry")) for r in rows):
        raise ValueError("complete substeps require actual measurement channels")
    if value.get("geometry_sample_semantics") == "index into immutable hard_substeps; no duplicated geometry payload":
        samples = value.get("geometry_samples")
        if not isinstance(samples,list) or len(samples)!=len(rows):
            raise ValueError("geometry row index coverage differs")
        for i,sample in enumerate(samples):
            if sample.get("hard_substep_row")!=i or any(sample.get(k)!=rows[i].get(k) for k in ("control_step","substep_index","time_s")):
                raise ValueError("geometry row index binding differs")
    from datafarm.kernel.schema import _validate_portable_value
    _validate_portable_value(value)
    from datafarm.kernel.measurement_geometry_codec import validate_geometry_encoding
    validate_geometry_encoding(value, limits=current_limits())
    _consume_canonical_json(value)
