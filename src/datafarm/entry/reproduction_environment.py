"""Reproducible profile installation and bounded environment checks (stdlib host).

This is deployment glue, not a simulator/agent/Judge implementation. No credentials,
full environment dumps, automatic backend substitution, or global package changes.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import importlib.metadata
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid

from datafarm.kernel.io import atomic_write_json, sha256_file, sha256_json, utc_now

ROOT = Path(__file__).resolve().parents[3]
PROFILES = ("core", "native-mujoco", "isaac-lab", "isaac-rtx")
MARKER = ".datafarm-environment.json"
PIP = {"version": "25.3", "url": "https://files.pythonhosted.org/packages/44/3c/d717024885424591d5376220b5e836c2d5293ce2011523c9de23ff7bf068/pip-25.3-py3-none-any.whl", "sha256": "9655943313a94722b7774661c21049070f6bbb0a1516bf02f7c8d5d9201514cd"}
VERSIONS = {"numpy": "numpy", "pydantic": "pydantic", "Pillow": "Pillow", "h5py": "h5py", "opencv-python-headless": "opencv-python-headless", "torch": "torch", "mujoco": "mujoco", "isaaclab": "isaaclab", "isaacsim": "isaacsim", "newton": "newton", "warp-lang": "warp-lang", "mujoco-mjx": "mujoco-mjx", "mujoco-warp": "mujoco-warp", "av": "av", "pyarrow": "pyarrow"}
ENV_PURPOSES = {"MUJOCO_GL": "select EGL for native rendering", "PYOPENGL_PLATFORM": "select EGL OpenGL loader", "PYTHONPATH": "explicit source import paths; use absolute paths", "CUDA_VISIBLE_DEVICES": "GPU visibility scope", "DATAFARM_BINDINGS": "deployment-local path mapping (never copied)", "HTTP_PROXY": "optional network transport", "HTTPS_PROXY": "optional network transport"}


class EnvironmentError(RuntimeError):
    """Fail-closed deployment error."""


def safe_text(value: str) -> str:
    # pip/subprocess errors can contain private-index or proxy URLs. Do not retain them.
    value = re.sub(r"(?i)\b(?:https?|ftp)://[^\s'\"<>]+", "<redacted-url>", value)
    value = re.sub(r"(?i)((?:token|api[_-]?key|password|authorization)\s*[:=]\s*)\S+", r"\1<redacted>", value)
    return value


def _process(command, *, env=None, timeout=60, cwd=None):
    start = time.monotonic()
    try:
        result = subprocess.run(list(map(str, command)), env=env, cwd=cwd, capture_output=True,
                                text=True, errors="replace", timeout=timeout)
        return {"returncode": result.returncode, "stdout": safe_text(result.stdout),
                "stderr": safe_text(result.stderr), "duration_s": round(time.monotonic()-start, 3)}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"returncode": -1, "stdout": "", "stderr": safe_text(str(exc)),
                "duration_s": round(time.monotonic()-start, 3)}


def _profile(root, profile):
    if profile not in PROFILES:
        raise EnvironmentError(f"unknown profile: {profile}")
    path = Path(root) / "configs/reproduction/profiles" / (profile + ".json")
    result = json.loads(path.read_text(encoding="utf-8"))
    if result.get("schema") != "datafarm.runtime-profile/1" or result.get("profile") != profile:
        raise EnvironmentError("profile schema/identity mismatch")
    if result.get("pip_extras") not in (["dev", "workflow"], ["dev", "workflow", "mujoco"]):
        raise EnvironmentError("profile must reuse declared pyproject extras")
    return path, result


def _python(target):
    return Path(target) / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _check_kind(info, path, *, directory=False):
    # Windows junctions and other reparse points need not report S_ISLNK.
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
        raise EnvironmentError(f"installer paths must not be symlinks/junctions: {path}")
    if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
        raise EnvironmentError(f"installer path must be a {'directory' if directory else 'regular file'}: {path}")
    if not directory and info.st_nlink != 1:
        raise EnvironmentError(f"installer files must not have hard links: {path}")


def _check_path(path, *, directory=False, missing=False):
    path = Path(os.path.abspath(path))
    for parent in reversed(path.parents):
        try:
            info = parent.lstat()
        except FileNotFoundError:
            continue
        _check_kind(info, parent, directory=True)
    try:
        info = path.lstat()
    except FileNotFoundError:
        if missing:
            return None
        raise EnvironmentError(f"installer path is missing: {path}") from None
    _check_kind(info, path, directory=directory)
    return info


def _same_file(opened, current, path):
    if current is None or not os.path.samestat(opened, current):
        raise EnvironmentError(f"installer path changed while opening: {path}")


@contextmanager
def _directory_handle(path, *, create=False):
    """Anchor POSIX operations to no-follow directory descriptors, including ancestors.

    Windows lacks dir_fd/O_NOFOLLOW: reparse/type and identity checks bracket opens
    and publication there. This is not isolation from a hostile same-identity user.
    """
    path = Path(os.path.abspath(path))
    _check_path(path, directory=True, missing=create)
    fd = None
    try:
        if os.name != "nt":
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            fd = os.open(path.anchor, flags)
            for part in path.parts[1:]:
                if create:
                    try:
                        os.mkdir(part, mode=0o700, dir_fd=fd)
                    except FileExistsError:
                        pass
                child = os.open(part, flags, dir_fd=fd)
                os.close(fd)
                fd = child
            _same_file(os.fstat(fd), _check_path(path, directory=True), path)
        else:
            if create:
                for item in [*reversed(path.parents), path]:
                    item.mkdir(mode=0o700, exist_ok=True)
                    _check_path(item, directory=True)
            info = _check_path(path, directory=True)
        yield fd
        if os.name == "nt":
            _same_file(info, _check_path(path, directory=True), path)
    except OSError as exc:
        raise EnvironmentError(f"cannot safely access installer directory: {path}") from exc
    finally:
        if fd is not None:
            os.close(fd)


def _open_regular(path, flags, *, directory_fd=None, create=False):
    path = Path(path)
    _check_path(path, missing=create)
    name = path.name if directory_fd is not None else path
    options = {"dir_fd": directory_fd} if directory_fd is not None else {}
    flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    fd = None
    try:
        if create:
            try:
                fd = os.open(name, flags | os.O_CREAT | os.O_EXCL, 0o600, **options)
            except FileExistsError:
                _check_path(path)
        if fd is None:
            fd = os.open(name, flags, **options)
        opened = os.fstat(fd)
        _check_kind(opened, path)
        current = os.stat(name, follow_symlinks=False, **options)
        _check_kind(current, path)
        _same_file(opened, current, path)
        _same_file(opened, _check_path(path), path)
        return fd
    except BaseException as exc:
        if fd is not None:
            os.close(fd)
        if isinstance(exc, OSError):
            raise EnvironmentError(f"cannot safely open installer regular file: {path}") from exc
        raise


@contextmanager
def _install_lock(directory):
    # Never append before acquiring: a rejected contender must not mutate bytes.
    directory = Path(os.path.abspath(directory))
    with _directory_handle(directory, create=True) as directory_fd:
        lock = directory / "installer.lock"
        fd = _open_regular(lock, os.O_RDWR, directory_fd=directory_fd, create=True)
        with os.fdopen(fd, "r+b") as handle:
            try:
                if os.name == "nt":
                    import msvcrt
                    handle.seek(0)
                    # Windows permits locking a byte range beyond EOF.
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise EnvironmentError("another installer owns this environment") from exc
            try:
                _same_file(os.fstat(handle.fileno()), _check_path(lock), lock)
                if directory_fd is not None:
                    _same_file(os.fstat(directory_fd), _check_path(directory, directory=True), directory)
                if os.name == "nt" and os.fstat(handle.fileno()).st_size == 0:
                    handle.write(b"0")
                    handle.flush()
                yield
            finally:
                if os.name == "nt":
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _read_marker(path):
    if not path.parent.exists():
        return None
    with _directory_handle(path.parent) as directory_fd:
        fd = _open_regular(path, os.O_RDONLY, directory_fd=directory_fd)
        with os.fdopen(fd, "r", encoding="utf-8") as handle:
            return json.load(handle)


def _write_marker(path, value):
    # Exclusive temporary creation + anchored replace never writes through a marker.
    with _directory_handle(path.parent) as directory_fd:
        _check_path(path, missing=True)
        temporary = path.with_name("." + path.name + "-" + uuid.uuid4().hex + ".tmp")
        name = temporary.name if directory_fd is not None else temporary
        options = {"dir_fd": directory_fd} if directory_fd is not None else {}
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600, **options)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(value, handle, indent=2, ensure_ascii=False)
                handle.write("\n")
                handle.flush()
                os.fsync(handle.fileno())
            _check_path(path, missing=True)
            if directory_fd is not None:
                _same_file(os.fstat(directory_fd), _check_path(path.parent, directory=True), path.parent)
                os.replace(name, path.name, src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
            else:
                _check_path(path.parent, directory=True)
                os.replace(temporary, path)
        finally:
            try:
                os.unlink(name, **options)
            except FileNotFoundError:
                pass


def _hash_regular(path, *, directory_fd=None):
    fd = _open_regular(path, os.O_RDONLY, directory_fd=directory_fd)
    with os.fdopen(fd, "rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
        _check_kind(os.fstat(handle.fileno()), path)
        _same_file(os.fstat(handle.fileno()), _check_path(path), path)
        return digest


def _bootstrap_wheel(control, wheelhouse=None):
    """Verify no-follow cache reads; publish only an exclusive, hash-checked copy.

    Hard-link publication is no-replace on Linux/Windows, including dangling links.
    Failed partials remain evidence. No cache path is opened for writing/truncation.
    """
    control = Path(os.path.abspath(control))
    wheel = control / "pip-25.3-py3-none-any.whl"
    with _directory_handle(control) as directory_fd:
        info = _check_path(control, directory=True)
        def check_directory():
            _same_file(os.fstat(directory_fd) if directory_fd is not None else info,
                       _check_path(control, directory=True), control)
        if _check_path(wheel, missing=True) is not None:
            if _hash_regular(wheel, directory_fd=directory_fd) != PIP["sha256"]:
                raise EnvironmentError("cached pip bootstrap corrupt; refuse")
            check_directory()
            return wheel
        partial = control / ("pip-download-" + uuid.uuid4().hex + ".partial")
        name = partial.name if directory_fd is not None else partial
        options = {"dir_fd": directory_fd} if directory_fd is not None else {}
        check_directory()
        fd = os.open(name, os.O_RDWR | os.O_CREAT | os.O_EXCL |
                     getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0), 0o600, **options)
        with os.fdopen(fd, "w+b") as handle:
            _check_kind(os.fstat(handle.fileno()), partial)
            _same_file(os.fstat(handle.fileno()), _check_path(partial), partial)
            if wheelhouse is not None:
                source = Path(wheelhouse) / wheel.name
                with _directory_handle(source.parent) as source_fd:
                    source_handle = _open_regular(source, os.O_RDONLY, directory_fd=source_fd)
                    with os.fdopen(source_handle, "rb") as response:
                        shutil.copyfileobj(response, handle)
                        _check_kind(os.fstat(response.fileno()), source)
                        _same_file(os.fstat(response.fileno()), _check_path(source), source)
            else:
                with urllib.request.urlopen(PIP["url"], timeout=60) as response:
                    shutil.copyfileobj(response, handle)
            handle.flush()
            os.fsync(handle.fileno())
            handle.seek(0)
            if hashlib.file_digest(handle, "sha256").hexdigest() != PIP["sha256"]:
                raise EnvironmentError("pip bootstrap SHA256 mismatch; partial retained")
            check_directory()
            _check_kind(os.fstat(handle.fileno()), partial)
            _same_file(os.fstat(handle.fileno()), _check_path(partial), partial)
            _check_path(wheel, missing=True)
            # Do not replace an existing regular file OR follow a raced symlink.
            try:
                if directory_fd is not None:
                    os.link(name, wheel.name, src_dir_fd=directory_fd,
                            dst_dir_fd=directory_fd, follow_symlinks=False)
                else:
                    os.link(partial, wheel, follow_symlinks=False)
            except FileExistsError as exc:
                raise EnvironmentError("bootstrap cache appeared during publication; refuse overwrite") from exc
        os.unlink(name, **options)
        check_directory()
        if _hash_regular(wheel, directory_fd=directory_fd) != PIP["sha256"]:
            raise EnvironmentError("published pip bootstrap corrupt; refuse")
        return wheel


def _validate_target(target):
    target = Path(os.path.abspath(target))
    info = _check_path(target, directory=True, missing=True)
    if target == Path(target.anchor) or target == Path.home() or target == Path(sys.prefix):
        raise EnvironmentError("refuse root, home or active interpreter environment")
    marker = _check_path(target / MARKER, missing=True)
    if info is not None and marker is None:
        raise EnvironmentError("unknown existing target: never adopt or overwrite it")
    return target


def _installed(python):
    code = "import importlib.metadata,json; print(json.dumps(sorted([{'name':d.metadata['Name'],'version':d.version} for d in importlib.metadata.distributions()],key=lambda d:d['name'].lower())))"
    result = _process([python, "-I", "-c", code])
    if result["returncode"]:
        raise EnvironmentError("cannot inventory target interpreter: " + result["stderr"])
    return json.loads(result["stdout"])


def _inventory_matches(actual, expected):
    return {d["name"].lower(): d["version"] for d in actual} == {d["name"].lower(): d["version"] for d in expected}


def _write_exact_lock(path, packages):
    # Distribution-only pins: editable source identity is recorded separately.
    lines = ["# Exact distribution versions for THIS platform/profile; not a universal or wheel-hash lock."]
    lines += [d["name"] + "==" + d["version"] for d in packages if d["name"].lower() != "datafarm-lite"]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def install(root: Path, profile: str, target: Path, *, base_python=None, lock=None,
            resume=False, timeout=1800, wheelhouse=None):
    root = Path(root).resolve()
    target = _validate_target(target)
    profile_path, definition = _profile(root, profile)
    if definition["provisioning"] != "pip":
        raise EnvironmentError("Isaac runtime is externally provisioned; inventory/preflight it explicitly, never install into or overwrite it")
    base_python = Path(base_python or sys.executable).absolute()
    base = _process([base_python, "-I", "-c", "import sys,json,platform; print(json.dumps({'version':platform.python_version(),'implementation':platform.python_implementation(),'machine':platform.machine(),'executable':sys.executable}))"])
    if base["returncode"]:
        raise EnvironmentError("base interpreter cannot execute")
    base_info = json.loads(base["stdout"])
    if tuple(map(int, base_info["version"].split(".")[:2])) < (3, 11):
        raise EnvironmentError("Python >=3.11 required")
    lock = Path(lock).resolve() if lock else None
    if lock:
        for line in lock.read_text().splitlines():
            if line.strip() and not line.startswith("#") and not re.fullmatch(r"[A-Za-z0-9_.-]+==[A-Za-z0-9_.+!-]+", line):
                raise EnvironmentError("lock must contain exact distribution==version pins only")
    wheelhouse = Path(os.path.abspath(wheelhouse)) if wheelhouse else None
    wheel_inputs = None
    if wheelhouse:
        with _directory_handle(wheelhouse) as wheelhouse_fd:
            wheels = sorted(wheelhouse.glob('*.whl'))
            if not wheels:
                raise EnvironmentError('explicit wheelhouse must contain wheels')
            wheel_inputs = {p.name: _hash_regular(p, directory_fd=wheelhouse_fd) for p in wheels}
    inputs = {"wheelhouse_sha256": sha256_json(wheel_inputs) if wheel_inputs else None, "profile": profile, "profile_sha256": sha256_file(profile_path),
              "pyproject_sha256": sha256_file(root / "pyproject.toml"),
              "installer_sha256": sha256_file(Path(__file__)), "source_root": str(root),
              "base_interpreter": base_info, "lock_sha256": sha256_file(lock) if lock else None,
              "pip_bootstrap_sha256": PIP["sha256"]}
    fingerprint = sha256_json(inputs)
    control = target.with_name(target.name + ".datafarm-install")
    with _install_lock(control):
        _check_path(control / "pip-25.3-py3-none-any.whl", missing=True)
        target = _validate_target(target)
        marker_path = target / MARKER
        marker = _read_marker(marker_path)
        if marker and (marker.get("schema") != "datafarm.environment-install/1" or marker.get("input_sha256") != fingerprint):
            raise EnvironmentError("owned target has different input hashes; choose a new target")
        if marker and marker["status"] == "complete":
            actual = _installed(_python(target))
            check = _process([_python(target), "-I", "-m", "pip", "check"])
            if not _inventory_matches(actual, marker["packages"]) or check["returncode"]:
                raise EnvironmentError("completed environment drifted; refuse silent repair")
            return {"schema": "datafarm.environment-install/1", "status": "complete", "reused": True,
                    "target": str(target), "input_sha256": fingerprint, "marker": str(marker_path),
                    "pip_check": check, "packages": actual}
        if marker and not resume:
            raise EnvironmentError("incomplete installation: explicit --resume required")
        with _directory_handle(target, create=True):
            pass
        attempt = control / (utc_now().replace(":", "-") + "-" + uuid.uuid4().hex[:8])
        attempt.mkdir()
        marker = marker or {"schema": "datafarm.environment-install/1", "input_sha256": fingerprint,
                            "inputs": inputs, "target": str(target), "attempts": []}
        marker["status"] = "installing"
        marker["attempts"].append(str(attempt))
        _write_marker(marker_path, marker)
        commands = []
        def run(name, cmd):
            result = _process(cmd, timeout=timeout, cwd=root)
            commands.append({"stage": name, "argv": list(map(str, cmd)), **result})
            atomic_write_json(attempt / "commands.json", commands)
            (attempt / (name + ".log")).write_text(result["stdout"] + result["stderr"], encoding="utf-8")
            if result["returncode"]:
                raise EnvironmentError(f"{name} failed; see {attempt / (name + '.log')}")
            return result
        try:
            if not (target / "pyvenv.cfg").exists() or not _python(target).exists():
                run("venv", [base_python, "-I", "-m", "venv", "--without-pip", target])
            python = _python(target)
            identity = run("venv-identity", [python, "-I", "-c", "import sys; print(sys.prefix); assert sys.prefix != sys.base_prefix"])
            if Path(identity["stdout"].strip()).absolute() != target:
                raise EnvironmentError("venv interpreter prefix mismatch")
            wheel = _bootstrap_wheel(control, wheelhouse)
            bootstrap = "import runpy,sys; wheel=sys.argv[1]; sys.argv=['pip',*sys.argv[2:]]; sys.path.insert(0,wheel); runpy.run_module('pip',run_name='__main__')"
            run("bootstrap-pip", [python, "-I", "-c", bootstrap, wheel, "install", "--no-deps", wheel])
            requirement = str(root) + "[" + ",".join(definition["pip_extras"]) + "]"
            offline = ["--no-index", "--find-links", str(wheelhouse)] if wheelhouse else []
            if wheelhouse:
                run("build-tools", [python, "-I", "-m", "pip", "install", *offline, "setuptools>=68", "wheel"])
            if lock:
                run("dependencies", [python, "-I", "-m", "pip", "install", *offline, "-r", lock])
                run("editable", [python, "-I", "-m", "pip", "install", *offline, "--no-deps", "--no-build-isolation", "-e", requirement])
            else:
                run("dependencies", [python, "-I", "-m", "pip", "install", *offline, *(["--no-build-isolation"] if wheelhouse else []), "setuptools>=68", "wheel", "-e", requirement])
            check = run("pip-check", [python, "-I", "-m", "pip", "check"])
            packages = _installed(python)
            if lock:
                expected = {line.split("==")[0].lower(): line.split("==")[1] for line in lock.read_text().splitlines() if line and not line.startswith("#")}
                actual = {d["name"].lower(): d["version"] for d in packages if d["name"].lower() != "datafarm-lite"}
                if actual != expected:
                    raise EnvironmentError("installed distributions differ from exact lock")
            _write_exact_lock(attempt / "exact-requirements.txt", packages)
            marker.update(status="complete", completed_at=utc_now(), packages=packages,
                          last_attempt=str(attempt), pip_check=check,
                          exact_lock_sha256=sha256_file(attempt / "exact-requirements.txt"))
            _write_marker(marker_path, marker)
            return {**marker, "reused": False, "marker": str(marker_path)}
        except BaseException as exc:
            marker.update(status="failed", failure=safe_text(str(exc)), last_attempt=str(attempt))
            _write_marker(marker_path, marker)
            atomic_write_json(attempt / "failure.json", {"status": "FAIL", "reason": safe_text(str(exc)), "resume": "same arguments plus --resume; no completed claim"})
            raise


def inventory():
    packages = sorted([{"name": d.metadata["Name"], "version": d.version} for d in importlib.metadata.distributions()], key=lambda d: d["name"].lower())
    exact = {d["name"].lower(): d["version"] for d in packages}
    tools = {}
    for name in ("bwrap", "proot", "ffmpeg", "ffprobe", "node", "codex", "nvcc", "nvidia-smi"):
        executable = shutil.which(name)
        flag = "-version" if name in ("ffmpeg", "ffprobe") else "--version"
        version = _process([executable, flag], timeout=20) if executable else None
        tools[name] = {"path": executable, "version": (version["stdout"] + version["stderr"]).splitlines()[:2] if version else None,
                       "returncode": version["returncode"] if version else None}
    gpu = _process([tools["nvidia-smi"]["path"], "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"], timeout=20) if tools["nvidia-smi"]["path"] else None
    memory = None
    if Path("/proc/meminfo").exists():
        memory = next((line for line in Path("/proc/meminfo").read_text().splitlines() if line.startswith("MemTotal:")), None)
    return {"schema": "datafarm.environment-inventory/1", "collected_at": utc_now(),
            "python": {"version": platform.python_version(), "executable": sys.executable, "prefix": sys.prefix, "base_prefix": sys.base_prefix},
            "system": {"platform": platform.platform(), "machine": platform.machine(), "cpu_count": os.cpu_count(), "memory": memory,
                       "disk": dict(zip(("total", "used", "free"), shutil.disk_usage(Path.cwd()))),
                       "os_release": Path("/etc/os-release").read_text() if Path("/etc/os-release").exists() else None},
            "packages": packages, "selected_versions": {k: exact.get(v.lower()) for k,v in VERSIONS.items()},
            "tools": tools, "gpu": gpu,
            "environment": [{"name": name, "present": name in os.environ, "purpose": purpose} for name,purpose in ENV_PURPOSES.items()],
            "external_services": "UNKNOWN/not probed; no credentials or configuration values collected",
            "scope": "exact installed inventory for this interpreter/platform; not production or physical acceptance"}


def probe_environment(root: Path, profile: str, level: int = 1, *, expert_runtime=None):
    if level not in (0, 1, 2):
        raise EnvironmentError("environment probe supports levels 0..2 only")
    _, definition = _profile(root, profile)
    runtime_metadata = None
    if expert_runtime is not None:
        if profile != 'native-mujoco':
            raise EnvironmentError('explicit worker runtime requires native-mujoco profile')
        from datafarm.adapters.sandbox.scene_runtime import runtime_record
        runtime_metadata = runtime_record(expert_runtime)
    checks = []
    def check(name, status, detail, *, at=0, required=True, remedy=None):
        checks.append({"name": name, "level": at, "status": status, "required": required,
                       "detail": detail, "remedy": remedy})
    check("python", "PASS" if sys.version_info >= (3,11) else "FAIL", platform.python_version(), remedy="select Python >=3.11")
    check("checkout", "PASS" if (Path(root)/"pyproject.toml").is_file() else "FAIL", "pyproject.toml presence", remedy="use complete pinned checkout")
    check("platform", "PASS" if sys.platform == "linux" else "WARN", platform.platform(), required=False, remedy="use Linux/WSL for production isolation")
    for name in definition["system_tools"]:
        if name == "bwrap" and runtime_metadata is not None:
            continue  # Explicit PRoot paths were validated; no PATH-based bwrap prerequisite.
        executable = shutil.which(name)
        windows = executable and (executable.lower().endswith(".exe") or "/mnt/c/" in executable.lower())
        status = "FAIL" if windows and sys.platform == "linux" else ("PASS" if executable else "BLOCKED")
        check("tool:"+name, status, str(executable) if executable else "not installed", remedy="provision native Linux " + name)
    for name in ("node", "codex", "proot"):
        check("optional:"+name, "PASS" if shutil.which(name) else "SKIP", "optional shared capability, not an agent-free dependency", required=False)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(Path(root).resolve()/"src")
    env["MUJOCO_GL"] = "egl"
    env["PYOPENGL_PLATFORM"] = "egl"
    if level >= 1:
        for module in definition["imports"]:
            result = _process([sys.executable, "-c", "import importlib; importlib.import_module("+repr(module)+"); print('import-ok')"], env=env, timeout=60)
            status = "PASS" if not result["returncode"] else ("BLOCKED" if profile.startswith("isaac") else "FAIL")
            check("import:"+module, status, result, at=1, remedy="install/provision the selected profile, not another backend")
        pip = _process([sys.executable, "-I", "-m", "pip", "check"])
        check("pip-check", "PASS" if not pip["returncode"] else "FAIL", pip, at=1, remedy="resolve dependency constraints in a NEW owned environment")
    if level >= 2:
        if profile in ("core", "native-mujoco"):
            code = """import tempfile, pathlib, h5py
