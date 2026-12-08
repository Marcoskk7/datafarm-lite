"""Thin cross-A/B end-to-end stage runner.

A config lists ordered stages. Each stage is one subprocess command with declared
inputs and outputs. The runner owns ordering, content-addressed resume, logs and
the evidence manifest; it does not import stage logic and does not certify task
success or admission.

A stage's identity covers what that stage consumes: its resolved command, cwd,
environment, timeout, declared input files, and the content of script/config files
named in its command. The config's `source_pin` is recorded in the manifest but is
not part of any stage identity, so an unrelated source change does not rerun
finished stages. Code a stage imports is not tracked; declare it as an input or use
`--retry-stage`. Before a stage reruns, its previous declared outputs are moved to
`stages/<id>/previous-<n>/`.

    python -m datafarm.entry.e2e run --config e2e.json --work runs/e2e-1 \\
        [--stop-after export] [--force] [--retry-stage task-plan] \\
        [--dry-run] [--approve-model] [--sentence TEXT | --request PATH]

Exit codes: 0 completed/stopped/dry-run, 1 a stage failed, 2 config/usage/approval/prerequisites.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timezone
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from typing import Any

from datafarm.kernel.io import sha256_file, sha256_json
from datafarm.kernel.identifiers import logical_id

SCHEMA = "datafarm.e2e-run/1"
PLAN_SCHEMA = "datafarm.e2e-plan/1"
IDENTITY_SCHEMA = "datafarm.e2e-stage-identity/1"
RUNNER_VERSION = "3"
# Command arguments naming an existing file with one of these suffixes are hashed into
# the stage identity: the stage scripts and configs themselves, not interpreters.
COMMAND_FILE_SUFFIXES = {".py", ".sh", ".json", ".yaml", ".yml", ".toml"}
STAGE_KEYS = {"id", "description", "command", "cwd", "env", "inputs", "outputs",
              "timeout_s", "requires_approval", "prerequisites"}
CONFIG_KEYS = {"schema", "run_id", "work", "stages", "source_pin", "variables"}
PLACEHOLDERS = ("work", "stage", "run_id", "sentence_file", "request_file")


class E2EConfigError(ValueError):
    pass


@dataclass(frozen=True)
class Stage:
    id: str
    command: tuple[str, ...]
    outputs: tuple[str, ...]
    inputs: tuple[str, ...] = ()
    cwd: str | None = None
    env: dict[str, str] = field(default_factory=dict)
    timeout_s: float | None = None
    requires_approval: bool = False
    description: str = ""
    prerequisite_files: tuple[str, ...] = ()
    prerequisite_env: tuple[str, ...] = ()


@dataclass(frozen=True)
class Config:
    run_id: str
    work: Path | None
    stages: tuple[Stage, ...]
    source_pin: Any = None
    variables: dict[str, str] = field(default_factory=dict)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".partial")
    temporary.write_text(json.dumps(value, indent=1, sort_keys=True, ensure_ascii=False) + "\n",
                         encoding="utf-8")
    os.replace(temporary, path)


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _string(value: Any, label: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value):
        raise E2EConfigError(f"{label} must be a nonempty string")
    return value


def _logical(value: Any, label: str) -> str:
    try:
        return logical_id(value, label=label)
    except ValueError as exc:
        raise E2EConfigError(str(exc)) from None


def _string_list(value: Any, label: str, *, allow_empty: bool = False) -> tuple[str, ...]:
    if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
        raise E2EConfigError(f"{label} must be a list of nonempty strings")
    if not allow_empty and not value:
        raise E2EConfigError(f"{label} must not be empty")
    return tuple(value)


def load_config(path: Path, *, work: Path | None = None) -> Config:
    try:
        raw = _read_json(path)
    except (OSError, json.JSONDecodeError) as exc:
        raise E2EConfigError(f"cannot read config {path}: {exc}") from None
    if not isinstance(raw, dict) or set(raw) - CONFIG_KEYS:
        raise E2EConfigError(f"config needs only {sorted(CONFIG_KEYS)}")
    if raw.get("schema") != SCHEMA:
        raise E2EConfigError(f"config schema must be {SCHEMA}")
    run_id = _logical(raw.get("run_id"), "run_id")
    configured_work = raw.get("work")
    if configured_work is not None:
        configured_work = Path(_string(configured_work, "work"))
    selected_work = work if work is not None else configured_work
    if selected_work is None:
        raise E2EConfigError("a work directory is required (config `work` or --work)")
    variables = raw.get("variables") or {}
    if not isinstance(variables, dict) or any(not isinstance(k, str) or not isinstance(v, str)
                                             for k, v in variables.items()):
        raise E2EConfigError("variables must be a string-to-string object")
    reserved = set(PLACEHOLDERS) & set(variables)
    if reserved:
        raise E2EConfigError(f"variables may not override reserved placeholders {sorted(reserved)}")
    items = raw.get("stages")
    if not isinstance(items, list) or not items:
        raise E2EConfigError("stages must be a nonempty list")
    stages = tuple(_stage(item, index) for index, item in enumerate(items))
    ids = [stage.id for stage in stages]
    if len(set(ids)) != len(ids):
        raise E2EConfigError(f"duplicate stage ids {sorted({i for i in ids if ids.count(i) > 1})}")
    return Config(run_id=run_id, work=selected_work, stages=stages,
                  source_pin=raw.get("source_pin"), variables=dict(variables))


def _stage(value: Any, index: int) -> Stage:
    if not isinstance(value, dict) or set(value) - STAGE_KEYS:
        raise E2EConfigError(f"stages[{index}] has missing or unknown fields; allowed {sorted(STAGE_KEYS)}")
    stage_id = _logical(value.get("id"), f"stages[{index}].id")
    command = _string_list(value.get("command"), f"{stage_id}.command")
    outputs = _string_list(value.get("outputs"), f"{stage_id}.outputs")
    inputs = _string_list(value.get("inputs", []), f"{stage_id}.inputs", allow_empty=True)
    cwd = value.get("cwd")
    if cwd is not None:
        cwd = _string(cwd, f"{stage_id}.cwd")
    env = value.get("env") or {}
    if not isinstance(env, dict) or any(not isinstance(k, str) or not k or not isinstance(v, str)
                                       for k, v in env.items()):
        raise E2EConfigError(f"{stage_id}.env must be a string-to-string object")
    timeout = value.get("timeout_s")
    if timeout is not None and (type(timeout) not in (int, float) or timeout <= 0):
        raise E2EConfigError(f"{stage_id}.timeout_s must be a positive number")
    approval = value.get("requires_approval", False)
    if type(approval) is not bool:
        raise E2EConfigError(f"{stage_id}.requires_approval must be boolean")
    description = _string(value.get("description", ""), f"{stage_id}.description", allow_empty=True)
    prerequisites = value.get("prerequisites", {})
    if not isinstance(prerequisites, dict) or set(prerequisites) - {"files", "env"}:
        raise E2EConfigError(f"{stage_id}.prerequisites must be an object with only files and env")
    files = _string_list(prerequisites.get("files", []), f"{stage_id}.prerequisites.files", allow_empty=True)
    names = _string_list(prerequisites.get("env", []), f"{stage_id}.prerequisites.env", allow_empty=True)
    return Stage(id=stage_id, command=command, outputs=outputs, inputs=inputs, cwd=cwd,
                 env=dict(env), timeout_s=timeout, requires_approval=approval,
                 description=description, prerequisite_files=files, prerequisite_env=names)


def _context(config: Config, stage: Stage, work: Path, *, sentence_file: Path | None,
             request_file: Path | None) -> dict[str, str]:
    values = {"work": str(work), "stage": str(work / "stages" / stage.id), "run_id": config.run_id,
              "sentence_file": str(sentence_file or ""), "request_file": str(request_file or ""),
              **config.variables}
    return values


def _resolve(text: str, context: dict[str, str]) -> str:
    for key in (*PLACEHOLDERS, *context):
        if key in context:
            text = text.replace("{" + key + "}", context[key])
    return text


def _resolve_path(value: str, context: dict[str, str], work: Path) -> Path:
    path = Path(_resolve(value, context))
    return path if path.is_absolute() else work / path


def _cwd(stage: Stage, context: dict[str, str], work: Path) -> Path:
    if not stage.cwd:
        return work
    return _resolve_path(stage.cwd, context, work)


def _output_paths(stage: Stage, context: dict[str, str], work: Path) -> list[Path]:
    paths = [_resolve_path(item, context, work).resolve() for item in stage.outputs]
    root = work.resolve()
    for path in paths:
        if not path.is_relative_to(root):
            raise E2EConfigError(f"{stage.id}: output {path} escapes the work directory")
    return paths


def _input_evidence(stage: Stage, context: dict[str, str], work: Path, *,
                    allow_missing: bool) -> list[dict[str, Any]]:
    evidence = []
    for item in stage.inputs:
        path = _resolve_path(item, context, work)
        if not path.is_file():
            if allow_missing:
                evidence.append({"path": item, "missing": True})
                continue
            raise E2EConfigError(f"{stage.id}: input {item} is missing ({path})")
        evidence.append({"path": item, "sha256": sha256_file(path)})
    return evidence


def _command_file_evidence(command: list[str], work: Path) -> list[dict[str, str]]:
    """Hash the scripts/configs a command names, outside the work directory.

    Files inside `work` are run data: declared inputs are hashed separately, and a
    stage's own outputs (named in its command) must not change its identity once they
    exist.
    """
    root = work.resolve()
    evidence = []
    for item in command:
        path = Path(item)
        if (path.suffix in COMMAND_FILE_SUFFIXES and path.is_file()
                and not path.resolve().is_relative_to(root)):
            evidence.append({"path": item, "sha256": sha256_file(path)})
    return evidence


def stage_identity(stage: Stage, context: dict[str, str], work: Path, *,
                   allow_missing: bool = False) -> str:
    command = [_resolve(item, context) for item in stage.command]
    payload = {
        "schema": IDENTITY_SCHEMA,
        "runner_version": RUNNER_VERSION,
        "id": stage.id,
        "command": command,
        "command_files": _command_file_evidence(command, work),
        "cwd": str(_cwd(stage, context, work)) if stage.cwd else None,
        "env": {key: _resolve(value, context) for key, value in stage.env.items()},
        "inputs": _input_evidence(stage, context, work, allow_missing=allow_missing),
        "outputs": list(stage.outputs),
        "timeout_s": stage.timeout_s,
        "requires_approval": stage.requires_approval,
    }
    return sha256_json(payload)


def _set_aside(stage_dir: Path, outputs: list[Path], work: Path) -> str | None:
    """Move a stage's existing declared outputs out of the way before it reruns."""
    present = [path for path in outputs if path.exists()]
    if not present:
        return None
    index = 1
    while (stage_dir / f"previous-{index}").exists():
        index += 1
    target = stage_dir / f"previous-{index}"
    root = work.resolve()
    for path in present:
        destination = target / path.relative_to(root)
        destination.parent.mkdir(parents=True, exist_ok=True)
        os.replace(path, destination)
    return str(target)


