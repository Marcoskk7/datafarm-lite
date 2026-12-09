# 06 Known Issues：历史故障与当前状态

> Historical Phase1 snapshot, not a current status certificate. This public derivative redacts deployment locators only; original bytes remain private. See [integration status and provenance](current-integration-status.md) and [public copy hashes](public-provenance.json).

审计日期2026-12-09（Asia/Shanghai）；HEAD `d8564f7c025480bd22abe5abe8cf3a3eead91752`，分支 `feat/native-mujoco-replay-admission`。本sidecar**只记录不修复**：不源码/配置/测试修改，不实验/模型/安装/Git写/删除/SSH，不读secret/hidden Judge/holdout。只新增本文件及03实验台账。

路径简写同[03实验台账](03-experiment-ledger.md)：R当前repo、V=R/verification、N=native-production-smoke-20261209、C=cleanup-20261208、A本审计目录。旧服务器路径只是证据线索，非当前可用环境或连接授权。

## 1. 状态定义与立即结论

**RESOLVED**：命名范围内修复后有验证；**FIXED_UNVERIFIED**：代码已改但未充分验证；**OPEN**：失败/缺口仍存在；**BLOCKED**：外部权限/环境阻止；**UNKNOWN**：根因、版本、数据现存等证据不足。临时绕过不算永久修复；单项已解不代表全任务通过。

**PR #57 当前非 merge-ready。** 协调者通过 gh pr checks 实际读取两条 CI 均失败；直接可读 A/pr57-ci-failure.log 支持最新 run48116887009 CPU Python3.11.18，**1 failed / 1570 passed / 47 skipped / 161 subtests / 486.63s**。失败节点 test_real_local_broker_job_host_and_strong_guest[True]：scene_job→fixture record→run_expert SCENE_EXPERT_PROTOCOL_ERROR。bwrap probe可用，worker stderr未露，**OPEN / 根因UNKNOWN**。不能说只是缺bwrap，不能用本地258targeted或旧P1review覆盖CI，不扩张修复。

## 2. 17类索引

| 类别 | 当前主状态 | 主要范围 |
|---|---|---|
| KI-01 Python环境混用/路径 | OPEN | Git-fixed回归仍非绿、CPU/Isaac/Python3.11 CI不同条件 |
| KI-02 Isaac Lab启动/扩展/RTX | UNKNOWN | 历史RTX成功不证明当前WSL；wrist视觉仍OPEN |
| KI-03 CUDA/Driver兼容 | UNKNOWN | 当前driver/GPU与旧服务器不可混称 |
| KI-04 Newton/MJWarp/native | OPEN | speed acceptance、任务控制失败、同backend检查 |
| KI-05 URDF/USD不一致 | FIXED_UNVERIFIED | 模型/碰撞包装修复已有，完整物理/标定未验 |
| KI-06 SimReady缓存/在线获取 | OPEN | 历史补缓存不等于最新empty-cache在线链 |
| KI-07 Robot Binding/动态frames | RESOLVED（命名软件范围） | TCP/mount/root alias迁移修复；真实标定UNKNOWN |
| KI-08 Mimic关节控制 | RESOLVED（历史配置范围） | staging/solver历史验证，不保证新plate任务 |
| KI-09 Gripper接触/抓取 | OPEN | plate完整抓放未证明，旧cube有限修复 |
| KI-10 TCP/IK/JointLimit | OPEN | pose240timeout、1200JOINT_LIMIT未消除 |
| KI-11 Scene Authoring/物理接受 | OPEN | 语义/IK accepted不等于physics；旧61.922mm穿透 |
| KI-12 Episode字段/证据 | OPEN | ActionReplay未验、历史raw/config缺失 |
| KI-13 Judge/Gate兼容/隔离 | OPEN | 生成与双时钟局部通过；同用户读隔离未认证 |
| KI-14 HDF5/对齐/视觉 | RESOLVED（两份对齐范围） | 三流读回PASS；visibility/admission仍OPEN |
| KI-15 CLI/Gateway/Proxy | OPEN | 历史断流/500与最新HTTP200失败不同；预算失败保留 |
| KI-16 PRoot/bwrap/broker CI | OPEN | PR57 protocol fail、PRoot/dev/shm可见性 |
| KI-17 服务器销毁/持久化/清理 | BLOCKED / UNKNOWN | 卷现存未知、NTFS残留、Git DB需保护 |