from datafarm.kernel.store import ArtifactStore
with tempfile.TemporaryDirectory(prefix='datafarm-probe-') as d:
 s=ArtifactStore(pathlib.Path(d)/'store'); r=s.put_json('environment-probe',{'value':1}); assert s.load(r)=={'value':1}
 with h5py.File(pathlib.Path(d)/'probe.h5','w') as f: f['t']=[0.0,0.1]
 with h5py.File(pathlib.Path(d)/'probe.h5','r') as f: assert list(f['t'])==[0.0,0.1]
print('artifactstore-and-hdf5-ok')"""
            result = _process([sys.executable,"-c",code],env=env)
            check("core-storage", "PASS" if not result["returncode"] else "FAIL",result,at=2)
        if profile == "native-mujoco":
            code = """import mujoco,numpy as np
m=mujoco.MjModel.from_xml_string('<mujoco><worldbody><geom type="plane" size="1 1 .1"/><body pos="0 0 .1"><freejoint/><geom type="sphere" size=".04"/></body><camera name="probe" pos="0 -1 .5" xyaxes="1 0 0 0 .4 1"/></worldbody></mujoco>')
d=mujoco.MjData(m)
for _ in range(5): mujoco.mj_step(m,d)
r=mujoco.Renderer(m,height=32,width=32)
try:
 r.update_scene(d,camera='probe'); im=r.render(); assert im.shape==(32,32,3) and np.isfinite(im).all() and im.std()>0; print('native-step-egl-rgb-ok',mujoco.__version__,d.time,im.shape)
