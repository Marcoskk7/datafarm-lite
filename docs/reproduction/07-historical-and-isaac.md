# 历史 run-1206 与当前 Isaac 环境准备度（Phase 2 / G12、G17）

本节检查基线为 `67a2753cb7760c5e216d1bbb5e5a10342c012557`。证据目录：
`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction/backend-audit`。
只读历史证据，没有SSH旧服务器、调用新LLM、重装Isaac、升级driver/global Python或修改历史输入。
**最终进度（fresh05）：G17 PARTIAL。** 原ground USD与两张原纹理取得并绑定同字节本地locator，attempt04外部获取阻塞已解除；真实仓库Episode Record/字段验证及State HDF5读回PASS。Isaac同后端Scene Check的漂移/穿透FAIL、短保持控制JOINT_LIMIT/failed分别保留。现有物理/控制不合格不是基础设施fallback，不继续修改physics、criteria或limits来通过。RTX仍独立BLOCKED；完整任务、Judge、Action Replay和图像验收未执行。04原失败只作历史证据，不再作为当前唯一阻塞。

## 1. run-1206：源码可恢复，原样入口 BLOCKED

实际 `git rev-parse 'be550e3^{commit}'`：
**`be550e33d9aac01de7baed026149c12557f5d2d0`**。
当前和该历史 SHA 的 Git tree 均能读取历史 README；历史 source 是 clean `git archive be550e3` 的 `repo-be550e3`，不是 merge head `69b1d34`，也不是当前 main。

源码依据：`verification/e2e-block-stack-20261202/README.md:508–566`。
原结果只作为**历史文档报告**：accept 7718 states；Judge STACK_SATISFIED；8 videos（head/third_person×两材质×两灯光），每1930帧；76 MB HDF5；gate pass；one accept seed；action replay unverified。expert不是CaP生成。短hash不能猜全hash，必须从原store取回完整ref。

| 必需项 | 本次实际可得性 | 阻塞/恢复方法 |
|---|---|---|
| 完整源码 | PASS：完整Git commit存在，可 archive | 用独立历史源码目录；不切换当前workspace |
| 原 `e2e.run-1206.json` | 本地未找到；be550e3和current tree无原文件 | 从原实验备份/授权持久卷取回并核hash；`e2e.json/e2e.manual.json`仅模板，不可冒充 |
| 原 WORK / ArtifactStore | BLOCKED 本地恢复入口；旧 `/opt/data/private/isaaclab/e2e-block-stack-20261202/run-1206`、lab30卷存活 UNKNOWN | 由有权限的宿主定位原卷/backup；需递归store闭包，不止JSON ref |
| 原 Task、Expert、Frozen Judge、review receipts、accept Episode refs | 未得到原run原件/完整hash | 取回原run闭包后验证source/ref关系；不重生成替换为Exact |
| 原 AIRBOT 20261203 包与 scene/config/source绑定 | 只有历史线索，本地其他版本不等价 | 验证原delivery/URDF/USD/mesh/profile pins；许可未知则不公开 |
| 原完整环境lock | 历史Python3.12.16、Lab3/Newton-MJWarp等线索，不是完整锁 | 原环境manifest/package wheel版本核对；当前WSL3.12.3是差异 |
| 原 HDF5/render/gate原件 | 未恢复；README短摘要存在 | 从相同run备份恢复，不用Native Smoke HDF5或其他Isaac Episode代替 |
| provider config/credentials | 不探查/不复制 | 部署配置须独立安全恢复；普通备份不含key，付费调用不自动重复 |

`historical-run1206-discovery.json` 保存限定文件名搜索：本部署 runs/server-runs/runtime-20261208/runtime-20261209；有无关文件名含1206，但没有原run目录或原config。此结论不意味着所有磁盘/服务器都丢失，旧服务器**UNKNOWN**而非“确认销毁”。Phase1审计对应来源在 `phase1-historical-index.log`。

