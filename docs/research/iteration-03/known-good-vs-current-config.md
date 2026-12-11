# Historical Known Configuration vs Current

**恢复对照完成；完整旧云端known-good为UNKNOWN；当前P0仍未通过。**

2026-12-10T12:45:46.518073+08:00。来源/全hash见本报告JSON和simulator-config-regression.json；无API/测试/新物理运行/源码改动。

| 项 |KI08/1203/1206历史文档|现存20261119Warp成功诊断|现存20261201Native成功诊断|当前P0|
|---|---|---|---|---|
| backend |Isaac/Newton/MJWarp|Isaac/Newton/MJWarp|NativeMuJoCo3.12|NativeMuJoCo3.12|
|强度|README/issue，完整rawUNKNOWN|result/runtime/script读回|Episode setup/runtime/terminal-verdict|MJB/所有导出数组独立读回|
|source|85fe7fa/be550e3短名，完整实际commitUNKNOWN|93429c8ddfd3e65c32a58c4ef6e1b0bc6181e70a|sourcefile hashmatches，wholeGitUNKNOWN|90455ee226609f2f8354b4dadf31deeed998cbdd|
|multiccd|True文档，原flagsUNKNOWN|True声明，script检查disablebit；原数值flagUNKNOWN|原flags/MJBUNKNOWN|disableflags0，3.12disablebit524288未设置|
|cone/impratio|elliptic/10声明|1/10.000000134435878记录|10声明/sourceelliptic，原MJB未知|1/10编译实参|
|clock|完整原runtimeUNKNOWN|1/120 /约1/960 /8|source1/120 /1/960 /8；metadata误写physicsdt1/120|1/120 /1/960 /8|
|mimic|activefingersstaging修复，与passive validation分开|twoequalities/.5/solref.01|passivefingers/twoequalities|passivefingers/twoequalities；仅masterdrive|
|scene|不同cube/stack/mount|47mm两块，base[-.3,0,.97835]|两块，scene9df22f92…|47mm单块，base[-.16,0,.87035]，scenea3ed8a60…|
|speedpolicy|完整oldUNKNOWN|report|report|reject|
|success边界|历史声明不当currentGT|author selfchecktrue、task-onlyqualification|terminal-verdicttrue但tail.25s/fixtureverification|originalclose/openSPEED_LIMIT；P0NOTPASSED|

## 具体来源和差异

- KI08：`E:\Zdragon\CodeLLM-Driven animation\datafarm-native-integration\docs\project-audit\audit-20261209\06-known-issues.md`92–107行。直接历史实验：`E:\Zdragon\CodeLLM-Driven animation\datafarm-native-integration\verification\e2e-block-stack-20261202\README.md`351–434行，multiccd→4contact/pad/.6mmpenetration和elliptic10carry改善是局部旧实验观察，**不推广到本轮**；run1206原config/fullbackend/rawUNKNOWN。
- LocalWarp：`E:\Zdragon\CodeLLM-Driven animation\datafarm-local-debug\runs\stack-local-20261119\solver-substeps-8-full`；script `E:\Zdragon\CodeLLM-Driven animation\datafarm-local-debug\runs\stack-local-20261119\task\rollout_local_solver_substeps8_full.py`与resultSHA一致。版本完整tuple未知，不用当前MuJoCo3.12给旧Warp补版本。
- LocalNative：`E:\Zdragon\CodeLLM-Driven animation\datafarm-native-mujoco\runs\native-mujoco-transfer-20261201`。11965actions/11966states、terminalverdictsuccess但reportpolicy/tail.25s/两个block，不满足本轮strict1s。不对完整历史physicalGT复判。
- Current：`E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-03-grasp-physical\runs\p0-config-current-01`。MJBSHA021fd8d2…、physics995a4b1c…、bindingfile8222b813…；全部fullSHA在JSON；currentcheckedgraph `a3ed8a6031fb96c51b32b92c2afa1d4cdb6622b6b18984f0439f9b93a83c6d33`、runtime `6d7a2c03e9a1a384bb3245fb0c8f85f878635a8fb5992ed34e04f218ff67bc64`、bundle `9c0410e3aa97096f54880d541dee93e6701b8bfac4add00021b386cb360b1e56`。
- Native历史robot/blockXML与current相同；table旧5551dd17…→currentbcba817e…，16→17XMLgeom，新增activecollision_mesh_16；bodymass/inertia相同。资产记录/包key/scene/initials也不同，**不是单变量**。原record变更不自动等于geometry变更，以XML内容为准。
- Current恢复Robot来自20261113，archivee9ce5bb0…；20261203archive6e1817f8…只有文档SHA，本次未找到。恢复robot_profiles默认4子步，但Native不调用它；实际三选项由build_scene/MJB核验，不能误报丢失multiccd。
- MuJoCo3.12multiccd在disableflags中，enableflags0不关闭。当前关键选项与Iteration02复制模型配置匹配；原Native历史flags未记录，不能声称整段历史都一样。
- 原freeze-summary是早期模板，actualcheck为pregrasp，exactgraph/runtime才是episode来源；不能修改字符串重绑。

## 保留失败，P0仍未通过

原worker1import/worker2XML失败、两次widthSPEED_LIMIT全部保留。主代理新run03/04原.002不变、463/477safe候选耗尽，下一run05continuous_ref计划仅按最新直接用户消息记录，未由本审计验算。**全部original失败保留，P0 NOT PASSED。** 主代理width/contact、Dewey物理GT继续；停止历史检索，不全盘遍历、不连旧云端、不改物理或限值。

仅写四个本轮reports产物。均为仿真合成证据，不是real-ready。



## 主线后续状态（2026-12-10，追加而非覆盖历史审核）

早期报告中的P0未通过/pending是当时结论，原始内容与JSON保留。之后独立 `P0-final-verdict-09.json/md` 对当前单scene原Task3.0十项给出 PASS_WITH_QUALIFICATION（source fe7573f）。当前manual12与真实CaP C01由独立GT证明完整物理链；速度依用户最新原话“速度约束可以先暂缓考虑”暂缓，不改原limits/超速记录。当前完整汇总见 `grasp-stage-validation.md`、`dev-experiment-results.md`。旧Warp/Isaac与当前Native不混认证；生产Episode未记录实际substeps/forces的限制保留。
