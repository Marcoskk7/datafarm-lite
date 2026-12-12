"""CPU-only audit tests. No network, SSH, torch import, GPU or simulator startup."""
from copy import deepcopy
import ast
import hashlib
import io
import tarfile
import importlib.util
import json
import os
from pathlib import Path
import sys

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "isaac_environment_audit.py"
spec = importlib.util.spec_from_file_location("isaac_environment_audit", SCRIPT)
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def inventory(tmp_path):
    root = tmp_path / "venv"
    base = tmp_path / "base"
    site = root / "lib/python3.12/site-packages"
    return root, {
        "prefix": str(root), "base_prefix": str(base),
        "executable": str(root / "bin/python"), "version": "3.12.12",
        "enable_user_site": False, "isolated": 1, "ignore_environment": 1, "sys_path": [str(base / "lib/python3.12"), str(site)],
        "distributions": [{"name": "torch", "version": "2.11.0+cu130", "location": str(site)}],
        "customization_modules": {}, "torch": {"status": "NOT EXECUTED"},
    }


def check_map(checks):
    return {x["check"]: x["status"] for x in checks}


@pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan"), 301])
def test_finite_timeout_required(tmp_path, timeout):
    with pytest.raises(ValueError):
        audit.Recorder(tmp_path, timeout)


def test_native_libraries_preserved_python_contamination_removed(tmp_path):
    source = {"LD_LIBRARY_PATH": "/driver:/cuda", "LD_PRELOAD": "/native/lib.so",
              "CUDA_HOME": "/usr/local/cuda-12.1", "PYTHONPATH": "/global",
              "PYTHONHOME": "/base", "PYTHONUSERBASE": "/user", "PIP_TARGET": "/global"}
    original = deepcopy(source)
    child = audit.safe_environment(source, tmp_path)
    assert source == original
    assert all(child[k] == source[k] for k in ("LD_LIBRARY_PATH", "LD_PRELOAD", "CUDA_HOME"))
    assert not any(k in child for k in ("PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE", "PIP_TARGET"))
    assert child["PYTHONNOUSERSITE"] == "1"
    assert child["PIP_CONFIG_FILE"] == os.devnull


def test_redaction_preserves_paths_not_passwords():
    text = "https://alice:very-secret@example.org/whl?token=abc123&x-amz-signature=xyz password=hidden CUDA_HOME=/usr/local/cuda"
    safe = audit.redact(text)
    assert not any(x in safe for x in ("very-secret", "abc123", "xyz", "hidden"))
    assert "/usr/local/cuda" in safe
    assert "[REDACTED]" in safe


def test_command_raw_status_hash_and_no_shell(tmp_path):
    r = audit.Recorder(tmp_path, 5)
    c = r.run("echo", [sys.executable, "-I", "-B", "-c", "print('literal; no shell')"])
    assert c["status"] == "OK" and c["returncode"] == 0 and c["shell"] is False
    assert c["started_at_utc"] and c["duration_seconds"] >= 0
    path = Path(c["stdout"]["path"])
    assert path.read_text().strip() == "literal; no shell"
    assert c["stdout"]["sha256"] == audit.digest(path.read_bytes())
    assert not c["stdout"]["truncated"]


def test_failing_command_not_pass(tmp_path):
    c = audit.Recorder(tmp_path, 5).run("fail", [sys.executable, "-I", "-c", "raise SystemExit(7)"])
    assert c["status"] == "FAILED" and c["returncode"] == 7


def test_missing_command_not_pass(tmp_path):
    c = audit.Recorder(tmp_path, 5).run("missing", [str(tmp_path / "nonexistent-executable")])
    assert c["status"] == "UNAVAILABLE" and c["returncode"] is None
    assert c["stdout"]["sha256"] == audit.digest(b"")


def test_command_timeout_kills_child(tmp_path):
    c = audit.Recorder(tmp_path, 0.15).run("timeout", [sys.executable, "-I", "-c", "import time; time.sleep(20)"])
    assert c["status"] == "TIMEOUT" and c["returncode"] is not None
    assert c["duration_seconds"] < 6


def test_command_output_truncation_explicit(tmp_path, monkeypatch):
    monkeypatch.setattr(audit, "MAX_OUTPUT", 32)
    c = audit.Recorder(tmp_path, 5).run("large", [sys.executable, "-I", "-c", "print('x' * 1000)"])
    assert c["stdout"]["truncated"] and c["stdout"]["source_byte_count"] > 32
    assert Path(c["stdout"]["path"]).stat().st_size <= 32


def test_saved_secret_output_redacted_before_hash(tmp_path):
    c = audit.Recorder(tmp_path, 5).run("redact", [sys.executable, "-I", "-c", "print('password=secret-value')"])
    p = Path(c["stdout"]["path"])
    assert "secret-value" not in p.read_text()
    assert "secret-value" not in json.dumps(c)
    assert c["stdout"]["sha256"] == audit.digest(p.read_bytes())


def test_duplicate_labels_and_invalid_argv_rejected(tmp_path):
    r = audit.Recorder(tmp_path, 5)
    r.run("one", [sys.executable, "-I", "-c", "pass"])
    for label, argv in (("one", ["test"]), ("../escape", ["test"]), ("new", []), ("nul", ["a\x00b"])):
        with pytest.raises(ValueError): r.run(label, argv)


