"""Trusted composition root for request-bound full-scene recording (no task registry)."""
from __future__ import annotations
from copy import deepcopy
import importlib
from pathlib import Path
import re

from datafarm.adapters.sim.scene_runtime import load_scene, initialize
from datafarm.adapters.sim.scene_measurements import SceneMeasurements
from datafarm.entry.robot_control import bind_isaac_tcp_control
from datafarm.expert.episode import EpisodeRecorder, episode_identity
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import sha256_file, utc_now
from datafarm.task.request_profile import validate_task_payload


def _canonical_json_size(value):
    """Exact canonical UTF-8 size without joining whole-envelope str/bytes.

    Portable checks and JSON options match schema.canonical_json_bytes. Consume
    the entire input even when large: invalid tails must not become budget errors.
    Individual string tokens may still allocate; this is not a process-memory cap.
    """
    import json
    from datafarm.kernel.schema import SchemaError, _validate_portable_value
    _validate_portable_value(value)
    encoder = json.JSONEncoder(sort_keys=True, separators=(",", ":"),
                               ensure_ascii=False, allow_nan=False)
    size = 0
    try:
        for token in encoder.iterencode(value):
            for start in range(0, len(token), 65536):
                size += len(token[start:start + 65536].encode("utf-8"))
    except (TypeError, ValueError) as exc:
        raise SchemaError(f"value is not canonical JSON: {exc}") from exc
    return size


def _preserve_measurement_failure(store, measurement_capture, episode, error, *, capture=None):
    """Persist unsealed evidence before propagating a bind/export failure.

    No producer verdict is issued. File refs remain in the original store even if
    the Episode cannot be sealed. Do not retry export after export itself failed.
    """
    raw = capture if capture is not None else {
        "geometry_catalog": measurement_capture.geometry_catalog,
        "hard_substeps": measurement_capture.rows,
        "source_geometry": measurement_capture.source_geometry,
        "backend_identity": measurement_capture.backend_identity,
        "configured_substeps": measurement_capture.count,
        "unavailable_reason": measurement_capture.reason,
    }
    evidence = {"schema": "episode-measurement-failure/1", "status": "failed",
                "processing_stage": "measurement_binding" if capture is not None else "measurement_capture_or_export",
                "error_type": type(error).__name__, "capture": raw,
                "episode": episode, "binary_verified": False}
    diagnostics = getattr(error, "diagnostics", None)
    if diagnostics is not None:
        evidence["diagnostics"] = diagnostics
    return store.put_json("episode.measurement-binding-failure", evidence)