def _recorded(stage_dir: Path) -> dict[str, Any] | None:
    path = stage_dir / "identity.json"
    if not path.is_file():
        return None
    try:
        value = _read_json(path)
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _can_skip(stage_dir: Path, identity: str, outputs: list[Path], work: Path) -> dict[str, Any] | None:
    recorded = _recorded(stage_dir)
    if not recorded or recorded.get("identity") != identity:
        return None
    recorded_outputs = recorded.get("outputs")
    if not isinstance(recorded_outputs, list) or len(recorded_outputs) != len(outputs):
        return None
    for item, path in zip(recorded_outputs, outputs):
        if not isinstance(item, dict) or item.get("path") != str(path) or not path.is_file():
            return None
        if item.get("sha256") != sha256_file(path):
            return None
    return recorded


def _stage_env(stage: Stage, context: dict[str, str], work: Path) -> dict[str, str]:
    env = dict(os.environ)
    env.update({key: _resolve(value, context) for key, value in stage.env.items()})
    env.update({"E2E_WORK": str(work), "E2E_STAGE": context["stage"], "E2E_RUN_ID": context["run_id"]})
    return env


def _command_record(stage: Stage, context: dict[str, str], work: Path) -> dict[str, Any]:
    return {
        "id": stage.id,
        "description": stage.description,
        "command": [_resolve(item, context) for item in stage.command],
        "cwd": str(_cwd(stage, context, work)),
        "env_keys": sorted({*stage.env, "E2E_WORK", "E2E_STAGE", "E2E_RUN_ID"}),
        "inputs": list(stage.inputs),
        "outputs": list(stage.outputs),
        "timeout_s": stage.timeout_s,
        "requires_approval": stage.requires_approval,
    }


