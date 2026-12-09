# Phase 2：Reproduction Infrastructure & Environment Standardization 验收报告

验收日期：2026-12-09（Asia/Shanghai）。本报告的源码验收 pin 为 **`b7e5d3d37467ee36a551a5c3282157df18548d21`**；后续文档提交不改变已实测代码。数据全部为 **仿真合成数据，非 real-ready**。

## 1. Executive Summary

**Phase 2 核心复现基础设施闭环已通过本机 Linux/WSL 验证。** Core / Native 两个全新环境完成精确 cp312 锁定安装；选定 Native 资源递归闭包恢复到新目录后，使用新 Native 环境和干净源码实际完成 Production Smoke，并由另一次独立执行核验。安装、备份恢复、预检和证据校验的已发现内部安全问题均已修复并独立关闭。完整软件回归通过。

这不是“所有后端均 READY”：**Isaac Lab 物理运行 NOT READY；RTX CONDITIONAL / 当前运行 BLOCKED；Historical Exact Reproduction NOT READY / BLOCKED。** 这些结果不借用 Native PASS，也不通过修改判据、物理或限位取得通过。没有自动进入 Phase 3。

| 维度 | Readiness | 实际范围与必要边界 |
|---|---|---|
| Infrastructure | **READY，限定已验证 Linux/WSL 本机部署范围** | 新安装、资源迁移、分级预检、软件回归、安全负例、中断/重复保护成立。没有验证第二服务器或异地备份，也没有新 hosted Python 3.11 全量 CI。 |
| Native MuJoCo | **READY，限定 frozen-artifact TCP Production Smoke** | 新环境＋恢复资源＋强 bwrap＋Episode＋Frozen Judge＋State Playback＋HDF5 全链独立 PASS。不代表抓放、CaP、留出测试、Action Replay、正式视觉质量或真机数据。 |
| Isaac Lab / RTX | **Lab：NOT READY；RTX：CONDITIONAL** | Lab 实际场景资格和短控制失败；最小记录/字段链通过。RTX 本机显存不足现有 checker 10GB 前置，当前 BLOCKED，未验证非空 RGB。CONDITIONAL 不是 READY。 |
| Historical Reproduction | **NOT READY** | run-1206 原 config/store/资产/Expert/Judge/环境闭包未取回；旧服务器/卷 UNKNOWN。另一个历史长 Episode 缺原 SceneGraph。 |

G01–G17：**15 PASS / 1 BLOCKED（G12）/ 1 PARTIAL（G17）**。PASS 都只在其明确列出的范围内成立；G11 的异地冗余、G08 的新 hosted CI、完整任务与可见性没有被算成已验证能力。

## 2. 基线、源码与 Git 状态

- 当前远程 `main` 实际再次核对仍为 `67a2753cb7760c5e216d1bbb5e5a10342c012557`；PR #57 已合并，其 merge commit 相同。
- 专用开发分支：`feat/reproduction-infrastructure`；工作区：`E:/Zdragon/CodeLLM-Driven animation/datafarm-reproduction-infrastructure`。
- 本次最终代码 pin：`b7e5d3d37467ee36a551a5c3282157df18548d21`，比基线 ahead 10 commits。最终文档另行提交；完整最终 HEAD、状态及源码包 hash 写入部署证据，不虚构本文件自身提交 SHA。
- Native05 执行使用干净 detached worktree `phase2-reproduction/source-b7e5d3d`，819 Git blob 身份经过全量 CI archive 核对；工作区在启动时 `git status --porcelain` 为空。
- 现有 native-integration、原 WIP、历史实验、共享 Git 数据库均保留，未 reset/clean/delete。当前 chat 的 C 盘 detached checkout 不是本阶段执行源码。
- 本阶段没有推送到 main、没有自动合并、没有新建/推送 Phase2 PR。PR #57 的既有合并不代表此分支已发布。