## 3. 逐类台账

### KI-01 Python混用与跨平台路径 — OPEN

- **时间/实验/版本**：11-14 RobotBinding/ModelSemantics，11-17 SceneAuthor sandbox，12-08～09 native回归；早期895b0f3+WIP，当前d8564f7。
- **现象**：Windows fcntl失败/普通Python缺pytest；uv venv symlink resolve后失site-packages；absolute Windows worktree gitdir在WSL被拼成错误路径；Windows FFmpeg不能读/dev/shm或concat内部Linux路径。
- **确认原因**：fcntl为POSIX依赖；configured venv与resolved executable语义不同；原Git fatal128发生业务断言前；媒体错误是错误平台/路径，不是“只有没装ffmpeg”。
- **已修/验证**：历史SceneAuthor绑定完整symlink链后17tests；native bwrap argv用resolved Python后真实isolated motion通过；relative gitdir后Win/WSL rev-parse通过。**Git-fixed终态2fail/95pass/2errors，不是全量解决。**
- **证据**：V/robot-binding-20261114/README.md；V/scene-author-sandbox-20261117/README.md:45–66；C/attribution-readonly-20261208/REPORT.md §1/3；C/native-git-fixed-tests.log。
- **未知/建议**：setup stderr缺失、CI3.11失败不由本地3.12通过解释。未来锁CPU/Isaac/native解释器与平台工具链，另授权修复；本审计不复测。

### KI-02 Isaac Lab启动、扩展与RTX — UNKNOWN

- **历史事实**：V/render-isaac-20261117/render.out记录Kit complete/IsaacRtxRenderer/cuda:0并最终252frames成功；同时extension.toml缺失、GLFW无display、Fabric、aperture-offset/non-square-pixel warnings。不能据warnings单独判初始化失败。
- **已修/局部验证**：playback.py after_reset首次render后force camera update；nearclip1cm→4cm，历史state playback verified。#56 per-view clipping已在缓存main f15ef50，软件迁移证据存在。
- **仍未知/OPEN**：当前WSL RTX实际初始化本sidecar未测；MuJoCo/EGL成功不是RTX成功。N/camera.left_wrist-3-production.png仍大片housing遮挡，未接受。旧synthetic-aborted渲染不是plate抓取。
- **建议**：未来RTX环境与同源多视角nearclip/visibility分别验收，不为好看隐藏必要接触几何或修改source动作；本次不安装。

### KI-03 CUDA与Driver兼容 — UNKNOWN

- **历史记录**：11-17lab30 RTX4090/driver580.95.05/Vulkan；log Ubuntu22.04.3/kernel5.4。server-cap-state环境summary为torch2.11.0+cu130/Warp1.17.0/Newton1.6.1/isaaclab包28.0.0（framework称Lab3.0）。
- **原因/修复/验证**：无证据确认当前特定CUDA错误，无当前driver与Isaac兼容报告；本次没有升级或GPU probe。历史能render仅支持旧部署。
- **证据**：V/render-isaac-20261117/render.out:45–55；V/server-cap-state-20261114/environment-summary.json。
- **建议**：获新服务器授权后保存GPU/driver/平台/Isaac矩阵。不能由torch后缀猜系统CUDA安装版本，也不能由依赖范围猜实际安装。

### KI-04 Newton/MJWarp与native后端 — OPEN

- **现象/时间**：12-03passive mimic opening超过20mm/s reference导致SPEED_LIMIT，report只使运动继续而speed_acceptance=unverified；12-09native pose IK/limit失败。
- **原因**：mimic测量overspeed有历史证据，但reference不是通用厂家上限；grip/solver影响见KI-08/09。native MuJoCo3.12不是Isaac/Newton换renderer；server-cap-state MuJoCo仅离屏时动力学仍Newton/MJWarp。
- **修复/验证**：1203包multiccd/elliptic/impratio10历史3robot validation；N同backend check5/5IK、2s稳定、3µmpenetration/0forbidden通过；双clock修复见KI-13。
- **限制/建议**：换backend需新SceneGraph/runtime/Episode，不能继承旧check。report模式不认证speed；position smoke不证明plate/所有solver接触。未来speed-policy单变量诊断固定其余参数保留reject/report失败，本审计不做。
- **证据**：V/e2e-block-stack-20261202/README.md:128–146、394–434；N/source-copy.json、scene/check.json、production-broker-*.log。

