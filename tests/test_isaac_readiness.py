"""CPU readiness integrity regressions, not Isaac/GPU qualification."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import platform
import sys

import pytest

from datafarm.kernel.io import sha256_file

ROOT = Path(__file__).resolve().parents[1]
loader = importlib.util.spec_from_file_location("readiness_runner", ROOT / "tools/isaac_lab_qualification.py")
runner = importlib.util.module_from_spec(loader)
loader.loader.exec_module(runner)

REQUIRED_CHECKS = (
    "no_system_site_packages", "venv_prefix", "venv_executable", "isolated_child_startup",
    "user_site_disabled", "ambient_python_paths_clear", "ambient_active_prefix", "effective_sys_path",
    "distribution_locations", "customization_origins", "torch_runtime_version", "torch_origin",
    "actual_cuda_kernel", "python_3_12", "version_torch", "version_torchvision", "version_newton",
    "version_warp-lang", "version_isaacsim", "version_isaacsim-app", "version_isaacsim-kernel",
    "version_fsspec_floor", "version_urllib3_floor", "pip_check", "lock_capture",
    "lab_cuda13_driver_floor", "lab_source_pin",
)


def ready_fixture(tmp_path):
    interpreter = str(tmp_path / "venv/bin/python")
    prefix = str(tmp_path / "venv")
    checks = [{"check": name, "status": "PASS"} for name in REQUIRED_CHECKS]
    checks[-1].update(actual_commit=runner.OFFICIAL_COMMIT, actual_release="3.0.0")
    checks.append({"check": "lab_source_clean", "status": "PASS"})
    commands = []
    for name, args, text in (("pip-check-00", ["check"], "No broken requirements found.\n"),
                             ("pip-freeze-00", ["freeze", "--all"], "torch==2.11.0\n")):
        path = tmp_path / (name + ".txt")
        path.write_text(text, encoding="utf-8")
        commands.append({"label": name, "status": "OK", "returncode": 0,
                         "argv": [interpreter, "-I", "-B", "-m", "pip", *args],
                         "stdout": {"path": str(path), "sha256": sha256_file(path),
                                    "captured_bytes": path.stat().st_size, "truncated": False}})
    for check in checks:
        if check["check"] in ("pip_check", "lock_capture"):
            check["command_label"] = "pip-check-00" if check["check"] == "pip_check" else "pip-freeze-00"
    lock = tmp_path / "environment-lock.txt"
    lock.write_bytes(Path(commands[1]["stdout"]["path"]).read_bytes())
    report = {"schema": "datafarm.isaac-environment-audit/1", "status": "PASS", "mode": "verify",
              "checks": checks, "commands": commands, "execution_host": platform.node(),
              "interpreters": [{"command_label": "python-00", "status": "OK",
                                "data": {"executable": interpreter, "prefix": prefix}}]}
    return report, tmp_path / "environment-verification.json"


def save(report, path):
    path.write_text(json.dumps(report), encoding="utf-8")
    return path


def test_pin_only_report_rejected_before_execution(tmp_path, monkeypatch):
    report = {"status": "PASS", "mode": "verify", "checks": [{"check": "lab_source_pin",
              "status": "PASS", "actual_commit": runner.OFFICIAL_COMMIT, "actual_release": "3.0.0"}]}
    config = tmp_path / "config.json"
    config.write_text("{}")
    monkeypatch.setattr(runner, "execute_request", lambda *a: pytest.fail("must not execute"))
    with pytest.raises(ValueError):
        runner.main(["--execute", str(config), "--server-ready", str(save(report, tmp_path / "ready.json")),
                     "--output", str(tmp_path / "out")])
    assert list((tmp_path / "out").iterdir()) == []


@pytest.mark.parametrize("missing", REQUIRED_CHECKS)
def test_each_mandatory_check_required(tmp_path, missing):
    report, path = ready_fixture(tmp_path)
    report["checks"] = [c for c in report["checks"] if c["check"] != missing]
    with pytest.raises(ValueError):
        runner.readiness(save(report, path))


@pytest.mark.parametrize("mutation", ["schema", "duplicate", "not_executed", "malformed", "source_clean"])
def test_malformed_or_incomplete_report_rejected(tmp_path, mutation):
    report, path = ready_fixture(tmp_path)
    if mutation == "schema": report["schema"] = "other/1"
    elif mutation == "duplicate": report["checks"].append(deepcopy(report["checks"][0]))
    elif mutation == "not_executed": report["checks"][0]["status"] = "NOT EXECUTED"
    elif mutation == "malformed": report["checks"].append("PASS")
    else: report["checks"].pop()
    with pytest.raises(ValueError):
        runner.readiness(save(report, path))


@pytest.mark.parametrize("mutation", ["missing", "duplicate", "failed", "exit", "truncated", "hash", "bytes", "argv", "label", "lock"])
def test_raw_dependency_evidence_required(tmp_path, mutation):
    report, path = ready_fixture(tmp_path)
    command = report["commands"][0]
    if mutation == "missing": report["commands"].pop(0)
    elif mutation == "duplicate": report["commands"].append(deepcopy(command))
    elif mutation == "failed": command["status"] = "FAILED"
    elif mutation == "exit": command["returncode"] = 1
    elif mutation == "truncated": command["stdout"]["truncated"] = True
    elif mutation == "hash": command["stdout"]["sha256"] = "0" * 64
    elif mutation == "bytes": Path(command["stdout"]["path"]).write_text("changed", encoding="utf-8")
    elif mutation == "argv": command["argv"][0] = "/other/python"
    elif mutation == "label": next(c for c in report["checks"] if c["check"] == "pip_check")["command_label"] = "other"
    else: (tmp_path / "environment-lock.txt").write_text("different", encoding="utf-8")
    with pytest.raises(ValueError):
        runner.readiness(save(report, path))


def test_complete_report_and_archive_pin_preserved(tmp_path):
    report, path = ready_fixture(tmp_path)
    result = runner.readiness(save(report, path))
    assert result["sha256"] == sha256_file(path)
    assert result["python"] == report["interpreters"][0]["data"]["executable"]
    assert result["prefix"] == report["interpreters"][0]["data"]["prefix"]
    report["checks"].pop()
    report["checks"][-1]["method"] = "official-codeload-full-tree/1"
    assert runner.readiness(save(report, path))["sha256"] == sha256_file(path)


@pytest.mark.parametrize("field", ["python", "prefix", "execution_host"])
def test_runtime_must_match_audited_identity_before_torch_import(tmp_path, monkeypatch, field):
    ready = {"python": sys.executable, "prefix": sys.prefix, "execution_host": platform.node()}
    ready[field] = "foreign"
    monkeypatch.setitem(sys.modules, "torch", None)
    with pytest.raises(ValueError, match="audited execution"):
        runner.runtime_provenance({}, ready)


@pytest.mark.parametrize("check", ["version_fsspec_floor", "version_urllib3_floor", "version_isaacsim-kernel"])
def test_raw_pip_success_does_not_override_failed_workspace_check(tmp_path, check):
    report, path = ready_fixture(tmp_path)
    next(c for c in report["checks"] if c["check"] == check)["status"] = "FAIL"
    assert report["commands"][0]["returncode"] == 0
    with pytest.raises(ValueError):
        runner.readiness(save(report, path))


def test_workspace_floor_passes_do_not_override_raw_pip_failure(tmp_path):
    report, path = ready_fixture(tmp_path)
    assert all(c["status"] == "PASS" for c in report["checks"])
    report["commands"][0].update(status="FAILED", returncode=1)
    with pytest.raises(ValueError, match="raw dependency command did not pass"):
        runner.readiness(save(report, path))
