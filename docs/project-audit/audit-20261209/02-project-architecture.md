# 02 — 项目架构与模块现状

> Historical Phase1 snapshot, not a current status certificate. This public derivative redacts deployment locators only; original bytes remain private. See [integration status and provenance](current-integration-status.md) and [public copy hashes](public-provenance.json).

## 1. 范围、版本与证据口径

- 审计日期：2026-12-09（Asia/Shanghai）。
- 只读源码根：`${WORKSPACE_ROOT}\datafarm-native-integration`。
- 当前 HEAD：`d8564f7c025480bd22abe5abe8cf3a3eead91752`。
- 本地缓存的 `origin/main`：`f15ef507bf2a23aaaee2fa51dbe546b0a283ff86`。本 sidecar 没有 fetch，不能把该引用称为实时远程 HEAD。
- 本文的源码行号均对应上述 HEAD；native 集成能力属于本开发分支，不能仅因当前 checkout 有文件就声称已经进入 main。
- 进入 sidecar 时 `git status --short` 仅有 `?? docs/project-audit/`，tracked diff 为空。其他审计文件由协调者管理，本文不修改它们。
- **源码事实**表示阅读到实现或校验；**历史记录**表示已存在文档所报告的运行；**建议**表示未实现设计；**UNKNOWN**表示本次无法核实。没有运行测试、仿真、模型、安装或远程连接；没有读取凭据、私有 Judge 产物或隐藏种子。

项目是 YAML 请求驱动的**仿真合成、带动作标签的数据流水线**，不是 upstream 的 real-to-sim-to-real 产品。`README.md:3–12` 和 `AGENTS.md:26–38` 的 Fork scope 明确这一边界。上游 retained modules 的存在，不意味着 H3、Seedance 或 pi0.5 training 已成为本 fork 的已验收主线。

## 2. 总体关系：多入口、分层、产物绑定

```mermaid
flowchart TD
    U[用户 YAML 请求] --> R[Request schema / 请求原文绑定]
    R --> SA[Scene Agent 编写 layout 或给定 layout]
    SA --> P[Host prepare 资产与机器人绑定]
    P --> PL[Host plan / conformance]
    PL --> CK[同后端 check: settle / penetration / probes]
    CK --> SG[通过检查的 SceneGraph + runtime_profile]
    SG --> TP[Task Planner / Task IR + capabilities]
    TP --> JA[Judge Author]
    JA --> JR[独立 fresh Reviewer + Host 正反例检查]
    JR --> F[外部锚定 Frozen Judge / TaskContract]
    TP --> PUB[仅公开任务和执行接口]
    PUB --> E[Expert Author 或 CaP 搜索]
    E --> B[xh Broker: snapshot / seeds / budgets / job]
    SG --> H[可信 Scene Host / Isaac 或 native MuJoCo]
    B --> H
    H --> G[bwrap Guest Expert: 有限 IPC]
    G --> H
    H --> EP[完整 Episode IR: actions + state_trace]
    F --> J[Host Judge 评估]
    EP --> J
    EP --> RP[同源 recorded-state playback / RenderSpec]
    RP --> RM[RenderManifest / RGB / intrinsics / extrinsics]
    EP --> EX[HDF5 Export]
    RM --> EX
    J --> GA[独立 Gate / admission]
    EX --> GA
    L[Run Ledger / Call Ledger / ArtifactStore] -.记录、hash与恢复.-> B
    L -.记录、hash与恢复.-> EP
    O[Orchestration driver / supervisor] -.调度而非物理认证.-> SA
    O -.调度而非物理认证.-> E
```

图中是**组合关系**，并非一个已经全自动封装的单一命令。特别是 Task Planner 的语义审查、Scene 物理检查、Judge 冻结、Expert/CaP 开发、Render admission 仍有各自 workflow 和产物。

### 2.1 包依赖方向

`pyproject.toml:45–76` 声明 import-linter 层次：

`entry > orchestration > adapters > business(training/expert/evolution/simulation/ledger/cap/scene/judge) > render > task > request > ir > grounding > instructions/config/batch_protocol > kernel`。

- `entry` 是依赖装配点，不是所有流程唯一入口。
- `kernel` 管理通用 artifact、schema、store、哈希；不得反向依赖业务。
- business 中并列模块不意味着它们共享一个模型会话或一个安全域。
- `pyproject.toml:67–75` 明列 expert 对 session、call_log、sandbox adapters 的已知跨层依赖债；尚不能声称所有业务能力已经端口化。
- 本次读取的是声明及实际调用处，**未重新执行 import-linter**。

