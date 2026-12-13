"""Bounded CPU transport policies, not simulation or physical acceptance."""
from copy import deepcopy
import hashlib
import json

import pytest
from datafarm.kernel import measurement_geometry_codec as codec


def policy(**changes):
    return {**codec.validate_transport_limits(), **changes}


def raw():
    vertices = [[i, -0.0, 1.5] for i in range(32)]
    return {"source_geometry": {"meshes": [deepcopy(vertices) for _ in range(4)]}}


def test_defaults_runtime_constants_and_digest(monkeypatch):
    monkeypatch.setattr(codec, "MAX_NODES", 7)
    assert codec.validate_transport_limits()["max_nodes"] == 7
    expected = policy()
    digest = hashlib.sha256(json.dumps(expected, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert codec.transport_limits_digest() == digest
    explicit = policy(max_nodes=1000)
    checked = codec.validate_transport_limits(explicit)
    checked["max_nodes"] = 1
    assert explicit["max_nodes"] == 1000
    assert codec.transport_limits_digest(explicit) != digest


@pytest.mark.parametrize("key,constant,small", [
    ("max_nodes", "MAX_NODES", 20),
    ("max_input_bytes", "MAX_INPUT_BYTES", 30),
    ("max_expanded_bytes", "MAX_EXPANDED_BYTES", 30),
])
def test_default_rejection_explicit_pass_all_entries(monkeypatch, key, constant, small):
    value = raw()
    limits = policy()
    monkeypatch.setattr(codec, constant, small)
    with pytest.raises(ValueError, match="cap"):
        codec.compress_geometry(value)
    compact = codec.compress_geometry(value, limits=limits)
    for item in (value, compact):
        for function in (codec.compress_geometry, codec.validate_geometry_encoding,
                         codec.expand_geometry, codec.is_compact_geometry,
                         codec.logical_geometry_view, codec.consume_geometry):
            with pytest.raises(ValueError, match="cap"):
                function(deepcopy(item))
            result = function(deepcopy(item), limits=limits)
            if function in (codec.expand_geometry, codec.logical_geometry_view, codec.consume_geometry):
                assert result == value


@pytest.mark.parametrize("limits", [None])
def test_wire_header_and_seal_unchanged(limits):
    value = raw()
    original = codec.compress_geometry(value)
    explicit = codec.compress_geometry(value, limits=policy())
    assert explicit == original
    assert set(explicit) == set(value) | {"geometry_encoding", "geometry_catalog", "geometry_codec"}
    assert set(explicit["geometry_codec"]) == {"expanded_sha256", "expanded_bytes"}
    assert explicit["geometry_encoding"] == "json-geometry-subtrees/1"


@pytest.mark.parametrize("key", list(codec.validate_transport_limits()))
@pytest.mark.parametrize("bad", [True, False, 0, -1, 1.0, float("inf"), float("nan"), "10", None])
def test_invalid_values(key, bad):
    with pytest.raises(ValueError, match="invalid transport limit"):
        codec.validate_transport_limits(policy(**{key: bad}))


@pytest.mark.parametrize("value", [{}, {"unknown": 1}, [], "policy"])
def test_invalid_mapping(value):
    with pytest.raises(ValueError, match="exact plain mapping"):
        codec.validate_transport_limits(value)


def test_unknown_missing_keys_and_hard_maxima():
    for limits in ({**policy(), "unknown": 1}, {k: v for k, v in policy().items() if k != "max_nodes"}):
        with pytest.raises(ValueError):
            codec.validate_transport_limits(limits)
    maxima = policy(max_input_bytes=16 * 1024**3, max_expanded_bytes=16 * 1024**3,
                    max_nodes=1_000_000_000, max_depth=128, max_catalog_entries=1_000_000)
    assert codec.validate_transport_limits(maxima) == maxima
    for key in maxima:
        with pytest.raises(ValueError):
            codec.validate_transport_limits({**maxima, key: maxima[key] + 1})


@pytest.mark.parametrize("key", ["max_expanded_bytes", "max_nodes"])
def test_expansion_rejected_before_copy(monkeypatch, key):
    compact = codec.compress_geometry(raw())
    monkeypatch.setattr(codec, "deepcopy", lambda *_: pytest.fail("allocated expansion before cap"))
    for function in (codec.expand_geometry, codec.logical_geometry_view, codec.consume_geometry):
        with pytest.raises(ValueError, match="cap"):
            function(compact, limits=policy(**{key: 1}))


def test_envelope_cannot_authorize_limits_and_stripping_cannot_bypass(monkeypatch):
    value = raw()
    compact = codec.compress_geometry(value)
    limits = policy()
    monkeypatch.setattr(codec, "MAX_NODES", 10)
    for item in (value, compact, {**value, "transport_limits": limits}):
        with pytest.raises(ValueError, match="cap"):
            codec.validate_geometry_encoding(item)
    for key in ("geometry_encoding", "geometry_catalog", "geometry_codec"):
        broken = deepcopy(compact); broken.pop(key)
        with pytest.raises(ValueError):
            codec.validate_geometry_encoding(broken, limits=limits)


def test_explicit_depth_and_catalog_limits():
    compact = codec.compress_geometry(raw())
    with pytest.raises(ValueError, match="depth cap"):
        codec.validate_geometry_encoding(compact, limits=policy(max_depth=1))
    value = {"source_geometry": {"a": [{"points": list(range(150))} for _ in range(4)],
                                "b": [{"points": list(range(151))} for _ in range(4)]}}
    compact = codec.compress_geometry(value)
    assert len(compact["geometry_catalog"]) > 1
    with pytest.raises(ValueError, match="catalog"):
        codec.validate_geometry_encoding(compact, limits=policy(max_catalog_entries=1))