@pytest.mark.parametrize("value,expected", [("false", "PASS"), ("FALSE", "PASS"), ("true", "FAIL"), ("", "FAIL")])
def test_venv_config_explicit_false_only(tmp_path, value, expected):
    cfg = tmp_path / "pyvenv.cfg"
    cfg.write_text(f"home = /base/bin\ninclude-system-site-packages = {value}\n")
    r = audit.check_venv(tmp_path)
    assert r["status"] == expected and r["sha256"] == audit.digest(cfg.read_bytes())


def test_missing_pyvenv_cfg_fails(tmp_path):
    assert audit.check_venv(tmp_path)["status"] == "FAIL"


def test_clean_isolation_missing_torch_stays_not_executed(tmp_path):
    root, data = inventory(tmp_path)
    checks = check_map(audit.isolation_checks(data, root, {}))
    assert checks["venv_prefix"] == "PASS"
    assert checks["effective_sys_path"] == "PASS"
    assert checks["torch_origin_and_actual_cuda"] == "NOT EXECUTED"


@pytest.mark.parametrize("key", ["PYTHONPATH", "PYTHONHOME", "PIP_TARGET", "PIP_PREFIX"])
def test_ambient_python_pollution_fails_even_when_child_isolated(tmp_path, key):
    root, data = inventory(tmp_path)
    checks = check_map(audit.isolation_checks(data, root, {key: "/global"}))
    assert checks["ambient_python_paths_clear"] == "FAIL"


def test_conda_prefix_and_user_site_contamination_fail(tmp_path):
    root, data = inventory(tmp_path)
    data["enable_user_site"] = True
    checks = check_map(audit.isolation_checks(data, root, {"CONDA_PREFIX": "/opt/conda"}))
    assert checks["ambient_active_prefix"] == "FAIL" and checks["user_site_disabled"] == "FAIL"


def test_global_site_packages_and_distribution_leaks_fail(tmp_path):
    root, data = inventory(tmp_path)
    global_site = Path(data["base_prefix"]) / "lib/python3.12/site-packages"
    data["sys_path"].append(str(global_site))
    data["distributions"][0]["location"] = str(global_site)
    checks = check_map(audit.isolation_checks(data, root, {}))
    assert checks["effective_sys_path"] == "FAIL" and checks["distribution_locations"] == "FAIL"


def test_editable_source_allowance_cannot_waive_torch_origin(tmp_path):
    root, data = inventory(tmp_path)
    source = tmp_path / "authorized-source"
    data["sys_path"].append(str(source))
    data["torch"] = {"status": "PASS", "file": str(source / "torch/__init__.py"),
                     "cuda_available": True, "compiled_cuda": "13.0", "devices": [
                         {"kernel_status": "PASS", "tensor_device": "cuda:0"}]}
    checks = check_map(audit.isolation_checks(data, root, {}, [source]))
    assert checks["effective_sys_path"] == "PASS" and checks["torch_origin"] == "FAIL"


def test_cpu_torch_does_not_pass_actual_gpu(tmp_path):
    root, data = inventory(tmp_path)
    data["torch"] = {"status": "PASS", "file": str(root / "lib/torch/__init__.py"),
                     "cuda_available": False, "compiled_cuda": None, "devices": []}
    checks = check_map(audit.isolation_checks(data, root, {}))
    assert checks["torch_origin"] == "PASS" and checks["actual_cuda_kernel"] == "FAIL"


def test_exact_versions_allow_local_cuda_suffix_not_old_torch(tmp_path):
    _, data = inventory(tmp_path)
    for name, version in (("torchvision", "0.26.0+cu130"), ("newton", "1.6.1"),
                          ("warp-lang", "1.17.0"), ("isaacsim", "6.2.0.0"), ("isaacsim-app", "6.2.0.0"),
                          ("isaacsim-kernel", "6.2.0.0"), ("fsspec", "2026.6.0"), ("urllib3", "2.8.0")):
        data["distributions"].append({"name": name, "version": version, "location": "/unused"})
    assert all(c["status"] == "PASS" for c in audit.exact_version_checks(data))
    data["distributions"][0]["version"] = "2.5.1"
    assert check_map(audit.exact_version_checks(data))["version_torch"] == "FAIL"
    data["version"] = "3.10.12"
    assert check_map(audit.exact_version_checks(data))["python_3_12"] == "FAIL"


def test_duplicate_distribution_versions_fail(tmp_path):
    _, data = inventory(tmp_path)
    data["distributions"].append(deepcopy(data["distributions"][0]))
    assert check_map(audit.exact_version_checks(data))["version_torch"] == "FAIL"


def test_verify_requires_one_explicit_python_and_venv(tmp_path):
    with pytest.raises(SystemExit): audit.main(["verify", "--output", str(tmp_path)])
    with pytest.raises(SystemExit): audit.main(["verify", "--output", str(tmp_path), "--expected-venv", str(tmp_path),
                                               "--python", "a", "--python", "b"])


def test_existing_evidence_not_overwritten(tmp_path, capsys):
    keep = tmp_path / "preserve.txt"; keep.write_text("original")
    assert audit.main(["audit", "--output", str(tmp_path)]) == 2
    assert keep.read_text() == "original"
    assert "output must be new or empty" in capsys.readouterr().err


