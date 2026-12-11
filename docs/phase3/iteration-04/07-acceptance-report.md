# Phase 3 · Iteration 04 — Independent acceptance report

**验收结论：INCOMPLETE。G1 FAIL；G4 NOT EXECUTED。Phase 3 不冻结。**

本报告是独立证据整理初稿，不是新增 simulator 执行或成功证书。CPU fixture、小规模真实 Native MuJoCo/EGL、历史 Native HDF5 读回、Torch CUDA kernel、Kit startup/library-order 诊断各有独立证据边界，均不得替代完整 Isaac Lab GPU Episode → RGB/IDs → Quality Gate → admitted HDF5 → readback。

## 1. Scope, source identity and snapshot

- Repository: Marcoskk7/datafarm-lite；分支 feat/phase3-i04-camera-quality-gate。
- 已认可基线与观察到的 Git HEAD：2408e609d743da3731986206266a1d1ca2d9b129。
- Candidate commit：**null / UNCOMMITTED_DIRTY_CHECKOUT**。HEAD 是基线，不代表当前候选代码；不能把未提交改动假称已绑定 commit。
- 本次初始 source-hash snapshot：2026-12-10T17:24:54.596Z；交付前最后hash观察 2026-12-10T17:37:39.194Z。28 个 modified/untracked src/tools/tests 文件的 SHA256、bytes、mtime 在 evidence/phase3-iteration-04/evidence-manifest.json 及六份 JSON 的 provenance.candidate_files；docs00–06 单独绑定。哈希是当前磁盘观察值，**不倒填为早先测试的 execution pin**。实际 commit 后应新增 pin 记录，保留此 dirty 快照。
- 完整 goal SHA256：2b02d22272efef3065675a0b10a35a626eb9edcae7acf45baf948edc01621383（20495 bytes）。附件原件与 R/manifests/goal-objective-original.md 一致；goal 有更早通用模板，当前 fork/用户约束不要求 real-ready 或模型训练。
- R = E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality。
- Server runtime root = /root/datafarm-i04。此审查只读已有本地证据，不连接服务器，不重新执行 GPU/测试，不修改 src/tools/tests 或 docs00–06，不写 R/state，不提交/push/PR。
- startup04 实测在本报告形成期间已送达并纳入 §5.1：两mode32steps但未合格；新的production USD/collision候选后续另append，不阻塞初稿。
- 只新增本文件与 evidence/phase3-iteration-04。原日志、旧失败、Iteration03/HDF5/store 均不改；不复制 SSH-access、密钥、凭据或大数据文件。

证据时间使用源报告的执行 UTC/JUnit timestamp；文件 mtime/整理时间不冒充执行时间。六份 JSON 是索引与明确缺口，不是假造的 simulator receipt。完整源路径、原文件 SHA 和精简原日志副本映射见 manifest。

## 2. G1–G5 acceptance matrix (full objective checklist)

| Gate | Aggregate status |
|---|---|
| G1 | FAIL |
| G2 | PARTIAL_SOFTWARE_EVIDENCE |
| G3 | PARTIAL_SOFTWARE_AND_SMALL_NATIVE_EVIDENCE |
| G4 | NOT EXECUTED |
| G5 | PARTIAL |

SOFTWARE VERIFIED 仅表示有代码/指定范围测试支持；PARTIAL 不等于完成真实后端要求。以下逐项保留原 goal 的五组全部 31 项，不因一项软件 pass 升级整组。

| Item | Requirement | Observed status | Evidence / boundary |
|---|---|---|---|
| G1.1 | 新服务器环境审计完成 | PASS (inventory only) | raw-audit01 原始 OS/kernel/GPU/GLIBC/解释器等已记录；不是 simulator 合格 |
| G1.2 | 基础镜像与项目环境隔离 | PASS (Python isolation) | verification03 venv/no-system-site/user-site/origin/official source checks；bwrap 另为 BLOCKED |
| G1.3 | Isaac Sim / Isaac Lab 正常运行 | FAIL | startup03 两mode0steps失败；startup04两mode32steps但RTX全zero/cube低于ground，仍不合格 |
| G1.4 | GPU 实际可用 | PASS (Torch only) | RTX5090 CUDA tensor sum-squares=140；startup04另有CUDA solver32steps诊断，无合格RTX/完整任务 |
| G1.5 | 依赖版本可复现 | FAIL | 版本/lock/source 已记录，但原始 pip check 两官方 metadata 冲突未消除 |
| G2.1 | 不再要求 Head / Wrist 固定组合 | SOFTWARE VERIFIED | 动态选择 SceneGraph/RenderSpec/Manifest；真实 Isaac NOT EXECUTED |
| G2.2 | 单相机和多相机正常工作 | PARTIAL | CPU 合约及小 Native 双路；真实 Isaac C1/C2 NOT EXECUTED |
| G2.3 | Camera ID 不再隐式决定功能 | SOFTWARE VERIFIED | 显式 per-camera FOV/视图/布局；非名称推断 |
| G2.4 | Isaac 与 Native 使用统一导出契约 | PARTIAL | 共享 HDF5 合约实现/测试；真实 Isaac export/readback NOT EXECUTED |
| G2.5 | 原始 RGB 不被默认裁切或覆盖 | SOFTWARE VERIFIED | raw PNG 精确像素与显式派生变换；历史 12-frame spotcheck |
| G2.6 | 旧数据与 PI0.5 适配器兼容 | PARTIAL | PI0.5 保持模型专用三视图；旧 Native 读回有限通过；无模型训练/真实 Isaac C6 |
| G3.1 | 目标物体可见性检查 | PARTIAL | CPU + 小 Native 真实几何 ID；Isaac 真实 IDs NOT EXECUTED |
| G3.2 | 识别全程遮挡 | SOFTWARE VERIFIED | CPU Q2 all-view fail；小 Native blocked-view negative；真实 Isaac Q2 NOT EXECUTED |
| G3.3 | 识别关键阶段视觉证据缺失 | SOFTWARE VERIFIED | roles/events/windows 与 exact camera subset；真实任务事件 NOT EXECUTED |
| G3.4 | 识别无意义静止及无效运动 | SOFTWARE VERIFIED | actual q/dq/entity pose/applied action 单关节归一化及 sourced floors；真实 Isaac Q5 NOT EXECUTED |
| G3.5 | Episode / Segment 两级排除 | SOFTWARE VERIFIED | 独立 core/context、单一连续区间、禁止非连续拼接；真实 Isaac Q6 NOT EXECUTED |
| G3.6 | 保证 State / Action / RGB 对齐 | PARTIAL | CPU tamper negatives、小 Native clocks、历史全部 frame metadata；真实 Isaac NOT EXECUTED |
| G3.7 | 模态和相机独立准入 | SOFTWARE VERIFIED | state/action 与 RGB 分开；missing segmentation abstain；互补 view pooling/exact subset |
| G3.8 | 可追溯 Quality Receipt | SOFTWARE VERIFIED | Episode/spec/capture/code hashes 与统计/intervals；单独软件进程不等于敌对进程隔离 |
| G4.1 | 真实 GPU 运行完整任务 | NOT EXECUTED | Torch kernel / Kit updates 不替代真实 Isaac Episode |
| G4.2 | 完整 Episode 生成 | NOT EXECUTED | 无验收用真实 Isaac sealed Episode ref |
| G4.3 | 任意命名相机成功采集 | NOT EXECUTED | 无验收用真实 Isaac RGB/ID capture ref |
| G4.4 | RGB 成功导出 HDF5 | NOT EXECUTED | 无验收用真实 Isaac HDF5 hash |
| G4.5 | State / Action 正确关联 | NOT EXECUTED | 无真实 Isaac 完整轨迹可核对 |
| G4.6 | HDF5 实际读回验证 | NOT EXECUTED | 历史 Native/CPU HDF5 不替代 Isaac |
| G4.7 | Quality Gate 实际执行 | NOT EXECUTED | 无验收用真实 Isaac 独立 quality receipt |
| G5.1 | Native MuJoCo 回归通过 | PARTIAL | 小模型 EGL scoped suite + 历史 readback；宽回归仍有失败/错误 |
| G5.2 | 旧 Head/Wrist 数据兼容 | PASS WITH LIMITATIONS | 两历史 HDF5 原文件 read-only 精确 clock/state/action + 12 RGB samples |
| G5.3 | CPU 合成测试通过 | PASS (scoped) | 最新八文件 394 passed 101.48s；不是全仓通过 |
| G5.4 | 完整技术文档 | PARTIAL | 00–06 已有、07 初稿；未执行项/版本差异仍需后续刷新 |
| G5.5 | Phase3 最终验收报告 | DRAFT INCOMPLETE | 本报告交付不等于验收通过，不冻结 Phase3 |

另行强隔离前提：bwrap mount/user namespace **BLOCKED**。不得用一个 reviewer 字符串、subprocess exit0 或未经选定的 PRoot 自动降级代替强隔离。

## 3. Actual changes and architecture boundary

以下为共同候选 checkout 已落盘实现的范围摘要，不宣称本审查重新实现/测试所有改动。逐文件清单与当前 hash 在六份 JSON/manifest；详细合同见 [02](02-camera-contract.md)、[03](03-image-preprocessing.md)、[04](04-observation-quality-gate.md)、[05](05-isaac-lab-e2e.md)。

