# Iteration03 当前范围交付 — 完整物理链与工程验证

**当前结论：完整物理链 INITIAL SUCCESS；代码 CI 已通过。速度按用户要求暂缓。此交付仅当前配置/物理链/真实 CaP Dev 与工程修复范围，不是所有阶段端到端通过或数据集 admission。**
全部交付为仿真合成数据，不是real-ready、不是真机可靠性认证。

## 1. 版本与有效范围
- remote Iteration02基线：`1aadcf310f6c370d456269cdc1955fc2c6d7d463`，本分支`feat/phase3-grasp-physical-reliability`。
- P0独立物理资格source：`fe7573f`；manual12/CaP01物理与online capture source：`ae01e5b`；导出内存修复source：`627288a2163b81647f5776f4d648e7fc504499f1`。
- 用户最新原话：“速度约束可以先暂缓考虑”。不更改RobotLimits，不删除原超速/负结果，不称速度安全。被暂缓草稿runtime/deferred-passive-aperture-16仅归档，未激活。
- 用户上下文澄清是对话窗口；仓库projection已revert，不恢复。仅18109/14970/17795公共Dev，无Holdout、新任务、训练、PR或main merge。

## 2. 当前逐项验收
|项目|状态|实际证据|
|---|---|---|
|分支/来源|通过|独立分支从实际远程Iteration02 HEAD 1aadcf310f6c370d456269cdc1955fc2c6d7d463出发|
|实际模拟器配置|通过（历史缺口限定）|Native MuJoCo3.12.0；actual MJB反序列化/options/body/joints/geom/actuator/equality数组匹配，不只读模板|
|Task3.0 P0|PASS_WITH_QUALIFICATION|独立P0-final-verdict-09：原十项、真实lift/carry/释放与稳定；原.002epsilonband不称strictPASS|
|同后端场景|通过|integration-scene-10 prepare/plan/check，SceneGraph a3ed8a60…|
|Mimic/Actuator/宽度口径|通过（soft mimic限定）|fresh B07两向2/2；measured两finger仿射宽度/firsttick预测/后检查；不驱动followers|
|真实接触抓取/搬运/释放|INITIAL SUCCESS|manual12独立1/1；真实仓库CaP C01独立链3/3；固定scene不宣称泛化|
|Judge数据流|通过|真实author+独立review freeze10；新Episode source-bound评估；每条9predicatestrue；GT另全量核对|
|速度合规|暂缓、未认证|CaP每条place8cycles>.012，peak.032401607m/s；原needs_fix/原raw保留|
|Native在线RGB|通过（采集数据流）|同 advancing MjData，head/wrist每4ticks+freshterminal+closeflush；非RTX/offline replay|
|HDF5及数值对齐|限定通过|manual3134frames/2.761GB；CaP181092464frames/2.175GB，独立全部数值/帧映射，RGB抽样范围另列|
|视觉可用性/像素标定/腕部遮挡|未验证|关键帧定位与字节一致不冒充亲眼视觉；工具当前返回encodedpayload；不扩大几何/RTX修复|
|导出器内存修复|软件通过|627288a：逐帧decode+HDF5hyperslab；70tests/no skips；独立静态reviewpass，不声称生产RSSbenchmark|
|CPU全量|远程通过；本地超时|CI48522582840 sourcec01090b：2295passed/35skipped/161subtests；本地CPU18在1800s/~59%超时，1385已完成pass，不称本地全绿；旧06/11保留|
|lint/audit|通过|CI11rules0violations、824files/54prompts/8roles/0errors；WSL7contracts kept0broken、835files/54prompts/8roles/0errors|
|远程交付|代码已推送；文档收尾单独读回|代码c01090b远程一致且CI已通过；仅普通push本独立分支，不创建PR、不改main|

## 3. 真正使用的物理参数与快照
实际control dt=1/120s，physics dt=1/960s，8substeps；implicitfast；Newton solver100iterations、tolerance1e-8；elliptic cone、impratio10。Gravity[0,0,-9.81]；contactcondim3、solref[.005,1]、solimp[.95,.99,.001,.5,2]；disableflags0包含multiccd未禁用。两个joint equality follower→master multiplier.5，masterkp6000/kv35，6armkp4000/kv80。

47mm block为world-parent自由刚体/freejoint，mass.02981452085kg、正inertia、collision1/1，nmocap0，无blockweld。原robot限位保持，softmimic非零不冒充刚体同步零误差。