def _output_evidence(outputs: list[Path]) -> list[dict[str, str]]:
    return [{"path": str(path), "sha256": sha256_file(path)} for path in outputs]


def _kill_group(proc: subprocess.Popen) -> None:
    """Kill the stage's whole session so simulator workers cannot outlive it."""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except AttributeError:  # non-POSIX fallback
        proc.kill()
    proc.wait()


def run_stage(stage: Stage, config: Config, work: Path, *, sentence_file: Path | None,
              request_file: Path | None, force: bool) -> dict[str, Any]:
    stage_dir = work / "stages" / stage.id
    stage_dir.mkdir(parents=True, exist_ok=True)
    context = _context(config, stage, work, sentence_file=sentence_file, request_file=request_file)
    outputs = _output_paths(stage, context, work)
    identity = stage_identity(stage, context, work)
    _write_json(stage_dir / "command.json", _command_record(stage, context, work))
    if not force:
        recorded = _can_skip(stage_dir, identity, outputs, work)
        if recorded is not None:
            return {"id": stage.id, "status": "skipped", "identity": identity,
                    "outputs": recorded["outputs"], "requires_approval": stage.requires_approval}
    # A new attempt invalidates the previous success record: only the latest
    # attempt's success may be reused by a later run.
    (stage_dir / "identity.json").unlink(missing_ok=True)
    previous = _set_aside(stage_dir, outputs, work)
    stdout, stderr = stage_dir / "stdout.log", stage_dir / "stderr.log"
    cwd = _cwd(stage, context, work)
    if not cwd.is_dir():
        raise E2EConfigError(f"{stage.id}: cwd {cwd} is not a directory")
    command = [_resolve(item, context) for item in stage.command]
    started = _now()
    code: int | None
    reason = ""
    with stdout.open("w", encoding="utf-8") as out, stderr.open("w", encoding="utf-8") as err:
        try:
            proc = subprocess.Popen(command, cwd=cwd, env=_stage_env(stage, context, work),
                                    stdout=out, stderr=err, start_new_session=True)
        except OSError as exc:
            code = None
            reason = f"spawn_error: {type(exc).__name__}"
        else:
            try:
                code = proc.wait(timeout=stage.timeout_s)
                if code != 0:
                    reason = f"exit_{code}"
            except subprocess.TimeoutExpired:
                _kill_group(proc)
                code = None
                reason = "timeout"
            except BaseException:
                # Ctrl-C or any runner error: the stage runs in its own session and
                # would not see the signal, so reap its group before propagating.
                _kill_group(proc)
                raise
    finished = _now()
    failure = {"schema": IDENTITY_SCHEMA, "id": stage.id, "identity": identity, "exit_code": code,
               "reason": reason, "started_at": started, "finished_at": finished,
               "previous_outputs": previous}
    if code != 0:
        _write_json(stage_dir / "failure.json", failure)
        return {"id": stage.id, "status": "failed", "identity": identity, "exit_code": code,
                "reason": reason, "started_at": started, "finished_at": finished,
                "stdout": str(stdout), "stderr": str(stderr), "requires_approval": stage.requires_approval}
    missing = [str(path) for path in outputs if not path.is_file()]
    if missing:
        failure["reason"] = "missing_output"
        failure["missing_outputs"] = missing
        _write_json(stage_dir / "failure.json", failure)
        return {"id": stage.id, "status": "failed", "identity": identity, "exit_code": code,
                "reason": "missing_output", "missing_outputs": missing, "stdout": str(stdout),
                "stderr": str(stderr), "requires_approval": stage.requires_approval}
    evidence = _output_evidence(outputs)
    _write_json(stage_dir / "identity.json", {"schema": IDENTITY_SCHEMA, "id": stage.id,
                                              "identity": identity, "outputs": evidence,
                                              "exit_code": code, "started_at": started,
                                              "finished_at": finished, "previous_outputs": previous})
    return {"id": stage.id, "status": "ok", "identity": identity, "exit_code": code,
            "outputs": evidence, "started_at": started, "finished_at": finished,
            "previous_outputs": previous,
            "stdout": str(stdout), "stderr": str(stderr), "requires_approval": stage.requires_approval}