def test_cpu_probe_isolated_no_torch_or_simulator(tmp_path):
    rec = audit.Recorder(tmp_path, 15).python("probe", sys.executable)
    assert rec["status"] == "OK", rec
    data = rec["data"]
    assert data["isolated"] == 1 and data["ignore_environment"] == 1
    assert data["enable_user_site"] is False
    assert data["torch"]["status"] == "NOT EXECUTED"
    assert rec["probe_source_sha256"] == audit.digest(audit.PYTHON_PROBE.encode())


def test_inventory_report_never_certifies_startup(tmp_path, monkeypatch):
    def fake_run(self, label, argv, timeout=None):
        c = {"label": label, "status": "UNAVAILABLE", "returncode": None}
        self.commands.append(c); return c
    def fake_python(self, label, executable, probe_torch=False, disk_paths=()):
        return {"command_label": label, "status": "UNAVAILABLE", "data": None}
    monkeypatch.setattr(audit.Recorder, "run", fake_run)
    monkeypatch.setattr(audit.Recorder, "python", fake_python)
    args = audit.parser().parse_args(["audit", "--output", str(tmp_path / "attempt")])
    report, code = audit.build_report(args)
    assert code == 0 and report["status"] == "INVENTORY RECORDED"
    assert report["standalone_startup"]["status"] == "NOT EXECUTED"
    assert report["isaac_gpu_qualification"] == "NOT EXECUTED"
    assert report["rtx_render"] == report["episode_e2e"] == "NOT EXECUTED"
    assert "PATH" not in report["selected_environment"]
    assert not (tmp_path / "attempt/environment-lock.txt").exists()
    assert json.loads((tmp_path / "attempt/environment-audit.json").read_text())["status"] == "INVENTORY RECORDED"

@pytest.mark.parametrize("data", [None, [], {}, {"prefix": "something"}])
def test_malformed_probe_rejected(data):
    assert audit.valid_probe(data) is False


def test_user_base_and_arbitrary_base_path_rejected(tmp_path):
    root, data = inventory(tmp_path)
    data["sys_path"].append(str(Path(data["base_prefix"]) / "arbitrary-package-code"))
    checks = check_map(audit.isolation_checks(data, root, {"PYTHONUSERBASE": "/user/packages"}))
    assert checks["effective_sys_path"] == "FAIL"
    assert checks["ambient_python_paths_clear"] == "FAIL"


def test_cu128_does_not_satisfy_default_root_cu130(tmp_path):
    root, data = inventory(tmp_path)
    data["torch"] = {"status": "PASS", "file": str(root / "lib/torch/__init__.py"),
                     "cuda_available": True, "compiled_cuda": "12.8", "devices": [
                         {"kernel_status": "PASS", "tensor_device": "cuda:0"}]}
    assert check_map(audit.isolation_checks(data, root, {}))["actual_cuda_kernel"] == "FAIL"


def test_command_receipt_persists_before_whole_audit_finishes(tmp_path):
    r = audit.Recorder(tmp_path, 5)
    c = r.run("receipt", [sys.executable, "-I", "-c", "pass"])
    saved = json.loads((tmp_path / "commands/receipt.receipt.json").read_text())
    assert saved == c


def test_verify_missing_interpreter_fails_with_not_executed_startup(tmp_path, monkeypatch):
    # Exercise the real missing-interpreter path, but never query a host GPU/Conda.
    original = audit.Recorder.run
    def cpu_only(self, label, argv, timeout=None):
        if label.startswith(("python-", "pip-")):
            return original(self, label, argv, timeout)
        c = {"label": label, "status": "UNAVAILABLE", "returncode": None}
        self.commands.append(c); return c
    monkeypatch.setattr(audit.Recorder, "run", cpu_only)
    out = tmp_path / "failed-verify"
    root = tmp_path / "venv"
    root.mkdir(); (root / "pyvenv.cfg").write_text("include-system-site-packages = false\n")
    code = audit.main(["verify", "--output", str(out), "--python", str(tmp_path / "not-python"),
                       "--expected-venv", str(root), "--timeout", "5"])
    assert code == 2
    r = json.loads((out / "environment-verification.json").read_text(encoding="utf-8"))
    assert r["status"] == "FAIL" and r["isaac_gpu_qualification"] == "NOT EXECUTED"
    assert r["standalone_startup"]["status"] == "NOT EXECUTED"
    assert not (out / "environment-lock.txt").exists()