完整历史 SHA、CI fix 分支与 cherry-pick 关系见 [01-baseline-and-version.md](01-baseline-and-version.md)。Native02/03/04、Isaac05、初次安装、后续 overlay、精确 archive CI 的源码不同，均保留原身份。本阶段只更改部署/校验/兼容性及测试，不重构 Harness/CaP/Judge/Robot API；唯一现有 guest 兼容修复是精确只读 Python loader library 绑定，不扩大权限。

## 3. 证据位置、环境与可重复安装

所有机器产物根（下文的相对证据路径均相对于此根）：

`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction`

WSL 为同机 `/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction`。机器 manifest、private Judge、UNKNOWN-license 机器人资产、HDF5/媒体与大包均不进入 Git。

机器矩阵：`final-acceptance/g01-g17-matrix.json`。独立关键证据：`evidence/review-final-b7e5d3d.json`、`evidence/review-final-native05.json`。最终证据索引与 hash 存于 `final-acceptance/`。

### Profile / 解释器 / 版本

| Profile | 实际解释器/运行位置 | 实际结果 |
|---|---|---|
| core | `phase2-reproduction/environments/core-final-clean/bin/python`，WSL CPython **3.12.3** | 从不存在的新目标安装，44 distributions；精确 lock，pip check 0；Core L2 和重复安装 reused:true PASS。 |
| native-mujoco | `phase2-reproduction/environments/native-final-clean/bin/python`，WSL CPython **3.12.3** | 从不存在的新目标安装，54 distributions；MuJoCo **3.12.0**，精确 lock，pip check 0；Native L3/L4、重复安装、新 Production Smoke PASS。 |
| isaac-lab | `/home/ubuntu/.venvs/datafarm-isaac-20261205/bin/python`，已有环境，非本阶段新安装 | Lab release **3.0.0** / component distribution **28.0.0**；Newton **1.6.1**，Warp **1.17.0**，torch **2.11.0**。实际 load/reset/observe/最小 record；场景/控制 FAIL。 |
| isaac-rtx | E盘已有 `datafarm-runtime-20261208/isaacsim/venv/Scripts/python.exe` | Sim **6.2.0.0**；不是 WSL Lab 同一个环境。本机 RTX4060 Laptop **8188 MiB**、driver **596.49**，低于现 checker 10GB，BLOCKED。 |

Core/Native 核心依赖：NumPy **2.5.5**、Pydantic **2.14.4**、Pillow **12.3.0**、h5py **3.16.0**、OpenCV headless **4.14.0.94**；bwrap **0.9.0**，native FFmpeg/ffprobe **6.1.1-3ubuntu5**。系统 Ubuntu **24.04.4 LTS** / WSL2 kernel **6.6.87.2**，x86_64。完整库存含 CPU/RAM/disk/tool paths，见 `environment-evidence/native-final-inventory.json`；旧 Core 初始库存另保留，最终 Core packages 以最终 install/repeat receipt 为准。

`nvcc`、Node、Codex 在选定 WSL runtime 未找到，外部服务未探测，均不捏造版本；不需要 Agent 的 Smoke/Replay/export 不把某个 Agent CLI 当强制依赖。WSL Isaac 的已有 Pillow13/缺 workflow 包等冲突独立记录，不混入标准 Native 环境。未升级全局 Python/Driver。

- Core lock SHA：`4b1bf11391da0bc4b9de5f7a7fe583bdef13a08bd8f495ab54b659752cf96ef4`。
- Native lock SHA：`e06132b2cab26e2a4b187c2bb9584a3f527a62ec62f471f6a8d56253d2c916e3`。
- Bootstrap pip wheel SHA：`9655943313a94722b7774661c21049070f6bbb0a1516bf02f7c8d5d9201514cd`。
- 原 WSL online pip/apt 失败保留；成功安装是 **显式 Windows 在线下载 Linux wheel/deb＋hash 校验→WSL 离线安装**，不是静默旧环境/cache fallback。完整新环境安装耗时受 NTFS/Plan9 I/O 影响，不能将 installing marker 算成完成。