### KI-05 URDF/USD、碰撞与惯性 — FIXED_UNVERIFIED

- **现象**：importer merge后fixed TCP link需resolve；C-clamp convexHull填实开口，旧A-Line记录84.6mm穿桌扰盘；旧inertia WIP只处理单collider，main已有aggregate方案。
- **已确认/修复**：V/a-line/README.md记录WORK包装USD停用mount_plate_link collider，原cache字节不改；model semantics读原URDF fixed transforms/collision/mimic。C/REPORT.md说明main aggregate_inertia/disabled collider清零已替代旧patch。
- **验证**：model FK/width约1e-7误差支持内部一致；A-Line局部check通过；nativefactory校验URDF digest/package/AssetRecord（src/datafarm/entry/native_scene_rollout.py）。
- **未验**：内部一致≠真实TCP/接触中心、全USD/URDF物理等价或稳定抓持；robot许可UNKNOWN，不能套SimReady CC-BY-4.0。
- **建议**：另授权补source/package/collider/inertia/许可对照，不在审计改资产。

### KI-06 SimReady缓存/在线获取 — OPEN

- **历史**：12-03cube缺base.usda/physics/material/texture；pinned fetch mirror503，人工curl后30/30BOM/revision99bb6c7c…。11-19 A-Line cache/source gate历史pass。
- **确认/未知原因**：具体缺文件/HTTP503有报告；mirror内部原因UNKNOWN；手工补下载不称empty-cache自动链通过。
- **当前**：N/source-copy.json明确reused source-bound migrated assets，factory-probe source_assets=reused，**没有新在线获取**。旧服务器cache现存UNKNOWN。
- **修复/验证**：历史补齐hash通过，当前只复用fresh scenecheck；V/a-line/summary.json给桌/柜/盘license/version，但本次没远程rawcache重哈希。
- **建议**：后续独立emptycache fetch记录ID/version/license/status/SHA/失败，复用标降级，不删原失败。
- **证据**：V/e2e-block-stack-20261202/README.md:9–21；V/a-line/verify-a-line.json；N/source-copy.json。

### KI-07 Robot Binding、TCP和camera frames — RESOLVED（软件迁移范围）

- **历史/版本**：11-14mimic从关节targets拒绝、dual多候选不静默选择；12-09native review三P1：静态TCP、dynamic camera初值、merged root alias缺失。
- **修复位置**：src/datafarm/adapters/sim/mujoco_runtime.py当前measured TCP/recursive parent chain；tools/render_native_mujoco.py:45–69/94–101 source URDF root alias、162–190 recorded mount/OpenCV→MuJoCo/readback；247–251编码前核全部source states不只采样帧。
- **验证证据**：历史binding/model summaries；N真实EGL pixel/worker相关测试日志；production Manifest root/joint/link readback、A/source-pin-readback.json；独立review原5P1闭合。mock authority不提升生产Judge认证。
- **边界**：真实标定UNKNOWN、wrist visibility OPEN、virtual第三视角不是物理相机；native不同view FPS显式支持，Isaac同步规则未解除。当前CI见KI-16，RESOLVED不意味PR可合并。

### KI-08 Mimic staging与关节控制 — RESOLVED（历史配置范围）

- **时间/版本**：12-03scratch robot drive/B-side PR42；85fe7fa/robot-assets1203；当前d8564f7继承后续实现。
- **现象/确认原因**：active finger drive但controller只stages master，mimic target仍0造成GRIPPER_BLOCKED；soft mimic arm加速/停顿see-saw越stop，1µm slop不能吸收mm级物理travel。
- **修复**：expand multiplier×master+offset、effective-limit clamp、index排序；multiccd/elliptic/impratio10是solver修订，不是任意放宽limits。
- **验证**：V/e2e-block-stack README:351–390 appliedtargets/pre-open、394–434接触对照与3robot validation；run1206历史stack通过；C/REPORT.md说明旧WIP不盖过main。
- **建议/限制**：只该配置RESOLVED，不保证plate凸缘/其他mechanism/backend；新task仍测完整limits，不提高slop回写旧Episode。