def test_verify_success_scope_remains_separate_from_startup(tmp_path, monkeypatch):
    root, data = inventory(tmp_path)
    root.mkdir(); (root / "pyvenv.cfg").write_text("include-system-site-packages = false\n")
    for name, version in (("torchvision", "0.26.0"), ("newton", "1.6.1"),
                          ("warp-lang", "1.17.0"), ("isaacsim", "6.2.0.0"), ("isaacsim-app", "6.2.0.0"),
                          ("isaacsim-kernel", "6.2.0.0"), ("fsspec", "2026.6.0"), ("urllib3", "2.8.0")):
        data["distributions"].append({"name": name, "version": version, "location": data["distributions"][0]["location"]})
    data["torch"] = {"status": "PASS", "file": str(root / "lib/python3.12/site-packages/torch/__init__.py"),
                     "version": "2.11.0+cu130", "cuda_available": True, "compiled_cuda": "13.0", "devices": [
                         {"kernel_status": "PASS", "tensor_device": "cuda:0"}]}
    lab = tmp_path / "lab"; lab.mkdir(); (lab / "VERSION").write_text("3.0.0\n")
    (lab / "pyproject.toml").write_text("fixture")
    def fake_run(self, label, argv, timeout=None):
        content = ""
        if label == "lab-commit": content = audit.LAB_COMMIT
        if label == "nvidia-query": content = "0, Fixture GPU, 580.95.05, 32000, 30000, 12.0\n"
        p = self.output / (label + ".txt"); p.write_text(content, encoding="utf-8")
        c = {"label": label, "status": "OK", "returncode": 0,
             "stdout": {"path": str(p), "truncated": False}}
        self.commands.append(c); return c
    monkeypatch.setattr(audit.Recorder, "run", fake_run)
    monkeypatch.setattr(audit.Recorder, "python", lambda *a, **kw: {"status": "OK", "data": data})
    for k in ("PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE", "VIRTUAL_ENV", "CONDA_PREFIX", "PIP_USER", "PIP_TARGET", "PIP_PREFIX"):
        monkeypatch.delenv(k, raising=False)
    args = audit.parser().parse_args(["verify", "--output", str(tmp_path / "pass-fixture"), "--python", str(root / "bin/python"),
                                     "--expected-venv", str(root), "--lab-source", str(lab), "--probe-torch"])
    report, code = audit.build_report(args)
    assert code == 0 and report["status"] == "PASS", report["checks"]
    assert report["standalone_startup"]["status"] == report["isaac_gpu_qualification"] == "NOT EXECUTED"
    assert report["rtx_render"] == report["episode_e2e"] == "NOT EXECUTED"
    assert "isolation/version/Torch" in report["status_scope"]
    assert (tmp_path / "pass-fixture/environment-lock.txt").exists()



def archive_fixture(tmp_path, monkeypatch, *, extra_members=()):
    """Tiny CPU synthetic archive; test-only trust pins never alter production pins."""
    archive = tmp_path / "fixture.tar.gz"
    source = tmp_path / "fixture-source"; source.mkdir()
    root = "IsaacLab-" + audit.LAB_COMMIT
    files = {"VERSION": b"3.0.0\n", "pyproject.toml": b"official-fixture-root",
             "uv.lock": b"official-fixture-lock", "source/isaaclab/pyproject.toml": b"version = '28.0.0'",
             "source/isaaclab/module.py": b"# fixture code\n"}
    with tarfile.open(archive, "w:gz") as tar:
        for name in ["", "source", "source/isaaclab"]:
            member = tarfile.TarInfo(root + ("/" + name if name else "")); member.type = tarfile.DIRTYPE
            member.mode = 0o755; tar.addfile(member)
        for name, data in files.items():
            member = tarfile.TarInfo(root + "/" + name); member.size = len(data); member.mode = 0o644
            tar.addfile(member, io.BytesIO(data))
            path = source / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_bytes(data)
        for name, kind, data in extra_members:
            member = tarfile.TarInfo(root + "/" + name); member.type = kind
            if kind == tarfile.SYMTYPE: member.linkname = data
            elif kind == tarfile.REGTYPE: member.size = len(data)
            tar.addfile(member, io.BytesIO(data) if kind == tarfile.REGTYPE else None)
    h = hashlib.sha256(archive.read_bytes()).hexdigest()
    monkeypatch.setattr(audit, "LAB_ARCHIVE_SHA256", h)
    monkeypatch.setattr(audit, "LAB_ARCHIVE_BYTES", archive.stat().st_size)
    receipt = tmp_path / "fixture-download.json"
    receipt.write_text(json.dumps({"url": audit.LAB_ARCHIVE_URL, "sha256": h, "bytes": archive.stat().st_size,
                                  "started_at": "2026-12-10T10:00:00Z", "finished_at": "2026-12-10T10:01:00Z"}))
    return source, archive, receipt


def test_complete_archive_source_pin_without_git(tmp_path, monkeypatch):
    source, archive, receipt = archive_fixture(tmp_path, monkeypatch)
    pin, evidence = audit.archive_source_pin(source, archive, receipt)
    assert not (source / ".git").exists()
    assert pin["status"] == evidence["status"] == "PASS", pin
    assert pin["actual_commit"] == audit.LAB_COMMIT and pin["actual_release"] == "3.0.0"
    assert pin["archive_sha256"] == audit.digest(archive.read_bytes())
    assert pin["compared_entries"] == 7
    assert evidence["missing"] == evidence["extra"] == evidence["changed"] == []
    assert len(evidence["tree_sha256"]) == 64


@pytest.mark.parametrize("kind", ["changed", "missing", "extra", "type_changed"])
def test_archive_source_directory_tampering_fails(tmp_path, monkeypatch, kind):
    source, archive, receipt = archive_fixture(tmp_path, monkeypatch)
    p = source / "source/isaaclab/module.py"
    if kind == "changed": p.write_text("tampered")
    elif kind == "missing": p.unlink()
    elif kind == "extra": (source / "unbound-code.py").write_text("extra")
    else: p.unlink(); p.mkdir()
    pin, evidence = audit.archive_source_pin(source, archive, receipt)
    assert pin["status"] == evidence["status"] == "FAIL"
    assert pin["actual_commit"] is None
    assert evidence["missing"] or evidence["extra"] or evidence["changed"]