| Boundary | Before | Candidate after / qualification limit |
|---|---|---|
| Core cameras/export | Isaac 固定 head/left-wrist 组合；可能隐式名称/FOV行为 | 复用 SceneGraph.cameras、RenderSpec.views、RenderManifest.streams；显式 camera/variant 选择、每路 resolution/K/pose/frame/time，缺失/重复/歧义严格失败 |
| Identity / synchronization | 三视图或全局同步容易混作核心要求 | camera_id 是组件身份，view_id 是视点；physical 绑定 scene camera，virtual 使用显式 pose/K 和 view.<view_id>；sync_group 显式，同组严格一致，异组独立，无补帧 |
| Raw RGB / derivation | MP4 decode 或 adapter crop 与原始图像界限不够清晰 | 原始 RGB PNG bytes hash + 精确解码像素；legacy MP4 显式 lossy 标记；HDF5 无默认 crop/resize；显式派生 transform 保留 source/output hashes、frame map、K更新、half-pixel convention |
| H3 / PI0.5 | H3 T-layout 和 PI0.5 三视图可能被误当全局协议 | H3 legacy t3 留作 adapter-only preset 和显式 camera/FOV配置；PI0.5 三视图/224 padding 不改、不推广成通用 API；无训练执行 |
| Data admission | archival export 与训练可用性容易混同 | 新独立 Quality evaluator 位于 capture 与 training export 之间；archival episode_export 不等于 admission；quality export 重新鉴定 sealed inputs，不信 producer pass旗标 |
| Visibility | 3D projection 不能证明真实遮挡 | internal native Object-ID/instance segmentation + explicit role→entity，多个 geom IDs 合并；零像素实体也要映射；floor/world/hardware 显式 background/known owner/null，不猜 target；缺失/不可靠 abstain |
| Motion | Requested action 或通用 joint L2/speed不足 | actual q/dq、applied/requested、entity pose/gripper/events；每关节 units/ranges 与 sourced noise floors；有效任务进展不等于 terminal Judge success |
| Episode / segment | 全 Episode 失败容易抹去有效片段 | State-action/RGB/per-camera/segment 分开；source actions [start,end)，observations 含端点，context连续，保留 action mask；不删除 original、不拼接非连续跨度 |
| Camera selection | 全相机 pooled pass 可能授权缺关键 view 子集，individual fail 可能误拒绝互补相机 | evaluate_camera_selection 用已重新验证 receipt 的原角色/阈值/events重算 exact subset；unique role/event view 缺失 fail；互补 reliable views 可 pooled pass；segment仅处理接触context的actual events，不篡改spec |
| Isaac execution | import/三步hold不能证明任务管线 | online capture / source-bound runner + run-local配置生成工具已实现；独立 review subprocess与admitted export桥接已有CPU测试；真实 Isaac完整执行仍 NOT EXECUTED |

Receipt 保留 Episode/task/camera/frame/controlstep/time/RGB/segmentation 绑定、spec/source-code hashes、pixel counts、first/last/invisible intervals、events/normalized actual motion及pass/fail/abstain/not_applicable。可靠未遮挡面积未声明时不算visibility ratio。短抓取遮挡仅在实际事件和充分pre/post上下文下容忍。Segmentation仅内部质量信号，不写VLA input，不新增depth。

## 4. Environment audit, two unresolved conflicts and isolation

实际 raw-audit01 执行时间：2026-12-10 15:04:01.202162–15:04:06.418294 UTC。verification03：17:01:35.983078–17:01:45.215525 UTC，**overall FAIL**。原报告位于 R/environment（不是用其它同名根文件代替）。

| Observed item | Value / boundary |
|---|---|
| Base | Ubuntu22.04 / GLIBC2.35；系统Python3.10.12，CondaPython3.10.14；不是项目runtime |
| Project | /root/datafarm-i04/venv，Python3.12.12；include-system-site-packages=false；user-site/ambient Python paths清除；project package origins/editable hooks检查通过 |
| Official Lab source | release3.0.0 / e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4；完整archive/tree绑定，不把archive假称clean Git checkout |
| Source component | isaaclab distribution28.0.0 ≠ source release28 |
| Versions | torch2.11.0+cu130、torchvision0.26.0+cu130、Sim6.2.0.0、Newton1.6.1、warp-lang1.17.0 |
| GPU | RTX5090，driver580.95.05，Torch compiled CUDA13.0，cuda:0 tensor kernel sum-squares140；**只证明Torch CUDA** |
| Driver compatibility | 超过Lab/CUDA13 Linux floor580.65.06，低于Sim列出的tested595.58.03；风险未消除，不能据此断言所有旧driver必失败或擅自升级driver |
| Reproducibility | lock/freeze/source/版本日志已保留；pip check未通过，不能称可复现且兼容的合格环境 |

原始 pip-check-00 exit1，170 bytes，SHA256 **208deec31d7d5f53b0371447f10d8796ee4182ac2f87b263db7f7bffcd13c76a**；精确stdout副本在 evidence/logs/verification03-pip-check.stdout.txt：

    isaacsim-core 6.2.0.0 has requirement fsspec==2026.2.0, but you have fsspec 2026.6.0.
    isaacsim-kernel 6.2.0.0 has requirement urllib3==2.7.0, but you have urllib3 2.8.0.

独立核查 R/reports/dependency-conflict-resolution-01.md 与其 evidence-manifest 共 **23 HTTPS requests**，确认public wheel METADATA与installed METADATA相同。官方v3.0.0 source/lock/uv overrides确有保留较新floor的resolver workaround；**uv resolve/sync exit0不等于原始pip check exit0**。有界官方索引/发布/issue检索未找到满足same Sim6.2 release + 两floor的corrected publication；不是断言未来不存在。urllib3>=2.8有独立安全公告支持；fsspec floor来自既定要求与source/lock，**未建立fsspec漏洞依据**。实际Torch METADATA是fsspec>=0.8.5，不能声称Torch硬要求2026.6。

不重复安装、不降floor、不修改METADATA、不伪造pipstdout、不动全局Python/CUDA/driver/库链接以换PASS。严格G1保持FAIL。

强隔离：实际 unshare return1（root propagation Permission denied）；bwrap return1（Failed to make / slave: Permission denied）；CAP_SYS_ADMIN_effective=false。R/reports/server-tools-bootstrap-01.json仍PARTIAL，bwrap namespace **BLOCKED**；PRoot **NOT SELECTED**，没有隐式降级授权。ffmpeg/git wrapper或合成视频检查通过不能充当sensor capture或敌对expert隔离。

## 5. Startup and USD library-order diagnostics — not Episodes

| Attempt / mode | Process result | Physics steps / app updates | Interpretation |
|---|---|---|---|
| startup02 kitless | exit2 | 0 steps | headless parser defect，保留失败 |
| startup02 kit-RTX | exit2 | 0 steps | 同诊断失败，不是Episode |
| startup03 kitless | exit2 | 0 steps | KeyError: No articulations matching pattern '/World/StartupDiagnosticCube' |
| startup03 kit-RTX | exit127 | 0 steps | missing USD/MDL libraries、undefined pxr symbol collision；worker STARTING不覆盖失败exit |
| library-order01 cold-kit | exit0 | 0 steps / 3 app updates | STARTUP_COMPLETED_NOT_QUALIFIED |
| library-order01 official-preimports | exit127 | 0 steps | 对照失败 |
| library-order03 same official-preimports control | exit127 | 0 steps | 可复现对照失败 |
| library-order03 explicit installed Kit USD / Kit pxr first | exit0 | 0 steps / 3 app updates | 仅child-process library绑定诊断成功，未推进physics/采集camera |
| startup04 (new revision executed) | 两mode exit0 | 各32 physics steps | DIAGNOSTIC_COMPLETED_NOT_QUALIFIED；见§5.1：Kit-RTX三buffer全zero、cube低于地面 |

startup03实际结束17:09:14.012176 UTC。library-order01/03 suite created分别17:14:19.076273 / 17:18:21.935955 UTC。已逐项绑定suite和worker JSON source SHA及stdout/stderr；大worker module/library inventories仅引用hash，不整份重复复制。

usd-import-sequence01逐步对照显示isaaclab Camera import首次加载site-packages/pxr和usd_exchange.libs；R/reports/rtx-library-order-diagnosis-01.md归因USD26.8 preimport与KitUSD25.11冲突。library-order03显式provider来自已安装Sim的omni.usd.libs-1.0.3+187cf21b.lx64.r.cp312，process-library-environment记录child paths及libusd_tf hash；没有系统library link/package metadata修改。**这是diagnosis，不是完整生产入口修复或RTX数据证明。**

所有上述startup/library-order结果均无验收用Episode/RenderManifest/capture/quality/HDF5 refs。两mode不是两Episode，3appupdates不是3physicssteps；startup04真实CUDA solver 32steps仅是诊断，不等于完整IsaacGPU任务。G4明确 **NOT EXECUTED**。

### 5.1 Additional actual startup04 — explicit all-zero / invalid-contact evidence