**历史 inventory 子检查：PASS（只表示准备度盘点、缺失项和阻塞入口明确，不是 G12 整体验收 PASS）；最终 G12：BLOCKED / Historical Reproduction Readiness：NOT READY（必要原始输入未恢复）。** 以本页第 8 节、[最终验收矩阵](10-acceptance-report.md)及 `evidence-index.json` 为当前门槛；保留此前子检查结果，不宣称历史原样/近似重跑完成。

真实可执行的第一步（只恢复源码，不启动模型/实验）：

```bash
git cat-file -t be550e33d9aac01de7baed026149c12557f5d2d0
# 新目录由操作者显式指定；archive可送到该目录，不改当前checkout。
git archive be550e33d9aac01de7baed026149c12557f5d2d0 > "$NEW_ARCHIVE_PATH"
```

后续生产入口应在**原config和完整store已恢复并核验**后依照该SHA的CLI使用，不能提供缺原配置的伪“一键复跑”。现有e2e runner支持 `python tools/e2e.py --help`（实际脚本以 `tools/` 为准）；此处不生成近似Block Stack config、不提交旧付费请求。原件缺失时入口fail-closed：停止对应历史运行，继续当前Native基础设施。

## 2. 当前安装 / 硬件实际核验

| 项 | WSL现有Isaac环境 | Windows现有Lab环境 | Windows独立完整Sim环境 |
|---|---|---|---|
| interpreter | `/home/ubuntu/.venvs/datafarm-isaac-20261205/bin/python` | `IsaacLab-3.0/.venv/Scripts/python.exe`（E盘） | `datafarm-runtime-20261208/isaacsim/venv/Scripts/python.exe`（E盘） |
| Python | 3.12.3 | 3.12.10 | 3.12.10 |
| Isaac Lab release / component |源码v3.0.0 / isaaclab28.0.0 |同源码 / component28.0.0 | 未安装Lab |
| Newton / Warp |1.6.1 /1.17.0 |1.6.1 /1.17.0 |1.6.1 /1.20.0 |
| Torch / CUDA runtime |2.11.0 / CUDA13.0（实际import） |2.11.0+cu130 |2.11.0 |
| MuJoCo |3.12.0 |3.12.0 |3.12.0 |
| NumPy / Pillow / h5py |2.5.5 /13.0.0 /3.16.0 |2.4.6 /12.3.0 /3.16.0 |2.3.1 /12.3.0 /无metadata |
| Pydantic |无metadata |2.14.0a1 |2.14.4 |
| Isaac Sim |无isaacsim/isaacsim-app metadata/module |只有asset-isolated和robot-schema6.2，namespace不能算完整Sim |isaacsim+isaacsim-app6.2.0.0，真实模块路径存在 |

Lab源码 SHA：`e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4`，`VERSION=3.0.0`，tag `v3.0.0`。component发行版版本28.0.0 **不是** release28；不能据发行版字段替换SceneGraph版本。

GPU：Windows与WSL均实际报告 **RTX 4060 Laptop GPU / 8188 MiB / driver596.49**。WSL Linux `6.6.87.2-microsoft-standard-WSL2`，系统 Python3.12.3，torch.cuda.is_available=true。只读探测没有更改driver或全球环境。`nvcc` 未发现不等于torch所带CUDA13不可运行。

上述是**已有环境**，不能作为主任务“干净安装完成”的证据。WSL Pillow13超出当前仓库 `<13`，Pydantic等workflow缺失；只执行最小加载/控制所需端口，不混入Core/Native标准环境。

证据：`wsl-installed-runtime.json`、`windows-installed-runtime.json`、`windows-full-isaacsim-runtime.json`、`windows-isaacsim-distributions.log`、`isaaclab-git.log`、`wsl-runtime-import.log`、`wsl-hardware.log`、`windows-hardware.log`。

## 3. 当前 WSL Isaac 最小实际运行