## 3. 模块盘点与实际入口

| 模块 | 实际职责、输入和输出 | 当前实现与限制 | 精确证据 |
|---|---|---|---|
| Entry | 装配 provider、sim host、broker、导出与检查；把 CLI 参数绑定到显式工作目录 | `datafarm` 顶层只注册 `validate`、`doctor`；其他工作流是 `tools/*.py` 或 `python -m datafarm.entry.*`，不能假设存在 `datafarm run` | `pyproject.toml:33–34`；`src/datafarm/entry/cli.py:40–55` |
| Request | YAML → Pydantic 请求文档；对象、任务、数量、dev/holdout、相机、渲染与 dataset 配置 | dev/holdout 闭区间不得重叠；schema 当前 `render.engine` 只允许 `isaac_rtx`，并非一个统一多后端 Request API | `src/datafarm/request/schema.py:87–124,181–205`；`src/datafarm/adapters/inputs/request_yaml.py`；`tools/request_draft.py` |
| Orchestration | 持久工作区、角色上下文、driver/session 调度、review 请求、等待外部 job、恢复 | `state.json` 与实际产物是权威，stdout/进程退出不是通过；保留 legacy real-episode prepare 路线，不等于 YAML 场景编译器 | `src/datafarm/orchestration/driver.py:35–79,175–214`；`src/datafarm/orchestration/runtime.py:120–178,248–351`；`tools/pipeline_agent.py` |
| Agent Runtime | `SessionSpec`、backend 命令/事件解析、SessionRunner、structured call、native driver | 有三类执行机制而不是一个 common runtime；Codex/Claude/fake 选择与 structured Codex 是不同能力 | `src/datafarm/adapters/agent_harness/session.py:124–159,173–264`；`backends.py:14–32`；`codex/structured.py:82–135`；`codex/native.py:20–92` |
| Context | 从角色 catalog 加载项目 instruction、stage skills、通用规则并记录文件与 messages hash | 不自动加载其他任务产物；context 编译只管文本，不等于 OS 工具权限隔离 | `src/datafarm/instructions.py:25–59`；`configs/agent-instructions.json` |
| Scene | layout、资产 roles、支撑、pose、机器人底座、reachability、场景符合性 | Scene Agent 只提案；Host 从留存 layout 字节重新 prepare/plan/check；kinematic-only 是明确降级，不能当物理通过 | `src/datafarm/scene/authoring.py:1–10,431–487`；`tools/scene_assemble.py:136–167` |
| Assets / SimReady | 搜索候选、probe 关节、下载并建立可绑定 AssetRecord | auto 搜索有回退梯度；cache/index/mirror 命中不能自动算全新 online 获取；机器人包是部署资源 | `tools/simready.py:39–56,65–85`；`src/datafarm/adapters/assets/simready.py:1–28,170–189,200–285`；`tools/scene_assemble.py:40–130` |
| Grounding | 有单位、来源和不确定性标记的物理量与 grounding artifact 校验 | 当前 fork 不要求真实校准 episode；保留 upstream grounding ledger，不应照旧 real-episode skill 声称真实标定 | `src/datafarm/entry/cli.py:22–32`；`src/datafarm/grounding/quantities.py`；`AGENTS.md:26–38` 的 Fork scope |
| Task Planner | YAML/Request ref + 检查场景组 + capabilities → proposal、Task IR/table/public task | 显式 Host 模型授权；复用已完成 pin 一致的调用，pending/failed 不盲重发；result 仍写 `semantic_review=unverified` | `src/datafarm/entry/task_plan.py:41–108`；`src/datafarm/adapters/agent_harness/task_plan.py:12–39` |
| Robot / Control | URDF 运动链、TCP/夹爪/mimic/limits 绑定，测量状态，受限 TCP/夹爪移动 | `tcp_pose` 可读不等于有 move_tcp；TCP 控制明确不是 collision-checked planner；position/pose 是不同 tracking 模式 | `src/datafarm/simulation/robot_binding.py:51–147,165–274`；`src/datafarm/simulation/tcp_control.py:152–190,334–548` |
| Simulation: Isaac | SceneGraph/package → Isaac Lab scene、Newton/MJWarp、control host、全场景测量 | backend 私有 contacts adapter；force/normal 不可用，coverage 可 truncated/unknown；场景检查和真正抓取成功分开 | `tools/scene_assemble.py:168–257`；`src/datafarm/adapters/sim/isaac_scene.py:114–151,254–352`；`scene_measurements.py:32–87` |
| Simulation: native | migration/package → MuJoCo model / NativeScene；按每个 seed 检查通过的 graph 建 host | pinned MuJoCo 3.12.0 路线；control 1/120 s、8 physics substeps；改 solver/profile 必须重查，不能复用 Isaac graph | `src/datafarm/adapters/sim/mujoco_runtime.py:15–16,27–78,108–155`；`src/datafarm/entry/native_scene_rollout.py:54–95,105–157`；`entry/mujoco_scene_check.py:154` |
| Expert | Author 编写源码；Broker 接收开发 rollout、snapshot、submit；host 执行隔离 Expert | author session 可同角色 resume；仅开发 seed 可请求，hidden holdout score 不回作者；执行错误不能被改写为普通任务失败 | `src/datafarm/expert/round.py:636–729`；`toolbox.py:243–258,326–366`；`rollout.py:126–170,469–511` |
| CaP | 公开 task API + execution facts → actor repair、一次冻结 self-check、distiller skill、fresh verifier | self-check 是开发排序依据，**不是独立 Judge**；当前 versioned public task 强制 privileged_state，无图像输入；通过 xh 而非自行开 sim | `src/datafarm/cap/search.py:1–9,60–97,187–206,249–274`；`cap/codex_provider.py:99–134`；`cap/xh.py:112–157` |
| Judge | Task/Scene/observation spec → author candidate → fresh reviewer → host case tests → immutable freeze → Episode verdict | 完整 source binding、阈值/requirements coverage、capability 校验；结构通过不保证所有极端物理语义都正确；fixture 不得冒充 production | `src/datafarm/judge/protocol.py:79–103,126–167`；`compiler.py:222–328,444–479`；`execution.py:89–145` |
| Render | Episode recorded state + SceneGraph + RenderSpec → 同源多视角视频、frame_map、calibration、playback errors | native 当前支持物理/世界固定虚拟相机，拒绝材质/灯光覆写、distortion；投影不是遮挡判断；RTX 与 native 需分别验收 | `tools/render_episode.py:96–142`；`tools/render_native_mujoco.py:193–289`；`src/datafarm/adapters/render/isaac/playback.py:151–241` |
| HDF5 | sealed Episode actions/states + 可选 RenderManifest/verdict → 新 HDF5 与 manifest | state/action 可单独导出；images 需 complete trace、verified state playback；native 多相机可各自 FPS，Isaac 仍固定 head/left_wrist 同步 | `src/datafarm/entry/episode_export.py:1–33`；`src/datafarm/adapters/export/hdf5_episode.py:36–89,115`；`hdf5_frames.py:21–119` |
| Gate / Admission | Host 重新核验 frozen Judge、Episode、Manifest、HDF5 后生成 GateReceipt | 单靠 meta 中 verdict 或 checksum 不是成功；episode_gate 检查不等于全面图像可见性、像素语义或 action replay 验收 | `src/datafarm/entry/episode_gate.py:100–174` |
| Ledger / Store | run 指纹、worker、阶段矩阵、event、heartbeat、finalize；content-addressed artifacts | run ledger、call ledger、ArtifactStore 是三种不同账本；PID/host identity 与产物进度需合看，不靠一个 status 字符串 | `src/datafarm/ledger/ledger.py:69–95,237–336,405–511,559–659`；`src/datafarm/kernel/store.py:21–151`；`agent_harness/call_log.py:1–6,37–88` |
| Evolution | 反馈/event/候选修改 → scoped policy → assess/版本 activation | 不是任意自动自修复；与 CaP task skill admission 分开；本次只读审计不启动 evolution | `src/datafarm/evolution/controller.py:32–81,151`；`src/datafarm/cap/search.py:249–274` |
| Training retained | source-bound admission、dataset/action-mode、PI0.5/OpenPI launcher 等上游接口 | fork README 明确不提供 pi0.5 training quickstart；旧训练转换器存在不代表 native HDF5 可直接训练/真机部署 | `README.md:9–12`；`src/datafarm/training/admission.py:1–18`；`training/dataset.py:65–130,340,495–534`；`AGENTS.md:36–38` 的 upstream-only 列表 |

