"""Sequence fast path differential and ordered validation checks."""
from collections.abc import Mapping, Sequence
from collections import UserDict
from decimal import Decimal
import math
from typing import Any
from urllib.parse import urlsplit
from datafarm.kernel.schema import (SchemaError, is_absolute_filesystem_path,
    _normalized_key, SENSITIVE_KEYS, PATH_KEYS)
import pytest
from datafarm.kernel import schema


# Exact complete validator from committed baseline 15c8d70, renamed only.
def original(value: Any, *, label: str = "document.payload.samples") -> None:
    if value is None or isinstance(value, (bool, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise SchemaError(f"{label} contains a non-finite float")
        return
    if isinstance(value, str):
        if is_absolute_filesystem_path(value):
            raise SchemaError(
                f"{label} contains an absolute filesystem path; use an ArtifactRef"
            )
        parsed = urlsplit(value)
        unsafe_url = parsed.username or parsed.password or parsed.query or parsed.fragment
        if parsed.scheme and unsafe_url:
            raise SchemaError(f"{label} contains a credentialed or mutable URL")
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise SchemaError(f"{label} contains a non-string object key")
            normalized = _normalized_key(key)
            if normalized in SENSITIVE_KEYS or normalized.endswith("_secret"):
                raise SchemaError(f"{label} contains forbidden secret field {key!r}")
            path_field = (
                normalized in PATH_KEYS
                or normalized.endswith("_path")
                or normalized.endswith("_file")
            )
            if path_field:
                raise SchemaError(
                    f"{label} contains filesystem locator field {key!r}; use an ArtifactRef"
                )
            original(item, label=f"{label}.{key}")
        return
    if isinstance(value, Sequence) and not isinstance(value, (bytes, bytearray)):
        for index, item in enumerate(value):
            original(item, label=f"{label}[{index}]")
        return
    raise SchemaError(f"{label} contains unsupported JSON type {type(value).__name__}")

def outcome(fn, value):
    try:
        fn(value)
    except Exception as exc:
        return type(exc), str(exc)
    return None


class Integer(int):
    pass
class Float(float):
    pass
class Text(str):
    pass


@pytest.mark.parametrize("value", [[], [None, True, False, 0, -1, 1.0, -0.0],
    [Integer(3), Float(1.5)], [[], [1], [None, True, 2.0]],
    [1, {"safe": [2, Text("relative")]}, (3, 4.0)],
    [Float("nan")], [[0], [1, Float("inf")]], [float("-inf"), "/later"],
    [1, {"runtime_path": "relative"}], [1, Text("/absolute")],
    [1, "https://host/a?query=fixture"], [1, UserDict({"x": [Float(2.0)]})],
    [1, {3: "bad"}], [bytes(b"x")], [bytearray(b"x")], [Decimal("1")],
    [object()], ["/first", float("nan")]])
def test_original_differential(value):
    assert outcome(lambda v: schema._validate_portable_value(v, label="document.payload.samples"), value) == outcome(original, value)


class Observed(Sequence):
    def __init__(self, values):
        self.values, self.accesses = values, []
    def __len__(self):
        self.accesses.append("len")
        return len(self.values)
    def __getitem__(self, index):
        self.accesses.append(index)
        return self.values[index]


@pytest.mark.parametrize("values", [[1, Float(2), None], [1, float("nan"), "/later"],
                                   [1, {"runtime_path": "relative"}, float("nan")]])
def test_access_order(values):
    old, new = Observed(values), Observed(values)
    assert outcome(lambda v: schema._validate_portable_value(v, label="document.payload.samples"), new) == outcome(original, old)
    assert new.accesses == old.accesses
    if isinstance(values[1], dict) or values[1] != values[1]:
        assert new.accesses == [0, 1]


def test_scalar_recursion_removed_only(monkeypatch):
    original_fn = schema._validate_portable_value
    calls = []
    def observed(value, **kwargs):
        calls.append(kwargs["label"])
        return original_fn(value, **kwargs)
    monkeypatch.setattr(schema, "_validate_portable_value", observed)
    original_fn([[1, True, None, Float(2)], {"safe": [Integer(1), -0.0]}], label="root")
    assert calls == ["root[0]", "root[1]", "root[1].safe"]


def test_encoder_error_preserved():
    with pytest.raises(schema.SchemaError, match="value is not canonical JSON") as caught:
        schema.canonical_json_bytes([Observed([1, 2.0])])
    assert isinstance(caught.value.__cause__, TypeError)


def test_complete_nested_label():
    with pytest.raises(schema.SchemaError) as caught:
        schema._validate_portable_value({"samples": [[1], [0, float("nan")]]}, label="document.payload")
    assert str(caught.value) == "document.payload.samples[1][1] contains a non-finite float"


@pytest.mark.parametrize("key", sorted(schema.SENSITIVE_KEYS) + ["custom_secret", "filename", "trace_file"])
def test_security_fields_first_failure_differential(key):
    value = [1, {key: "fixture"}, float("nan")]
    assert outcome(lambda v: schema._validate_portable_value(v, label="document.payload.samples"), value) == outcome(original, value)


class Dual(Mapping, Sequence):
    def __init__(self, pairs):
        self.pairs = pairs
        self.accesses = []
    def __len__(self):
        self.accesses.append("len")
        return len(self.pairs)
    def __iter__(self):
        self.accesses.append("iter")
        for key, _ in self.pairs:
            yield key
    def __getitem__(self, key):
        self.accesses.append(("get", key))
        for candidate, value in self.pairs:
            if candidate == key:
                return value
        raise KeyError(key)
    def items(self):
        self.accesses.append("items")
        for key, value in self.pairs:
            self.accesses.append(("item", key))
            yield key, value


@pytest.mark.parametrize("pairs,expected", [
    ([("safe", [Integer(1), Float(2)])], None),
    ([("safe", [0, Float("nan")]), ("runtime_path", "relative")],
     "document.payload.samples[0].safe[1] contains a non-finite float"),
    ([("runtime_path", "relative"), ("later", float("nan"))],
     "document.payload.samples[0] contains filesystem locator field 'runtime_path'; use an ArtifactRef"),
    ([("secret", "fixture"), ("later", float("nan"))],
     "document.payload.samples[0] contains forbidden secret field 'secret'"),
    ([(3, "value"), ("later", float("nan"))],
     "document.payload.samples[0] contains a non-string object key"),
])
def test_dual_mapping_precedes_sequence_and_first_error(pairs, expected):
    old, new = Dual(pairs), Dual(pairs)
    actual = outcome(lambda v: schema._validate_portable_value(v, label="document.payload.samples"), [new])
    assert actual == outcome(original, [old])
    assert new.accesses == old.accesses
    assert new.accesses[0] == "items" and "iter" not in new.accesses
    if expected is None:
        assert actual is None
    else:
        assert actual == (SchemaError, expected)
        assert len(new.accesses) == 2


@pytest.mark.parametrize("text", ["relative", "/absolute", "C:/absolute",
    "https://host/a?query=fixture", "https://host/a#fragment", "https://host/a"])
def test_string_subclass_complete_baseline(text):
    value = [Text(text), {"safe": Text(text)}]
    assert outcome(lambda v: schema._validate_portable_value(v, label="document.payload.samples"), value) == outcome(original, value)
