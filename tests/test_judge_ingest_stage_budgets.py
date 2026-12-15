"""Small ingest regressions; no simulation or large Episode inputs."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

from datafarm.judge import worker

STAGES = ("input_read", "json_parse", "validation")


@pytest.fixture(autouse=True)
def clean_stage_environment(monkeypatch):
    for stage in STAGES:
        for kind in ("CPU", "WALL"):
            monkeypatch.delenv("DATAFARM_JUDGE_MAX_" + stage.upper() + "_" + kind + "_S",
                              raising=False)


def test_defaults_follow_effective_overall_budget():
    assert worker.ingest_stage_budgets(17, 29) == {stage: (17, 29) for stage in STAGES}


@pytest.mark.parametrize("stage", STAGES)
@pytest.mark.parametrize("kind", ("CPU", "WALL"))
@pytest.mark.parametrize("value", ("0", "-1", "nan", "inf", "bad", "7201"))
def test_invalid_stage_budget_before_read(monkeypatch, stage, kind, value):
    monkeypatch.setenv("DATAFARM_JUDGE_MAX_" + stage.upper() + "_" + kind + "_S", value)
    class Input:
        def read(self, size):
            pytest.fail("read with invalid host budget")
    output = io.StringIO()
    monkeypatch.setattr(worker.sys, "stdin", type("Stdin", (), {"buffer": Input()})())
    monkeypatch.setattr(worker.sys, "stdout", output)
    monkeypatch.setattr(worker, "resource_limits", lambda *a, **kw: pytest.fail("installed invalid budget"))
    worker.main([str(256 * 2**20), "3072", "10"])
    response = json.loads(output.getvalue())
    assert not response["ok"]
    assert "Invalid " + stage + " " + kind + " budget" in response["error"]
    assert response["resource_diagnostics"]["processing_stage"] == "bootstrap"


def test_independent_host_caps(monkeypatch):
    for i, stage in enumerate(STAGES):
        monkeypatch.setenv("DATAFARM_JUDGE_MAX_" + stage.upper() + "_CPU_S", str(i + 1))
        monkeypatch.setenv("DATAFARM_JUDGE_MAX_" + stage.upper() + "_WALL_S", str(i + 4))
    assert worker.ingest_stage_budgets(120, 180) == {
        stage: (i + 1, i + 4) for i, stage in enumerate(STAGES)}


@pytest.mark.parametrize("stage", STAGES)
@pytest.mark.parametrize("kind", ("cpu", "wall"))
def test_stage_clock_and_failure_does_not_rearm(monkeypatch, stage, kind):
    clocks = {"cpu": 10., "wall": 20.}
    monkeypatch.setattr(worker.time, "process_time", lambda: clocks["cpu"])
    monkeypatch.setattr(worker.time, "monotonic", lambda: clocks["wall"])
    metrics = {}
    guard = worker._IngestStages({s: (1., 1.) for s in STAGES}, 10, 10, 0., 10., metrics)
    # Overall bootstrap is already 10s here: use independent earlier starts.
    guard.cpu_start, guard.wall_start = 9., 19.
    armed, stopped = [], []
    monkeypatch.setattr(guard, "_arm", lambda: armed.append(guard.stage))
    monkeypatch.setattr(guard, "_stop_timers", lambda: stopped.append(True))
    with pytest.raises(TimeoutError, match=stage.upper() + "_" + kind.upper() + "_TIME"):
        with guard.phase(stage):
            clocks[kind] += 2
    assert armed == [stage]  # Never rearm while unwinding.
    assert stopped
    assert guard.stage is None
    assert metrics[stage + "_" + kind + "_time"] == 2


def test_original_exception_survives_expired_overall(monkeypatch):
    clocks = [0.]
    monkeypatch.setattr(worker.time, "process_time", lambda: clocks[0])
    monkeypatch.setattr(worker.time, "monotonic", lambda: clocks[0])
    guard = worker._IngestStages({s: (1., 1.) for s in STAGES}, 2, 2, 0, 0, {})
    armed = []
    monkeypatch.setattr(guard, "_arm", lambda: armed.append(guard.stage))
    monkeypatch.setattr(guard, "_stop_timers", lambda: None)
    with pytest.raises(ValueError, match="original parse failure"):
        with guard.phase("json_parse"):
            clocks[0] = 3
            raise ValueError("original parse failure")
    assert armed == ["json_parse"]


@pytest.mark.parametrize("kind", ("cpu", "wall"))
def test_overall_clock_includes_bootstrap_and_prior_stages(monkeypatch, kind):
    clocks = {"cpu": 0., "wall": 0.}
    monkeypatch.setattr(worker.time, "process_time", lambda: clocks["cpu"])
    monkeypatch.setattr(worker.time, "monotonic", lambda: clocks["wall"])
    guard = worker._IngestStages({s: (10., 10.) for s in STAGES}, 2, 2, 0, 0, {})
    monkeypatch.setattr(guard, "_arm", lambda: None)
    monkeypatch.setattr(guard, "_stop_timers", lambda: None)
    clocks[kind] = 1.5  # bootstrap/prior phase time is NOT reset
    with pytest.raises(TimeoutError, match="INGEST_" + kind.upper() + "_TIME"):
        with guard.phase("validation"):
            clocks[kind] = 2.1


def test_close_restores_handlers_and_is_idempotent(monkeypatch):
    guard = worker._IngestStages({s: (120., 180.) for s in STAGES}, 120, 180,
                                 time.process_time(), time.monotonic(), {})
    # Fake the OS timer APIs so this test cannot alter the pytest process.
    handlers, events = {}, []
    for name in ("SIGALRM", "SIGPROF", "SIGXCPU", "ITIMER_REAL", "ITIMER_PROF"):
        if not hasattr(worker.signal, name):
            monkeypatch.setattr(worker.signal, name, name, raising=False)
    monkeypatch.setattr(worker.signal, "getsignal", lambda sig: handlers.get(sig, "original"), raising=False)
    monkeypatch.setattr(worker.signal, "getitimer", lambda timer: (0., 0.), raising=False)
    def sethandler(sig, handler):
        old = handlers.get(sig, "original"); handlers[sig] = handler
        return old
    monkeypatch.setattr(worker.signal, "signal", sethandler)
    monkeypatch.setattr(worker.signal, "setitimer", lambda timer, *args: events.append((timer, args)), raising=False)
    guard.timers = True
    guard.install()
    guard.close()
    before = list(events)
    guard.close()
    assert events == before
    assert all(handler == "original" for handler in handlers.values())
    assert not guard.saved


def test_normal_main_metrics_separate_read_from_bootstrap(monkeypatch):
    from test_judge_worker_ingestion_limits import invoke
    payload = {"max_input": 256 * 2**20, "memory_mb": 3072, "timeout_s": 10}
    original = worker.ingest_stage_budgets
    def bootstrap(*args):
        time.sleep(.02)
        return original(*args)
    monkeypatch.setattr(worker, "ingest_stage_budgets", bootstrap)
    response, _ = invoke(monkeypatch, payload)
    assert response["ok"]
    d = response["resource_diagnostics"]
    assert d["total_wall_time"] >= d["input_read_wall_time"] + .015
    assert set(d["ingest_stage_budgets"]) == set(STAGES)
    for stage in STAGES:
        assert d[stage + "_cpu_time"] >= 0
        assert d[stage + "_wall_time"] >= 0


@pytest.mark.skipif(sys.platform != "linux", reason="actual POSIX timers")
@pytest.mark.parametrize("stage", STAGES)
@pytest.mark.parametrize("kind", ("CPU", "WALL"))
def test_actual_posix_stage_interrupts_before_body_finishes(stage, kind):
    # Own subprocess protects the test runner from process-global timers.
    script = r"""
