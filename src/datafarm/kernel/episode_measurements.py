"""Source-bound optional measurement envelope; absence never means safe geometry."""
from copy import deepcopy
from datafarm.kernel.io import sha256_json
from datafarm.kernel.schema import canonical_json_bytes

PROFILE = "episode-measurements/1"


def episode_digest(episode):
    return sha256_json({k: v for k, v in episode.items() if k != "episode_measurements"})


def trace_digest(value):
    return sha256_json({k: value[k] for k in ("state_trace", "actions", "contacts", "events", "termination")})


def bind_measurements(episode, capture):
    value = {**deepcopy(capture), "trace_sha256": trace_digest(episode), "profile": PROFILE, "source_episode_sha256": episode_digest(episode),
             "source_binding": {k: deepcopy(episode["setup"][k]) for k in
                                ("episode_id", "scene_ref", "asset_refs", "runtime_ref", "source_sha256")}}
    validate_measurements(value, episode)
    return value


def validate_measurements(value, episode):
    if value.get("profile") != PROFILE or value.get("source_episode_sha256") != episode_digest(episode):
        raise ValueError("measurement Episode digest differs")
    if value.get("trace_sha256") != trace_digest(episode):
        raise ValueError("measurement trace digest differs")
    expected = {k: episode["setup"][k] for k in
                ("episode_id", "scene_ref", "asset_refs", "runtime_ref", "source_sha256")}
    if value.get("source_binding") != expected:
        raise ValueError("measurement source binding differs")
    validate_sample_clock(value, len(episode["actions"]), episode["setup"]["control_dt_s"])
    canonical_json_bytes(value)
    return deepcopy(value)


def validate_sample_clock(value, action_count, dt):
    if value.get("units") != {"length": "m", "angle": "rad", "time": "s"}:
        raise ValueError("measurement units differ")
    count = value.get("configured_substeps")
    if type(count) is not int or count <= 0:
        raise ValueError("positive substep count required")
    rows = value.get("hard_substeps")
    if not isinstance(rows, list):
        raise ValueError("substep rows required")
    previous = -1
    for i, row in enumerate(rows):
        step, sub = row.get("control_step"), row.get("substep_index")
        if type(step) is not int or type(sub) is not int or step < 0 or not 0 <= sub < count:
            raise ValueError("substep clock gap")
        absolute = step * count + sub
        if absolute <= previous or (value.get("coverage") == "complete" and absolute != i):
            raise ValueError("substep clock gap")
        previous = absolute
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
    canonical_json_bytes(value)
