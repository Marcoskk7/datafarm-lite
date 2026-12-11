# Iteration03 grasp-following independent validation

**Overall P0: NOT_PASSED / needs_fix. Manual physical diagnostic: initial feasibility supported, not API reliability or full P0 PASS.**
Snapshot: 2026-12-10T12:27:59.862409+08:00.

## Scope and exact input

- Independently read and evaluated the complete smoothref trace:119511973bytes,3191interval rows/3192boundary states,6879events. Preserved original interface trace:15993955bytes,390intervals/1174events. No raw data modification or new physics/API/Judge/tests.
- Exact callbacks read as source, not run. Actual compiled-current.mjb SHA256 matches021fd8d24ec8d55c0c9b6a57f32da517c00ed4e1db3f6b76df6935ba6b395027; config SHA matchesa9a2f375...; both source callbacks load same model/settings, no attachment/freeobject state rewrite after reset.
- summary.source_commit=c340567... is file SHA256, NOT Git commit. Actual observed checkout HEAD aca94a...; source/config/callback/input hashes recorded in JSON.

## Blocking findings

1. Original move_gripper requested.002m/s and failed first close atstep390 SPEED_LIMIT; measured width interval speed.005938066008260044m/s exceeds that request, although below.012. No lift or bilateral contact. Keep this failure.
2. Smoothref uses manually authored direct host.step ramp, not original move_gripper. It bypasses _attempt/governor/service budgets/locking and changes completion to reference-reached+120ticks. Cannot claim API repair or only reference generation semantics changed.
3. Retreat ends3191; trace ends3191. After-retreat1s coverage=0rows/0seconds. Stable tail3071..3191 is DURING retreat, not after it. P0 not complete.

## Full sampled limits/TCP/penetration/solver audit

- All9scalar joint names/indexes including both followers audited over3192boundary states: strict hard-position violations0; strict instantaneous qvel violations0 at arm1.2rad/s/follower+master URDF.2m/s. Interval velocity maxima also independently calculated; no target addresses follower joints.
- Width formula exact at all states; max absolute width interval speed.009178669672157908m/s atrelease2262 (<.012), stored width speed discrepancy<=3.3914e-15. No reference/raw-state substitution.
- TCP interval linear max.02988470528812913m/s; angular max.0880003685645847rad/s. Each move-phase checked against exact requested.03m/s/.5rad/s; manual gripper compared to profile.15/1.5. Strict and epsilon-runtime violations0.
- Contact penetration recomputed from actual distances: max.0002547943670434272m atplace1904 (< inherited.003m comparison). Recorded penetration error0. Not a solver-substep maximum.
- Actual cycle-end solver arrays: niter maximum10, nnz225,20-element arrays for each3191rows, warnings0; actual contact detail rows16514. This does not prove every substep converged or had no warning/contact violation.
- Recorded control times contiguous at120Hz. Actual simulation clock has2s settle offset (240resetcycles), residual<=5.9899e-12s; not a mismatch.
- Substep coverage explicitly absent: all9joints/contacts/forces at120Hz boundaries only, no8*3191 state/contact records at960Hz. No universal safety extrapolation.

## Actual contact, forces and carry

-1364bilateral contact ticks;1362with both positive normal force (>1e-8N). Full lift411ticks and lateral278ticks all have two positive normal forces. Not all1364are force-bearing.
- Opposing force-on-block normal dot range[-1.0000000000000004,-.9999999999999999]. Left/right active contact force entries4754/3958; normal max4.562829924126159/4.954197101945742N. Contact torques0 consistent condim3, not proof of torsional grip resistance.
- Translational friction demand compared with actual contact coefficients: max cone excess~4.44e-16N for fingers; table1.776e-15roundoff. No independent friction tuning. Not a force-closure guarantee.
- Block max root lift.05981658837512582m at1251. Final[.08765537813241564,-.11971275038557884,.8693364873328785]; horizontal transfer.03765648083546201m; target XY error.0023621524173812027m. These reproduce raw data, not solely summary.
- TCP-frame relative object translation changes: lift max.001168484386155239m/rotation.030595931943287902rad; lateral.00014562146172929254m/.000528284012792788rad; place.0023892773289731803m/.06885934017386686rad. Nonzero slip/deformation/rotation measured; no explicit acceptance threshold, so not zero-slip certificate.
- Mimic residual maxima left.0014196794674604801m/right.0012903062092877345m. Geometry/soft equality actual dynamics, not exact kinematic following.

## Release, retreat and stable tail

- Last finger contact2015, release ends2380:365ticks/3.0416667s contact-free before release completion. Final width.060007191139578246m. Entire retreat811ticks has no finger contact and positive table support.
- Release-end to retreat-end TCP displacement.11929054577869623m; inherited retreat.08comparison satisfied.
- Last121states3071..3191 cover1s, all table-supported/no-finger and width>=.059991507010038705m; block speed<=5.1596e-13state or1.3934e-13intervalm/s, angular<=8.3685e-8rad/s, drift<=5.3149e-15m. Valid after-release stability DURING retreat.
- Missing after-retreat1s is not cured by earlier tail or manual120tick grip hold. Main must supply original-interface new run and explicit post-retreat hold evidence. Reviewer does not duplicate it.

## Qualification / stop

- Inherited numeric lift/transfer/target/release/retreat/penetration comparisons support initial physical feasibility, not newly validated exact TaskContract or Judge verdict. No reliability/generalization claim from one manually authored seed18109 diagnostic.
- Full audit JSON includes per-phase counts/maxima, all-joint ranges, contact-force statistics, source hashes, timing, carry-relative pose and first failure. P0-independent-verdict-01.json keeps NOT_PASSED.
- Model binary/source reading plus serialized effective arrays shows no observed attachment/mocap/block weld in these callbacks; not platform-signed callback execution provenance or proof of every possible hidden state write. No private/hidden/old evidence read.
- Main is responsible for width governor repair and additional run. No new run inferred. Only requested report files written; raw sources preserved. Independent execution identity is observed host environment, not self-naming. Stop.


## 主线后续状态（2026-12-10，追加而非覆盖历史审核）

早期报告中的P0未通过/pending是当时结论，原始内容与JSON保留。之后独立 `P0-final-verdict-09.json/md` 对当前单scene原Task3.0十项给出 PASS_WITH_QUALIFICATION（source fe7573f）。当前manual12与真实CaP C01由独立GT证明完整物理链；速度依用户最新原话“速度约束可以先暂缓考虑”暂缓，不改原limits/超速记录。当前完整汇总见 `grasp-stage-validation.md`、`dev-experiment-results.md`。旧Warp/Isaac与当前Native不混认证；生产Episode未记录实际substeps/forces的限制保留。