- compiled-current.mjb SHA `021fd8d24ec8d55c0c9b6a57f32da517c00ed4e1db3f6b76df6935ba6b395027`
- effective-physics.json SHA `995a4b1c25693364826c6670bbda243cdf1523deb63da31d0601d14934e37ca4`
- robot URDF source SHA `d6aa3c4b194211adf9f2334c35c9ff928efca2ba270322b89e8b8af9510da17e`
- currentSceneGraph SHA `a3ed8a6031fb96c51b32b92c2afa1d4cdb6622b6b18984f0439f9b93a83c6d33`
- runtime SHA `6d7a2c03e9a1a384bb3245fb0c8f85f878635a8fb5992ed34e04f218ff67bc64`
- assetbundle SHA `9c0410e3aa97096f54880d541dee93e6701b8bfac4add00021b386cb360b1e56`

完整碰撞/exclusion、friction、inertia/armature/damping/equality配置在simulator-config-regression.json与实际physics snapshot，机器人模型包36member逐哈希匹配。旧Warp/Isaac与Native不混参数效果，历史完整cloud known-good原包缺失明确UNKNOWN。

## 4. Dev真实数据与来源
CaP run `PRUN-20261210-1628-p3iter03-cap01`：1actorcall，1candidate，3retainedattempts，0pending/brokererrors；SearchRunner→XH→Broker→bwrap→scene_job/nativeEpisode实际执行。
model fyp-gpt-6.1-sol，response resp_d6578b949083ad9ab7a73fd4，input4247/output2164/total6411tokens，latency69.476s；选用program c344562b9bcfa5c70e8f809c2e53b4434fb393eb55c363bfbeb604087aad51e8，未注入手写initialprogram。

|Dev|Episode SHA|Judge|独立GT|
|---|---|---|---|
|18109|e9ddc51dfccd59c35380a925dff97b1d939c287d0ab0d979cdef11bd4ccc40c5|9/9true|完整链成立，速度单列暂缓|
|14970|22e6ca67aeeed359cc849919197cdab50d25fbe87def129c8492b212dc34e667|9/9true|同上|
|17795|f7ad0d2878f6a82d94532d80e76af1f42fde01f931a5888138744907eb501324|9/9true|同上|

每条4923actions/4924states，actualrootlift .069023548m，Lift186/Carry93cycles双侧contact，afterretreat200ticks=1.66667s table/no-finger稳定。三条canonicalstates相同，仅固定scene重复。
manual12手写对照另列：6262actions/6263states，lift.059713821m，carry.037664651m，retreat后121ticks/1.00833s，Episode4b1b1758…；不计作CaP来源。

## 5. 图像—动作对齐与数据读取
manual全部22state/actiondataset及全frame/callback/hosttime/extrinsics核对；另一独立audit3134RGB逐像素原PNG一致。CaP24state/action/contact/eventdatasets全部、2464frame映射全部、6张RGBinitial/mid/terminal抽样一致；7396外部inventory未全量复哈希。manual额外9406inventory150s超时保留。

原time告警来自审核arange/120与源arange*(1/120)浮点公式差异，max7.1054e-15s，按源公式array_equal true；未修改任何数据。图像在states，前一action[s-1,s]；initialaction=-1。observationinterval[s_prev,s]保留四tick actions；terminal独立frame，非CFR尾帧复制。

```python
import h5py
p = r"E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-03-grasp-physical\hdf5\cap-dev18109-online-16.h5"
with h5py.File(p, 'r') as f:
    g=f['frames/camera.left_wrist/online']
    i=0
    print(g['control_step'][i],g['time_s'][i],g['action_index'][i])
    rgb=g['rgb'][i]  # 单帧读取，不读整段
    print(rgb.shape, f['meta'].attrs['dataset_admission'])
```

manualHDF5 SHA `a76940ebf1102573089b088b87b3c509b4928afb9cd335cb261fa3380f58fc39`；CaPHDF5 SHA `b046a5a51604ea6c887e905451f9dd0887ed433294b9cf0f7bc1000ef9cdebb9`。不得重绑定到新exporter源码；它们确实由ae01e5b运行发布。

## 6. 负结果与长期卡点
- P001..05safe候选耗尽/openref漂移/nonconvergence保留；06单变量extendbudget是新attempt，不覆盖05。
- manual11schema拒绝大写attemptID，physics前失败；12合法新child；不放宽validator。
- contextprojection撤销；speed13SIGTERM无结果；export11partial保留；export16新child同sealedEpisode重导成功。
- CPU06原13failed/2141passed/12skipped/34errors；CPU11约34%SIGTERM没有result，不能称pass。
- SIGTERM独立triage确认同秒globalOOM，2GBswap耗尽；直接sender和OOM→TERM链未确证。POSIXsession不等于cgroup隔离，当前/init.scope OOMPolicy=stop值得后续资源隔离诊断，不擅改系统policy掩盖失败。
- exporter全decodedRGB+stack是明确源码资源风险；改为逐帧后softwarepass，Episode/manifest仍驻内存，不称总体O(1)或所有OOM消除。
- 目前不再长期卡在抓取/P0/Judge冻结/远程CI。WSL本地全量suite的9P跨盘I/O仍是基础设施限制，视觉质量/遮挡/RTX仍未认证；这些限制不混为当前物理链失败。

