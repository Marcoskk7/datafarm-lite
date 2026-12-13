"""Bounded private bind subphase diagnostics; no simulator qualification."""
from copy import deepcopy
from types import SimpleNamespace

import pytest
from test_isaac_qualification_timing import runner, rows


def test_recursive_module_copy_logs_only_outer_call(tmp_path, monkeypatch):
    from datafarm.kernel import measurement_geometry_codec as codec
    timing = runner.PrivateProgressTiming(tmp_path)
    original = codec.deepcopy
    monkeypatch.setattr(codec, "deepcopy", timing.wrap_outer("codec.deepcopy", original, log_limit=1))
    value = {"DO_NOT_LOG": [[1, 2], [3, 4]]}
    for _ in range(20):
        result = codec.deepcopy(value)
        assert result == value and result is not value
    timing.flush_aggregates(); timing.close()
    events = [r for r in rows(tmp_path) if r["phase"] == "codec.deepcopy"]
    assert [r["status"] for r in events] == ["START", "END", "AGGREGATE"]
    assert events[-1]["calls"] == 20 and events[-1]["errors"] == 0
    assert "DO_NOT_LOG" not in str(events)


@pytest.mark.parametrize("failure", [False, True])
def test_record_bind_targets_restore_and_preserve_results(tmp_path, monkeypatch, failure):
    from datafarm.entry import scene_rollout
    from datafarm.kernel import episode_measurements as m, measurement_geometry_codec as c
    targets = [(c, n) for n in ("compress_geometry", "_summary", "_prepare", "_canonical", "deepcopy")]
    targets += [(m, n) for n in ("_validate_measurements", "validate_sample_clock", "canonical_json_bytes",
                                "episode_digest", "trace_digest", "sha256_json")]
    sentinel = object(); error = RuntimeError("SECRET_NOT_LOGGED")
    originals = {}
    for module, name in targets:
        def original(*args, **kwargs): return sentinel
        monkeypatch.setattr(module, name, original)
        originals[(module, name)] = original
    def record(**kwargs):
        for module, name in targets:
            assert getattr(module, name)("SECRET_NOT_LOGGED") is sentinel
        if failure: raise error
        return sentinel
    monkeypatch.setattr(scene_rollout, "record_scene_episode", record)
    if failure:
        with pytest.raises(RuntimeError) as exc:
            runner.record_online({}, None, {"attempt_id": "test"}, diagnostic_output=tmp_path)
        assert exc.value is error
    else:
        assert runner.record_online({}, None, {"attempt_id": "test"}, diagnostic_output=tmp_path) is sentinel
    assert all(getattr(module, name) is original for (module, name), original in originals.items())
    events = rows(tmp_path)
    assert "SECRET_NOT_LOGGED" not in str(events)
    assert all(any(e["phase"].endswith("." + name) and e["status"] == "END" for e in events) for _, name in targets)


def test_outer_exception_depth_recovers_and_failed_logging_is_inert(monkeypatch):
    timing = runner.PrivateProgressTiming(None)
    class Broken:
        def write(self, *_): raise OSError("full")
        def close(self): raise OSError("full")
    timing.handle = Broken()
    error = KeyboardInterrupt("original")
    def op(fail):
        if fail: raise error
        return marker
    marker = object(); wrapped = timing.wrap_outer("codec._summary", op)
    with pytest.raises(KeyboardInterrupt) as exc: wrapped(True)
    assert exc.value is error
    assert wrapped(False) is marker
    assert timing.call_stats["codec._summary"]["calls"] == 2
    assert timing.call_stats["codec._summary"]["errors"] == 1
    timing.flush_aggregates(); timing.close()


