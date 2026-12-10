# SPEED_LIMIT root-cause investigation — current evidence, not final acceptance

## Reproduced original signal

The first-round frozen CaP requested linear0.07m/s and angular0.7rad/s, both below unchanged host limits0.15m/s and1.5rad/s. An actual fresh publicDev18109 Native diagnostic reproduced termination at control118: linear0.0418553124m/s, angular0.7717330784rad/s. At that tick the reference-rate-derived Jacobian command estimate was angular0.4190969204rad/s. Original source Episode matches the failure. No cycle-end robot contacts were observed in source steps100–118; this does not rule out within-cycle contact.

The clock is120Hz control,8 physical substeps,960Hz physics. Position references are joint-rate limited against the previous actuator reference; achieved TCP displacement is checked afterward against the invocation's requested speed, not the larger host maximum. Lowering a command speed does not directly constrain dynamic tracking speed. This explains the source path and demonstrates a command-versus-response gap; it does not establish a unique mechanical cause of the spike or general physical correctness.

## Source changes under test

Native prediction evaluates candidate actuator references on independent `MjData`, preserving owned state, control clock, raw actions, model and limits. Candidates must satisfy requested TCP and original joint speed limits, exact target ranges and predicted measured position bounds. A short fixed-command horizon checks braking feasibility; rejected candidates never become recorded executed actions. Live poststep speed/joint checks remain active. Command overspeed is recorded by host request validation, distinct from measured SPEED_LIMIT.

## Actual isolated diagnostic sequence

|Attempt|Result|Meaning|
|---|---|---|
|01|startup ERROR|Windows sentinel environment did not cross WSL; no physics result. Child recovery with explicit WSL path retained01.|
|02|118 SPEED_LIMIT|Unmodified frozen CaP/control baseline reproduced.|
|03|221 CONTROL_SPEED_UNACHIEVABLE|Single-tick governor avoided first overspeed but stranded braking feasibility.|
|04|300 JOINT_LIMIT|Short horizon avoided speed fault, exposed original joint6 lower-bound overshoot.|
|05|330 CONTROL_ERROR|Candidate reference outside exact bound though measurement tolerated; subsequently corrected target-range validation.|
|06|338 CONTROL_SPEED_UNACHIEVABLE|Latest governor prevents limit violation but frozen CaP approach still cannot finish. Control physical acceptance NOT PASSED.|

Each trace is `../runs/control-diagnostic-0N/trace.json`; per-run ledger and actual command/log are retained. Diagnosis snippets are not complete A/B task regression Episodes and must not be counted as task successes. Run-ID date labels are identifiers; actual execution time is in sentinel/ledger evidence.

## Boundary/software checks

`tests/test_native_control_governor.py`, existing `test_cap_speed_mode.py` and `test_native_mujoco_migration.py`: latest WSL38passed+7subtests. Tests cover low/near/equal/over-limit requests, explicit host violation event, unchanged live state/clock, native prediction integration, unavailable safe response, original position bounds. This does not certify full grasp/transfer or all physical velocities.

## Outstanding

Independent control review is pending. Must resolve concrete defects and determine how frozenCaP physical constraints compare to new realAPI-generated Dev strategy. Do not increase limits, change solver/material/masses, skip a motion or reinterpret a prevented violation as successful execution. No Holdout runs. Acceleration limits are unavailable in current interface and must remain explicitly unavailable. Diagnostic current/target state and requested/actual speeds need source-bound Episode/call identity in production recording.
## Final A/B update (supersedes the pending-status notes above)
Independent control reviews completed. A frozen full CaP three paired Dev cases:500/501 CONTROL_POSITION_UNACHIEVABLE. B actual repository/API CaP three paired Dev cases:772/773 SPEED_LIMIT. Specific B cause is gripper-width derivative0.024963403269464557m/s>request0.012, while driven-master predicted qvel0.007923608389563404 stayed below request. It is a measured quantity mismatch, not a unit-conversion proof or gateway/model error. The raw prediction and postcheck records explain the failure; future governor must use the exact same measured width observable. Current task control NOT PASSED. Detailed refs and strict jointbound finding in `dev-regression-results.md` and independent GT. Final software rerun205pass+7subtests; original control module71pass+7subtests. No new runtime repair was made after freeze; all first-round failures remain.