Scope：**Current installed runtime Smoke / Approximate relative to historical environment**；不是 run-1206，不是完整任务，不是 Native fallback。

| Attempt | 实际结果 | 处理 |
|---|---|---|
| `isaac-minimal-01` | FAIL，parser不接受旧 `--headless` | 当前Lab launcher实际使用 `--visualizer none`；保留原错误 |
| `isaac-minimal-02` | FAIL，Warp cache落到 `/warp`，PermissionError | Windows→bash变量传递导致路径错误；使用显式 env argv及脚本内 `wp.config.kernel_cache_dir=OUT/warp-cache`，不改全局或历史缓存 |
| `isaac-minimal-03` | PASS：加载 AIRBOT Single，simulation.reset，4次观察经当前 `validate_robot`，3个position hold step，dt1/120 | 独立E盘输出/runtime log/cache；180s timeout边界；退出0且实际state.json PASS，两者核对 |

`isaac-minimal-03/state.json` 明确 `sealed_episode=NOT EXECUTED`、`render=NOT EXECUTED`。`robot-observations.json` 保存实际binding、目标和q/dq/TCP/gripper，不伪造完整SceneGraph实体/contact/Episode。固定articulation root COM velocity设零是运行时提示，不是本次改源/改物理。

**minimal-03 原结果仅 PARTIAL；attempt04 为 BLOCKED，最新attempt05见第7节**：已真实完成 load/reset/observe/短保持控制，但未完整 Episode capture 和字段检查链。Isaac物理 readiness仅该最小端口 **CONDITIONAL**；不得标整个Isaac READY。这是minimal03当时的能力边界；fresh05已补真实完整最小Episode（见第7节），没有跨backend伪补。

本次实际命令（新attempt文件/目录，原失败全部保留）：

```powershell
wsl -d Ubuntu-24.04 -- env PYTHONUNBUFFERED=1 `
  'XDG_CACHE_HOME=/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction/backend-audit/runtime-cache' `
  'WARP_CACHE_PATH=/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction/backend-audit/runtime-cache/warp' `
  timeout --signal=TERM --kill-after=10s 180s `
  /home/ubuntu/.venvs/datafarm-isaac-20261205/bin/python `
  '/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction/backend-audit/isaac-minimal-03.py'
