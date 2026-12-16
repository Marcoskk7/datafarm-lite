"""Streaming Judge hashes must preserve the existing canonical identities."""
import hashlib
import math

import pytest

from datafarm.judge import protocol


@pytest.mark.parametrize("value", [None, True, 1, -0.0, 1e-30,
    {"z": [1, None, True, {"unicode": "机器人é😀", "escape": "\n\t\\\""}],
     "a": {"floats": [1.0, -0.0, 1e100], "empty": []}},
    {"a": tuple(range(1000)), "b": "x" * 10000},
    {1: "one", 2: "two"}])
def test_streamed_canonical_identity(value):
    expected = protocol.canonical(value)
    assert b"".join(protocol.canonical_chunks(value)) == expected
    assert protocol.sha(value) == hashlib.sha256(expected).hexdigest()
    assert protocol.finite_tree(value) is None


@pytest.mark.parametrize("value", [math.nan, math.inf, -math.inf, {"nested": [math.nan]},
                                  {"object": object()}])
def test_nonfinite_and_nonjson_still_refused(value):
    with pytest.raises((ValueError, TypeError)):
        list(protocol.canonical_chunks(value))
    with pytest.raises(protocol.JudgeError, match="finite JSON"):
        protocol.finite_tree(value)


def test_hash_and_finite_check_do_not_materialize_canonical(monkeypatch):
    value = {"rows": [{"step": i, "reading": i / 10} for i in range(1000)]}
    expected = hashlib.sha256(protocol.canonical(value)).hexdigest()

    def forbidden(*args):
        pytest.fail("full canonical buffer allocated")

    monkeypatch.setattr(protocol, "canonical", forbidden)
    assert protocol.sha(value) == expected
    assert protocol.finite_tree(value) is None


def test_cyclic_input_remains_refused():
    value = []
    value.append(value)
    with pytest.raises(protocol.JudgeError):
        protocol.finite_tree(value)


@pytest.mark.parametrize("value", [{"a": 1, 2: 3}, {math.nan: "bad"},
                                  {math.inf: "bad"}, "\ud800"])
def test_invalid_keys_and_unicode_rejected_by_both_paths(value):
    with pytest.raises((ValueError, TypeError)):
        protocol.canonical(value)
    with pytest.raises((ValueError, TypeError)):
        protocol.sha(value)
    with pytest.raises(protocol.JudgeError):
        protocol.finite_tree(value)


def test_supported_nonstring_keys_keep_identity():
    value = {1: "one", 2.5: "two point five", False: "false"}
    assert b"".join(protocol.canonical_chunks(value)) == protocol.canonical(value)


def test_late_invalid_value_cannot_return_partial_hash():
    value = [{"step": i} for i in range(1000)] + [object()]
    with pytest.raises(TypeError):
        protocol.sha(value)
    with pytest.raises(protocol.JudgeError):
        protocol.finite_tree(value)


def test_cyclic_dictionary_remains_refused():
    value = {}
    value["self"] = value
    with pytest.raises(ValueError):
        protocol.sha(value)
    with pytest.raises(protocol.JudgeError):
        protocol.finite_tree(value)


def test_judge_reuses_kernel_encoder():
    from datafarm.kernel.io import iter_canonical_json_bytes
    assert protocol.canonical_chunks is iter_canonical_json_bytes


def test_shared_encoder_matches_existing_kernel_bytes():
    from datafarm.kernel.io import iter_canonical_json_bytes, canonical_json_bytes
    value = {"unicode": "机器人😀" * 40000, "rows": [1, -0.0, 1e-30, None]}
    assert b"".join(iter_canonical_json_bytes(value)) == canonical_json_bytes(value)
