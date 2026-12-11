# CaP Dev三条独立物理 Ground Truth — FINAL

**needs_fix（原.012全程width符合声明）；实际Lift/Carry/Release/Retreat链3/3成立。** 命令3/3completed、冻结Judge3/3true均单独报告，不能自证物理。

每条全量4924states/4923actions及全部events/contact读审；program c344562b9bcfa5c70e8f809c2e53b4434fb393eb55c363bfbeb604087aad51e8实际hash一致，sourcepin逐module匹配ae01e5b。

|Dev|rootlift m|tail ticks/s|width>.012cycles|peak m/s|
|---|---:|---|---:|---:|
|18109|0.06902354770063412|200/1.6666666666666643|8|.032401607108811965|
|14970|0.06902354770063412|200/1.6666666666666643|8|.032401607108811965|
|17795|0.06902354770063412|200/1.6666666666666643|8|.032401607108811965|

## 具体不符合：每run place8cycles
实际widthadjacentfingerq/time复算，详见JSON逐step/widthbeforeafter/request。峰.0324016071>.012，且8条均超.012*dt+原1e-6m。**纯TCP无activegripperwidthlimit**，因此不是.002request接口拒绝；不是URDFmaster/finger.2关节硬违规。不能拿Judge true、selfcheck、合法TCP target证明全程width符合。不要擅加policy/改raw，保留具体负结果再由main决定授权新run修复。

九关节位置/qvel、实际TCP请求速度、identity/time、gripper.002+原epsilon均通过；close519+release530=1049epsilon-bandcycles。Lift186/Carry93cycles全双侧contactpairs、realrootlift.06902355m；tail200ticks/1.6666666667s，tablecontact/nofinger、drift2.855987e-14m。contact仅cycle_endpair/distances，未记录actual8substeps/force/solverinternaliterates，不借prediction shadow或P006证据。

同scene三标签statecanonicalhash完全相同，是三次记录，不是随机泛化。actor1来自provenancemetadata，未重审APItransport/调用API；程序actualhash与Episode来源绑定已核。manual12报告分开。无Holdout/privatehidden/API/tests/physics/源码策略configraw修改。停止。