## 4. 执行权、观察权与判定权

### 4.1 可信 Host 与非可信生成代码

`scene_job.execute_job` 获取 factory 资源，验证 source snapshot / TaskContract / freeze，再调用 `run_expert`。native 分支强制 live external freeze，运行前后包括 error Episode 返回后都重验 authority（`src/datafarm/entry/scene_job.py:50–65,87–120`）。

可信 Host 在 guest 之外持有 simulator、store 和 Judge；guest 只获受限源码/worker 和 IPC 方法。`scene_execution.py:42–76` 使用 bwrap allowlist、无网络、最小 env；`124–142` 限定 observe、capabilities、move_tcp、move_gripper、project_target 等，并限制消息、调用和时间。`expert/adapter.py:546–600` 与 `expert/rollout.py:234–260` 仅为精确 pinned scene_job 放行，不是给任意命令加 `trusted_scene` 就绕过隔离。

### 4.2 角色上下文不等于文件权限

- Scene author：`author_request_view` 去掉 `seeds.holdout`（`scene/authoring.py:91–97`），实际 OS 约束由 AuthoringSandbox 提供。
- Expert author：通过 xh 申请开发 seed；broker 拒绝非开发 seed，且提交回复不暴露 holdout 分数（`expert/toolbox.py:243–258,365–366`）。
- CaP：`public_request` 白名单与递归禁止私有字段；fresh verifier 不接受 proposer history（`cap/codex_provider.py:99–134`）。即使底层 legacy adapter 产生开发 verdict，xh 也剥离 Judge 指导信息（`cap/xh.py:125–142`）。
- Judge reviewer：只取原始 input、当前 candidate、Host tests，检验单一且不相交的 author/reviewer sessions（`judge/compiler.py:460–469`）。
- `codex/structured.py:121–135` 说明 fresh CLI + read-only **不是同 UID 的读取隔离**；prompt “不要读”不是安全证明。
- Scene sandbox 仍默认 `bwrap` 然后 `proot` fallback（`entry/scene_author_sandbox.py:42–55,59–82`），与 native production guest 的强隔离禁止降级不同；这属于现状限制而非已经统一的权限策略。