### KI-09 Gripper接触/抓取/滑脱 — OPEN

- **时间/现象**：12-03out8抓抬后掉落；out9～14carry/lateral slip/ejection与1.2～5.8mm penetration；whole-finger convex pad单接触rocking。
- **确认修复证据**：multiccd改善vertical lift/penetration；elliptic+impratio10支持lateral carry；分2cm下降绕开单次6cmloaded IKtimeout；12-06close0.050/1cm/s+settle使sway31.4deg→2deg。是有限task/controller+solver配置，不是通用物理完美修复。
- **当前**：没有本台账证据证明plate完整抓/抬/转移/松爪/撤离1s。N成功25actions只有TCP displacement，没有这些动作；“未发生”不是图像漏记。
- **证据**：V/e2e-block-stack README:255–299、394–424、474–506；N/request.yaml/production-broker-position.log。
- **建议**：后续明确convex rim collision与task判据，3dev再冻结独立holdout；掉落/卡边保留，框架流通与模型能力分开，不改rawcontact/action。

### KI-10 TCP/IK/JointLimit — OPEN

- **最新**：N/production-broker-import-fixed.log pose240为LOCAL_IK_NONCONVERGENCE，240actions/241states完整；仅增1200 N/production-broker-longer.log为JOINT_LIMIT、Judge error；不是RPC失败/缺Episode。
- **根因**：reason定位local IK/limit拒绝，不能确定姿态不可达/病态/增益/几何干涉，具体UNKNOWN。历史3/3目标IK通过但路径wristlimit，目标reachability≠continuous path。
- **已做/验证**：absolute PYTHONPATH修初始化，position x+0.01成功measured0.00995916m/25actions；是不同action配置，**不是同pose永久修好**。
- **建议**：未来固定graph/runtime分测target/path/limits/solver，不用加时/放松限值掩盖；tcp_control.py与N日志为诊断入口，本审计不改。

### KI-11 Scene Authoring/物理接受 — OPEN

- **时间/版本**：11-17 f8efb788 scene1b、612823e+未提交sandbox；12-03block author；当前head。
- **现象**：anchor_body leading slash被portable-value拒绝；position/quaternion键错误；选非NVIDIA cube虽accepted不满足request；sandbox conformance/2IK accepted后61.922mm柜桌穿透/0.040919jointdrift。
- **确认原因**：attempts/README记录schema不一致，rawcheck定位cabinet part01/table重叠；kinematic gate不覆盖physics。drawer drift是原模型/check，不是sandbox；旧日志单位有rad表述，不猜改成prismatic m。
- **修复/验证范围**：scene1b第2轮layout后54µm check；另A-Line10/10/native5/5检查pass；**不证明原61.922mm失败修复**。保留原check。
- **其他OPEN**：AGENTS fork YAML/原生render与agent-start/orchestrator部分realepisode/photographic旧规则矛盾；精确run1206 config未在tree找到。本审计只记不改。
- **建议**：后续契约/Host独立physics验收、版本齐全后再执行，不能用author self-check代替host物理证据。

### KI-12 Episode字段与raw证据 — OPEN

- **历史现象**：reviewer joint_names缺失/null contact歧义；synthetic aborted只有state；ref wrapper误当正文会零states；run1206 raw缺失。
- **已修/验证**：197c65f提供真实layout/null语义，48d7cfa keyframe展开Host校验；N Episodebd56… hash/11sourcepins匹配、26states/25actions/trace完整；historical11966/11965保留；A/source-pin-readback.json/artifact-readback.json。
- **OPEN**：Episode初始state_playback/action_replay unverified与后续RenderManifest verified是不同artifact，不改原字段；ActionReplay未验。旧run1206 config/fullSHA/HDF5/receipt currentUNKNOWN，不补造。
- **建议**：按ArtifactRef解store，分别核state playback/applied-action replay/错误Episode；N初始化无Episode不得算可评估。

### KI-13 Judge/Gate兼容与独立性 — OPEN

