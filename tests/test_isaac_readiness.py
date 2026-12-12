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


# These are synthetic metadata/command fixtures, NOT independent runtime evidence.
def exception_fixture(tmp_path):
    spec = importlib.util.spec_from_file_location("exception_audit", ROOT / "tools/isaac_environment_audit.py")
    audit = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(audit)
    report, path = ready_fixture(tmp_path)
    policy = {"schema": audit.DEPENDENCY_EXCEPTION_SCHEMA,
              "authorization": {"source": "test-only user decision fixture", "quote": "选择其2",
                                "scope": "test-only named official metadata conflicts"},
              "exceptions": [{"owner": "isaacsim-kernel", "owner_version": "6.2.0.0",
                              "requirement": "numpy==2.3.1", "installed_version": "2.4.0"}]}
    policy_path = tmp_path / "policy.json"
    policy_path.write_text(json.dumps(policy))
    data = report["interpreters"][0]["data"]
    data["distributions"] = [{"name": "isaacsim-kernel", "version": "6.2.0.0", "requires_dist": ["numpy==2.3.1"]},
                             {"name": "numpy", "version": "2.4.0", "requires_dist": []}]
    def output(label, text):
        raw = tmp_path / label
        raw.write_text(text, encoding="utf-8")
        return {"path": str(raw), "sha256": sha256_file(raw), "captured_bytes": raw.stat().st_size, "truncated": False}
    pip = report["commands"][0]
    pip.update(status="FAILED", returncode=1)
    pip["stdout"] = output("pip.failure", "isaacsim-kernel 6.2.0.0 has requirement numpy==2.3.1, but you have numpy 2.4.0.\n")
    pip["stderr"] = output("pip.stderr", "")
    report["commands"].append({"label": "python-00", "status": "OK", "returncode": 0,
        "argv": [data["executable"], "-I", "-B", "-c", audit.PYTHON_PROBE, "torch"],
        "stdout": output("probe.json", json.dumps(data)), "stderr": output("probe.stderr", "")})
    report["commands"].append({"label": "dependency-imports-00", "status": "OK", "returncode": 0,
        "argv": [data["executable"], "-I", "-B", "-c", audit.DEPENDENCY_IMPORT_PROBE],
        "stdout": output("imports.stdout", "dependency imports completed\n"), "stderr": output("imports.stderr", "")})
    next(c for c in report["checks"] if c["check"] == "pip_check")["status"] = "FAIL"
    report["checks"].append(audit.assess_dependency_exceptions(policy_path, pip, data))
    report["checks"].append({"check": "actual_dependency_imports", "status": "PASS", "command_label": "dependency-imports-00"})
    report["status"] = "PASS_WITH_APPROVED_DEPENDENCY_EXCEPTIONS"
    return report, path, policy_path, audit


def test_explicit_exception_keeps_raw_failure_and_requires_policy(tmp_path):
    report, path, policy, _ = exception_fixture(tmp_path)
    before = deepcopy(report)
    with pytest.raises(ValueError):
        runner.readiness(save(report, path))
    result = runner.readiness(path, policy)
    assert result["raw_pip_check"] == "FAIL"
    assert result["admission"] == "PASS_WITH_APPROVED_DEPENDENCY_EXCEPTIONS"
    assert report == before


@pytest.mark.parametrize("mutation", ["unlisted", "owner_version", "installed", "requirement", "duplicate",
    "policy_hash", "raw_hash", "stderr", "import_failure", "import_truncated", "metadata", "metadata_raw",
    "probe_missing", "probe_failed", "new_check", "raw_status", "raw_exit", "raw_bool", "missing_pip", "forge_assessment"])