## 5. Episode、观察与三种“回放”

1. **记录**：Host 在控制周期记录 executed action 与 measured state，`N actions → N+1 states`。native recorder 返回 `task_success=None`、`judgement=unverified`、`action_replay=unverified`，不能由 producer 自签成功（`entry/native_scene_rollout.py:178–200`）。
2. **状态回放渲染**：恢复 source root/joints/links/TCP/time，不能推进物理重算新轨迹。native 编码前复核全部 source states，不仅抽帧点（`tools/render_native_mujoco.py:247–289`）；这能检查相机几何和运动来源，不证明原始动作再次执行也产生相同轨迹。
3. **动作重执行回放**：`expert/replay.py:98–154` 独立重放动作并逐状态比较，仍注明 contact、hidden solver state 与 bitwise replay 未验证。不能拿 RenderManifest 的 `state_playback=verified` 代替它。

当前 snapshots 带 world pose、单位、typed joints、TCP、夹爪和 contact availability/coverage。但 contact 是 **cycle_end_snapshot**，不是完整求解器子步接触历史（`adapters/sim/scene_measurements.py:61–87`；`mujoco_runtime.py:230–240`）。因此 Judge 缺观测可能是上游未记录该能力，不能仅归为 prompt 生成失败。

图像的 `time_s` 来自对应 source state；`action_interval_steps` 是相邻 frame 覆盖的原控制步骤区间（`adapters/export/hdf5_frames.py:98–119`）。它不是“每帧只对应一个动作”，终帧也没有新增的未来动作。native 各视角 FPS 可不同，必须按每流网格核验；Isaac 双相机约束仍保留（同文件 `41–54,61–94`）。

## 6. 当前能力的证据级别