最终 Native 环境从 Windows checkout 配置安装，因此 profile/pyproject hash 为**精确 Git blob 的 CRLF 版本**；生产动作模块从 LF 干净 worktree 加载。独立第一次 55 项读回中 installation-pin 项 FAIL 被保留；后续逐字段对 Git raw/明确 CRLF hash 核实，无任意 normalization、无 marker 改写。见 `evidence/review-native05-install-pin-reconciliation.json` 和 `final-acceptance/installer-checkout-byte-identity.json`。最终独立 receipt 明确接受该实际字节来源，不声称所有字节与 LF archive 完全相同。

## 4. 资源闭包、迁移与备份恢复

最终选定 Native 最小依赖闭包 **340 files / 73,090,835 bytes**：资产/RobotProfile/ControlProfile、原 source snapshots、scene/work配置、Task/Expert、private Frozen Judge 依赖、Episode store 与失败证据。每个 resource 有 logical ID、source/version/license、relative path、size/SHA、dependencies/required_by、availability/acquisition_method；UNKNOWN 不改成已许可。

- canonical Manifest SHA：`bb10870458c382cc23c71b87dc9aa1144af9b9feca7c3b39ef86af130c7be64b`。
- `native-resources-v4.backup.tar` SHA：`59637714244817c19f615435ce564fb0f831210376c1d03661d0ff497a40b80c`。
- `restored-native-02/restore-receipt.json`：340files、完整存在性/size/SHA/recursive ArtifactRef PASS；新根恢复真实完成。
- 原 339file selection 缺 successful Expert 导致 Native01 FAIL，保留后修 selection，不覆盖原 run。
- 原 frozen Judge 74files均匹配；其 nominal历史 Git source 的60dependencies中59与archive一致，1个历史WIP源码单独保留真实字节，不冒充exact Git源码。新freeze只复用**真正独立 author/reviewer 的原 completed receipts**，request exact equality，现有 compiler重新绑定 source，不改任何判据/阈值；0新provider调用。
- Native05 的执行及独立读回均 mask 原 local-debug、IsaacLab资产、native-integration、原NativeSmoke、主开发checkout；独立读回还遮蔽 Native04。验证了迁移后真实依赖，而不是隐式读取历史目录。

AIRBOT Single/Dual 与 Dual xArm 资源按 Phase1 和本阶段只读hash对照记录：20261113本地包和20261203release不能简单视为整体等价；release 126members **121match/0missing/5different**（README、MIGRATION_CHANGES、assets_manifest、delivery_manifest、robot_profiles），URDF/27delivery USD身份匹配不证明整体control profile等价。Dual/xArm没有本阶段动态运行认证；源CAD/release archive在线完整性未全核。`backend-audit/final-gap-review.json` 保存实际只读126member hash证据。Native本次使用的是声明的实际历史包，license **UNKNOWN**，不公开分发。

恢复演练：同archive `restore --fail-after 5` exit2、最终destination不存在，原 staging/log保存；显式同identity `--resume`完成，重复restore重新verify后reused:true。恢复后真正启动新的 Native Production Smoke。冻结 IR原始字节没有被重写；只生成deployment locator索引与新的checked输入目录。

**存储边界**：本阶段备份包放 E盘，独立于 WSL 实例内部 `/tmp`/venv生命周期；没有验证另一台机器或异地/offsite复制。机器退役前必须把archive、manifest、完整source/ledger/新run evidence复制至独立私有持久存储，逐hash验证。不能把 Git当完整数据备份，NTFS mount上的0600也不是保密ACL证明。不得公开privateJudge/UNKNOWN资产。详见 [05-backup-restore.md](05-backup-restore.md)。

## 5. Native05：真实最小生产链与数据

运行：`PRUN-20261209-1900-phase2-final-entry`；目录 `native-smoke-05/`。源码 b7e5d3d、新 Native 环境、恢复v4包、dev seed101、人工历史诊断Expert。先ledger register/launch，再真实PID+progress第二次核对；sentinel worker exit0。生产者run.json原状态仍 `awaiting_independent_verify`；独立完成后**只finalize账本**，未篡改原raw产物/生产者报告。

