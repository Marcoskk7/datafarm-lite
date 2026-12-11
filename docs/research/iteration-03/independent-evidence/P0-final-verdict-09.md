# Task3.0 §7 P0 final09
**PASS_WITH_QUALIFICATION；P0_certified=true**，仅当前单scene初步仿真物理（run06原接口+B07独立fresh开合），0 blocking。当前用户§7十项，纠正08旧A–J。

|条款|结论|证据|
|---|---|---|
|1 Mimic映射|pass|实际followers6/7→master8，两个soft equality×.5，仅master驱动，width两指affine测量/预测误差0。非零soft残差允许。|
|2 正常闭张|pass|B07独立PASS，两fresh合计1200cycles/9600substeps；close/open峰.010342875864/.011496751346m/s，原120Hz检查无违规。|
|3 合理双侧接触|pass_with_qualification|06全程1526双侧ticks/1525正双侧；Lift/Carry689cycles/5512substeps全部正双侧，实际normal/force已审。|
|4 solver无明显异常|pass|06warning0、finite/clock无异常；solve niter最大12，penetration最大.000253330223m。无internaliterates不新增门槛。|
|5 Lift随动|pass|原接口actualblockroot抬升.059713820996m，Lift411cycles/3288substeps正双侧，非target-only。|
|6 Carry不掉|pass_with_qualification|实际横移.037664651392m，Carry278cycles/2224substeps正双侧，无drop；carry相对drift .143842mm，非zero-slip。|
|7 Release解除|pass|release SETTLED5330；最后finger solve3666-sub1；retreat+tail7456substeps支持/nofinger，afterretreat121ticks稳定≥1s。|
|8 原Limits|pass_with_qualification|限值不变；06九关节及原.012width全部cycle/substep量无违规。request.002有1063cycles原1e-6m epsilon带，带外0，不称strict.002PASS。|
|9 无hiddenattachment|pass_with_qualification|block20freejoint9/nmocap0，仅robotjoint等式，无blockweld；已审callback无reset后attachment/state改写，同modelhash。非全mutablemodel逐步指纹证书。|
|10 真实simlogs|pass|06全量288383149bytes trace6262cycles/14583events及379785535bytes substeps50096rows独立已审；B07独立完整日志+hash/source匹配，05失败保留。|

限定：.002不称strictPASS，1063cycles原epsilon带/带外0；softmimic非零允许。B07 .012为120Hz原policy，960Hz .01547/.01631仅诊断；pureTCP无active.002。无internaliterates/全mutablemodel逐步指纹不伪造，不把普适可靠性、zero-slip、real-ready、fullsuite/生产Episode新增为P0gate。

Source `fe7573fd730d0796011ea9617ea6e2d46b634043`；model `021fd8d24ec8d55c0c9b6a57f32da517c00ed4e1db3f6b76df6935ba6b395027`。B07独立SHA `642009515fd33674df47f46aa90bd9645f147143f56df4cc97067b45ecdb36ab`。完整source/rawmanifest与真实执行身份在JSON；08/06及05负例保留。后续源码变更新pin，不重绑旧run。

仅读已完成06/07/08，无重跑大trace/API/tests/physics/源码改动。09保存并readback；停止。
