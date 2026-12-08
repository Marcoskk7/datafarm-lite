"""Thin e2e runner: config, plan, resume, stop-on-failure, approval and evidence."""
from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import sys
import time

import pytest

from datafarm.entry import e2e
from datafarm.kernel.io import sha256_file

PY = sys.executable


def write_code(name: str, text: str) -> str:
    return (f"import os, pathlib; pathlib.Path(os.environ['E2E_WORK'], {name!r})"
            f".write_text({text!r})")


def append_code(name: str) -> str:
    return ("import os, pathlib; p = pathlib.Path(os.environ['E2E_WORK'], " + repr(name) + "); "
            "p.write_text((p.read_text() if p.exists() else '') + 'x')")


def read_write_code(source: str, target: str, suffix: str = "") -> str:
    return (f"import os, pathlib; w = pathlib.Path(os.environ['E2E_WORK']); "
            f"(w / {target!r}).write_text((w / {source!r}).read_text() + {suffix!r})")


def stage(stage_id: str, code: str, *, inputs=(), outputs=None, **extra):
    return {"id": stage_id, "command": [PY, "-c", code],
            "inputs": list(inputs), "outputs": [f"{stage_id}.txt"] if outputs is None else list(outputs),
            **extra}


def config_path(tmp_path: Path, stages, **overrides) -> Path:
    value = {"schema": e2e.SCHEMA, "run_id": "smoke", "work": str(tmp_path / "work"),
             "stages": stages, **overrides}
    path = tmp_path / "e2e.json"
    path.write_text(json.dumps(value), encoding="utf-8")
    return path


def manifest(tmp_path: Path) -> dict:
    return json.loads((tmp_path / "work" / "e2e-run.json").read_text(encoding="utf-8"))


def statuses(value: dict) -> list[tuple[str, str]]:
    return [(item["id"], item["status"]) for item in value["stages"]]


def test_dry_run_plan_does_not_execute(tmp_path):
    path = config_path(tmp_path, [stage("one", write_code("one.txt", "one"))])
    assert e2e.main(["run", "--config", str(path), "--dry-run"]) == 0
    plan = json.loads((tmp_path / "work" / "e2e-plan.json").read_text(encoding="utf-8"))
    assert plan["stages"][0]["would_skip"] is False
    assert not (tmp_path / "work" / "one.txt").exists()


def test_missing_prerequisite_files_fail_before_any_stage(tmp_path, capsys):
    path = config_path(tmp_path, [
        stage("one", write_code("one.txt", "one")),
        stage("model", "pass", prerequisites={"files": ["{work}/{provider}", "other.json"]}),
        stage("judge", "pass", prerequisites={"files": ["{work}/{provider}"]}),
    ], variables={"provider": "provider.json"})
    with pytest.raises(SystemExit) as error:
        e2e.main(["run", "--config", str(path), "--approve-model"])
    assert error.value.code == 2
    output = capsys.readouterr().err
    assert "missing stage prerequisites" in output
    assert f"model: file {tmp_path / 'work' / 'provider.json'}" in output
    assert f"model: file {tmp_path / 'work' / 'other.json'}" in output
    assert f"judge: file {tmp_path / 'work' / 'provider.json'}" in output
    assert not (tmp_path / "work" / "one.txt").exists()
    assert not (tmp_path / "work" / "stages").exists()