本节是本初稿期间收到的真实新进展，不覆盖startup02/03失败。R/environment/startup04 suite执行2026-12-10 17:27:07.058713–17:29:30.371064 UTC，suite SHA256 **67b3c80aac890708349184d4cfb914636ab627866dce808bd0033bcd54d4dc7e**，实际script SHA256 **aecdd59e37001d9f6e40630891c2792b65f799d863f9d90cacb2aea4bde977b3**。两mode均exit0、各完成32 physics steps，dt1/120、末时刻0.26666666666666666s。worker记录actual solver/model/body buffers在cuda:0；这确实是新真实GPU diagnostic stepping，**不是Episode或task动作qualification**。

| Mode | Worker SHA256 | Final cube z (m) | RGB / RGBA / instance-ID nonzero elements | Verdict |
|---|---|---:|---|---|
| kitless | d817c2f692428d6415a5e7d9ebe7552f6ccafa026123d3f8044d0945d23f7c7c | -0.10970009863376617 | 49092 / 65476 / 16384 | nonzero diagnostic output only — NOT QUALIFIED |
| kit-rtx | 20a2358f20955bc1050242dd51bc131cad3c0bd2a4265328731043a5b6857f1a | -0.10970009863376617 | 0 / 0 / 0 | ALL THREE BUFFERS ZERO — NOT QUALIFIED |

**Kit-RTX 全部 RGB/RGBA/instance segmentation 数组为0，包括RGBA alpha；不是仅target零像素。** 本审查从本地原NPY读取真实payload（不是用图片黑色观感猜测），独立重计非零元素并逐文件SHA匹配worker；不能把这种空输出冒充可靠“物体全遮挡Q2”或usable RGB。Kitless RGB非零只说明其diagnostic buffer非空，无task-critical可靠映射或Episode准入。

两mode cube从z0.25下降0.3597000986337662m，末z=-0.10970009863376617。用户明确报告cube无collisionprops；已绑定实际位置读数，未由本审查另做collision单变量实验。因此自由落体/穿过ground不是physical contact PASS。不存在robot、完整task/actions、sealed Episode、quality receipt或admitted HDF5。

脚本status DIAGNOSTIC_COMPLETED_NOT_QUALIFIED只证明诊断命令完成。**G1 FAIL（两pip冲突）、bwrap BLOCKED、G4 NOT EXECUTED均不改变**。Boyle production-USD修复scoped tests仍待新pin；run-local collision单变量startup05已执行但仍不合格（§5.2），不从此exit0倒填成功。

独立raw readback证据优先于脚本status：R/reports/startup04-independent-readback-01.json，SHA256 **be3668d109ea3c6bc0248c5d7c1bdcb0a4b351a41e05e4f69f80dfe70956eabc**，created2026-12-10T17:32:38.584127+00:00；逐mode三NPY的SHA/shape/dtype/nonzero与本审查payload计数一致。main个人viewimage记录Newton灰色checkerboard、Kit全黑（这里明确归属main的视觉观察，非本审查重新viewimage）。Kit-RTX实际stderr含 **libGL.so.1 missing、VkResult ERROR_INCOMPATIBLE_DRIVER、vkCreateInstance failed / Vulkan1.1不支持、GPUfoundation device init failed**；exit0不能覆盖graphics失败。当前graphics probe尚无纳入结果，仍待后续独立证据。

### 5.2 Final bounded addition: startup05 collider candidate

本初稿收束前最后一次证据更新：R/environment/startup05，suite SHA **9b16b473ae2de36b06704239167f90c978a6320770d789c9090b6ed536d4bd44**，script SHA **e542ba33559ad9867066107babc94fa615bb425497e08fadcd256d449c49d14b**，执行17:34:28.236347–17:35:24.909038 UTC。两mode各32steps、exit0；用户声明唯一变化为cube collider（本审查不新增脚本diff实验）。两mode末z **0.019502365961670876m**，相对startup04基线 **-0.10970009863376617m** 改变；末vz **0.1318136751651764m/s**，仍bounce，32steps不足以判断稳定接触。**不能标P0/physics PASS**。

Kitless RGB/RGBA/ID非零元素 **49108 / 65492 / 16384**；Kit-RTX **0 / 0 / 0，全buffer仍zero**。本审查只读三NPY各mode重新校验SHA与非零计数，与worker记录一致；不复制NPY、不跑GPU。碰撞单变量诊断执行完成不等于ground稳定、RGB合格、task/Episode或训练准入。保留startup04和startup03原失败，不覆盖。**G1 FAIL；G4 NOT EXECUTED；后续graphics/production新结果另append，本初稿不无限等待。**

## 6. Camera matrix — C1–C6

| Case | Required configuration | Available software / Native evidence | Actual Isaac GPU Episode / HDF5 readback |
|---|---|---|---|
| C1 | single camera.overhead | CPU arbitrary single-camera/config schema exercised | NOT EXECUTED |
| C2 | camera.overhead + camera.side | CPU dual-camera/complementary pooling; small Native clear+blocked views, not Isaac | NOT EXECUTED |
| C3 | heterogeneous raw resolutions | CPU per-camera shapes/intrinsics; small Native 160x120 + 128x96 | NOT EXECUTED |
| C4 | physical mounted camera | CPU source mounts/extrinsics; real Isaac mount binding unverified | NOT EXECUTED |
| C5 | explicit virtual view | CPU schema/config support only; real backend view support unverified | NOT EXECUTED |
| C6 | legacy Head/Wrist | historical Native readback pass_with_limitations; not new Isaac backward-compatibility capture | NOT EXECUTED |

C1、C2、C6必须有真实Isaac数据读回；当前三项都没有。C4实际physical mount与C5真实virtual backend支持不得仅靠schema声明通过，也未按不可用自动标not_applicable。C3不同分辨率/内参已有CPU及小Native支持，不替代Isaac。

## 7. Observation quality matrix — Q1–Q8

| Case | Required positive/negative scenario | Observed CPU / limited Native result | Actual Isaac GPU result |
|---|---|---|---|
| Q1 | visible target and useful motion | PASS state_action/RGB in CPU fixture; failed terminal alone not discarded | NOT EXECUTED |
| Q2 | target all-view physically occluded | CPU RGB fail/state_action retained; Native blocked-camera negative, not Isaac all-view occluder | NOT EXECUTED |
| Q3 | only one view sees target | CPU and small Native pooled RGB pass; per-camera fail/pass separate | NOT EXECUTED |
| Q4 | brief grasp occlusion with actual event context | CPU sourced pre/post window pass; physical contact/occlusion unexecuted | NOT EXECUTED |
| Q5 | empty/static/no useful progress | CPU fail; reused real strategy cannot be relabelled Q5 | NOT EXECUTED |
| Q6 | partially invalid trajectory | CPU contiguous core/context eligibility; no stitching; physical test-action case unexecuted | NOT EXECUTED |
| Q7 | segmentation absent/unreliable | CPU and small Native missing-seg sidecar RGB abstain, no projective pass | NOT EXECUTED |
| Q8 | image/action time mismatch | CPU fail and Native metadata-negative rejection; no genuine Isaac timing defect measured | NOT EXECUTED |

所有Q1–Q8有明确CPU测试名称和源文件/候选hash，记录在visibility-quality-tests.json；72-test selection/evaluator执行及394-test候选执行包含这些测试。**合成mask与测量fixture测试不声明真实GPU遮挡/抓取证据。** 小Native确有native几何ID与RGB采集，但不是真实Isaac Q矩阵。

Q2/Q3/Q7/Q8不应无条件删除有效state/action；Q1最终Judge失败不使有效尝试整条丢弃；Q4使用实际event context；Q6保留原source steps/context，不拼接非连续跨度。Q7派生缺seg、Q8时间损坏要明确标negative sidecar，只改副本，不能改原始Episode/RGB。Q5/Q6需独立标无意义测试动作，不能把现有manual策略伪称空动作或优化成新controller。

独立export review01找到P1子集遗漏critical-role/event-view绕过和P2互补view误拒绝；review02在其明确pinned CPU revision上完成修复再核查（72 passed 11.94s，临时HDF5移除，durable报告保留）。当前exact-subset API与export默认individual→all-reliable fallback的测试通过不等于动态任务验收，也不证明host强隔离。

Run-local生成脚本位于R/runtime/build-isaac-qualification-configs-01.py；R/reports/config-generation-contract-01.md保留失败/修复记录。cpu06为18 configs + 9 source/strategy checks，**不是27次pytest、不是18个Episode**。TaskExpert显式entrypoint修复后local schema/ref验证通过；server actual prepare/check source未由此local测试读取，**NOT EXECUTED**。manual-reused策略只原样复用，不新增controller；事件/成功/scenecheck不能由生成器伪造。

## 8. Native evidence and HDF5 readback

### 8.1 New small Native MuJoCo/EGL integration

R/reports/native-visibility-integration-01.json保存真实小XML模型、NativeScene.step/snapshot、EpisodeRecorder、NativeOnlineCapture、VisibilityCapture、原PNG/NPY、source-bound capture和gate。四个positive组合覆盖callback顺序和4/5 terminal steps（stride2），有160x120和128x96两camera；blocked view 0 target pixels，clear view >100。相同target/occluder颜色排除颜色mask替代解释。