| 环节 | 实际结果 |
|---|---|
| Prepare/Plan/同后端SceneCheck | PASS；SceneGraph `906e5f378649db9121194c7f45db437aac2cc6ea5b31b739ed58784d579f0412`；drift1.006mm、maxpenetration0.003mm、forbidden0。 |
| Production Broker / Expert | PASS；真实bwrap allowlist、网络/PID/IPC隔离，未替代PRoot/host未隔离expert；source/factory/config/seed/check绑定核验。 |
| Episode Capture | 26states /25actions，trace_complete，termination EXPERT_RETURNED；原raw judgement unverified由另一个FrozenJudge评价补证。 |
| Frozen Judge | success，TCP测得 **9.9591635mm ≥ 原5mm**；livefreeze与独立reevaluation/receipt一致。 |
| State Playback | 三路head /left_wrist /third_person各7frames；逐源state回放，zero physicsstep，position/jointerror0，rotation约2.98e-8rad。 |
| HDF5 | `datafarm.episode-hdf5/2`，所有27共享numeric/text datasets精确读回；三路RGB全帧decodepixel一致、calibration/sourcepose/time/actioninterval核对。无external links/raw externalstorage/VDS。 |
| 独立审核 | `evidence/review-final-native05.json`：55checks经明确CRLF来源核对全PASS，mask旧目录/main/Native04，0新P1/P2，raw+envmarker不变。 |

主要身份：

- Episode：`f5f90dd6b2895970d08754f60ffcf52866e26846ce83ec32a650cc2742d7ca69`。
- RenderManifest：`e830bd2672b16ca7f5ddb5f36165391a1598aff73e3e7afa3dffc02a60a4acf2`。
- HDF5：`fd8b356e339dd76b5d6a2ed6ec63f4a093d3057589009d5ed5b9feded502488b`，916,338bytes。
- Freeze：`0d09c1d60b4c47a466f17165a7ed71d16eeb45a6d2c6e0c05db66ea38216e0d6`。

`native05-source-and-command.json`、`launch-native05.py`、ledger events/logs、各stage run.json.argv 是实际完整命令；不是手写伪CLI。Native02/03/04各自有独立scope receipts，技术账本完成，不能改名成Native05结果。

**不作的能力结论**：TCP位移不代表盘子入抽屉；人工Expert不代表仓库CaP自动生成；一个devseed不是hiddenholdout；没有抓取/松爪稳定1s验收；StatePlayback不是ActionReplay；图像几何/时序对齐不是可见性验收。腕部housing遮挡，visibility **NOT ACCEPTED**；未改变相机标定或隐藏几何来通过。正式数据质量留后续明确范围，不称real-ready。

## 6. CI、独立安全修复及重复/中断验证

原PR57 hosted run48202774369：**1F/1570pass/47skip/161subtests**，精确失败guest libpython3.11.so缺失→解释器127→IPC空。最小readonly runtime librarymount修复在fix/ci-native-broker，经officialActions3.11.18 localtarget47pass、WSL3.12 target73pass；没有新的hostedfull3.11PASS。

最终 b7e5d3d exactarchive（819/819Gitblobs，before/after不变）完整软件CI：**1828passed /8skipped /161subtests /0failures /0errors，417.78s**。Standing lint11rules0violations，import7contracts0broken，instruction audit errors[]。源archive SHA `6aacfff1eebdeb5ebc36974eab959dd060b666d8fe437f146dfe48cf31ef80d2`。8skip：1frozen trainercheckpoint collection、4root-onlysandbox演示、3Windows-onlyjunction；Windows相关测试另有实跑记录。不得转为PASS或为回归删除测试。

旧NTFS原run执行中source曾变化，耗时>1h，已有1F/3E。新exactsuite自然完成后，对该**自有失效对照run**明确SIGINT释放I/O，保留原失败/KeyboardInterrupt及证据 `ci-followup/obsolete-ntfs-run-interruption.json`；没有用新PASS覆盖旧run，也没有以中断当完成。此前d6exactsuite1764pass和overlay1745pass1F也保留各自身份。详见 [05-ci-regression.md](05-ci-regression.md)。

