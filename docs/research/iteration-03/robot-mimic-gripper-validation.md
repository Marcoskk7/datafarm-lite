# Robot mimic and gripper validation — P0 NOT PASSED

All measurements are simulation synthetic, Native MuJoCo 3.12.0 only. No CaP/API/Holdout experiment was started during P0.

## Runtime binding and original failure
The actual model has two enabled soft joint equalities with offset=0 and multiplier=.5, and no follower actuator. Master targets are applied to the master drive, not independently written to followers. Runtime binding, actual qpos/qvel, widths, targets and original API result are saved in runs/p0-config-current-01; they are not inferred solely from URDF declarations.

Two-finger aperture is an affine function of BOTH actual finger positions, not the master target. Under soft equality the master and fingers can differ dynamically. This does not by itself prove a broken URDF mapping; it makes master-only speed prediction insufficient.

| Original API stage | Master target m | Actual master m | Actual left m | Actual right m | Measured width m | Width velocity m/s | Result |
|---|---:|---:|---:|---:|---:|---:|---|
| close | 0.0599 | 0.0599294279444 | 0.0298585813012 | 0.0298571394449 | 0.0597155106384 | -0.0350945087722 | SPEED_LIMIT |
| open | 0.0600002101077 | 0.0599664649409 | 0.0300440241361 | 0.0300215679271 | 0.0600653819555 | 0.0419845580508 | SPEED_LIMIT |

The original open attempt follows the failed close state: it is recovery evidence, NOT an independent no-object opening test. Original physics/gripper API evidence is retained unchanged. Hardware/master and aperture limits are distinct; do not reinterpret the latter as a factor-of-two scaling of the master.

## Software repair and paired runs
- 5f55dce: shared `_gripper_width(data)` real/shadow affine measurement; optional width envelope forwarded by standalone and combined TCP/gripper commands. Original epsilon remains1e-6m per control interval. Legacy five-argument hosts remain supported, not falsely certified width-safe.
- ae9f84c: width-specific finite search refinement; no physics or Robot Limits change.
- fe7573f: continuous-reference candidates preserve servo preload, avoiding re-anchoring every closing reference at a larger measured master position. All candidates still require actual shadow width/positions/velocity/TCP checks.
- Original contact run01: close first tick390 SPEED_LIMIT, no grasp.
- Paired widthgov03: step463 CONTROL_SPEED_UNACHIEVABLE, no bilateral contact.
- Paired finer-only widthgov04: step477 CONTROL_SPEED_UNACHIEVABLE, no bilateral contact. Increasing sampling alone is not a solution.
- widthgov05 is the next separately registered paired run; interpret only its actual completed trace/verdict, never this plan as a pass.

Software regression at fe7573f:68 tests passed (native governor + control receipts + dynamic soft-mimic fixtures). Includes opening/closing lag, three-tick horizon, bounded budget, protected MjData/model arrays, legacy signature, invalid numeric width values, public forwarding and original epsilon. Software fixtures do not certify physical task success.

## Acceptance gaps
P0 remains NOT PASSED until original-interface contact→lift→lateral→release and post-retreat1s have independent physical review. The hand-written smoothref baseline has actual bilateral forces and lift but bypasses the original service, and is not CaP-generated. Its contact-loaded mimic residual reaches1.42mm; do not claim exact kinematic mimic equality. No hardware interpretation of tolerance is invented.
Pure TCP motion with no gripper field needs full-trace aperture auditing; its current service does not automatically inherit the last gripper request envelope. Substep motion/contact coverage must be reported distinctly from120Hz aperture finite differences. Actual width, master/mimic targets, actuation and independent joint bounds are in the raw trace; acceleration/deceleration/ringing and B no-object independent open/close are not yet fully certified.

## Reproduction / raw evidence
Use the run scripts at the runtime root: p0-runtime-audit-01.py, p0-contact-current-01.py, p0-contact-smoothref-02.py, p0-contact-widthgov-03/04/05.py. Ledger IDs and worker commands are in runs/ledger. Every rerun uses a new directory; no old failure is overwritten. Config/model/SceneGraph hashes are in simulator-config-regression.md and effective-physics.json.


## Completed run06 / separate B07 update (2026-12-10)
Original service full chain completed at sourcefe7573f:close blocked at2274,actual lift to2685,carry2963,place3363,release5330,retreat6141,then121explicit physics hold ticks ending6262. Independent full audit in grasp-following-validation-06.md/json supportsINITIAL SUCCESS under unchanged original limits/epsilon. Width firsttick prediction exactly matches actual on3852gripper steps. Contact-loaded passive mimic residual max1.3663mm, not exact kinematic following.

Only experiment variable versus run05 was max_control_steps1800->2400 within the existing profile cap; first2189states/targets match exactly. Original run05 remains timeout. Gripper requested.002 has1063cycles in original1e-6m epsilon band and none beyond. It is NOT strict.002 continuous-time compliance; original.012width limit is preserved over all recordedcycles/substeps.

B07 uses two independent fresh models/initializations and originalmove_gripper .012:close.050 completed279ticks withmaxwidthspeed.010342875864m/s;open.065 completed145ticks withmax.011496751346m/s;240stop-settle ticks each,no robotcontact. Producer plus raw readback is not independent certification; p0-gripper-motion-independent-07 final report must be read before P0overallPASS. No CaP/API/Holdout.


## 主线后续状态（2026-12-10，追加而非覆盖历史审核）

早期报告中的P0未通过/pending是当时结论，原始内容与JSON保留。之后独立 `P0-final-verdict-09.json/md` 对当前单scene原Task3.0十项给出 PASS_WITH_QUALIFICATION（source fe7573f）。当前manual12与真实CaP C01由独立GT证明完整物理链；速度依用户最新原话“速度约束可以先暂缓考虑”暂缓，不改原limits/超速记录。当前完整汇总见 `grasp-stage-validation.md`、`dev-experiment-results.md`。旧Warp/Isaac与当前Native不混认证；生产Episode未记录实际substeps/forces的限制保留。