- **历史原因/修复**：run1203d五种独立前置失败见README:508–520；Shared stale freeze dependency不匹配是正确拒绝，不是gate通过。
- **native修复**：contract_binding.py:141–176 physics1/960/control1/120/substeps8与fullruntime/profile校验；scene_job前后含错误Episode重核freeze；trustedHost读freeze/store不被outer masks，guest仍strongbwrap/exactargv pins。原两P1闭合有局部broker证据。
- **最新生成**：N/judge-build-final-result.json frozen/ready_for_cap；作者8783/reviewer7539output，两freshsessions，8000/high incomplete及12000/high failed/other保留；不是“所有Judge都未冻结”。
- **关键OPEN**：A/artifact-readback isolation原文 **not same-user read isolation**；只能证明独立session，不能全认证同用户filesystem权限不可达/安全。TCP判据不同plate完整几何/solver substep/1s稳定，未测字段完备为UNKNOWN。不是要求Judge对所有极端case都正确。
- **建议**：框架数据流/生成作用/能力质量/安全边界分项，签scope证书；不删除negativecase、不读hidden Judge/holdout。

### KI-14 HDF5/图像动作对齐/视觉 — RESOLVED（两份当前对齐）

- **旧缺陷**：native generic export exit0但CAMERAS仅head/wrist静默丢第三视角；旧Shared HDF5缺绑定；新不同FPS fixture缺frame intrinsics/extrinsics。
- **修复**：hdf5_frames.py:21–115 native默认allmanifeststreams、perview grid、refs/time/uniquevariant，Isaac同步双相机保持；fixture11pass前1fail/10pass保留。
- **本次read-only验证**：N/production-episode.h5 SHA1c272cf5…，26/25、3×7；N/replay-1fps.h5 SHAc4204750…，11966/11965、3×100@1fps；frame/time/source/actioninterval/RGB/extrinsics exact PASS，A/artifact-readback.json。本sidecar重hash/time一致，不跑export。
- **OPEN子项**：wrist housing遮挡未接受；0/3/6不是抓/抬/松爪；当前RGB不称depth全通；datasetgate/ActionReplay未验。对齐≠visibility/物理/real-ready。
- **upstream媒体**：Windows ffmpegconcat、main H3 finalize219≠220有因果对照，不扩张修H3。建议未来单独视觉/平台编码验收，不剪尾/改raw。

### KI-15 Codex CLI/Gateway/Proxy — OPEN

- **历史**：11-17json_schema400/fence；12-03Not logged in/upstream0、additional_tools导致RemoteDisconnected/400、wrong workroot预算503；12-06earlyclose/BrokenPipe；Macrelay撤销。不同层不全叫500。
- **已修/验证**：_unfence后33tests/5最终request；structured角色过滤server-managed additional_tools后PONG；c399d7e继续读upstreamcompletion后run1206历史pass。只读不读配置secret。
- **最新OPEN**：N/judge-failure-8000.json HTTP200 response.incomplete/max_output_tokens；12000/high failed/other内部根因UNKNOWN；12000/low完成是budget/effort变化，不认证永久消除500。外部FYP reviewer断线未完成不构成源码review结论。
- **其他边界**：receipt complete与launcher ready布尔语义不同：low consistent_completion=true但ready=false，不猜为同一失败；cost unknown非0。stream=true/600s历史设置不由无modelcalls的本审计认证。
- **建议**：未来授权端点下同三消息/同预算/effort复跑、保留脱敏terminal/stderr/usage/requesthash；不擅自启旧relay/重启gateway。

### KI-16 PRoot/bwrap/生产Broker CI — OPEN