独立review发现并修复：

| 问题 | 修复与独立复测 |
|---|---|
| 最初HDF5 q/applied/meta/calib/RGB篡改漏检 | 全27数值文本dataset、sourcevideo所有pixel、calibration/livefreeze/receipts绑定。 |
| installer.lock跟随symlink写入 | anchored nofollow/type/identity、拒绝hardlink/junction、不在锁前append。 |
| F04-P2-1 bootstrap wheel目录越界 | nofollowcache读、exclusivepartial/no-replacepublication；realpinnedwheel dangling/symlink/hardlink负例拒绝且outside不变。 |
| F04-P2-2 HDF5外部依赖 | dereference前检查links/groupcycles/storage，external link/rawstorage/VDS拒绝；正常export通过。 |
| F04-P2-3 Expert/config漏绑 | 选定restoredExpert、executedsnapshot/hash/ArtifactRef、runtime/control/layout、prepared/locators/wrappers、Brokertrustedconfig/factory/isolation/seed逐项绑定。 |
| F04-P3 图像schema1被接受 | 图像export要求schema2，state-onlyschema1继续合法。 |

`evidence/review-final04.json`原 **CHANGES_REQUESTED** 保留；`evidence/review-final-b7e5d3d.json`独立新执行 **3P2＋P3 CLOSED、新P1/P2=0**；fullwrapper2positivePASS＋20negativeexpectedFAIL。不是只改报告status。所有负例使用可丢弃副本，不改原Episode/Judge/资产。软件全suite和独立source/execution分开。

恢复/防重复：Core/Nativefinal identicalinstall实际reused:true；restore中断注入＋resume实际通过；Native03完整同input --resume后168filehash不变、0modelcall；Native05 L4repeat后169filehash全不变。已有output拒绝、changedmarker拒绝、incomplete/failedstage不盲relaunch。未知inflightBroker/付费provider自动恢复 **未验证**；本runnerfailclosed先核PID/结果，不重构业务Recovery。

## 7. Isaac、RTX与历史阻塞

Isaac05实际源码 `d5e6d085761497c19ec9929731ff4ed771d82c4f`，不是b7新运行。04原地面USD下载TLS/copytimeout保留；Windows获取**同原URL原USD＋两原纹理**，05只改变部署locator，不改几何/solver/limits。

- load/reset/observe与短positionhold早期canary通过；完整record实际2states/1action、4实体/9joint/contacts和27state HDF5读回通过。
- 同后端SceneCheck **FAIL**：drift7.596mm>原5mm、penetration6.621mm>原3mm；第一步 **JOINT_LIMIT FAIL**。原termination failed/rawjudgementunverified保留。
- Episode `7c566bec344b8349e8885a12145b1732901017e25ff335b21939d38a9483434f`；stateHDF5 `4b3c0289ef772b5d6eb135333f0e178d2dde52f630a94f1ff95565949d1314f9`。它是失败诊断记录，不是qualified production。
- **G17 PARTIAL / Lab NOT READY**；Record字段链PASS不能覆盖场景/控制FAIL。该数值/场景问题需后续单独授权诊断，不在Phase2改物理/判据来过门槛。
- RTX本机8GB级卡不满足existingSim6.2checker10GB要求，**BLOCKED**。完整Kit已有安装不证明RGB，相应RTX image/stateplayback/imageHDF5未验；NativeEGL不能替代RTX。
- run1206源码可archive，原config/store/asset/expert/frozenjudge/envlock未取回，旧lab30卷/服务器 **UNKNOWN**；确切原件与hash未得，模板不替代。另一历史11,966states长Episode链缺原SceneGraph，旧HDF5可读≠资源闭包完整。**G12 BLOCKED / Historical NOT READY**。