其converter曾接受错误RGB time_s并替换Episode clock、silently collapse duplicate rows；已修复并保留negative-before log。restricted blocked-view RGB fail但state/action pass；absent-seg RGB abstain。专属regression **130 passed 35.19s**（含CPU项和真实small EGL），不是130个物理Episode。fixture-specific motor wiring/显式callback chaining，不是生产entry/full AIRBOT/Isaac GPU或physical/visual独立验收。

### 8.2 Historical Iteration03 original artifacts — read-only consistency

R/reports/native-historical-readback-02.json为**pass_with_limitations / exit0**，started16:36:46.299388、finished16:39:34.388845 UTC。manual由既有WSL NativePython，cap因WSL中断由WindowsPython3.12/h5py3.16/NumPy2.5.5恢复。无新simulation、GPU、capture或export；Iteration03原件不改。

| Original historical sample | Original HDF5 SHA256 | States | Actions | Frames (two cameras) | Result |
|---|---|---:|---:|---:|---|
| manual-online-canary-12 | a76940ebf1102573089b088b87b3c509b4928afb9cd335cb261fa3380f58fc39 | 6263 | 6262 | 3134 | exact state/action/frame metadata；6 PNG spotchecks |
| cap-dev18109-online-16 | b046a5a51604ea6c887e905451f9dd0887ed433294b9cf0f7bc1000ef9cdebb9 | 4924 | 4923 | 2464 | exact state/action/frame metadata；6 PNG spotchecks |

两原HDF5 before/after hash匹配；每Episode24个current episode_arrays datasets精确比较（NaN-equal），全部5598 frame metadata匹配（control/action/time/K/pose/source）；12 PNG first/middle/terminal samples整图像素一致，零差异。**12-frame spotcheck不是所有RGB frame/pixel全检**。

原dataset_admission、judgement、calibration_pixel_verification、state_playback/action_replay仍unverified。current native-online full validator与full historical inventory rehash因进程中断**NOT COMPLETED**，不从有限readback倒推PASS。readback01 incomplete snapshot原SHA aaf80d5616c3d8386de265e725dca092a70811781f3a45d00b67fb50e12ce645保留；02不篡改01，也不替换historical backend/code pins。不存在验收用真实Isaac HDF5，G4 readback **NOT EXECUTED**。

## 9. Regression and static checks — no additive totals

| Independent invocation | Actual summary | Scope / source |
|---|---|---|
| candidate-regression02 (latest) | **394 passed in101.48s** | 8 CPU/Native test files；log+JUnit，不是Isaac |
| candidate-regression01 (earlier) | 381 passed in101.75s | 同八文件较早revision，保留不是累计 |
| final-components01 | 218 passed in21.91s | overlapping scoped component tests |
| observation-camera-selection02 | 72 passed in10.64s | evaluator/exact subset，CPU fixtures |
| Native visibility regression01 | 130 passed in35.19s | 小Native真实EGL + CPU测试 |
| H3 contract-migration-full | 130 passed in96.75s | related unfiltered suite；较早120pass/2fail、124pass/2deselected保留 |
| dedicated runner after parser修复 | 67 passed in1.63s | docs05记录的专属CPU执行，包含于/重叠候选scope；不可加总 |
| config-generation-runner-entrypoint06 | 15 passed,39 deselected in2.52s | 只entrypoint选择测试，不隐瞒deselection |
| broad full-regression01 | **15 failed,2487 passed,8 skipped,34 errors,161 subtests in1117.18s** | 原失败日志完整保留；未获得全仓clean PASS |
| earlier Native/scene/readback scope | 431 passed,7 skipped +16 subtests | docs06；7个EGL资格skip不是PASS |
| concurrency-recheck01 | 1 passed in2.54s | 单独时序问题核查，不能倒填宽回归通过 |
| lint-rules02 | 11 rules；0new/0known/0waived violations | 实际log，不是空命令 |
| lint-imports02 | 7 kept,0broken | 263 files/758 dependencies；6 ignored imports明确保留 |
| instructionaudit02 | FAIL, git exit128 | WSL Windows .git pointer错误；本证据目录原副本及另名失败副本都是该失败bytes |
| instructionaudit03 | 872 files,54 embedded prompts,8roles,errors=[] | Windows实际检查log，不宣称WSL audit02通过 |

八文件：test_camera_decoupling、test_camera_transform_contract、test_isaac_environment_audit、test_isaac_qualification_contract、test_native_visibility、test_observation_quality、test_quality_hdf5、test_h3_carrier_quality。candidate02 XML timestamp2026-12-11T01:11:29.483539+08:00；log SHA462c74a07fd1ddbfc216b971cc5412080ba4f6e78f80a602042df5527b725405，XML SHA21d2723dda69f7bfa4c1eaafbdd228cd2269f56f8c8335e7b089068cb4b2138c。

**不得加381+67、394+67、381+394或其它重叠执行。** count只属于各次命令，不表示全部当前dirty bytes恰好被该历史执行测试；后续改动要fresh source pin与重跑。宽回归WSL Windows gitfile造成大量失败/34errors、两旧H3项后scoped修复、并发项后单独recheck，Windowscollection另有fcntl问题；这些原因不把原宽回归转成PASS。checkpoint里running slow jobs没有完成receipt时不算PASS。

## 10. Delivered evidence package and raw-source anchors

本次仅写 docs/phase3/iteration-04/07-acceptance-report.md 与 evidence/phase3-iteration-04/，没有改src/tools/tests或docs00–06。六份required JSON：

| File | Meaning |
|---|---|
| environment-audit.json | 原环境inventory/版本来源索引，不冒充G1 PASS |
| environment-verification.json | 原verification03 FAIL、两pip冲突、bwrap BLOCKED、startup/library-order与独立readback |
| isaac-lab-e2e.json | G4 NOT EXECUTED，真实diagnostics分列；无sealed Episode/capture/admitted HDF5 refs |
| camera-contract-tests.json | 完整C1–C6 matrix + scoped软件/Native evidence |
| visibility-quality-tests.json | 完整Q1–Q8 matrix、CPU test identities、independent review与小Native limits |
| hdf5-readback.json | 两historical Native read-only readback；原unverified gates与12-frame限度保留 |

另有 evidence-manifest.json：六JSON及本报告SHA、当前28个candidate文件/7份docs00–06 hashes、原goal、各源报告path/SHA/bytes/mtime、**59份精简原日志/JSON/XML副本**的original/copy哈希与复制规则。不复制大HDF5、原RGB/ID payload、archives、store或SSH/credential文件。NPY仅只读hash/计数并记原路径，不复制到Git证据目录；startup suite和独立readback小JSON保留exact bytes。

| Crucial original source | SHA256 |
|---|---|
| R/environment/environment-verification-03.json | b42e774117e5248fcb5e48d67af1c70b2a2f79f5d1b38e37d6f06e7d3301e358 |
| R/reports/dependency-conflict-resolution-01.md | 31517849d47cdbc032c6eef0c243714160c09e5f1bcd1a902d866515ccfe9d10 |
| R/environment/library-order03/library-order-diagnostic.json | ae3d909c94d3a8efd1ee333399f0f3a0144f13a85a549d2720a4cdea700f45d4 |
| R/environment/usd-import-sequence01/import-sequence.json | 4695a4e637c48ff03f81cc15f728ff11f2ac0f405abb9b03a22a02c120307f13 |
| R/reports/rtx-library-order-diagnosis-01.md | 8b0a271448579e01191ef5e29e8b3e07fa98e59e7b7b4c7bc8da0c25afc0e2b5 |
| R/environment/startup04/isaac-startup-diagnostic.json | 67b3c80aac890708349184d4cfb914636ab627866dce808bd0033bcd54d4dc7e |
| R/reports/startup04-independent-readback-01.json | be3668d109ea3c6bc0248c5d7c1bdcb0a4b351a41e05e4f69f80dfe70956eabc |
| R/reports/native-historical-readback-02.json | a786da3f74933a4a8d4ddb8d7d5922ed331962a17d9f22e4bf0b317dc6f73dbe |

这里source hash证明记录bytes身份，不自动证明其physics/task质量。若原路径后续被其他执行更新，保留当时copy与其SHA，新结果新attempt/追加索引，不原位抹去失败。本次核对audit02原bytes确为gitfile failure；不采信先前summary所称成功863-file副本。audit03 Windows872文件成功与WSL失败分开。

## 11. Remaining work / refresh triggers

