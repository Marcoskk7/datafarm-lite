"""Exact canonical transport cap and private spool regression."""
import io
import json

import pytest

from datafarm.judge import execution, protocol


def test_complete_envelope_exact_cap():
    payload = {"source": "robot", "episode": {"rows": [{"step": i} for i in range(20)]},
               "scene": {"unicode": "方块😀"}, "contract": {"limits": [1.0, -0.0]}}
    expected = protocol.canonical(payload)
    stream = io.BytesIO()
    assert execution._spool_payload(payload, stream, len(expected))
    assert stream.tell() == 0
    assert stream.read() == expected
    assert not execution._spool_payload(payload, io.BytesIO(), len(expected) - 1)


def test_invalid_late_measurement_refuses_spool():
    stream = io.BytesIO()
    with pytest.raises((ValueError, TypeError)):
        execution._spool_payload({"rows": [1, 2, object()]}, stream, 1000)


def test_real_worker_uses_file_stdin(monkeypatch):
    from test_b_judge_episode import data, contract
    from datafarm.judge.episode_input import project_episode
    real = execution.subprocess.run
    observed = []

    def run(argv, **kwargs):
        assert "input" not in kwargs
        assert kwargs["stdin"].tell() == 0
        observed.append(kwargs["stdin"])
        return real(argv, **kwargs)

    monkeypatch.setattr(execution.subprocess, "run", run)
    payload = data()
    result = execution.run_source(
        "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'measured')",
        project_episode(payload), contract(payload), {})
    assert result["outcome"] == "success", result
    assert len(observed) == 1 and observed[0].closed


@pytest.mark.parametrize("failure", ["create", "write", "seek", "close"])
@pytest.mark.parametrize("diagnose", [False, True])
@pytest.mark.parametrize("status", ["timeout", "aborted"])
def test_spool_oserror_preserves_valid_timeout(monkeypatch, failure, diagnose, status):
    from test_b_judge_episode import data, contract, seal_fixture
    from datafarm.judge.episode_input import project_episode
    payload = data()
    payload["termination"]["status"] = status
    payload["termination"]["reason_code"] = "LOCAL_IK_NONCONVERGENCE"
    seal_fixture(payload)
    projected = project_episode(payload)

    class Spool(io.BytesIO):
        def write(self, value):
            if failure == "write":
                raise OSError("write failed")
            return super().write(value)

        def seek(self, *args):
            if failure == "seek":
                raise OSError("seek failed")
            return super().seek(*args)

        def __exit__(self, *args):
            super().__exit__(*args)
            if failure == "close":
                raise OSError("close failed")

    def create(**kwargs):
        if failure == "create":
            raise OSError("create failed")
        return Spool()

    monkeypatch.setattr(execution.tempfile, "TemporaryFile", create)
    def launch(*args, **kwargs):
        assert failure == "close" and diagnose
        return type("Process", (), {"returncode": 0, "stdout": json.dumps({"ok": True, "result": protocol.result({"goal": True}, {}, "measured")}).encode()})()

    monkeypatch.setattr(execution.subprocess, "run", launch)
    verdict = execution.run_source(
        "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'measured')",
        projected, contract(payload), {}, diagnose_execution=diagnose)
    assert verdict["reason_code"] == ("aborted" if status == "aborted" else "EXECUTION_TIMEOUT:LOCAL_IK_NONCONVERGENCE"), verdict
    assert verdict["success"] is None
    assert verdict["metrics"]["execution_diagnostics"]["availability"] == "unavailable"
    assert verdict["metrics"]["execution_diagnostics"]["task_acceptance"] is False