```

已完成脚本 `OUT.mkdir(exist_ok=False)` 拒绝覆盖，再跑需新attempt ID/输出目录，不重复原目录。final-process-readback确认无本任务残留进程。

## 4. RTX独立 BLOCKED，不能从物理/Native推出READY

Windows独立Sim6.2确实已安装，但本设备 **8.59 GB < checker最低10 GB**，来源是原始 `compatibility-001/stdout.log`；本次当前GPU仍8188MiB，未满足同版本门槛。原始excerpt存入 `historical-rtx-compatibility-excerpt.log`，没有再次启动不合规RTX重试。

旧 `rtx-smoke-001` stdout/terminal 有**退出0**，但空 `rgb.npy` / `cannot write empty image`、DLL加载失败。退出码0不是图像输出PASS。该日志是历史失败，不能说本次重复失败；本次只读核验，RTX **BLOCKED / NOT EXECUTED**。

原因分列：
- 已证实硬件阻塞：显存不足当前Sim6.2 checker门槛。
- 历史独立环境缺陷：`omni.scene.optimizer.core` DLL加载失败；长路径为既有调查方向，不宣称唯一根因。
- 空RGB：可能涉及annotator/render product同步，未独立证明由DLL/显存唯一导致。
- WSL当前没有完整Kit `isaacsim`模块；Newton GPU物理可以kitless启动，不代表RTX/Vulkan可用。

下一步最小条件：满足Sim6.2 checker门槛的GPU/driver与完整相同版本runtime；在新E盘短路径输出做最小非空RGB及后续源状态回放/相机对齐。当前不大重装、不升级driver、不关闭check或弱化隔离，也不使用Native EGL结果替代RTX。

**Isaac RTX Readiness：NOT READY（当前硬件前置不满足，图像未验证）。** 已授权硬件满足时才能继续，Phase2其他独立任务继续执行。

## 5. 与主任务资源闭包结果的边界

主任务提供的最新执行进度（本独立执行没有重复其备份/恢复）：Native资源恢复339 files，pack故障注入后的恢复PASS。该结果应由主任务原始manifest/日志验收，本节不代其认证。

主任务递归发现的另一个历史回放依赖链：`f7a8e… Episode → 58fa… → f40fd7… SceneGraph 缺失`。旧Episode/HDF5数据本身可读与其完整Exact Reproduction依赖闭包是两项检查；前者PASS不能消除后者BLOCKED。此链不是本文成功读回的 `bd56eac…` Native diagnostic Episode，也不代表已恢复 run-1206 原始config/store。保留原始ref/数据，不用近似SceneGraph或Native新结果替换缺失历史输入。

## 6. 补测 attempt04：完整Episode录制前置实证阻塞（替代仅PARTIAL停止结论）

按任务书补测 `record_scene_episode` 前置链，没有直接把robot-only观察包装为Episode。复用 unchanged layout/原AssetRecords/原机器人包/原碰撞wrapper：新目录 `backend-audit/isaac-minimal-04/scene`，复制12个内容寻址资产产物；输入locators明确记入 `isaac-minimal-04/input-bindings.json`。这不是Native资源迁移验收或历史run复现。

实际 `tools/scene_assemble.py plan`：**PASS**，5/5 IK + footprint；原reach/layout不改。实际同后端 `check --backend newton_mjwarp --visualizer none` 用默认原检查参数，**240s timeout / exit124**；没有 `scene/check.json` 或 `scene/scene-graph.json`。

为明确归因，做独立75s诊断、35s faulthandler栈采样。实际主线程：

```text
scene_assemble.py:202 InteractiveScene
 -> spawn_ground_plane (Isaac Lab from_files.py:274)
 -> add_usd_reference
 -> retrieve_file_path / localize / _download_file
 -> omni.client.copy (omni/client/__init__.py:420)
```

缺失/不可取得的原资源为Isaac Lab默认地面USD：
`https://omniverse-content-production.s3-us-west-2.amazonaws.com/Assets/Isaac/6.2/Isaac/IsaacLab/Environments/Grid/default_ground_plane_checker_v1/default_ground_plane.usda`。

该URL单独15s读取，实际TLS握手超时（URLError），未获得文件。限定缓存检索（Lab cache/assets、历史SimReady assets、restored Native339files资源根和WSL用户cache）均无原 `default_ground_plane.usda`。**网络/服务原因已定位至实际等待资源/调用栈；TLS底层根因尚未证明，不把它归为GPU不足。**

仓库 `adapters/sim/isaac_scene.py:48` 默认 `GroundPlaneCfg()` 引入该资源；Native地面不需要该USD。`entry/scene_rollout.py:record_scene_episode` 会严格load_scene校验backend/asset bundle/URDF、匹配SceneGraph runtime、Task/request、Expert source，并使用真实SceneMeasurements/Recorder；本次未绕过这些检查或修改核心源码。

**attempt04当时结论：BLOCKED（完整Episode前置缺失）；现有robot-only物理最小运行仍为有限PASS。最新attempt05见第7节。** 无完整checked SceneGraph/runtime，`record_scene_episode`未执行、sealed Episode不存在。这不是“硬件不可用”：GPU已能运行minimal03；是此source-bound场景链实际依赖的外部地面USD未取得。不会改成Native图像/轨迹、fake contact/geometry或自造floor来通过。

实证文件：`isaac-minimal-04/state.json`、`isaac-minimal-04-plan.log`、`isaac-minimal-04-scene-check.log`、`isaac-minimal-04-stack.log`、`isaac-minimal-04-ground-resource.json`、`isaac-minimal-04-ground-cache-discovery.json`、`isaac-minimal-04-wsl-ground-cache.log`。