1. strict G1：官方可验证same-release corrected metadata/完整依赖交集，原始pip check真实exit0与fresh source/isolation lock verification。当前两冲突不可waive。
2. expert强隔离：解决bwrap mount/user namespace权限或另获明确可接受方案及真实验证；PRoot未选择，不能默认fallback。
3. graphics：查明libGL/Vulkan/GPUfoundation失败，matched fresh process evidence及nonempty、可靠native RGB/IDs；不因Kit exit0标PASS。
4. physics：startup05 collider候选虽已真实执行，仍bounce/32steps不足稳定；需要真实contact/ground稳定证据。startup04无collider穿地不合格。Boyle production-USD scoped修复测试与实际入口新run需各自pin；没有新增controller目标。
5. server source-bound prepare/check→配置生成→完整原manual策略Episode→actual camera/events→独立quality→严格full/contiguous segment admission→HDF5 readback。C1/C2/C6及Q1–Q8真实Isaac仍NOT EXECUTED；C3/C4/C5按原要求和backend支持实测，不降标准。
6. broad regression全仓未clean；保留15fail/34errors/8skip，后续fresh完整范围或明确未解决项。旧Nativefull validator/inventory未完成的缺口继续明示。
7. candidate source仍由Boyle/main修改：本报告hash快照不是未来freeze。17:32:47.894UTC重新观察时tools/isaac_lab_qualification.py已比17:24:54.596UTC快照变化；记录两个观察hash，不把394测试倒绑新代码。完成sourcecommit后新增actualcommit pin文件，不提前造commit，也不自动push。

**交付这份INCOMPLETE初稿只完成证据整理，不完成Iteration04动态验收。G4 NOT EXECUTED；Phase3不冻结。**

## 12. Last bounded addendum — committed source, regression03 and graphics diagnostic06

**后续 snapshot：2026-12-10T17:43:27.893Z。本节更新前文形成时的事实；不覆盖原 dirty snapshot、失败日志或旧执行结果。最终验收仍 INCOMPLETE；G1 FAIL，bwrap BLOCKED，G4 NOT EXECUTED。**

### 12.1 Actual source commit / no retrospective pin rewrite

主代理已提交 **ad84e22dbf2217f89990b559992643ba62c5be20**，parent为认可基线 **2408e609d743da3731986206266a1d1ca2d9b129**。实际Git HEAD与该commit一致；28个src/tests/tools文件已commit（Git numstat为7312inserts，详见pin），docs/evidence此时尚未commit。main未改、未push为用户明确确认；本审查没有stage/commit/push/PR。

新增 evidence/phase3-iteration-04/source-pin-latest.json，绑定actualcommit、28个current file SHA/bytes/mtime、commit blob SHA/object IDs，以及428测试log/XML范围。逐文件核对commit内容与checkout：8文件exact bytes，20文件仅Git checkout CRLF/LF换行差异；没有源码内容漂移，tracked source diff为空。**旧candidate_commit:null及UNCOMMITTED_DIRTY_CHECKOUT仍是原时点事实，不能改成现在commit再假称早先运行已使用此commit。** server startup06的run-local script pin另记，不宣称此sourcecommit已部署或实测完整任务。

### 12.2 Latest scoped test evidence (non-additive)

| Invocation | Actual result | Boundary |
|---|---|---|
| candidate-regression03 | **428 passed in106.64s** | 同8文件CPU/Native scope，0failure/0error/0skip；不是Isaac完整GPU任务 |
| Boyle dedicated runner tests | 101（用户handoff） | 已包含在428范围，不加101+428 |
| lint-rules03 | 11rules / zero violations | 保留独立原log |
| lint-imports03 | 7kept / 0broken | 263files/758dependencies、6ignored imports |
| instructionaudit04 | Windows883files / 54embedded / 8roles / errors=[] | 实际原log，既有WSL失败保留 |

candidate03 log SHA **d8817abe1a32d0880dba79bdd690e22082f2efd16bfcdc76e509780efb500b8c**；JUnit SHA **a4b72c12da878ab171f5b1294a49a0a46261d53d015b63ed7f6a21a5db149ec6**，timestamp **2026-12-11T01:38:56.851251+08:00**。8files与前文candidate02相同；production USD helper及timeout600修复的source已commit。**428不能与101、394、381、67或其它重叠测试累计。** log/XML没有执行时源码hash manifest；当前commit/file核对不倒填为历史exact-byte execution pin。宽回归既有15fail/34errors/8skip不因这次scoped测试变clean；完整Isaac E2E未执行。

### 12.3 Actual startup06: graphics01 library paths only, still all-zero

R/environment/startup06只运行 **Kit-RTX**（不是两mode），suite 2026-12-10T17:40:48.630616+00:00–2026-12-10T17:41:18.287730+00:00，SHA **331a7ba322f9da6dd60df937ad78e76e167d08f4fb0079b68365d61c82fc4fba**；run-local script SHA **e542ba33559ad9867066107babc94fa615bb425497e08fadcd256d449c49d14b**。相对startup05仅graphics01 child-process library路径变化为用户handoff，实际process-library-environment已绑hash。32physicssteps、exit0，但仍DIAGNOSTIC_COMPLETED_NOT_QUALIFIED，**不是Episode**。

实际stderr已无libGL.so.1 missing，但 **Vulkan ERROR_INCOMPATIBLE_DRIVER仍存在**。原RGB [1,128,128,3] uint8、RGBA [1,128,128,4] uint8、instance-ID [1,128,128,1] int32 **nonzero全部0**；本审查读取三NPY payload重新计数与原SHA一致。通用GL加载修复不等于RTX renderer/相机合格，不得把zero buffer解释为可靠all-occluded目标负样本。

R/reports/rtx-graphics-environment-diagnostic-01.md SHA **f98121b67212dc2765c4dd689240cc95261b16a42c12e9dc9d3035633bed45cb**：通用四库GL/GLX/GLdispatch/Vulkan load检查通过；真实vulkaninfo --summary exit1，loader-debug默认ICD目录 **Found no files**；checked container-visible NVIDIA vendor graphics libraries/ICD缺失。compute/NVML存在不是graphics。报告未查看宿主filesystem/Docker配置，不能声称宿主肯定无driver；需要管理员核查graphics-capable容器/真实ICD挂载。未生成fakeICD、未选softwareGPU、未改kernel driver/系统apt/全局metadata。generic ELF链可加载也不是完整dpkg/vendor-driver安装或GPU枚举PASS。

### 12.4 Source-bound collider comparison, still not P0

R/reports/startup05-collider-comparison-01.json SHA **de7c4008671d470da33a6b0c7d12ab1bb450bbbe92845be08172789f4ee3b72e**明确对照startup04→05仅cube collision_props变化。实际末z从-0.1097000986变为0.01950236596m，但末vz=0.131813675m/s仍bounce；32steps不足判定稳定/physicalP0。Kitless RGB非零49108，Kit-RTX仍全0。不因diagnostic exit0标physics/RGB PASS，不取代AIRBOT fulltask/Quality/HDF5。

### 12.5 Bounded delivery / evidence index refresh

六份required JSON新增bounded_refresh和latest_source_pin，原provenance/dirty snapshot/旧failure语义不改；manifest新增refresh记录和原索引hash历史，当前六JSON/本报告/newpin hashes另更新。新增12份最小原log/XML/JSON副本（总71份），不覆盖旧副本，不复制keys、NPY/PNG/HDF5/archive/store大payload。后续docs/evidence第二commit由main负责，**本审查不gitcommit、不push**。本addendum后不继续扩大诊断或功能；完整E2E、严格依赖、strong isolation和graphics资格仍待证据。

## 13. Resume snapshot — fixed-source regression and server access (2026-12-11)

This section supersedes prior **current-status** statements, not their historical
records. Source/code commit remains `ad84e22…`; docs/evidence was committed as
`1e83fde575b6340b0ca60577dcf883ff12a4971d`. Branch remains
`feat/phase3-i04-camera-quality-gate`; main/approved baseline are unchanged.
No complete Isaac Episode, RGB capture, QualityReceipt or admitted Isaac HDF5 has
been produced. **G1 FAIL / G4 NOT EXECUTED / Phase3 INCOMPLETE, not frozen.**

- Old session10139 ended exit1:93passed,1failed,5errors/6907.90s. Original evidence is
  retained; checkpoint no longer claims it is running.
- Same original four files now pass **99/99 in45.28s**, in a fresh immutable Linux
  ext4 source mirror from commit1e83fde. All988 archive/source hashes and Git
  executable modes were verified, independently reviewed, with no validator/test
  patch. ArchiveSHA256 `0ebef8714a26cc9b5bb95a182e87f228e70a2cdad632e2a1bc2c0ca6afc90eb4`.
- This is a new environment result: the old exact snapshot trigger is not uniquely
  established. Five setup stderr streams are missing; first failure predates both
  commits. See docs06 resume addendum and original/new logs.
- Direct lint/import/audit recipes pass (11rules/0violations,7contracts/0broken,
  889files/54prompts/8roles/errors[]). `make` itself is unavailable and its earlier
  exit127 is not called PASS.
- Complete unfiltered tests are a separate live attempt,
  `i04-byte-exact-full-regression-02`; final result is NOT COMPLETED until collected.
  No additive428+99 or other overlapping totals.
- Raw logs receive scoped `-diff` only; original bytes and all79 old Git evidence
  blobs remain intact. Previous whitespace-check warnings are not erased.

Three bounded Windows-native SSH attempts to `root@10.1.3.100:25513` now time out
exit255; no remote command ran. This is an access failure, not newly executed pip,
physics or GPU evidence. GitHub ls-remote works: main `a2c7b1ccd9ca310315cdd077415a38c11e1b0853`,
approved Phase3 branch `2408e609d743da3731986206266a1d1ca2d9b129`; the new branch is
not yet published. No duplicate GPU diagnostic was launched.

