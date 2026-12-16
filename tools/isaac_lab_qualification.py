#!/usr/bin/env python3
"""Explicit source-bound IsaacLab qualification, disabled until server readiness.

--validate checks CPU contracts only. --execute requires an independently prepared
server-ready verification JSON; this tool never installs, SSHs, trains or launches
an LLM. Each config names one full scene/task/expert and one camera/quality case.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import importlib.metadata
import importlib.machinery
import importlib.util
import json
import keyword
import math
import os
import re
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from datafarm.adapters.render.isaac.online_capture import (  # noqa: E402
    IsaacOnlineCapture, OFFICIAL_COMMIT, create_cameras, validate_capture_spec, validate_renderer_settings,
)
from datafarm.kernel.artifacts import ArtifactRef  # noqa: E402
from datafarm.kernel.io import atomic_write_json, sha256_file, sha256_json, utc_now  # noqa: E402
from datafarm.kernel.store import ArtifactStore  # noqa: E402

SCHEMA = "datafarm.isaac-lab-qualification-request/1"
REPORT_SCHEMA = "datafarm.isaac-lab-qualification/1"
CAMERA_CASES = ("C1", "C2", "C3", "C4", "C5", "C6")
QUALITY_CASES = ("Q1", "Q2", "Q3", "Q4", "Q5", "Q6", "Q7", "Q8")
RTX_CHILD_TIMEOUT_S = 600
# Explicit operational ceiling only; default and acceptance criteria unchanged.
MAX_RTX_CHILD_TIMEOUT_S = 21600
REQUIRED = {"schema", "store", "prepared", "scene_ref", "task_ref", "expert", "control_profile",
            "expert_budget", "settle_steps", "max_bytes", "render_spec", "capture_budget",
            "attempt_id", "seed", "camera_case", "quality_case", "interaction_entity_id",
            "strategy_provenance", "quality_spec_ref"}
OPTIONAL = {"task_contract_ref", "expert_runtime", "launcher_args", "derived_negative",
            "export", "measurement_capture", "export_segment", "expert_class", "renderer_settings"}


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def expert_class_name(config):
    """Explicit top-level class entrypoint, or the existing module run(actions).

    No class guessing, strategy rewriting or audit/isolation-policy relaxation.
    Names follow the guest worker's public-name rule and cannot encode an import,
    attribute path, expression or keyword.
    """
    if "expert_class" not in config:
        return None
    name = config["expert_class"]
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,127}", name) or keyword.iskeyword(name):
        raise ValueError("expert_class must be an explicit safe public Python identifier")
    return name


def validate_config(config):
    if not isinstance(config, dict) or config.get("schema") != SCHEMA:
        raise ValueError("qualification request schema required")
    if REQUIRED - config.keys() or config.keys() - REQUIRED - OPTIONAL:
        raise ValueError(f"request missing {sorted(REQUIRED-config.keys())}; unknown {sorted(config.keys()-REQUIRED-OPTIONAL)}")
    expert_class_name(config)
    for key in ("store", "prepared"):
        if not isinstance(config[key], str) or not Path(config[key]).is_dir():
            raise ValueError(f"{key} must be an explicit existing directory")
    for key in ("expert", "render_spec"):
        if not isinstance(config[key], str) or not Path(config[key]).is_file():
            raise ValueError(f"{key} must be an explicit existing file")
    if not (Path(config["prepared"]) / "prepared.json").is_file():
        raise ValueError("prepared directory needs the source-bound prepared.json index")
    for key in ("scene_ref", "task_ref", "quality_spec_ref"):
        ArtifactRef.from_dict(config[key])
    if config["camera_case"] not in CAMERA_CASES or config["quality_case"] not in QUALITY_CASES:
        raise ValueError("unknown qualification matrix case")
    if type(config["seed"]) is not int or config["seed"] < 0:
        raise ValueError("explicit nonnegative seed required")
    from datafarm.kernel.identifiers import logical_id
    logical_id(config["attempt_id"], label="attempt_id")
    logical_id(config["interaction_entity_id"], label="interaction_entity_id")
    for key, minimum in (("settle_steps", 0), ("max_bytes", 1)):
        if type(config[key]) is not int or config[key] < minimum:
            raise ValueError(f"bounded {key} required")
    budget = config["expert_budget"]
    if not isinstance(budget, dict) or set(budget) != {"max_calls", "timeout_s"}:
        raise ValueError("expert_budget requires max_calls and timeout_s")
    if type(budget["max_calls"]) is not int or not 1 <= budget["max_calls"] <= 100000:
        raise ValueError("invalid expert call cap")
    if type(budget["timeout_s"]) not in (float, int) or not math.isfinite(budget["timeout_s"]) or not 0 < budget["timeout_s"] <= 3600:
        raise ValueError("invalid expert wall cap")
    budget = config["capture_budget"]
    if not isinstance(budget, dict) or set(budget) != {"max_frames", "max_artifact_bytes", "max_working_set_bytes", "passes"}:
        raise ValueError("capture_budget requires max_frames/max_artifact_bytes/max_working_set_bytes/passes")
    for key, maximum in (("max_frames", 100000), ("max_artifact_bytes", 1099511627776), ("max_working_set_bytes", 1099511627776), ("passes", 120)):
        if type(budget[key]) is not int or not 1 <= budget[key] <= maximum:
            raise ValueError("invalid capture budget " + key)
    strategy = config["strategy_provenance"]
    if not isinstance(strategy, dict) or set(strategy) != {"source_ref", "basis"} or not isinstance(strategy["basis"], str) or not strategy["basis"]:
        raise ValueError("explicit reused manual strategy provenance required; no new controller/LLM")
    ArtifactRef.from_dict(strategy["source_ref"])
    negative = config.get("derived_negative")
    if negative is not None and negative not in ("missing_segmentation", "time_corruption"):
        raise ValueError("only separately labelled Q7/Q8 negative sidecars may be derived")
    if negative is not None and config["quality_case"] != {"missing_segmentation": "Q7", "time_corruption": "Q8"}[negative]:
        raise ValueError("derived negative matrix case differs")
    segment = config.get("export_segment")
    if segment is not None and (not config.get("export") or not isinstance(segment, list) or len(segment) != 2
            or any(type(v) is not int for v in segment) or not 0 <= segment[0] < segment[1]):
        raise ValueError("export_segment must be an explicit contiguous action interval with export enabled")
    if not isinstance(config.get("measurement_capture", True), bool):
        raise ValueError("measurement_capture must be explicit boolean")
    if not isinstance(config.get("launcher_args", []), list) or any(
            not isinstance(item, str) for item in config.get("launcher_args", [])):
        raise ValueError("launcher_args must be exact launcher string flags")
    if not isinstance(config.get("export", False), bool):
        raise ValueError("export must be explicit boolean")
    return deepcopy(config)


def validate_quality_camera_contract(spec, quality_spec):
    """Bind quality declarations to the actual RenderSpec, including explicit sync.

    Run before simulator startup. Omitted groups remain independent; no camera-role
    inference, new Camera IR or image resampling is introduced.
    """
    from datafarm.ir.common import identifier
    from datafarm.render import plan
    views = {v["view_id"]: v for v in spec["views"]}
    def group(value):
        return identifier(value["sync_group"], "camera.sync_group") if "sync_group" in value else None
    expected = {(plan.stream_camera_id(spec, v["view"]), v["view"], v["variant_id"]):
                (120 // views[v["view"]]["fps"], group(views[v["view"]])) for v in spec["variants"]}
    declared = {(c["camera_id"], c["view_id"], c["variant_id"]):
                (c["sample_stride_steps"], group(c)) for c in quality_spec["cameras"]}
    if (declared != expected or len(declared) != len(quality_spec["cameras"])
            or any(type(c["sample_stride_steps"]) is not int for c in quality_spec["cameras"])):
        raise ValueError("quality camera identity/stride/sync group differs from actual RenderSpec")


def resolve_inputs(config):
    """Read actual repo contracts before any Isaac imports or simulator startup."""
    config = validate_config(config)
    from datafarm.adapters.sim import scene_runtime
    from datafarm.simulation.tcp_control import ControlProfile
    from datafarm.task.request_profile import validate_request, validate_task_payload
    from datafarm.adapters.agent_harness.scene_execution import precheck_expert
    store = ArtifactStore(config["store"])
    prepared = read_json(Path(config["prepared"]) / "prepared.json")
    resolved = scene_runtime.load_scene(store, config["scene_ref"], prepared,
                                        asset_roots=scene_runtime.asset_roots(prepared))
    graph = resolved["graph"]
    task_doc = store.load(ArtifactRef.from_dict(config["task_ref"]))
    task = validate_task_payload(task_doc["payload"])
    if (task_doc.get("schema") != "datafarm.task-ir"
            or task_doc.get("artifact_id") != task["task_revision"]
            or config["scene_ref"] not in task_doc.get("evidence", [])):
        raise ValueError("task revision or scene digest mismatch")
    if task["scene_id"] != graph["scene_id"]:
        raise ValueError("task scene identity differs")
    # Match scene_rollout's request provenance checks before expert/Isaac startup.
    # Historical TaskIR evidence may retain other tasks, but predecessors must
    # contain exactly the normalized request used by this task.
    predecessors = task_doc.get("predecessors", [])
    if len(predecessors) != 1 or predecessors[0]["kind"] != "task-request":
        raise ValueError("one normalized request predecessor required")
    request = validate_request(store.load(ArtifactRef.from_dict(predecessors[0])))
    store.load_bytes(ArtifactRef.from_dict(request["original_request_ref"]))
    if request["request_id"] != task["request_id"]:
        raise ValueError("request identity differs from task")
    source = store.load_bytes(ArtifactRef.from_dict(config["strategy_provenance"]["source_ref"]))
    if source != Path(config["expert"]).read_bytes():
        raise ValueError("reused expert source differs from declared strategy provenance")
    precheck_expert(source, class_name=expert_class_name(config))
    profile = ControlProfile.from_dict(config["control_profile"])
    if not math.isclose(profile.dt_s, 1 / 120, rel_tol=0, abs_tol=1e-12):
        raise ValueError("RenderSpec source clock requires 120Hz; no resampling")
    target = next((n for n in graph["nodes"] if n["node_id"] == config["interaction_entity_id"]), None)
    if target is None or resolved["specs"][target["asset_id"]]["body"] != "rigid":
        raise ValueError("explicit dynamic interaction block required")
    if any(abs(float(d) - .047) > 1e-6 for d in resolved["records"][target["asset_id"]]["bbox_m"]):
        raise ValueError("source AssetRecord must describe the requested 47mm block")
    if not any(role["node_id"] == target["node_id"] for role in task["roles"]):
        raise ValueError("interaction block is not a declared TaskIR role")
    spec = read_json(config["render_spec"])
    if spec["scene_graph"] != config["scene_ref"]:
        raise ValueError("RenderSpec scene source differs")
    validate_capture_spec(spec, graph)
    validate_renderer_settings(spec, config.get("renderer_settings"))
    quality_spec = store.load(ArtifactRef.from_dict(config["quality_spec_ref"]))
    if quality_spec.get("task_ref") != config["task_ref"]:
        raise ValueError("quality spec task source differs")
    validate_quality_camera_contract(spec, quality_spec)
    return config, store, prepared, resolved, spec


def readiness(path, dependency_exception_policy=None):
    """Require the complete audit and retained raw dependency evidence.

    JSON integrity is not an independent execution attestation. The authorized
    host must still produce/review the audit; this rejects incomplete handoffs.
    """
    report = read_json(path)
    exception_mode = dependency_exception_policy is not None
    expected_status = "PASS_WITH_APPROVED_DEPENDENCY_EXCEPTIONS" if exception_mode else "PASS"
    if not isinstance(report, dict) or report.get("status") != expected_status or report.get("mode") != "verify":
        raise ValueError("server-ready file must be the passing environment verification report")
    checks = report.get("checks", [])
    if not isinstance(checks, list) or not checks or any(not isinstance(c, dict) for c in checks):
        raise ValueError("server environment checks incomplete")
    pins = [c for c in checks if c.get("check") == "lab_source_pin"]
    if len(pins) != 1 or pins[0].get("actual_commit") != OFFICIAL_COMMIT or pins[0].get("actual_release") != "3.0.0":
        raise ValueError("server readiness must bind official v3.0.0 source commit")
    required = {
        "no_system_site_packages", "venv_prefix", "venv_executable", "isolated_child_startup",
        "user_site_disabled", "ambient_python_paths_clear", "ambient_active_prefix", "effective_sys_path",
        "distribution_locations", "customization_origins", "torch_runtime_version", "torch_origin",
        "actual_cuda_kernel", "python_3_12", "version_torch", "version_torchvision", "version_newton",
        "version_warp-lang", "version_isaacsim", "version_isaacsim-app", "version_isaacsim-kernel",
        "version_fsspec_floor", "version_urllib3_floor", "pip_check", "lock_capture",
        "lab_cuda13_driver_floor", "lab_source_pin",
    }
    if pins[0].get("method") != "official-codeload-full-tree/1":
        required.add("lab_source_clean")
    if exception_mode:
        required.update({"approved_dependency_exceptions", "actual_dependency_imports"})
    names = [c.get("check") for c in checks]
    if (report.get("schema") != "datafarm.isaac-environment-audit/1"
            or any(not isinstance(n, str) or not n for n in names)
            or len(set(names)) != len(names) or required - set(names)
            or any(c.get("status") != ("FAIL" if exception_mode and c.get("check") == "pip_check" else "PASS") for c in checks)):
        raise ValueError("server environment checks incomplete or invalid")
    interpreters = report.get("interpreters")
    if (not isinstance(interpreters, list) or not interpreters or not isinstance(interpreters[0], dict)
            or interpreters[0].get("command_label") != "python-00" or interpreters[0].get("status") != "OK"):
        raise ValueError("audited execution interpreter missing")
    data = interpreters[0].get("data")
    if (not isinstance(data, dict) or not all(isinstance(data.get(k), str) and data[k]
            for k in ("executable", "prefix"))
            or not isinstance(report.get("execution_host"), str) or not report["execution_host"]):
        raise ValueError("audited execution identity missing")
    commands = report.get("commands")
    if not isinstance(commands, list) or any(not isinstance(c, dict) for c in commands):
        raise ValueError("raw dependency commands missing")
    for check, label, arguments in (("pip_check", "pip-check-00", ["check"]),
                                    ("lock_capture", "pip-freeze-00", ["freeze", "--all"])):
        matches = [c for c in commands if c.get("label") == label]
        declaration = next(c for c in checks if c["check"] == check)
        if len(matches) != 1 or declaration.get("command_label") != label:
            raise ValueError("raw dependency command binding missing or ambiguous")
        command = matches[0]
        waived = exception_mode and check == "pip_check"
        if (command.get("status") != ("FAILED" if waived else "OK") or type(command.get("returncode")) is not int
                or command["returncode"] != (1 if waived else 0)
                or command.get("argv") != [data["executable"], "-I", "-B", "-m", "pip", *arguments]):
            raise ValueError("raw dependency command did not pass in audited interpreter")
        stdout = command.get("stdout")
        if (not isinstance(stdout, dict) or stdout.get("truncated") is not False
                or not isinstance(stdout.get("path"), str) or not isinstance(stdout.get("sha256"), str)):
            raise ValueError("raw dependency output incomplete")
        raw = Path(stdout["path"])
        try:
            if (not raw.is_file() or sha256_file(raw) != stdout["sha256"]
                    or raw.stat().st_size != stdout.get("captured_bytes")):
                raise ValueError("raw dependency output changed or missing")
            if check == "lock_capture":
                lock = Path(path).resolve().parent / "environment-lock.txt"
                if not lock.is_file() or sha256_file(lock) != stdout["sha256"]:
                    raise ValueError("environment lock differs from raw pip freeze")
        except OSError as exc:
            raise ValueError("raw dependency output unavailable") from exc
    exception_binding = {}
    if exception_mode:
        # Import only when explicitly selected; legacy strict readiness is unchanged.
        import importlib.util
        audit_path = Path(__file__).with_name("isaac_environment_audit.py")
        audit_spec = importlib.util.spec_from_file_location("datafarm_dependency_audit", audit_path)
        audit = importlib.util.module_from_spec(audit_spec)
        audit_spec.loader.exec_module(audit)
        assess_dependency_exceptions, retained_output, DEPENDENCY_IMPORT_PROBE = (
            audit.assess_dependency_exceptions, audit.retained_output, audit.DEPENDENCY_IMPORT_PROBE)
        # Shared implementation is loaded from the sibling source, not ambient imports.
        python_commands = [c for c in commands if c.get("label") == "python-00"]
        if (len(python_commands) != 1 or python_commands[0].get("status") != "OK"
                or type(python_commands[0].get("returncode")) is not int
                or python_commands[0]["returncode"] != 0
                or python_commands[0].get("argv") != [data["executable"], "-I", "-B", "-c", audit.PYTHON_PROBE,
                                                     "torch", *python_commands[0].get("argv", [])[6:]]):
            raise ValueError("original interpreter metadata command missing or invalid")
        if json.loads(retained_output(python_commands[0].get("stdout"))) != data:
            raise ValueError("original interpreter metadata differs from report")
        retained_output(python_commands[0].get("stderr"))
        pip = next(c for c in commands if c["label"] == "pip-check-00")
        assessment = assess_dependency_exceptions(dependency_exception_policy, pip, data)
        declared = next(c for c in checks if c["check"] == "approved_dependency_exceptions")
        if assessment != declared:
            raise ValueError("dependency exception assessment differs from raw sources")
        probes = [c for c in commands if c.get("label") == "dependency-imports-00"]
        declaration = next(c for c in checks if c["check"] == "actual_dependency_imports")
        if (len(probes) != 1 or declaration.get("command_label") != "dependency-imports-00"
                or probes[0].get("status") != "OK" or type(probes[0].get("returncode")) is not int
                or probes[0]["returncode"] != 0
                or probes[0].get("argv") != [data["executable"], "-I", "-B", "-c", DEPENDENCY_IMPORT_PROBE]):
            raise ValueError("actual dependency import failure is not waived")
        retained_output(probes[0].get("stdout"))
        retained_output(probes[0].get("stderr"))
        exception_binding = {"dependency_exception_policy": assessment["policy"], "raw_pip_check": "FAIL",
                             "admission": "PASS_WITH_APPROVED_DEPENDENCY_EXCEPTIONS"}
    return {**exception_binding, "path": str(Path(path).resolve()), "sha256": sha256_file(path),
            "python": data["executable"], "prefix": data["prefix"], "execution_host": report["execution_host"]}


def derive_negative(store, capture_ref, mode):
    """Separate negative fixture: raw capture/Episode/PNG/ID bytes stay unchanged."""
    capture = deepcopy(store.load(ArtifactRef.from_dict(capture_ref)))
    if mode == "missing_segmentation":
        for camera in capture["cameras"]:
            for frame in camera["frames"]:
                frame.pop("segmentation", None)
    elif mode == "time_corruption":
        for camera in capture["cameras"]:
            for frame in camera["frames"]:
                frame["time_s"] += 1 / 120
    else:
        raise ValueError("unsupported negative derivation")
    capture["derived_negative_fixture"] = {"mode": mode, "source_capture_ref": capture_ref,
                                           "not_simulator_evidence": True}
    return store.put_json("observation-capture", capture).to_dict()


def runtime_provenance(config, ready):
    import platform
    # Reject a transferred report or a different venv before importing Torch/Isaac.
    # Keep the lexical executable: resolving its symlink would collapse two venvs.
    if (os.path.abspath(ready.get("python", "")) != os.path.abspath(sys.executable)
            or Path(ready.get("prefix", "")).resolve() != Path(sys.prefix).resolve()
            or ready.get("execution_host") != platform.node()):
        raise ValueError("runtime differs from audited execution identity")
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA_REQUIRED_NO_CPU_FALLBACK")
    versions = {}
    for name in ("isaaclab", "isaacsim", "isaaclab-newton", "newton", "warp-lang", "torch"):
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    device = torch.cuda.current_device()
    # Exercise GPU, not just a provider availability flag.
    probe = torch.arange(32, device=f"cuda:{device}", dtype=torch.float32).sum()
    torch.cuda.synchronize()
    if probe.device.type != "cuda" or probe.item() != 496.:
        raise RuntimeError("GPU_COMPUTE_PROBE_FAILED")
    try:
        result = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,uuid", "--format=csv,noheader"],
                                capture_output=True, text=True, check=True, timeout=30)
        driver = result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        driver = None
    return {"server_ready": ready, "python": sys.executable, "prefix": sys.prefix,
            "versions": versions, "torch_file": torch.__file__, "torch_cuda": torch.version.cuda,
            "gpu": {"device": device, "name": torch.cuda.get_device_name(device), "driver": driver,
                    "compute_probe": "executed_on_cuda", "torch_device": str(probe.device)},
            "source_sha256": {str(p.relative_to(ROOT)): sha256_file(p) for p in
                (Path(__file__), ROOT / "src/datafarm/adapters/render/isaac/online_capture.py",
                 ROOT / "src/datafarm/entry/scene_rollout.py", ROOT / "src/datafarm/adapters/sim/isaac_control.py",
                 ROOT / "src/datafarm/adapters/sim/scene_runtime.py", ROOT / "src/datafarm/expert/episode.py")},
            "config_sha256": sha256_json(config), "expert_sha256": sha256_file(config["expert"]),
            "render_spec_sha256": sha256_file(config["render_spec"]), "seed": config["seed"],
            "lab_source_release": "3.0.0", "lab_source_commit": OFFICIAL_COMMIT,
            "version_note": "component package versions differ from source VERSION; readiness binds source pin"}


def manifest_engine_versions(provenance, engine_name):
    """Keep audited Lab release separate from installed component metadata.

    RenderManifest's isaac_lab identifies the source release used by the scene
    contract, not the independently versioned isaaclab distribution. Required
    backend package metadata must be available; never invent an installed version.
    """
    release = provenance.get("lab_source_release")
    if release != "3.0.0" or provenance.get("lab_source_commit") != OFFICIAL_COMMIT:
        raise ValueError("manifest requires the audited official IsaacLab source release/pin")
    package = {"newton_warp": ("newton", "newton"), "isaac_rtx": ("isaac_sim", "isaacsim")}.get(engine_name)
    if package is None:
        raise ValueError("unsupported qualification renderer")
    versions = provenance["versions"]
    backend_key, distribution = package
    backend_version = versions.get(distribution)
    component = versions.get("isaaclab")
    if not all(isinstance(v, str) and v for v in (component, backend_version)):
        raise ValueError("installed Lab component and renderer backend versions required")
    return {"isaac_lab": release, "isaac_lab_component_version": component,
            backend_key: backend_version}


def diagnostic_binder(original, output):
    """Observe binder failures in private host logs; never change control exceptions."""
    from functools import wraps

    @wraps(original)
    def wrapped(*args, **kwargs):
        try:
            return original(*args, **kwargs)
        except Exception as exc:
            if output is not None:
                import traceback
                try:
                    diagnostic = {"type": type(exc).__name__, "message": str(exc),
                                  "traceback": traceback.format_exc(),
                                  "scope": "private host diagnostic; not Episode or portable evidence"}
                    directory = Path(output) / "diagnostic"
                    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
                    directory.chmod(0o700)
                    # Exclusive: never overwrite the failure of an earlier attempt.
                    path = directory / "bind-isaac-tcp-control.json"
                    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    with os.fdopen(fd, "w", encoding="utf-8") as handle:
                        json.dump(diagnostic, handle, indent=2)
                        handle.write("\n")
                except Exception:
                    # Logging failure must not replace the original binder exception.
                    pass
            raise
    return wrapped


class PrivateProgressTiming:
    """Best-effort private timings; no payloads, exception messages or portable IR.

    Each invocation exclusively creates its own 0600 JSONL file. START is flushed
    before the operation so a killed process leaves a phase boundary. Appends use
    one owned descriptor, never reopen/truncate earlier attempts. Disabled or
    failed logging never changes the wrapped operation's result/exception.
    """
    def __init__(self, output):
        self.handle = None
        self.call_stats = {}
        if output is not None:
            import uuid
            try:
                directory = Path(output) / "diagnostic"
                directory.mkdir(mode=0o700, parents=True, exist_ok=True)
                filename = directory / ("progress-timing-" + uuid.uuid4().hex + ".jsonl")
                fd = os.open(filename, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                self.handle = os.fdopen(fd, "w", encoding="utf-8")
            except Exception:
                pass

    def emit(self, phase, status, started=None, *, counters=None):
        import time
        try:
            now = time.monotonic()
            row = {"schema": "datafarm.private-progress-timing/1", "phase": phase,
                   "status": status, "wall_time_utc": utc_now(), "monotonic_s": now,
                   "pid": os.getpid(), "scope": "private_host_timing_not_acceptance"}
            if started is not None:
                row["elapsed_s"] = now - started
            if counters is not None:
                row.update(counters)
            if self.handle is not None:
                self.handle.write(json.dumps(row, separators=(",", ":")) + "\n")
                self.handle.flush()
            return now
        except Exception:
            return None

    def wrap(self, phase, function):
        from functools import wraps
        @wraps(function)
        def timed(*args, **kwargs):
            started = self.emit(phase, "START")
            try:
                result = function(*args, **kwargs)
            except BaseException:
                self.emit(phase, "ERROR", started)
                raise
            self.emit(phase, "END", started)
            return result
        return timed

    def best_effort(self, function, *args, **kwargs):
        """Diagnostic hooks must never replace the owned operation, even on unwind."""
        try:
            return function(*args, **kwargs)
        except BaseException:
            return None

    def wrap_outer(self, phase, function, *, log_limit=4):
        """Single-process outer calls only; bounded samples plus numeric aggregates.

        deepcopy re-enters its module binding recursively. Depth is per target,
        not global. Per-call clocks add diagnostic overhead, not performance proof.
        """
        from functools import wraps
        import time
        depth = 0
        stats = {"calls": 0, "errors": 0, "total_elapsed_s": 0.0}
        self.call_stats[phase] = stats
        @wraps(function)
        def timed(*args, **kwargs):
            nonlocal depth
            if depth:
                return function(*args, **kwargs)
            depth += 1
            stats["calls"] += 1
            sampled = stats["calls"] <= log_limit
            started_ns = self.best_effort(time.perf_counter_ns)
            status = "END"
            try:
                if sampled and phase in ("codec.compress_geometry", "codec._prepare", "measurement._validate_measurements"):
                    self.best_effort(self.flush_aggregates)
                if sampled:
                    self.best_effort(self.emit, phase, "START")
                return function(*args, **kwargs)
            except BaseException:
                status = "ERROR"
                stats["errors"] += 1
                raise
            finally:
                # Restore recursion guard before running any fallible diagnostic hook.
                depth -= 1
                ended_ns = self.best_effort(time.perf_counter_ns)
                if started_ns is not None and ended_ns is not None:
                    elapsed = (ended_ns - started_ns) / 1_000_000_000
                    stats["total_elapsed_s"] += elapsed
                    counters = {"elapsed_s": elapsed}
                else:
                    counters = None
                if sampled:
                    self.best_effort(self.emit, phase, status, counters=counters)
        return timed

    def flush_aggregates(self):
        for phase, stats in self.call_stats.items():
            if stats["calls"]:
                self.emit(phase, "AGGREGATE", counters=dict(stats))

    def close(self):
        try:
            if self.handle is not None:
                self.handle.close()
        except Exception:
            pass


def record_online(resources, capture, config, *, diagnostic_output=None):
    """Scoped recorder subclass uses actual existing initialize/control/record APIs.

    It does not patch host actions or states. Single-process, single-world runner;
    restoring the module class happens even on failure. Expert stays OS isolated.
    """
    from datafarm.entry import scene_rollout
    from datafarm.expert.episode import EpisodeRecorder
    from datafarm.adapters.agent_harness.scene_execution import run_expert
    from datafarm.kernel import episode_measurements, measurement_geometry_codec
    from contextlib import ExitStack
    timing = PrivateProgressTiming(diagnostic_output)

    class CaptureRecorder(EpisodeRecorder):
        def __init__(self, setup, **budgets):
            setup = deepcopy(setup)
            setup["source_sha256"].update({"datafarm.adapters.render.isaac.online_capture": sha256_file(
                ROOT / "src/datafarm/adapters/render/isaac/online_capture.py"),
                "tools.isaac_lab_qualification": sha256_file(__file__)})
            setup["qualification_capture"] = {"mode": "isaac_online_same_host_post_physics_step",
                "config_sha256": sha256_json(config), "camera_case": config.get("camera_case"),
                "quality_case": config.get("quality_case"), "seed": config.get("seed")}
            super().__init__(setup, **budgets)

        def initial(self, state):
            # Existing measurement_capture branch refreshes setup source hashes
            # before initialize; rebind these additive hooks after that refresh.
            self.setup["source_sha256"].update({"datafarm.adapters.render.isaac.online_capture": sha256_file(
                ROOT / "src/datafarm/adapters/render/isaac/online_capture.py"),
                "tools.isaac_lab_qualification": sha256_file(__file__)})
            super().initial(state)
            capture.on_state(self.states[-1])

        def measured(self, state):
            super().measured(state)
            capture.on_state(self.states[-1])

        def event(self, value):
            # Existing entry emits expert_execution_end without a clock. Bind
            # this boundary to the actual most recent measured state, not an
            # invented grasp/progress event. Existing explicit event clocks stay intact.
            value = deepcopy(value)
            if "control_step" not in value and self.states:
                value.update(control_step=self.states[-1]["control_step"], time_s=self.states[-1]["time_s"])
            super().event(value)

        def finish(self, status, reason_code):
            def finish():
                if self.states and len(self.states) == len(self.actions) + 1:
                    capture.on_state(self.states[-1], terminal=True)
                return super(CaptureRecorder, self).finish(status, reason_code)
            return timing.wrap("recorder.finish", finish)()

        def document(self, *args, **kwargs):
            return timing.wrap("recorder.document", super().document)(*args, **kwargs)

    def expert_executor(actions, source):
        return run_expert(config["expert"], actions, expected_source=source,
                          runtime=config.get("expert_runtime"), class_name=expert_class_name(config),
                          **config["expert_budget"])

    original_binder = scene_rollout.bind_isaac_tcp_control
    try:
        # Existing runner owns one process/world. Module binding is scoped because
        # record_scene_episode imports bind_measurements locally. Export/storage
        # wrappers are instance-scoped; do not alter shared class implementations.
        with ExitStack() as stack:
            stack.enter_context(patch.object(scene_rollout, "EpisodeRecorder", CaptureRecorder))
            stack.enter_context(patch.object(scene_rollout, "bind_isaac_tcp_control",
                diagnostic_binder(original_binder, diagnostic_output)))
            stack.enter_context(patch.object(episode_measurements, "bind_measurements",
                timing.wrap("measurement.bind", episode_measurements.bind_measurements)))
            # Private diagnostics only: actual module bindings, restored by ExitStack.
            # At most four call pairs per target (one for hot scalar/copy helpers).
            for module, names, prefix in (
                    (measurement_geometry_codec, ("validate_binary_geometry_catalog", "validate_binary_geometry_metadata", "_binary_catalog_metadata", "_binary_json_digest", "deepcopy"), "codec"),
                    (episode_measurements, ("_validate_measurements", "validate_sample_clock", "_consume_canonical_json",
                                            "episode_digest", "trace_digest", "sha256_json"), "measurement")):
                for name in names:
                    limit = 1 if name in ("_canonical", "deepcopy") else 4
                    stack.enter_context(patch.object(module, name,
                        timing.wrap_outer(prefix + "." + name, getattr(module, name), log_limit=limit)))
            measurement = resources.get("measurement_capture")
            if measurement is not None:
                stack.enter_context(patch.object(measurement, "export",
                    timing.wrap("measurement.export", measurement.export)))
            store = resources.get("store")
            if store is not None:
                stack.enter_context(patch.object(store, "put_document",
                    timing.wrap("storage.put_document", store.put_document)))
            return timing.wrap("recording", scene_rollout.record_scene_episode)(
                **resources, attempt_id=config["attempt_id"], expert=None, expert_executor=expert_executor)
    finally:
        try:
            timing.best_effort(timing.flush_aggregates)
        finally:
            timing.best_effort(timing.close)


def parse_launcher_args(add_launcher_args, argv=None):
    """Strict official parser with ONLY legacy --headless compatibility.

    Current v3 removes this CLI option but consumes namespace.headless. Preserve
    old parser semantics when it declares --headless; otherwise translate the
    exact flag before the end-of-options marker. Never ignore other unknowns or
    accept abbreviations, and never rewrite --viz/--device/Kit arguments.
    """
    arguments = ["--headless"] if argv is None else list(argv)
    if isinstance(argv, (str, bytes)) or any(not isinstance(a, str) for a in arguments):
        raise ValueError("launcher_args must be explicit string flags")
    parser = argparse.ArgumentParser(allow_abbrev=False)
    add_launcher_args(parser)
    has_headless = any("--headless" in action.option_strings for action in parser._actions)
    translated = False
    if not has_headless:
        normalized = []
        options = True
        for argument in arguments:
            if argument == "--":
                options = False
            if options and argument == "--headless":
                translated = True
            else:
                normalized.append(argument)
        arguments = normalized
    launcher = parser.parse_args(arguments)
    if translated:
        launcher.headless = True
    return launcher


def reject_foreign_usd(extension):
    """Read-only check: never delete/reload foreign pxr or repair loaded libraries."""
    extension = Path(extension).resolve()
    for name, module in list(sys.modules.items()):
        if name == "pxr" or name.startswith("pxr."):
            file = getattr(module, "__file__", None)
            paths = [file] if file else list(getattr(module, "__path__", []))
            if not paths or any(not Path(path).resolve().is_relative_to(extension) for path in paths):
                raise RuntimeError("FOREIGN_USD_ALREADY_LOADED: " + name)
    maps = Path("/proc/self/maps")
    if maps.is_file():
        for line in maps.read_text(encoding="utf-8").splitlines():
            if "libusd" in line:
                parts = line.split(maxsplit=5)
                if len(parts) != 6 or not Path(parts[5]).resolve().is_relative_to(extension):
                    raise RuntimeError("FOREIGN_USD_LIBRARY_ALREADY_LOADED: " + line)


def rtx_usd_binding():
    """Exact installed Sim6.2 Kit USD selection, metadata only (no Isaac imports)."""
    kernel = importlib.metadata.distribution("isaacsim-kernel")
    sim_version = importlib.metadata.version("isaacsim")
    if any(v.split("+")[0] != "6.2.0.0" for v in (kernel.version, sim_version)):
        raise ValueError("RTX_BINDING_REQUIRES_ISAAC_SIM_6_2")
    root = Path(kernel.locate_file("isaacsim")).resolve(strict=True)
    libraries = list((root / "extscache").glob("omni.usd.libs-*/bin/libusd_tf.so"))
    sources = list((root / "extscache").glob("omni.usd.libs-*/pxr/Tf/__init__.py"))
    if len(libraries) != 1 or len(sources) != 1:
        raise ValueError("EXACT_SINGLE_KIT_USD_REQUIRED")
    library, source = libraries[0].resolve(strict=True), sources[0].resolve(strict=True)
    extension = library.parents[1]
    plugins = (root / "kit" / "kernel" / "plugins").resolve(strict=True)
    if (source.parents[2] != extension or not extension.is_relative_to(root / "extscache")
            or not library.is_file() or not source.is_file() or not plugins.is_dir()):
        raise ValueError("KIT_USD_ARTIFACT_ROOT_OR_TYPE_MISMATCH")
    usd_source = (extension / "pxr" / "Usd" / "__init__.py").resolve(strict=True)
    if not usd_source.is_file() or usd_source.parent != extension / "pxr" / "Usd":
        raise ValueError("KIT_USD_SOURCE_MISSING")
    reject_foreign_usd(extension)
    return {"isaacsim_version": sim_version, "isaacsim_kernel_version": kernel.version,
            "lab_source_commit": OFFICIAL_COMMIT, "lab_source_release": "3.0.0",
            "extension_root": str(extension), "tf_source": str(source),
            "tf_source_sha256": sha256_file(source), "usd_source": str(usd_source),
            "usd_source_sha256": sha256_file(usd_source), "usd_tf_library": str(library),
            "usd_tf_sha256": sha256_file(library), "paths": [str(library.parent), str(plugins)]}


def preload_rtx_usd(binding, config, ready):
    """Worker-only preload after strict readiness, before Torch/Camera imports."""
    selected = rtx_usd_binding()
    if (binding.get("schema") != "datafarm.isaac-rtx-process-binding/1"
            or binding.get("selected") != selected or binding.get("parent_pid") != os.getppid()
            or binding.get("config_sha256") != sha256_json(config)
            or binding.get("runner_sha256") != sha256_file(__file__)
            or binding.get("server_ready") != ready):
        raise ValueError("RTX_WORKER_BINDING_MISMATCH")
    original = binding.get("original_ld_library_path")
    expected = ":".join(selected["paths"] + ([original] if original else []))
    if binding.get("child_ld_library_path") != expected or os.environ.get("LD_LIBRARY_PATH") != expected:
        raise ValueError("RTX_WORKER_ENV_NOT_BOUND_AT_PROCESS_START")
    extension = Path(selected["extension_root"])
    # Preserve preexisting modules: the guard rejects foreign USD, never repairs it.
    reject_foreign_usd(extension)
    if "pxr" not in sys.modules:
        spec = importlib.machinery.PathFinder.find_spec("pxr", [str(extension)])
        root = (extension / "pxr").resolve(strict=True)
        if (spec is None or spec.submodule_search_locations is None
                or [Path(p).resolve() for p in spec.submodule_search_locations] != [root]
                or (spec.origin is not None and not Path(spec.origin).resolve().is_relative_to(root))):
            raise RuntimeError("WRONG_KIT_PXR_PACKAGE_SPEC")
        # Freeze the search locations: a dynamic namespace path must not rescan
        # all sys.path entries when Tf/Usd imports another pxr child.
        spec.submodule_search_locations = [str(root)]
        module = importlib.util.module_from_spec(spec)
        module.__path__ = [str(root)]
        sys.modules["pxr"] = module  # first binding only; no deletion/reload
        if spec.loader is not None:
            spec.loader.exec_module(module)
    sys.path.insert(0, str(extension))
    from pxr import Usd, Tf
    actual_tf = Path(Tf.__file__).resolve(strict=True)
    actual_usd = Path(Usd.__file__).resolve(strict=True)
    if (actual_tf != Path(selected["tf_source"]) or sha256_file(actual_tf) != selected["tf_source_sha256"]
            or actual_usd != Path(selected["usd_source"])
            or sha256_file(actual_usd) != selected["usd_source_sha256"]):
        raise RuntimeError("WRONG_LOADED_KIT_USD_SOURCE")
    reject_foreign_usd(extension)
    return {"process_binding": binding,
            "actual_Tf": {"file": str(actual_tf), "sha256": sha256_file(actual_tf)},
            "actual_Usd": {"file": str(actual_usd), "sha256": sha256_file(actual_usd)},
            "method": "fresh_child_env_then_kit_pxr_before_official_imports"}


def _run_owned_rtx_worker(command, *, env, stdout, stderr, timeout):
    """Linux-only owned session cleanup; never enumerate or signal other groups.

    Keep the exited leader unreaped until group cleanup to prevent PID/PGID reuse.
    Descendants deliberately escaping this session are outside this mechanism.
    """
    if sys.platform != "linux" or not all(hasattr(os, name) for name in
            ("waitid", "WNOWAIT", "WEXITED", "WNOHANG", "killpg")):
        raise RuntimeError("RTX_WORKER_OWNED_CLEANUP_UNSUPPORTED: use qualified Linux runtime")
    import signal
    import time
    process = subprocess.Popen(command, env=env, stdout=stdout, stderr=stderr,
                               start_new_session=True)
    cleanup = {"method": "owned_session_term_kill_wait", "pgid": process.pid,
               "term_grace_s": 2., "reap_timeout_s": 5., "status": "pending"}
    expired = False
    try:
        deadline = time.monotonic() + timeout
        while os.waitid(os.P_PID, process.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is None:
            if time.monotonic() >= deadline:
                expired = True
                break
            time.sleep(min(.05, max(0., deadline - time.monotonic())))
    finally:
        errors = []
        for sig in (signal.SIGTERM, signal.SIGKILL):
            try:
                os.killpg(process.pid, sig)
            except ProcessLookupError:
                pass
            except OSError as exc:
                errors.append({"signal": int(sig), "type": type(exc).__name__, "reason": str(exc)})
            if sig == signal.SIGTERM:
                time.sleep(cleanup["term_grace_s"])
        try:
            code = process.wait(timeout=cleanup["reap_timeout_s"])
        except subprocess.TimeoutExpired:
            code = None
            errors.append({"type": "TimeoutExpired", "reason": "owned leader reap deadline exceeded"})
        cleanup.update(status="failed" if errors else "signals_sent_leader_reaped",
                       leader_returncode=code, errors=errors)
    if expired:
        error = subprocess.TimeoutExpired(command, timeout)
        error.cleanup = cleanup
        raise error
    result = subprocess.CompletedProcess(command, code)
    result.cleanup = cleanup
    return result


def execute_request(config, ready, args):
    """One RTX child only; Newton Warp keeps the existing in-process execution."""
    timeout_s = getattr(args, "rtx_child_timeout_s", RTX_CHILD_TIMEOUT_S)
    if type(timeout_s) is not int or not 1 <= timeout_s <= MAX_RTX_CHILD_TIMEOUT_S:
        raise ValueError(f"RTX child timeout must be an integer in [1, {MAX_RTX_CHILD_TIMEOUT_S}] seconds")
    config, _, _, _, spec = resolve_inputs(config)
    from datafarm.kernel.measurement_transport import binding as transport_binding
    from datafarm.kernel.measurement_geometry_codec import binary_geometry_binding
    worker_path = args.rtx_worker_binding
    if spec["engine"] != "isaac_rtx":
        if worker_path is not None:
            raise ValueError("RTX_WORKER_FOR_NON_RTX_REJECTED")
        return live_run(config, ready, args.output)
    if worker_path is not None:
        # A worker never starts another worker, even on a failed binding/import.
        binding = read_json(worker_path)
        if binding.get("measurement_transport_binding", {}) != transport_binding():
            raise ValueError("RTX_WORKER_TRANSPORT_BINDING_MISMATCH")
        if binding.get("binary_geometry_binding") != binary_geometry_binding():
            raise ValueError("RTX_WORKER_BINARY_GEOMETRY_BINDING_MISMATCH")
        bound_timeout = binding.get("timeout_s", RTX_CHILD_TIMEOUT_S)
        if type(bound_timeout) is not int or bound_timeout != timeout_s:
            raise ValueError("RTX_WORKER_TIMEOUT_BINDING_MISMATCH")
        proof = preload_rtx_usd(binding, config, ready)
        return live_run(config, ready, args.output, rtx_process=proof)
    selected = rtx_usd_binding()
    env = dict(os.environ)
    original = env.get("LD_LIBRARY_PATH")
    env["LD_LIBRARY_PATH"] = ":".join(selected["paths"] + ([original] if original else []))
    binding = {"schema": "datafarm.isaac-rtx-process-binding/1", "selected": selected,
               "parent_pid": os.getpid(), "runner_sha256": sha256_file(__file__),
               "timeout_s": timeout_s, "measurement_transport_binding": transport_binding(),
               "binary_geometry_binding": binary_geometry_binding(),
               "config_sha256": sha256_json(config), "server_ready": ready,
               "original_ld_library_path": original, "child_ld_library_path": env["LD_LIBRARY_PATH"],
               "scope": "child process only; not readiness or GPU qualification"}
    binding_path = args.output / "rtx-process-binding.json"
    atomic_write_json(binding_path, binding)
    command = [sys.executable, "-I", "-B", str(Path(__file__).resolve()),
               "--execute", str(args.execute.resolve()), "--server-ready", str(args.server_ready.resolve()),
               "--output", str(args.output.resolve()), "--rtx-worker-binding", str(binding_path.resolve()),
               "--rtx-child-timeout-s", str(timeout_s)]
    if getattr(args, "measurement_transport_policy", None) is not None:
        command += ["--measurement-transport-policy", str(args.measurement_transport_policy.resolve())]
    if getattr(args, "binary_geometry_policy", None) is not None:
        command += ["--binary-geometry-policy", str(args.binary_geometry_policy.resolve())]
    if getattr(args, "dependency_exception_policy", None) is not None:
        command += ["--dependency-exception-policy", str(args.dependency_exception_policy.resolve())]
    with (args.output / "rtx-worker.stdout.log").open("w", encoding="utf-8") as out, \
            (args.output / "rtx-worker.stderr.log").open("w", encoding="utf-8") as err:
        try:
            result = _run_owned_rtx_worker(command, env=env, stdout=out, stderr=err,
                                           timeout=timeout_s)
        except subprocess.TimeoutExpired as exc:
            failure = {"status": "RTX_WORKER_TIMEOUT", "timeout_s": timeout_s,
                       "binding_sha256": sha256_file(binding_path), "command": command,
                       "method": "single_child_no_retry", "qualification": "NOT EXECUTED",
                       "error": str(exc), "cleanup": getattr(exc, "cleanup", None)}
            atomic_write_json(args.output / "rtx-worker-process.json", failure)
            # Preserve any real worker progress separately; never replace captured evidence.
            raise RuntimeError("RTX_WORKER_TIMEOUT: bounded child stopped; logs/progress retained, no retry") from exc
        except (OSError, RuntimeError) as exc:
            atomic_write_json(args.output / "rtx-worker-process.json", {
                "status": "RTX_WORKER_LAUNCH_OR_CLEANUP_FAILED", "timeout_s": timeout_s,
                "binding_sha256": sha256_file(binding_path), "command": command,
                "method": "single_child_no_retry", "qualification": "NOT EXECUTED",
                "error": str(exc)})
            raise
    atomic_write_json(args.output / "rtx-worker-process.json", {"returncode": result.returncode,
        "timeout_s": timeout_s,
        "binding_sha256": sha256_file(binding_path), "command": command, "method": "single_child_no_retry",
        "cleanup": getattr(result, "cleanup", None)})
    if result.returncode != 0:
        raise RuntimeError(f"RTX_WORKER_FAILED: exit {result.returncode}; preserved logs/report, no retry")
    if getattr(result, "cleanup", {}).get("status") == "failed":
        raise RuntimeError("RTX_WORKER_CLEANUP_FAILED: preserved process receipt")
    report = read_json(args.output / "isaac-lab-e2e.json")
    if report.get("provenance", {}).get("rtx_process", {}).get("process_binding") != binding:
        raise ValueError("RTX_WORKER_REPORT_BINDING_MISMATCH")
    return report


def live_run(config, ready, output, *, rtx_process=None):
    """No scene registry or canned hold. Full explicit task expert owns strategy."""
    config, store, prepared, resolved, spec = resolve_inputs(config)
    if spec["engine"] == "isaac_rtx" and rtx_process is None:
        raise ValueError("RTX_REQUIRES_VERIFIED_FRESH_PROCESS_PRELOAD")
    report = {"schema": REPORT_SCHEMA, "created_at": utc_now(), "status": "NOT EXECUTED",
              "camera_case": config["camera_case"], "quality_case": config["quality_case"],
              "scope": "simulation synthetic only; no real-ready/photorealism/training claims",
              "task_success": "unverified", "independent_acceptance": "NOT EXECUTED"}
    capture = None
    try:
        report["provenance"] = runtime_provenance(config, ready)
        if rtx_process is not None:
            report["provenance"]["rtx_process"] = rtx_process
        import torch
        import warp as wp
        torch.manual_seed(config["seed"])
        wp.config.enable_backward = False
        from isaaclab.app import add_launcher_args, launch_simulation
        from datafarm.entry.scene_files import robot_descriptor
        from datafarm.adapters.sim import scene_runtime
        runtime = resolved["runtime_profile"]
        graph = resolved["graph"]
        robot_node = next(n for n in graph["nodes"] if n["semantic_tag"] == "robot")
        package = Path(prepared["assets"][robot_node["asset_id"]]["package"])
        descriptor, _ = robot_descriptor(package, runtime["robot_profile"])
        sys.path.insert(0, str(package))
        from robot_profiles import make_simulation_cfg, make_robot_cfg
        cfg = make_simulation_cfg(runtime["robot_profile"], "newton_mjwarp")
        cfg.physics.load_visual_shapes = True
        cfg.physics.solver_cfg.nconmax = runtime["solver"]["nconmax"]
        cfg.physics.solver_cfg.njmax = runtime["solver"]["njmax"]
        scene_runtime.configure_solver_substeps(cfg, runtime)
        launcher = parse_launcher_args(add_launcher_args, config.get("launcher_args"))
        launcher.physics = None
        if spec["engine"] == "isaac_rtx":
            launcher.require_kit, launcher.enable_cameras = True, True
        with launch_simulation(cfg, launcher):
            import isaaclab.sim as sim_utils
            from isaaclab.scene import InteractiveScene
            from datafarm.adapters.sim.isaac_scene import entity
            from datafarm.simulation.isaac_robot import IsaacRobotAPI
            from datafarm.adapters.sim.newton_measurements import NewtonMeasurementCapture
            sim = sim_utils.SimulationContext(cfg)
            if not str(sim.device).startswith("cuda"):
                raise RuntimeError("SIMULATION_GPU_REQUIRED")
            cls = scene_runtime.scene_config(resolved, make_robot_cfg(runtime["robot_profile"], "newton_mjwarp"),
                                             drawer_damping=runtime["articulated_fixture_drive"]["damping"])
            scene_cfg = cls(num_envs=1, env_spacing=4.)
            # Semantic tags only: no geometry, material, visibility or dynamics edits.
            # Official Newton mapper uses nearest labelled ancestor for instance grouping.
            for node in graph["nodes"]:
                asset_cfg = getattr(scene_cfg, node["node_id"].replace(".", "__"))
                asset_cfg.spawn.semantic_tags = list(asset_cfg.spawn.semantic_tags or []) + [
                    ("datafarm_entity", node["node_id"])]
            scene = InteractiveScene(scene_cfg)
            cameras = create_cameras(sim, spec, graph, renderer_settings=config.get("renderer_settings"))

            def reset():
                sim.reset()
                scene.reset()
                for camera in cameras.values():
                    camera.reset()

            reset()
            api = IsaacRobotAPI(entity(scene, robot_node["node_id"]), descriptor)
            capture = IsaacOnlineCapture(store=store, sim=sim, graph=graph, scene_ref=config["scene_ref"],
                spec=spec, cameras=cameras, output=output / "raw-video", descriptor=descriptor,
                renderer_settings=config.get("renderer_settings"), **config["capture_budget"])
            expert_ref = store.put_bytes("expert.source", Path(config["expert"]).read_bytes(), media_type="text/x-python").to_dict()
            resources = {"store": store, "task_ref": config["task_ref"], "scene_ref": config["scene_ref"],
                "prepared": prepared, "asset_roots": scene_runtime.asset_roots(prepared), "api": api,
                "simulation": sim, "scene": scene, "control_profile": config["control_profile"],
                "runtime_ref": graph["runtime_profile"], "expert_ref": expert_ref, "reset": reset,
                "settle_steps": config["settle_steps"], "max_bytes": config["max_bytes"],
                "task_contract_ref": config.get("task_contract_ref"),
                "execution_runtime": _expert_runtime_record(config),
                "measurement_capture": NewtonMeasurementCapture([n["node_id"] for n in graph["nodes"]], store=store)
                    if config.get("measurement_capture", True) else None}
            outcome = record_online(resources, capture, config, diagnostic_output=output)
            report["recording"] = outcome
            if not outcome.get("episode_ref"):
                raise RuntimeError("EPISODE_RECORDING_FAILED")
            episode = store.load(ArtifactRef.from_dict(outcome["episode_ref"]))["payload"]
            engine = manifest_engine_versions(report["provenance"], spec["engine"])
            capture_timing = PrivateProgressTiming(output)
            try:
                report["capture"] = capture_timing.wrap("capture.finish", capture.finish)(
                    episode_ref=outcome["episode_ref"], episode=episode, engine=engine)
            finally:
                capture_timing.close()
            report["source_model"] = {"scene_ref": config["scene_ref"], "task_ref": config["task_ref"],
                                      "asset_refs": resolved["asset_refs"], "runtime_ref": graph["runtime_profile"],
                                      "expert_ref": expert_ref, "strategy_provenance": config["strategy_provenance"]}
            report["state_action_summary"] = measured_summary(episode, config["interaction_entity_id"])
            # Capture/source checks and the compact summary are complete. Do not
            # retain the full measured tree while independent consumers reload it.
            del episode
            # Recording hooks have exited; sealed measurements are detached.
            # Release only the producer capture owner, not its measurement data.
            resources.pop("measurement_capture", None)
            # Write before Kit teardown: the launcher may terminate the Python process.
            report["status"] = "CAPTURED_UNQUALIFIED"
            atomic_write_json(output / "isaac-lab-e2e.json", report)
            pipeline_timing = PrivateProgressTiming(output)
            try:
                pipeline_timing.wrap("pipeline", finish_pipeline)(report, config, store, output)
            finally:
                pipeline_timing.close()
            atomic_write_json(output / "isaac-lab-e2e.json", report)
            return report
    except Exception as exc:
        report.update(status="FAILED", failure={"type": type(exc).__name__, "reason": str(exc)})
        if capture is not None:
            report["encoder_shutdown"] = capture.abort()
            # Source refs already persisted remain discoverable even if video encode/episode seal fails.
            atomic_write_json(output / "capture-partial.json", {"frames": capture.frames, "errors": capture.errors,
                                                                "not_admissible": True})
        atomic_write_json(output / "isaac-lab-e2e.json", report)
        raise


def measured_summary(episode, target):
    """Raw evidence, no invented universal motion threshold or grasp success."""
    states, actions = episode["state_trace"], episode["actions"]
    q = [s["robot"]["q"] for s in states]
    return {"actions": len(actions), "states": len(states), "trace_complete": episode["termination"]["trace_complete"],
            "q_start": q[0], "q_end": q[-1],
            "joint_range_observed": [max(row[i] for row in q) - min(row[i] for row in q) for i in range(len(q[0]))],
            "target_start": states[0]["entities"][target], "target_end": states[-1]["entities"][target],
            "requested_applied_source": "Episode actions actuator_readback, no action-state teleport",
            "events_ref_scope": "actual control/contact events retained; clockless expert boundary bound to last measurement; judge unverified"}


def finish_pipeline(report, config, store, output):
    timing = PrivateProgressTiming(output)
    try:
        return _finish_pipeline_timed(report, config, store, output, timing)
    finally:
        timing.close()


def _finish_pipeline_timed(report, config, store, output, timing):
    capture = report["capture"]
    quality_capture = capture["capture_ref"]
    if config.get("derived_negative"):
        quality_capture = derive_negative(store, quality_capture, config["derived_negative"])
        report["derived_negative_fixture"] = {"source_capture_ref": capture["capture_ref"], "capture_ref": quality_capture}
    args = {"store": str(store.root), "episode_ref": capture["episode_ref"],
            "quality_spec_ref": config["quality_spec_ref"], "capture_ref": quality_capture}
    atomic_write_json(output / "quality-input.json", args)
    from datafarm.kernel.measurement_transport import current_limits
    policy_args = []
    if current_limits() is not None:
        policy_path = output / "measurement-transport-policy.json"
        atomic_write_json(policy_path, {"schema": "measurement-transport-limits/1", "limits": current_limits()})
        policy_args = ["--measurement-transport-policy", str(policy_path)]
    from datafarm.kernel.measurement_geometry_codec import (
        BINARY_GEOMETRY_POLICY_SCHEMA, current_binary_geometry_limits)
    binary_policy_path = output / "binary-geometry-policy.json"
    atomic_write_json(binary_policy_path, {"schema": BINARY_GEOMETRY_POLICY_SCHEMA,
                                          "limits": current_binary_geometry_limits()})
    policy_args += ["--binary-geometry-policy", str(binary_policy_path)]
    # Separate deterministic evaluator execution. Not independent visual/task self-certification.
    timing.wrap("pipeline.quality_review", subprocess.run)(
        [sys.executable, str(Path(__file__).resolve()), *policy_args, "--review", str(output / "quality-input.json"),
         "--output", str(output / "quality")], check=True)
    report["quality_receipt"] = read_json(output / "quality" / "quality-ref.json")
    report["export"] = {"status": "NOT EXECUTED", "reason": "main-owned QualityGate/export integration"}
    if config.get("export"):
        atomic_write_json(output / "episode-ref.json", {"episode_ref": capture["episode_ref"]})
        command = [sys.executable, str(ROOT / "tools/export_quality_sample.py"),
                   "--store", str(store.root), "--episode-ref", str(output / "episode-ref.json"),
                   "--quality-receipt-ref", str(output / "quality" / "quality-ref.json"),
                   "--output", str(output / "episode.h5")]
        command += policy_args
        if config.get("export_segment") is not None:
            command += ["--segment", *(str(v) for v in config["export_segment"])]
        env = dict(os.environ)
        # Explicit repository source, not ambient global Python packages.
        env["PYTHONPATH"] = str(ROOT / "src")
        result = timing.wrap("pipeline.export", subprocess.run)(
            command, capture_output=True, text=True, env=env)
        (output / "export.stdout.txt").write_text(result.stdout, encoding="utf-8")
        (output / "export.stderr.txt").write_text(result.stderr, encoding="utf-8")
        if result.returncode != 0:
            report["export"] = {"status": "BLOCKED", "returncode": result.returncode,
                                "reason": "quality-gated export rejected; inspect preserved stderr"}
        else:
            report["export"] = {"status": "QUALITY_GATED_EXPORTED", "result": json.loads(result.stdout)}
            # Ref-only readback completes independent quality re-evaluation before
            # loading its full source; the pipeline must not retain another Episode.
            report["hdf5_readback"] = timing.wrap("pipeline.readback", readback)(output / "episode.h5", None, store=store,
                episode_ref=capture["episode_ref"], receipt_ref=report["quality_receipt"]["quality_receipt_ref"],
                capture_ref=quality_capture, segment=config.get("export_segment"))


def _expert_runtime_record(config):
    if config.get("expert_runtime") is None:
        return None
    from datafarm.adapters.sandbox.scene_proot import runtime_record
    return runtime_record(config["expert_runtime"])


def _stream_episode_digest(value):
    """Exact io.sha256_json digest without whole-envelope str/bytes allocation.

    Keep the original JSON encoder rules and raw exceptions; this is not source
    validation or authorization. Single string tokens can still be large.
    """
    import hashlib
    digest = hashlib.sha256()
    encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"),
                               ensure_ascii=False, allow_nan=False)
    for token in encoder.iterencode(value):
        for start in range(0, len(token), 65536):
            digest.update(token[start:start + 65536].encode("utf-8"))
    return digest.hexdigest()


def readback(path, episode, *, store, episode_ref, receipt_ref, capture_ref,
             camera_ids=(), segment=None, modalities=("state_action", "rgb")):
    """Audit online training samples against sealed external sources, not HDF5 claims.

    Empty camera_ids means the exporter's automatic admitted selection. Segment is
    the requested core interval; its context comes from the re-evaluated receipt.
    episode=None is the internal ref-only path: all sealed-source quality checks
    still run, but no caller payload is retained. A supplied payload must match
    the external source exactly. Re-evaluation finishes before source loading to
    avoid overlapping its complete Episode with the readback tree. This reduces
    peak-memory risk, not the memory cost of parsing a single complete Episode.
    This is NOT the offline episode-hdf5/2 periodic/terminal subgroup contract.
    """
    import h5py
    import numpy as np
    from datafarm.adapters.export.hdf5_episode import episode_arrays
    from datafarm.adapters.export.hdf5_frames import decode_image
    from datafarm.adapters.export.quality_hdf5 import SCHEMA as TRAINING_SCHEMA, verified_receipt
    from datafarm.task.observation_quality import evaluate_camera_selection

    receipt = verified_receipt(store, receipt_ref, episode_ref)
    if receipt["capture_ref"] != capture_ref:
        raise ValueError("HDF5 external capture source mismatch")
    source = store.document(ArtifactRef.from_dict(episode_ref)).payload
    if episode is not None and _stream_episode_digest(source) != _stream_episode_digest(episode):
        raise ValueError("HDF5 external Episode source mismatch")
    capture = store.load(ArtifactRef.from_dict(capture_ref))
    if (not modalities or len(set(modalities)) != len(modalities)
            or set(modalities) - {"state_action", "rgb"} or "state_action" not in modalities):
        raise ValueError("HDF5 explicit State-Action export semantics required")
    if (isinstance(camera_ids, (str, bytes)) or len(set(camera_ids)) != len(camera_ids)
            or any(not isinstance(cid, str) or not cid for cid in camera_ids)
            or camera_ids and "rgb" not in modalities):
        raise ValueError("HDF5 invalid requested camera selection")

    start, end = 0, len(source["actions"])
    decision = receipt
    if segment is not None:
        if (not isinstance(segment, (list, tuple)) or len(segment) != 2
                or any(type(v) is not int for v in segment) or not 0 <= segment[0] < segment[1] <= end):
            raise ValueError("HDF5 invalid requested segment")
        start, end = segment
        matches = [s for s in receipt["segment_eligibility"]
                   if (s["start_step"], s["end_step"]) == (start, end)]
        if len(matches) != 1:
            raise ValueError("HDF5 segment must match independent receipt")
        decision = matches[0]
    context_start = decision.get("context_start_step", start)
    context_end = decision.get("context_end_step", end)
    if not 0 <= context_start <= start < end <= context_end <= len(source["actions"]):
        raise ValueError("HDF5 invalid source context")
    if (decision["state_action_eligibility"].get("status") != "pass"
            or decision["state_action_eligibility"].get("eligible") is not True):
        raise ValueError("HDF5 State-Action not admitted")

    selected, selection_result = [], None
    if "rgb" in modalities:
        # The receipt and its sealed capture are re-evaluated for every modality.
        # Capture identity gates RGB only; unrelated RGB failures cannot invalidate
        # an independently admitted State-Action-only sample.
        if (capture["episode_ref"] != episode_ref or capture["scene_ref"] != source["setup"]["scene_ref"]
                or capture["task_id"] != source["setup"]["task_id"]):
            raise ValueError("HDF5 capture Episode/task/scene mismatch")
        if decision["rgb_eligibility"].get("status") != "pass" or decision["rgb_eligibility"].get("eligible") is not True:
            raise ValueError("HDF5 RGB not admitted")
        reliable = {c["camera_id"] for c in receipt["camera_statistics"] if c["alignment"]["status"] == "pass"}
        selection = list(camera_ids) if camera_ids else [c["camera_id"]
            for c in decision["per_camera_eligibility"] if c["status"] == "pass" and c["eligible"] is True]
        if set(selection) - reliable:
            raise ValueError("HDF5 selected camera source alignment failed")
        def select(ids):
            return evaluate_camera_selection(receipt, source, ids, start_step=context_start,
                end_step=context_end, require_endpoints=True, segment=segment is not None)
        selection_result = select(selection)
        if not camera_ids and selection_result["rgb_eligibility"]["status"] != "pass":
            selection = sorted(reliable)
            selection_result = select(selection)
        if (selection_result["rgb_eligibility"].get("status") != "pass"
                or selection_result["rgb_eligibility"].get("eligible") is not True):
            raise ValueError("HDF5 selected-set RGB not admitted")
        for c in decision["per_camera_eligibility"]:
            if c["camera_id"] not in selection:
                continue
            key = tuple(c[k] for k in ("camera_id", "view_id", "variant_id"))
            matches = [v for v in capture["cameras"] if tuple(v[k] for k in
                       ("camera_id", "view_id", "variant_id")) == key]
            if len(matches) != 1:
                raise ValueError("HDF5 ambiguous source camera")
            camera = matches[0]
            frames = [f for f in camera["frames"] if context_start <= f["control_step"] <= context_end]
            if not frames or frames[0]["control_step"] != context_start or (frames[-1]["control_step"] != context_end and context_end != len(source["actions"])):
                raise ValueError("HDF5 source endpoint observations missing")
            selected.append((camera, frames))

    arrays = episode_arrays(source)
    frame_fields = {"frame_index", "control_step", "time_s", "state_sha256", "rgb_frame_refs",
                    "T_world_camera", "rgb", "action_interval_steps"}
    expected_paths = set(arrays["datasets"]) | {"action/training_mask"}
    expected_paths.update(f"frames/{c['camera_id']}/{c['variant_id']}/{k}"
                          for c, _ in selected for k in frame_fields)
    if context_end == len(source["actions"]):
        for camera, _ in selected:
            base = f"frames/{camera['camera_id']}/{camera['variant_id']}"
            expected_paths.update(base + "/terminal/" + k for k in
                                  ("frame_index", "control_step", "time_s", "T_world_camera", "rgb"))
            expected_paths.update(base + "/observation_intervals/" + k for k in
                                  ("start_step", "end_step", "start_index", "end_index", "start_kind", "end_kind",
                                   "start_time_s", "end_time_s"))
    expected_groups = {"meta"} | {p.rsplit("/", 1)[0] for p in expected_paths}
    expected_groups |= {p[:i] for p in expected_groups.copy()
                        for i, char in enumerate(p) if char == "/"}
    count, checked, streams = 0, [], []
    with h5py.File(path, "r") as handle:
        # Object-based visit skips hardlink aliases and dangling soft/external
        # entries. Inspect every LINK before dereferencing, with bounded depth
        # and one allowed hardlink entry per object (root included for cycles).
        actual_paths, actual_groups = set(), set()
        seen = {h5py.h5o.get_info(handle["/"].id).addr}
        def walk(group, prefix=""):
            for name in group:
                entry = prefix + name
                link = group.get(name, getlink=True)
                if not isinstance(link, h5py.HardLink):
                    raise ValueError("HDF5 non-hard link entry forbidden: " + entry)
                obj = group[name]
                identity = h5py.h5o.get_info(obj.id).addr
                if identity in seen:
                    raise ValueError("HDF5 hardlink alias/cycle forbidden: " + entry)
                seen.add(identity)
                if isinstance(obj, h5py.Group):
                    if entry not in expected_groups:
                        raise ValueError("HDF5 group coverage mismatch: unexpected " + entry)
                    actual_groups.add(entry)
                    walk(obj, entry + "/")
                elif isinstance(obj, h5py.Dataset):
                    # Hard links do not imply self-contained dataset storage.
                    # Reject external dependencies before reading any values:
                    # VDS fill values can conceal missing donors, and the HDF5
                    # digest does not seal either donor files or external raw data.
                    if obj.is_virtual:
                        raise ValueError("HDF5 virtual dataset storage forbidden: " + entry)
                    if obj.external:
                        raise ValueError("HDF5 external dataset storage forbidden: " + entry)
                    actual_paths.add(entry)
                else:
                    raise ValueError("HDF5 unsupported linked object: " + entry)
        walk(handle)
        if actual_groups != expected_groups:
            raise ValueError("HDF5 group coverage mismatch: missing=" + str(sorted(expected_groups - actual_groups)))
        if actual_paths != expected_paths:
            raise ValueError("HDF5 dataset coverage mismatch: missing=" + str(sorted(expected_paths - actual_paths))
                             + "; extra=" + str(sorted(actual_paths - expected_paths)))
        if "rgb" not in modalities and "frames" in handle:
            raise ValueError("HDF5 State-Action-only sample has unexpected frames")
        meta = handle["meta"].attrs
        def attr(key, expected, *, encoded=False):
            if key not in meta:
                raise ValueError("HDF5 metadata missing: " + key)
            actual = json.loads(meta[key]) if encoded else meta[key]
            if actual != expected:
                raise ValueError("HDF5 source metadata mismatch: " + key)
        attr("export_schema", TRAINING_SCHEMA)
        for key, value in arrays["attrs"].items():
            if key != "export_schema":
                attr(key, value)
        attr("episode_ref", episode_ref, encoded=True)
        attr("quality_receipt_ref", receipt_ref, encoded=True)
        attr("source_action_interval", [start, end], encoded=True)
        attr("source_context_interval", [context_start, context_end], encoded=True)
        attr("modalities", list(modalities), encoded=True)
        attr("data_origin", "simulation_synthetic_not_real_ready")
        attr("segmentation_exported", False)
        if selection_result is not None:
            attr("selected_camera_quality", selection_result, encoded=True)
        def compare(key, rows, dtype):
            dataset = handle[key]
            expected = np.asarray(rows, dtype=str if dtype == "utf8" else dtype)
            if dataset.shape != expected.shape or (dtype != "utf8" and dataset.dtype != expected.dtype):
                raise ValueError("HDF5 source dataset shape/dtype mismatch: " + key)
            actual = dataset.asstr()[()] if dtype == "utf8" else dataset[()]
            equal = np.array_equal(actual, expected) if dtype == "utf8" else np.array_equal(actual, expected, equal_nan=True)
            if not equal:
                raise ValueError("HDF5 source dataset mismatch: " + key)
            checked.append(key)
        for key, (rows, dtype) in arrays["datasets"].items():
            if key.startswith(("state/", "contacts/")):
                rows = rows[context_start:context_end + 1]
            elif key.startswith("action/"):
                rows = rows[context_start:context_end]
            elif key == "events/records":
                rows = [r for r in rows if context_start <= json.loads(r)["control_step"] <= context_end]
            compare(key, rows, dtype)
        compare("action/training_mask", [start <= i < end for i in range(context_start, context_end)], "bool")
        declarations = {c["camera_id"]: c for c in receipt["thresholds"]["cameras"]}
        expected_sync = {c["camera_id"]: declarations[c["camera_id"]].get("sync_group", "") for c, _ in selected}
        # Legacy files over ungrouped sources have no group metadata. Once the
        # source declares synchronization, both the map and each stream MUST
        # carry it. Present metadata always authenticates against external sources.
        if any(expected_sync.values()) or "camera_sync_groups" in meta:
            attr("camera_sync_groups", expected_sync, encoded=True)
        sync_clocks = {}
        for camera, frames in selected:
            base = f"frames/{camera['camera_id']}/{camera['variant_id']}"
            group = handle[base]
            calibration = store.load(ArtifactRef.from_dict(camera["intrinsics_ref"]))
            sync = expected_sync[camera["camera_id"]]
            if sync or "sync_group" in group.attrs:
                if group.attrs.get("sync_group") != sync:
                    raise ValueError("HDF5 camera sync metadata missing or mismatched: " + base)
            for key, expected in {"view_id": camera["view_id"], "rgb_source": "raw_capture_pixels",
                    "intrinsics_ref": json.dumps(camera["intrinsics_ref"]),
                    "extrinsics_ref": json.dumps(camera["extrinsics_ref"]), "intrinsics": json.dumps(calibration)}.items():
                actual = group.attrs.get(key)
                if key in ("intrinsics_ref", "extrinsics_ref", "intrinsics") and actual is not None:
                    actual, expected = json.loads(actual), json.loads(expected)
                if actual != expected:
                    raise ValueError("HDF5 camera source metadata mismatch: " + base + "/" + key)
            for key, dtype in (("frame_index", "int64"), ("control_step", "int64"),
                               ("time_s", "float64"), ("state_sha256", "utf8")):
                compare(base + "/" + key, [f[key] for f in frames], dtype)
            for frame in frames:
                state = source["state_trace"][frame["control_step"]]
                if abs(frame["time_s"] - state["time_s"]) > 1e-9 or frame["state_sha256"] != sha256_json(state):
                    raise ValueError("HDF5 capture source clock/state mismatch")
            raw_refs = [json.loads(r) for r in group["rgb_frame_refs"].asstr()[:]]
            if raw_refs != [f["rgb_ref"] for f in frames]:
                raise ValueError("HDF5 raw frame source reference mismatch: " + base)
            extrinsics = store.load(ArtifactRef.from_dict(camera["extrinsics_ref"]))["frames"]
            # Re-evaluated receipt checks these too; never silently collapse a
            # duplicate source step into the last pose via a dict comprehension.
            if (len(extrinsics) != len(camera["frames"])
                    or len({e["control_step"] for e in extrinsics}) != len(extrinsics)
                    or any(any(e.get(k) != f[k] for k in ("frame_index", "control_step", "time_s"))
                           for e, f in zip(extrinsics, camera["frames"]))):
                raise ValueError("HDF5 source extrinsics mapping mismatch")
            poses = {e["control_step"]: e["T_world_camera"] for e in extrinsics}
            compare(base + "/T_world_camera", [poses[f["control_step"]]["position_m"]
                + poses[f["control_step"]]["quaternion_xyzw"] for f in frames], "float64")
            intervals = [[a["control_step"], b["control_step"]] for a, b in zip(frames, frames[1:])]
            compare(base + "/action_interval_steps", np.asarray(intervals, dtype=np.int64).reshape(-1, 2), "int64")
            rgb = group["rgb"]
            if rgb.shape != (len(frames), calibration["height"], calibration["width"], 3) or rgb.dtype != np.uint8:
                raise ValueError("HDF5 RGB shape/dtype coverage mismatch: " + base)
            for i, frame in enumerate(frames):
                if not np.array_equal(rgb[i], decode_image(store, frame["rgb_ref"], "rgb", calibration)):
                    raise ValueError("HDF5 raw PNG pixel mismatch: " + base)
                count += 1
            if context_end == len(source["actions"]):
                # Independent online terminal: no periodic pixel substitution.
                from datafarm.adapters.export.quality_hdf5 import _terminal_source
                from datafarm.render.terminal_capture import observation_intervals
                row = _terminal_source(store, camera, source, episode_ref)
                terminal = group["terminal"]
                if group.attrs.get("terminal_coverage") != "complete":
                    raise ValueError("HDF5 independent terminal coverage missing")
                for key in ("state_sha256", "mode", "rgb_ref", "segmentation"):
                    expected = {"state_sha256": row["state_sha256"], "mode": "independent_online_terminal",
                                "rgb_ref": json.dumps(row["rgb_ref"]), "segmentation": json.dumps(row["segmentation"])}[key]
                    if terminal.attrs.get(key) != expected:
                        raise ValueError("HDF5 terminal metadata mismatch: " + key)
                for key, dtype in (("frame_index", "int64"), ("control_step", "int64"), ("time_s", "float64")):
                    compare(base + "/terminal/" + key, row[key], dtype)
                compare(base + "/terminal/T_world_camera", row["T_world_camera"]["position_m"]
                        + row["T_world_camera"]["quaternion_xyzw"], "float64")
                compare(base + "/terminal/rgb", decode_image(store, row["rgb_ref"], "rgb", calibration), "uint8")
                count += 1
                offset = frames[0]["control_step"]
                tail = observation_intervals([f["control_step"] - offset for f in frames], row["control_step"] - offset)
                for item in tail:
                    item["start_step"] += offset
                    item["end_step"] += offset
                for key in ("start_step", "end_step", "start_index", "end_index", "start_kind", "end_kind"):
                    compare(base + "/observation_intervals/" + key, [i[key] for i in tail],
                            "utf8" if key.endswith("kind") else "int64")
                for key, step_key in (("start_time_s", "start_step"), ("end_time_s", "end_step")):
                    compare(base + "/observation_intervals/" + key,
                            [source["state_trace"][i[step_key]]["time_s"] for i in tail], "float64")
            if "sync_group" in camera and camera["sync_group"] != (sync or None):
                raise ValueError("HDF5 capture/spec sync group mismatch")
            steps = [f["control_step"] for f in frames]
            times = [f["time_s"] for f in frames]
            if sync:
                previous = sync_clocks.get(sync)
                if previous is not None and (previous[0] != steps or any(
                        abs(a - b) > 1e-9 for a, b in zip(previous[1], times, strict=True))):
                    raise ValueError("HDF5 explicitly synchronized source clocks differ")
                sync_clocks[sync] = (steps, times)
            streams.append({"camera_id": camera["camera_id"], "variant_id": camera["variant_id"],
                "frames": len(frames), "first_step": steps[0], "last_step": steps[-1],
                "last_action_interval": ([tail[-1]["start_step"], tail[-1]["end_step"]]
                                         if context_end == len(source["actions"]) and tail else intervals[-1]),
                "sync_group": sync})
    return {"status": "READ_BACK", "sha256": sha256_file(path), "episode_ref": episode_ref,
            "quality_receipt_ref": receipt_ref, "capture_ref": capture_ref,
            "source_action_interval": [start, end], "source_context_interval": [context_start, context_end],
            "modalities": list(modalities), "camera_ids": [c["camera_id"] for c, _ in selected],
            "numeric_datasets": checked, "rgb_datasets": [f"frames/{c['camera_id']}/{c['variant_id']}/rgb" for c, _ in selected],
            "rgb_frames_compared_pixel_exact": count, "streams": streams,
            "scope": "source-bound online training-sample integrity only; independent task/GPU acceptance separate"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--binary-geometry-policy", type=Path,
                        help="explicit current binary geometry resource policy")
    parser.add_argument("--measurement-transport-policy", type=Path,
                        help="trusted explicit finite transport resource policy; never read from Episode")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--validate", type=Path)
    mode.add_argument("--execute", type=Path)
    mode.add_argument("--review", type=Path)
    parser.add_argument("--server-ready", type=Path)
    parser.add_argument("--dependency-exception-policy", type=Path,
                        help="explicit user-authorized named policy matching fresh environment audit")
    parser.add_argument("--rtx-child-timeout-s", type=int, default=RTX_CHILD_TIMEOUT_S,
                        help=f"bounded RTX worker wall budget in seconds (1-{MAX_RTX_CHILD_TIMEOUT_S}; default600)")
    parser.add_argument("--rtx-worker-binding", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    from datafarm.kernel.measurement_transport import read_policy, transport_scope
    from datafarm.kernel.measurement_geometry_codec import read_binary_geometry_policy, binary_geometry_scope
    with transport_scope(read_policy(args.measurement_transport_policy) if args.measurement_transport_policy else None):
        with binary_geometry_scope(read_binary_geometry_policy(args.binary_geometry_policy) if args.binary_geometry_policy else None):
            return _main_scoped(args, parser)


def _main_scoped(args, parser):
    if not 1 <= args.rtx_child_timeout_s <= MAX_RTX_CHILD_TIMEOUT_S:
        parser.error(f"--rtx-child-timeout-s must be in [1, {MAX_RTX_CHILD_TIMEOUT_S}]")
    if args.rtx_child_timeout_s != RTX_CHILD_TIMEOUT_S and not args.execute:
        parser.error("--rtx-child-timeout-s override requires --execute")
    if args.dependency_exception_policy and not args.execute:
        parser.error("dependency exceptions are valid only with --execute")
    if args.execute and args.server_ready is None:
        parser.error("--execute requires independent --server-ready; no execution until ready")
    if args.rtx_worker_binding is not None:
        if (not args.execute or not args.output.is_dir()
                or args.rtx_worker_binding.resolve() != (args.output / "rtx-process-binding.json").resolve()
                or not args.rtx_worker_binding.is_file()):
            parser.error("internal RTX worker requires exact parent binding and output")
    else:
        if args.output.exists():
            raise FileExistsError("fresh output directory required; retain prior attempts")
        args.output.mkdir(parents=True)
    if args.review:
        from datafarm.task.observation_quality import evaluate_observation_quality
        inputs = read_json(args.review)
        store = ArtifactStore(inputs.pop("store"))
        receipt = evaluate_observation_quality(store, **inputs)
        reference = store.put_json("observation-quality-receipt", receipt).to_dict()
        atomic_write_json(args.output / "quality-receipt.json", receipt)
        atomic_write_json(args.output / "quality-ref.json", {"quality_receipt_ref": reference,
            "execution": {"pid": os.getpid(), "source_sha256": sha256_file(__file__), "method": "separate_process"}})
        return 0
    config = read_json(args.validate or args.execute)
    if args.validate:
        resolve_inputs(config)
        atomic_write_json(args.output / "contract-validation.json", {"status": "CPU_CONTRACT_VALIDATED",
            "config_sha256": sha256_json(config), "isaac_gpu": "NOT EXECUTED", "dynamic_qualification": "NOT EXECUTED"})
        return 0
    ready = readiness(args.server_ready, args.dependency_exception_policy)
    report = execute_request(config, ready, args)
    if report.get("export", {}).get("status") == "BLOCKED":
        return 2
    outcome = report.get("recording", {})
    if outcome.get("execution_status") != "completed":
        return 2
    # Captured != admitted; gate-negative experiments are successfully collected
    # but never upgraded to PASS. Their verdict remains in the saved receipt.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
