# Contact / solver diagnostics - independent run03 audit

**Scope: run03 actual substep and control-boundary observations; P0 NOT_PASSED.**

## Timing / observer

3704actual integrationrecords=463cycles*8. Each record has integration_time_s=t+h, contact_solve_time_s=t, h=1/960s. qpos/qvel belong to postintegration state; contact geometry/force/solver arrays to cached solve-time state. Full sequence/time differences recomputed. No intermediate forward inobserver, finalforward once per8steps. Do not pair postintegration pose withcached force as simultaneous force balance.

## Coverage andactualquantities

- cycle_solver_niter: {"value": 1, "step": 1, "substep": null}
- cycle_solver_nnz: {"value": 81, "step": 1, "substep": null}
- cycle_penetration_m: {"value": 3.329152914427751e-06, "step": 2, "substep": null}
- substep_time_delta_error_s: {"value": 3.8489177123235407e-16, "step": 241, "substep": 0}
- substep_continuity_error_s: {"value": 3.352873534367973e-14, "step": 1, "substep": 0}
- integration_offset_error_s: {"value": 2.5224267119483557e-13, "step": 462, "substep": 6}
- substep_width_interval_speed_m_s: {"value": 0.005158256309856224, "step": 1, "substep": 4}
- substep_instantaneous_finger_width_speed_m_s: {"value": 0.00515825630985837, "step": 1, "substep": 4}
- substep_solver_niter: {"value": 1, "step": 1, "substep": 0}
- substep_solve_penetration_m: {"value": 3.329152916204108e-06, "step": 1, "substep": 1}
- cycle limit/warningcounts: {}
- substep URDF/profilelimit/warningcounts: {}
- all9jointsubstepmaxabsqvel: {"left_g2_joint": 0.0007883934191306047, "left_g2_left_joint": 0.012616161142389799, "left_g2_right_joint": 0.012907805377970177, "left_joint1": 0.001172446016137095, "left_joint2": 0.070616050635853, "left_joint3": 0.06280783127016126, "left_joint4": 0.0017847591465515109, "left_joint5": 0.20360600666374637, "left_joint6": 0.000829437447156321}
- contactsolvepairforce/penetrationstats: {"object.table/asset_root|object.block.0/asset_root": {"rows": 14816, "normal_min_N": 0.07312010435625194, "normal_max_N": 0.07312012041681211, "tangent_max_N": 6.9409051614122175e-09, "torque_max_Nm": 0.0, "penetration_max_m": 3.329152916204108e-06}}
- cyclecontactpairforce/penetrationstats: {"object.table/asset_root|object.block.0/asset_root": {"rows": 1852, "normal_min_N": 0.07312010435797688, "normal_max_N": 0.07312012041486662, "tangent_max_N": 5.944733142611133e-09, "torque_max_Nm": 0.0, "penetration_max_m": 3.329152914427751e-06}}

Allactual contact pairs shown above; no block/fingercontact orbilateralforces inrun03. These statistics do not prove forceclosure/no-rocking. Complete integration9joint states present, but no substep TCPFK orsolverinternaliterate reconstruction. Contact forces N/Nm incontactframe; normals/positions atsolve-time.

## Failure interpretation

The governor exhausts11actual candidates (104shadowsteps); widthspeed isonlyrejectioncause. The464thattempt isrejectedbeforephysicalstep, so no missing actualsubstep record shouldbeinvented. CONTROL_SPEED_UNACHIEVABLE isbounded local searchfailure, notglobalmodelinfeasibility.

Actual compiled binary hash 021fd8d24ec8d55c0c9b6a57f32da517c00ed4e1db3f6b76df6935ba6b395027, samepriorcurrentP0. No blockattachments/mocap orphysicsmutations inobserver source. Earliermanualrun02physicalfeasibility remainsseparate; noAPIreliability/fullP0pass.

Pinned source andrawinput SHA256 incompanionJSON; verdict01preserved. No newphysics/API/tests/private/hidden/sourceedits/run04reads. Stop.


## 主线后续状态（2026-12-10，追加而非覆盖历史审核）

早期报告中的P0未通过/pending是当时结论，原始内容与JSON保留。之后独立 `P0-final-verdict-09.json/md` 对当前单scene原Task3.0十项给出 PASS_WITH_QUALIFICATION（source fe7573f）。当前manual12与真实CaP C01由独立GT证明完整物理链；速度依用户最新原话“速度约束可以先暂缓考虑”暂缓，不改原limits/超速记录。当前完整汇总见 `grasp-stage-validation.md`、`dev-experiment-results.md`。旧Warp/Isaac与当前Native不混认证；生产Episode未记录实际substeps/forces的限制保留。
