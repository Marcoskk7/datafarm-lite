"""CPU lifecycle regressions; AST branch isolation is not a simulator run."""
import ast
import gc
import json
from pathlib import Path
from types import SimpleNamespace
import weakref

import pytest
from test_isaac_qualification_contract import runner


class Payload(dict):
    """Weak-referenceable stand-in, not evidence of real physics."""


class Timing:
    def __init__(self, *_): pass
    def wrap(self, _name, call): return call
    def close(self): pass


@pytest.mark.parametrize("failure", [None, "capture", "summary"])
def test_actual_post_recording_branch_releases_episode_before_pipeline(tmp_path, failure):
    tree = ast.parse(Path(runner.__file__).read_text(encoding="utf-8"))
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == "live_run")
    # Select the actual contiguous producer branch, preserving its try/finally,
    # summary, writes and pipeline invocation rather than rewriting its logic.
    block = next(n.body for n in ast.walk(function) if isinstance(n, ast.With)
                 and any(isinstance(s, ast.Assign) and any(isinstance(t, ast.Name)
                         and t.id == "episode" for t in s.targets) for s in n.body))
    start = next(i for i, n in enumerate(block) if isinstance(n, ast.Assign)
                 and any(isinstance(t, ast.Name) and t.id == "episode" for t in n.targets))
    body = block[start:]
    fn = ast.FunctionDef(name="branch", args=ast.arguments(posonlyargs=[], args=[],
        kwonlyargs=[], kw_defaults=[], defaults=[]), body=body, decorator_list=[])
    module = ast.fix_missing_locations(ast.Module(body=[fn], type_ignores=[]))
    refs, events = [], []
    measurement = Payload(rows=[{"vertices": [[0., -0.0, 1.]]}])
    measurement_ref = weakref.ref(measurement)
    rows = measurement["rows"]
    other_resource = object()
    resources = {"measurement_capture": measurement, "api": other_resource}
    del measurement

    def load(_ref):
        payload = Payload(state_trace=[{"large": [0] * 1000}])
        refs.append(weakref.ref(payload))
        return {"payload": payload}

    def finish(**kwargs):
        assert kwargs["episode"] is refs[0]()
        assert measurement_ref() is resources["measurement_capture"]
        events.append("capture")
        if failure == "capture": raise RuntimeError("capture fixture failure")
        return {"episode_ref": kwargs["episode_ref"]}

    def summary(episode, _target):
        assert episode is refs[0]()
        assert measurement_ref() is resources["measurement_capture"]
        events.append("summary")
        if failure == "summary": raise RuntimeError("summary fixture failure")
        return {"states": len(episode["state_trace"])}

    def pipeline(*_):
        gc.collect()
        assert refs[0]() is None, "producer retained the complete Episode"
        assert measurement_ref() is None, "producer retained measurement capture"
        assert resources == {"api": other_resource}
        assert rows == [{"vertices": [[0., -0.0, 1.]]}], "measurement data mutated"
        events.append("pipeline")

    ns = dict(resources=resources, store=SimpleNamespace(load=load), ArtifactRef=SimpleNamespace(from_dict=lambda x: x),
        outcome={"episode_ref": {"id": "cpu"}}, report={"provenance": {}},
        spec={"engine": "cpu"}, capture=SimpleNamespace(finish=finish),
        config={"scene_ref": {}, "task_ref": {}, "strategy_provenance": {},
                "interaction_entity_id": "object.a"}, resolved={"asset_refs": []},
        graph={"runtime_profile": {}}, expert_ref={}, output=tmp_path,
        manifest_engine_versions=lambda *_: {}, PrivateProgressTiming=Timing,
        measured_summary=summary, finish_pipeline=pipeline, atomic_write_json=lambda *_: None)
    exec(compile(module, runner.__file__, "exec"), ns)
    if failure:
        with pytest.raises(RuntimeError, match=failure + " fixture failure"):
            ns["branch"]()
        assert measurement_ref() is resources["measurement_capture"]
        assert resources["api"] is other_resource
        assert "pipeline" not in events
        assert rows == [{"vertices": [[0., -0.0, 1.]]}]
    else:
        assert ns["branch"]()["state_action_summary"] == {"states": 1}
        assert events == ["capture", "summary", "pipeline"]


@pytest.mark.parametrize("export_code", [0, 2])
def test_export_loads_full_episode_only_after_success(tmp_path, monkeypatch, export_code):
    events, refs = [], []
    report = {"capture": {"capture_ref": {"id": "capture"}, "episode_ref": {"id": "episode"}}}

    def load(_):
        events.append("load")
        payload = Payload(state_trace=[{"large": [1] * 1000}])
        refs.append(weakref.ref(payload))
        return {"payload": payload}

    def run(command, **kwargs):
        assert not refs, "Episode loaded while a separate consumer is running"
        if "--review" in command:
            events.append("quality")
            directory = tmp_path / "quality"
            directory.mkdir()
            (directory / "quality-ref.json").write_text(json.dumps({"quality_receipt_ref": {"id": "receipt"}}))
            assert kwargs["check"] is True
            return SimpleNamespace(returncode=0)
        events.append("export")
        return SimpleNamespace(returncode=export_code, stdout='{"cpu": true}', stderr="preserved stderr")

    def readback(path, episode, **kwargs):
        events.append("readback")
        assert episode is refs[0]()
        assert kwargs["episode_ref"] == report["capture"]["episode_ref"]
        assert kwargs["capture_ref"] == report["capture"]["capture_ref"]
        assert kwargs["receipt_ref"] == report["quality_receipt"]["quality_receipt_ref"]
        assert kwargs["segment"] == [0, 1]
        return {"status": "READ_BACK"}

    monkeypatch.setattr(runner.subprocess, "run", run)
    monkeypatch.setattr(runner, "readback", readback)
    monkeypatch.setattr(runner.ArtifactRef, "from_dict", lambda x: x)
    store = SimpleNamespace(root=tmp_path / "store", load=load)
    runner.finish_pipeline(report, {"quality_spec_ref": {}, "export": True,
                                   "export_segment": [0, 1]}, store, tmp_path)
    gc.collect()
    assert events == (["quality", "export", "load", "readback"] if export_code == 0 else ["quality", "export"])
    assert all(ref() is None for ref in refs)
    assert (tmp_path / "export.stderr.txt").read_text() == "preserved stderr"
    assert report["export"]["status"] == ("QUALITY_GATED_EXPORTED" if export_code == 0 else "BLOCKED")
    if export_code: assert "hdf5_readback" not in report