def test_archive_bytes_tampering_fails_even_receipt_says_downloaded(tmp_path, monkeypatch):
    source, archive, receipt = archive_fixture(tmp_path, monkeypatch)
    archive.write_bytes(archive.read_bytes() + b"tampered")
    r = json.loads(receipt.read_text()); r.update(status="downloaded", ready=True)
    receipt.write_text(json.dumps(r))
    pin, _ = audit.archive_source_pin(source, archive, receipt)
    assert pin["status"] == "FAIL" and "archive bytes differ" in pin["reason"]


@pytest.mark.parametrize("field,value", [("url", "https://example.com/archive"),
    ("url", audit.LAB_ARCHIVE_URL + "?token=bad"), ("url", audit.LAB_ARCHIVE_URL.replace("https:", "http:")),
    ("sha256", "0" * 64), ("bytes", True), ("started_at", "2026-12-10T10:00:00"),
    ("finished_at", "2026-12-09T10:00:00Z")])
def test_archive_receipt_not_authority(tmp_path, monkeypatch, field, value):
    source, archive, receipt = archive_fixture(tmp_path, monkeypatch)
    r = json.loads(receipt.read_text()); r[field] = value; r["ready"] = True; r["verified"] = True
    receipt.write_text(json.dumps(r))
    pin, _ = audit.archive_source_pin(source, archive, receipt)
    assert pin["status"] == "FAIL"


def test_boolean_only_archive_receipt_never_passes(tmp_path, monkeypatch):
    source, archive, receipt = archive_fixture(tmp_path, monkeypatch)
    receipt.write_text('{"ready":true,"verified":true,"status":"PASS"}')
    pin, _ = audit.archive_source_pin(source, archive, receipt)
    assert pin["status"] == "FAIL"


@pytest.mark.parametrize("members", [
    [("../escape", tarfile.REGTYPE, b"x")],
    [("source/isaaclab/module.py", tarfile.REGTYPE, b"duplicate")],
    [("escape-link", tarfile.SYMTYPE, "../outside")],
    [("unsafe\\name", tarfile.REGTYPE, b"x")],
    [("fifo", tarfile.FIFOTYPE, b"")],
])
def test_unsafe_archive_entries_rejected_without_extraction(tmp_path, monkeypatch, members):
    source, archive, receipt = archive_fixture(tmp_path, monkeypatch, extra_members=members)
    pin, _ = audit.archive_source_pin(source, archive, receipt)
    assert pin["status"] == "FAIL"
    assert not (tmp_path / "escape").exists()


def test_generated_runtime_directory_explicit_and_no_source_overlap(tmp_path, monkeypatch):
    source, archive, receipt = archive_fixture(tmp_path, monkeypatch)
    runtime = source / ".venv"; runtime.mkdir(); (runtime / "runtime-only").write_text("not source")
    assert audit.archive_source_pin(source, archive, receipt)[0]["status"] == "FAIL"
    pin, evidence = audit.archive_source_pin(source, archive, receipt, generated_roots=[".venv"])
    assert pin["status"] == "PASS", pin
    assert evidence["generated_roots"][0]["path"] == ".venv"
    for name in ("source", "source/isaaclab/module.py", "../escape", "source/isaaclab"):
        assert audit.archive_source_pin(source, archive, receipt, generated_roots=[name])[0]["status"] == "FAIL"


def test_generated_root_must_not_hide_extra_file(tmp_path, monkeypatch):
    source, archive, receipt = archive_fixture(tmp_path, monkeypatch)
    (source / "extra.py").write_text("unbound")
    assert audit.archive_source_pin(source, archive, receipt, generated_roots=["extra.py"])[0]["status"] == "FAIL"


def test_source_symlink_target_normalization_safety():
    assert audit.safe_link_target(".claude/skills", "../.agents/skills") == "../.agents/skills"
    for target in ("/outside", "../../outside", "C:\\outside", "", "\\outside"):
        with pytest.raises(ValueError): audit.safe_link_target(".claude/skills", target)


def test_archive_verification_deadline_is_bounded(tmp_path, monkeypatch):
    source, archive, receipt = archive_fixture(tmp_path, monkeypatch)
    for timeout in (0, float("inf"), 301):
        assert audit.archive_source_pin(source, archive, receipt, timeout=timeout)[0]["status"] == "FAIL"
    values = iter([0, 500])
    monkeypatch.setattr(audit.time, "monotonic", lambda: next(values))
    assert "timeout" in audit.archive_source_pin(source, archive, receipt, timeout=1)[0]["reason"]


def test_archive_cli_requires_complete_arguments(tmp_path):
    for extra in (["--lab-archive", "archive"], ["--lab-archive-receipt", "receipt"],
                  ["--lab-archive", "archive", "--lab-archive-receipt", "receipt"],
                  ["--lab-generated-root", ".venv"]):
        with pytest.raises(SystemExit): audit.main(["audit", "--output", str(tmp_path), *extra])


