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


def test_only_a_frozen_unchanged_judge_build_is_reused(pipeline, tmp_path):
    judge = tmp_path / "judge"
    files = {"input-task.json": {"a": 1}, "case-sources.json": {"x": {"label": "success"}}}
    for name, value in files.items():
        pipeline.write(judge / name, value)
    pipeline.write(judge / "build" / "build.json", {"status": "frozen"})
    assert pipeline._reusable_judge(judge, files)
    assert not pipeline._reusable_judge(judge, {**files, "case-sources.json": {"x": {"label": "failure"}}})
    for status in ("validation_failed", "building"):  # exhausted or interrupted builds start fresh
        pipeline.write(judge / "build" / "build.json", {"status": status})
        assert not pipeline._reusable_judge(judge, files)
    pipeline.write(judge / "build" / "build.json", {"status": "frozen"})
    (judge / "input-task.json").write_text('{"a": ')  # interrupted write
    assert not pipeline._reusable_judge(judge, files)


def test_compiler_identity_change_sets_the_frozen_build_aside(pipeline, tmp_path):
    from datafarm.judge.protocol import JudgeError
    judge = tmp_path / "judge"
    files = {"input-task.json": {"a": 1}, "input-scene.json": {}, "input-observations.json": {}}
    for name, value in files.items():
        pipeline.write(judge / name, value)
    pipeline.write(judge / "build" / "build.json", {"status": "frozen"})
    calls = []

    def build(deps):
        calls.append(deps)
        if len(calls) == 1:  # 输入没变但提供方指纹/编译器源码变了：compiler 拒绝复用
            raise JudgeError("Build inputs/code changed; create a new task version/work directory")
        return {"status": "frozen"}
    assert pipeline._build_judge(tmp_path, judge, files, build, JudgeError) == {"status": "frozen"}
    assert len(calls) == 2
    assert (tmp_path / "judge.previous-1" / "build" / "build.json").is_file()
    assert (judge / "input-task.json").is_file()
    other = JudgeError("Build locked; inspect active process")
    with pytest.raises(JudgeError, match="locked"):
        pipeline._build_judge(tmp_path, judge, files, lambda deps: (_ for _ in ()).throw(other), JudgeError)


def test_accept_config_runtime_paths_come_from_the_stage_command(pipeline, tmp_path, monkeypatch):
    for name, value in (("refs/scene.json", {"store": "s", "prepared": "p", "scene_ref": {}}),
                        ("task/task-table.json", {"tasks": [{"task_ref": {}}]}),
                        ("judge/task-contract-ref.json", {}), ("judge/freeze.json", {"bundle": "b", "sha256": "c"})):
        pipeline.write(tmp_path / name, value)
    import datafarm.adapters.sandbox.scene_proot as scene_proot
    seen = []
    monkeypatch.setattr(scene_proot, "validate_runtime", seen.append)
    # 路径走命令行，属于 e2e 阶段身份的一部分：换路径会让阶段重跑
    assert pipeline.main(["accept-config", "--work", str(tmp_path), "--proot", "/elsewhere/proot",
                          "--expert-python", "/elsewhere/python3"]) == 0
    runtime = json.loads((tmp_path / "accept" / "accept-config.json").read_text())["expert_runtime"]
    assert runtime["executable"] == "/elsewhere/proot" and runtime["python"] == "/elsewhere/python3"
    assert runtime["stdlib"] == pipeline.RUNTIME_DEFAULTS["stdlib"]
    assert seen == [runtime]
