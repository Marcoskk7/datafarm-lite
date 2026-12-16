"""Source-bound optional measurement envelope; absence never means safe geometry."""
from copy import deepcopy
from datafarm.kernel.io import sha256_json
from datafarm.kernel.measurement_transport import require_binding, KEY

PROFILE = "episode-measurements/3"


def _consume_canonical_json(value):
    """Validate/consume canonical UTF-8 without retaining whole-envelope bytes.

    Same JSON options as the public byte API. iterencode avoids joining the
    envelope; UTF-8 conversion is bounded to 64 Ki characters per chunk. A single
    JSON string token may still be large; this is not a total process-memory cap.
    Portable validation is independent and must precede this encoding check.
    """
    from datafarm.kernel.io import iter_canonical_json_bytes
    from datafarm.kernel.schema import SchemaError
    try:
        for _ in iter_canonical_json_bytes(value):
            pass
    except (TypeError, ValueError) as exc:
        raise SchemaError(f"value is not canonical JSON: {exc}") from exc


def episode_digest(episode):
    return sha256_json({k: v for k, v in episode.items() if k != "episode_measurements"})


def trace_digest(value):
    return sha256_json({k: value[k] for k in ("state_trace", "actions", "contacts", "events", "termination")})


def bind_measurements(episode, capture, *, store=None):
    """Bind current measurements, verifying static artifacts once at this boundary.

    The producer's capture remains owned by the caller. Metadata-only assertions
    never read files or reconstruct world vertices; binding verifies every static
    binary array with the same store used by the Episode.
    """
    require_binding(episode["setup"])
    from datafarm.kernel.measurement_geometry_codec import (
        BINARY_GEOMETRY_POLICY_KEY, require_binary_geometry_binding,
    )
    binary_limits = None
    if "geometry_catalog" in capture:
        binary_limits = require_binary_geometry_binding(episode["setup"])
        require_binary_geometry_binding(capture)
        if capture.get("effective_binary_geometry_limits") != binary_limits:
            raise ValueError("capture binary geometry policy snapshot differs from trusted context")
    value = {**deepcopy(capture), "trace_sha256": trace_digest(episode),
             "profile": PROFILE, "source_episode_sha256": episode_digest(episode),
             "source_binding": {k: deepcopy(episode["setup"][k]) for k in
                                ("episode_id", "scene_ref", "asset_refs", "runtime_ref", "source_sha256")}}
    if KEY in episode["setup"]:
        value["source_binding"][KEY] = episode["setup"][KEY]
    if binary_limits is not None:
        value["source_binding"][BINARY_GEOMETRY_POLICY_KEY] = episode["setup"][BINARY_GEOMETRY_POLICY_KEY]
        value["effective_binary_geometry_limits"] = binary_limits
    _validate_measurements(value, episode)
    if "geometry_catalog" in value:
        if store is None:
            raise ValueError("binary geometry binding requires the Episode artifact store")
        from datafarm.kernel.measurement_geometry_codec import (
            validate_binary_geometry_stream,
        )
        catalog = value["geometry_catalog"]
        validate_binary_geometry_stream(store, catalog, value["geometry_transforms"],
            **_geometry_clock(value, len(episode["actions"]), episode["setup"]["control_dt_s"]))
    return value


def _geometry_clock(value, action_count, dt):
    from datafarm.kernel.measurement_geometry_codec import current_binary_geometry_limits
    return {"action_count": action_count, "substeps": value["configured_substeps"],
            "control_dt_s": dt, "coverage": value["coverage"],
            "unavailable_reason": value.get("unavailable_reason"),
            "limits": current_binary_geometry_limits()}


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
    if "geometry_catalog" in value:
        from datafarm.kernel.measurement_geometry_codec import (
            BINARY_GEOMETRY_POLICY_KEY, require_binary_geometry_binding,
        )
        require_binary_geometry_binding(episode["setup"])
        expected[BINARY_GEOMETRY_POLICY_KEY] = episode["setup"][BINARY_GEOMETRY_POLICY_KEY]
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
    _validate_geometry_metadata(value, rows, action_count, dt)
    _consume_canonical_json(value)


