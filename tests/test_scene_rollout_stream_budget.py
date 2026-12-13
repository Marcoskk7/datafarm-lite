"""CPU budget/encoding regressions, not simulator acceptance."""
import ast
from copy import deepcopy
import inspect
import json
from types import SimpleNamespace

import pytest
from datafarm.entry import scene_rollout as rollout
from datafarm.kernel.schema import canonical_json_bytes, SchemaError


@pytest.mark.parametrize("value", [
    {}, {"z": [1, 1.0, -0.0, True, None], "a": {"b": []}},
    {"unicode": "\u4e2d\u6587\U0001f600", "escaped": "line\n\\\""},
    {"text": "\u4e2d" * 70000},
])
def test_exact_size_and_input_unchanged(value):
    before = deepcopy(value)
    assert rollout._canonical_json_size(value) == len(canonical_json_bytes(value))
    assert value == before


@pytest.mark.parametrize("value", [
    {"x": float("nan")}, {"x": float("inf")}, {"x": object()},
    {2: "bad"}, {"password": "bad"}, {"x": "C:/private/x"}, {"x": "\ud800"},
])
def test_invalid_rejected_with_same_exception_type(value):
    with pytest.raises(SchemaError): canonical_json_bytes(value)
    with pytest.raises(SchemaError): rollout._canonical_json_size(value)


def test_no_whole_encoder_and_same_canonical_tokens(monkeypatch):
    value = {"vertices": [[i, -0.0, i / 1000] for i in range(20000)]}
    expected = len(canonical_json_bytes(value))
    original = json.JSONEncoder
    calls = []
    class Encoder(original):
        def encode(self, *_): pytest.fail("whole-envelope encode")
        def iterencode(self, item, _one_shot=False):
            assert _one_shot is False
            calls.append(item)
            yield from super().iterencode(item, _one_shot=_one_shot)
    monkeypatch.setattr(json, "JSONEncoder", Encoder)
    monkeypatch.setattr(json, "dumps", lambda *a, **kw: pytest.fail("whole-envelope dumps"))
    assert rollout._canonical_json_size(value) == expected
    assert len(calls) == 1 and calls[0] is value


def test_invalid_tail_not_short_circuited():
    value = {"a": list(range(20000)), "z": "\ud800"}
    with pytest.raises(SchemaError): rollout._canonical_json_size(value)


@pytest.mark.parametrize("delta", [-1, 0, 1])
def test_actual_recording_budget_branch_boundary_and_failure_evidence(delta):
    # Execute the actual source branch in isolation, without simulator fixtures.
    tree = ast.parse(inspect.getsource(rollout.record_scene_episode))
    branch = next(n for n in ast.walk(tree) if isinstance(n, ast.If)
                  and isinstance(n.test, ast.Compare)
                  and isinstance(n.test.left, ast.Call)
                  and isinstance(n.test.left.func, ast.Name)
                  and n.test.left.func.id == "_canonical_json_size")
    value = {"text": "x" * 70000, "negative_zero": -0.0}
    size = len(canonical_json_bytes(value))
    max_bytes = size - 65536 - delta
    calls = []
    def put_json(kind, payload):
        calls.append((kind, payload))
        return SimpleNamespace(sha256="a" * 64)
    scope = {"result": value, "max_bytes": max_bytes, "store": SimpleNamespace(put_json=put_json),
             "_canonical_json_size": rollout._canonical_json_size}
    code = compile(ast.fix_missing_locations(ast.Module(body=[branch], type_ignores=[])), "<budget-branch>", "exec")
    if delta > 0:
        with pytest.raises(ValueError, match="measured Episode seal byte budget exhausted; evidence sha256=" + "a" * 64):
            exec(code, scope)
        assert len(calls) == 1 and calls[0][0] == "episode.measurement-budget-failure"
        assert calls[0][1] is value
    else:
        exec(code, scope)
        assert calls == []


def test_actual_branch_invalid_never_stored_as_budget_failure():
    tree = ast.parse(inspect.getsource(rollout.record_scene_episode))
    branch = next(n for n in ast.walk(tree) if isinstance(n, ast.If)
                  and isinstance(n.test, ast.Compare) and isinstance(n.test.left, ast.Call)
                  and isinstance(n.test.left.func, ast.Name) and n.test.left.func.id == "_canonical_json_size")
    scope = {"result": {"x": "\ud800"}, "max_bytes": 1,
             "store": SimpleNamespace(put_json=lambda *_: pytest.fail("invalid evidence stored")),
             "_canonical_json_size": rollout._canonical_json_size}
    with pytest.raises(SchemaError):
        exec(compile(ast.fix_missing_locations(ast.Module(body=[branch], type_ignores=[])), "<budget-branch>", "exec"), scope)