def test_actual_codec_and_binding_preserve_wire_and_caps(tmp_path, monkeypatch):
    from datafarm.entry import scene_rollout
    from datafarm.kernel import episode_measurements as m, measurement_geometry_codec as c
    from test_episode_measurements_v1 import episode, capture
    from datafarm.kernel.io import canonical_json_bytes
    ep, raw = episode(), capture()
    for row in raw["hard_substeps"]:
        row["cooked_geometry"] = {"vertices_world_m": [[i, -0.0, 1.0] for i in range(32)]}
    expected = m.bind_measurements(ep, raw, compact_geometry=True)
    before = canonical_json_bytes(raw)
    def record(**kwargs):
        result = m.bind_measurements(ep, raw, compact_geometry=True)
        assert canonical_json_bytes(result) == canonical_json_bytes(expected)
        assert canonical_json_bytes(raw) == before
        assert result is not raw
        return result
    monkeypatch.setattr(scene_rollout, "record_scene_episode", record)
    runner.record_online({}, None, {"attempt_id": "test"}, diagnostic_output=tmp_path)
    monkeypatch.setattr(c, "MAX_INPUT_BYTES", 1)
    with pytest.raises(ValueError):
        runner.record_online({}, None, {"attempt_id": "test"}, diagnostic_output=tmp_path)
    assert canonical_json_bytes(raw) == before


@pytest.mark.parametrize("fail_operation", [False, True])
def test_aggregate_hook_failure_preserves_operation_and_depth(tmp_path, monkeypatch, fail_operation):
    timing = runner.PrivateProgressTiming(tmp_path)
    failure = ValueError("ORIGINAL_NOT_LOGGED")
    marker = object(); invocations = []
    def broken(): raise RuntimeError("aggregate failure")
    monkeypatch.setattr(timing, "flush_aggregates", broken)
    def operation(fail):
        invocations.append(fail)
        if fail: raise failure
        return marker
    wrapped = timing.wrap_outer("codec._prepare", operation)
    if fail_operation:
        with pytest.raises(ValueError) as exc: wrapped(True)
        assert exc.value is failure
    else:
        assert wrapped(False) is marker
    assert wrapped(False) is marker
    assert timing.call_stats["codec._prepare"]["calls"] == 2
    assert len(invocations) == 2
    assert len([r for r in rows(tmp_path) if r["status"] == "START"]) == 2
    timing.close()


@pytest.mark.parametrize("fail_operation", [False, True])
def test_final_aggregate_failure_still_restores_and_closes(tmp_path, monkeypatch, fail_operation):
    from datafarm.entry import scene_rollout
    from datafarm.kernel import episode_measurements
    original = episode_measurements.bind_measurements
    closed = []; marker = object(); failure = RuntimeError("original")
    def broken(self): raise KeyboardInterrupt("diagnostic hook")
    monkeypatch.setattr(runner.PrivateProgressTiming, "flush_aggregates", broken)
    close = runner.PrivateProgressTiming.close
    def tracked(self):
        closed.append(self)
        close(self)
    monkeypatch.setattr(runner.PrivateProgressTiming, "close", tracked)
    def record(**kwargs):
        if fail_operation: raise failure
        return marker
    monkeypatch.setattr(scene_rollout, "record_scene_episode", record)
    if fail_operation:
        with pytest.raises(RuntimeError) as exc:
            runner.record_online({}, None, {"attempt_id": "test"}, diagnostic_output=tmp_path)
        assert exc.value is failure
    else:
        assert runner.record_online({}, None, {"attempt_id": "test"}, diagnostic_output=tmp_path) is marker
    assert episode_measurements.bind_measurements is original
    assert len(closed) == 1 and closed[0].handle.closed


def test_short_elapsed_uses_nanosecond_clock_without_changing_log_timestamp(tmp_path, monkeypatch):
    import time
    clock = iter([1_000_000_000, 1_000_000_125, 2_000_000_000, 2_000_000_250])
    monkeypatch.setattr(time, "perf_counter_ns", lambda: next(clock))
    monkeypatch.setattr(time, "monotonic", lambda: 100.0)
    timing = runner.PrivateProgressTiming(tmp_path)
    wrapped = timing.wrap_outer("codec._canonical", lambda: None)
    wrapped(); wrapped(); timing.close()
    assert timing.call_stats["codec._canonical"]["total_elapsed_s"] == pytest.approx(375e-9)
    ends = [r for r in rows(tmp_path) if r["status"] == "END"]
    assert [r["elapsed_s"] for r in ends] == pytest.approx([125e-9, 250e-9])
    assert all(r["monotonic_s"] == 100.0 for r in rows(tmp_path))