import os, sys, time
sys.path.insert(0, sys.argv[1])
from datafarm.judge import worker
stage, kind = sys.argv[2:]
budgets = {s: (2., 2.) for s in ('input_read','json_parse','validation')}
budgets[stage] = (.05, 2.) if kind == 'CPU' else (2., .05)
d = {}
g = worker._IngestStages(budgets, 5, 5, time.process_time(), time.monotonic(), d)
g.install()
begin = time.monotonic()
try:
    with g.phase(stage):
        if kind == 'WALL' and stage == 'input_read':
            read, write = os.pipe()
            try:
                os.read(read, 1)  # no writer data: genuinely blocking read
            finally:
                os.close(read); os.close(write)
        elif kind == 'WALL':
            time.sleep(2)
        else:
            while True:
                pass
except TimeoutError as exc:
    assert str(exc) == stage.upper() + '_' + kind + '_TIME_EXCEEDED', str(exc)
    assert time.monotonic() - begin < 1.5
    g.close(); g.close()
    print(str(exc))
else:
    raise AssertionError('body completed without timer interruption')
finally:
    g.close()
"""
    proc = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", script,
        str(Path(worker.__file__).resolve().parents[2]), stage, kind],
        capture_output=True, text=True, timeout=8)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert stage.upper() + "_" + kind + "_TIME_EXCEEDED" in proc.stdout


def test_small_actual_worker_keeps_normal_verdict():
    from datafarm.judge import execution, episode_input
    from test_b_judge_episode import data, contract
    raw = data()
    source = "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'measured')"
    value = execution.run_source(source, episode_input.project_episode(raw), contract(raw), {},
                                 diagnose_resources=True)
    assert value["outcome"] == "success", value
    assert value["reason_code"] == "measured"
    assert set(value["metrics"]["resource_diagnostics"]["ingest_stage_budgets"]) == set(STAGES)


def test_stage_failure_preserves_recorded_execution_failure(monkeypatch):
    from datafarm.judge import execution, episode_input
    from test_b_judge_episode import data, contract, seal_fixture
    raw = data()
    raw['termination'].update(status='timeout', reason_code='LOCAL_IK_NONCONVERGENCE')
    seal_fixture(raw)
    source = "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'measured')"
    # Actual worker with a deliberately tiny host stage budget; no large input.
    monkeypatch.setenv('DATAFARM_JUDGE_MAX_VALIDATION_CPU_S', '0.000001')
    value = execution.run_source(source, episode_input.project_episode(raw), contract(raw), {},
                                 diagnose_execution=True, diagnose_resources=True)
    assert value['outcome'] == 'error', value
    assert value['success'] is None
    assert value['reason_code'] == 'EXECUTION_TIMEOUT:LOCAL_IK_NONCONVERGENCE'
    detail = value['metrics']['execution_diagnostics']
    assert detail['task_acceptance'] is False
    assert 'VALIDATION_CPU_TIME_EXCEEDED' in detail['reason_code']
    assert detail['resource_diagnostics']['processing_stage'] == 'validation'

@pytest.mark.parametrize("stage", STAGES)
def test_phase_entry_timer_failure_records_metrics_and_clears_stage(monkeypatch, stage):
    metrics = {}
    guard = worker._IngestStages({s: (120., 180.) for s in STAGES}, 120, 180,
                                time.process_time(), time.monotonic(), metrics)
    stopped = []
    def expired():
        raise TimeoutError(stage.upper() + "_CPU_TIME_EXCEEDED")
    monkeypatch.setattr(guard, "_arm", expired)
    monkeypatch.setattr(guard, "_stop_timers", lambda: stopped.append(True))
    with pytest.raises(TimeoutError, match=stage.upper() + "_CPU_TIME_EXCEEDED"):
        with guard.phase(stage):
            pytest.fail("phase body executed after entry timeout")
    assert guard.stage is None
    assert stopped == [True]
    assert metrics["processing_stage"] == stage
    assert metrics[stage + "_cpu_time"] >= 0
    assert metrics[stage + "_wall_time"] >= 0


@pytest.mark.parametrize("reason", ("VALIDATION_CPU_TIME_EXCEEDED",
    "VALIDATION_WALL_TIME_EXCEEDED", "INGEST_CPU_TIME_EXCEEDED",
    "INGEST_WALL_TIME_EXCEEDED"))
def test_timer_failure_survives_import_wrapping(monkeypatch, reason):
    clocks = {"cpu": 0., "wall": 0.}
    monkeypatch.setattr(worker.time, "process_time", lambda: clocks["cpu"])
    monkeypatch.setattr(worker.time, "monotonic", lambda: clocks["wall"])
    metrics = {}
    guard = worker._IngestStages({s: (1., 1.) for s in STAGES}, 5, 5, 0, 0, metrics)
    monkeypatch.setattr(guard, "_arm", lambda: None)
    stopped = []
    monkeypatch.setattr(guard, "_stop_timers", lambda: stopped.append(True))
    wrapped = ModuleNotFoundError("No module named 'artifacts'")
    with pytest.raises(TimeoutError, match="^" + reason + "$") as caught:
        with guard.phase("validation"):
            try:
                if reason == "INGEST_CPU_TIME_EXCEEDED":
                    guard._overall_cpu_expired(None, None)
                else:
                    kind = "cpu" if "CPU" in reason else "wall"
                    clocks[kind] = 6. if reason.startswith("INGEST") else 2.
                    guard._expired(None, None)
            except TimeoutError:
                # Model importlib replacing a handler exception.
                raise wrapped from None
    assert caught.value.__cause__ is wrapped
    assert guard.timer_failure_reason == reason
    assert guard.stage is None
    assert stopped
    assert metrics["processing_stage"] == "validation"
    assert metrics["validation_cpu_time"] >= 0
    assert metrics["validation_wall_time"] >= 0


def test_import_error_without_timer_is_not_reclassified(monkeypatch):
    clocks = [0.]
    monkeypatch.setattr(worker.time, "process_time", lambda: clocks[0])
    monkeypatch.setattr(worker.time, "monotonic", lambda: clocks[0])
    guard = worker._IngestStages({s: (1., 1.) for s in STAGES}, 2, 2, 0, 0, {})
    monkeypatch.setattr(guard, "_arm", lambda: None)
    monkeypatch.setattr(guard, "_stop_timers", lambda: None)
    original = ModuleNotFoundError("No module named 'artifacts'")
    with pytest.raises(ModuleNotFoundError) as caught:
        with guard.phase("validation"):
            clocks[0] = 3.  # Exceeded caps alone must not reclassify errors.
            raise original
    assert caught.value is original
    assert guard.timer_failure_reason is None
    assert guard.stage is None


def test_early_timer_without_failure_preserves_original_exception(monkeypatch):
    guard = worker._IngestStages({s: (120., 180.) for s in STAGES}, 120, 180,
                                time.process_time(), time.monotonic(), {})
    armed = []
    monkeypatch.setattr(guard, "_arm", lambda: armed.append(True))
    monkeypatch.setattr(guard, "_stop_timers", lambda: None)
    with pytest.raises(ValueError, match="original"):
        with guard.phase("validation"):
            guard._expired(None, None)  # Early timer rearms without failure.
            raise ValueError("original")
    assert guard.timer_failure_reason is None
    assert len(armed) == 2


@pytest.mark.parametrize("reason", ("VALIDATION_CPU_TIME_EXCEEDED",
    "INGEST_CPU_TIME_EXCEEDED"))
def test_swallowed_timer_failure_cannot_complete_phase(monkeypatch, reason):
    clocks = [0.]
    monkeypatch.setattr(worker.time, "process_time", lambda: clocks[0])
    monkeypatch.setattr(worker.time, "monotonic", lambda: clocks[0])
    metrics = {}
    guard = worker._IngestStages({s: (1., 1.) for s in STAGES}, 5, 5, 0, 0, metrics)
    armed = []
    monkeypatch.setattr(guard, "_arm", lambda: armed.append(guard.stage))
    monkeypatch.setattr(guard, "_stop_timers", lambda: None)
    returned = []
    with pytest.raises(TimeoutError, match="^" + reason + "$"):
        with guard.phase("validation"):
            try:
                if reason.startswith("INGEST"):
                    guard._overall_cpu_expired(None, None)
                else:
                    clocks[0] = 2.
                    guard._expired(None, None)
            except TimeoutError:
                clocks[0] = 0.  # No elapsed overrun at phase end: use recorded signal only.
            returned.append(True)
    assert returned == [True]
    assert armed == ["validation"]
    assert guard.stage is None
    assert metrics["timer_failure_reason"] == reason
    assert metrics["validation_cpu_time"] >= 0
    assert metrics["validation_wall_time"] >= 0
