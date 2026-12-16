"""CPU Episode validation/snapshot regressions, not physical acceptance."""
from copy import deepcopy
import json
import pytest
from datafarm.expert import episode as episodes
from datafarm.kernel.schema import canonical_json_bytes, SchemaError
from datafarm.kernel.io import sha256_json
from test_episode_measurement_assertion import measured_episode
from b_contract_fixtures import recorder


@pytest.mark.parametrize("binary", [False, True])
def test_public_validation_exact_detached_and_no_tail_bytes(tmp_path, monkeypatch, binary):
    value = measured_episode(tmp_path, binary=binary)
    before = canonical_json_bytes(value); digest = sha256_json(value)
    calls = []; copies = []
    consume = episodes._consume_canonical_json; copy = episodes.deepcopy
    def checked(item): calls.append(item); return consume(item)
    def copied(item): copies.append(item); return copy(item)
    monkeypatch.setattr(episodes, "canonical_json_bytes", lambda *_: pytest.fail("whole Episode tail bytes"))
    monkeypatch.setattr(episodes, "_consume_canonical_json", checked)
    monkeypatch.setattr(episodes, "deepcopy", copied)
    result = episodes.validate_episode(value)
    assert len(calls) == 1 and calls[0] is value
    assert len(copies) == 1 and copies[0] is value
    assert result is not value and canonical_json_bytes(result) == before
    assert sha256_json(result) == digest
    result["state_trace"][0]["entities"]["object.a"]["position_m"][0] += 1
    result["actions"][0]["requested_joint_targets"]["new"] = 1
    result["episode_measurements"]["hard_substeps"][0]["joints"]["new"] = [1]
    assert canonical_json_bytes(value) == before
    saved = canonical_json_bytes(result)
    value["state_trace"][0]["entities"]["robot"]["position_m"][0] += 2
    value["actions"][0]["applied_joint_targets"]["input"] = 2
    value["episode_measurements"]["hard_substeps"][1]["joints"]["input"] = [2]
    assert canonical_json_bytes(result) == saved


@pytest.mark.parametrize("binary", [False, True])
def test_document_retains_detached_snapshot(tmp_path, monkeypatch, binary):
    value = measured_episode(tmp_path, binary=binary); before = canonical_json_bytes(value)
    r = recorder()
    monkeypatch.setattr(episodes, "canonical_json_bytes", lambda *_: pytest.fail("tail encoding"))
    document = r.document(value, created_at="2026-11-17T00:00:00Z")
    assert document.payload is not value and canonical_json_bytes(document.payload) == before
    value["actions"][0]["requested_joint_targets"]["input"] = 1
    value["episode_measurements"]["hard_substeps"][0]["joints"]["input"] = [1]
    assert canonical_json_bytes(document.payload) == before
    source_after = canonical_json_bytes(value)
    document.payload["setup"]["asset_refs"].clear()
    document.payload["episode_measurements"]["hard_substeps"][1]["joints"]["output"] = [2]
    assert canonical_json_bytes(value) == source_after


def test_stream_tokens_match_byte_api(monkeypatch):
    value = {"unicode": "\u4e2d\u6587\U0001f600", "escaped": "line\n\\\"",
             "numeric": [1, 1.0, -0.0, True, None], "nested": {"z": [], "a": {}}}
    expected = canonical_json_bytes(value)
    original = json.JSONEncoder; tokens = []
    class Encoder(original):
        def encode(self, *_): pytest.fail("whole string encoding")
        def iterencode(self, item, _one_shot=False):
            assert not _one_shot
            for token in super().iterencode(item, _one_shot=_one_shot):
                tokens.append(token); yield token
    monkeypatch.setattr(json, "JSONEncoder", Encoder)
    monkeypatch.setattr(json, "dumps", lambda *a, **kw: pytest.fail("whole dumps"))
    assert episodes._consume_canonical_json(value) is None
    assert "".join(tokens).encode("utf-8") == expected


@pytest.mark.parametrize("extra", [{"extra": float("nan")}, {"extra": float("inf")},
    {"extra": object()}, {2: 1}, {"password": "x"}, {"extra": "C:/private/x"},
    {"extra": "\ud800"}])
def test_invalid_episode_still_rejected(tmp_path, extra):
    value = measured_episode(tmp_path); value.pop("episode_measurements"); value.update(extra)
    with pytest.raises(SchemaError): episodes.validate_episode(value)


@pytest.mark.parametrize("field", ["source", "clock", "termination"])
def test_validation_order_before_stream(tmp_path, monkeypatch, field):
    value = measured_episode(tmp_path)
    if field == "source": value["episode_measurements"]["source_episode_sha256"] = "wrong"
    elif field == "clock": value["actions"][0]["control_step"] = 9
    else: value["termination"]["status"] = "invalid"
    monkeypatch.setattr(episodes, "_consume_canonical_json", lambda *_: pytest.fail("stream before checks"))
    with pytest.raises(ValueError): episodes.validate_episode(value)


def test_large_numeric_stream_no_dumps(monkeypatch):
    value = {"vertices": [[i, -0.0, i/1000] for i in range(20000)]}
    monkeypatch.setattr(json, "dumps", lambda *a, **kw: pytest.fail("whole dumps"))
    assert episodes._consume_canonical_json(value) is None
