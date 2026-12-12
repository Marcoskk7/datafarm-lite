"""通用 TCP 微分控制契约；不导入仿真器、不持有隐藏任务或判定器。"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
import math
import time
from typing import Mapping
from uuid import uuid4

from .robot_binding import BindingError, digest, finite, gripper_target, validate_targets, verify_binding

PROFILE_SCHEMA = "tcp-control-profile/1"
REQUEST_SCHEMA = "tcp-motion-request/1"
RESULT_SCHEMA = "tcp-motion-result/1"
BINARY_GRIPPER_OPEN_MARGIN_M = 0.0001


class ControlFault(BindingError):
    """可公开的控制错误码；不把后端 traceback、文件或宿主信息暴露给策略。"""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def number(value, *, positive=False):
    value = finite(value)
    if value < 0 or (positive and value == 0):
        raise BindingError("Expected a positive/nonnegative control value")
    return value


def integer(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise BindingError("Expected a positive integer budget")
    return value


def pose(value):
    if not isinstance(value, Mapping) or set(value) != {"frame_id", "position_m", "quaternion_xyzw"}:
        raise ControlFault("INVALID_ARGUMENT")
    frame = value["frame_id"]
    if not isinstance(frame, str) or not frame:
        raise ControlFault("INVALID_ARGUMENT")
    try:
        p, q = list(value["position_m"]), list(value["quaternion_xyzw"])
        if len(p) != 3 or len(q) != 4:
            raise ValueError()
        p, q = [finite(x) for x in p], [finite(x) for x in q]
        if not math.isclose(math.hypot(*q), 1.0, rel_tol=0, abs_tol=1e-6):
            raise ValueError()
    except (ValueError, TypeError):
        raise ControlFault("INVALID_ARGUMENT") from None
    return dict(frame_id=frame, position_m=p, quaternion_xyzw=q)


def pose_error(current, target):
    dp = math.dist(current["position_m"], target["position_m"])
    # q 和 -q 表示同一旋转；先限制舍入误差，再取最短旋转角。
    a, b = current["quaternion_xyzw"], target["quaternion_xyzw"]
    dot = abs(sum(x*y for x, y in zip(a, b))) / (math.hypot(*a)*math.hypot(*b))
    return dp, 2*math.acos(min(1.0, dot))


def bounded_reference(current, target, linear_step, angular_step, mode):
    distance, angle = pose_error(current, target)
    fraction = min(1.0, linear_step/distance) if distance else 1.0
    pos = [x+fraction*(y-x) for x, y in zip(current["position_m"], target["position_m"])]
    a, b = current["quaternion_xyzw"], target["quaternion_xyzw"]
    if sum(x*y for x, y in zip(a, b)) < 0:
        b = [-x for x in b]
    if mode == "position":
        quat = a[:]
    else:
        f = min(1.0, angular_step/angle) if angle else 1.0
        half = angle/2
        if half < 1e-7:
            quat = [(1-f)*x+f*y for x, y in zip(a, b)]
        else:
            quat = [(math.sin((1-f)*half)*x+math.sin(f*half)*y)/math.sin(half)
                    for x, y in zip(a, b)]
        norm = math.hypot(*quat)
        quat = [x/norm for x in quat]
    return dict(frame_id="world", position_m=pos, quaternion_xyzw=quat)


@dataclass(frozen=True)
class ControlProfile:
    """宿主显式给定的最大速度、容差和预算，不从测试任务推断全局默认值。"""

    dt_s: float
    bandwidth_s_inv: float
    damping: float
    max_linear_speed_m_s: float
    max_angular_speed_rad_s: float
    joint_speed_limits: dict[str, float]
    position_tolerance_m: float
    orientation_tolerance_rad: float
    settle_steps: int
    max_control_steps: int
    max_total_control_steps: int
    max_calls: int
    max_wall_time_s: float
    reference_speed_fraction: float = 1.0
    joint_limit_avoidance_gain: float = 0.0
    joint_limit_margin: float = 0.0
    measured_speed_policy: str = "reject"
    gripper_stall_width_m: float = 1e-5
    measured_joint_position_slop: float = 0.0
    continue_vertical_reference: bool = False

    def __post_init__(self):
        for field in ("dt_s", "bandwidth_s_inv", "damping", "max_linear_speed_m_s",
                      "max_angular_speed_rad_s", "position_tolerance_m",
                      "orientation_tolerance_rad", "max_wall_time_s"):
            number(getattr(self, field), positive=True)
        for field in ("settle_steps", "max_control_steps", "max_total_control_steps", "max_calls"):
            integer(getattr(self, field))
        if self.settle_steps > self.max_control_steps or self.max_control_steps > self.max_total_control_steps:
            raise BindingError("Inconsistent control budgets")
        fraction = number(self.reference_speed_fraction, positive=True)
        if fraction > 1:
            raise BindingError("Reference speed fraction must be in (0, 1]")
        number(self.joint_limit_avoidance_gain); number(self.joint_limit_margin)
        if self.measured_speed_policy not in ("reject", "report"):
            raise BindingError("Measured speed policy must be reject or explicit diagnostic report")
        number(self.gripper_stall_width_m, positive=True)
        if number(self.measured_joint_position_slop) > 1e-6:
            raise BindingError("Measured joint position slop exceeds the numerical tolerance cap")
        if type(self.continue_vertical_reference) is not bool:
            raise BindingError("Vertical reference continuity must be a boolean")
        speeds = self.joint_speed_limits
        if not isinstance(speeds, dict) or not speeds or not all(isinstance(n, str) and n for n in speeds):
            raise BindingError("Expected named joint speed limits")
        object.__setattr__(self, "joint_speed_limits", {n: number(v, positive=True) for n, v in speeds.items()})

    def to_dict(self):
        return dict(schema_version=PROFILE_SCHEMA, **asdict(self))

    @classmethod
    def from_dict(cls, value):
        value = deepcopy(value)
        if not isinstance(value, dict) or value.pop("schema_version", None) != PROFILE_SCHEMA:
            raise BindingError("Unsupported control profile version")
        try:
            return cls(**value)
        except TypeError:
            raise BindingError("Invalid control profile fields") from None


class TCPMotionService:
    """串行有界运动服务；IK 只建议目标，只有注入的宿主可以推进物理。"""

    def __init__(self, binding, backend, host, profile: ControlProfile):
        verify_binding(binding)
        self.binding, self.backend, self.host, self.profile = binding, backend, host, profile
        self._profile_hash = digest(profile.to_dict())
        self._backend_hash = digest(backend.manifest)
        self.binding_sha256 = binding["binding_sha256"]
        self.joint_names = tuple(backend.joint_names)
        if set(profile.joint_speed_limits) != set(self.joint_names):
            raise BindingError("Control profile must name exactly the selected chain joints")
        self._joint_speeds = {
            n: min(profile.joint_speed_limits[n], backend.joint_speed_limits[n]) for n in self.joint_names
        }
        self.calls = self.total_steps = 0
        self._moving = False
        self._completed_tcp = None

    def capabilities(self):
        verify_binding(self.binding)
        if (digest(self.profile.to_dict()) != self._profile_hash
                or digest(self.backend.manifest) != self._backend_hash):
            raise BindingError("Control profile/backend identity was modified")
        healthy = getattr(self.host, "healthy", True)
        gripper = self.binding["semantics"].get("gripper")
        binary_commands = (
            {"0": "close", "1": "open"}
            if healthy and gripper and gripper["master_joint"] in self.binding.get("position_driven_joints", ())
            else None
        )
        return dict(move_tcp=healthy, modes=["position", "pose"], collision_checked_motion=False,
                    gripper_binary_commands=binary_commands,
                    backend=self.backend.manifest.get("backend", "isaaclab_newton_differential_ik"),
                    control_binding=deepcopy(self.backend.manifest),
                    remaining_calls=max(0, self.profile.max_calls-self.calls),
                    remaining_control_steps=max(0, self.profile.max_total_control_steps-self.total_steps),
                    execution_limits=self.profile.to_dict(),
                    speed_acceptance="unverified" if self.profile.measured_speed_policy == "report" else "not_evaluated")

    def _request(self, value):
        if not isinstance(value, dict):
            raise ControlFault("INVALID_ARGUMENT")
        allowed = {"schema_version", "target_pose", "mode", "max_control_steps", "settle_steps",
                   "linear_speed_m_s", "angular_speed_rad_s", "joint_speed_limits",
                   "position_tolerance_m", "orientation_tolerance_rad", "max_wall_time_s",
                   "require_collision_checked", "gripper"}
        if set(value)-allowed or value.get("schema_version", REQUEST_SCHEMA) != REQUEST_SCHEMA:
            raise ControlFault("INVALID_ARGUMENT")
        cfg = self.profile
        r = deepcopy(value)
        r["schema_version"] = REQUEST_SCHEMA
        if "gripper" in r:
            grip = r["gripper"]
            if isinstance(grip, dict) and set(grip) == {"width_m"}:
                r["gripper"]["width_m"] = number(grip["width_m"])
            elif type(grip) is not int or grip not in (0, 1):
                raise ControlFault("INVALID_ARGUMENT")
        r["target_pose"] = pose(r.get("target_pose"))
        r.setdefault("mode", "pose")
        if r["mode"] not in ("position", "pose"):
            raise ControlFault("INVALID_ARGUMENT")
        collision = r.get("require_collision_checked", False)
        if not isinstance(collision, bool):
            raise ControlFault("INVALID_ARGUMENT")
        if collision:
            raise ControlFault("CAPABILITY_UNAVAILABLE")
        limits = {"linear_speed_m_s": cfg.max_linear_speed_m_s,
                  "angular_speed_rad_s": cfg.max_angular_speed_rad_s,
                  "position_tolerance_m": cfg.position_tolerance_m,
                  "orientation_tolerance_rad": cfg.orientation_tolerance_rad,
                  "max_wall_time_s": cfg.max_wall_time_s}
        for k, maximum in limits.items():
            r[k] = number(r.get(k, maximum), positive=True)
            if r[k] > maximum:
                self.host.emit(dict(kind='command_limit_violation', control_step=self.host.control_step,
                                    parameter=k, commanded=r[k], frozen_limit=maximum,
                                    origin='host_request_validation', raw_request=deepcopy(value),
                                    unit={'linear_speed_m_s':'m/s', 'angular_speed_rad_s':'rad/s',
                                          'position_tolerance_m':'m', 'orientation_tolerance_rad':'rad',
                                          'max_wall_time_s':'s'}[k]))
                raise ControlFault("INVALID_ARGUMENT")
        r["max_control_steps"] = integer(r.get("max_control_steps", cfg.max_control_steps))
        r["settle_steps"] = integer(r.get("settle_steps", cfg.settle_steps))
        if not cfg.settle_steps <= r["settle_steps"] <= r["max_control_steps"] <= cfg.max_control_steps:
            raise ControlFault("INVALID_ARGUMENT")
        speeds = r.get("joint_speed_limits", {})
        if not isinstance(speeds, dict) or set(speeds)-set(self.joint_names):
            raise ControlFault("INVALID_ARGUMENT")
        r["joint_speed_limits"] = {n: number(speeds.get(n, v), positive=True) for n, v in self._joint_speeds.items()}
        if any(r["joint_speed_limits"][n] > v for n, v in self._joint_speeds.items()):
            raise ControlFault("INVALID_ARGUMENT")
        return r

    def _state(self, value, speeds):
        if not isinstance(value, dict):
            raise ControlFault("ASSET_MISMATCH")
        if (value.get("joint_names") != self.binding["joint_names"]
                or len(value.get("q", [])) != len(self.binding["joint_names"])
                or len(value.get("dq", [])) != len(self.binding["joint_names"])):
            raise ControlFault("ASSET_MISMATCH")
        try:
            for x in value["q"] + value["dq"]:
                finite(x)
            p = pose(value["tcp"])
        except (KeyError, TypeError, ValueError):
            raise ControlFault("NONFINITE_STATE") from None
        if p["frame_id"] != "world":
            raise ControlFault("ASSET_MISMATCH")
        runtime_speeds = self.binding.get("runtime_parameters", {}).get("joint_velocity_limits")
        # Collect without mutating readback or changing the original fault ordering:
        # an earlier joint's speed fault still precedes the first position fault.
        # At that position fault, emit every violation so master cannot hide followers.
        position_violations = []
        for name in self.binding["joint_names"]:
            i = self.binding["joint_index"][name]
            limits = self.binding["effective_position_limits"][name]
            slop = self.profile.measured_joint_position_slop
            measured_position = value["q"][i]
            if limits is not None and not limits[0] - slop <= measured_position <= limits[1] + slop:
                position_violations.append(dict(
                    kind="measured_joint_position_limit", control_step=self.host.control_step,
                    joint=name, measured=measured_position, lower_limit=limits[0],
                    upper_limit=limits[1], measured_slop=slop))
        for name in self.binding["joint_names"]:
            i = self.binding["joint_index"][name]
            limits = self.binding["effective_position_limits"][name]
            slop = self.profile.measured_joint_position_slop
            measured_position = value["q"][i]
            if limits is not None and not limits[0] - slop <= measured_position <= limits[1] + slop:
                for violation in position_violations:
                    self.host.emit(violation)
                raise ControlFault("JOINT_LIMIT")
            maximum = speeds.get(name)
            if maximum is None and runtime_speeds is not None:
                maximum = runtime_speeds[i]
            if maximum is not None and abs(value["dq"][i]) > maximum+1e-6:
                self._speed_fault("joint_velocity", joint=name, measured=abs(value["dq"][i]), limit=maximum)
        return value

    def _speed_fault(self, component, **evidence):
        """Report-only is a host diagnostic choice, never a target/state mutation."""
        self.host.emit(dict(kind="measured_speed_limit", control_step=self.host.control_step,
                            component=component, measured_speed_policy=self.profile.measured_speed_policy,
                            speed_acceptance="unverified", **evidence))
        if self.profile.measured_speed_policy == "reject":
            raise ControlFault("SPEED_LIMIT")

    def _gripper_request(self, command):
        if isinstance(command, dict):
            width = command["width_m"]
        else:
            minimum, maximum = self.binding["semantics"]["gripper"]["width_range_m"]
            width = max(minimum, maximum - BINARY_GRIPPER_OPEN_MARGIN_M) if command == 1 else minimum
        cfg = self.profile
        return {
            "schema_version": "gripper-motion-request/1",
            "width_m": width,
            "speed_m_s": min(0.02, cfg.max_linear_speed_m_s),
            "tolerance_m": min(0.001, cfg.position_tolerance_m),
            "settle_steps": cfg.settle_steps,
            "max_control_steps": cfg.max_control_steps,
        }

    def _gripper_joint_speed(self, name):
        descriptor = next(j for j in self.binding["descriptor"]["joints"] if j["name"] == name)
        limit = descriptor["limits"]["velocity"]
        return min(limit, self.host.joint_speed_limit(name), self.profile.joint_speed_limits.get(name, limit))

    def _check_gripper_speed(self, name, previous, current, max_joint_speed, width_speed):
        joint_speed = abs(current["dq"][self.binding["joint_index"][name]])
        if joint_speed > max_joint_speed + 1e-6:
            self._speed_fault("gripper_master_velocity", measured=joint_speed, limit=max_joint_speed)
        displacement = abs(current["gripper"]["width_m"] - previous["gripper"]["width_m"])
        if displacement > width_speed * self.profile.dt_s + 1e-6:
            self._speed_fault("gripper_width_velocity", measured=displacement / self.profile.dt_s, limit=width_speed)

    def _gripper_stalled(self, name, state, after, width_speed, joint_speed):
        width_change = abs(after["gripper"]["width_m"] - state["gripper"]["width_m"])
        noise_floor = max(self.profile.gripper_stall_width_m, 0.05 * width_speed * self.profile.dt_s)
        return width_change <= noise_floor and abs(after["dq"][self.binding["joint_index"][name]]) <= 0.05 * joint_speed

    def _targets(self, proposed, state, previous, speeds):
        if not isinstance(proposed, dict) or set(proposed) != set(self.joint_names):
            raise ControlFault("IK_OUTPUT_ERROR")
        try:
            proposed = validate_targets(self.binding, proposed)
        except BindingError:
            raise ControlFault("IK_OUTPUT_ERROR") from None
        applied, limited = {}, []
        for name, q in proposed.items():
            # 限速针对连续执行器参考，不是把跟踪误差限制成一周期位移。
            # 后者会消除位置驱动抵抗重力所需的误差，导致目标跟着机器人下沉。
            delta = speeds[name]*self.profile.dt_s
            low, high = previous[name]-delta, previous[name]+delta
            applied[name] = min(high, max(low, q))
            if applied[name] != q:
                limited.append(name)
        validate_targets(self.binding, applied)
        return applied, limited

    def move_tcp(self, request):
        # 非阻塞获取：并发请求不能等前一个运动结束后悄悄变成新运动。
        if not self.host.acquire():
            return self._rejected("CONTROL_BUSY")
        if self._moving:
            self.host.release()
            return self._rejected("CONTROL_BUSY")
        self._moving = True
        try:
            return self._move(request)
        finally:
            self._moving = False
            self.host.release()

    def _rejected(self, code):
        return dict(schema_version=RESULT_SCHEMA, call_id=uuid4().hex, status="rejected", reason_code=code,
                    start_step=self.host.control_step, end_step=self.host.control_step,
                    step_attempts=0, collision_checked=False,
                    control_binding_sha256=self.backend.manifest["sha256"])

    def _attempt(self, targets, state, event, *, call_id, mode, request,
                 deadline, linear_limit, angular_limit, speeds, check, gripper_width_limit=None):
        """One source-bound attempt; prediction is not an applied action.

        Applied is None if a host step was attempted but its outcome is unknown.
        Postchecks run before the result receipt, without discarding raw readback.
        """
        start_step, start_attempts = self.host.control_step, self.host.step_attempts
        attempt_id = uuid4().hex
        setup = getattr(getattr(self.host, "recorder", None), "setup", {})
        setup = setup if isinstance(setup, Mapping) else {}
        identity = dict(attempt_id=attempt_id, call_id=call_id, control_mode=mode,
                        run_id=getattr(self.host, "run_id", None) or setup.get("run_id"),
                        episode_id=setup.get("episode_id"), action_index=start_step,
                        start_step=start_step, control_dt_s=self.profile.dt_s,
                        simulation_timestamp_s=start_step*self.profile.dt_s,
                        control_binding_sha256=self.backend.manifest["sha256"])
        receipt = dict(schema="control-attempt-receipt/1", **identity,
                       raw_request=deepcopy(request), raw_pre=deepcopy(state),
                       requested_targets=deepcopy(targets),
                       linear_limit_m_s=linear_limit, angular_limit_rad_s=angular_limit,
                       joint_velocity_limits=deepcopy(speeds),
                       gripper_width_limit_m_s=gripper_width_limit)
        current = prediction = None
        applied_targets = None
        error = None
        stage, step_called = "attempt_input", False
        self._attempt_after = None
        missing = object()
        old_deadline = getattr(self.host, "control_prediction_deadline", missing)
        try:
            self.host.emit(dict(kind="control_attempt_input", **receipt))
            stage = "prediction"
            self.host.control_prediction_deadline = (deadline if old_deadline is missing or old_deadline is None
                                                      else min(deadline, old_deadline))
            effective_deadline = self.host.control_prediction_deadline
            self._check_attempt_deadline(effective_deadline)
            governor = getattr(self.host, "govern_targets", None)
            if governor is not None:
                if gripper_width_limit is not None and getattr(self.host, "govern_gripper_width", False):
                    targets, prediction = governor(targets, state, linear_limit, angular_limit, speeds,
                                                   gripper_width_limit=gripper_width_limit)
                else:
                    targets, prediction = governor(targets, state, linear_limit, angular_limit, speeds)
            stage = "pre_apply"
            self._check_attempt_deadline(effective_deadline)
            targets = validate_targets(self.binding, targets)
            applied_targets = deepcopy(targets)
            step_event = dict(event, attempt_id=attempt_id, call_id=call_id,
                              control_attempt=deepcopy(receipt))
            if prediction is not None:
                step_event["control_prediction"] = deepcopy(prediction)
            diagnostics = step_event.get("control_diagnostics")
            if diagnostics is not None:
                diagnostics = deepcopy(diagnostics)
                diagnostics["target_joint_state"] = deepcopy(targets)
                prior = self.host.begin(targets)
                diagnostics["commanded_joint_velocity"] = {
                    n: (v-prior[n])/self.profile.dt_s for n, v in targets.items()}
                step_event["control_diagnostics"] = diagnostics
            # Also guard time spent validating/reading target diagnostics.
            self._check_attempt_deadline(effective_deadline)
            stage = "host_step"
            self._completed_tcp = None
            self.host.latest_observation = None
            step_called = True
            current = self.host.step(targets, step_event)
            self._attempt_after = current
            stage = "postcheck"
            check(current, targets)
            return current, targets
        except Exception as exc:
            error = exc.code if isinstance(exc, ControlFault) else (
                "EVENT_SINK_ERROR" if stage == "attempt_input" else "CONTROL_ERROR")
            if current is None and step_called:
                current = getattr(self.host, "latest_observation", None)
                self._attempt_after = current
            if isinstance(exc, ControlFault):
                raise
            raise ControlFault(error) from None
        finally:
            if old_deadline is missing:
                if hasattr(self.host, "control_prediction_deadline"):
                    del self.host.control_prediction_deadline
            else:
                self.host.control_prediction_deadline = old_deadline
            applied = (None if step_called and self.host.step_outcome_unknown else
                       True if step_called and (current is not None or self.host.control_step > start_step) else
                       None if step_called and self.host.step_attempts > start_attempts else False)
            try:
                self.host.emit(dict(
                    kind="control_attempt_result", **receipt, control_step=self.host.control_step,
                    end_step=self.host.control_step, end_time_s=self.host.control_step*self.profile.dt_s,
                    raw_post=deepcopy(current), applied=applied, step_called=step_called,
                    governed_targets=applied_targets,
                    applied_targets=applied_targets if applied is True else None,
                    step_attempts=self.host.step_attempts-start_attempts,
                    step_outcome_unknown=self.host.step_outcome_unknown,
                    prediction=deepcopy(prediction), error_code=error,
                    failure_stage=stage if error else None,
                    state_source="owned_host_measured" if current is not None else "unavailable"))
                # Preserve the existing TCP result event for readers of this API.
                # Its error is now the actual postcheck error, not only TCP speed.
                if mode != "gripper" and isinstance(current, dict):
                    try:
                        dp, dr = pose_error(state["tcp"], current["tcp"])
                        linear, angular = dp/self.profile.dt_s, dr/self.profile.dt_s
                    except (KeyError, TypeError, ValueError):
                        linear = angular = None
                    self.host.emit(dict(kind="control_step_result", **{**identity,
                        "simulation_timestamp_s": self.host.control_step*self.profile.dt_s},
                        control_step=self.host.control_step,
                        end_time_s=self.host.control_step*self.profile.dt_s,
                        actual_joint_state=deepcopy(current.get("q")),
                        actual_joint_velocity=deepcopy(current.get("dq")),
                        actual_tcp_pose=deepcopy(current.get("tcp")),
                        actual_linear_m_s=linear, actual_angular_rad_s=angular,
                        linear_limit_m_s=linear_limit, angular_limit_rad_s=angular_limit,
                        error_code=error or ("SPEED_LIMIT" if linear is not None and (
                            linear > linear_limit+1e-6 or angular > angular_limit+1e-6) else None),
                        failure_stage=stage if error else None, applied=applied, state_source="owned_host_measured"))
            except Exception:
                raise ControlFault("EVENT_SINK_ERROR") from None

    def _check_attempt_deadline(self, deadline):
        # Request deadline is separate from the host's run-wide cancellation.
        if time.monotonic() >= deadline:
            raise ControlFault("WALL_TIME_LIMIT")
        if self.host.cancelled():
            raise ControlFault("CANCELLED")

    def _vertical_reference_seed(self, completed, request, target, measured, applied):
        if (not self.profile.continue_vertical_reference or completed is None
                or completed["end_step"] != self.host.control_step
                or request["mode"] != "pose" or request["target_pose"]["frame_id"] != "world"):
            return None
        old_target, seed = completed["target"], completed["reference"]
        old_x, old_y, old_z = old_target["position_m"]
        x, y, z = target["position_m"]
        if (math.hypot(x-old_x, y-old_y) > 1e-7 or z < old_z
                or not completed["started_upward"]
                or seed["position_m"][2] < measured["position_m"][2]):
            return None
        tracking_position, tracking_angle = pose_error(measured, seed)
        if (tracking_position > request["position_tolerance_m"]
                or tracking_angle > request["orientation_tolerance_rad"]
                or pose_error(old_target, target)[1] > 1e-7):
            return None
        if any(not math.isclose(value, completed["applied"][name], rel_tol=0, abs_tol=1e-7)
               for name, value in applied.items()):
            return None
        return deepcopy(seed)

    def _move(self, request):
        completed, self._completed_tcp = self._completed_tcp, None
        self._attempt_after = None
        before = after = resolved = r = None
        start = self.host.control_step
        call_id, started = uuid4().hex, time.monotonic()
        attempts = self.host.step_attempts
        status, reason, stable = "error", "CONTROL_ERROR", 0
        gripper = None
        gripper_stable = gripper_stuck = 0
        tcp_reached = False
        active_joints = self.joint_names
        try:
            self.host.latest_observation = None
            capabilities = self.capabilities()
            if not getattr(self.host, "healthy", True):
                raise ControlFault("HOST_REQUALIFICATION_REQUIRED")
            if self.calls >= self.profile.max_calls or self.total_steps >= self.profile.max_total_control_steps:
                raise ControlFault("BUDGET_EXHAUSTED")
            # 无效调用也消耗调用预算，但不会消耗物理步数。
            self.calls += 1
            r = self._request(request)
            if r["max_control_steps"] > self.profile.max_total_control_steps-self.total_steps:
                raise ControlFault("BUDGET_EXHAUSTED")
            if "gripper" in r:
                if capabilities["gripper_binary_commands"] is None:
                    raise ControlFault("CAPABILITY_UNAVAILABLE")
                command = r["gripper"]
                gripper_request = self._gripper_request(command)
                try:
                    (gripper_joint, gripper_target_position), = gripper_target(self.binding, gripper_request["width_m"]).items()
                except BindingError:
                    raise ControlFault("INVALID_ARGUMENT") from None
                if gripper_joint in self.joint_names:
                    raise ControlFault("CAPABILITY_UNAVAILABLE")
                gripper = gripper_request
                gripper_joint_speed = self._gripper_joint_speed(gripper_joint)
                joint_per_m = abs(self.binding["semantics"]["gripper"]["joint_per_m"])
                gripper_increment = min(gripper_joint_speed, gripper["speed_m_s"] * joint_per_m) * self.profile.dt_s
                gripper_reference = self.host.begin([gripper_joint])[gripper_joint]
                active_joints = (*self.joint_names, gripper_joint)
            resolved = pose(self.host.resolve_pose(r["target_pose"]))
            if resolved["frame_id"] != "world":
                raise ControlFault("FRAME_RESOLUTION_ERROR")
            before = after = self._state(self.host.observe(), r["joint_speed_limits"])
            if gripper is not None:
                closing_gripper = command == 0 or gripper["width_m"] < before["gripper"]["width_m"] - gripper["tolerance_m"]
            previous = self.host.begin(self.joint_names)
            if not isinstance(previous, dict) or set(previous) != set(self.joint_names):
                raise ControlFault("TARGET_READ_ERROR")
            self._targets(previous, before, previous, r["joint_speed_limits"])
            seed = self._vertical_reference_seed(completed, r, resolved, before["tcp"], previous)
            reference = seed if seed is not None else deepcopy(before["tcp"])
            self.host.emit(dict(kind="motion_start", call_id=call_id, control_step=start,
                                requested=r, resolved_target=resolved, before=before,
                                reference_continued=seed is not None, control_binding_sha256=self.backend.manifest["sha256"]))
            for _ in range(r["max_control_steps"]):
                if self.host.cancelled():
                    status, reason = "aborted", "CANCELLED"
                    break
                if time.monotonic()-started >= r["max_wall_time_s"]:
                    status, reason = "timeout", "WALL_TIME_LIMIT"
                    break
                state = self._state(self.host.observe(), r["joint_speed_limits"])
                # 参考按控制时间推进；不能每步跟着下沉的实测状态重置误差。
                reference = bounded_reference(reference, resolved,
                                              r["linear_speed_m_s"]*self.profile.dt_s*self.profile.reference_speed_fraction,
                                              r["angular_speed_rad_s"]*self.profile.dt_s*self.profile.reference_speed_fraction,
                                              r["mode"])
                proposed = self.backend.compute(reference, r["mode"])
                applied, limited = self._targets(proposed, state, previous, r["joint_speed_limits"])
                if self.host.cancelled():
                    status, reason = "aborted", "CANCELLED"
                    break
                if time.monotonic()-started >= r["max_wall_time_s"]:
                    status, reason = "timeout", "WALL_TIME_LIMIT"
                    break
                after = None  # 步进/刷新失败时不能把旧状态标为这一步的 after。
                event = dict(call_id=call_id, requested_ik=proposed, reference=reference,
                             rate_limited_joints=limited, before=state)
                targets = applied
                if gripper is not None:
                    delta = gripper_target_position - gripper_reference
                    gripper_reference += max(-gripper_increment, min(gripper_increment, delta))
                    targets = {**applied, gripper_joint: gripper_reference}
                    event["gripper_target_width_m"] = gripper["width_m"]
                event['control_diagnostics'] = dict(
                    schema='control-step-diagnostics/1', control_mode=r['mode'],
                    action_index=self.host.control_step, call_id=call_id,
                    episode_id=getattr(getattr(self.host, 'recorder', None), 'setup', {}).get('episode_id'),
                    run_id=getattr(self.host, 'run_id', None),
                    simulation_timestamp_s=self.host.control_step*self.profile.dt_s,
                    control_dt_s=self.profile.dt_s, current_joint_state=state['q'],
                    joint_names=state['joint_names'], target_joint_state=dict(targets),
                    current_tcp_pose=state['tcp'], target_tcp_pose=resolved,
                    commanded_joint_velocity={name: (applied[name]-previous[name])/self.profile.dt_s
                                              for name in self.joint_names},
                    actual_joint_velocity=state['dq'], commanded_acceleration=None,
                    acceleration_limits=None, linear_limit_m_s=r['linear_speed_m_s'],
                    angular_limit_rad_s=r['angular_speed_rad_s'], joint_velocity_limits=r['joint_speed_limits'],
                    units={'joint_position':'rad', 'joint_velocity':'rad/s', 'tcp_position':'m',
                           'tcp_angular_velocity':'rad/s', 'time':'s'},
                    failure_stage='motion_control', error_code=None)
                speeds = dict(r["joint_speed_limits"])
                if gripper is not None:
                    speeds[gripper_joint] = min(gripper_joint_speed, gripper["speed_m_s"]*joint_per_m)

                def postcheck(current, governed):
                    self._state(current, speeds)
                    if gripper is not None:
                        self._check_gripper_speed(gripper_joint, state, current,
                                                  gripper_joint_speed, gripper["speed_m_s"])
                    dp, dr = pose_error(state["tcp"], current["tcp"])
                    if (dp/self.profile.dt_s > r["linear_speed_m_s"]+1e-6
                            or dr/self.profile.dt_s > r["angular_speed_rad_s"]+1e-6):
                        self._speed_fault("tcp_displacement", linear_speed_m_s=dp/self.profile.dt_s,
                                          angular_speed_rad_s=dr/self.profile.dt_s,
                                          linear_limit_m_s=r["linear_speed_m_s"],
                                          angular_limit_rad_s=r["angular_speed_rad_s"])

                after, targets = self._attempt(targets, state, event, call_id=call_id,
                    mode=r["mode"], request=request, deadline=started+r["max_wall_time_s"],
                    linear_limit=r["linear_speed_m_s"], angular_limit=r["angular_speed_rad_s"],
                    speeds=speeds, check=postcheck,
                    gripper_width_limit=gripper["speed_m_s"] if gripper is not None else None)
                applied = {name: targets[name] for name in self.joint_names}
                previous = applied
                if gripper is not None:
                    gripper_reference = targets[gripper_joint]
                    width_error = abs(after["gripper"]["width_m"] - gripper["width_m"])
                    gripper_reached = abs(gripper_reference - gripper_target_position) <= 1e-9
                    gripper_stable = gripper_stable + 1 if gripper_reached and width_error <= gripper["tolerance_m"] else 0
                    stalled = (closing_gripper and gripper_reached and width_error > gripper["tolerance_m"]
                               and self._gripper_stalled(gripper_joint, state, after, gripper["speed_m_s"], gripper_joint_speed))
                    gripper_stuck = gripper_stuck + 1 if stalled else 0
                dp, dr = pose_error(after["tcp"], resolved)
                ref_dp, ref_dr = pose_error(reference, resolved)
                reference_reached = ref_dp <= 1e-9 and (r["mode"] == "position" or ref_dr <= 1e-7)
                measured_reached = dp <= r["position_tolerance_m"] and (
                    r["mode"] == "position" or dr <= r["orientation_tolerance_rad"]
                )
                stable = stable+1 if reference_reached and measured_reached else 0
                tcp_reached = stable >= r["settle_steps"]
                if self.host.cancelled():
                    status, reason = "aborted", "CANCELLED"
                    break
                if time.monotonic()-started >= r["max_wall_time_s"]:
                    status, reason = "timeout", "WALL_TIME_LIMIT"
                    break
                if gripper is not None and gripper_stuck >= gripper["settle_steps"]:
                    status, reason = "blocked", "GRIPPER_BLOCKED"
                    break
                if tcp_reached and (gripper is None or gripper_stable >= gripper["settle_steps"]):
                    status, reason = "completed", "TARGET_REACHED"
                    break
            else:
                status, reason = "timeout", "LOCAL_IK_NONCONVERGENCE"
                if gripper is not None and stable >= r["settle_steps"]:
                    reason = "GRIPPER_NONCONVERGENCE"
        except ControlFault as exc:
            reason = exc.code
            if reason == "CANCELLED":
                status = "aborted"
            elif reason == "WALL_TIME_LIMIT":
                status = "timeout"
            elif reason in {"INVALID_ARGUMENT", "UNKNOWN_FRAME", "CAPABILITY_UNAVAILABLE", "BUDGET_EXHAUSTED"}:
                status = "rejected"
            elif reason in {"JOINT_LIMIT", "SPEED_LIMIT", "TRACKING_ERROR"}:
                status = "failed"
            else:
                status = "error"
        except (TypeError, ValueError):
            status, reason = ("rejected", "INVALID_ARGUMENT") if r is None else ("error", "CONTROL_ERROR")
        except Exception:
            status, reason = "error", "CONTROL_ERROR"
        finally:
            self.total_steps += self.host.step_attempts-attempts
        # 刷新/事件写入在真实步进之后失败时保留已读到的 after，而不是伪造旧状态。
        if after is None:
            after = deepcopy(getattr(self, "_attempt_after", None) or self.host.latest_observation)
        hold = None
        if status != "completed" and (self.host.step_attempts != attempts or self.host.command_pending):
            # A blocked closure retains its gripper target while the arm holds its measured pose.
            hold = self.host.hold(self.joint_names if status == "blocked" else active_joints)
        result = dict(schema_version=RESULT_SCHEMA, call_id=call_id, status=status, reason_code=reason,
                      start_step=start, end_step=self.host.control_step,
                      step_attempts=self.host.step_attempts-attempts,
                      step_outcome_unknown=self.host.step_outcome_unknown,
                      requested=r, resolved_target=resolved, before=before, after=after,
                      settled_steps=stable, hold=hold, collision_checked=False,
                      control_binding_sha256=self.backend.manifest["sha256"])
        if gripper is not None:
            result["tcp_reached"] = tcp_reached
            result["gripper"] = dict(target_width_m=gripper["width_m"], settled_steps=gripper_stable,
                                     stalled_steps=gripper_stuck)
        try:
            self.host.emit(dict(kind="motion_end", **result))
            if self.profile.continue_vertical_reference and status == "completed":
                self._completed_tcp = {
                    "end_step": self.host.control_step, "target": resolved,
                    "reference": reference, "applied": previous,
                    "started_upward": (r["mode"] == "pose" and r["target_pose"]["frame_id"] == "world"
                                       and resolved["position_m"][2] > before["tcp"]["position_m"][2]),
                }
        except ControlFault:
            result["status"], result["reason_code"] = "error", "EVENT_SINK_ERROR"
            result["hold"] = self.host.hold(active_joints)
        return result

    def move_gripper(self, request):
        """Close to the minimum, open with a margin, or execute an explicit width request."""
        start = time.monotonic()
        raw_request = deepcopy(request)
        if type(request) is int and request in (0, 1):
            if self.capabilities()["gripper_binary_commands"] is None:
                raise ControlFault("CAPABILITY_UNAVAILABLE")
            request = self._gripper_request(request)
        elif isinstance(request, dict) and set(request) == {"width_m"}:
            self.capabilities()
            request = self._gripper_request(request)
        elif not isinstance(request, dict) or set(request) != {"schema_version", "width_m", "speed_m_s", "tolerance_m", "settle_steps", "max_control_steps"} or request["schema_version"] != "gripper-motion-request/1":
            raise ControlFault("INVALID_ARGUMENT")
        else:
            self.capabilities()
        cfg = self.profile
        speed, tolerance = number(request["speed_m_s"], positive=True), number(request["tolerance_m"], positive=True)
        settle, limit = integer(request["settle_steps"]), integer(request["max_control_steps"])
        if speed > cfg.max_linear_speed_m_s or tolerance > cfg.position_tolerance_m or not cfg.settle_steps <= settle <= limit <= cfg.max_control_steps:
            raise ControlFault("INVALID_ARGUMENT")
        target = gripper_target(self.binding, request["width_m"])
        name = next(iter(target))
        if name not in self.binding["position_driven_joints"]:
            raise ControlFault("CAPABILITY_UNAVAILABLE")
        max_joint_speed = self._gripper_joint_speed(name)
        if not self.host.acquire():
            raise ControlFault("CONTROL_BUSY")
        call_id, start_step = uuid4().hex, self.host.control_step
        start_attempts = self.host.step_attempts
        self.calls += 1
        stable = stuck = 0
        width = None
        status, reason = "timeout", "GRIPPER_NONCONVERGENCE"
        try:
            if self.calls > cfg.max_calls:
                status, reason = "rejected", "CALL_BUDGET"
            else:
                previous = self._state(self.host.observe(), self._joint_speeds)
                width = previous["gripper"]["width_m"]
                reference = self.host.begin([name])[name]
                for _ in range(limit):
                    if self.host.cancelled():
                        status, reason = "aborted", "CANCELLED"
                        break
                    if self.total_steps >= cfg.max_total_control_steps or time.monotonic()-start >= cfg.max_wall_time_s:
                        reason = "CONTROL_BUDGET"
                        break
                    step = min(speed*abs(self.binding["semantics"]["gripper"]["joint_per_m"]), max_joint_speed)*cfg.dt_s
                    reference += max(-step, min(step, target[name]-reference))
                    before = self.host.step_attempts
                    def postcheck(current, governed):
                        self._state(current, {**self._joint_speeds, name: max_joint_speed})
                        self._check_gripper_speed(name, previous, current, max_joint_speed, speed)

                    try:
                        targets = {name: reference}
                        if getattr(self.host, "govern_targets", None) is not None:
                            targets = {**self.host.begin(self.joint_names), **targets}
                        speeds = {**self._joint_speeds, name: min(max_joint_speed,
                                  speed*abs(self.binding["semantics"]["gripper"]["joint_per_m"]))}
                        # Native prediction checks the selected arm as well as master.
                        # Arm references are explicitly passed and recorded if governed.
                        current, targets = self._attempt(targets, previous,
                            {"primitive": "gripper", "width_m": request["width_m"]},
                            call_id=call_id, mode="gripper", request=raw_request,
                            deadline=start+cfg.max_wall_time_s,
                            linear_limit=cfg.max_linear_speed_m_s,
                            angular_limit=cfg.max_angular_speed_rad_s, speeds=speeds,
                            check=postcheck, gripper_width_limit=speed)
                        reference = targets[name]
                        width = current["gripper"]["width_m"]
                    except ControlFault:
                        current = getattr(self, "_attempt_after", None)
                        if isinstance(current, dict) and "gripper" in current:
                            width = current["gripper"]["width_m"]
                        raise
                    finally:
                        self.total_steps += self.host.step_attempts-before
                    reached = abs(width-request["width_m"]) <= tolerance
                    reference_reached = abs(reference-target[name]) <= 1e-9
                    stable = stable+1 if reference_reached and reached else 0
                    # 只在指令参考已到达目标后判定，避免加速起步阶段误判为 blocked。
                    stalled = (reference_reached and not reached
                               and self._gripper_stalled(name, previous, current, speed, max_joint_speed))
                    stuck = stuck+1 if stalled else 0
                    previous = current
                    if self.host.cancelled():
                        status, reason = "aborted", "CANCELLED"
                        break
                    if stable >= settle:
                        status, reason = "completed", "SETTLED"
                        break
                    if stuck >= settle:
                        # 不是执行错误：是否构成有效抓取由任务 Judge 依据开度/接触证据判断。
                        status, reason = "blocked", "GRIPPER_BLOCKED"
                        break
        except ControlFault as exc:
            reason = exc.code
            status = ("aborted" if reason == "CANCELLED" else "timeout" if reason == "WALL_TIME_LIMIT"
                      else "failed" if reason in ("SPEED_LIMIT", "JOINT_LIMIT") else "error")
        except Exception:
            status, reason = "error", "GRIPPER_CONTROL_ERROR"
        finally:
            if status not in ("completed", "blocked") and self.host.step_attempts != start_attempts:
                # 零步退出时保留原目标，避免将预紧目标覆盖为实测开度。
                self.host.hold((*self.joint_names, name) if getattr(self.host, "govern_targets", None)
                               is not None else [name])
            self.host.release()
        return {"schema_version": "gripper-motion-result/1", "status": status, "reason_code": reason,
                "settled_steps": stable, "stalled_steps": stuck, "width_m": width,
                "control_step": self.host.control_step,
                "step_outcome_unknown": self.host.step_outcome_unknown,
                "measured_speed_policy": cfg.measured_speed_policy,
                "speed_acceptance": "unverified" if cfg.measured_speed_policy == "report" else "not_evaluated",
                "call_id": call_id, "start_step": start_step, "end_step": self.host.control_step}
