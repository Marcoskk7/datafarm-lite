"""Explicit weak-isolation scene expert runtime; no host scene/Judge guest bind."""
from contextlib import contextmanager
import hashlib
import math
import os
from pathlib import Path
import sys
import subprocess
import signal
import json
import time
import tempfile

from datafarm.kernel.io import atomic_write_json, sha256_json
from .proot import _host_path
from .model import setpriv_prefix

KEYS = frozenset({"mode", "acknowledge_weak_isolation", "executable", "python", "stdlib", "run_as"})
MAX_SCENE_EXPERT_TIMEOUT_S = 1800


def validate_runtime(value):
    if not isinstance(value, dict) or set(value) - KEYS or value.get("mode") != "proot":
        raise ValueError("explicit scene PRoot runtime required")
    if value.get("acknowledge_weak_isolation") is not True:
        raise ValueError("scene PRoot requires explicit weak-isolation acknowledgement")
    result = dict(value)
    for key in ("executable", "python", "stdlib"):
        if not isinstance(value.get(key), str) or not value[key]:
            raise ValueError("explicit scene PRoot runtime path required")
    for key in ("executable", "python", "stdlib"):
        p = _host_path(Path(value.get(key, "")), directory=key == "stdlib")
        if key != "stdlib" and (not p.is_file() or not os.access(p, os.X_OK)):
            raise ValueError("scene PRoot runtime executable unavailable")
        result[key] = str(p)
    run_as = value.get("run_as")
    if run_as is not None:
        if (not isinstance(run_as, dict) or set(run_as) != {"uid", "gid"}
                or any(type(run_as[k]) is not int or not 1 <= run_as[k] <= 2147483647 for k in run_as)):
            raise ValueError("scene PRoot needs a real non-root uid/gid")
        result["run_as"] = dict(run_as)
    if sys.platform != "linux":
        raise ValueError("scene PRoot requires Linux or explicit WSL")
    uid, gid = os.getuid(), os.getgid()
    if uid == 0 and run_as is None:
        raise ValueError("root scene host must explicitly select a non-root expert uid/gid")
    if uid != 0 and run_as is not None and (run_as["uid"], run_as["gid"]) != (uid, gid):
        raise ValueError("non-root host cannot switch the expert uid/gid")
    return result


def runtime_record(value):
    value = validate_runtime(value)
    return {"mode": "proot", "security_boundary": False, "readonly_enforced": False,
            "network_isolated": False, "pid_isolated": False,
            "acknowledge_weak_isolation": True, "guest_user": "nonroot",
            "configuration_sha256": sha256_json(value),
            "executable_sha256": hashlib.sha256(Path(value["executable"]).read_bytes()).hexdigest(),
            "python_sha256": hashlib.sha256(Path(value["python"]).read_bytes()).hexdigest(),
            "launcher_source_sha256": {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
                for name in ("scene_proot.py", "proot_exec.py", "proot.py", "model.py", "registry.py", "bwrap.py", "unshare.py", "jobwrapper.py", "__init__.py")}}


def runtime_dependencies(value):
    """Scoped runtime input manifest; reject directory links/special files, include all executable bytecode."""
    import stat
    value=validate_runtime(value);stdlib=Path(value['stdlib']).resolve(strict=True)
    def digest(path):
        flags=os.O_RDONLY | getattr(os,'O_NONBLOCK',0) | getattr(os,'O_NOFOLLOW',0)
        fd=os.open(path,flags)
        with os.fdopen(fd,'rb') as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise ValueError('runtime dependency must be a regular file: '+str(path))
            h=hashlib.sha256()
            for block in iter(lambda:handle.read(1<<20),b''):h.update(block)
        return h.hexdigest()
    def record(path):
        st=path.lstat();target=path.resolve(strict=True)
        if not target.is_file():raise ValueError('runtime dependency must be a regular file: '+str(path))
        return {'type':'symlink' if stat.S_ISLNK(st.st_mode) else 'file',
                'link_target':os.readlink(path) if stat.S_ISLNK(st.st_mode) else None,
                'resolved_target':str(target),'sha256':digest(target)}
    files={}
    for directory,dirs,names in os.walk(stdlib,followlinks=False):
        base=Path(directory)
        for name in dirs:
            if (base/name).is_symlink():raise ValueError('runtime stdlib directory symlinks unsupported: '+str(base/name))
        for name in names:
            path=base/name
            files[str(path.relative_to(stdlib))]=record(path)
    libraries={}
    for directory in {stdlib.parent,Path(value['python']).parent.parent/'lib'}:
        if directory.is_dir():
            for path in sorted(directory.glob('libpython*.so*')):libraries[str(path)]=record(path)
    return {'schema':'datafarm.reproduction-runtime-dependencies/1','stdlib':str(stdlib),
            'stdlib_files':files,'libpython':libraries,'sha256':sha256_json({'stdlib_files':files,'libpython':libraries})}