双后端11模块静态对照＋真实Native05/Isaac05数据字段读回已做：[08-backend-compatibility.md](08-backend-compatibility.md)。明确SI/clock/coordinate、requested/applied、contactcycle-end与solver-substep差异、backend-specificqualification、camera与HDF5契约。字段可读不宣称双后端物理轨迹等价。

## 8. G01–G17 验收矩阵

详细逐项机器结论、source/environment/entrypoint/evidence/reason/limits/recommendation：`final-acceptance/g01-g17-matrix.json`。下表状态不包含未测scope。

| ID | 验收项 | 状态 | 实际结果与限制概要 |
|---|---|---|---|
| G01 | 代码基线 | PASS | main仍67a2753；PR57已合并；专用分支隔离，最终文档commit另列 |
| G02 | 环境隔离 | PASS | 四逻辑Profile独立；Isaac external provisioning不覆盖Native |
| G03 | 干净安装 | PASS | 两个新目标实际安装完成、精确lock、pipcheck0；repeat reused:true |
| G04 | 环境清单 | PASS | Python/packages/tools/GPU精确inventory；缺项null/UNKNOWN |
| G05 | Native资源闭包 | PASS | 340files/73090835bytes、递归refs与SHA全部一致 |
| G06 | 路径迁移 | PASS | 业务执行及独立读回均遮蔽旧4资源根+maincheckout；frozenbytes不变 |
| G07 | 分级预检 | PASS | L0-L4JSON与故障原因、实际strongworkerIPC和readbackPASS；不调用付费模型 |
| G08 | 软件/CI兼容性 | PASS | 1828passed/8skipped/161subtests/0F0E；lint/audit0；原3.11libpython缺失修复并target验证 |
| G09 | 真实Native Production Smoke | PASS | SceneCheck→Broker→isolatedExpert→Episode→FrozenJudge→StatePlayback→HDF5全部执行且独立PASS |
| G10 | HDF5/相机/动作对齐 | PASS | 26states25actions；三路各7帧；所有27数值/文本dataset、全RGBpixels、calibration、time/actioninterval核对一致，自包含 |
| G11 | 备份恢复 | PASS | 真实备份、新目录恢复、hash/closure/实际newenvsmoke均PASS；E盘独立于WSL实例目录 |
| G12 | 历史复现准备 | BLOCKED | 源码和入口/缺项清单已整理，但run1206原config/store/Judge/assets/envlock未恢复；另一原Episode缺SceneGraph |
| G13 | 交付文档 | PASS | 完整安装、restore/binding、预检、smoke、诊断、恢复及G01-G17报告 |
| G14 | 安全与证据完整性 | PASS | 3P2+1P3独立CLOSED，新P1/P2=0；无降级/历史覆盖/凭据Git写入；raw+marker不变 |
| G15 | 双后端公共契约 | PASS | 11模块共享/特有语义、SI/clock/provenance/state/action/contact/camera/HDF5差异有源码与数据证据 |
| G16 | 重复/中断恢复 | PASS | 不完整restore不publish；原run168filehash不变；Native05readonlyrepeat169filehash不变；无付费request重发 |
| G17 | Isaac Minimal Smoke | PARTIAL | 初始化/load/reset/observe及真实2states1actionrecord/27datasetPASS；SceneCheck drift7.596mm>5mm、penetration6.621mm>3mm FAIL；动作JOINT_LIMIT FAIL |

## 9. 新服务器可执行路径与最短复跑

完整实际CLI语法与所有变量：[06-reproduction-entrypoints.md](06-reproduction-entrypoints.md)：

**固定source → 新Core/Native精确安装 → 私有archive恢复 → 显式roots/bindings → L0-L3预检 → freshNativeSmoke → L4/独立verify → evidence report**。stdlibhost可先restore再install。不要复制venv、静默fallback、export错误类型的DATAFARM_BINDINGS或更改frozenIR。线上传输、硬件、bwrapuserns、PythonABI及私有资源权限必须在目标机器核验。

以下是本机已验证部署的最短**新输出**复跑；保留旧目录且不覆盖。工作目录使用已实测干净源码worktree，不是C盘chatcheckout：

