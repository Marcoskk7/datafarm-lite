# Simulator configuration regression — Iteration03 P0

**配置与来源核验通过（有历史缺口）；P0 仍未通过。**

2026-12-10T12:45:46.518073+08:00。只读已有文件/MJB，不运行API或新物理实验、不改源码/旧数据。全部输入hash、实参、实际读取命令见同名JSON。

## 当前来源与实参

P0 `PRUN-20261210-1210-p3iter03-p0config01`，ledger commit `90455ee226609f2f8354b4dadf31deeed998cbdd`；远程基线观测`1aadcf310f6c370d456269cdc1955fc2c6d7d463`；报告时HEAD `fe7573fd730d0796011ea9617ea6e2d46b634043`（主代理并行width变更，不能把旧P0重绑最新HEAD）。build_scene源文本与P0 commit一致：True。ledger dirty_paths318只是保留WSL元数据，未证实318个真实改动。

WSL Python `3.12.3 (main, Jul 15 2026, 23:46:41) [GCC 13.3.0]`，MuJoCo3.12.0，native librarySHA `bd3f702ace8a31e1046f746880387858a981d11b01772a55ebef48ffd55ea5b8`。本次只用 `MjModel.from_binary_path`，没有compile/MjData/step/reset/forward/render。

| 实参 | 独立MJB读回 |
|---|---|
| control / physics / substeps | 1/120s / 1/960s /8 |
| integrator / solver / cone | implicitfast3 / Newton2 / elliptic1 |
| impratio / iterations / tolerance |10 /100 /1e-8 |
| gravity |[0,0,-9.81] |
| multiccd | disableflags0，MuJoCo3.12 mjDSBL_MULTICCD=524288未设置；enableflags0不是关闭 |
| contact | solref[.005,1] /solimp[.95,.99,.001,.5,2] /condim3 |
| mimic |2joint等式，followers6/7→master8，offset0 multiplier.5，solref[.01,1] |
| actuators |6arm kp4000kv80 +1master kp6000kv35；followers无驱动 |
| counts |nq16/nv15/nu7/nbody21/ngeom34/neq2/nmocap0 |

导出的options/bodies/joints/geometries/actuators/equalities/damping/armature/exclusions/pairs全部与MJB匹配。不是未导出字段全核，不是物理成功。

MJB SHA `021fd8d24ec8d55c0c9b6a57f32da517c00ed4e1db3f6b76df6935ba6b395027`；physicsJSON `995a4b1c25693364826c6670bbda243cdf1523deb63da31d0601d14934e37ca4`；binding文件 `8222b813fe954e70477192a03632dff8e2e791e4ae0df00afce38fe525707228`，内部canonical digest `d45004f734432056ababc2405b0d1d1d5fb22e29e0c1056135b7e225bd96d509`（不同对象，均匹配）。原arm限值、master[0,.072]、fingers[0,.0366]未放宽。

block20 world-parent/freejoint9，mass.029814520850777626kg、正惯量、无物块weld/mocap；视觉geom32不碰撞，collisiongeom33=1/1。表static为支撑。实际宽度=0.9999999999932537*(qleft+qright)-2.101073307726242e-7，不等于瞬态master位移。

## 同后端场景与包来源

以check.scene_graph→store为准：`a3ed8a6031fb96c51b32b92c2afa1d4cdb6622b6b18984f0439f9b93a83c6d33`，scene `scene.phase3_live_block_v1`；runtime `6d7a2c03e9a1a384bb3245fb0c8f85f878635a8fb5992ed34e04f218ff67bc64`，bundle `9c0410e3aa97096f54880d541dee93e6701b8bfac4add00021b386cb360b1e56`。currentsummary同ref；config `a9a2f37533879d36f591ed0cb1bc7ed828c7e9bbf747593177fb7d2c62271286` 与runtime initials相同。

Iteration02到P0复制6文件native-config-pregrasp/layout/plan/check/prepared/scene-graph字节相同；三包**36个manifest成员全量匹配**且与Iteration02相同。Robot XML cc08eb0e…、block e2956b98…、table bcba817e…；完整哈希JSON可查。旧freeze-summary为12-09早期模板，含后来未匹配scene/check名称，不能作为actual来源；Iteration02实际check用pregrasp。