def test_missing_prerequisite_env_names_are_all_reported(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("E2E_TEST_API_KEY", raising=False)
    monkeypatch.delenv("E2E_TEST_BASE_URL", raising=False)
    path = config_path(tmp_path, [
        stage("model", "pass", prerequisites={"env": ["E2E_TEST_API_KEY", "E2E_TEST_BASE_URL"]}),
    ])
    with pytest.raises(SystemExit) as error:
        e2e.main(["run", "--config", str(path)])
    assert error.value.code == 2
    output = capsys.readouterr().err
    assert "model: env E2E_TEST_API_KEY" in output
    assert "model: env E2E_TEST_BASE_URL" in output
    assert not (tmp_path / "work" / "stages").exists()


def test_dry_run_also_rejects_missing_prerequisites(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("E2E_TEST_API_KEY", raising=False)
    path = config_path(tmp_path, [stage("model", "pass", prerequisites={
        "files": ["provider.json"], "env": ["E2E_TEST_API_KEY"],
    })])
    with pytest.raises(SystemExit) as error:
        e2e.main(["run", "--config", str(path), "--dry-run"])
    assert error.value.code == 2
    output = capsys.readouterr().err
    assert f"model: file {tmp_path / 'work' / 'provider.json'}" in output
    assert "model: env E2E_TEST_API_KEY" in output
    assert not (tmp_path / "work" / "e2e-plan.json").exists()


@pytest.mark.parametrize("dry_run", [False, True])
def test_skipped_stage_prerequisites_are_not_checked(tmp_path, monkeypatch, dry_run):
    work = tmp_path / "work"
    work.mkdir()
    provider = work / "provider.json"
    provider.write_text("not JSON", encoding="utf-8")
    monkeypatch.setenv("E2E_TEST_API_KEY", "")
    path = config_path(tmp_path, [
        stage("model", write_code("model.txt", "ok"), requires_approval=True, prerequisites={
            "files": ["provider.json"], "env": ["E2E_TEST_API_KEY"],
        }),
        stage("next", write_code("next.txt", "ok")),
    ])
    assert e2e.main(["run", "--config", str(path), "--approve-model"]) == 0
    provider.unlink()
    monkeypatch.delenv("E2E_TEST_API_KEY")
    (work / "next.txt").unlink()
    assert e2e.main(["run", "--config", str(path)] + (["--dry-run"] if dry_run else [])) == 0
    if dry_run:
        plan = json.loads((work / "e2e-plan.json").read_text())
        assert plan["stages"][0]["would_skip"] is True
        assert plan["stages"][1]["would_skip"] is False
    else:
        assert statuses(manifest(tmp_path)) == [("model", "skipped"), ("next", "ok")]
    for flags in (["--force"], ["--retry-stage", "model"]):
        with pytest.raises(SystemExit) as error:
            e2e.main(["run", "--config", str(path), *flags] + (["--dry-run"] if dry_run else []))
        assert error.value.code == 2


@pytest.mark.parametrize("dry_run", [False, True])
def test_prerequisites_after_stop_are_not_checked(tmp_path, dry_run):
    path = config_path(tmp_path, [
        stage("one", write_code("one.txt", "ok")),
        stage("model", "pass", prerequisites={"files": ["missing.json"]}),
    ])
    assert e2e.main(["run", "--config", str(path), "--stop-after", "one"]
                    + (["--dry-run"] if dry_run else [])) == 0


@pytest.mark.parametrize("dry_run", [False, True])
def test_prerequisite_secret_values_never_appear(tmp_path, monkeypatch, capsys, dry_run):
    secret = "secret-value-must-not-appear"
    monkeypatch.setenv("E2E_TEST_API_KEY", secret)
    monkeypatch.delenv("E2E_TEST_MISSING", raising=False)
    path = config_path(tmp_path, [stage("model", "pass", prerequisites={
        "env": ["E2E_TEST_API_KEY", "E2E_TEST_MISSING"], "files": ["missing.json"],
    })])
    with pytest.raises(SystemExit) as error:
        e2e.main(["run", "--config", str(path)] + (["--dry-run"] if dry_run else []))
    assert error.value.code == 2
    captured = capsys.readouterr()
    assert "model: env E2E_TEST_MISSING" in captured.err
    assert "model: env E2E_TEST_API_KEY" not in captured.err
    assert secret not in captured.out + captured.err
    assert all(secret not in item.read_text() for item in (tmp_path / "work").rglob("*")
               if item.is_file())


@pytest.mark.parametrize("dry_run", [False, True])
def test_prerequisite_env_can_be_supplied_by_stage(tmp_path, monkeypatch, dry_run):
    monkeypatch.delenv("E2E_TEST_API_KEY", raising=False)
    path = config_path(tmp_path, [
        stage("model", write_code("model.txt", "ok"), env={"E2E_TEST_API_KEY": ""},
              prerequisites={"env": ["E2E_TEST_API_KEY", "E2E_WORK"]}),
    ])
    assert e2e.main(["run", "--config", str(path)] + (["--dry-run"] if dry_run else [])) == 0


def test_dry_run_does_not_print_present_secret(tmp_path, monkeypatch, capsys):
    secret = "secret-value-must-not-appear"
    monkeypatch.setenv("E2E_TEST_API_KEY", secret)
    path = config_path(tmp_path, [stage("model", "pass", prerequisites={"env": ["E2E_TEST_API_KEY"]})])
    assert e2e.main(["run", "--config", str(path), "--dry-run"]) == 0
    captured = capsys.readouterr()
    assert secret not in captured.out + captured.err
    assert secret not in (tmp_path / "work" / "e2e-plan.json").read_text()


@pytest.mark.parametrize("prerequisites", [None, [], {"unknown": []}, {"files": "provider.json"},
                                           {"files": [""]}, {"env": [1]}])
def test_config_rejects_invalid_prerequisites(tmp_path, capsys, prerequisites):
    path = config_path(tmp_path, [stage("model", "pass", prerequisites=prerequisites)])
    with pytest.raises(SystemExit) as error:
        e2e.main(["run", "--config", str(path)])
    assert error.value.code == 2
    assert "model.prerequisites" in capsys.readouterr().err


def test_run_records_manifest_and_output_hashes(tmp_path):
    path = config_path(tmp_path, [stage("one", write_code("one.txt", "one"))])
    assert e2e.main(["run", "--config", str(path)]) == 0
    value = manifest(tmp_path)
    assert value["result"] == "completed" and value["approve_model"] is False
    assert statuses(value) == [("one", "ok")]
    output = tmp_path / "work" / "one.txt"
    assert value["stages"][0]["outputs"][0]["sha256"] == sha256_file(output)
    assert (tmp_path / "work" / "stages" / "one" / "identity.json").is_file()
    assert (tmp_path / "work" / "stages" / "one" / "stdout.log").is_file()


def test_resume_skips_unchanged_and_force_reruns(tmp_path):
    path = config_path(tmp_path, [stage("one", append_code("counter.txt"), outputs=["counter.txt"])])
    assert e2e.main(["run", "--config", str(path)]) == 0
    assert e2e.main(["run", "--config", str(path)]) == 0
    assert (tmp_path / "work" / "counter.txt").read_text() == "x"
    assert statuses(manifest(tmp_path)) == [("one", "skipped")]
    assert e2e.main(["run", "--config", str(path), "--force"]) == 0
    # The rerun starts without the previous output (moved to stages/one/previous-1).
    assert (tmp_path / "work" / "counter.txt").read_text() == "x"
    assert statuses(manifest(tmp_path)) == [("one", "ok")]


def test_changed_input_reruns_the_stage_and_downstream(tmp_path):
    (tmp_path / "work").mkdir()
    (tmp_path / "work" / "input.txt").write_text("a", encoding="utf-8")
    path = config_path(tmp_path, [
        stage("one", read_write_code("input.txt", "one.txt"), inputs=["input.txt"], outputs=["one.txt"]),
        stage("two", read_write_code("one.txt", "two.txt", "2"), inputs=["one.txt"], outputs=["two.txt"]),
    ])
    assert e2e.main(["run", "--config", str(path)]) == 0
    assert statuses(manifest(tmp_path)) == [("one", "ok"), ("two", "ok")]
    (tmp_path / "work" / "input.txt").write_text("b", encoding="utf-8")
    assert e2e.main(["run", "--config", str(path)]) == 0
    assert statuses(manifest(tmp_path)) == [("one", "ok"), ("two", "ok")]
    assert (tmp_path / "work" / "two.txt").read_text() == "b2"


def test_failure_stops_and_blocks_remaining(tmp_path):
    path = config_path(tmp_path, [
        stage("one", write_code("one.txt", "one")),
        stage("two", "raise SystemExit(3)"),
        stage("three", write_code("three.txt", "three")),
    ])
    assert e2e.main(["run", "--config", str(path)]) == 1
    value = manifest(tmp_path)
    assert value["result"] == "failed"
    assert statuses(value) == [("one", "ok"), ("two", "failed"), ("three", "blocked")]
    assert value["stages"][1]["exit_code"] == 3
    assert (tmp_path / "work" / "stages" / "two" / "failure.json").is_file()


def test_stop_after_marks_remaining_stopped(tmp_path):
    path = config_path(tmp_path, [
        stage("one", write_code("one.txt", "one")),
        stage("two", write_code("two.txt", "two")),
        stage("three", write_code("three.txt", "three")),
    ])
    assert e2e.main(["run", "--config", str(path), "--stop-after", "two"]) == 0
    value = manifest(tmp_path)
    assert value["result"] == "stopped"
    assert statuses(value) == [("one", "ok"), ("two", "ok"), ("three", "stopped")]


def test_approval_is_required_before_any_stage(tmp_path):
    path = config_path(tmp_path, [stage("one", write_code("one.txt", "one"), requires_approval=True)])
    assert e2e.main(["run", "--config", str(path)]) == 2
    assert manifest(tmp_path)["result"] == "needs-approval"
    assert not (tmp_path / "work" / "one.txt").exists()
    assert e2e.main(["run", "--config", str(path), "--approve-model"]) == 0
    assert manifest(tmp_path)["approve_model"] is True


def test_retry_stage_of_approved_stage_needs_approval_again(tmp_path):
    path = config_path(tmp_path, [stage("one", append_code("one.txt"), requires_approval=True)])
    assert e2e.main(["run", "--config", str(path), "--approve-model"]) == 0
    assert e2e.main(["run", "--config", str(path), "--retry-stage", "one"]) == 2
    assert manifest(tmp_path)["approval_required_for"] == ["one"]
    assert (tmp_path / "work" / "one.txt").read_text() == "x"


def test_missing_declared_output_fails(tmp_path):
    path = config_path(tmp_path, [stage("one", "pass", outputs=["missing.txt"])])
    assert e2e.main(["run", "--config", str(path)]) == 1
    assert manifest(tmp_path)["stages"][0]["reason"] == "missing_output"


@pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX-only")
def test_timeout_kills_the_stage_process_group(tmp_path):
    child_code = (
        "import os, pathlib, subprocess, time\n"
        "w = pathlib.Path(os.environ['E2E_WORK'])\n"
        "child = subprocess.Popen([" + repr(PY) + ", '-c', 'import time; time.sleep(60)'])\n"
        "(w / 'child.pid').write_text(str(child.pid))\n"
        "time.sleep(60)\n"
    )
    path = config_path(tmp_path, [{"id": "slow", "command": [PY, "-c", child_code],
                                   "outputs": ["done.txt"], "timeout_s": 1}])
    pid_file = tmp_path / "work" / "child.pid"
    try:
        assert e2e.main(["run", "--config", str(path)]) == 1
        value = manifest(tmp_path)
        assert value["stages"][0]["status"] == "failed"
        assert value["stages"][0]["reason"] == "timeout"
        pid = int(pid_file.read_text())
        deadline = time.time() + 5
        while time.time() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.05)
        else:
            pytest.fail("stage child survived the timeout")
    finally:
        if pid_file.is_file():
            pid = int(pid_file.read_text())
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def test_retry_stage_forces_it_and_downstream_only(tmp_path):
    path = config_path(tmp_path, [
        stage("one", write_code("one.txt", "one")),
        stage("two", write_code("two.txt", "two")),
        stage("three", write_code("three.txt", "three")),
    ])
    assert e2e.main(["run", "--config", str(path)]) == 0
    assert e2e.main(["run", "--config", str(path), "--retry-stage", "two"]) == 0
    assert statuses(manifest(tmp_path)) == [("one", "skipped"), ("two", "ok"), ("three", "ok")]


def test_source_pin_change_alone_reruns_nothing(tmp_path):
    stages = [stage("one", append_code("counter.txt"), outputs=["counter.txt"])]
    assert e2e.main(["run", "--config", str(config_path(tmp_path, stages, source_pin={"repo_commit": "a"}))]) == 0
    assert e2e.main(["run", "--config", str(config_path(tmp_path, stages, source_pin={"repo_commit": "b"}))]) == 0
    assert statuses(manifest(tmp_path)) == [("one", "skipped")]
    assert (tmp_path / "work" / "counter.txt").read_text() == "x"
    assert manifest(tmp_path)["source_pin"] == {"repo_commit": "b"}


def test_a_stage_naming_its_own_output_file_still_resumes(tmp_path):
    script = tmp_path / "make.py"
    script.write_text("import sys, pathlib; p = pathlib.Path(sys.argv[1]); "
                      "p.write_text((p.read_text() if p.exists() else '') + 'x')", encoding="utf-8")
    path = config_path(tmp_path, [{"id": "one", "command": [PY, str(script), "{work}/out.json"],
                                   "outputs": ["out.json"]}])
    assert e2e.main(["run", "--config", str(path)]) == 0
    assert e2e.main(["run", "--config", str(path)]) == 0
    assert statuses(manifest(tmp_path)) == [("one", "skipped")]
    assert (tmp_path / "work" / "out.json").read_text() == "x"


def test_edited_stage_script_reruns_that_stage_and_downstream_only(tmp_path):
    (tmp_path / "work").mkdir()
    scripts = {}
    for name in ("one", "two", "three"):
        scripts[name] = tmp_path / f"{name}.py"
        scripts[name].write_text(append_code(f"{name}.txt"), encoding="utf-8")
    stages = [{"id": name, "command": [PY, str(scripts[name])], "outputs": [f"{name}.txt"],
               "inputs": [] if name == "one" else [f"{prev}.txt"]}
              for name, prev in (("one", None), ("two", "one"), ("three", "two"))]
    path = config_path(tmp_path, stages)
    assert e2e.main(["run", "--config", str(path)]) == 0
    scripts["two"].write_text(append_code("two.txt") + "  # edited", encoding="utf-8")
    assert e2e.main(["run", "--config", str(path)]) == 0
    # three reruns only if two's output changed; append_code from scratch rewrites the same bytes.
    assert statuses(manifest(tmp_path)) == [("one", "skipped"), ("two", "ok"), ("three", "skipped")]
    assert (tmp_path / "work" / "one.txt").read_text() == "x"


def test_rerun_moves_previous_outputs_aside(tmp_path):
    path = config_path(tmp_path, [stage("one", append_code("counter.txt"), outputs=["counter.txt"])])
    assert e2e.main(["run", "--config", str(path)]) == 0
    assert e2e.main(["run", "--config", str(path), "--force"]) == 0
    previous = tmp_path / "work" / "stages" / "one" / "previous-1" / "counter.txt"
    assert previous.read_text() == "x"
    assert (tmp_path / "work" / "counter.txt").read_text() == "x"  # the rerun started from no output
    assert manifest(tmp_path)["stages"][0]["previous_outputs"] == str(previous.parent)


def test_sentence_is_written_before_stages(tmp_path):
    path = config_path(tmp_path, [stage("one", write_code("one.txt", "one"))])
    assert e2e.main(["run", "--config", str(path), "--sentence", "stack the block"]) == 0
    assert (tmp_path / "work" / "inputs" / "sentence.txt").read_text() == "stack the block"


def test_config_rejects_duplicate_ids_unknown_fields_and_output_escape(tmp_path):
    duplicate = config_path(tmp_path, [stage("one", "pass"), stage("one", "pass")])
    with pytest.raises(SystemExit) as error:
        e2e.main(["run", "--config", str(duplicate)])
    assert error.value.code == 2
    unknown = config_path(tmp_path, [{"id": "one", "command": ["true"], "outputs": ["one.txt"],
                                      "mystery": 1}])
    with pytest.raises(SystemExit) as error:
        e2e.main(["run", "--config", str(unknown)])
    assert error.value.code == 2
    escape = config_path(tmp_path, [stage("one", "pass", outputs=["../outside.txt"])])
    with pytest.raises(SystemExit) as error:
        e2e.main(["run", "--config", str(escape)])
    assert error.value.code == 2
    bad_id = config_path(tmp_path, [{"id": "Bad ID", "command": ["true"], "outputs": ["one.txt"]}])
    with pytest.raises(SystemExit) as error:
        e2e.main(["run", "--config", str(bad_id)])
    assert error.value.code == 2


def test_failed_rerun_invalidates_the_previous_success(tmp_path):
    flag = tmp_path / "fail"
    code = ("import os, pathlib, sys; p = pathlib.Path(os.environ['E2E_WORK'], 'out.txt'); p.write_text('same'); "
            f"sys.exit(3 if pathlib.Path({str(flag)!r}).exists() else 0)")
    path = config_path(tmp_path, [stage("one", code, outputs=["out.txt"])])
    assert e2e.main(["run", "--config", str(path)]) == 0
    flag.write_text("1")
    assert e2e.main(["run", "--config", str(path), "--force"]) == 1  # same output bytes, exit 3
    assert e2e.main(["run", "--config", str(path)]) == 1  # not skipped on the stale success record
    assert statuses(manifest(tmp_path)) == [("one", "failed")]


def test_a_second_runner_on_the_same_work_directory_is_refused(tmp_path):
    import fcntl

    path = config_path(tmp_path, [stage("one", write_code("one.txt", "one"))])
    (tmp_path / "work").mkdir()
    with (tmp_path / "work" / ".e2e.lock").open("a") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert e2e.main(["run", "--config", str(path)]) == 2
    assert not (tmp_path / "work" / "one.txt").exists()


@pytest.mark.skipif(os.name != "posix", reason="process groups are POSIX-only")
def test_interrupt_kills_the_stage_process_group(tmp_path, monkeypatch):
    killed = []
    real_wait = e2e.subprocess.Popen.wait

    def interrupted_wait(self, timeout=None):
        if timeout is not None:
            raise KeyboardInterrupt
        return real_wait(self)

    monkeypatch.setattr(e2e.subprocess.Popen, "wait", interrupted_wait)
    monkeypatch.setattr(e2e.os, "killpg", lambda pid, sig: killed.append(pid) or os.kill(pid, signal.SIGKILL))
    path = config_path(tmp_path, [stage("slow", "import time; time.sleep(60)", outputs=["done.txt"], timeout_s=120)])
    with pytest.raises(KeyboardInterrupt):
        e2e.main(["run", "--config", str(path)])
    assert len(killed) == 1


@pytest.mark.parametrize("dry_run", [False, True])
def test_preflight_includes_transitive_consumers_of_pending_outputs(tmp_path, capsys, dry_run):
    source = tmp_path / "source.txt"
    source.write_text("before")
    required = tmp_path / "required.json"
    required.write_text("{}")
    path = config_path(tmp_path, [
        stage("one", f"import pathlib, os; pathlib.Path(os.environ['E2E_WORK'], 'one.txt').write_text(pathlib.Path({str(source)!r}).read_text())", inputs=[str(source)]),
        stage("two", read_write_code("one.txt", "two.txt"), inputs=["one.txt"]),
        stage("three", read_write_code("two.txt", "three.txt"), inputs=["two.txt"],
              prerequisites={"files": [str(required)]}),
        stage("unrelated", write_code("unrelated.txt", "untouched"), prerequisites={"files": [str(required)]}),
    ])
    assert e2e.main(["run", "--config", str(path)]) == 0
    source.write_text("after")
    required.unlink()
    capsys.readouterr()
    with pytest.raises(SystemExit) as error:
        e2e.main(["run", "--config", str(path)] + (["--dry-run"] if dry_run else []))
    assert error.value.code == 2
    message = capsys.readouterr().err
    assert "three: file" in message and "unrelated: file" not in message
    assert (tmp_path / "work" / "one.txt").read_text() == "before"
    # A stopped consumer is not part of the prospective execution scope.
    assert e2e.main(["run", "--config", str(path), "--stop-after", "two"]) == 0


def test_approval_includes_downstream_invalidated_by_pending_input(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("before")
    path = config_path(tmp_path, [
        stage("one", f"import pathlib, os; pathlib.Path(os.environ['E2E_WORK'], 'one.txt').write_text(pathlib.Path({str(source)!r}).read_text())", inputs=[str(source)]),
        stage("two", read_write_code("one.txt", "two.txt"), inputs=["one.txt"], requires_approval=True),
    ])
    assert e2e.main(["run", "--config", str(path), "--approve-model"]) == 0
    source.write_text("after")
    assert e2e.main(["run", "--config", str(path)]) == 2
    assert manifest(tmp_path)["approval_required_for"] == ["two"]
    assert (tmp_path / "work" / "one.txt").read_text() == "before"
    assert e2e.main(["run", "--config", str(path), "--approve-model"]) == 0
    assert (tmp_path / "work" / "two.txt").read_text() == "after"


def test_retry_stage_still_needs_approval_when_old_output_matches(tmp_path):
    path = config_path(tmp_path, [stage("model", write_code("model.txt", "same"), requires_approval=True)])
    assert e2e.main(["run", "--config", str(path), "--approve-model"]) == 0
    assert e2e.main(["run", "--config", str(path), "--retry-stage", "model"]) == 2
    assert manifest(tmp_path)["approval_required_for"] == ["model"]