**16a PR57合并阻塞（新观察）：**
- **时间/版本/环境**：协调者12-09通过 gh pr checks 实际读取，PR57分支HEADd8564f7；CI实际merge checkout SHA本sidecar未独立核定；run48116887009 GitHubCPU Python3.11.18/CUDA_VISIBLE_DEVICES=''。
- **现象**：tests/test_native_scene_broker.py::test_real_local_broker_job_host_and_strong_guest[True]，proc0而job.sim_exit1；scene_job→fixture record→expert_executor→run_expert:103 protocol error；1fail/1570pass/47skip/161subtests486.63s。
- **已确认/UNKNOWN**：bwrap probe available；**不能称缺bwrap**。worker stderr未显示，exec/import/IPC/socket/资源/权限等具体根因**UNKNOWN**，不猜。
- **修复/验证**：本stage没有修/重测，状态OPEN；PR**非merge-ready**。本地actualbwrap与258targeted不能抵销；协调者通过 gh pr checks 实际读取两条 CI 都 fail，另一runID/统计未提供，不造。
- **证据**：[pr57-ci-failure.log](pr57-ci-failure.log):5–9、97–98、127；[run48116887009](https://github.com/Marcoskk7/datafarm-lite/actions/runs/48116887009)、[PR57](https://github.com/Marcoskk7/datafarm-lite/pull/57)。
- **建议（另授权修复阶段）**：先暴露worker启动stderr/exit/IPC状态，再同CI平台最小节点；不得先放弱隔离/改skip掩盖。本审计不执行。

**16b 历史隔离与source snapshot：**
- 11-17lab30无CAP_SYS_ADMIN，bwrap/unshare不可用；PRoot5.1仅ptrace translation，ro_soft/readonly_enforced=false、6readonly-intent可写；23masks隐藏≠硬边界。V/scene-author-sandbox-20261117/isolation-probe.json。
- 12-09attribution main/WIP均见/dev/shm work/sessions，proot.py:195宿主/dev bind覆盖/dev/shm；basetemp移/tmp测试pass只**绕开泄漏条件，非后端已修**。OPEN，不能声称minimal/dev。
- 本地bwrap symlink execvp先失败后resolved argv真实motion测试通过，仅该启动范围RESOLVED；不推CI同根因。trustedHost读freeze不放Expert hidden权限；explicitPRoot仍weak非fallback。
- C/native-git-fixed-tests.log source changed while creating snapshot、phase stopped≠done/2setuperrors仍保留，不报full绿。本审计不复测。

### KI-17 服务器销毁、持久化与清理 — BLOCKED / UNKNOWN

- **历史**：11-17主机到期，12-04～06lab30结束/run1203c上传closed；旧报告/opt/data/private/isaaclab卷有run1203/b/1206、cache/robot包。
- **现存UNKNOWN**：没有当前实例/挂载映射，未连接旧SSH或探过期实例。“lives on volume”非本次存在性证明；run1206 raw/HDF5/config本地未找到，不断言全丢或仍在。
- **已做/验证**：C/REPORT.md记录6旧trackedpatch归档恢复、39untracked历史tests保留；旧docs/Judge2worktree本次Test-Path=false；有用image/native保留。共享${WORKSPACE_ROOT}/datafarm-lite/.git 与 C/legacy-common.git/allrefs bundle有依赖，**不能清理**。
- **BLOCKED残留**：datafarm-local-debug/datafarm-gripper-margin本次Test-Path=true，旧NTFS Access denied；C/finish-cleanup-admin.ps1仅准备未执行；本审计不UAC不删。logical bytes非实际已释放量。
- **建议**：另授权映射新实例/卷只读恢复hash/manifest，管理员仅两个明确残留范围；完整config/failedattempt/sourcepins离线备份。Git history不是数据备份。

## 4. 优先级（只建议，不实施）

1. PR57 CI **OPEN**先于合并：取worker真正失败证据/同平台最小复验，当前非merge-ready。
2. run1206 raw/config/卷 **UNKNOWN**：完整source/资产/freeze/gate/HDF5缺一不可，不沿旧SSH自启恢复。
3. 安全 **OPEN**：distinct sessions不等于同用户读隔离；PRoot softreadonly/devshm泄漏不提升强边界。
4. plate/CaP任务能力 **OPEN**：3dev/5独立holdout未验，TCPsmoke/手写cube不顶替。
5. 视觉 **OPEN**、RTX环境 **UNKNOWN**：wrist遮挡未接受，alignment PASS只说明对应。
6. 复现环境 **OPEN/UNKNOWN**：全量不绿、CI3.11与local3.12、platformffmpeg/source snapshot/旧卷分别处理。

有证据的修复保留命名范围，未证明状态不靠临时绕过、改阈值、删失败或总结“解决”。本sidecar未提前实施任何修复。