Previous measured blockers remain unresolved/not remotely revalidated:
1. Original pip check: official Sim6.2 core fsspec==2026.2.0 vs installed2026.6.0,
   kernel urllib3==2.7.0 vs installed2.8.0. Resolver overrides do not fix metadata;
   do not downgrade floors, patch installed metadata or waive strictG1.
2. bwrap namespace/mount EPERM. Administrator must enable the deployment's intended
   isolation; no implicit PRoot downgrade.
3. NVIDIA graphics ICD/vendor libraries absent in the container. Generic libGL fix
   is not RTX readiness; last actual32step buffers remain allzero. Administrator
   must recreate/configure the container runtime with graphics capability and real
   driver/ICD mounts, preserving image/volumes/authorized GPU identity. An env change
   in an already-running process cannot create those host mounts.

Shortest next check after access is restored:

```bash
/root/datafarm-i04/venv/bin/python -I -B -m pip check
/root/datafarm-i04/bootstrap/tools-02/bin/bwrap --ro-bind / / --proc /proc --dev /dev --unshare-user --unshare-pid /bin/true
env LD_LIBRARY_PATH=/root/datafarm-i04/bootstrap/graphics-01/root/usr/lib/x86_64-linux-gnu XDG_RUNTIME_DIR=/root/datafarm-i04/bootstrap/graphics-01/xdg /root/datafarm-i04/bootstrap/graphics-01/root/usr/bin/vulkaninfo --summary
```

Detailed fresh commands/source/log/limitations:
`R/reports/resume-regression-and-blockers-02.md`. Do not start the formal ledger
Episode run until readiness and isolation are truly verified. C1-C6/Q1-Q8 actual
Isaac matrix remains NOT EXECUTED; simulation-synthetic, not real-ready.

### Full-suite result collected (supersedes running status only)

`i04-byte-exact-full-regression-02`: **17 failed,2714 passed,8 skipped,161 subtests passed /541.86s**, exit1. All17 failures are in RTX contract tests: earlier real USD tests load an external `pxr` into the shared pytest process; the production read-only foreign-USD guard then rejects the filesystem-spy RTX cases before their intended branch. This is a newly discovered test-execution-isolation defect, not an authorized reason to weaken the guard. A bounded worker is repairing test isolation only. The8skips include root-required sandbox tests, Windows-only junction checks and PI0.5 checkpoint-restore collection; skipped is not PASS. No full-suite PASS or Isaac E2E is claimed.

### RTX test process-isolation repair — committed source b4bc462

The full-suite17 failures exposed a real **test execution isolation defect**: real
USD tests legitimately load a foreign `pxr` in the shared pytest interpreter,
whereas the RTX filesystem-spy tests model a fresh worker. The production guard
correctly rejects that environment. Removing modules/reloading native libraries,
changing the guard or skipping17 cases would be an invalid repair.

Commit **b4bc4627e04a6ce8aa36f97040af51d074a0a949** changes only
`tests/test_isaac_qualification_contract.py`:10 functions/28 parameterized cases
execute their original bodies in fresh Python `-I -B` children. A PID/node-bound
pytest Config marker prevents recursion. A successful exit must include exactly
one matching JUnit case, zero failures/errors/skips. Parent USD module identities
and actual library mappings remain unchanged. Existing foreign-pxr/library/source/
timeout/no-retry negatives still exercise the unmodified production functions.
Only the copied child environment drops inherited pytest options and third-party
autoload; stdout/stderr use UTF-8. This is CPU test isolation, not simulation or
host expert isolation certification.

Actual independent worker results (no additive totals):
- Before repair, specified collision-mass→RTX sequence:17failed/88passed in9.75s.
- Final repaired same sequence: **105 passed in57.79s**, zero skips.
- Final repaired RTX file: **101 passed in54.72s**, zero skips.

TestSHA256 `f6807c2a15e29331daa3579136e24ace1b2b0223311be67baeaaaf5cd5657a9c`;
production runnerSHA256 unchanged
`2fb5beea61f5c3ecfb5c9697b08f15caa7a534a707fe1f5b7315c2961c44c265`.
Original fullsuite17failure evidence remains. A **new complete unfiltered run**
uses immutable archive b4bc462, SHA256
`54d812853ef8c50d2f74cbd4551685f1814eb703c8496f6760cb393c952635ab`;
all **1011 files** match Gitblob/executable modes and Linux extracted-source
readback. `R/logs/i04-byte-exact-full-regression-03.{log,xml}` is NOT COMPLETED
until its final result is collected; no current full-suite PASS is claimed.
Direct recipes on this source:11rules0violations,7importcontracts0broken,
895instructionfiles54prompts8roleserrors[]. Source and tests pin are separate from
historical run pins. Independent source review and Native full-validator readback
are separate executions in progress; no Episode/judge/admission is upgraded.
### Independent test review and interrupted full checks — no completion claim

Independent review `R/reports/rtx-test-isolation-independent-review-04.{md,json}`
accepts b4bc462 with nonblocking notes, **no P1/P2**. Actual parent→child and negative
mutation probes verified one original test-body execution, no recursion, correct
JUnit rejection and unchanged parent USD state. The wrapper covers **10functions/
27parameterizedcases**; the earlier worker narrative28 is inaccurate and retained
as historical, while101/105 actual test totals remain correct. Production guard
was not edited. Optional classname/XML and timeout-output hardening is nonblocking.

Fullsuite03 at b4bc462 ended via WSL exit15 with no pytest summary or JUnit. Its
original PID1106 and Native validator PIDs1022/1027 were independently absent.
Fresh status/liveness checks, not a timeout alone, establish those attempts ended.
The subsequent sequential foreground fullsuite04 also ended via WSL exit1 before
a final summary/JUnit; it remains **interrupted_notcompleted**, not test PASS.
The WSL kernel records a Python OOM victimPID4339, anonymousRSS7223052KiB; that PID
is different from the recorded original workers. OOM is observed, but the exact
victim job and sole cause of both process losses are not established. No `FULL_SUITE_EXIT`
record exists for these interrupted attempts. All their partial logs are kept.

The independent read-only historical Native full-validator03 is now closed as
**HOST_PROCESS_LOSS / interrupted_notcompleted**. Manual completed5218 authenticated
reads, including1040PNG reads; last observed378.30s. `_validate` did not return;
`files.recheck` and CAP were NOT EXECUTED. The original02 limited-readback hash
remains unchanged; no old Episode/HDF5/judgement/admission was changed or upgraded.
This does **not** close G5's complete historical-validator gap.

After confirming previous handles were actually missing, one detached sequential
fullsuite05 was started against the exact same b4bc462 archive, with900s wall cap,
no heavy Native validator in parallel and an explicit terminal exit file. This is
a new bounded recovery attempt, not a replay of a live job. It remains **NOT COMPLETED**
until final exit+JUnit. No test scope was narrowed, no failures/skips hidden and no
Isaac/GPU test substituted. See `R/runtime/byte-exact-full-regression-05.sh`.

Formal status stays **INCOMPLETE**, strictG1/graphics/strong-isolation blockers plus
SSH access unresolved; full Isaac C/Q and admitted HDF5 are NOT EXECUTED. No freeze.
### Latest local closeout — fullsuite05 interrupted, no further blind repeat

Detached sequential fullsuite05 also ended without its supervisor exit file,
pytest summary or JUnit. Its supervisor401/timeout408/pytest409 were actually absent
on recheck; WSL boot ID remained `b92573b0-3ffa-4f59-a031-ab0ac86786d5` during the
latest observations. Do not equate this to a proven WSL restart or a test failure.
The OOM4339 record remains earlier evidence with unestablished victim identity.
Source/tests were not changed and no heavy validator ran in parallel. This means
foreground-session transport alone is not a proved sole cause. The host cause of
these losses is unresolved; no more unbounded full-suite repeats were started.

The nearby self-check CPU/timeout file was independently run, without skip:
`tests/test_cap_self_check.py` — **10 passed in2.21s**, exit0. It does not reproduce
process loss alone and does not pass the full suite. Logs/JUnit:
`R/logs/i04-host-loss-selfcheck-01.{log,xml}`. Earlier fullsuite02 remains
17failed/2714passed/8skipped, fixed-source99 and RTX101/105 remain independently
scoped passes, and fullsuite03/04/05 remain interrupted, not complete.

No local/remote simulator worker is claimed live. The GPU server's three SSH
attempts timed out; current remote readiness is unknown. Strict dependency,
NVIDIA graphics/ICD and strong expert sandbox gaps still require external changes.
Original Native full-validator03 and CAP remain incomplete. Preserve all original
and interrupted runs; do not downgrade the final acceptance or freeze Phase3.
### Resume 2026-12-11 — current acceptance boundary

The published I04 source includes terminal/rawPNG reproduction audit repair4290013
and explicit CPU offscreen-GL CI configuration80e11b1. Limited400-test software and
7-test real Native small-model passes do not close full-suite or fullIsaac acceptance.
Fresh full CI and independent oldNative full validator/readback are tracked separately
in `R/resume-20261211-02`. Do not add repeated test totals or silently replace old logs.
The main-integration PR59 is separate: its earlier CI/Native smoke does not qualify I04.