## 历史 KI08 和已知配置

KI08现已定位 `E:\Zdragon\CodeLLM-Driven animation\datafarm-native-integration\docs\project-audit\audit-20261209\06-known-issues.md`第92–107行，证据原文 `E:\Zdragon\CodeLLM-Driven animation\datafarm-native-integration\verification\e2e-block-stack-20261202\README.md`第351–434行。旧active fingers只stages master使followers目标0，修复mimic展开/clamp/index排序。Current Native passive fingers不属于该active驱动配置。

20261203release仅改multiccd/elliptic/impratio10，archive6e1817f8…和3robot验证是**历史README声明**；本次未找到完整原archive/run1203/run1206raw/config，明确UNKNOWN。本地实际20261113zip SHA `e9ce5bb0aaad944156f0de6f19ff47330649ea5a8ff8c0522ede3f39f459c722`；恢复包robot_profiles默认4子步未声明那组三项，但Current Native从model.xml+build_scene构建不调用该profile，不能因此判定solver回归。

现存20261119Warp成功诊断保存cone1/impratio10.000000134435878/8substeps、script匹配并检查multiccd disablebit，旧精确库版本/数值flagUNKNOWN；它是Isaac/Newton/MJWarp、两块、differentbase、reportpolicy，不是currentstrictP0。现存20261201Native成功诊断也两块/reportpolicy/tail.25s；旧runtime误写physicsdt1/120与source1/960矛盾，不改原数据。

**当前Native确有三关键选项，未发现从Iteration02丢失的证据；不是已证明因果或完成P0。**

## 原始失败与主代理继续事项

worker1ImportError ArtifactStore（exit1）；worker2mj_saveLastXML No XML model loaded（exit1），零字节XML保留；worker3MJB/JSON成功落盘（exit0）不表示任务成功。Originalclose/open仍SPEED_LIMIT：signedwidthspeed约-.03509451/+.04198456m/s vs .012；open接着failedclose无reset，不独立校准。

最新直接用户消息记录（未本审计验新run）：run03/04width predictor/finersearch保持原.002输入，仍463/477safe候选耗尽；下一run05continuous_ref诊断重锚measured导致openingtarget漂移。**所有original失败保留，P0 NOT PASSED。** 主代理修width/contact，Dewey独立GT；不借旧success、MJB匹配或report模式解除门槛。

## 路径与最小只读复核

当前 `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-03-grasp-physical\runs\p0-config-current-01`；历史integration `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture\runs\integration-scene-01`。命令：

```powershell
$py='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/environments/native/bin/python'
wsl -d Ubuntu-24.04 -- env PYTHONDONTWRITEBYTECODE=1 $py -B -c "import mujoco;m=mujoco.MjModel.from_binary_path('/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-03-grasp-physical/runs/p0-config-current-01/compiled-current.mjb');print(mujoco.__version__,m.opt.cone,m.opt.impratio,m.opt.disableflags,m.opt.timestep)"
```

全部83输入文件末尾hash一致。初次报告生成因Windows无tzdata在写入前停止，未装包，使用明确UTC+08:00；不是物理失败。只写本轮reports。仿真合成数据，非real-ready。



## 主线后续状态（2026-12-10，追加而非覆盖历史审核）

早期报告中的P0未通过/pending是当时结论，原始内容与JSON保留。之后独立 `P0-final-verdict-09.json/md` 对当前单scene原Task3.0十项给出 PASS_WITH_QUALIFICATION（source fe7573f）。当前manual12与真实CaP C01由独立GT证明完整物理链；速度依用户最新原话“速度约束可以先暂缓考虑”暂缓，不改原limits/超速记录。当前完整汇总见 `grasp-stage-validation.md`、`dev-experiment-results.md`。旧Warp/Isaac与当前Native不混认证；生产Episode未记录实际substeps/forces的限制保留。