def test_exception_rejects_new_failures_and_damaged_evidence(tmp_path, mutation):
    report, path, policy_path, audit = exception_fixture(tmp_path)
    policy = json.loads(policy_path.read_text())
    pip = report["commands"][0]
    if mutation in {"unlisted", "owner_version", "installed", "requirement", "duplicate", "policy_hash"}:
        if mutation == "unlisted": policy["exceptions"][0]["owner"] = "numba"
        elif mutation == "owner_version": policy["exceptions"][0]["owner_version"] = "6.2.1"
        elif mutation == "installed": policy["exceptions"][0]["installed_version"] = "2.5.5"
        elif mutation == "requirement": policy["exceptions"][0]["requirement"] = "numpy<2.5"
        elif mutation == "duplicate": policy["exceptions"].append(deepcopy(policy["exceptions"][0]))
        else: policy["authorization"]["scope"] = "changed"
        policy_path.write_text(json.dumps(policy))
    elif mutation == "raw_hash": pip["stdout"]["sha256"] = "0" * 64
    elif mutation == "stderr": Path(pip["stderr"]["path"]).write_text("unexpected error")
    elif mutation == "import_failure": report["commands"][-1].update(status="FAILED", returncode=1)
    elif mutation == "import_truncated": report["commands"][-1]["stdout"]["truncated"] = True
    elif mutation == "metadata": report["interpreters"][0]["data"]["distributions"][0]["requires_dist"] = []
    elif mutation == "metadata_raw":
        record = report["commands"][2]["stdout"]
        Path(record["path"]).write_text("{}")
    elif mutation == "probe_missing": report["commands"].pop(2)
    elif mutation == "probe_failed": report["commands"][2].update(status="FAILED", returncode=1)
    elif mutation == "new_check": report["checks"].append({"check": "new_runtime_failure", "status": "FAIL"})
    elif mutation == "raw_status": pip["status"] = "OK"
    elif mutation == "raw_exit": pip["returncode"] = 2
    elif mutation == "raw_bool": pip["returncode"] = True
    elif mutation == "missing_pip": report["commands"].pop(0)
    else: report["checks"][-2]["exceptions"] = []
    with pytest.raises(ValueError):
        runner.readiness(save(report, path), policy_path)


@pytest.mark.parametrize("line", [
    "numba 0.64 has requirement numpy<2.5, but you have numpy 2.5.5.",
    "isaacsim-kernel 6.2.0.0 requires numpy, which is not installed.",
    "unknown failure", "", "No broken requirements found.",
    "isaacsim-kernel 6.2.0.0 has requirement numpy==2.3.1, but you have numpy 2.5.5."])
def test_unlisted_pip_lines_are_never_admitted(tmp_path, line):
    report, _, policy_path, audit = exception_fixture(tmp_path)
    pip = report["commands"][0]
    raw = Path(pip["stdout"]["path"])
    raw.write_text(line + "\n", encoding="utf-8")
    pip["stdout"].update(sha256=sha256_file(raw), captured_bytes=raw.stat().st_size)
    with pytest.raises(ValueError):
        audit.assess_dependency_exceptions(policy_path, pip, report["interpreters"][0]["data"])


@pytest.mark.parametrize("mutation", ["unknown_key", "no_provenance", "blank_quote", "too_many", "oversized", "duplicate_json", "bad_version"])
def test_policy_schema_bounded_and_fail_closed(tmp_path, mutation):
    _, _, path, audit = exception_fixture(tmp_path)
    policy = json.loads(path.read_text())
    if mutation == "unknown_key": policy["waive_all"] = True
    elif mutation == "no_provenance": policy.pop("authorization")
    elif mutation == "blank_quote": policy["authorization"]["quote"] = " "
    elif mutation == "too_many": policy["exceptions"] *= 6
    elif mutation == "bad_version": policy["exceptions"][0]["installed_version"] = "2.4+invalid!"
    elif mutation == "oversized":
        path.write_text(" " * 16385)
    else:
        path.write_text('{"schema": "a", "schema": "b"}')
    if mutation not in {"oversized", "duplicate_json"}: path.write_text(json.dumps(policy))
    with pytest.raises(ValueError):
        audit.load_dependency_exception_policy(path)