下一条最小命令（同WSL解释器，以原URL连接恢复为前提；只检查依赖，不创建Episode）：

```powershell
wsl -d Ubuntu-24.04 -- timeout --signal=TERM --kill-after=5s 25s `
 /home/ubuntu/.venvs/datafarm-isaac-20261205/bin/python `
 '/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction/backend-audit/probe-ground-resource.py'
```

首次取得原地面资源后，应按完整USD依赖定位/核hash、在新attempt目录重跑 unchanged `scene_assemble.py check`，取得实际通过的Isaac SceneGraph/runtime，然后使用现有 `record_scene_episode` + SceneMeasurements录制最小Episode并字段读回。此为attempt04当时的恢复步骤，已由fresh05原资源获取/locator绑定解除；不再要求重复04。没有生成缺前置的空桥接CLI或伪可执行命令，不新增无实际验证的runner。failure attempts/日志保留，已停止本任务模拟进程。

## 7. fresh attempt05：原始依赖恢复、真实完整Episode与物理失败分别验收

主任务通过Windows原URL取得默认ground USD，3369 bytes：
`8d86d2473acd68f6e4f3763c52347eee283b521303c56d29b8bd733c72811636`。
本独立执行继续从同URL相对路径取得两张**原始纹理**，不是生成/替换资源：

| 原member | bytes | SHA-256 |
|---|---:|---|
| `Materials/Textures/default_ground_plane_albedo.png` |2129|`77e892ff1af1b2495b85d62b4db2666fc3f890db0810a528b4f5deb789cc8d33`|
| `Materials/Textures/default_ground_plane_roughness.png` |1386|`05174665e989af098f6e0a3d38ebfe09d3e8ce71a7bc2c3e65bbebe74b113a27`|

原目录结构保存为 `backend-audit/original-ground-closure/`，源USD字节不改。USD introspection解析两张纹理；`OmniPBR.mdl`在通用USD resolver下unresolved，但实际安装的 `ovrtx/bin/library/mdl/Base/OmniPBR.mdl` 已找到并保存hash/bytes（`original-ground-shader-binding.json`），**不据此宣称RTX已验证**。

唯一部署变量：在新场景配置实例的 `GroundPlaneCfg.usd_path` 指向同字节原地面本地副本；不改地面geometry/碰撞/材质参数、solver或阈值。主源码无修改。绑定文件：`isaac-minimal-05/ground-locator-binding-fixed.json`。首个wrapper误用类属性导致AttributeError，原 `isaac-minimal-05-scene-check.log` 保留；修正仅定位实例字段，记录到另一fixed日志。

fresh05源码实际执行SHA **`d5e6d085761497c19ec9929731ff4ed771d82c4f`**（主任务已提交的当前worktree），不是初始67a2753；Episode内另有实际23个source module哈希，wrapper/script哈希见`isaac-minimal-05/state.json`。

### 各检查独立结果

