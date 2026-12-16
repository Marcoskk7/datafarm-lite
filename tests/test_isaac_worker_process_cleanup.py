"""Small real Linux process tests, no Isaac imports/GPU or remote commands."""
import ast
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from test_isaac_qualification_contract import fresh_rtx_contract


@pytest.fixture
def worker():
    path = Path(__file__).resolve().parents[1] / "tools/isaac_lab_qualification.py"
    tree = ast.parse(path.read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
              and n.name == "_run_owned_rtx_worker")
    ns = dict(os=os, sys=sys, subprocess=subprocess)
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), "exec"), ns)
    return ns[fn.name]


def test_unsupported_platform_never_launches(worker, monkeypatch):
    monkeypatch.setitem(worker.__globals__, "sys", SimpleNamespace(platform="win32"))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("unsafe launch"))
    with pytest.raises(RuntimeError, match="OWNED_CLEANUP_UNSUPPORTED"):
        worker([sys.executable], env=None, stdout=None, stderr=None, timeout=1)


def running(pid):
    try:
        text = Path(f"/proc/{pid}/stat").read_text()
        return text.rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False


@pytest.mark.skipif(sys.platform != "linux", reason="owned POSIX session requires Linux")
@pytest.mark.parametrize("mode,code", [("normal", 0), ("failure", 7), ("killed", -9), ("timeout", None)])
def test_real_worker_and_grandchild_cleanup_leaves_unrelated_process(worker, tmp_path, mode, code):
    pidfile = tmp_path / "grandchild.pid"
    child_code = "import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);time.sleep(30)"
    script = (
        "import os,signal,subprocess,sys,time;"
        f"p=subprocess.Popen([sys.executable,'-c',{child_code!r}]);"
        f"open({str(pidfile)!r},'w').write(str(p.pid));"
        "print('worker evidence',flush=True);time.sleep(.2);"
    )
    script += {"normal": "sys.exit(0)", "failure": "sys.exit(7)",
               "killed": "os.kill(os.getpid(),signal.SIGKILL)",
               "timeout": "time.sleep(30)"}[mode]
    unrelated = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(30)"])
    try:
        with (tmp_path / "stdout.log").open("w") as out, (tmp_path / "stderr.log").open("w") as err:
            if mode == "timeout":
                with pytest.raises(subprocess.TimeoutExpired) as caught:
                    worker([sys.executable, "-c", script], env=None, stdout=out, stderr=err, timeout=1)
                cleanup = caught.value.cleanup
                assert caught.value.timeout == 1
            else:
                result = worker([sys.executable, "-c", script], env=None, stdout=out, stderr=err, timeout=3)
                assert result.returncode == code
                cleanup = result.cleanup
        assert cleanup["status"] == "signals_sent_leader_reaped"
        pid = int(pidfile.read_text())
        deadline = time.monotonic() + 2
        while running(pid) and time.monotonic() < deadline: time.sleep(.02)
        assert not running(pid), "owned grandchild survived"
        assert unrelated.poll() is None
        assert "worker evidence" in (tmp_path / "stdout.log").read_text()
    finally:
        unrelated.terminate()
        unrelated.wait(timeout=5)


@pytest.mark.parametrize("error", [OSError("launch fixture"), RuntimeError("unsupported fixture")])
@fresh_rtx_contract
def test_parent_launch_failure_preserves_receipt_and_progress(tmp_path, monkeypatch, error):
    from test_isaac_qualification_contract import runner, rtx_layout, rtx_parent_inputs
    rtx_layout(tmp_path, monkeypatch)
    config, args, ready = rtx_parent_inputs(tmp_path, monkeypatch)
    progress = {"status": "CAPTURED_UNQUALIFIED", "scope": "CPU fixture"}
    runner.atomic_write_json(args.output / "isaac-lab-e2e.json", progress)
    calls = []
    def fail(*a, **kw):
        calls.append(a)
        raise error
    monkeypatch.setattr(runner, "_run_owned_rtx_worker", fail)
    with pytest.raises(type(error), match="fixture"):
        runner.execute_request(config, ready, args)
    receipt = runner.read_json(args.output / "rtx-worker-process.json")
    assert receipt["status"] == "RTX_WORKER_LAUNCH_OR_CLEANUP_FAILED"
    assert receipt["qualification"] == "NOT EXECUTED" and len(calls) == 1
    assert runner.read_json(args.output / "isaac-lab-e2e.json") == progress
