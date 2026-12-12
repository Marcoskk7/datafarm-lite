#!/usr/bin/env python3
"""Read-only Iteration04 inventory/isolation audit; never install or launch Isaac.

Python 3.10+; inventory uses the standard library only. Version verification uses
a lazy PEP440 parser (packaging, or pip vendored fallback). Each child has a finite timeout, an argv
list (never a shell), isolated Python startup, and credential-redacted evidence.
An isolation PASS is not an Isaac startup, RTX, episode, or dataset PASS.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import posixpath
import stat
import tarfile
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

SCHEMA = "datafarm.isaac-environment-audit/1"
# Exact source tag metadata, NOT guesses from the preinstalled image.
LAB_RELEASE = "3.0.0"
LAB_COMMIT = "e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4"
# Trusted task provenance: user supplied exact official codeload digest; locally
# rehashed 2026-12-10. Neither an arbitrary receipt nor a ready bool can replace it.
LAB_ARCHIVE_SHA256 = "3c85f8a2914bd0e8ef75cd7c4a739e5f6546a055f6c8b9e12e19bd4c9811a508"
LAB_ARCHIVE_BYTES = 28822389
LAB_ARCHIVE_URL = "https://codeload.github.com/isaac-sim/IsaacLab/tar.gz/" + LAB_COMMIT
MAX_SOURCE_BYTES = 1024 * 1024 * 1024
MAX_SOURCE_ENTRIES = 20000
SELECTED_ENV = ("PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE", "LD_LIBRARY_PATH", "LD_PRELOAD",
                "CUDA_HOME", "CUDA_PATH", "CONDA_PREFIX", "CONDA_DEFAULT_ENV",
                "VIRTUAL_ENV", "PYTHONNOUSERSITE", "PIP_USER", "PIP_TARGET", "PIP_PREFIX")
MAX_OUTPUT = 2 * 1024 * 1024

# Executed only by an explicit CLI call, never at module import. -I prevents
# ambient user/PYTHONPATH execution; the parent separately audits/rejects them.
PYTHON_PROBE = r'''
import ctypes, hashlib, importlib.metadata as md, json, os, platform, shutil, site, sys
from pathlib import Path
probe_torch = sys.argv[1] == "torch"
r = {"executable": sys.executable, "version": platform.python_version(),
     "prefix": sys.prefix, "base_prefix": sys.base_prefix,
     "isolated": sys.flags.isolated, "ignore_environment": sys.flags.ignore_environment,
     "enable_user_site": site.ENABLE_USER_SITE, "user_site": site.getusersitepackages(),
     "site_packages": site.getsitepackages(), "sys_path": sys.path,
     "os": platform.system(), "kernel": platform.release(), "machine": platform.machine(),
     "cpu": platform.processor(), "cpu_count": os.cpu_count(), "libc": platform.libc_ver(),
     "disks": [], "distributions": [], "pth_files": [], "customization_modules": {}}
try:
    if sys.platform == "win32":
        class MEMORY(ctypes.Structure):
            _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in
                        ("total", "available", "page_total", "page_available", "virtual_total", "virtual_available", "extended")]
        m = MEMORY(); m.length = ctypes.sizeof(m)
        if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)): raise OSError("memory query failed")
        r["ram_bytes"] = m.total
        roots = [f"{c}:\\" for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if Path(f"{c}:\\").exists()]
    else:
        r["ram_bytes"] = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
        roots = ["/"]
    for root in roots + sys.argv[2:]:
        try:
            d = shutil.disk_usage(root); r["disks"].append({"path": root, "total": d.total, "used": d.used, "free": d.free})
        except OSError as e: r["disks"].append({"path": root, "error": type(e).__name__})
except Exception as e: r["hardware_error"] = str(e)
for d in md.distributions():
    r["distributions"].append({"name": d.metadata.get("Name", ""), "version": d.version,
                               "location": str(d.locate_file("")), "requires_dist": d.requires or []})
r["distributions"].sort(key=lambda d: (d["name"].lower(), d["location"]))
for s in r["site_packages"]:
    for p in sorted(Path(s).glob("*.pth")):
        try: r["pth_files"].append({"path": str(p), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()})
        except OSError as e: r["pth_files"].append({"path": str(p), "error": type(e).__name__})
for name in ("sitecustomize", "usercustomize"):
    m = sys.modules.get(name)
    if m is not None: r["customization_modules"][name] = getattr(m, "__file__", None)
# Inspect already-loaded PEP660 modules/hooks; never import a module merely
# because an untrusted sys.path string resembles an editable placeholder.
r["editable_finders"] = []
for name, module in sorted(list(sys.modules.items())):
    placeholder = getattr(module, "PATH_PLACEHOLDER", None)
    if not isinstance(placeholder, str) or placeholder not in sys.path: continue
    entry = {"module": name, "placeholder": placeholder, "file": getattr(module, "__file__", None),
             "spec_origin": getattr(getattr(module, "__spec__", None), "origin", None),
             "mapping": getattr(module, "MAPPING", None), "namespaces": getattr(module, "NAMESPACES", None),
             "hooks": [], "pth": []}
    try:
        path = Path(entry["file"]); entry["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        cls = getattr(module, "_EditableNamespaceFinder", None)
        fn = getattr(cls, "_path_hook", None)
        for hook in sys.path_hooks:
            if hook == fn and getattr(hook, "__self__", None) is cls:
                entry["hooks"].append({"module": getattr(hook, "__module__", None),
                    "qualname": getattr(hook, "__qualname__", None),
                    "code_filename": getattr(getattr(hook, "__func__", None), "__code__", None).co_filename})
        for directory in site.getsitepackages():
            for path in Path(directory).glob("*.pth"):
                text = path.read_text(encoding="utf-8")
                if name in text:
                    entry["pth"].append({"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    except Exception as exc: entry["error"] = type(exc).__name__ + ": " + str(exc)
    r["editable_finders"].append(entry)

r["torch"] = {"status": "NOT EXECUTED", "reason": "requires explicit --probe-torch"}
if probe_torch:
    try:
        import torch
        t = {"status": "PASS", "file": torch.__file__, "version": str(torch.__version__),
             "compiled_cuda": torch.version.cuda, "cuda_available": torch.cuda.is_available(),
             "arch_list": torch.cuda.get_arch_list(), "device_count": torch.cuda.device_count(), "devices": []}
        for i in range(t["device_count"]):
            p = torch.cuda.get_device_properties(i)
            x = torch.arange(8, dtype=torch.float32, device=f"cuda:{i}")
            total = (x * x).sum().item(); torch.cuda.synchronize(i)
            t["devices"].append({"index": i, "name": p.name, "total_memory": p.total_memory,
                                  "capability": list(torch.cuda.get_device_capability(i)),
                                  "tensor_device": str(x.device), "measured_sum_of_squares": total,
                                  "kernel_status": "PASS" if total == 140.0 else "FAIL"})
        t["loaded_cuda_libraries"] = []
        if Path("/proc/self/maps").is_file():
            for line in Path("/proc/self/maps").read_text().splitlines():
                path = line.split()[-1]
                if path.startswith("/") and any(n in Path(path).name for n in
                     ("libcuda", "libcudart", "libcublas", "libcudnn", "libnvrtc", "libgomp", "libstdc++")):
                    if path not in t["loaded_cuda_libraries"]: t["loaded_cuda_libraries"].append(path)
            for path in t["loaded_cuda_libraries"]:
                if "libcudart.so" in Path(path).name:
                    v = ctypes.c_int(); lib = ctypes.CDLL(path)
                    f = lib.cudaRuntimeGetVersion; f.argtypes = [ctypes.POINTER(ctypes.c_int)]; f.restype = ctypes.c_int
                    t["cuda_runtime_api"] = {"library": path, "return_code": f(ctypes.byref(v)), "version_integer": v.value}
                    break
        r["torch"] = t
    except Exception as e: r["torch"] = {"status": "FAIL", "error_type": type(e).__name__, "error": str(e)}
print(json.dumps(r, sort_keys=True))
'''


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def redact(text):
    """Keep useful paths/versions but remove URL credentials and secret values."""
    text = re.sub(r"(?i)(https?://)[^\s/@]+:[^\s/@]+@", r"\1[REDACTED]@", text)
    text = re.sub(r"(?i)([?&](?:token|key|api_key|access_token|signature|password|credential|x-amz-[\w-]+)=)[^\s&#]+",
                  r"\1[REDACTED]", text)
    text = re.sub(r"(?i)((?:password|passwd|api[_-]?key|access[_-]?token|secret|authorization)\s*[:=]\s*)[^\s,;]+",
                  r"\1[REDACTED]", text)
    # Common bearer/key token forms from exception text; never print full env.
    return re.sub(r"(?i)\b(?:sk-[A-Za-z0-9_-]{12,}|Bearer\s+[A-Za-z0-9._~+/=-]+)", "[REDACTED]", text)


def safe_environment(environ, output):
    """Process-local changes only; preserve native CUDA/driver library paths."""
    env = dict(environ)
    for key in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE", "PIP_USER", "PIP_TARGET", "PIP_PREFIX"):
        env.pop(key, None)
    env.update(PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8",
               PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_INPUT="1", PIP_NO_CACHE_DIR="1",
               PIP_CONFIG_FILE=os.devnull, CUDA_CACHE_PATH=str(output / "cuda-cache"))
    return env


class Recorder:
    """No caller shell/remote execution interface; store bounded raw evidence."""
    def __init__(self, output, timeout=30.0, env=None):
        if not math.isfinite(timeout) or timeout <= 0 or timeout > 300:
            raise ValueError("timeout must be finite, >0 and <=300 seconds")
        self.output = Path(output)
        self.timeout = timeout
        self.env = safe_environment(os.environ if env is None else env, self.output)
        self.commands = []

    def run(self, label, argv, timeout=None):
        if not re.fullmatch(r"[a-z0-9-]+", label):
            raise ValueError("invalid evidence label")
        if any(c["label"] == label for c in self.commands):
            raise ValueError("duplicate evidence label")
        if not argv or not all(isinstance(a, str) and "\x00" not in a for a in argv):
            raise ValueError("argv must be a nonempty string list")
        limit = self.timeout if timeout is None else timeout
        if not math.isfinite(limit) or limit <= 0 or limit > 300:
            raise ValueError("timeout must be finite, >0 and <=300 seconds")
        started = time.monotonic()
        rec = {"label": label, "argv": [redact(a) for a in argv], "started_at_utc": utc_now(),
               "timeout_seconds": limit, "shell": False, "returncode": None,
               "status": "NOT EXECUTED", "redaction_policy": "credential-redacted-at-capture/1"}
        # Files avoid unbounded PIPE memory. Only the sanitized bounded bytes persist.
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            try:
                proc = subprocess.Popen(argv, stdout=out, stderr=err, stdin=subprocess.DEVNULL,
                                        env=self.env, shell=False, start_new_session=os.name == "posix")
                try:
                    rec["returncode"] = proc.wait(timeout=limit)
                    rec["status"] = "OK" if proc.returncode == 0 else "FAILED"
                except subprocess.TimeoutExpired:
                    if os.name == "posix":
                        try: os.killpg(proc.pid, signal.SIGKILL)
                        except ProcessLookupError: pass
                    else:
                        proc.kill()
                    proc.wait(timeout=5)
                    rec["returncode"] = proc.returncode
                    rec["status"] = "TIMEOUT"
            except (OSError, ValueError) as e:
                rec["status"] = "UNAVAILABLE"
                rec["error"] = redact(str(e))
            for name, handle in (("stdout", out), ("stderr", err)):
                size = handle.tell(); handle.seek(0)
                raw = handle.read(MAX_OUTPUT)
                text = redact(raw.decode("utf-8", errors="replace"))
                path = self.output / "commands" / f"{label}.{name}.txt"
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("x", encoding="utf-8", newline="\n") as f: f.write(text)
                rec[name] = {"path": str(path), "sha256": digest(path.read_bytes()),
                             "captured_bytes": path.stat().st_size, "source_byte_count": size,
                             "truncated": size > MAX_OUTPUT}
        rec["duration_seconds"] = round(time.monotonic() - started, 4)
        self.commands.append(rec)
        write_json(self.output / "commands" / f"{label}.receipt.json", rec)
        return rec

    def python(self, label, executable, probe_torch=False, disk_paths=()):
        command = self.run(label, [str(executable), "-I", "-B", "-c", PYTHON_PROBE,
                                   "torch" if probe_torch else "inventory", *map(str, disk_paths)])
        data = None
        if command["status"] == "OK" and not command["stdout"]["truncated"]:
            try:
                candidate = json.loads(Path(command["stdout"]["path"]).read_text(encoding="utf-8"))
                if valid_probe(candidate): data = candidate
            except (ValueError, OSError): pass
        return {"command_label": label, "status": "OK" if data is not None else command["status"]
                if command["status"] != "OK" else "INVALID_OUTPUT", "data": data,
                "probe_source_sha256": digest(PYTHON_PROBE.encode())}


def valid_probe(data):
    """Reject truncated/malformed child JSON rather than accidentally certify it."""
    if not isinstance(data, dict): return False
    strings = ("prefix", "base_prefix", "executable", "version")
    arrays = ("sys_path", "distributions", "site_packages", "pth_files")
    if not all(isinstance(data.get(k), str) and data[k] for k in strings): return False
    if not all(isinstance(data.get(k), list) for k in arrays): return False
    if not all(isinstance(p, str) for p in data["sys_path"]): return False
    if not all(isinstance(d, dict) and all(isinstance(d.get(k), str) for k in ("name", "version", "location"))
               for d in data["distributions"]): return False
    if not isinstance(data.get("customization_modules"), dict): return False
    if data.get("enable_user_site") not in (True, False, None): return False
    t = data.get("torch")
    if not isinstance(t, dict) or t.get("status") not in ("PASS", "FAIL", "NOT EXECUTED"): return False
    if t["status"] == "PASS":
        if not isinstance(t.get("devices"), list): return False
        if not all(isinstance(d, dict) and isinstance(d.get("tensor_device"), str)
                   and d.get("kernel_status") in ("PASS", "FAIL") for d in t["devices"]): return False
    return True


def within(path, root):
    try: return Path(path).resolve().is_relative_to(Path(root).resolve())
    except (OSError, ValueError, TypeError): return False


def check_venv(root):
    path = Path(root) / "pyvenv.cfg"
    if not path.is_file():
        return {"status": "FAIL", "reason": "pyvenv.cfg absent; a Conda prefix alone is not independent venv evidence"}
    text = path.read_text(encoding="utf-8")
    fields = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1); fields[k.strip().lower()] = v.strip()
    return {"status": "PASS" if fields.get("include-system-site-packages", "").lower() == "false" else "FAIL",
            "path": str(path), "sha256": digest(path.read_bytes()),
            "include_system_site_packages": fields.get("include-system-site-packages"),
            "home": fields.get("home"), "reason": "include-system-site-packages must be explicitly false"}


def editable_hook_evidence(placeholder, data, root, source_roots):
    """Validate actual venv finder + .pth + hook code/mapping, not a string prefix.

    Source and pth are read/hashes checked locally on the audit host. AST literal
    inspection never imports or executes a finder. Old reports without evidence
    fail closed; .pth execution itself is not made into a security sandbox.
    """
    result = {"placeholder": placeholder, "status": "FAIL"}
    try:
        matches = [f for f in data.get("editable_finders", []) if isinstance(f, dict)
                   and f.get("placeholder") == placeholder]
        if len(matches) != 1: raise ValueError("exactly one already-loaded finder evidence required")
        finder = matches[0]
        module = finder.get("module")
        if not isinstance(module, str) or not re.fullmatch(r"__editable___[A-Za-z0-9_]+_finder", module):
            raise ValueError("not a generated editable finder module")
        path = Path(finder["file"])
        if not path.is_file() or not within(path, root) or path.name != module + ".py":
            raise ValueError("finder must be a real independent-venv module")
        if Path(finder["spec_origin"]).resolve() != path.resolve(): raise ValueError("finder spec origin mismatch")
        raw = path.read_bytes()
        if len(raw) > 1048576 or digest(raw) != finder.get("sha256"): raise ValueError("finder source hash mismatch")
        tree = ast.parse(raw.decode("utf-8")); constants = {}
        def literal(node):
            if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add): return literal(node.left) + literal(node.right)
            return ast.literal_eval(node)
        for node in tree.body:
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                key = node.target.id; value = node.value
            elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                key = node.targets[0].id; value = node.value
            else: continue
            if key in ("MAPPING", "NAMESPACES", "PATH_PLACEHOLDER"):
                if key in constants: raise ValueError("duplicate finder mapping definition")
                constants[key] = literal(value)
        mapping = constants.get("MAPPING"); namespaces = constants.get("NAMESPACES")
        if constants.get("PATH_PLACEHOLDER") != placeholder or mapping != finder.get("mapping") or namespaces != finder.get("namespaces"):
            raise ValueError("loaded placeholder/mappings differ from source literals")
        if not isinstance(mapping, dict) or not mapping or not isinstance(namespaces, dict) or not namespaces:
            raise ValueError("nonempty generated mapping and namespace mapping required")
        paths = []
        for key, value in mapping.items():
            if not isinstance(key, str) or not key or not isinstance(value, str): raise ValueError("invalid package mapping")
            paths.append(value)
        for key, values in namespaces.items():
            if not isinstance(key, str) or not key or not isinstance(values, list) or not all(isinstance(x, str) for x in values):
                raise ValueError("invalid namespace mapping")
            paths.extend(values)
            if not any(key == name or key.startswith(name + ".") for name in mapping):
                raise ValueError("namespace outside mapped package")
        for value in paths:
            if not Path(value).is_absolute() or not Path(value).is_dir() or not any(within(value, p) for p in source_roots):
                raise ValueError("finder maps outside explicit existing source roots")
        # Verify the actual installed bound namespace hook and its precise
        # generated selection logic; a custom redirecting hook is not accepted.
        hooks = finder.get("hooks")
        if not isinstance(hooks, list) or len(hooks) != 1: raise ValueError("one actual registered namespace hook required")
        hook = hooks[0]
        if hook.get("module") != module or hook.get("qualname") != "_EditableNamespaceFinder._path_hook" or Path(hook["code_filename"]).resolve() != path.resolve():
            raise ValueError("registered hook does not originate in venv finder")
        classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "_EditableNamespaceFinder"]
        if len(classes) != 1: raise ValueError("generated namespace finder class missing")
        methods = [n for n in classes[0].body if isinstance(n, ast.FunctionDef) and n.name == "_path_hook"]
        expected = ast.parse("def f(cls, path):\n    if path == PATH_PLACEHOLDER:\n        return cls\n    raise ImportError\n").body[0]
        if len(methods) != 1 or [ast.dump(n, include_attributes=False) for n in methods[0].body] != [ast.dump(n, include_attributes=False) for n in expected.body]:
            raise ValueError("namespace hook selection logic differs from generated hook")
        pth_matches = []
        for record in finder.get("pth", []):
            pth = Path(record["path"])
            if not pth.is_file() or not within(pth, root) or pth.suffix != ".pth": continue
            content = pth.read_bytes()
            if len(content) > 65536 or digest(content) != record.get("sha256"): continue
            lines = [line.strip() for line in content.decode("utf-8").splitlines() if line.strip() and not line.lstrip().startswith("#")]
            if lines == [f"import {module}; {module}.install()"]: pth_matches.append(record)
        if len(pth_matches) != 1: raise ValueError("one exact hash-bound .pth activation required")
        result.update(status="PASS", module=module, source={"path": str(path), "sha256": digest(raw)},
                      pth=pth_matches[0], mapping=mapping, namespaces=namespaces, hook=hook,
                      source_roots=[str(Path(p).resolve()) for p in source_roots])
    except (KeyError, TypeError, ValueError, OSError, SyntaxError) as exc:
        result["reason"] = redact(str(exc))
    return result


def isolation_checks(data, root, ambient, source_roots=()):
    """Fail closed: no repairing an ambient leak and silently reporting success."""
    checks = []
    def add(name, ok, detail):
        checks.append({"check": name, "status": "PASS" if ok else "FAIL", "detail": detail})
    add("venv_prefix", Path(data["prefix"]).resolve() == Path(root).resolve()
        and Path(data["prefix"]).resolve() != Path(data["base_prefix"]).resolve(), data["prefix"])
    # Venv Python commonly symlinks to base Python; use the lexical launch path.
    add("venv_executable", Path(os.path.abspath(data["executable"])).is_relative_to(Path(os.path.abspath(root))),
        data["executable"])
    add("isolated_child_startup", data.get("isolated") == 1 and data.get("ignore_environment") == 1,
        {"isolated": data.get("isolated"), "ignore_environment": data.get("ignore_environment")})
    add("user_site_disabled", data["enable_user_site"] is False, data["enable_user_site"])
    bad_env = {k: redact(ambient[k]) for k in ("PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE", "PIP_USER", "PIP_TARGET", "PIP_PREFIX")
               if ambient.get(k) and not (k == "PIP_USER" and ambient[k].lower() in ("0", "false", "no"))}
    add("ambient_python_paths_clear", not bad_env, bad_env)
    bad_prefixes = {k: redact(ambient[k]) for k in ("VIRTUAL_ENV", "CONDA_PREFIX")
                    if ambient.get(k) and Path(ambient[k]).resolve() != Path(root).resolve()}
    add("ambient_active_prefix", not bad_prefixes, bad_prefixes)
    # Standard-library roots are allowed, NEVER base site/dist-packages. Editable
    # source roots are explicit and cannot authorize an external torch origin.
    base = Path(data["base_prefix"]).resolve()
    bad_paths = []
    editable = []
    for p in data["sys_path"]:
        if not p: bad_paths.append(p); continue
        if p in {f.get("placeholder") for f in data.get("editable_finders", []) if isinstance(f, dict)} or p.startswith("__editable__"):
            proof = editable_hook_evidence(p, data, root, source_roots)
            editable.append(proof)
            if proof["status"] != "PASS": bad_paths.append(p)
            continue
        if within(p, root): continue
        parts = [x.lower() for x in Path(p).parts]
        if "site-packages" in parts or "dist-packages" in parts:
            bad_paths.append(p); continue
        if any(within(p, s) for s in source_roots): continue
        if within(p, base):
            relative = Path(p).resolve().relative_to(base)
            # Only actual Python standard-library layouts, not arbitrary base paths.
            if relative.parts and relative.parts[0].lower() in ("lib", "lib64", "dlls"):
                if (relative.parts[0].lower() == "dlls" or len(relative.parts) == 1
                    or re.fullmatch(r"python\d+(?:\.\d+)?(?:\.zip)?", relative.parts[1].lower())): continue
            if len(relative.parts) == 1 and re.fullmatch(r"python\d+\.zip", relative.parts[0].lower()): continue
        # Debian/Ubuntu stdlib may live at /usr/lib even for /usr/local Python.
        if re.fullmatch(r"/usr/lib/python\d+(?:\.\d+)?\.zip", p): continue
        bad_paths.append(p)
    add("effective_sys_path", not bad_paths, bad_paths)
    if editable:
        add("editable_finder_source_binding", all(f["status"] == "PASS" for f in editable), editable)
    leaked = [d for d in data["distributions"] if not within(d["location"], root)
              and not any(within(d["location"], s) for s in source_roots)]
    add("distribution_locations", not leaked, leaked)
    custom = {k: v for k, v in data["customization_modules"].items()
              if v is None or not within(v, root)}
    add("customization_origins", not custom, custom)
    torch = data["torch"]
    if torch["status"] == "NOT EXECUTED":
        checks.append({"check": "torch_origin_and_actual_cuda", "status": "NOT EXECUTED", "detail": torch})
    else:
        add("torch_runtime_version", torch.get("version", "").split("+")[0] == "2.11.0", torch.get("version"))
        add("torch_origin", torch.get("status") == "PASS" and within(torch.get("file"), root), torch.get("file"))
        add("actual_cuda_kernel", torch.get("status") == "PASS" and torch.get("cuda_available") is True
            and torch.get("compiled_cuda") == "13.0" and bool(torch.get("devices"))
            and all(d["kernel_status"] == "PASS" and d["tensor_device"].startswith("cuda:") for d in torch["devices"]), torch)
    return checks


def exact_version_checks(data):
    versions = {}
    for d in data["distributions"]:
        key = re.sub(r"[-_.]+", "-", d["name"]).lower()
        versions.setdefault(key, []).append(d["version"])
    checks = [{"check": "python_3_12", "status": "PASS" if data["version"].split(".")[:2] == ["3", "12"] else "FAIL",
               "actual": data["version"], "required": ">=3.12,<3.13"}]
    try:
        from packaging.version import InvalidVersion, Version
    except ImportError:
        try:
            from pip._vendor.packaging.version import InvalidVersion, Version
        except ImportError:
            InvalidVersion = Version = None
    for name, expected in (("torch", "2.11.0"), ("torchvision", "0.26.0"), ("newton", "1.6.1"),
                           ("warp-lang", "1.17.0"), ("isaacsim", "6.2.0.0"), ("isaacsim-app", "6.2.0.0"),
                           ("isaacsim-kernel", "6.2.0.0")):
        actual = versions.get(name, [])
        ok = False
        if Version is not None and len(actual) == 1:
            try:
                # Validate the entire version before accepting a local build suffix.
                # Keep the exact public spelling; do not silently normalize pins.
                parsed = Version(actual[0])
                ok = parsed.public == expected and actual[0].split("+")[0] == expected
            except (InvalidVersion, TypeError):
                pass
        checks.append({"check": f"version_{name}", "status": "PASS" if ok else "FAIL",
                       "actual": actual, "required": expected})
    # The official workspace floors and raw pip check remain independent.
    for name, floor in (("fsspec", "2026.6.0"), ("urllib3", "2.8.0")):
        actual = versions.get(name, [])
        ok = False
        reason = "requires one installed distribution and a PEP440 version parser"
        if Version is not None and len(actual) == 1:
            try:
                ok = Version(actual[0]) >= Version(floor)
                reason = "fixed Lab workspace minimum; not a substitute for pip check"
            except (InvalidVersion, TypeError):
                reason = "invalid installed version"
        checks.append({"check": f"version_{name}_floor", "status": "PASS" if ok else "FAIL",
                       "actual": actual, "required": f">={floor}", "detail": reason})
    return checks


def bounded_file_hash(path, deadline, maximum=MAX_SOURCE_BYTES):
    """Streaming read with a size/deadline bound; do not follow a file symlink."""
    path = Path(path)
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_size > maximum:
        raise ValueError(f"not a bounded regular file: {path}")
    h = hashlib.sha256(); size = 0
    with path.open("rb") as f:
        opened = os.fstat(f.fileno())
        if (opened.st_dev, opened.st_ino) != (before.st_dev, before.st_ino):
            raise ValueError("source changed while opening")
        while True:
            if time.monotonic() > deadline: raise ValueError("archive/source verification timeout")
            chunk = f.read(1024 * 1024)
            if not chunk: break
            size += len(chunk)
            if size > maximum: raise ValueError("source exceeds byte bound")
            h.update(chunk)
        after = os.fstat(f.fileno())
    current = path.lstat()
    # Windows lstat reports creation time as ctime while fstat may report
    # change time. Compare portable identity/size/mtime; POSIX also ctime.
    signature = lambda x: (x.st_dev, x.st_ino, x.st_size, x.st_mtime_ns) + ((x.st_ctime_ns,) if os.name == "posix" else ())
    if signature(before) != signature(after) or signature(before) != signature(current) or size != before.st_size:
        raise ValueError("source changed during verification")
    return h.hexdigest(), size


def relative_source_name(value):
    """Canonical relative POSIX archive path; reject drive/path aliases."""
    if not isinstance(value, str) or not value or "\\" in value or ":" in value or "\x00" in value:
        raise ValueError("unsafe source member path")
    parts = value.split("/")
    if any(p in ("", ".", "..") for p in parts): raise ValueError("unsafe source member path")
    return value


def safe_link_target(name, target):
    if not isinstance(target, str) or not target or target.startswith("/") or any(c in target for c in ("\\", ":", "\x00")):
        raise ValueError("unsafe source symbolic link")
    resolved = posixpath.normpath(posixpath.join(posixpath.dirname(name), target))
    if resolved == ".." or resolved.startswith("../"):
        raise ValueError("source symbolic link escapes root")
    return target


def archive_source_pin(source, archive, receipt, *, generated_roots=(), timeout=60):
    """Rehash trusted official archive and bind the complete extracted source tree.

    Does not extract, download, install or trust receipt status flags. A single
    missing/modified/extra source entry fails; explicit generated roots cannot
    overlap any official entry. Runtime data stays outside source provenance.
    """
    pin = {"check": "lab_source_pin", "status": "FAIL", "method": "official-codeload-full-tree/1",
           "actual_commit": None, "actual_release": None,
           "required_commit": LAB_COMMIT, "required_release": LAB_RELEASE,
           "required_archive_sha256": LAB_ARCHIVE_SHA256, "required_url": LAB_ARCHIVE_URL}
    evidence = {"schema": "datafarm.isaac-archive-source-binding/1", "created_at_utc": utc_now(),
                "status": "FAIL", "source": str(Path(source).absolute()),
                "archive": str(Path(archive).absolute()), "entries": [], "generated_roots": [],
                "trust_basis": "official exact-commit URL + task-authorized digest independently rehashed; no booleans"}
    try:
        if not math.isfinite(timeout) or not 0 < timeout <= 300: raise ValueError("invalid source verification timeout")
        deadline = time.monotonic() + timeout
        receipt_hash, receipt_size = bounded_file_hash(receipt, deadline, 1024 * 1024)
        raw = json.loads(Path(receipt).read_text(encoding="utf-8-sig"))
        if not isinstance(raw, dict) or raw.get("url") != LAB_ARCHIVE_URL:
            raise ValueError("download receipt must name the exact official HTTPS commit URL")
        if raw.get("sha256") != LAB_ARCHIVE_SHA256 or type(raw.get("bytes")) is not int or raw["bytes"] != LAB_ARCHIVE_BYTES:
            raise ValueError("download receipt differs from trusted archive digest/size")
        started = datetime.fromisoformat(raw.get("started_at", "")); finished = datetime.fromisoformat(raw.get("finished_at", ""))
        if started.tzinfo is None or finished.tzinfo is None or finished < started:
            raise ValueError("download receipt needs ordered timezone-aware acquisition times")
        archive_hash, archive_size = bounded_file_hash(archive, deadline)
        if archive_hash != LAB_ARCHIVE_SHA256 or archive_size != LAB_ARCHIVE_BYTES:
            raise ValueError("archive bytes differ from trusted official download")
        evidence.update(archive_sha256=archive_hash, archive_bytes=archive_size,
                        receipt={"path": str(Path(receipt).absolute()), "sha256": receipt_hash, "bytes": receipt_size},
                        url=raw["url"], download_started_at=raw["started_at"], download_finished_at=raw["finished_at"])
        root_name = "IsaacLab-" + LAB_COMMIT
        expected = {}; total = 0
        with tarfile.open(archive, "r:gz") as tar:
            for member in tar:
                if time.monotonic() > deadline: raise ValueError("archive/source verification timeout")
                value = member.name.rstrip("/") if member.isdir() else member.name
                relative_source_name(value)
                if value == root_name:
                    if not member.isdir(): raise ValueError("archive root is not a directory")
                    continue
                if not value.startswith(root_name + "/"): raise ValueError("archive root differs from exact commit")
                name = relative_source_name(value[len(root_name) + 1:])
                if name in expected or len(expected) >= MAX_SOURCE_ENTRIES: raise ValueError("duplicate/too many archive members")
                row = {"path": name}
                if member.isdir(): row["type"] = "directory"
                elif member.issym():
                    row.update(type="symlink", target=safe_link_target(name, member.linkname))
                elif member.isfile():
                    total += member.size
                    if member.size < 0 or total > MAX_SOURCE_BYTES: raise ValueError("archive expanded byte bound exceeded")
                    h = hashlib.sha256(); count = 0
                    f = tar.extractfile(member)
                    if f is None: raise ValueError("archive file unreadable")
                    with f:
                        while True:
                            if time.monotonic() > deadline: raise ValueError("archive/source verification timeout")
                            chunk = f.read(1024 * 1024)
                            if not chunk: break
                            count += len(chunk); h.update(chunk)
                    if count != member.size: raise ValueError("archive member size mismatch")
                    row.update(type="file", bytes=count, sha256=h.hexdigest(), executable=bool(member.mode & 0o111))
                else: raise ValueError("unsupported archive member (hardlink/device/FIFO)")
                expected[name] = row
        if not expected: raise ValueError("empty source archive")
        # Parent directories cannot be links or regular files. Require complete
        # directory entries, rather than accepting implicit traversal aliases.
        for name in expected:
            parent = posixpath.dirname(name)
            while parent:
                if expected.get(parent, {}).get("type") != "directory": raise ValueError("archive parent is not a directory")
                parent = posixpath.dirname(parent)
        allowed = [relative_source_name(x) for x in generated_roots]
        evidence["declared_generated_roots"] = allowed
        if len(allowed) != len(set(allowed)): raise ValueError("duplicate generated roots")
        for name in allowed:
            if any(p == name or p.startswith(name + "/") or name.startswith(p + "/")
                   and row["type"] != "directory" for p, row in expected.items()):
                raise ValueError("generated root overlaps official source")
            parent = posixpath.dirname(name)
            if parent and expected.get(parent, {}).get("type") != "directory":
                raise ValueError("generated root must have an official directory parent")
        source = Path(source).absolute()
        if source.is_symlink() or not source.is_dir(): raise ValueError("source root must be a real directory")
        actual = {}; stack = [(source, "")]
        while stack:
            base, prefix = stack.pop()
            if time.monotonic() > deadline: raise ValueError("archive/source verification timeout")
            with os.scandir(base) as it:
                entries = sorted(it, key=lambda e: e.name)
            for entry in entries:
                name = prefix + entry.name
                relative_source_name(name)
                path = Path(entry.path)
                if name in allowed:
                    if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
                        raise ValueError("generated root must be a real directory, never a link/file")
                    evidence["generated_roots"].append({"path": name, "status": "explicitly excluded runtime directory; not official source"})
                    continue
                if len(actual) >= MAX_SOURCE_ENTRIES: raise ValueError("too many source entries")
                row = {"path": name}
                if entry.is_symlink(): row.update(type="symlink", target=safe_link_target(name, os.readlink(path)))
                elif entry.is_dir(follow_symlinks=False):
                    row["type"] = "directory"; stack.append((path, name + "/"))
                elif entry.is_file(follow_symlinks=False):
                    h, size = bounded_file_hash(path, deadline)
                    row.update(type="file", bytes=size, sha256=h,
                               executable=bool(path.stat().st_mode & 0o111) if os.name == "posix" else None)
                else: raise ValueError("unsupported extracted source entry")
                actual[name] = row
        missing = sorted(expected.keys() - actual.keys()); extra = sorted(actual.keys() - expected.keys())
        changed = []
        for name in sorted(expected.keys() & actual.keys()):
            old, new = expected[name], actual[name]
            keys = ["type"] + (["bytes", "sha256"] if old["type"] == "file" else ["target"] if old["type"] == "symlink" else [])
            if old["type"] == "file" and os.name == "posix": keys.append("executable")
            if any(old.get(k) != new.get(k) for k in keys): changed.append(name)
        evidence.update(missing=missing, extra=extra, changed=changed,
                        entries=[expected[n] for n in sorted(expected)], expanded_file_bytes=total,
                        executable_bits="verified" if os.name == "posix" else "not checked on Windows")
        evidence["tree_sha256"] = digest(json.dumps(evidence["entries"], sort_keys=True, separators=(",", ":")).encode())
        if missing or extra or changed: raise ValueError("extracted source tree differs from complete official archive")
        version = source / "VERSION"
        if expected.get("VERSION", {}).get("type") != "file" or version.read_text(encoding="utf-8").strip() != LAB_RELEASE:
            raise ValueError("source VERSION differs from v3.0.0")
        if not all(expected.get(n, {}).get("type") == "file" for n in ("pyproject.toml", "uv.lock", "source/isaaclab/pyproject.toml")):
            raise ValueError("complete source metadata anchors missing")
        # Catch a replaced archive/receipt after traversal, too.
        if bounded_file_hash(archive, deadline)[0] != archive_hash or bounded_file_hash(receipt, deadline, 1024 * 1024)[0] != receipt_hash:
            raise ValueError("archive/receipt changed during source verification")
        evidence["status"] = "PASS"
        pin.update(status="PASS", actual_commit=LAB_COMMIT, actual_release=LAB_RELEASE,
                   archive_sha256=archive_hash, archive_bytes=archive_size, tree_sha256=evidence["tree_sha256"],
                   compared_entries=len(expected), source=str(source), url=LAB_ARCHIVE_URL)
    except (OSError, ValueError, TypeError, tarfile.TarError) as exc:
        pin["reason"] = redact(str(exc)); evidence["reason"] = pin["reason"]
    return pin, evidence


def source_record(path):
    p = Path(path)
    return {"path": str(p), "sha256": digest(p.read_bytes()), "byte_count": p.stat().st_size}


def write_json(path, value):
    with Path(path).open("x", encoding="utf-8", newline="\n") as f:
        json.dump(value, f, indent=2, ensure_ascii=False); f.write("\n")


# Explicitly selected official metadata exceptions; never a blanket pip waiver.
DEPENDENCY_EXCEPTION_SCHEMA = "datafarm.isaac-dependency-exception-policy/1"
OFFICIAL_DEPENDENCY_EXCEPTIONS = {
    ("isaacsim-kernel", "6.2.0.0", "numpy==2.3.1"),
    ("isaacsim-kernel", "6.2.0.0", "urllib3==2.7.0"),
    ("isaacsim-core", "6.2.0.0", "fsspec==2026.2.0"),
    ("isaacsim-core", "6.2.0.0", "newton-usd-schemas==0.5.0"),
    ("isaacsim-core", "6.2.0.0", "packaging<=26.0,>=23.2"),
}
DEPENDENCY_IMPORT_PROBE = "import numpy, numba, urllib3, fsspec, packaging; print('dependency imports completed')"


def retained_output(record):
    """Read bounded, complete, hash/size-bound raw output; never trust a status."""
    if (not isinstance(record, dict) or record.get("truncated") is not False
            or not isinstance(record.get("path"), str)
            or not isinstance(record.get("sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", record["sha256"])
            or type(record.get("captured_bytes")) is not int
            or not 0 <= record["captured_bytes"] <= MAX_OUTPUT):
        raise ValueError("dependency evidence malformed or truncated")
    path = Path(record["path"])
    if not path.is_file() or path.stat().st_size != record["captured_bytes"]:
        raise ValueError("dependency evidence size changed or missing")
    raw = path.read_bytes()
    if digest(raw) != record["sha256"]:
        raise ValueError("dependency evidence hash changed")
    return raw.decode("utf-8", errors="strict")


def load_dependency_exception_policy(path):
    """Bounded policy with user provenance and exact installed version bindings.

    Provenance is a retained user decision, not an independent review attestation.
    The authorized host must review it; this function cannot authenticate a chat.
    """
    if Path(path).stat().st_size > 16384:
        raise ValueError("dependency exception policy exceeds 16 KiB")
    raw = Path(path).read_bytes()
    if len(raw) > 16384:
        raise ValueError("dependency exception policy exceeds 16 KiB")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate dependency policy key")
            result[key] = value
        return result
    policy = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
    if (not isinstance(policy, dict) or set(policy) != {"schema", "authorization", "exceptions"}
            or policy["schema"] != DEPENDENCY_EXCEPTION_SCHEMA):
        raise ValueError("explicit dependency exception policy schema required")
    authorization = policy["authorization"]
    if (not isinstance(authorization, dict) or set(authorization) != {"source", "quote", "scope"}
            or any(not isinstance(v, str) or not v.strip() or len(v) > 2048
                   for v in authorization.values())):
        raise ValueError("dependency policy requires bounded user provenance")
    entries = policy["exceptions"]
    if not isinstance(entries, list) or not 1 <= len(entries) <= 5:
        raise ValueError("dependency policy requires 1..5 named exceptions")
    from packaging.version import Version
    seen = set()
    for entry in entries:
        if (not isinstance(entry, dict)
                or set(entry) != {"owner", "owner_version", "requirement", "installed_version"}
                or any(not isinstance(v, str) or not v or len(v) > 128 for v in entry.values())):
            raise ValueError("malformed dependency exception binding")
        key = (entry["owner"], entry["owner_version"], entry["requirement"])
        if key not in OFFICIAL_DEPENDENCY_EXCEPTIONS or key in seen:
            raise ValueError("unlisted or duplicate official dependency exception")
        Version(entry["installed_version"])
        seen.add(key)
    return policy, {"path": str(Path(path).resolve()), "sha256": digest(raw), "byte_count": len(raw)}


def assess_dependency_exceptions(policy_path, command, data):
    """Recompute every pip failure against policy AND original Requires-Dist.

    No malformed line, missing dependency, extra failure, new owner/version,
    actual import failure or changed raw evidence is admitted.
    """
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name
    policy, binding = load_dependency_exception_policy(policy_path)
    if (not isinstance(data, dict) or not isinstance(command, dict)
            or command.get("status") != "FAILED" or type(command.get("returncode")) is not int
            or command["returncode"] != 1 or command.get("label") != "pip-check-00"
            or command.get("argv") != [data.get("executable"), "-I", "-B", "-m", "pip", "check"]):
        raise ValueError("exceptions require original failed pip check in audited interpreter")
    stdout = retained_output(command.get("stdout"))
    if retained_output(command.get("stderr")).strip():
        raise ValueError("unexpected pip stderr is not waived")
    rows = data.get("distributions")
    if not isinstance(rows, list) or not rows or len(rows) > 10000:
        raise ValueError("original distribution metadata required")
    def distribution(name):
        matches = [d for d in rows if isinstance(d, dict) and isinstance(d.get("name"), str)
                   and canonicalize_name(d["name"]) == name]
        if len(matches) != 1:
            raise ValueError("missing or duplicate dependency metadata")
        return matches[0]
    approved = []
    lines = stdout.splitlines()
    if not 1 <= len(lines) <= 5:
        raise ValueError("unexpected pip failure count")
    for line in lines:
        match = re.fullmatch(r"([A-Za-z0-9_.-]+) ([^ ]+) has requirement (.+), but you have ([A-Za-z0-9_.-]+) ([^ ]+)\.", line)
        if not match:
            raise ValueError("unrecognized pip failure is not waived")
        owner, version, requirement, dependency, installed = match.groups()
        req = Requirement(requirement)
        if req.extras or req.marker or req.url:
            raise ValueError("conditional dependency exception not supported")
        canonical_req = canonicalize_name(req.name) + str(req.specifier)
        candidate = {"owner": canonicalize_name(owner), "owner_version": version,
                     "requirement": canonical_req, "installed_version": installed}
        if candidate not in policy["exceptions"] or candidate in approved:
            raise ValueError("unlisted, changed or duplicate pip failure")
        owner_metadata = distribution(candidate["owner"])
        dependency_metadata = distribution(canonicalize_name(req.name))
        if (canonicalize_name(dependency) != canonicalize_name(req.name)
                or owner_metadata.get("version") != version
                or dependency_metadata.get("version") != installed):
            raise ValueError("pip failure differs from installed metadata")
        requirements = owner_metadata.get("requires_dist")
        if (not isinstance(requirements, list) or len(requirements) > 1000
                or any(not isinstance(r, str) or len(r) > 4096 for r in requirements)):
            raise ValueError("original Requires-Dist metadata missing")
        matches = [r for r in map(Requirement, requirements)
                   if canonicalize_name(r.name) == canonicalize_name(req.name)]
        if len(matches) != 1 or matches[0] != req or req.specifier.contains(installed):
            raise ValueError("original requirement not an exact conflicting binding")
        approved.append(candidate)
    if len(approved) != len(policy["exceptions"]) or any(entry not in approved for entry in policy["exceptions"]):
        raise ValueError("dependency policy contains unobserved or stale exceptions")
    return {"check": "approved_dependency_exceptions", "status": "PASS", "policy": binding,
            "raw_pip_check": "FAIL", "command_label": "pip-check-00",
            "stdout_sha256": command["stdout"]["sha256"], "stderr_sha256": command["stderr"]["sha256"],
            "exceptions": approved, "scope": "named original metadata conflicts only; no import/runtime waiver"}


def build_report(args):
    out = Path(args.output).absolute()
    # One directory per attempt; never overwrite a partial/superseded attempt.
    if out.exists() and any(out.iterdir()):
        raise ValueError("output must be new or empty; retain existing evidence and choose a new attempt")
    out.mkdir(parents=True, exist_ok=True)
    recorder = Recorder(out, args.timeout)
    ambient = {k: redact(os.environ.get(k, "")) for k in SELECTED_ENV}
    report = {"schema": SCHEMA, "created_at_utc": utc_now(), "mode": args.mode,
              "execution_host": platform.node(), "scope": "read-only local host; no SSH; no installs; no Isaac startup",
              "source": source_record(__file__), "selected_environment": ambient,
              "native_library_policy": "LD_LIBRARY_PATH/LD_PRELOAD/CUDA_HOME preserved verbatim in child; not certified safe",
              "python_startup_policy": "-I -B; ambient Python pollution checked separately",
              "compatibility_sources": [], "interpreters": [], "checks": [],
              "standalone_startup": {"status": "NOT EXECUTED", "reason": "must be separately launched and verified by authorized host"},
              "isaac_gpu_qualification": "NOT EXECUTED", "rtx_render": "NOT EXECUTED",
              "episode_e2e": "NOT EXECUTED"}
    for path in args.metadata_manifest:
        rec = source_record(path)
        # Binding, not an unconditional trust/compatibility certificate.
        rec["kind"] = "explicit official research manifest"; report["compatibility_sources"].append(rec)
    targets = args.python or [sys.executable]
    for i, target in enumerate(targets):
        record = recorder.python(f"python-{i:02d}", target, args.probe_torch, args.disk_path)
        report["interpreters"].append(record)
        recorder.run(f"pip-version-{i:02d}", [str(target), "-I", "-B", "-m", "pip", "--version"])
        recorder.run(f"pip-list-{i:02d}", [str(target), "-I", "-B", "-m", "pip", "list", "--format=json"])
        recorder.run(f"pip-check-{i:02d}", [str(target), "-I", "-B", "-m", "pip", "check"])
        if args.mode == "verify":
            freeze = recorder.run(f"pip-freeze-{i:02d}", [str(target), "-I", "-B", "-m", "pip", "freeze", "--all"])
            if freeze["status"] == "OK" and not freeze["stdout"]["truncated"]:
                with (out / "environment-lock.txt").open("x", encoding="utf-8") as f:
                    f.write(Path(freeze["stdout"]["path"]).read_text(encoding="utf-8"))
    for i, target in enumerate(args.base_python):
        report["interpreters"].append(recorder.python(f"base-python-{i:02d}", target, False, args.disk_path))
    inventory = [
        ("nvidia-query", ["nvidia-smi", "--query-gpu=index,name,driver_version,memory.total,memory.free,compute_cap", "--format=csv,noheader,nounits"]),
        ("nvidia-version", ["nvidia-smi", "--version"]),
        ("cuda-toolkit", ["nvcc", "--version"]),
        ("conda-version", ["conda", "--version"]), ("uv-version", ["uv", "--version"]),
    ]
    if os.name == "posix":
        inventory += [("os", ["cat", "/etc/os-release"]), ("kernel", ["uname", "-a"]),
                      ("cpu", ["lscpu"]), ("ram", ["free", "-b"]),
                      ("disks", ["df", "-P", "-B1"]), ("glibc", ["ldd", "--version"])]
    for label, argv in inventory:
        recorder.run(label, argv)
    for i, path in enumerate(args.conda):
        recorder.run(f"explicit-conda-{i:02d}", [str(path), "--version"])
    for i, path in enumerate(args.nvcc):
        recorder.run(f"explicit-nvcc-{i:02d}", [str(path), "--version"])
    report["command_discovery"] = {k: shutil.which(k) for k in ("python", "python3", "pip", "conda", "uv", "nvcc", "nvidia-smi")}
    if args.lab_archive:
        pin, binding = archive_source_pin(args.lab_source, args.lab_archive, args.lab_archive_receipt,
                                          generated_roots=args.lab_generated_root, timeout=args.timeout)
        binding_path = out / "lab-archive-source-binding.json"
        write_json(binding_path, binding)
        pin["evidence"] = source_record(binding_path)
        report["lab_source"] = {"path": str(Path(args.lab_source).absolute()), "method": pin["method"],
                                "binding": pin["evidence"]}
        report["checks"].append(pin)
    elif args.lab_source:
        lab = Path(args.lab_source)
        files = [source_record(lab / n) for n in ("VERSION", "pyproject.toml", "uv.lock") if (lab / n).is_file()]
        report["lab_source"] = {"path": str(lab.absolute()), "files": files}
        git = recorder.run("lab-commit", ["git", "-C", str(lab), "rev-parse", "HEAD"])
        lab_status = recorder.run("lab-status", ["git", "-C", str(lab), "status", "--porcelain"])
        report["checks"].append({"check": "lab_source_clean", "status": "PASS" if lab_status["status"] == "OK"
                                 and not lab_status["stdout"]["truncated"]
                                 and not Path(lab_status["stdout"]["path"]).read_text(encoding="utf-8").strip() else "FAIL"})
        actual_release = (lab / "VERSION").read_text().strip() if (lab / "VERSION").is_file() else None
        actual_commit = Path(git["stdout"]["path"]).read_text().strip() if git["status"] == "OK" else None
        report["checks"].append({"check": "lab_source_pin", "status": "PASS" if actual_release == LAB_RELEASE
                                 and actual_commit == LAB_COMMIT else "FAIL", "actual_release": actual_release,
                                 "actual_commit": actual_commit, "required_release": LAB_RELEASE, "required_commit": LAB_COMMIT})
    if args.mode == "verify":
        report["venv"] = check_venv(args.expected_venv)
        report["checks"].append({"check": "no_system_site_packages", **report["venv"]})
        record = report["interpreters"][0]
        if record["data"] is None:
            report["checks"].append({"check": "python_probe", "status": "FAIL", "detail": record["status"]})
        else:
            report["checks"] += isolation_checks(record["data"], args.expected_venv, os.environ, args.allow_source_root)
            report["checks"] += exact_version_checks(record["data"])
        pip = next(c for c in recorder.commands if c["label"] == "pip-check-00")
        report["checks"].append({"check": "pip_check", "status": "PASS" if pip["status"] == "OK" and not pip["stdout"]["truncated"] else "FAIL",
                                 "command_label": pip["label"]})
        exception_path = getattr(args, "dependency_exception_policy", None)
        if exception_path:
            try:
                assessment = assess_dependency_exceptions(exception_path, pip, record["data"])
            except (ValueError, OSError, ImportError) as exc:
                assessment = {"check": "approved_dependency_exceptions", "status": "FAIL", "reason": redact(str(exc))}
            report["checks"].append(assessment)
            imports = recorder.run("dependency-imports-00", [str(targets[0]), "-I", "-B", "-c", DEPENDENCY_IMPORT_PROBE])
            report["checks"].append({"check": "actual_dependency_imports", "status": "PASS" if imports["status"] == "OK"
                and not imports["stdout"]["truncated"] and not imports["stderr"]["truncated"] else "FAIL",
                "command_label": "dependency-imports-00"})
        freeze = next(c for c in recorder.commands if c["label"] == "pip-freeze-00")
        report["checks"].append({"check": "lock_capture", "status": "PASS" if freeze["status"] == "OK"
                                 and not freeze["stdout"]["truncated"] else "FAIL", "command_label": freeze["label"]})
        gpu = next(c for c in recorder.commands if c["label"] == "nvidia-query")
        driver_status = "NOT EXECUTED"
        driver_floor = (580, 65, 6) if os.name == "posix" else (580, 88)
        drivers = []
        if gpu["status"] == "OK" and not gpu["stdout"]["truncated"]:
            try:
                import csv
                rows = list(csv.reader(Path(gpu["stdout"]["path"]).read_text().splitlines()))
                drivers = [row[2].strip() for row in rows if len(row) == 6]
                driver_status = "PASS" if drivers and len(drivers) == len(rows) and all(
                    tuple(int(v) for v in d.split(".")) >= driver_floor for d in drivers) else "FAIL"
            except (ValueError, IndexError): driver_status = "FAIL"
        report["checks"].append({"check": "lab_cuda13_driver_floor", "status": driver_status, "actual": drivers,
                                 "required": "580.65.06 Linux / 580.88 Windows; not Sim RTX qualification"})
        if not args.lab_source:
            report["checks"].append({"check": "lab_source_pin", "status": "NOT EXECUTED",
                                     "detail": "--lab-source required to distinguish source release from component versions"})
        exception_admitted = any(c["check"] == "approved_dependency_exceptions" and c["status"] == "PASS" for c in report["checks"])
        effective_checks = [c for c in report["checks"] if not (exception_admitted and c["check"] == "pip_check")]
        if any(c["status"] == "FAIL" for c in effective_checks):
            report["status"] = "FAIL"; exitcode = 2
        elif any(c["status"] != "PASS" for c in effective_checks):
            report["status"] = "INCOMPLETE"; exitcode = 3
        else:
            report["status"] = "PASS_WITH_APPROVED_DEPENDENCY_EXCEPTIONS" if exception_admitted else "PASS"; exitcode = 0
        report["status_scope"] = "isolation/version/Torch checks only; standalone Isaac/RTX/E2E remain NOT EXECUTED"
    else:
        report["status"] = "INVENTORY RECORDED"; exitcode = 0
        report["status_scope"] = "inventory completeness must be inspected; unavailable probes are not passes"
    report["commands"] = recorder.commands
    report["finished_at_utc"] = utc_now()
    write_json(out / "environment-audit.json", report)
    if args.mode == "verify": write_json(out / "environment-verification.json", report)
    lines = ["# Isaac environment audit", "", f"- Scope: {report['scope']}", f"- Status: {report['status']}",
             f"- Status scope: {report['status_scope']}", f"- Script SHA-256: `{report['source']['sha256']}`",
             "- Standalone startup / Isaac GPU / RTX / E2E: **NOT EXECUTED**", "",
             "## Commands", "", "| Command | Status | Exit |", "|---|---|---|"]
    lines += [f"| {c['label']} | {c['status']} | {c['returncode']} |" for c in recorder.commands]
    with (out / "environment-audit.md").open("x", encoding="utf-8") as f: f.write("\n".join(lines) + "\n")
    return report, exitcode


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("audit", "verify"))
    p.add_argument("--output", required=True, help="new/empty evidence directory; never overwritten")
    p.add_argument("--python", action="append", help="explicit interpreter; repeat for audit (e.g. system and Conda)")
    p.add_argument("--base-python", action="append", default=[], help="explicit global/base interpreter, metadata only")
    p.add_argument("--conda", action="append", default=[], help="explicit conda executable, version only")
    p.add_argument("--nvcc", action="append", default=[], help="explicit toolkit nvcc path, no toolkit changes")
    p.add_argument("--disk-path", action="append", default=[])
    p.add_argument("--timeout", type=float, default=30, help="per command, finite 0<seconds<=300")
    p.add_argument("--probe-torch", action="store_true", help="explicitly import torch and run tiny CUDA kernel on each GPU")
    p.add_argument("--expected-venv", help="required independent venv root for verify")
    p.add_argument("--allow-source-root", action="append", default=[], help="explicit editable project source; never waives torch origin")
    p.add_argument("--lab-source", help="explicit IsaacLab source directory; Git pin or strict archive binding")
    p.add_argument("--lab-archive", help="existing official exact-commit codeload tar.gz; read-only, never extracts")
    p.add_argument("--lab-archive-receipt", help="existing download JSON with exact url/sha256/bytes and acquisition times")
    p.add_argument("--lab-generated-root", action="append", default=[],
                   help="explicit relative runtime directory excluded from source tree; cannot overlap official entries")
    p.add_argument("--dependency-exception-policy", help="explicit bounded user-authorized named official metadata policy; strict by default")
    p.add_argument("--metadata-manifest", action="append", default=[], help="explicit official snapshot manifest, hash-bound only")
    return p


def main(argv=None):
    p = parser(); args = p.parse_args(argv)
    if bool(args.lab_archive) != bool(args.lab_archive_receipt) or args.lab_archive and not args.lab_source:
        p.error("archive binding requires --lab-source, --lab-archive and --lab-archive-receipt together")
    if args.lab_generated_root and not args.lab_archive:
        p.error("--lab-generated-root is valid only for archive source binding")
    if args.mode == "verify" and (not args.expected_venv or not args.python or len(args.python) != 1):
        p.error("verify requires --expected-venv and exactly one explicit --python")
    if args.dependency_exception_policy and args.mode != "verify":
        p.error("dependency exceptions require verify mode")
    try:
        report, code = build_report(args)
    except (ValueError, OSError) as e:
        print(json.dumps({"status": "ERROR", "error": redact(str(e))}), file=sys.stderr); return 2
    print(json.dumps({"status": report["status"], "status_scope": report["status_scope"],
                      "output": str(Path(args.output).absolute()), "isaac_gpu_qualification": "NOT EXECUTED"}))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