G1 remains unpassed: server access currently times out, pinned official metadata
conflicts have no published same-version resolution in the fresh query, and old
server graphics/namespace failures require fresh readiness after access returns.
G4 fullIsaac GPU/C1/C2/C6 remains NOT EXECUTED. G2/G3 have scoped software+Native
implementation evidence, not the required fullIsaac run. **I04 INCOMPLETE; no freeze
or merge.** See the new [Phase3 index](../README.md) for portable minimal commands,
mode/camera/export distinctions and the automaticVLA-crop/occlusion boundaries.

The80e11b1 fullCI now completed SUCCESS (2797passed/35skipped/161subtests).
The independent fixed Native smoke also passed20/20readback checks with complete
terminal/tail, but remains Phase2 infrastructure-only offline playback evidence.
Independent review found no new blocking RGB/terminal issue; existing optional-depth
integrity gaps are explicitly retained and not certified. G1/G4 remain unpassed.
No fullPhase3 success/freeze/merge is declared; later commits need their own CI.

Final55b3c79pushCI2797passed/35skipped/161subtests and PRmerge-previewCI2831passed/
36skipped/161subtests both SUCCESS; exact trees differ, no combined denominator.
Historical full HDF5 readback is now independently PASS for manual6263states/6262actions/
3134frames and CaPfixedDev4924states/4923actions/2464frames (notHoldout). Both source
validators passed; Devfullfilesrecheck passed7396files. Originalmanualfullfilesrecheck
retains its900scapgap; pure readback cannot upgrade it. Originalsourcepinsanddataunchanged.
Current55b3c79independentverifyofthe80e11b1fixedNativeSmoke is20/20PASS, notIsaac/online/fulltask.
Later documentation-onlycommit needs separateCI. G1/G4 remainUNPASSED/NOTEXECUTED;
PR60 Draft/no merge/no freeze. Full details/receipts in06 and external current-headvalidation08.

## Software-only continuation — runtime stages deferred by user

The current user explicitly asks for software modifications only while the
server is unavailable, and defers Isaac Lab runtime and all server-dependent
tests. No further SSH, GPU capture, experiments or training are performed in
this pass. This is a deferral, **not a change of the required final gates**:
G1/G4 and genuine C/Q capture remain NOT EXECUTED, Phase3 is INCOMPLETE and no
finaltag/freeze or Phase4 experiments are authorized by software results alone.

Online quality-sample readback is repaired and independently reviewed. The
separate-source complete exporter CPU regression passed175cases/117.20s,exit0,
0skips. Independent reviewer accepted finalsource and repeated8newcases, not a
new fullsuite. Missing terminal/tail/extrinsics/source integrity and dtype/schema
cases reject; legal subsets, segments, clocks and state/action-only exports pass.
Two reviewer P2 findings (time tolerance, extra links) were fixed without changing
quality/physics/task thresholds. Original before/after failures remain preserved.
See [software regression](06-regression-results.md) and
[daily status](../DAILY-STATUS.md). New fullCI is pending until actual completion;
oldceefb73 results are not promoted onto the newpatch. No merge or fullIsaac pass.


## Software synchronization follow-up — 2026-12-11

Independent G2/G3 review reproduced P1 `G2G3-SYNC-01`: the online gate and
training exporter accepted incompatible clocks in the same explicit group and
dropped group metadata. This is distinct from the earlier terminal/tail readback
repair; previous records and failures are retained unchanged.

The repair validates stable group IDs, authoritative spec membership and optional
capture echoes, full source clocks/stride (1e-9-second time tolerance), and excludes
all members of a broken group before pooling/segment/selection. Other valid groups
and State–Action independent admission remain usable. Training export preserves
per-stream groups and the exact selected camera-group map. Qualification precheck
binds quality groups to actual RenderSpec before startup; independent HDF5 readback
rejects missing/changed group metadata while retaining ungrouped legacy files.
No raw images/actions, physics, task criteria or thresholds were modified.

