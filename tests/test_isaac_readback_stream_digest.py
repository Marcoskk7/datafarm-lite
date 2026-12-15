"""CPU readback digest regressions; no GPU/data-production qualification."""
from copy import deepcopy
import json
import pytest
from datafarm.kernel.io import sha256_json
from test_isaac_qualification_contract import runner, quality_readback_fixture


@pytest.mark.parametrize("value", [
    {}, {"z": [1, 1.0, -0.0, True, None], "a": {"b": []}},
    {"unicode": "\u4e2d\u6587\U0001f600", "escaped": "line\n\\\""},
    {"text": "\u4e2d" * 70000},
])
def test_digest_equals_original_and_input_unchanged(value):
    before = deepcopy(value)
    assert runner._stream_episode_digest(value) == sha256_json(value)
    assert value == before


@pytest.mark.parametrize("value,error", [
    ({"x": float("nan")}, ValueError), ({"x": float("inf")}, ValueError),
    ({"x": object()}, TypeError), ({"a": 1, 2: 3}, TypeError),
    ({"a": list(range(20000)), "z": "\ud800"}, UnicodeEncodeError),
])
def test_invalid_rules_and_tail_match_original(value, error):
    with pytest.raises(error): sha256_json(value)
    with pytest.raises(error): runner._stream_episode_digest(value)


def test_no_whole_bytes_or_oneshot_encoding(monkeypatch):
    value = {"vertices": [[i, -0.0, i / 1000] for i in range(20000)]}
    expected = sha256_json(value)
    original = json.JSONEncoder
    class Encoder(original):
        def encode(self, *_): pytest.fail("whole encode")
        def iterencode(self, item, _one_shot=False):
            assert _one_shot is False
            yield from super().iterencode(item, _one_shot=_one_shot)
    monkeypatch.setattr(json, "JSONEncoder", Encoder)
    monkeypatch.setattr(json, "dumps", lambda *a, **kw: pytest.fail("whole dumps"))
    assert runner._stream_episode_digest(value) == expected


def test_readback_uses_stream_only_for_two_whole_sources(tmp_path, monkeypatch):
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path)
    calls=[]; stream=runner._stream_episode_digest; original=runner.sha256_json
    def digest(value): calls.append(value); return stream(value)
    def small_only(value):
        assert "state_trace" not in value, "whole Episode sha256_json"
        return original(value)
    monkeypatch.setattr(runner, "_stream_episode_digest", digest)
    monkeypatch.setattr(runner, "sha256_json", small_only)
    result = runner.readback(path, episode, **kwargs)
    assert result["status"] == "READ_BACK"
    assert len(calls) == 2 and calls[1] is episode
    assert calls[0] == episode


@pytest.mark.parametrize("field", ["action", "state", "metadata"])
def test_external_source_mutations_still_rejected(tmp_path, field):
    path, episode, kwargs, _ = quality_readback_fixture(tmp_path)
    altered = deepcopy(episode)
    if field == "action": altered["actions"][0]["applied_joint_targets"]["changed"] = 1
    elif field == "state": altered["state_trace"][0]["entities"]["object.a"]["position_m"][0] += .01
    else: altered["extra"] = {"numeric": -0.0}
    with pytest.raises(ValueError, match="HDF5 external Episode source mismatch"):
        runner.readback(path, altered, **kwargs)


def test_circular_input_matches_original_rejection():
    value = {"nested": []}
    value["nested"].append(value)
    for digest in (sha256_json, runner._stream_episode_digest):
        with pytest.raises(ValueError, match="Circular reference detected"):
            digest(value)


@pytest.mark.parametrize("compact", [False, True])
def test_measurement_payload_mutations_change_exact_digest(tmp_path, compact):
    # Actual repository measurement envelope fixtures, not a physical run.
    from test_episode_measurement_assertion import measured_episode
    value = measured_episode(tmp_path, binary=compact)
    before = sha256_json(value)
    assert runner._stream_episode_digest(value) == before
    altered = deepcopy(value)
    altered["episode_measurements"]["hard_substeps"][0]["joints"]["changed"] = [-0.0, 1.0]
    assert runner._stream_episode_digest(altered) == sha256_json(altered)
    assert runner._stream_episode_digest(altered) != before
    assert runner._stream_episode_digest(value) == before
