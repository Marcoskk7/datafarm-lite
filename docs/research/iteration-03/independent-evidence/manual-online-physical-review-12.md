# Manual online12 独立物理审查 — FINAL

**pass_with_qualification：命令exit0、实际物理链成立、保存Judge true，三者分列。** 新sourceae01e5b，手写expert4027ed63，Episode4b1b1758；不借旧P0fe7573f。

全量Episode **6263states/6262actions/14948events**读审。九关节原q/URDF-profile qvel、time/action/pre/post/targets/identity、原.012width及gripper.002+原epsilon检查无违规。Close/release1063cycles仍处原epsilonband，非strict.002PASS。

实测rootlift **.059713820996m**；Lift411+Carry278cycles双侧真实contactpairs完整保持。释放后退避结束6141，tail121ticks/968expectedintegrationsteps（**Episode未保存实际substeps，不宣称已审968**），实际1.0083333333333329s，全部tablecontact/nofinger，blockdrift1.016119455e-14m。真实cyclecontactpair/distances支持保持；未记录contactforces/solverinternaliterates，不伪造positiveforce证据。

Capture完整manifest3134frames（每camera1567）；1567sourcecallback逐文件hash及liveqpos/qvel/block/ctrl、measuredstate与Episode一致，frame时间/状态绑定无误。live_state_sha256与state_sha256属于不同对象，最初直接比较无效已明确纠正，不是真实mismatch。不做PNG视觉/校准/生产admission认证。

lineage：manual11被canonicalID在factory/physics前拒绝；12是新attempt，11负报告不改。既有Task3.0六报告见11inventory均存在，不重复试验。保存Judge true仅另列，不用于独立物理计算。0API/tests/physics/privatehidden/source策略configraw改动；停止。
