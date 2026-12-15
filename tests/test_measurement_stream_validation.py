"""CPU encoding regressions; no physical or GPU acceptance claims."""
from copy import deepcopy
import json
import pytest
from datafarm.kernel import episode_measurements as measurements
from datafarm.kernel.schema import canonical_json_bytes, SchemaError
from test_binary_measurement_callers import fixture


@pytest.mark.parametrize("binary", [False, True])
def test_measurement_consumer_no_whole_bytes_and_unchanged_content(tmp_path, monkeypatch, binary):
    store, ep, raw = fixture(tmp_path, binary=binary)
    value = measurements.bind_measurements(ep, raw, store=store)
    before = canonical_json_bytes(value)
    with monkeypatch.context() as scoped:
        scoped.setattr(json.JSONEncoder, "encode", lambda *_: pytest.fail("whole-envelope bytes"))
        assert measurements.assert_measurements_valid(value, ep) is None
    assert canonical_json_bytes(value) == before


def test_stream_options_tokens_equal_public_bytes(monkeypatch):
    original = json.JSONEncoder
    observed = []
    class Encoder(original):
        def iterencode(self, value, _one_shot=False):
            assert not _one_shot
            for token in super().iterencode(value, _one_shot=_one_shot):
                observed.append(token)
                yield token
    value = {"unicode": "中文", "escaped": "line\n\\\"", "numbers": [1, 1.0, -0.0, True, None],
             "nested": {"z": [], "a": [{"x": 0.12345678901234568}]}}
    expected = canonical_json_bytes(value)
    monkeypatch.setattr(json, "JSONEncoder", Encoder)
    assert measurements._consume_canonical_json(value) is None
    assert "".join(observed).encode("utf-8") == expected


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"), object(), {"a": 1, 2: 3}])
def test_json_errors_match_public_encoding(bad):
    with pytest.raises(SchemaError): canonical_json_bytes({"extra": bad})
    with pytest.raises(SchemaError, match="value is not canonical JSON"):
        measurements._consume_canonical_json({"extra": bad})


def test_utf8_surrogate_rejected_like_byte_api():
    for function in (canonical_json_bytes, measurements._consume_canonical_json):
        with pytest.raises(SchemaError, match="surrogates not allowed"): function({"text": "\ud800"})


@pytest.mark.parametrize("extra", [{"extra": float("nan")}, {"password": "x"},
                                      {"extra": "C:/private/x"}, {"extra": {2: 1}}])
def test_portable_rules_not_bypassed(tmp_path, extra):
    store, ep, raw = fixture(tmp_path)
    value = measurements.bind_measurements(ep, raw, store=store)
    value.update(extra)
    with pytest.raises(SchemaError): measurements.assert_measurements_valid(value, ep)


def test_clock_and_source_checks_still_precede_encoding(tmp_path, monkeypatch):
    store, ep, raw = fixture(tmp_path)
    value = measurements.bind_measurements(ep, raw, store=store)
    monkeypatch.setattr(measurements, "_consume_canonical_json", lambda *_: pytest.fail("encoding before checks"))
    changed = deepcopy(value); changed["hard_substeps"][0]["time_s"] = 9
    with pytest.raises(ValueError, match="substep time"):
        measurements.assert_measurements_valid(changed, ep)
    changed = deepcopy(value); changed["source_episode_sha256"] = "wrong"
    with pytest.raises(ValueError, match="Episode digest"):
        measurements.assert_measurements_valid(changed, ep)


def test_large_numeric_stream_does_not_use_dumps(monkeypatch):
    value = {"vertices": [[i, -0.0, i / 1000] for i in range(20000)]}
    monkeypatch.setattr(json, "dumps", lambda *_args, **_kw: pytest.fail("joined JSON string"))
    assert measurements._consume_canonical_json(value) is None