- **已实现源码**：native seed-bound factory、trusted broker 路由、受限 Expert、source-bound Judge 评估、通用同源多视角回放、HDF5 per-stream 对齐。
- **已有历史接口 smoke**：`docs/reference/native-mujoco-production.md:46–69,74–89` 报告同后端场景检查、模型冻结 Judge、实际 broker→bwrap→Episode→Judge→EGL→HDF5；执行源码 `8649c679ebb51d286ba23c59a8e59ae6d46e5c62`。本文仅读取报告，没有重新运行或对私有模型 receipts 作全面认证。
- **历史 smoke 不代表原盘子任务**：该报告 `57–63` 明示 Expert 是 host-authored TCP-displacement diagnostic，不是 CaP 盘子入抽屉策略，不是 holdout benchmark；腕部 housing 遮挡仍未接受。
- **不能全绿**：同报告 `67–69` 保留 unrelated full-suite failures。代码回归通过、模型 JSON 合法、对齐通过、任务成功、图像可见性、端到端通过是不同维度。
- **UNKNOWN**：最新远程分支/MR 状态、现 GPU/RTX 环境和新服务器、原 run-1206 产物存活、机器人资产许可、完整模型独立性执行证明；本 sidecar 不读取或探测它们，以其他审计台账的证据为准。

## 7. 架构限制与建议（仅记录，不修复）

| 限制 | 现状证据 | 建议与边界 |
|---|---|---|
| YAML 主线与 legacy instruction 冲突 | `README.md:3–12,48–60` vs `prompts/instructions/agent-start.md:3–28,69–73`、`.agents/skills/pipeline-orchestrate/SKILL.md` 的 real episode / photographic 主线 | 后续单独授权协调 instruction catalog；当前审计不修、不按上游误启动真实视频流程 |
| native 文档滞后 | `README.md:5–7,163` 仍 trusted probes/no native replay，当前分支 renderer 与 `docs/reference/native-mujoco-production.md:22–29` 已更丰富 | 区分 main 与 feature，并在未来合并后更新声明；不得用源码存在夸大质量验收 |
| 请求 schema 与 render IR 的后端表达不一致 | `request/schema.py:94–98` 只 `isaac_rtx`，`render_episode.py:107–118` 支持 native dispatch | 将部署选择与请求意图拆开并显式能力协商；现在不要擅改 v1/schema |
| 观察与控制能力描述尚不完全后端中立 | `task/capabilities.py:151–159` 文本称 Newton tracking；native 实际 `mujoco_runtime.py:242–274` | 统一语义和 provenance，保留各 backend 实测/限制，不宣称自动交换后端 |
| 安全域分散、默认 policy 不一致 | Scene fallback、structured same-UID 限制与 native strong bwrap 如第4节 | 优先角色 scoped permission adapter，不能通过公共 runtime 放宽原有边界 |
| 接触、子步、遮挡与真实性不足 | 第5节 snapshots；native production 文档 `29,39–40,62–63` | 缺失能力显式 unavailable；几何投影不是 visibility certificate，完整子步数据需将来记录器升级 |
| common runtime 尚未形成 | SessionRunner / structured call / native driver 三套 | 详见同目录 `unified-agent-harness-architecture-proposal.md`；只设计，不引入 HexaShell |
| E2E coordinator 不等于能力完整 | `entry/e2e.py:1–11` 的 stage identity/source pin 边界 | 恢复/调度与科学验收分开，模块正确性作为能力测评，不以统一 status 掩盖失败 |

## 8. 本 sidecar 的停止边界

本文只新增架构审计与证据，未实现 API、Runtime 或 sandbox 重构；没有改源码/配置/测试、切分支、提交、推送或删除文件。正式复现与实验质量结论应分别引用 `03-experiment-ledger.md`、`04-environment-inventory.md`、`06-known-issues.md`、`08-reproduction-readiness.md`（由协调者完成），本文不替代这些台账。


## 协调者后续只读核验补充

本sidecar未查询远程与硬件的范围限制保持不变；协调者随后通过GitHub只读API核实远程main=`f15ef507bf2a23aaaee2fa51dbe546b0a283ff86`，#56已MERGED，#57为OPEN/draft/head=`d8564f7…`且CI失败（1failed/1570passed/47skipped/161subtests），当前不建议合并。见`git-evidence.json`、`pr57-status.json`、`pr57-ci-failure.log`。当前环境metadata由04补核；模型session receipts与已有HDF5/相机refs由`artifact-readback.json`、`camera-binding-readback.json`、`source-pin-readback.json`补核。distinctsessions不等于同UID读取隔离；对齐不等于visibility。此补充不是新实验或源码修改。
