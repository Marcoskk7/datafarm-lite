# Control fix validation — Iteration02

**Software scoped checks PASS; physical Control Reliability NOT PASSED.** Simulation synthetic data, not real-ready.

## Software and source
- `logs/control-module-tests-10.log`: 71 passed +7 subtests. Low/near/equal/over-limit input boundaries retain original limits and explicit errors.
- Final WSL native/control/replay/budget fixture rerun: `logs/integration-fixture-native-tests-02.log`: 205 passed +7 subtests, exit0, includes genuine native fixed-root fixture (not a task Episode).
- Bounded independent MjData prediction; <=11 candidate x3 control ticks x8 substeps=264 shadow steps. Cancellation/deadline verified before apply; measured-position slop unchanged. Prediction must not mutate live state/model/clock. Signed velocity brake; tracking-lag reserve in measured movement direction; saturated-joint residual solved over free joints. All raw attempts preserve actual applied status (true/false/unknown), input/result, joint/TCP/targets/speeds/time and error stage.
- Native/control implementation commits: 5e860ad,880f4f8,aad407d,7ad06d2,1f7f8d9,2984796,5290b21. Runtime experiment pin3a0dce0.
- Two independent reviews: `control-independent-review-01.md/json` identified repairs; `control-independent-review-02.md/json` confirms bounded source changes and retains P2 risks. A passing fixture does not qualify physical control.

## Actual unchanged-bound Dev
A0/3 and B0/3. A stops at500 CONTROL_POSITION_UNACHIEVABLE; B stops at772 measured gripper-width SPEED_LIMIT. Original host limits linear0.15m/s/angular1.5rad/s/arm1.2rad/s, control120Hz,8substeps, reference fraction0.6,reject policy, position slop1e-7 unchanged. Host/profile checks are not a claim of exact physical bound compliance: A joint6 strict sampled limit is exceeded by8.11e-8rad; B closing width rate0.035248276720070 and recovery-opening width rate0.024963403269463 exceed its requested0.012m/s. See source-bound independent GT and `dev-control-failure-evidence-01.json`.

## Remaining concrete defects / limits
1. Gripper predictor checks driven master joint qvel, not measured two-finger width difference; B physical postcheck catches the gap. This is execution-system error, not LLM overspeed proof.
2. Local active-set IK/prediction can strand pose tracking near bounds; no proof all valid targets avoid false rejection. Free-joint solver heuristic is not global reachability.
3. Cycle-end states and <=3tick stationary horizon do not establish solver-substep peaks or global collision safety; no acceleration limit was available and none invented.
4. Small measured-position slop is retained for compatibility, but exact source-bound strict compliance remains NOT PASSED.

No limits/physics were loosened, no failure actions skipped or relabelled, no successful synthetic ground truth substituted. Original five Holdout0/5 and Judge04 preserved. This is a verified infrastructure repair delivery, not a solved manipulation task.
