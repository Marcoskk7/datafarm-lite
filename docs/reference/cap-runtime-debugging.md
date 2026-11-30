# CaP measured-speed diagnostics

CaP commands target TCP poses and gripper openings. Host IK and interpolation
produce joint position references; the native drive and physics solver generate
forces. CaP cannot set this diagnostic policy, drive gains, forces, or measured
states through its action interface.

`ControlProfile.measured_speed_policy` defaults to `reject`. A trusted host may
explicitly select `report` for diagnosis. All measured speed violations emit
`measured_speed_limit` with component, measured speed, limit, control step and
policy. Strict mode then rejects; report mode continues and leaves speed safety
unverified. The host must persist these events. Sink errors remain errors.

Reference velocity limits, position bounds (including passive mimic joints),
finite-state checks, call/step/wall budgets, and task success predicates remain
active in both modes. A completed motion in report mode is not safe-data admission
and is not a successful task. Requalify with strict speed checking before final
acceptance. Do not turn timeout or blocked closure into success.

`capabilities().execution_limits` publishes a copy of the actual host profile.
Native per-joint velocity limits are included in the robot binding. Gripper
results preserve the latest measured width even when speed rejection occurs,
not a null or idealized width. Gripper movement checks all bound joint positions,
not just the driven master.

Software regression tests: `tests/test_cap_speed_mode.py`. Real rollout evidence
is separate and belongs in the run workspace. Diagnostic media are not generated
by this feature; retain failed media only when the current user scope permits it.

## Blocked closure and measured noise

The host may explicitly set positive `gripper_stall_width_m` (default 10um).
This is a cycle-to-cycle width noise floor, not the target tolerance or a grasp
success predicate. A `blocked` result still requires the reference to have reached
the requested target, unreached measured width, low measured master speed, and
consecutive stalled samples. A new floor needs recorded measured-noise evidence
and fresh rollout. Bilateral contact or blocked closure alone never proves pickup.


## Numerical joint readback at a hard bound

The host profile may explicitly set `measured_joint_position_slop` in the joint's
native position unit (metres or radians). It defaults to zero and is capped at
(10^{-6}). This covers signed round-off in measured positions. Measured values
remain unchanged in evidence, and commanded targets still use exact bounds.


## Adjacent vertical lift references

Set `continue_vertical_reference` on the trusted host profile to test reference
continuity between consecutive world-frame pose moves. It defaults to false.
The next target must be above the preceding target with identical XY and
orientation. The previous upward move must have completed at the current control
step with unchanged actuator targets and acceptable measured tracking error.
A gripper call clears retained reference state. Rate limits, measured-state
checks and action budgets continue to apply. The motion-start event records
whether the previous reference was reused.
