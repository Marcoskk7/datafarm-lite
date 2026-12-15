"""Trusted worker limits cover ingestion, not only generated predicates."""
import io
import json

import pytest

from datafarm.judge import worker


@pytest.fixture(autouse=True)
def deterministic_limits(monkeypatch):
    monkeypatch.delenv("DATAFARM_JUDGE_MAX_INPUT_MIB", raising=False)
    monkeypatch.delenv("DATAFARM_JUDGE_MEMORY_MIB", raising=False)


def invoke(monkeypatch, payload, args=None):
    order = []

    class Input:
        def read(self, size):
            order.append("read")
            assert order[0] == "limits"
            raw = getattr(self, "raw", json.dumps(payload).encode())
            self.raw = b""
            value = getattr(self, 'remaining', raw)
            self.remaining = b''
            return value

    output = io.StringIO()
    monkeypatch.setattr(worker.sys, "stdin", type("Stdin", (), {"buffer": Input()})())
    monkeypatch.setattr(worker.sys, "stdout", output)
    monkeypatch.setattr(worker, "resource_limits", lambda *a, **kw: order.append("limits"))
    original = worker.json.loads

    def parse(raw, **kwargs):
        order.append("parse")
        assert order[:2] == ["limits", "read"]
        return original(raw, **kwargs)

    monkeypatch.setattr(worker.json, "loads", parse)

    def execute(value, *, limits_installed=False):
        assert limits_installed
        assert value == payload
        order.append("execute")
        return {"complete": True}

    monkeypatch.setattr(worker, "_validate_and_prepare", lambda value: None)
    monkeypatch.setattr(worker, "_isolated_judge", lambda value: (execute(value, limits_installed=True), {}))
    worker.main(args if args is not None else [str(256 * 2**20), "3072", "10"])
    return original(output.getvalue()), order


def test_limits_precede_read_and_parse(monkeypatch):
    payload = {"max_input": 256 * 2**20, "memory_mb": 3072, "timeout_s": 10,
               "episode": {"measurements": [1, 2, 3]}}
    response, order = invoke(monkeypatch, payload)
    assert response["ok"] is True
    assert order == ["limits", "read", "read", "parse", "execute"]


@pytest.mark.parametrize("field,value", [("max_input", 1), ("memory_mb", 64),
                                         ("timeout_s", 11), ("timeout_s", True)])
def test_payload_cannot_override_bootstrap(monkeypatch, field, value):
    payload = {"max_input": 256 * 2**20, "memory_mb": 3072, "timeout_s": 10}
    payload[field] = value
    response, order = invoke(monkeypatch, payload)
    assert response["ok"] is False
    assert "mismatch" in response["error"]
    assert "execute" not in order


@pytest.mark.parametrize("args", [[], ["1", "3072", "10"],
                                  [str(256 * 2**20), "32768", "10"],
                                  [str(256 * 2**20), "3072", "nan"],
                                  [str(256 * 2**20), "3072", "61"]])
def test_invalid_bootstrap_refused_before_read(monkeypatch, args):
    response, order = invoke(monkeypatch, {}, args)
    assert response["ok"] is False
    assert order == []


def test_installation_failure_does_not_consume_input(monkeypatch):
    output = io.StringIO()
    monkeypatch.setattr(worker.sys, "stdout", output)

    def refuse(*args, **kwargs):
        raise RuntimeError("limit unavailable")

    class Input:
        def read(self, size):
            pytest.fail("input consumed before resource limit installed")

    monkeypatch.setattr(worker, "resource_limits", refuse)
    monkeypatch.setattr(worker.sys, "stdin", type("Stdin", (), {"buffer": Input()})())
    worker.main([str(256 * 2**20), "3072", "10"])
    assert "limit unavailable" in json.loads(output.getvalue())["error"]


@pytest.mark.parametrize("raw,expected", [(b"x" * 65, "exceeds limit"),
                                          (b"{", "JSONDecodeError")])
def test_ingestion_refusal_never_executes(monkeypatch, raw, expected):
    from datafarm.judge import execution
    output = io.StringIO()
    order = []
    monkeypatch.setattr(execution, "worker_limits", lambda: (64, 256))
    monkeypatch.setattr(worker, "resource_limits", lambda *args, **kwargs: order.append("limits"))
    monkeypatch.setattr(worker.sys, "stdin", type("Stdin", (), {"buffer": io.BytesIO(raw)})())
    monkeypatch.setattr(worker.sys, "stdout", output)
    monkeypatch.setattr(worker, "execute", lambda *args, **kwargs: pytest.fail("executed invalid input"))
    worker.main(["64", "256", "10"])
    assert order == ["limits"]
    assert expected in json.loads(output.getvalue())["error"]


@pytest.mark.parametrize("field", ["max_input", "memory_mb", "timeout_s"])
def test_missing_payload_limits_refused(monkeypatch, field):
    payload = {"max_input": 256 * 2**20, "memory_mb": 3072, "timeout_s": 10}
    del payload[field]
    response, order = invoke(monkeypatch, payload)
    assert response["ok"] is False
    assert "execute" not in order


def test_host_forwards_environment_and_explicit_memory(monkeypatch):
    from datafarm.judge import execution
    from test_b_judge_episode import data, contract
    from datafarm.judge.episode_input import project_episode
    monkeypatch.setenv("DATAFARM_JUDGE_MAX_INPUT_MIB", "16")
    monkeypatch.setenv("DATAFARM_JUDGE_MEMORY_MIB", "256")
    seen = []

    def launch(argv, **kwargs):
        seen.append(argv)
        payload = json.load(kwargs["stdin"])
        assert argv[-3:] == [str(16 * 2**20), "512", "12"]
        assert payload["max_input"] == 16 * 2**20
        assert payload["memory_mb"] == 512
        assert payload["timeout_s"] == 12
        return type("Process", (), {"returncode": 0, "stdout": b'{"ok": false, "error": "test refusal"}'})()

    monkeypatch.setattr(execution.subprocess, "run", launch)
    episode = data()
    verdict = execution.run_source(
        "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'measured')",
        project_episode(episode), contract(episode), {}, timeout_s=12, memory_mb=512)
    assert len(seen) == 1
    assert verdict["outcome"] == "error"
    assert "test refusal" in verdict["reason_code"]
