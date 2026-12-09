# 历史 run-1206 与当前 Isaac 环境准备度（Phase 2 / G12、G17）

本节检查基线为 `67a2753cb7760c5e216d1bbb5e5a10342c012557`。证据目录：
`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction/backend-audit`。
只读历史证据，没有SSH旧服务器、调用新LLM、重装Isaac、升级driver/global Python或修改历史输入。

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

**G12：PASS（准备度盘点、缺失项和阻塞入口明确）；Historical Reproduction Readiness：NOT READY（必要原始输入未恢复）。** 不宣称历史原样/近似重跑完成。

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

**G17：PARTIAL**：已真实完成 load/reset/observe/短保持控制，但未完整 Episode capture 和字段检查链。Isaac物理 readiness仅该最小端口 **CONDITIONAL**；不得标整个Isaac READY。主任务可依据预算/边界决定是否补full measured Episode；本独立任务没有跨backend伪补。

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