def _validate_geometry_metadata(value, rows, action_count, dt):
    from datafarm.kernel.measurement_geometry_codec import (
        BINARY_GEOMETRY_SCHEMA, BINARY_GEOMETRY_SOURCES, validate_binary_transform_metadata,
    )
    if any(k in value for k in ("geometry_encoding", "geometry_codec", "$geometry_ref")):
        raise ValueError("current measurements require binary geometry, not JSON geometry encoding")
    fields = {"geometry_catalog", "geometry_transforms", "geometry_unavailable"}
    present = fields.intersection(value)
    if not present:
        # CPU-only measurements need not contain a geometry capture at all.
        return
    if present != fields:
        raise ValueError("binary geometry requires catalog, transforms and unavailable diagnostics")
    from datafarm.kernel.measurement_geometry_codec import require_binary_geometry_binding
    limits = require_binary_geometry_binding(value.get("source_binding", {}))
    require_binary_geometry_binding(value)
    if value.get("effective_binary_geometry_limits") != limits:
        raise ValueError("effective binary geometry policy snapshot differs from trusted context")
    catalog, transforms, unavailable = (value[k] for k in
                                        ("geometry_catalog", "geometry_transforms", "geometry_unavailable"))
    if (type(catalog) is not dict or set(catalog) != {"schema", "entries"}
            or catalog["schema"] != BINARY_GEOMETRY_SCHEMA or type(catalog["entries"]) is not dict):
        raise ValueError("current binary geometry catalog required")
    validate_binary_transform_metadata(catalog, transforms,
        **_geometry_clock(value, action_count, dt))
    samples = transforms["samples"]
    if len(samples) != len(rows):
        raise ValueError("geometry transform/substep coverage differs")
    clocks = {}
    for row, transform in zip(rows, samples):
        clock = tuple(row[k] for k in ("control_step", "substep_index", "time_s"))
        if type(transform) is not dict or tuple(transform.get(k) for k in
                ("control_step", "substep_index", "time_s")) != clock:
            raise ValueError("geometry transform/substep clock differs")
        clocks[clock] = row
    if type(unavailable) is not list:
        raise ValueError("geometry unavailable diagnostics required")
    for item in unavailable:
        if (type(item) is not dict or item.get("availability") != "unavailable"
                or not isinstance(item.get("reason_code"), str) or not item["reason_code"].strip()
                or item.get("geometry_source") not in BINARY_GEOMETRY_SOURCES
                or type(item.get("source_mapping")) is not dict):
            raise ValueError("explicit geometry unavailable source/mapping/reason required")
        clock = tuple(item.get(k) for k in ("control_step", "substep_index", "time_s"))
        if clock not in clocks:
            raise ValueError("geometry unavailable clock differs")
    if value["coverage"] == "complete" and any(
            not all(source in row for source in BINARY_GEOMETRY_SOURCES) for row in rows):
        raise ValueError("complete binary substeps require all geometry source channels")
    if value["coverage"] == "complete" and unavailable:
        raise ValueError("unavailable geometry cannot claim complete coverage")
    _validate_geometry_channel_coverage(value, rows, transforms, unavailable, catalog["entries"])