| 项目 | 实际结论 |
|---|---|
| 原地面USD+两张纹理获取 | PASS，Windows transport在线原资源；WSL原TLS timeout04不回填 |
| Plan | PASS，原layout5/5 IK/footprint |
| Isaac同后端Scene Check | **FAIL / exit1**：240步静置，drift **0.007596 m > 0.005 m**，penetration **0.006621 m > 0.003 m**；原阈值不改；不是外部下载阻塞 |
| SceneGraph持久化 | 真实检查的失败状态保留，ref **`3953b2f10d6513272ce1df2fe74ee376e07bc21fd8bce72e8dfe2f68dc47ced2`**，不是qualified PASS SceneGraph |
| 最小实际Episode Record | **PASS（仅记录/字段链）**：现有 `datafarm.entry.scene_rollout.record_scene_episode` +真实 `SceneMeasurements`/`IsaacRobotAPI`/`EpisodeRecorder`；2 states /1 action，完整N+1 trace，SI/world，9joint q/dq、TCP/夹爪、4实体root/link/joint及每state7contacts；无fixture/伪观测 |
| 短保持动作 | **FAIL / JOINT_LIMIT**：第一步真实测量事件`measured_joint_position_limit`；保留原termination=`failed`，raw judgement=`unverified`，不削限位/放宽slop来通过 |
| State HDF5 | **PASS（仅派生数据读回）**：`datafarm.episode-hdf5/1`、27 datasets 与Episode值/dtype精确一致；无图像 |
| Judge/RTX/Production/完整任务 | NOT EXECUTED或BLOCKED；此次可信Host人工诊断expert，**不是bwrap Agent生产、不是CaP、不是task成功** |

实际sealed Episode：
**`7c566bec344b8349e8885a12145b1732901017e25ff335b21939d38a9483434f`**。
HDF5：`isaac-minimal-05/capture-01/episode.h5`，SHA
**`4b3c0289ef772b5d6eb135333f0e178d2dde52f630a94f1ff95565949d1314f9`**。

当前最小场景诊断明确保留失败检查：`capture-01/scene-qualification.json`。录制器的source/backend/URDF/bundle/runtime/request/Task/expert校验照常运行，未修改失败SceneGraph为PASS。它允许记录失败场景诊断，不应被上层当作生产准入；本节不宣称合格场景。**G17最终为PARTIAL，而非READY**：完整最小Episode/字段链已补上，但Scene Check与short control实际失败。主验收表应分别列capture PASS、physics qualification/control FAIL；不得用record exit0或schema通过覆盖硬约束失败。

独立读回（不重跑物理）的真实命令：

```bash
python tools/reproduction_backend_contract.py readback \
 --store "$AUDIT/isaac-minimal-05/scene/store" \
 --episode-ref "$AUDIT/isaac-minimal-05/capture-01/episode-ref.json" \
 --hdf5 "$AUDIT/isaac-minimal-05/capture-01/episode.h5" \
 --evidence-type current-smoke-readback
```

`current_runtime=NOT EXECUTED` 是readback工具自身不启动模拟器，不否定上游真实record；capture执行证据是`isaac-minimal-05-record.log`/Episode source pins。剩余是物理场景与数值限位失败，需要另行授权诊断，不是缺失Episode/无限安装。已保留04失败、05wrapper失败、05Scene Check失败、05动作失败。没有完整状态回放或图像导出，也没有GPU任务READY结论。

## 8. 最终统一交付范围（不改写上述历史尝试）

最终 Native 资源闭包是 **340 files / 73,090,835 bytes**，不是早期339文件选择；
manifest SHA `bb10870458c382cc23c71b87dc9aa1144af9b9feca7c3b39ef86af130c7be64b`。
新环境、恢复资源及干净源码 b7e5d3d 的 Native05 已独立通过；本节的早期
339文件缓存检索/Native历史读回仍只说明各自当时范围，不能代替最终验证。

Isaac05仍绑定实际 d5e6d08 源码，没有借用 b7e5d3d 的 Native PASS。
G12 **BLOCKED / Historical NOT READY**，G17 **PARTIAL / Isaac Lab NOT READY**，
RTX **BLOCKED / CONDITIONAL**。run-1206 原config/store/assets/Expert/Judge/envlock
及旧服务器/卷的恢复状态未证实；不能用当前诊断配置或模板冒充历史复现。

最终差异只读证据 `backend-audit/final-gap-review.json`：release126成员
121匹配/5不同/0missing，URDF与27USD匹配不证明整体包和ControlProfile等价。
AIRBOT Dual/xArm本阶段没有动态验收，许可仍UNKNOWN。
完整四维Readiness及阶段停止范围见[最终报告](10-acceptance-report.md)。
