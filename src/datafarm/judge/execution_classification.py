"""Host-only source-bound classification beside, never inside, judge-result/1.

This is not a generator entry point or a CaP self-check. The composition root
verifies the freeze, capture implementation and store references before calling
this pure policy. Fixture calls do not establish host authenticity.
"""
from copy import deepcopy
import math

from datafarm.kernel.io import sha256_json
from datafarm.kernel.schema import canonical_json_bytes, validate_ref
from .episode_input import project_episode, validate_input
from .protocol import validate_result

PROFILE = "datafarm.judge-execution-classification/1"
REFS = {"episode_ref": "episode-ir", "contract_ref": "judge-episode-contract",
        "raw_result_ref": "judge-raw-result", "runtime_ref": "sim.runtime-profile",
        "scene_ref": "ir.scene-graph", "task_ref": "task-ir", "expert_ref": "expert"}
COMMAND_LIMITS = {"linear_speed_m_s": ("max_linear_speed_m_s", "m/s"),
                  "angular_speed_rad_s": ("max_angular_speed_rad_s", "rad/s"),
                  "position_tolerance_m": ("position_tolerance_m", "m"),
                  "orientation_tolerance_rad": ("orientation_tolerance_rad", "rad"),
                  "max_wall_time_s": ("max_wall_time_s", "s")}
INTERNAL_REASONS = frozenset({"CONTROL_ERROR", "GRIPPER_CONTROL_ERROR", "RUNTIME_ERROR",
    "SIMULATION_ERROR", "NONFINITE_STATE", "EVENT_SINK_ERROR", "HOST_REQUALIFICATION_REQUIRED",
    "CONTROL_SPEED_UNACHIEVABLE", "CONTROL_POSITION_UNACHIEVABLE",
    "CONTROL_PREDICTION_NUMERICAL_ERROR"})
PREDICTION_REASONS = frozenset({"CONTROL_SPEED_UNACHIEVABLE",
    "CONTROL_POSITION_UNACHIEVABLE", "CONTROL_PREDICTION_NUMERICAL_ERROR"})


def validate_binding(binding):
    if not isinstance(binding, dict) or set(binding) != set(REFS) | {
            "freeze_sha256", "classifier_sha256", "control_profile_sha256"}:
        raise ValueError("exact classification source binding required")
    for key, kind in REFS.items():
        validate_ref(binding[key], key)
        if binding[key]["kind"] != kind:
            raise ValueError("classification reference kind differs: " + key)
    from datafarm.kernel.io import is_sha256
    if any(not is_sha256(binding[k]) for k in
           ("freeze_sha256", "classifier_sha256", "control_profile_sha256")):
        raise ValueError("classification source digest required")


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _command_violation(event, profile, action_count):
    parameter = event.get("parameter")
    if parameter not in COMMAND_LIMITS:
        raise ValueError("unsupported command violation parameter")
    field, unit = COMMAND_LIMITS[parameter]
    commanded, limit = event.get("commanded"), event.get("frozen_limit")
    request = event.get("raw_request")
    step = event.get("control_step")
    if (event.get("origin") != "host_request_validation" or event.get("unit") != unit
            or type(step) is not int or not 0 <= step <= action_count
            or not isinstance(request, dict) or request.get(parameter) != commanded
            or not _number(commanded) or not _number(limit) or limit <= 0
            or profile.get(field) != limit or not commanded > limit):
        raise ValueError("command violation differs from raw request/frozen host limit")


