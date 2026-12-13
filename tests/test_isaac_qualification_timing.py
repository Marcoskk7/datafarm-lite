"""Private timing software checks, not simulator performance/acceptance."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location("qualification_timing_test", Path(__file__).resolve().parents[1] / "tools/isaac_lab_qualification.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def rows(path):
    return [json.loads(line) for p in (path / "diagnostic").glob("progress-timing-*.jsonl")
            for line in p.read_text().splitlines()]


def test_return_identity_no_payload_and_start_flushed(tmp_path):
    timing = runner.PrivateProgressTiming(tmp_path)
    payload = {"secret": "DO_NOT_LOG", "actions": [1, 2], "vertices": [3]}
    def operation(value):
        assert rows(tmp_path)[-1]["status"] == "START"
        return value
    assert timing.wrap("recording", operation)(payload) is payload
    timing.close()
    events = rows(tmp_path)
    assert [e["status"] for e in events] == ["START", "END"]
    assert events[1]["elapsed_s"] >= 0
    assert events[1]["monotonic_s"] >= events[0]["monotonic_s"]
    assert "DO_NOT_LOG" not in json.dumps(events)
    assert set(events[0]) == {"schema", "phase", "status", "wall_time_utc", "monotonic_s", "pid", "scope"}


def test_exception_identity_no_message_logged(tmp_path):
    timing = runner.PrivateProgressTiming(tmp_path)
    failure = RuntimeError("private raw payload DO_NOT_LOG")
    def operation(): raise failure
    with pytest.raises(RuntimeError) as error: timing.wrap("measurement.export", operation)()
    assert error.value is failure
    timing.close()
    assert [r["status"] for r in rows(tmp_path)] == ["START", "ERROR"]
    assert "DO_NOT_LOG" not in json.dumps(rows(tmp_path))


def test_logging_write_failures_never_replace_result_or_exception(tmp_path):
    timing = runner.PrivateProgressTiming(None)
    class Broken:
        def write(self, *_): raise OSError("full disk")
        def close(self): raise OSError("close failed")
    timing.handle = Broken()
    sentinel = object()
    assert timing.wrap("recording", lambda: sentinel)() is sentinel
    failure = ValueError("original")
    def fail(): raise failure
    with pytest.raises(ValueError) as error: timing.wrap("recording", fail)()
    assert error.value is failure
    timing.close()


def test_exclusive_logs_never_overwrite_prior_attempt(tmp_path):
    first = runner.PrivateProgressTiming(tmp_path)
    first.wrap("recording", lambda: None)(); first.close()
    files = list((tmp_path / "diagnostic").glob("*.jsonl"))
    original = files[0].read_bytes()
    second = runner.PrivateProgressTiming(tmp_path)
    second.wrap("recording", lambda: None)(); second.close()
    assert len(list((tmp_path / "diagnostic").glob("*.jsonl"))) == 2
    assert files[0].read_bytes() == original


@pytest.mark.parametrize("fail", [False, True])
def test_record_online_scope_restore_and_identical_semantics(tmp_path, monkeypatch, fail):
    from datafarm.entry import scene_rollout
    from datafarm.kernel import episode_measurements
    original_recorder = scene_rollout.EpisodeRecorder
    original_binder = scene_rollout.bind_isaac_tcp_control
    export_result, bind_result, storage_result, outcome = object(), object(), object(), object()
    measurement = SimpleNamespace(export=lambda value: export_result)
    store = SimpleNamespace(put_document=lambda value: storage_result)
    original_export, original_storage = measurement.export, store.put_document
    def bind(*args, **kwargs): return bind_result
    monkeypatch.setattr(episode_measurements, "bind_measurements", bind)
    failure = RuntimeError("original failure")
    def record(**kwargs):
        assert measurement.export({"secret": "DO_NOT_LOG"}) is export_result
        assert episode_measurements.bind_measurements(None, None) is bind_result
        assert store.put_document(None) is storage_result
        if fail: raise failure
        return outcome
    monkeypatch.setattr(scene_rollout, "record_scene_episode", record)
    call = lambda: runner.record_online({"measurement_capture": measurement, "store": store}, None,
                                        {"attempt_id": "attempt.test"}, diagnostic_output=tmp_path)
    if fail:
        with pytest.raises(RuntimeError) as error: call()
        assert error.value is failure
    else:
        assert call() is outcome
    assert scene_rollout.EpisodeRecorder is original_recorder
    assert scene_rollout.bind_isaac_tcp_control is original_binder
    assert episode_measurements.bind_measurements is bind
    assert measurement.export is original_export and store.put_document is original_storage
    events = rows(tmp_path)
    assert events[0]["phase"] == "recording" and events[0]["status"] == "START"
    assert events[-1]["status"] == ("ERROR" if fail else "END")
    assert {r["phase"] for r in events} == {"recording", "measurement.export", "measurement.bind", "storage.put_document"}


@pytest.mark.parametrize("fail", [False, True])
def test_recorder_finish_document_timed_without_semantic_change(tmp_path, monkeypatch, fail):
    from datafarm.entry import scene_rollout
    from datafarm.expert.episode import EpisodeRecorder
    finish_result, document_result = object(), object()
    failure = RuntimeError("private failure")
    def finish(self, status, reason):
        if fail: raise failure
        return finish_result
    def document(self, payload, **kwargs): return document_result
    monkeypatch.setattr(EpisodeRecorder, "finish", finish)
    monkeypatch.setattr(EpisodeRecorder, "document", document)
    def record(**kwargs):
        recorder = object.__new__(scene_rollout.EpisodeRecorder)
        recorder.states = []; recorder.actions = []
        assert recorder.document(None, created_at="unused") is document_result
        if fail:
            with pytest.raises(RuntimeError) as error: recorder.finish("failed", "original")
            assert error.value is failure
        else:
            assert recorder.finish("completed", "original") is finish_result
        return finish_result
    monkeypatch.setattr(scene_rollout, "record_scene_episode", record)
    assert runner.record_online({}, None, {"attempt_id": "attempt.test"}, diagnostic_output=tmp_path) is finish_result
    events = rows(tmp_path)
    assert [r["status"] for r in events if r["phase"] == "recorder.finish"] == ["START", "ERROR" if fail else "END"]
    assert [r["status"] for r in events if r["phase"] == "recorder.document"] == ["START", "END"]


def test_exclusive_collision_disables_logging_without_truncation(tmp_path, monkeypatch):
    import uuid
    directory = tmp_path / "diagnostic"; directory.mkdir()
    existing = directory / "progress-timing-fixed.jsonl"; existing.write_text("prior attempt\n")
    monkeypatch.setattr(uuid, "uuid4", lambda: SimpleNamespace(hex="fixed"))
    timing = runner.PrivateProgressTiming(tmp_path)
    sentinel = object()
    assert timing.wrap("recording", lambda: sentinel)() is sentinel
    timing.close()
    assert existing.read_text() == "prior attempt\n"