```bash
cd '/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction/source-b7e5d3d'
ROOT='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction'
P="$ROOT/environments/native-final-clean/bin/python"
# 只读重新核对已完成的真实产物（使用新report filename）：
PYTHONDONTWRITEBYTECODE=1 "$P" tools/reproduction.py verify \
  --run "$ROOT/native-smoke-05" --output "$ROOT/native05-review-new.json"
# 新生产Smoke，选择从未存在的输出；正式长run仍先通过ledger register/launch：
PYTHONDONTWRITEBYTECODE=1 "$P" tools/reproduction.py native \
  --restored "$ROOT/restored-native-02" --output "$ROOT/native-smoke-new"
```

`native05-source-and-command.json` / `launch-native05.py`保留实际ledger与mask全命令。`--resume`仅限相同源码/输入及已拥有目录，不允许将新verifier输入混作旧生产run恢复。正式运行对所需阶段独立验证后账本finalize；producerexit0不自签。

本阶段**没有在第二台服务器、全新OS或异地volume上完整跑过这条链**。当前验证是现有UbuntuWSL里的新venv、新资源根、新checkedrun与mask，跨机器可执行文档不等于跨机器已实测。

## 10. 交付文件、发布与停止边界

- 新核心工具：`tools/reproduction{,_environment,_resources,_backend_contract}.py`，对应 `src/datafarm/entry/`实现。
- 配置：`configs/reproduction/profiles/{core,native-mujoco,isaac-lab,isaac-rtx}.json`；Linuxcp312 exactlocks；资源selection/manifest/bindings schemas。
- 兼容修复：现有guest精确readonlyPythonloader库；doctor显式opt-in分级能力，legacy路径不替代。
- 新测试：environment/resources/runner/backendcontract、sandboxloader、必要fixture兼容；没有关闭用例/弱化隔离。
- 文档：`docs/reproduction/00–10`及CI兼容诊断；历史Phase1/taskbook不改写。
- 交付sourcecheckout是专用分支；源码包/完整最终GitHEAD/cleanstatus/文档link与secrets检查在 `final-acceptance/`归档。privateJudge/资产/HDF5不进Git。

### 最终源码恢复追加核对

文档提交快照 `0836f140a5d72eba11f2d2a68e4e8417367af511` 已实际制作源码包。
原共享Git为shallow repository；普通bundle虽然verify返回0，独立WSL clone仍
因缺祖先 `d788388…` 失败。因此 **`phase2-source-0836f14.bundle` 不可作为独立恢复交付**；
保留 `final-acceptance/source-bundle-recovery-failure.json`，没有改共享Git或删除失败。

实际替代交付是 `phase2-source-git-shallow-0836f14.tar`：用 `--no-local --single-branch`
形成独立 `.git`、保留明确shallow边界、不含alternates，再归档并恢复到另一新目录。
HEAD一致、clean、`git fsck --full` exit0，828源码成员与
`git -c core.autocrlf=false archive` canonical tar全部一致。它保留阶段分支可恢复
历史，不宣称具有被shallow截断前的全部上游祖先。默认Windows archive有CRLF
导出，另交付canonical版本，不让source hashes混用。

`final-acceptance/source-git-recovery.json`记录实际命令、hash及恢复结果。
`phase2-linux-cp312-dependencies.tar`另外保留本次已用的Linuxcp312 wheel/deb输入，
161members逐SHA核验，见 `final-acceptance/dependency-package.json`；不复制venv、
不新增下载、不声称通用于其他ABI。源码包、依赖包和Native资源包职责不同，
private最终证据/ledger包另列。最终文档HEAD及package清单在部署根
`final-acceptance/final-delivery.json`记录，不在同一commit伪造自己的SHA。

**Phase2结束后等待用户审核，不自动推进Phase3。** 后续需明确硬件/服务器、原历史资源闭包、机器人许可与独立私有持久backup；完整抓放/CaP/多seed/ActionReplay/视觉与能力实验是新阶段范围，不能从本Smoke推断通过。