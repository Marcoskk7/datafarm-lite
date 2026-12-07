"""block-stack stage glue: reruns keep evidence, a failed verdict stops the stage, runtime paths are overridable."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture()
def pipeline():
    spec = importlib.util.spec_from_file_location("block_stack_stage_pipeline",
                                                  ROOT / "examples/task/block-stack/stage_pipeline.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_accept_rerun_keeps_the_previous_rollout(pipeline, tmp_path, monkeypatch):
    rollout = tmp_path / "accept" / "rollout"
    rollout.mkdir(parents=True)
    (rollout / "episode-ref.json").write_text("{}")
    (tmp_path / "accept" / "accept-config.json").write_text("{}")
    calls = []
    import datafarm.entry.scene_job as scene_job
    monkeypatch.setattr(scene_job, "main", lambda argv: calls.append(argv) or 0)
    assert pipeline.cmd_accept(tmp_path, 0) == 0
    assert (tmp_path / "accept" / "rollout.previous-1" / "episode-ref.json").is_file()
    assert calls


@pytest.mark.parametrize("result,code", [({"outcome": "success", "success": True}, 0),
                                         ({"outcome": "failure", "success": False}, 2)])
def test_judge_eval_exit_follows_the_verdict(pipeline, tmp_path, monkeypatch, result, code):
    for name, value in (("refs/scene.json", {"store": str(tmp_path / "store")}),
                        ("accept/rollout/episode-ref.json", {"episode_ref": {"sha256": "a"}}),
                        ("judge/task-contract-ref.json", {}), ("judge/freeze.json", {"bundle": "b", "sha256": "c"})):
        pipeline.write(tmp_path / name, value)
    import datafarm.judge.contract_binding as binding
    monkeypatch.setattr(binding, "evaluate_episode", lambda *a, **k: ({"result": result}, None))
    assert pipeline.cmd_judge_eval(tmp_path) == code
    assert json.loads((tmp_path / "accept" / "verdict.json").read_text()) == result


def test_same_judge_inputs_resume_and_changed_inputs_set_aside(pipeline, tmp_path):
    judge = tmp_path / "judge"
    files = {"input-task.json": {"a": 1}, "case-sources.json": {"x": {"label": "success"}}}
    for name, value in files.items():
        pipeline.write(judge / name, value)
    assert pipeline._same_judge_inputs(judge, files)
    assert not pipeline._same_judge_inputs(judge, {**files, "case-sources.json": {"x": {"label": "failure"}}})


def test_accept_config_runtime_paths_come_from_the_environment(pipeline, tmp_path, monkeypatch):
    for name, value in (("refs/scene.json", {"store": "s", "prepared": "p", "scene_ref": {}}),
                        ("task/task-table.json", {"tasks": [{"task_ref": {}}]}),
                        ("judge/task-contract-ref.json", {}), ("judge/freeze.json", {"bundle": "b", "sha256": "c"})):
        pipeline.write(tmp_path / name, value)
    import datafarm.adapters.sandbox.scene_proot as scene_proot
    seen = []
    monkeypatch.setattr(scene_proot, "validate_runtime", seen.append)
    monkeypatch.setenv("BLOCK_STACK_PROOT", "/elsewhere/proot")
    monkeypatch.setenv("BLOCK_STACK_EXPERT_PYTHON", "/elsewhere/python3")
    monkeypatch.delenv("BLOCK_STACK_EXPERT_STDLIB", raising=False)
    assert pipeline.cmd_accept_config(tmp_path) == 0
    runtime = json.loads((tmp_path / "accept" / "accept-config.json").read_text())["expert_runtime"]
    assert runtime["executable"] == "/elsewhere/proot" and runtime["python"] == "/elsewhere/python3"
    assert runtime["stdlib"] == pipeline.RUNTIME_ENV["stdlib"][1]
    assert seen == [runtime]