Actual new integration command (Windows Python3.12.10, CPU fixtures only):

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONPATH='src;tests'
python -B -m pytest -q -p no:cacheprovider tests/test_observation_quality.py tests/test_quality_hdf5.py tests/test_isaac_qualification_contract.py
```

**283 passed /135.43s, exit0, zero failures/errors/skips**. All six source hashes
were unchanged during execution. Worker106cases and parent11cases overlap this
result; no additive totals. Repair-before18failures and independent-readback
metadata-before5failures are preserved. Standing11rules/0violations, import
layers7kept/0broken, instruction audit errors[] and diff check pass.

Small raw logs, JUnit, execution receipts and initial independent review:
`evidence/phase3-iteration-04/sync-software-20261211/`.
External root: `E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality/sync-contract-software-20261211/`.
New independent final review and new-head CI are pending at this record; prior
19c2794 CI is not attributed to this patch. Final completion will be recorded as
a new result in PR60 and external checkpoint, not by rewriting historical logs.

G1/G4 and genuine Isaac C/Q matrix: **NOT EXECUTED — user-deferred**.
No SSH, server install, simulator datasets, GPU run or training after deferral.
Phase3 stays INCOMPLETE, no tag/freeze/merge; Phase4 not started.


Final independent sync-patch review: **ACCEPT**, P1 `G2G3-SYNC-01` closed, no new
reproducible P1/P2 in its bounded scope. Separate reviewer ran24targeted CPU cases
(0skips,9.58s,exit0) and6independent probes, with six source/test and two document
hashes unchanged. Cases overlap283integration, not an added denominator. Raw
review receipt/stdout/JUnit and probe results are retained in the same evidence
folder. New-head CI is still pending at commit time; PR remains Draft, no merge.

## Latest acceptance boundary — server25262 recovery,2026-12-11

This addendum supersedes only endpoint/deferral/pending-status statements. Earlier
executions, failures, pins and reviews remain unchanged. Tested clean source:
`47c0843`; endpoint `root@10.1.3.100:25262`; persistent project root
`/opt/data/private/datafarm-i04-resume-20261211`.

| Gate | Current status | Remaining requirement |
|---|---|---|
| G1 Environment Isolation | BLOCKED | Full Isaac raw-dependency check, strong sandbox and NVIDIA graphics readiness |
| G2 Camera Decoupling | NOT EXECUTED (complete acceptance) | Software passes; actual full Isaac C1/C2/C6 readback absent |
| G3 Observation Quality Gate | NOT EXECUTED (complete acceptance) | Software passes; genuine Isaac Q1–Q8 evidence absent |
| G4 Isaac Lab E2E | BLOCKED | No complete qualified GPU Episode/RGB/IDs/quality/HDF5/readback |
| G5 Regression & Documentation | PASS (scoped software/docs); final closure NOT EXECUTED | New server283/341 software suites and tested-source CI pass; runtime closure incomplete |

C1–C6 and Q1–Q8 remain NOT EXECUTED for full actual Isaac acceptance. Fixtures and
old Native samples cannot promote a matrix entry. Actual Native production fails
L3(exit2,no run.json), so verify NOT EXECUTED. GPU inventory, CPU OSMesa RGB,
official source pin and historical-resource hashes are useful but distinct.

Environment blockers/external fixes: [01](01-environment-isolation.md#new-instance25262--actual-recovery-audit-2026-12-11).
Separate regression/CI boundaries: [06](06-regression-results.md).
[Raw copies/hash index](../../../evidence/phase3-iteration-04/server-resume-25262-20261211/README.md).
Independent review01 covers only ssh001..039, not later341-test/Vulkan results or
remote payload rehash; supplemental review is a separate execution.

**I04 INCOMPLETE. PR60 stays Draft; no merge, final tag, Phase3 freeze, Phase4
branch, experiments or training.** No strong-isolation/raw-dependency waiver.
All data is simulation-synthetic, not real-ready.

Supplemental independent review02: ACCEPT for selected test03 JUnit/log/hash,
original PID completion, Vulkan child failure and latest gate matrix only. It
is not full I04/Isaac/RTX/Native approval and did not independently rehash remote
payloads. Original test03 process exit was not captured and remains UNKNOWN;
341 passing results are supported by complete JUnit/log, not a fabricated exit0.
WSL context and detailed old CI counts were outside its final verified scope;
parent-owned original context receipt and CI-log summaries are separately attached.
See the new evidence index; no old review/report was overwritten.


## Current PRoot selection and verified runtime — 2026-12-11

The latest direct human correction selects **PRoot instead of bwrap for the current
scene-expert execution**. Earlier NOT SELECTED/bwrap-only blockers are historical;
no longer require bwrap repair as the only route. No implicit fallback or Codex
sandbox change. Existing explicit `expert_runtime` routing is used; no Harness rewrite.

Server47c0843: private PRoot5.1.0/Python3.12.3/nonroot65534 runtime;
actual IPC04 **8/8 PASS,exit0** (module/class host-stub IPC plus qualified negative
and host-integrity checks); existing PRoot regression **31passed,0skipped,9.25s,exit0**.
Independent review01 ACCEPTS those finite claims, without independent runtime replay.
Original false-FAIL probes and actual early setup failures remain retained.

Runtime is **weak isolation**: security_boundary/readonly_enforced/network_isolated/
pid_isolated=false. Host retains simulator/Judge/store; no secret containment or
bwrap-equivalence claim. Snapshot mutation is detected, not prevented. Private
libtalloc and copied Python resolve loading/nonroot access, without modifying old
0700 directories or global Python/torch/CUDA/driver. Tests are not physical episodes.

Current remaining blockers: NVIDIA graphics/ICD/Vulkan failure and unwaived raw
Isaac Lab/Sim dependency conflicts. Full G1/G4 remain BLOCKED, real Isaac C/Q,
Episode/RGB/IDs/quality/HDF5/readback NOT EXECUTED. The existing qualification runner
already forwards explicit `expert_runtime`; independent readiness is still required.
Old `reproduction.py native` bwrap-only L3 failure is separate and remains FAIL;
verify NOT EXECUTED. No merge/tag/freeze/Phase4/training.

[Raw runtime evidence, hashes, independent review and minimal rerun](../../../evidence/phase3-iteration-04/proot-runtime-20261211/README.md).
Tested server HEAD47c0843, not documentation HEADb692490; src/tools/tests are identical.


### b692490 full CI now completed

Push48774050021 SUCCESS:2900passed/35skipped/161subtests/668.58s;
PR48774058667 SUCCESS:2934passed/36skipped/161subtests/665.91s.
Test/lint/instruction checks succeeded; different trees, no summed denominator,
skips not PASS. This supersedes pending statements for **b692490 only**; the new
documentation commit needs its own CI. Original full logs are in the runtime evidence
folder above. Node action deprecation is nonblocking; no unrelated workflow upgrade.


## Private graphics recovery and current CI — 2026-12-11

New actual server evidence supersedes the earlier limited graphics-absence claim:
exact580.95.05 files exist under persistent private storage. ExplicitGLXICD fails;
with the same full driver/library path, functional driver-selection change to EGL
ICD makes Vulkan enumerate RTX5090,exit0 (diagnostic verbosity/output also differ).
Saved private config repeat PASS. StandaloneNVIDIAEGL1.5/GL4.6pbuffer renders/reads
exact32×32RGBAred pixels,exit0; separate review decodes every pixel and hashes.
**This is not IsaacRTX, Vulkan-rendered pixels, raytracing or physical execution.**
Original loader/type failures and report-before-corrections retained. Scoped old
runtime metadata/interpreter checks mean currentIsaacclosure NOT QUALIFIED, not
comprehensivepackageabsence. Optionalsymbolmessages are not provedrootcause.

Tested server47c0843; local96ee524src/tools/tests identical. Both96ee524 fullCI
SUCCESS: push48784274678=2900passed/35skipped/161subtests/662.61s;
PR48784282266=2934passed/36skipped/161subtests/709.63s. Different trees, skips notPASS,
no added denominator. This documentation commit has separate pendingCI.

PRootremains selectedweakruntime, not bwrap-only. CurrentVulkan/EGLprivatepathPASS;
fullG1/G4stillBLOCKED by unwaivedstrictRawDependencyConflict and unqualifiedcurrent
Isaacruntime. C1–C6/Q1–Q8/Episode/RGB/IDs/quality/HDF5NOTEXECUTED. No globalpackages,
newGPUallocation/physicalcapture/API/training. No liveownedcanary, SSHclosed.
No merge/tag/freeze/Phase4. [New raw evidence/review/rerun](../../../evidence/phase3-iteration-04/graphics-egl-recovery-20261211/README.md).


## Explicit PRoot Native CLI repair — 2026-12-11

The current user-selected runtime is PRoot, not bwrap. Previously
`reproduction.py native` still hard-coded bwrap in L2/L3 preflight, deployment and
independent readback, despite the scene expert already supporting explicit PRoot.
This software repair adds `--expert-runtime <JSON>` to preflight/native. No flag
retains the historical bwrap path. Invalid or unavailable selection never falls
back. New runs pin runtime config, executable/Python/source hashes and a scoped
stdlib/libpython manifest; mismatched resume rejects before L3 execution. The
independent audit checks exact command/interpreter, weak Broker metadata, Episode
runtime, dependency manifest and the execution Git source. L4 additionally checks
that its proof belongs to the same runtime/resource closure.

Directory symlinks and special runtime files are rejected; file symlink aliases
and targets are recorded. **All executable bytecode is hashed**, including caches:
`-B` prevents writing but does not prevent loading existing `.pyc`. An external
cache change invalidates identity; provision a dedicated immutable guest stdlib.
This scoped manifest is not an immutable transitive OS-library closure or strong
isolation. Dependency hashes are checked at L3 and recording boundaries, not every
physics/control step; transient restored mutations are not universally detected.

Robot/Task/Scene/controller/limits/frozen Judge/asset data remain unchanged. PRoot
is explicitly weak (`security_boundary=false`), not hidden-Judge secrecy. This
repair does not waive strict Isaac dependencies or substitute Native smoke for
Isaac C/Q/full Episode/RGB/quality/HDF5 qualification. Old failed attempts remain
unchanged. The [portable Native commands](../README.md#explicit-proot-selection)
show the explicit selection for both preflight and native. Runtime test results,
server reproduction and final CI are reported separately once executed; earlier
CI is not evidence for this new source.


### PRoot CLI software regression completed

Local WSL targeted regression (reproduction runner/environment/backend contract,
scene execution and PRoot): **359 passed / 3 skipped / 111.63s / exit0**. The skips
remain unexecuted host-specific tests; this is not359physical Episodes. Earlier
failed assertions/setup and incremental test attempts are retained externally.
Standing rules11/0, instruction auditerrors[], import contracts7kept/0broken and
diff checkPASS. No Robot limits/task/controller/assets were modified.
Evidence: `E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality/native-proot-cli-software-20261211/`.
Server resource closure recheck:340files/73090835bytesPASS at existing manifest
bb10870458c382cc23c71b87dc9aa1144af9b9feca7c3b39ef86af130c7be64b (ssh115).
Server source still47c0843; actual new Native run and new-source CI pending.
Isaac strict dependency conflicts remain unwaived; Phase3G1/G4 notPASS.


### Actual server Native01 failure and portable dependency fix

At source6e3faca the selected PRoot L3 preflight actually PASSed, including native
EGL, restored340-file closure and real workerIPC. Original Native CLI then exited2:
Broker sim_exit1, weakPRoot, noEpisode. `SchemaError` rejected absolute filesystem
paths in `setup.execution_runtime.dependencies.libpython` at Episode serialization.
This is a software regression, not LLM/grasp/physics failure. The full manifest
belongs to deployment/run evidence, not portable IR. The repair now records only
schema/digest/counts in Episode, while verifying them against the full manifest.
Local WSL follow-up:360passed/3skipped/109.93s/exit0. Native01 is retained; a fresh
Native02 is required. Source6e3faca pushCI48806789713 SUCCESS:2949passed/35skipped/
161subtests/469.43s; this is not CI for the portable follow-up. PR60 has a genuine
main conflict (main stilla2c7b1c, includes earlier explicitPROOT_COMPAT work); no
merge or Phase3freeze. Reconcile rather than discard either branch's behavior.


## PRoot selection reconciliation with main — 2026-12-11

Actual Native03 at939af04 passed original CLI and separate verify20/20 after the
portable dependency repair and private ffmpeg loader recovery. It is historical
short fixed-scene TCP-displacement smoke,26states/25actions, offline state playback;
NOT full47mmgrasp/action replay/online RGB/Isaac/holdout. Native01/02 failures remain.
Full939af04CI48809960151 SUCCESS:2950passed/35skipped/161subtests/678.41s.

Remote main a2c7b1c already contains PROOT_COMPAT. Current merge reconciles its
original JSON path binding, actual nonroot/rootfs/mapping/exit/IPC/timeout canaries
and retained failed-preflight behavior with I04 full stdlib/bytecode/libpython,
portable Episode identities, exact argv, source pins and terminal/tail HDF5 audits.
Historical dictionary API remains explicit and does not silently default to bwrap;
older runs never receive a newer execution-profile claim. PRoot is weak isolation.

Current merge regression/independent review/CI remain pending. No main merge,
Phase3freeze/tag or Phase4. G1/G4 remain incomplete because strict raw Isaac
package constraints are unresolved and full Isaac GPU/RTX capture has not run.
Private NVIDIA EGL recovery does not imply Isaac RTX qualification.


### Main integration review and targeted regression completed

Corrected merge contents passed454tests/3skipped/179.76s/exit0, including both
main PROOT_COMPAT and I04 terminal/dependency/source regression contracts.
Independent review PASS for exact recorded file hashes; authentic old preflight
layout and identity-tamper controls checked without adding nonexistent metadata.
No full server verification implied by the isolated review. Standing rules11/0,
imports7/0, diffcheckPASS. WSL instruction audit failed on the Windows worktree
Git pointer; rerun using native Windows Git passed1096files/54prompts/8roles/errors[].
The aggregate static shell exit0 did not certify the earlier audit; its failure is retained.

[Raw software result](../../../evidence/phase3-iteration-04/native-proot-reproduction-20261211/merge-regression.json)
and independent review are separately source-bound. Full merged-source CI and
fresh server native→verify are still pending; the earlier939af04Native03/CI are
not reused as new-source acceptance. Phase3 remains incomplete, no freeze/tag/Phase4.