def test_archive_report_emits_single_runner_compatible_pin(tmp_path, monkeypatch):
    source, archive, receipt = archive_fixture(tmp_path, monkeypatch)
    venv, data = inventory(tmp_path); venv.mkdir()
    (venv / "pyvenv.cfg").write_text("include-system-site-packages = false\n")
    for name, version in (("torchvision", "0.26.0"), ("newton", "1.6.1"), ("warp-lang", "1.17.0"),
                          ("isaacsim", "6.2.0.0"), ("isaacsim-app", "6.2.0.0"),
                          ("isaacsim-kernel", "6.2.0.0"), ("fsspec", "2026.6.0"), ("urllib3", "2.8.0")):
        data["distributions"].append({"name": name, "version": version, "location": data["distributions"][0]["location"]})
    data["torch"] = {"status": "PASS", "file": str(venv / "lib/torch/__init__.py"), "version": "2.11.0+cu130",
                     "cuda_available": True, "compiled_cuda": "13.0", "devices": [
                         {"kernel_status": "PASS", "tensor_device": "cuda:0"}]}
    def fake_run(self, label, argv, timeout=None):
        assert label not in ("lab-commit", "lab-status")  # no fake git init or runner change
        p = self.output / (label + ".txt")
        p.write_text("0, Fixture GPU, 580.95.05, 32000, 30000, 12.0\n" if label == "nvidia-query" else "")
        c = {"label": label, "status": "OK", "returncode": 0, "argv": argv,
             "stdout": {"path": str(p), "truncated": False, "sha256": audit.digest(p.read_bytes()),
                        "captured_bytes": p.stat().st_size}}
        self.commands.append(c); return c
    monkeypatch.setattr(audit.Recorder, "run", fake_run)
    monkeypatch.setattr(audit.Recorder, "python", lambda self, label, *a, **kw:
                        {"command_label": label, "status": "OK", "data": data})
    for k in ("PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE", "VIRTUAL_ENV", "CONDA_PREFIX", "PIP_USER", "PIP_TARGET", "PIP_PREFIX"):
        monkeypatch.delenv(k, raising=False)
    out = tmp_path / "archive-verify"
    args = audit.parser().parse_args(["verify", "--output", str(out), "--python", str(venv / "bin/python"),
        "--expected-venv", str(venv), "--lab-source", str(source), "--lab-archive", str(archive),
        "--lab-archive-receipt", str(receipt), "--probe-torch"])
    report, code = audit.build_report(args)
    assert code == 0 and report["status"] == "PASS", report["checks"]
    pins = [c for c in report["checks"] if c["check"] == "lab_source_pin"]
    assert len(pins) == 1 and pins[0]["actual_commit"] == audit.LAB_COMMIT
    assert pins[0]["evidence"]["sha256"] == audit.digest((out / "lab-archive-source-binding.json").read_bytes())
    # Read the runner's pure readiness function, not its heavyweight module imports.
    runner = SCRIPT.parent / "isaac_lab_qualification.py"
    nodes = ast.parse(runner.read_text(encoding="utf-8-sig")).body
    readiness = next(n for n in nodes if isinstance(n, ast.FunctionDef) and n.name == "readiness")
    namespace = {"read_json": lambda p: json.loads(Path(p).read_text(encoding="utf-8")),
                 "OFFICIAL_COMMIT": audit.LAB_COMMIT, "Path": Path,
                 "sha256_file": lambda p: audit.digest(Path(p).read_bytes())}
    exec(compile(ast.Module(body=[readiness], type_ignores=[]), str(runner), "exec"), namespace)
    result = namespace["readiness"](out / "environment-verification.json")
    assert result["sha256"] == audit.digest((out / "environment-verification.json").read_bytes())
    assert report["isaac_gpu_qualification"] == report["standalone_startup"]["status"] == "NOT EXECUTED"


def test_explicit_egg_info_cache_exclusions_do_not_hide_source_edits(tmp_path, monkeypatch):
    source, archive, receipt = archive_fixture(tmp_path, monkeypatch)
    generated = ["source/isaaclab/isaaclab.egg-info", "source/isaaclab/__pycache__"]
    for name in generated:
        p = source / name; p.mkdir(); (p / "generated-metadata").write_text("runtime")
    assert audit.archive_source_pin(source, archive, receipt)[0]["status"] == "FAIL"
    pin, evidence = audit.archive_source_pin(source, archive, receipt, generated_roots=generated)
    assert pin["status"] == "PASS", pin
    assert evidence["declared_generated_roots"] == generated
    assert {r["path"] for r in evidence["generated_roots"]} == set(generated)
    (source / "source/isaaclab/module.py").write_text("changed source despite allowed generated directories")
    pin, evidence = audit.archive_source_pin(source, archive, receipt, generated_roots=generated)
    assert pin["status"] == "FAIL" and "source/isaaclab/module.py" in evidence["changed"]
    assert audit.archive_source_pin(source, archive, receipt, generated_roots=["source/isaaclab/*"])[0]["status"] == "FAIL"


def test_pinned_archive_constants_are_authorized_exact_download():
    assert audit.LAB_ARCHIVE_URL == "https://codeload.github.com/isaac-sim/IsaacLab/tar.gz/e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4"
    assert audit.LAB_ARCHIVE_SHA256 == "3c85f8a2914bd0e8ef75cd7c4a739e5f6546a055f6c8b9e12e19bd4c9811a508"
    assert audit.LAB_ARCHIVE_BYTES == 28822389