def _force_set(config: Config, *, force: bool, retry_stage: str | None) -> set[str]:
    if force:
        return {stage.id for stage in config.stages}
    if retry_stage is None:
        return set()
    ids = [stage.id for stage in config.stages]
    if retry_stage not in ids:
        raise E2EConfigError(f"retry stage {retry_stage!r} is not in the config")
    return set(ids[ids.index(retry_stage):])


def _stop_index(config: Config, stop_after: str | None) -> int:
    ids = [stage.id for stage in config.stages]
    if stop_after is None:
        return len(ids) - 1
    if stop_after not in ids:
        raise E2EConfigError(f"stop-after stage {stop_after!r} is not in the config")
    return ids.index(stop_after)


def build_plan(config: Config, work: Path, *, stop_after: str | None, force: bool,
               retry_stage: str | None, sentence_file: Path | None, request_file: Path | None) -> dict[str, Any]:
    stop = _stop_index(config, stop_after)
    forced = _force_set(config, force=force, retry_stage=retry_stage)
    stages = []
    pending_outputs: set[Path] = set()
    for index, stage in enumerate(config.stages):
        context = _context(config, stage, work, sentence_file=sentence_file, request_file=request_file)
        outputs = _output_paths(stage, context, work)
        identity = stage_identity(stage, context, work, allow_missing=True)
        skip = None if stage.id in forced else _can_skip(work / "stages" / stage.id, identity, outputs, work)
        # A predecessor can change inputs even while its OLD output still matches the
        # completed consumer. Plan prospective execution for preflight AND approval;
        # run_stage will still recheck exact hashes and may skip unchanged outputs.
        consumes_pending = any(_resolve_path(item, context, work).resolve() in pending_outputs
                               for item in stage.inputs)
        if consumes_pending:
            skip = None
        if index <= stop and not skip:
            pending_outputs.update(path.resolve() for path in outputs)
        stages.append({
            "id": stage.id,
            "description": stage.description,
            "command": [_resolve(item, context) for item in stage.command],
            "cwd": str(_cwd(stage, context, work)),
            "inputs": list(stage.inputs),
            "outputs": list(stage.outputs),
            "requires_approval": stage.requires_approval,
            "identity": identity,
            "after_stop": index > stop,
            "would_skip": bool(skip),
        })
    return {"schema": PLAN_SCHEMA, "run_id": config.run_id, "work": str(work),
            "stop_after": stop_after, "force": force, "retry_stage": retry_stage,
            "stages": stages}