class SceneActions:
    """Narrow expert port, not the host, scene, store, Judge or reset authority."""
    def __init__(self, api, measurements, host):
        self._api, self._measurements, self._host = api, measurements, host
        self._results = []
        self._calls = []

    @property
    def results(self):
        return deepcopy(self._results)

    def _observe(self):
        if not self._host.healthy or self._host.step_outcome_unknown:
            raise ValueError("host requires requalification")
        return self._measurements.snapshot(self._host.control_step, self._host.dt_s)

    def _call(self, api, execute, *, motion, diagnostic=False):
        start = self._host.control_step if self._host is not None else 0
        result = error = None
        try:
            value = execute()
            if motion or diagnostic:
                result = deepcopy(value)
            if motion:
                self._results.append(result)
            return value
        except Exception as exc:
            error = _expert_failure_reason(exc)
            raise
        finally:
            end = self._host.control_step if self._host is not None else start
            # An uncertain physical step must not be represented by an old sample.
            if self._host is not None and self._host.step_outcome_unknown:
                end = None
            self._calls.append({
                "event": "primitive", "event_id": len(self._calls), "api": api,
                "start_step": start, "end_step": end,
                "call_id": result.get("call_id") if result is not None else None,
                "result": result, "error": error,
            })

    def observe(self):
        return self._call("observe", self._observe, motion=False)

    def capabilities(self):
        """Public capabilities of the tool bound for this rollout."""
        caps = self._api.capabilities()
        control = caps.get("tcp_control", {})
        tool = self._api.binding["semantics"]
        tcp, gripper = tool.get("tcp"), tool.get("gripper")
        healthy = bool(self._host.healthy and not self._host.step_outcome_unknown)
        return {
            "move_tcp": healthy and bool(caps["move_tcp"]),
            "move_gripper": healthy and bool(control) and caps["set_gripper"],
            "collision_checked_motion": False,
            "tcp_model_frame": tcp.get("model_frame") if tcp else None,
            "gripper_width_range_m": list(gripper["width_range_m"]) if gripper else None,
            "gripper_binary_commands": control.get("gripper_binary_commands") if healthy else None,
            "projection_camera_ids": self._measurements.projection_camera_ids()
            if healthy and self._measurements is not None else [],
            "control_dt_s": self._host.dt_s,
            "remaining_control_steps": control.get("remaining_control_steps"),
            "measured_speed_policy": control.get("execution_limits", {}).get("measured_speed_policy"),
            "speed_acceptance": control.get("speed_acceptance"),
        }

    def move_tcp(self, request):
        return self._call("move_tcp", lambda: self._api.move_tcp(request), motion=True)

    def move_gripper(self, request):
        return self._call("move_gripper", lambda: self._api.move_gripper(request), motion=True)

    def project_target(self, request):
        """Return image bounds at the current control step without advancing it."""
        return self._call("project_target", lambda: self._project_target(request), motion=False, diagnostic=True)

    def _project_target(self, request):
        if not self._host.healthy or self._host.step_outcome_unknown or self._measurements is None:
            from datafarm.simulation.tcp_control import ControlFault
            raise ControlFault("CAPABILITY_UNAVAILABLE")
        return self._measurements.project_target(request, self._host.control_step, self._host.dt_s)

    def report_budget_rejection(self, report):
        """Record an expert-reported decision about a motion it did not send."""
        if (
            not isinstance(report, dict) or set(report) != {"phase", "reason_code", "required", "available"}
            or not isinstance(report["phase"], str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,47}", report["phase"])
            or report["reason_code"] not in ("WALL_BUDGET", "STEP_BUDGET", "CALL_BUDGET")
            or any(type(report[key]) not in (int, float) or not 0 <= report[key] <= 1e9
                   for key in ("required", "available"))
            or report["required"] <= report["available"]
        ):
            from datafarm.simulation.tcp_control import ControlFault
            raise ControlFault("INVALID_ARGUMENT")
        return self._call(
            "report_budget_rejection",
            lambda: {**report, "status": "rejected", "source": "expert"},
            motion=False, diagnostic=True,
        )

    def trace(self, states):
        """Join the call intervals to the sealed Episode state clock."""
        rows = []
        for call in self._calls:
            start, end = call["start_step"], call["end_step"]
            rows.append({
                **deepcopy(call),
                "before": states[start] if start < len(states) else None,
                "after": states[end] if end is not None and end < len(states) else None,
            })
        return rows


def _expert_failure_reason(exc):
    """把执行期异常归类为 expert 责任或宿主责任；只输出固定原因码，不泄露 traceback。"""
    from datafarm.adapters.agent_harness.scene_execution import ExpertAuditRejected, ExpertRaised
    if isinstance(exc, ExpertRaised):
        return "EXPERT_EXCEPTION"
    if isinstance(exc, ExpertAuditRejected):
        return "EXPERT_AUDIT_REJECTED"
    from datafarm.simulation.tcp_control import ControlFault
    if isinstance(exc, ControlFault) and exc.code in ("INVALID_ARGUMENT", "UNKNOWN_FRAME"):
        # move_gripper 对非法请求直接抛出，而不是返回 rejected 结果；仍归 expert 责任。
        return exc.code
    text = str(exc)
    if isinstance(exc, TimeoutError) and text == "SCENE_EXPERT_TIMEOUT":
        return "EXPERT_WALL_BUDGET"
    if text.startswith("SCENE_EXPERT_") and text != "SCENE_EXPERT_ISOLATION_UNAVAILABLE":
        return "EXPERT_PROTOCOL_ERROR"
    return "RUNTIME_ERROR"