def _validate_geometry_channel_coverage(value, rows, transforms, unavailable, entries):
    """Cross-check per-source evidence, including explicit missing-shape diagnostics.

    Partial permits gaps, not contradictory available evidence or anonymous shape
    loss. A whole missing channel uses its explicit source-level diagnostic;
    known unavailable shapes must each retain their own source mapping/reason.
    Partial discovery is chronological; complete coverage still checks the full
    catalog at every sample.
    """
    from datafarm.kernel.measurement_geometry_codec import BINARY_GEOMETRY_SOURCES
    def diagnostic_matches(diagnostic, source, mapping, clock, *, gid=None):
        return (diagnostic.get("geometry_source") == source
                and tuple(diagnostic.get(k) for k in ("control_step", "substep_index", "time_s")) == clock
                and diagnostic.get("source_mapping") == mapping
                and (gid is None or diagnostic.get("geometry_id") == gid))
    from datafarm.kernel.io import sha256_json
    identities = {sha256_json({"source": entry["geometry_source"], "mapping": entry["source_identity"]}): entry
                  for entry in entries.values()}
    known = set(identities) if value["coverage"] == "complete" else set()
    record_offset = 0
    for row, transform in zip(rows, transforms["samples"]):
        clock = tuple(row[k] for k in ("control_step", "substep_index", "time_s"))
        available = {}
        missing_sources = set()
        for source in BINARY_GEOMETRY_SOURCES:
            channel = row.get(source)
            if channel is None:
                if not any(diagnostic_matches(d, source, {}, clock) for d in unavailable):
                    raise ValueError("missing geometry source channel diagnostic")
                missing_sources.add(source)
                continue
            if type(channel) is not dict or type(channel.get("shapes")) is not list:
                raise ValueError("geometry source channel requires explicit shape records")
            shapes = channel["shapes"]
            if value["coverage"] == "complete" and (
                    channel.get("availability") != "available" or channel.get("coverage") != "complete" or not shapes):
                raise ValueError("partial/unavailable geometry channel cannot claim complete coverage")
            if not shapes or channel.get("availability") == "unavailable" or channel.get("coverage") != "complete":
                if not any(diagnostic_matches(d, source, {}, clock) for d in unavailable):
                    raise ValueError("partial geometry source channel requires diagnostic")
            if channel.get("availability") == "unavailable" and not shapes:
                missing_sources.add(source)
            for shape in shapes:
                if type(shape) is not dict:
                    raise ValueError("explicit geometry shape required")
                if shape.get("availability") == "available":
                    gid = shape.get("geometry_id")
                    if gid not in entries or entries[gid]["geometry_source"] != source or gid in available:
                        raise ValueError("available geometry shape source/identity differs")
                    if "body_pose" in shape or "shape_transform" in shape:
                        raise ValueError("binary shape channels must not duplicate transform matrices")
                    expected = {"geometry_id": gid, "source_mapping": shape.get("source_mapping")}
                    if expected["source_mapping"] != entries[gid]["source_identity"]:
                        raise ValueError("available geometry shape source mapping differs")
                    available[gid] = expected
                elif shape.get("availability") == "unavailable":
                    mapping = shape.get("source_mapping")
                    if (shape.get("geometry_source") != source or type(mapping) is not dict or not mapping
                            or not isinstance(shape.get("reason_code"), str) or not shape["reason_code"].strip()):
                        raise ValueError("unavailable geometry shape requires concrete source mapping/reason")
                    if not any(diagnostic_matches(d, source, mapping, clock, gid=shape.get("geometry_id"))
                               and d.get("reason_code") == shape["reason_code"] for d in unavailable):
                        raise ValueError("missing per-shape geometry diagnostic")
                else:
                    raise ValueError("explicit geometry shape availability required")
        # Historical revisions share one source identity. Partial captures learn
        # identities from evidence, not from the final (possibly later) catalog.
        # Whole-source failures are unknown; shape loss in a present channel still
        # needs a concrete diagnostic.
        present = {sha256_json({"source": entries[gid]["geometry_source"], "mapping": shape["source_mapping"]})
                   for gid, shape in available.items()}
        known.update(present)
        known.update(sha256_json({"source": d["geometry_source"], "mapping": d["source_mapping"]})
                     for d in unavailable
                     if tuple(d.get(k) for k in ("control_step", "substep_index", "time_s")) == clock
                     and d["source_mapping"])
        for identity in known.intersection(identities):
            entry = identities[identity]
            if (entry["geometry_source"] not in missing_sources
                    and identity not in present and not any(diagnostic_matches(
                    d, entry["geometry_source"], entry["source_identity"], clock) for d in unavailable)):
                raise ValueError("missing known geometry shape requires concrete diagnostic")
        actual = [transforms["geometry_ids"][i] for i in transform["geometry_indices"]]
        if len(actual) != len(available) or set(actual) != set(available):
            raise ValueError("available geometry channel/transform coverage differs")
        for index, gid in enumerate(actual):
            source = entries[gid]["geometry_source"]
            shape = next(s for s in row[source]["shapes"]
                         if s.get("availability") == "available" and s.get("geometry_id") == gid)
            if "transform_record_index" in shape and (
                    type(shape["transform_record_index"]) is not int
                    or shape["transform_record_index"] != record_offset + index):
                raise ValueError("available geometry transform record index differs")
        record_offset += len(actual)