def dependency_identity(record):
    """Portable Episode digest; full filesystem manifest stays in deployment evidence."""
    return {'schema':record['schema'],'sha256':record['sha256'],
            'stdlib_file_count':len(record['stdlib_files']),'library_count':len(record['libpython'])}


@contextmanager
def expert_command(runtime, expert_source, worker, *, timeout_s, class_name=None):
    value = validate_runtime(runtime)
    initial_runtime = runtime_record(runtime)
    if (type(timeout_s) not in (int, float) or not math.isfinite(timeout_s)
            or not 0 < timeout_s <= MAX_SCENE_EXPERT_TIMEOUT_S):
        raise ValueError(f"PRoot expert wall budget must be in (0, {MAX_SCENE_EXPERT_TIMEOUT_S}]")
    if not isinstance(expert_source, bytes) or len(expert_source) > 64000:
        raise ValueError("bounded snapshotted expert source required")
    worker = Path(worker).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="datafarm-scene-proot-") as temporary:
        root = Path(temporary)
        guest = root / "rootfs"
        for folder in (guest / "work", guest / "tmp", guest / "home/agent"):
            folder.mkdir(parents=True)
        files = {guest / "work/expert.py": expert_source,
                 guest / "work/worker.py": worker.read_bytes(),
                 root / "proot_exec.py": Path(__file__).with_name("proot_exec.py").read_bytes()}
        for p, source in files.items():
            p.write_bytes(source)
            p.chmod(0o444)
        system = [Path(p) for p in ("/usr", "/bin", "/lib", "/lib64") if Path(p).exists()]
        binds = [(str(p.resolve()), str(p)) for p in system]
        runtime_files = [Path(value["python"]), Path(value["stdlib"])]
        # Standalone Python deployments may link a sibling libpython outside /usr.
        # Bind exact shared-library files, not the deployment/home/store directory.
        for directory in {Path(value["stdlib"]).parent, Path(value["python"]).parent.parent / "lib"}:
            if directory.is_dir():
                runtime_files.extend(sorted(directory.glob("libpython*.so*")))
        for p in dict.fromkeys(p.resolve(strict=True) for p in runtime_files):
            if not any(p == s.resolve() or p.is_relative_to(s.resolve()) for s in system):
                binds.append((str(p), str(p)))
        command = [value["python"], "-I", "-S", "-B", "/work/worker.py", "/work/expert.py"]
        if class_name is not None:
            command.append(class_name)
        config = root / "launch.json"
        atomic_write_json(config, {"executable": value["executable"], "rootfs": str(guest),
            "binds": binds, "command": command, "timeout_s": timeout_s})
        run_as = value.get("run_as")
        if os.getuid() == 0:
            for folder, dirs, names in os.walk(root):
                os.chown(folder, run_as["uid"], run_as["gid"])
                for name in names:
                    os.chown(Path(folder) / name, run_as["uid"], run_as["gid"])
        prefix = setpriv_prefix((run_as["uid"], run_as["gid"])) if os.getuid() == 0 else []
        # The package-dependent shared runner is only imported on trusted host,
        # under the actual expert OS identity. Never copy proot.py as a standalone module.
        helper = Path(__file__).with_name("proot_exec.py").resolve()
        preparation = prefix + [value["python"], "-I", "-S", "-B", str(helper), "--prepare", str(config), str(Path(__file__).resolve().parents[3])]
        started = time.monotonic()
        proc = subprocess.Popen(preparation, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env={"PATH":"/usr/bin:/bin", "LANG":"C.UTF-8"}, start_new_session=True)
        try:
            try:
                data, _ = proc.communicate(timeout=min(10.,timeout_s))
            except subprocess.TimeoutExpired:
                raise TimeoutError("SCENE_PROOT_PREFLIGHT_TIMEOUT") from None
            if proc.returncode != 0 or len(data) > 65536:
                raise RuntimeError("SCENE_PROOT_PREFLIGHT_UNAVAILABLE")
        finally:
            try:
                os.killpg(proc.pid,signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait(timeout=5)
            proc.stdout.close()
        plan = json.loads(data)
        if runtime_record(runtime) != initial_runtime or time.monotonic()-started >= timeout_s:
            raise RuntimeError("SCENE_PROOT_RUNTIME_CHANGED_OR_BUDGET_EXHAUSTED")
        launch = root / "validated-launch.json"
        atomic_write_json(launch, plan)
        launch.chmod(0o444)
        if os.getuid() == 0:
            os.chown(launch, run_as["uid"], run_as["gid"])
        files[launch] = launch.read_bytes()
        argv = prefix + [value["python"], "-I", "-S", "-B", str(root / "proot_exec.py"), str(launch)]
        try:
            yield argv
        finally:
            # Snapshot mutation is detected, not prevented by writable PRoot binds.
            if runtime_record(runtime) != initial_runtime or any(not p.is_file() or p.read_bytes() != source for p, source in files.items()):
                raise RuntimeError("SCENE_PROOT_SNAPSHOT_CHANGED")