def _check_prerequisites(config: Config, work: Path, plan: dict[str, Any], *,
                         sentence_file: Path | None, request_file: Path | None) -> None:
    missing = []
    # 只枚举环境变量名，不读取值；已完成或停止范围外的阶段不检查。
    inherited_names = set(os.environ)
    for stage, planned in zip(config.stages, plan["stages"]):
        if planned["would_skip"] or planned["after_stop"]:
            continue
        context = _context(config, stage, work, sentence_file=sentence_file, request_file=request_file)
        for item in stage.prerequisite_files:
            path = _resolve_path(item, context, work)
            if not path.is_file():
                missing.append(f"{stage.id}: file {path}")
        names = inherited_names | stage.env.keys() | {"E2E_WORK", "E2E_STAGE", "E2E_RUN_ID"}
        for name in stage.prerequisite_env:
            if name not in names:
                missing.append(f"{stage.id}: env {name}")
    if missing:
        raise E2EConfigError("missing stage prerequisites:\n" + "\n".join(f"- {item}" for item in missing))


def run(config: Config, work: Path, *, stop_after: str | None, force: bool,
        retry_stage: str | None, approve_model: bool, sentence: str | None,
        request_path: Path | None, dry_run: bool) -> int:
    """Run the config under an exclusive work-directory lock (one runner per work dir)."""
    work = work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    with (work / ".e2e.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(f"another e2e runner holds {work}", file=sys.stderr)
            return 2
        return _run(config, work, stop_after=stop_after, force=force, retry_stage=retry_stage,
                    approve_model=approve_model, sentence=sentence, request_path=request_path,
                    dry_run=dry_run)


def _run(config: Config, work: Path, *, stop_after: str | None, force: bool,
         retry_stage: str | None, approve_model: bool, sentence: str | None,
         request_path: Path | None, dry_run: bool) -> int:
    for stage in config.stages:
        _output_paths(stage, _context(config, stage, work, sentence_file=None, request_file=None), work)
    sentence_file = None
    if sentence is not None:
        sentence_file = work / "inputs" / "sentence.txt"
        sentence_file.parent.mkdir(parents=True, exist_ok=True)
        sentence_file.write_text(sentence, encoding="utf-8")
    stop = _stop_index(config, stop_after)
    forced = _force_set(config, force=force, retry_stage=retry_stage)
    plan = build_plan(config, work, stop_after=stop_after, force=force, retry_stage=retry_stage,
                      sentence_file=sentence_file, request_file=request_path)
    _check_prerequisites(config, work, plan, sentence_file=sentence_file, request_file=request_path)
    if dry_run:
        _write_json(work / "e2e-plan.json", plan)
        print(json.dumps(plan, indent=1, sort_keys=True))
        return 0
    requires = [stage["id"] for stage in plan["stages"]
                if not stage["after_stop"] and stage["requires_approval"] and not stage["would_skip"]]
    if requires and not approve_model:
        manifest = {"schema": SCHEMA, "run_id": config.run_id, "work": str(work),
                    "runner_version": RUNNER_VERSION, "approve_model": False,
                    "started_at": _now(), "finished_at": _now(), "result": "needs-approval",
                    "approval_required_for": requires,
                    "stages": [{"id": stage.id, "status": "blocked"} for stage in config.stages]}
        _write_json(work / "e2e-run.json", manifest)
        print(f"approval required for {requires}; pass --approve-model", file=sys.stderr)
        return 2
    started = _now()
    results: list[dict[str, Any]] = []
    result = "completed"
    for index, stage in enumerate(config.stages):
        if index > stop:
            results.append({"id": stage.id, "status": "stopped"})
            result = "stopped"
            continue
        try:
            stage_result = run_stage(stage, config, work, sentence_file=sentence_file,
                                     request_file=request_path, force=stage.id in forced)
        except E2EConfigError as exc:
            stage_result = {"id": stage.id, "status": "failed", "reason": str(exc)}
        results.append(stage_result)
        print(f"[e2e] {stage.id}: {stage_result['status']}")
        if stage_result["status"] == "failed":
            result = "failed"
            for remaining in config.stages[index + 1:]:
                results.append({"id": remaining.id, "status": "blocked"})
            break
    manifest = {"schema": SCHEMA, "run_id": config.run_id, "work": str(work),
                "runner_version": RUNNER_VERSION, "approve_model": approve_model,
                "source_pin": config.source_pin,
                "started_at": started, "finished_at": _now(), "result": result, "stages": results}
    _write_json(work / "e2e-run.json", manifest)
    print(json.dumps({"result": result, "stages": [{"id": r["id"], "status": r["status"]}
                                                   for r in results]}, indent=1))
    return 0 if result in ("completed", "stopped") else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m datafarm.entry.e2e", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    run_parser = sub.add_parser("run")
    run_parser.add_argument("--config", type=Path, required=True)
    run_parser.add_argument("--work", type=Path)
    run_parser.add_argument("--stop-after")
    run_parser.add_argument("--force", action="store_true")
    run_parser.add_argument("--retry-stage")
    run_parser.add_argument("--dry-run", action="store_true")
    run_parser.add_argument("--approve-model", action="store_true")
    source = run_parser.add_mutually_exclusive_group()
    source.add_argument("--sentence")
    source.add_argument("--request", type=Path)
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config, work=args.work)
        work = args.work or config.work
        return run(config, work, stop_after=args.stop_after, force=args.force,
                   retry_stage=args.retry_stage, approve_model=args.approve_model,
                   sentence=args.sentence, request_path=args.request, dry_run=args.dry_run)
    except E2EConfigError as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
