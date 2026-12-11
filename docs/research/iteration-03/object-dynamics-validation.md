# Iteration03 object dynamics validation - bounded independent readback

**Status: vertical free rigid dynamics supported; full object/contact/grasp P0 NOT CERTIFIED.**
Snapshot: 2026-12-10T12:22:00.323798+08:00. Evidence: runs/p0-config-current-01/effective-physics.json, initial-state.json, free-dynamics.json.

## No hidden object fixation in supplied effective model

- Block body20 parent=world0, one freejoint ID9/type0, qposadr9(7 coordinates), dofadr9(6 velocities). nq16/nv15 include9 robot scalar joints +7/6 free body DOFs.
- body_mocapid=-1 and global nmocap0. Only two equality records are joint type2 finger6/7 -> master8; no block weld/connect equality. Positive mass0.029814520850777626kg; inertia [1.11439258034807e-5,1.12570260171196e-5,1.10296696220757e-5]kg*m^2.
- Active block mesh geom33 contype/conaffinity1; table has static root body19 and active collision geoms. Visual-only block geom32 contype/conaffinity0 is not removal of collider33. Excluded body1/2 are not block.
- These serialized arrays and measured free motion refute a static/mocap/block-weld interpretation of this specific test. They do not certify all possible outside-script state writes or future attachments.

## Recorded vertical free dynamics arithmetic

- Trace rows 241, steps0..240, dt1/120s, final time2s; IDs/timestamps contiguous and correct.
- Test root starts z=0.91933648733287843, exactly raised 0.050000000000000044m above source initial root. This is test initialization, NOT controller lift.
- Step1 root z=0.9189532842078787, vz=-0.081749999999986153m/s; first ten-step gravity velocity error maximum 1.6653345369377348e-15m/s.
- Final root z=0.86933648733287816; drop 0.050000000000000266m. Final linear speed 4.6703778412245622e-12m/s.
- Minimum root z=0.86809689700508619 at step13. Root transient excursion is not a directly measured penetration: trace lacks instantaneous contact distance/force throughout drop.
- COM is offset about .023502187803m from root; block half-size~.0235022083m. Use consistent root or COM definitions for later lift/groundtruth. Initial four table/block cycle-end contacts have ~3.329153e-6m penetration, not solver-substep safety.

## What remains unknown / main-owned tests

- Vertical drop and resting do not establish lateral/rotational response, force closure, bilateral finger contact, retain-lift-transfer-release-retreat-stable or no rocking. Free trace has position/qvel, no quaternion/contact forces/normals.
- Two gripper steps have only table/block cycle-end contact and fail width speed; no grasp positioning attempted. Open starts immediately after failed close.
- Whole-mesh finger convex-envelope risk is a hypothesis to check with same-physics contact locations/normals/forces/relative object pose, not a proven fault or authorization to remove collisions/weld/mocap object. Main executes further tests; reviewer does not duplicate them.
- Historical KI-08 evidence UNKNOWN: verified parent has no plate-drawer* directories, so no eligible reports/manifests reads. Current arrays prevail.

## Exact evidence pins

- `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-03-grasp-physical\runs\p0-config-current-01\effective-physics.json` SHA256 `995a4b1c25693364826c6670bbda243cdf1523deb63da31d0601d14934e37ca4`.
- `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-03-grasp-physical\runs\p0-config-current-01\initial-state.json` SHA256 `066bd5f6590f0c5c9305279e0d225c3326992914a692dc7772c6dad4692943f7`.
- `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-03-grasp-physical\runs\p0-config-current-01\free-dynamics.json` SHA256 `645c72207e5b84dd9d36300addc58ec508205a330287fd30ba86b6799d15844a`.

Independent actual file read and arithmetic only; no MuJoCo import, API/tests/physics/rollouts/source modifications, old/private/hidden reads. Simulator-config companion JSON contains full scoped provenance and host identity. Not physical accuracy or full P0 certification. Stop.


## 主线后续状态（2026-12-10，追加而非覆盖历史审核）

早期报告中的P0未通过/pending是当时结论，原始内容与JSON保留。之后独立 `P0-final-verdict-09.json/md` 对当前单scene原Task3.0十项给出 PASS_WITH_QUALIFICATION（source fe7573f）。当前manual12与真实CaP C01由独立GT证明完整物理链；速度依用户最新原话“速度约束可以先暂缓考虑”暂缓，不改原limits/超速记录。当前完整汇总见 `grasp-stage-validation.md`、`dev-experiment-results.md`。旧Warp/Isaac与当前Native不混认证；生产Episode未记录实际substeps/forces的限制保留。