finally: r.close()"""
            result = _process([sys.executable,"-c",code],env=env,timeout=90)
            check("native-egl", "PASS" if not result["returncode"] else "BLOCKED",result,at=2,remedy="inspect EGL/driver/runtime in this interpreter; no fallback")
            bwrap = shutil.which("bwrap") if runtime_metadata is None else None
            result = _process([bwrap,"--ro-bind","/","/","--dev","/dev","--proc","/proc","--unshare-pid","--unshare-ipc","--unshare-net","--die-with-parent","--cap-drop","ALL","--","/bin/true"],timeout=30) if bwrap else {"returncode":-1,"stderr":"bwrap absent"}
            if runtime_metadata is None:
                check("bwrap-namespaces", "PASS" if not result["returncode"] else "BLOCKED",result,at=2,remedy="enable production namespaces or explicitly select acknowledged PRoot; never implicitly fall back")
            else:
                check("expert-runtime."+runtime_metadata["mode"], "PASS", runtime_metadata, at=2,
                      remedy="metadata/path/hash check only; L3 actual IPC required; not strong isolation")
        elif profile.startswith("isaac"):
            check("isaac-runtime", "BLOCKED", "L2 does not initialize Kit or infer physics/RTX readiness from imports; execute hardware-specific L3 smoke separately",at=2,remedy="run independent Isaac physics and RTX canaries on supported hardware")
    required = [c["status"] for c in checks if c["required"]]
    status = "FAIL" if "FAIL" in required else ("BLOCKED" if "BLOCKED" in required else "PASS")
    result = {"schema":"datafarm.environment-probe/1","profile":profile,"level":level,"status":status,"passed":status=="PASS","checks":checks,
              "scope":"L0 tools/platform; L1 actual imports/dependency checks; L2 bounded storage/EGL/namespaces only, not Production/Agent/Judge acceptance"}
    result["fingerprint"] = sha256_json({"profile":profile,"python":platform.python_version(),"checks":checks})
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    for name in ("install","inventory","probe"):
        p=sub.add_parser(name)
        p.add_argument("--root",type=Path,default=ROOT)
        p.add_argument("--profile",choices=PROFILES,default="core")
        p.add_argument("--output",type=Path)
        if name=="install":
            p.add_argument("--target",type=Path,required=True)
            p.add_argument("--base-python",type=Path)
            p.add_argument("--lock",type=Path)
            p.add_argument("--resume",action="store_true")
            p.add_argument("--wheelhouse",type=Path,help="explicit hash-recorded offline Linux wheel source; never implicit cache fallback")
            p.add_argument("--timeout",type=int,default=1800)
        if name=="probe": p.add_argument("--level",type=int,choices=(0,1,2),default=1)
    args=parser.parse_args(argv)
    if args.output and args.output.exists(): parser.error("output already exists; never overwrite evidence")
    try:
        if args.command=="install":
            result=install(args.root,args.profile,args.target,base_python=args.base_python,lock=args.lock,resume=args.resume,timeout=args.timeout,wheelhouse=args.wheelhouse)
        elif args.command=="inventory": result=inventory(); result["profile"]=args.profile
        else: result=probe_environment(args.root,args.profile,args.level)
    except (EnvironmentError,OSError,ValueError) as exc:
        result={"schema":"datafarm.environment-error/1","status":"FAIL","reason":safe_text(str(exc))}
    if args.output: atomic_write_json(args.output,result)
    print(json.dumps(result,indent=2,ensure_ascii=False))
    return 0 if result.get("status") in (None,"complete","PASS") else 2


if __name__=="__main__":
    raise SystemExit(main())