@pytest.mark.parametrize("owner,requirement,installed", [
    ("isaacsim-kernel", "numpy==2.3.1", "2.4.0"),
    ("isaacsim-kernel", "urllib3==2.7.0", "2.8.0"),
    ("isaacsim-core", "fsspec==2026.2.0", "2026.9.0"),
    ("isaacsim-core", "newton-usd-schemas==0.5.0", "0.9.0"),
    ("isaacsim-core", "packaging<=26.0,>=23.2", "26.4"),
])
def test_only_exact_five_official_bindings_supported(tmp_path, owner, requirement, installed):
    from packaging.requirements import Requirement
    report, _, policy_path, audit = exception_fixture(tmp_path)
    dependency = Requirement(requirement).name
    policy = json.loads(policy_path.read_text())
    entry = {"owner": owner, "owner_version": "6.2.0.0", "requirement": requirement, "installed_version": installed}
    policy["exceptions"] = [entry]
    policy_path.write_text(json.dumps(policy))
    data = report["interpreters"][0]["data"]
    data["distributions"] = [{"name": owner, "version": "6.2.0.0", "requires_dist": [requirement]},
                             {"name": dependency, "version": installed, "requires_dist": []}]
    pip = report["commands"][0]
    raw = Path(pip["stdout"]["path"])
    raw.write_text(f"{owner} 6.2.0.0 has requirement {requirement}, but you have {dependency} {installed}.\n", encoding="utf-8")
    pip["stdout"].update(sha256=sha256_file(raw), captured_bytes=raw.stat().st_size)
    assert audit.assess_dependency_exceptions(policy_path, pip, data)["exceptions"] == [entry]


def test_extra_nonofficial_failure_blocks_even_with_five_authorizations(tmp_path):
    report, _, path, audit = exception_fixture(tmp_path)
    pip = report["commands"][0]
    raw = Path(pip["stdout"]["path"])
    raw.write_text(raw.read_text() + "numba 0.64.0 has requirement numpy<2.5, but you have numpy 2.5.5.\n", encoding="utf-8")
    pip["stdout"].update(sha256=sha256_file(raw), captured_bytes=raw.stat().st_size)
    with pytest.raises(ValueError):
        audit.assess_dependency_exceptions(path, pip, report["interpreters"][0]["data"])


@pytest.mark.parametrize("requirement", ["packaging<=26.0", "packaging<=26.0,>=20", "packaging<=26.0,>=23.1"])
def test_packaging_lower_bound_cannot_be_omitted_or_changed(tmp_path, requirement):
    report, _, policy_path, audit = exception_fixture(tmp_path)
    policy = json.loads(policy_path.read_text())
    policy["exceptions"] = [{"owner": "isaacsim-core", "owner_version": "6.2.0.0",
                              "requirement": requirement, "installed_version": "26.4"}]
    policy_path.write_text(json.dumps(policy))
    with pytest.raises(ValueError):
        audit.load_dependency_exception_policy(policy_path)


@pytest.mark.parametrize("case", ["unobserved", "absent", "stale"])
def test_unused_policy_exceptions_rejected_by_audit_and_readiness(tmp_path, case):
    report, path, policy_path, audit = exception_fixture(tmp_path)
    policy = json.loads(policy_path.read_text())
    extra = {"owner": "isaacsim-core", "owner_version": "6.2.0.0",
             "requirement": "fsspec==2026.2.0", "installed_version": "2026.9.0"}
    policy["exceptions"].append(extra)
    policy_path.write_text(json.dumps(policy))
    data = report["interpreters"][0]["data"]
    if case != "absent":
        data["distributions"].extend([
            {"name": "isaacsim-core", "version": "6.2.0.0", "requires_dist": ["fsspec==2026.2.0"]},
            {"name": "fsspec", "version": "2026.8.0" if case == "stale" else "2026.9.0", "requires_dist": []}])
    with pytest.raises(ValueError):
        audit.assess_dependency_exceptions(policy_path, report["commands"][0], data)
    with pytest.raises(ValueError):
        runner.readiness(save(report, path), policy_path)