def classify_episode(payload, runtime, contract, raw_result, binding, *,
                     capture_verified=False, require_images=False, image_review=None):
    """Pure host policy; only contract_binding establishes capture_verified.

    A valid reference and hash bind bytes, not their author. Do not expose this
    function or the capture_verified switch to an untrusted producer.
    """
    validate_binding(binding)
    if type(require_images) is not bool or type(capture_verified) is not bool:
        raise ValueError("explicit classification scope/authority required")
    canonical_json_bytes(raw_result)
    evidence = [{"reference": deepcopy(binding["episode_ref"]), "location": ["payload"]},
                {"reference": deepcopy(binding["raw_result_ref"]), "location": []},
                {"reference": deepcopy(binding["contract_ref"]), "location": []},
                {"reference": deepcopy(binding["runtime_ref"]), "location": ["control_profile"]}]
    task_class, reason = "INVALID", "EVIDENCE_UNAVAILABLE"
    status = payload.get("termination", {}).get("status")
    profile = runtime.get("control_profile")
    try:
        projected = project_episode(payload)
        validate_input(projected, contract)
        setup = payload["setup"]
        if any(setup[k] != binding[k] for k in
               ("task_ref", "scene_ref", "runtime_ref", "expert_ref")):
            raise ValueError("Episode classification references differ")
        if setup.get("task_contract_ref") != binding["contract_ref"]:
            raise ValueError("Episode classification contract differs")
        if (not isinstance(profile, dict) or setup.get("control_profile") != profile
                or sha256_json(profile) != binding["control_profile_sha256"]):
            raise ValueError("frozen control profile differs")
        if sha256_json(raw_result) != binding["raw_result_ref"]["sha256"]:
            raise ValueError("raw JudgeResult digest differs")
        if raw_result.get("schema_version") != "judge-result/1":
            raise ValueError("raw JudgeResult version differs")
        outcome, success = raw_result.get("outcome"), raw_result.get("success")
        if outcome not in ("success", "failure", "error", "aborted"):
            raise ValueError("raw JudgeResult outcome differs")
        if outcome in ("error", "aborted") and success is not None:
            raise ValueError("unscored raw JudgeResult must retain null")
        if (outcome == "aborted") != (status == "aborted"):
            raise ValueError("raw abort differs from Episode")
        command_events = [(i, e) for i, e in enumerate(payload["events"])
                          if isinstance(e, dict) and e.get("kind") == "command_limit_violation"]
        if command_events:
            if not capture_verified:
                raise ValueError("command event capture authority unavailable")
            for index, event in command_events:
                _command_violation(event, profile, len(payload["actions"]))
                evidence.append({"reference": deepcopy(binding["episode_ref"]),
                                 "location": ["payload", "events", index]})
            task_class, reason = "FAIL", "HOST_COMMAND_LIMIT_VIOLATION"
        elif outcome in ("success", "failure"):
            if status != "completed" or payload["termination"]["trace_complete"] is not True:
                raise ValueError("task verdict requires complete completed Episode")
            checked = validate_result(raw_result, contract)
            task_class = "PASS" if checked["success"] else "FAIL"
            reason = checked["reason_code"]
        elif status == "completed":
            preds = raw_result.get("predicate_results")
            if preds:
                validate_result(raw_result, contract)
                task_class, reason = "INVALID", "JUDGE_REQUIRED_EVIDENCE_UNAVAILABLE"
            else:
                task_class, reason = "ERROR", "JUDGE_EXECUTION_ERROR"
        elif capture_verified:
            terminal_reason = payload["termination"]["reason_code"]
            expected_code = "EXECUTION_" + status.upper() + ":" + terminal_reason[:120]
            if status != "aborted" and raw_result.get("reason_code") != expected_code:
                raise ValueError("raw execution reason differs from Episode")
            # A host capture of a measured controller guard is not proof of an
            # illegal command or of a frozen physical task predicate violation.
            witnesses = []
            for index, event in enumerate(payload["events"]):
                if not isinstance(event, dict):
                    continue
                step = event.get("control_step")
                if type(step) is not int or not 0 <= step <= len(payload["actions"]):
                    continue
                if (terminal_reason in PREDICTION_REASONS
                        and event.get("kind") == "control_prediction_rejected"
                        and event.get("cause") == "controller_dynamic_response"
                        # This precheck rejects the next cycle without applying
                        # an input: its step must be the actual capture tail.
                        and step == len(payload["actions"])
                        and (terminal_reason == "CONTROL_SPEED_UNACHIEVABLE"
                             or terminal_reason == "CONTROL_POSITION_UNACHIEVABLE"
                             and "POSITION_UNSAFE" in event.get("rejection_causes", [])
                             or terminal_reason == "CONTROL_PREDICTION_NUMERICAL_ERROR"
                             and any(c in event.get("rejection_causes", [])
                                     for c in ("NONFINITE_STATE", "SIMULATION_WARNING")))
                        and isinstance(event.get("trials"), list) and event["trials"]
                        and all(isinstance(t, dict) and t.get("acceptable") is False
                                for t in event["trials"])):
                    witnesses.append(index)
                if terminal_reason == "SPEED_LIMIT" and event.get("kind") == "measured_speed_limit":
                    if event.get("component") == "tcp_displacement":
                        pairs = [(event.get("linear_speed_m_s"), event.get("linear_limit_m_s")),
                                 (event.get("angular_speed_rad_s"), event.get("angular_limit_rad_s"))]
                    else:
                        pairs = [(event.get("measured"), event.get("limit"))]
                    if any(_number(v) and _number(lim) and lim > 0 and v > lim + 1e-6
                           for v, lim in pairs):
                        witnesses.append(index)
            if witnesses:
                task_class, reason = "ERROR", "HOST_CONTROLLER_EXECUTION_ERROR:" + terminal_reason
                evidence.extend({"reference": deepcopy(binding["episode_ref"]),
                                 "location": ["payload", "events", i]} for i in witnesses)
            elif terminal_reason in INTERNAL_REASONS and terminal_reason not in PREDICTION_REASONS:
                task_class, reason = "ERROR", "HOST_INTERNAL_EXECUTION_ERROR:" + terminal_reason
            else:
                reason = "INTERRUPTED_OR_UNATTRIBUTED_EXECUTION:" + str(terminal_reason)
    except (ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
        task_class, reason = "INVALID", "INVALID_EVIDENCE:" + str(exc)[:300]

    task_reason = reason
    capture_class, capture_reason = "NOT_EVALUATED", "IMAGES_NOT_REQUESTED"
    image_ref = None
    if require_images:
        capture_class = "INVALID"
        try:
            if not isinstance(image_review, dict) or set(image_review) != {"reference", "review"}:
                raise ValueError("image review missing")
            image_ref = image_review["reference"]
            validate_ref(image_ref, "image_review_ref")
            review = image_review["review"]
            if (image_ref["kind"] != "judge-image-alignment-review" or sha256_json(review) != image_ref["sha256"]
                    or review.get("schema") != "datafarm.judge-image-alignment-review/1"
                    or review.get("episode_ref") != binding["episode_ref"]):
                raise ValueError("image review source differs")
            checks = review.get("checks")
            if (not isinstance(checks, dict) or set(checks) != {"full_coverage", "aligned", "source_bound"}
                    or any(type(v) is not bool for v in checks.values())
                    or review.get("verdict") not in ("PASS", "FAIL", "ERROR", "INVALID")
                    or not isinstance(review.get("reason_code"), str) or not review["reason_code"]):
                raise ValueError("invalid image review")
            capture_class, capture_reason = review["verdict"], review["reason_code"]
            if capture_class == "PASS" and not all(checks.values()):
                raise ValueError("image PASS contradicts checks")
            if capture_class == "FAIL" and all(checks.values()):
                raise ValueError("image FAIL has no failed check")
            evidence.append({"reference": deepcopy(image_ref), "location": []})
        except (ValueError, TypeError, KeyError, AttributeError) as exc:
            capture_class, capture_reason = "INVALID", "INVALID_IMAGE_EVIDENCE:" + str(exc)[:300]
    # Task FAIL remains visible even if image delivery is INVALID. The overall
    # classification concerns the explicitly requested delivery scope, not SR.
    overall = task_class
    if require_images and capture_class != "PASS" and task_class == "PASS":
        overall = capture_class
        reason = "IMAGE_EVIDENCE_" + capture_class
    value = {"schema": PROFILE, "classification": overall, "task_classification": task_class,
             "capture_classification": capture_class, "reason_code": reason,
             "task_reason_code": task_reason, "capture_reason_code": capture_reason,
             "source_binding": deepcopy(binding), "execution_status": status,
             "capture_verified": capture_verified, "scope": "image_state_action" if require_images else "state_action",
             "image_review_ref": deepcopy(image_ref), "evidence": evidence,
             "raw_result_sha256": sha256_json(raw_result)}
    canonical_json_bytes(value)
    return value