def editable_fixture(tmp_path):
    root, data = inventory(tmp_path)
    site = root / "lib/python3.12/site-packages"; site.mkdir(parents=True)
    source = tmp_path / "explicit-source"; package = source / "pkg"; (package / "namespace").mkdir(parents=True)
    module = "__editable___pkg_1_0_finder"
    placeholder = "__editable__.pkg-1.0.finder.__path_hook__"
    path = site / (module + ".py")
    mapping = {"pkg": str(package)}; namespaces = {"pkg.namespace": [str(package / "namespace")]}
    code = f"MAPPING = {mapping!r}\nNAMESPACES = {namespaces!r}\nPATH_PLACEHOLDER = {placeholder!r}\n" + (
        "class _EditableNamespaceFinder:\n"
        "    @classmethod\n"
        "    def _path_hook(cls, path):\n"
        "        if path == PATH_PLACEHOLDER:\n"
        "            return cls\n"
        "        raise ImportError\n")
    path.write_text(code)
    pth = site / "__editable__.pkg-1.0.pth"; pth.write_text(f"import {module}; {module}.install()\n")
    finder = {"module": module, "placeholder": placeholder, "file": str(path), "spec_origin": str(path),
              "sha256": audit.digest(path.read_bytes()), "mapping": mapping, "namespaces": namespaces,
              "hooks": [{"module": module, "qualname": "_EditableNamespaceFinder._path_hook", "code_filename": str(path)}],
              "pth": [{"path": str(pth), "sha256": audit.digest(pth.read_bytes())}]}
    data["editable_finders"] = [finder]; data["sys_path"].append(placeholder)
    return root, data, source, finder


def test_real_venv_finder_with_explicit_mapping_hook_is_accepted(tmp_path):
    root, data, source, finder = editable_fixture(tmp_path)
    checks = audit.isolation_checks(data, root, {}, [source])
    assert check_map(checks)["effective_sys_path"] == "PASS"
    assert check_map(checks)["editable_finder_source_binding"] == "PASS"
    proof = next(c for c in checks if c["check"] == "editable_finder_source_binding")["detail"][0]
    assert proof["source"]["sha256"] == finder["sha256"]


def test_editable_string_without_real_finder_is_not_whitelisted(tmp_path):
    root, data = inventory(tmp_path)
    data["sys_path"].append("__editable__.isaaclab-28.0.0.finder.__path_hook__")
    assert check_map(audit.isolation_checks(data, root, {}))["effective_sys_path"] == "FAIL"


@pytest.mark.parametrize("case", ["external_module", "spec_origin", "sha", "missing_hook", "external_hook", "pth_hash", "malicious_pth", "mapping_external", "namespace_external", "malicious_hook", "missing_source_root", "duplicate_finder"])
def test_untrusted_editable_origin_mapping_hook_rejected(tmp_path, case):
    root, data, source, finder = editable_fixture(tmp_path)
    path = Path(finder["file"]); pth = Path(finder["pth"][0]["path"])
    roots = [source]
    if case == "external_module":
        outside = tmp_path / path.name; outside.write_bytes(path.read_bytes()); finder["file"] = finder["spec_origin"] = str(outside)
    elif case == "spec_origin": finder["spec_origin"] = str(tmp_path / "outside.py")
    elif case == "sha": finder["sha256"] = "0" * 64
    elif case == "missing_hook": finder["hooks"] = []
    elif case == "external_hook": finder["hooks"][0]["code_filename"] = str(tmp_path / "outside.py")
    elif case == "pth_hash": finder["pth"][0]["sha256"] = "0" * 64
    elif case == "malicious_pth":
        pth.write_text(pth.read_text() + "import malicious\n");finder["pth"][0]["sha256"] = audit.digest(pth.read_bytes())
    elif case in ("mapping_external", "namespace_external"):
        outside = tmp_path / "external-packages"; outside.mkdir()
        original = finder["mapping"]["pkg"] if case == "mapping_external" else finder["namespaces"]["pkg.namespace"][0]
        path.write_text(path.read_text().replace(repr(original),repr(str(outside))))
        if case == "mapping_external":finder["mapping"]["pkg"] = str(outside)
        else:finder["namespaces"]["pkg.namespace"] = [str(outside)]
        finder["sha256"] = audit.digest(path.read_bytes())
    elif case == "malicious_hook":
        path.write_text(path.read_text().replace("return cls", "return malicious_redirect"));finder["sha256"] = audit.digest(path.read_bytes())
    elif case == "missing_source_root": roots = []
    else:data["editable_finders"].append(deepcopy(finder))
    checks = check_map(audit.isolation_checks(data, root, {}, roots))
    assert checks["effective_sys_path"] == checks["editable_finder_source_binding"] == "FAIL"


def test_editable_fix_does_not_change_true_pip_failure(tmp_path):
    root, data, source, finder = editable_fixture(tmp_path)
    assert check_map(audit.isolation_checks(data, root, {}, [source]))["effective_sys_path"] == "PASS"
    # The fixture does not create a passing environment report or waive pip_check.
    assert "pip_check" not in check_map(audit.isolation_checks(data, root, {}, [source]))