## 7. 实际命令与最短复核
本run全部launch脚本含register+ledgerlaunch，已使用的runID不可重复launch。恢复先查当前ID，不重复付费/API：
```powershell
$w='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-03-grasp-physical/runtime/wsl-python-11.sh'
$r='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-03-grasp-physical'
wsl -d Ubuntu-24.04 -- bash $w tools/datafarm_runs.py --root "$r/runs/ledger" status PRUN-20261210-1750-p3iter03-fullcpu18 --gaps
# 专项复跑（software fixture；不物理/不API）
wsl -d Ubuntu-24.04 -- bash $w -m pytest tests/test_hdf5_native_online.py -q --tb=short -p no:cacheprovider
# 独立已有CaP HDF5只读复核（不重导/不重采）
wsl -d Ubuntu-24.04 -- bash $w "$r/reports/cap-online-hdf5-independent-review-16.py"
```
P0实际运行launch-p0-duration-06.py/p0-contact-duration-06.py；freshB07 launch-p0-gripper-motion-07.py；CaP launch-cap-dev-01.py/run-cap-iteration03-01.py；manual launch-manual-online-canary-12.py；HDF5 launch-cap-export-16.py/export-cap-online-16.py。这些历史脚本和ledger包含实际argv/config/sourcehash，原目录拒绝覆盖。新复跑必须新child/新output保留来源，不直接重用launcher。

## 8. 产物索引与工程交付
实际数据root：`/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-03-grasp-physical`。源checkout文档仅保存公开汇总、索引，不上传大型HDF5/隐藏Judge/凭证。16份所需报告均位于reports/；manifests/iteration-03-delivery-checkpoint-17.json保存公开报告hash和来源；完整Gitdiff存在manifests/iteration-03-source-diff-17.patch。

独立review原件：P0-final-verdict-09、manual-online-physical-review-12、cap-physical-ground-truth-11、cap-independent-dev-11、native-online-hdf5-independent-review-12、manual-online-image-alignment-review-12、cap-online-hdf5-independent-review-16、native-online-hdf5-streaming-independent-review-17、concurrent-worker-sigterm-triage-13。

这是**当前范围的工程交付，不是全阶段最终PASS**。不运行Holdout。


## 9. 最终软件验证与范围声明（20）

- 验证代码SHA：`c01090ba95470bb58da77d2e11fe3159cf1eb582`；实际 [CI48522582840](https://github.com/Marcoskk7/datafarm-lite/actions/runs/48522582840) **success**，2295passed/35skipped/161subtests passed，454.86s。
- 原27个缺少MuJoCo失败已由显式安装3.12.0与版本检查修复；旧日志保留。没有删除或skip新增回归测试。
- WSL独立软件gates19全部exit0；本地fullCPU18只完成1385passnodes后1800s超时，不能拿远程全suite通过涂改它。
- 最终文档提交仅docs，不改变已测src/tests/.github配置。后续CI若运行，需另列commit/run，不冒充上面已通过的CI。
- 真实CaP仅一个API生成、一个candidate、三个公共Dev；三条固定scene状态相同。**3/3只表示这次固定场景的链路/初步能力结果，不是泛化成功率**。
- 速度原needs_fix及每条8cycles超速保留；当前暂缓不等于修复或安全认证。原Robot Limits不改；contextprojection源码已撤销，不恢复仓库上下文专项。
- 原始生产Episode与HDF5绑定ae01e5b；后续627288a导出内存修复仅有软件/静态审查与CI证据，未重跑大型生产RSS，不能把旧文件算新导出器产物。
- Native EGL在线采集与有界HDF5对齐通过；视觉可辨、像素标定、腕部遮挡、Isaac RTX、正式dataset admission、真机可用性均未认证。未创建全阶段delivery/admission证书。
- 独立公开证据副本位于`independent-evidence/`；新报告/哈希索引为`iteration03-ci-final-20.md`、`delivery-checkpoint-20.json`。旧checkpoint17及旧失败不覆盖。

### 最短状态复核（只读，无重采集）
```powershell
git status --short
git rev-parse HEAD
git ls-remote origin refs/heads/feat/phase3-grasp-physical-reliability
gh run view 48522582840 --repo Marcoskk7/datafarm-lite --json status,conclusion,headSha,url
```
