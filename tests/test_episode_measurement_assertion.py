"""Regression for discarded measurement copies; software evidence, not physics."""
from copy import deepcopy

import pytest

from datafarm.expert import episode as episodes
from datafarm.kernel import episode_measurements as measurements
from datafarm.kernel import measurement_geometry_codec as codec
from datafarm.kernel.io import canonical_json_bytes
from test_episode_measurements_v1 import episode, capture


def measured_episode(compact=False):
    value = episode()
    raw = capture()
    for row in raw["hard_substeps"]:
        row["cooked_geometry"] = {"vertices_world_m": [[i, -0.0, 0.12345678901234568] for i in range(32)]}
    value["episode_measurements"] = measurements.bind_measurements(value, raw, compact_geometry=compact)
    return value


@pytest.mark.parametrize("compact", [False, True])
def test_assertion_no_copy_no_mutation_and_canonical_check(monkeypatch, compact):
    value = measured_episode(compact); before = canonical_json_bytes(value)
    calls = []
    canonical = measurements._consume_canonical_json
    def checked(item):
        calls.append(item)
        return canonical(item)
    monkeypatch.setattr(measurements, "_consume_canonical_json", checked)
    monkeypatch.setattr(measurements, "deepcopy", lambda _: pytest.fail("discarded measurement copy"))
    assert measurements.assert_measurements_valid(value["episode_measurements"], value) is None
    assert calls == [value["episode_measurements"]]
    assert canonical_json_bytes(value) == before


@pytest.mark.parametrize("compact", [False, True])
def test_episode_uses_assertion_but_public_outputs_remain_detached(monkeypatch, compact):
    value = measured_episode(compact); before = canonical_json_bytes(value)
    public_result = measurements.validate_measurements(value["episode_measurements"], value)
    assert public_result is not value["episode_measurements"]
    public_result["hard_substeps"][0]["joints"]["changed"] = [1]
    assert canonical_json_bytes(value) == before
    calls = []
    assertion = measurements.assert_measurements_valid
    def checked(item, source):
        calls.append((item, source))
        return assertion(item, source)
    monkeypatch.setattr(measurements, "assert_measurements_valid", checked)
    monkeypatch.setattr(measurements, "validate_measurements", lambda *_: pytest.fail("public measurement copy discarded"))
    monkeypatch.setattr(measurements, "deepcopy", lambda _: pytest.fail("measurement module copied envelope"))
    result = episodes.validate_episode(value)
    assert len(calls) == 1 and calls[0][0] is value["episode_measurements"] and calls[0][1] is value
    assert canonical_json_bytes(result) == before and result is not value
    result["episode_measurements"]["hard_substeps"][0]["joints"]["changed"] = [2]
    result["setup"]["asset_refs"].clear()
    result["state_trace"][0]["entities"]["object.a"]["position_m"][0] += 1
    assert canonical_json_bytes(value) == before
    value["episode_measurements"]["hard_substeps"][1]["joints"]["source_changed"] = [3]
    assert "source_changed" not in result["episode_measurements"]["hard_substeps"][1]["joints"]


@pytest.mark.parametrize("field", ["source_episode_sha256", "trace_sha256", "source_binding"])
@pytest.mark.parametrize("compact", [False, True])
def test_source_binding_failures_match_public_validation_and_do_not_mutate(field, compact):
    value = measured_episode(compact)
    raw = codec.expand_geometry(value["episode_measurements"])
    raw[field] = "wrong"
    value["episode_measurements"] = codec.compress_geometry(raw) if compact else raw
    before = canonical_json_bytes(value)
    messages = []
    for check in (lambda: measurements.assert_measurements_valid(value["episode_measurements"], value),
                  lambda: measurements.validate_measurements(value["episode_measurements"], value),
                  lambda: episodes.validate_episode(value)):
        with pytest.raises(ValueError) as error: check()
        messages.append(str(error.value))
        assert canonical_json_bytes(value) == before
    assert messages[0] == messages[1] == messages[2]


@pytest.mark.parametrize("mutation", ["unknown_encoding", "unresolved", "catalog_digest", "expanded_digest", "cap"])
def test_malformed_compact_geometry_rejected_before_public_copy(monkeypatch, mutation):
    value = measured_episode(True); m = value["episode_measurements"]
    if mutation == "unknown_encoding": m[codec.ENCODING_KEY] = "unknown/1"
    elif mutation == "unresolved": m["hard_substeps"][0]["cooked_geometry"] = {codec.REF_KEY: "f" * 64}
    elif mutation == "catalog_digest": m[codec.CATALOG_KEY][next(iter(m[codec.CATALOG_KEY]))] = ["changed"]
    elif mutation == "expanded_digest": m[codec.SEAL_KEY]["expanded_sha256"] = "f" * 64
    elif mutation == "cap": monkeypatch.setattr(codec, "MAX_EXPANDED_BYTES", 1)
    before = canonical_json_bytes(value)
    monkeypatch.setattr(measurements, "deepcopy", lambda _: pytest.fail("copy before rejection"))
    for check in (lambda: measurements.assert_measurements_valid(m, value),
                  lambda: measurements.validate_measurements(m, value),
                  lambda: episodes.validate_episode(value)):
        with pytest.raises(ValueError): check()
        assert canonical_json_bytes(value) == before


@pytest.mark.parametrize("mutation", ["clock", "coverage", "canonical"])
def test_assertion_retains_clock_coverage_and_portability(mutation):
    value = measured_episode(); m = value["episode_measurements"]
    if mutation == "clock": m["hard_substeps"][0]["time_s"] = 123
    elif mutation == "coverage": m["hard_substeps"].pop()
    elif mutation == "canonical": m["extra"] = {"secret": "redacted"}
    before = deepcopy(value)
    for check in (lambda: measurements.assert_measurements_valid(m, value),
                  lambda: episodes.validate_episode(value)):
        with pytest.raises(ValueError): check()
        assert value == before