@pytest.mark.parametrize("name,floor,version,expected", [
    ("fsspec", "2026.6.0", "2026.2.0", "FAIL"),
    ("fsspec", "2026.6.0", "2026.6.0", "PASS"),
    ("fsspec", "2026.6.0", "2027.1.0", "PASS"),
    ("fsspec", "2026.6.0", "2026.6.0rc1", "FAIL"),
    ("fsspec", "2026.6.0", "2026.6.0+vendor", "PASS"),
    ("urllib3", "2.8.0", "2.7.0", "FAIL"),
    ("urllib3", "2.8.0", "2.8.0", "PASS"),
    ("urllib3", "2.8.0", "2.10.0", "PASS"),
    ("urllib3", "2.8.0", "2.8.0.dev1", "FAIL"),
    ("urllib3", "2.8.0", "invalid-version", "FAIL"),
])
def test_workspace_floors_use_pep440_not_exact_lock(tmp_path, name, floor, version, expected):
    _, data = inventory(tmp_path)
    data["distributions"].append({"name": name, "version": version, "location": "/unused"})
    check = next(c for c in audit.exact_version_checks(data) if c["check"] == f"version_{name}_floor")
    assert check["required"] == ">=" + floor
    assert check["status"] == expected


@pytest.mark.parametrize("name,version,check", [
    ("fsspec", "2026.6.0", "version_fsspec_floor"),
    ("urllib3", "2.8.0", "version_urllib3_floor"),
    ("isaacsim-kernel", "6.2.0.0", "version_isaacsim-kernel"),
])
@pytest.mark.parametrize("count", [0, 2])
def test_workspace_packages_missing_or_duplicate_fail(tmp_path, name, version, check, count):
    _, data = inventory(tmp_path)
    data["distributions"] += [{"name": name, "version": version, "location": "/unused"} for _ in range(count)]
    assert check_map(audit.exact_version_checks(data))[check] == "FAIL"


def test_kernel_version_and_normalized_name(tmp_path):
    _, data = inventory(tmp_path)
    data["distributions"].append({"name": "IsaacSim_Kernel", "version": "6.1.0.0", "location": "/unused"})
    assert check_map(audit.exact_version_checks(data))["version_isaacsim-kernel"] == "FAIL"
    data["distributions"][-1]["version"] = "6.2.0.0"
    assert check_map(audit.exact_version_checks(data))["version_isaacsim-kernel"] == "PASS"


def test_floors_fail_closed_without_version_parser(tmp_path, monkeypatch):
    import builtins
    original = builtins.__import__
    def no_parser(name, *args, **kwargs):
        if name in ("packaging.version", "pip._vendor.packaging.version"):
            raise ImportError("version parser unavailable")
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", no_parser)
    _, data = inventory(tmp_path)
    data["distributions"] += [{"name": n, "version": v, "location": "/unused"}
                              for n, v in (("fsspec", "2026.6.0"), ("urllib3", "2.8.0"))]
    checks = check_map(audit.exact_version_checks(data))
    assert checks["version_fsspec_floor"] == checks["version_urllib3_floor"] == "FAIL"


@pytest.mark.parametrize("alias", ["IsaacSim.Kernel", "isaacsim__kernel", "IsaacSim-_.Kernel"])
@pytest.mark.parametrize("version", ["6.2.0.0", "6.1.0.0"])
@pytest.mark.parametrize("reverse", [False, True])
def test_kernel_canonical_aliases_cannot_bypass_uniqueness(tmp_path, alias, version, reverse):
    _, data = inventory(tmp_path)
    pair = [{"name": "isaacsim-kernel", "version": "6.2.0.0", "location": "/unused"},
            {"name": alias, "version": version, "location": "/unused"}]
    data["distributions"] += pair[::-1] if reverse else pair
    assert check_map(audit.exact_version_checks(data))["version_isaacsim-kernel"] == "FAIL"


@pytest.mark.parametrize("alias", ["IsaacSim.Kernel", "isaacsim__kernel", "IsaacSim-_.Kernel"])
def test_single_kernel_canonical_alias_matches(tmp_path, alias):
    _, data = inventory(tmp_path)
    data["distributions"].append({"name": alias, "version": "6.2.0.0", "location": "/unused"})
    assert check_map(audit.exact_version_checks(data))["version_isaacsim-kernel"] == "PASS"


def test_floor_version_parser_pip_vendor_fallback(tmp_path, monkeypatch):
    import builtins
    original = builtins.__import__
    def vendor_only(name, *args, **kwargs):
        if name == "packaging.version":
            raise ImportError("external packaging unavailable")
        return original(name, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", vendor_only)
    _, data = inventory(tmp_path)
    data["distributions"] += [{"name": n, "version": v, "location": "/unused"}
                              for n, v in (("fsspec", "2026.6.0"), ("urllib3", "2.8.0"))]
    checks = check_map(audit.exact_version_checks(data))
    assert checks["version_fsspec_floor"] == checks["version_urllib3_floor"] == "PASS"


@pytest.mark.parametrize("version", ["6.2.0.0+", "6.2.0.0+invalid!", "6.2.0.0+vendor+extra", None, 6200])
def test_kernel_invalid_full_version_is_rejected(tmp_path, version):
    _, data = inventory(tmp_path)
    data["distributions"].append({"name": "isaacsim-kernel", "version": version, "location": "/unused"})
    assert check_map(audit.exact_version_checks(data))["version_isaacsim-kernel"] == "FAIL"


@pytest.mark.parametrize("version", ["6.2.0.0", "6.2.0.0+vendor.1"])
def test_kernel_valid_public_pin_and_local_build(tmp_path, version):
    _, data = inventory(tmp_path)
    data["distributions"].append({"name": "isaacsim-kernel", "version": version, "location": "/unused"})
    assert check_map(audit.exact_version_checks(data))["version_isaacsim-kernel"] == "PASS"