def record_scene_episode(*, store, task_ref, scene_ref, prepared, asset_roots,
                         api, simulation, scene, control_profile, runtime_ref, expert_ref,
                         attempt_id, reset, settle_steps, expert, max_bytes,
                         task_contract_ref=None, randomization=None, cancelled=None, contact_query=None, expert_executor=None, execution_runtime=None, primitive_trace=None, measurement_capture=None):
    """Use already initialized host resources and an explicitly supplied expert callable.

    Host must qualify reset/resources; Python attribute visibility is NOT an expert
    sandbox. A broker/OS boundary remains required for untrusted programs. This
    API neither launches a model nor certifies task success or replay.
    """
    if (callable(expert) == callable(expert_executor)) or api._tcp_motion_service is not None:
        raise ValueError("fresh API binding and explicit expert callable required")
    resolved = load_scene(store, scene_ref, prepared, asset_roots=asset_roots)
    task = store.load(ArtifactRef.from_dict(task_ref))
    payload = validate_task_payload(task["payload"])
    if payload["scene_id"] != resolved["graph"]["scene_id"]:
        raise ValueError("task is bound to a different scene")
    robot_node = next(n for n in resolved["graph"]["nodes"] if n["semantic_tag"] == "robot")
    from datafarm.adapters.sim.isaac_scene import entity
    if entity(scene, robot_node["node_id"]) is not api.robot:
        raise ValueError("API robot is not the bound scene entity")
    from datafarm.simulation.robot_binding import verify_binding
    verify_binding(api.binding)
    source = resolved["records"][robot_node["asset_id"]]
    urdfs = [f["artifact"]["sha256"] for f in source["files"] if f["format"] == "urdf"]
    if urdfs != [api.binding["descriptor"]["source_sha256"]]:
        raise ValueError("API descriptor is not bound to the A robot URDF")
    runtime = store.load(ArtifactRef.from_dict(runtime_ref))
    source_runtime = store.load(ArtifactRef.from_dict(resolved["graph"]["runtime_profile"]))
    if runtime != source_runtime or runtime.get("physics_dt_s") != simulation.get_physics_dt():
        raise ValueError("runtime differs from source scene or physics clock")
    expert_bytes = store.load_bytes(ArtifactRef.from_dict(expert_ref))
    import inspect
    if expert_executor is None and (not inspect.isfunction(expert) or Path(inspect.getfile(expert)).read_bytes() != expert_bytes):
        raise ValueError("expert callable must come from the exact pinned source file")
    if task["schema"] != "datafarm.task-ir" or task["artifact_id"] != payload["task_revision"] or scene_ref not in task["evidence"]:
        raise ValueError("task revision or scene digest mismatch")
    known = {n["node_id"] for n in resolved["graph"]["nodes"]}
    if any(r["node_id"] not in known for r in payload["roles"]):
        raise ValueError("task role is not in the bound scene")
    if len(task["predecessors"]) != 1 or task["predecessors"][0]["kind"] != "task-request":
        raise ValueError("one normalized request predecessor required")
    request_ref = task["predecessors"][0]
    from datafarm.task.request_profile import validate_request
    request = validate_request(store.load(ArtifactRef.from_dict(request_ref)))
    store.load_bytes(ArtifactRef.from_dict(request["original_request_ref"]))
    if request["request_id"] != payload["request_id"]:
        raise ValueError("request identity differs from task")
    if task_contract_ref is not None:
        from datafarm.judge.contract_binding import verify_contract
        verify_contract(store, task_contract_ref, task_ref=task_ref, scene_ref=scene_ref)
    from datafarm.kernel.identifiers import logical_id
    from datafarm.kernel.schema import canonical_json_bytes
    logical_id(attempt_id, label="attempt_id")
    if type(max_bytes) is not int or max_bytes <= 0:
        raise ValueError("recording byte cap required")
    canonical_json_bytes(randomization)
    if randomization not in (None, {}):
        raise ValueError("randomization application requires an independently bound source scene revision")
    from datafarm.simulation.tcp_control import ControlProfile
    validated_profile = ControlProfile.from_dict(control_profile) if isinstance(control_profile, dict) else control_profile
    if not isinstance(validated_profile, ControlProfile) or validated_profile.dt_s != simulation.get_physics_dt():
        raise ValueError("control profile must bind the physics clock")
    setup = {"episode_id": episode_identity(payload["task_id"], payload["task_revision"], attempt_id),
             "task_id": payload["task_id"], "task_revision": payload["task_revision"], "attempt_id": attempt_id,
             "request_ref": deepcopy(request_ref), "original_request_ref": deepcopy(request["original_request_ref"]),
             "task_ref": deepcopy(task_ref), "scene_ref": deepcopy(scene_ref), "asset_refs": resolved["asset_refs"],
             "runtime_ref": deepcopy(runtime_ref), "expert_ref": deepcopy(expert_ref),
             "task_contract_ref": deepcopy(task_contract_ref), "randomization": deepcopy(randomization),
             "control_dt_s": simulation.get_physics_dt(), "node_ids": [n["node_id"] for n in resolved["graph"]["nodes"]],
             "initialization": {"reset": "host_owned", "settle_steps": settle_steps, "state_restore": "unverified"}, "control_profile": control_profile.to_dict() if hasattr(control_profile, "to_dict") else deepcopy(control_profile),
             "source_sha256": {n: sha256_file(importlib.import_module(n).__file__) for n in
                  ("datafarm.entry.scene_rollout", "datafarm.adapters.sim.scene_runtime", "datafarm.render.plan",
                   "datafarm.adapters.sim.scene_measurements", "datafarm.adapters.sim.isaac_control",
                   "datafarm.adapters.sim.isaac_ik", "datafarm.entry.robot_control", "datafarm.simulation.isaac_robot",
                   "datafarm.adapters.sim.isaac_scene", "datafarm.adapters.sim.usd_assets",
                   "datafarm.simulation.tcp_control", "datafarm.expert.episode", "datafarm.ir.episode_state",
                   "datafarm.adapters.agent_harness.scene_execution", "datafarm.adapters.agent_harness.scene_worker",
                   "datafarm.adapters.sandbox.proot", "datafarm.adapters.sandbox.proot_exec",
                   "datafarm.adapters.sandbox.scene_runtime", "datafarm.adapters.sandbox.scene_proot", "datafarm.adapters.sandbox.model",
                   "datafarm.adapters.sandbox.registry", "datafarm.adapters.sandbox.bwrap",
                   "datafarm.adapters.sandbox.unshare", "datafarm.adapters.sandbox.jobwrapper")}}
    from datafarm.kernel.measurement_transport import binding
    setup.update(binding())
    if measurement_capture is not None:
        from datafarm.kernel.measurement_geometry_codec import binary_geometry_binding
        setup.update(binary_geometry_binding())
    if binding():
        setup["source_sha256"]["datafarm.kernel.measurement_transport"] = sha256_file(
            importlib.import_module("datafarm.kernel.measurement_transport").__file__)
    if execution_runtime is not None:
        if (not isinstance(execution_runtime,dict) or execution_runtime.get('mode') not in ('proot', 'process')
                or execution_runtime.get('security_boundary') is not False
                or execution_runtime.get('acknowledge_weak_isolation') is not True):
            raise ValueError('explicit weak execution metadata required')
        setup['execution_runtime'] = deepcopy(execution_runtime)
    profile = control_profile.to_dict() if hasattr(control_profile, "to_dict") else control_profile
    recorder = EpisodeRecorder(setup, max_steps=profile["max_total_control_steps"], max_bytes=max_bytes)
    measurements = SceneMeasurements(scene, resolved["graph"], resolved["records"], api, contact_query=contact_query, rejected_sink=recorder.rejected_measurement)
    measurements.solver_capture = measurement_capture
    if measurement_capture is not None:
        # Capture and Episode must publish to exactly the same artifact store.
        if measurement_capture.store is not store:
            if measurement_capture.geometry_catalog["entries"] or measurement_capture.rows:
                raise ValueError("measurement capture already contains evidence from another store")
            measurement_capture.store = store
        setup["source_sha256"]["datafarm.adapters.sim.newton_measurements"] = sha256_file(
            importlib.import_module("datafarm.adapters.sim.newton_measurements").__file__)
        setup["source_sha256"]["datafarm.kernel.episode_measurements"] = sha256_file(
            importlib.import_module("datafarm.kernel.episode_measurements").__file__)
        setup["source_sha256"]["datafarm.kernel.measurement_geometry_codec"] = sha256_file(
            importlib.import_module("datafarm.kernel.measurement_geometry_codec").__file__)
        recorder.setup["source_sha256"] = deepcopy(setup["source_sha256"])
    from datafarm.kernel.schema import canonical_json_bytes as encode_setup
    if len(encode_setup(setup)) > max_bytes:
        raise ValueError("episode setup exceeds byte cap")
    try:
        initialization = initialize(simulation, scene, resolved, reset=reset, settle_steps=settle_steps)
        recorder.setup["initialization"] = initialization
        recorder.initial(measurements.snapshot(0, simulation.get_physics_dt()))
        if measurement_capture is not None:
            measurement_capture.capture_source(resolved["graph"])
    except Exception as exc:
        failure = {"episode_id": setup["episode_id"], "task_ref": deepcopy(task_ref),
                   "scene_ref": deepcopy(scene_ref), "reason_code": "INITIALIZATION_OR_STATE_ERROR",
                   "source_sha256": setup["source_sha256"], "trace_complete": False}
        if recorder.rejected_measurements:
            import json
            raw = json.dumps(recorder.rejected_measurements, ensure_ascii=False, allow_nan=True).encode("utf-8")
            failure["raw_failure_ref"] = store.put_bytes("episode.rejected-measurements", raw,
                media_type="application/vnd.datafarm.raw-measurements+json").to_dict()
        if measurement_capture is not None:
            failure["measurement_failure_ref"] = _preserve_measurement_failure(
                store, measurement_capture, None, exc).to_dict()
        reference = store.put_json("episode.initialization-failure", failure)
        return {"episode_ref": None, "failure_ref": reference.to_dict(), "episode_id": setup["episode_id"],
                "execution_status": "error", "reason_code": failure["reason_code"],
                "trace_complete": False, "task_success": None,
                "judgement": "unverified", "action_replay": "unverified"}
    frame_ids = {f["frame_id"] for f in resolved["graph"]["frames"]} | set(setup["node_ids"])
    if any(role["frame_id"] not in frame_ids for role in payload["roles"]):
        raise ValueError("task role frame not bound to scene")
    frames = {name: (lambda n=name: measurements.resolve_frame(n, service.host.control_step, service.host.dt_s))
              for name in frame_ids if name != "world"}
    status, reason = "error", "RUNTIME_BINDING_ERROR"
    actions = None
    try:
        service = bind_isaac_tcp_control(api, simulation, control_profile, frame_resolvers=frames,
            scene=scene, measurements=measurements, recorder=recorder,
            event_sink=recorder.event, cancelled=cancelled)
        actions = SceneActions(api, measurements, service.host)
        status, reason = "completed", "EXPERT_RETURNED"
        expert_executor(actions, expert_bytes) if expert_executor is not None else expert(actions)
        # blocked 仅表示夹爪停滞。开发阶段由 CaP 自检判断任务结果。
        unsuccessful = next((v for v in actions.results if v["status"] not in ("completed", "blocked")), None)
        if unsuccessful is not None:
            status = unsuccessful["status"] if unsuccessful["status"] in ("error", "aborted", "timeout") else "failed"
            reason = unsuccessful["reason_code"]
        if service.host.step_outcome_unknown or not service.host.healthy:
            status, reason = "error", "HOST_REQUALIFICATION_REQUIRED"
        elif cancelled is not None and service.host.cancelled():
            status, reason = "aborted", "CANCELLED"
    except TimeoutError:
        status, reason = "timeout", "EXPERT_WALL_BUDGET"
        if actions is not None and (service.host.step_outcome_unknown or not service.host.healthy):
            status, reason = "error", "HOST_REQUALIFICATION_REQUIRED"
    except Exception as exc:
        status, reason = "error", _expert_failure_reason(exc) if actions is not None else "RUNTIME_BINDING_ERROR"
        # Private traceback data must not enter portable evidence.
    try:
        recorder.event({"kind": "expert_execution_end", "primitive_results": actions.results if actions is not None else [],
                        "status": status, "reason_code": reason})
    except ValueError:
        status, reason = "error", "RECORDING_BUDGET_EXHAUSTED"
    result = recorder.finish(status, reason)
    if recorder.rejected_measurements:
        import json
        raw = json.dumps(recorder.rejected_measurements, ensure_ascii=False, allow_nan=True).encode("utf-8")
        result["raw_failure_ref"] = store.put_bytes("episode.rejected-measurements", raw,
            media_type="application/vnd.datafarm.raw-measurements+json").to_dict()
    if measurement_capture is not None:
        from datafarm.kernel.episode_measurements import bind_measurements
        capture = None
        try:
            capture = measurement_capture.export(result)
            result["episode_measurements"] = bind_measurements(result, capture, store=store)
        except Exception as exc:
            failure_ref = _preserve_measurement_failure(store, measurement_capture, result, exc, capture=capture)
            raise ValueError("measured Episode binding failed; evidence sha256=" + failure_ref.sha256) from exc
        if _canonical_json_size(result) > max_bytes + 65536:
            # Preserve the newly measured evidence even when it cannot be admitted
            # as a budget-compliant Episode; do not drop raw failure measurements.
            failure_ref = store.put_json("episode.measurement-budget-failure", result)
            raise ValueError("measured Episode seal byte budget exhausted; evidence sha256=" + failure_ref.sha256)
    reference = store.put_document(recorder.document(result, created_at=utc_now()))
    if primitive_trace is not None:
        states = result["state_trace"]
        primitive_trace.extend(actions.trace(states) if actions is not None else [])
        if not primitive_trace:
            primitive_trace.append({"event": "episode_boundary", "before": states[0], "after": states[-1]})
    return {"episode_ref": reference.to_dict(), "episode_id": setup["episode_id"],
            "execution_status": status, "reason_code": reason,
            "trace_complete": result["termination"]["trace_complete"],
            "task_success": None, "judgement": "unverified", "action_replay": "unverified"}
