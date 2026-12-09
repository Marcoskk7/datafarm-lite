# Unified Agent Harness — 统一架构轻量提案（仅设计）

> Historical Phase1 snapshot, not a current status certificate. This public derivative redacts deployment locators only; original bytes remain private. See [integration status and provenance](current-integration-status.md) and [public copy hashes](public-provenance.json).

## 0. 结论与范围

**建议统一执行底座、证据与权限表达，不统一不同角色的判断权，也不把 workflow 合并成一个能读取所有东西的 Agent。**

本文件只做现状审计和设计，不实现 Common Runtime / Capability API / Sandbox 重构，不引入 HexaShell，不创建分支、不修改源码/配置/测试、不安装、不运行模型或实验、不提交或推送。后续实施需要新的明确授权。

审计根：`${WORKSPACE_ROOT}\datafarm-native-integration`；HEAD：`d8564f7c025480bd22abe5abe8cf3a3eead91752`；本地缓存 `origin/main`：`f15ef507bf2a23aaaee2fa51dbe546b0a283ff86`。本 sidecar 未 fetch，未验证实时 PR 状态。下面的 `file:line` 是当前 HEAD 的源码证据，不是新实验结论。

标记：**[现有]** 可在源码找到；**[建议]** 尚未实现；**[UNKNOWN]** 证据不足。本分支新增 native 能力与 main 已有能力必须区分。现有 native 接口 smoke 的历史报告在 `docs/reference/native-mujoco-production.md:46–89`，本文没有重跑，也没有读取私有 Judge/holdout/凭据。

数据边界不变：输出是**仿真合成数据，不是 real-ready**（`README.md:3–12`）。统一运行时的第一验收维度是框架数据流、调用和隔离是否可追溯；模块本身的策略成功率、Judge 判断能力和渲染质量是需单独测评的能力维度。模块失败只要被正确记录也可构成框架链路有效证据，但不能因此报告任务或数据 admission 通过。

## 1. 当前 Agent / Harness Inventory

### 1.1 角色清单

| 角色 / controller | Inputs → Outputs | Session / context 生命周期 | Backend / tools | 依赖与权力边界 | 源码证据 |
|---|---|---|---|---|---|
| Orchestrator | 用户目标、工作区 state、显式资源与阶段产物 → adapter/brief/配置、next_action、review requests、delivery | `drive` 持久 session；native author 与 reviewer 有不同 state；通用 driver 要 identity protocol；stage context 由 catalog 编译 | tool-capable driver argv 或 native Codex，工具能力由部署提供，不由一次聊天回复保证 | 调度各阶段；state/status 非成功证书；同 UID 不构成安全域 | `orchestration/driver.py:114–138,175–214`；`orchestration/runtime.py:120–178,248–351`；`adapters/agent_harness/codex/native.py:20–92` |
| Task Verifier / render admission review | 指定 subjects、原始证据、项目规则 → 独立 report/evidence | reviewer 专属 session key，要求 fresh 身份；不继承 author conversation | 独立 driver/native Codex；只读 subjects，仅写 review 目录 | 不执行 producer，不修改 state/subjects/criteria；运行退出非 pass | `orchestration/driver.py:175–192`；`task/review_identity.py:23–94,100–137` |
| Scene Agent | 经删去 holdout 的请求、layout schema、资产索引/上一轮 Host diagnostics → `scene-layout.json` | 每一轮新的 session，前轮信息由显式 prompt/workspace 传入，不 resume | AgentBackend：Codex、metered Codex、Claude、fake；Scene Author sandbox；可用 SimReady CLI | 仅提案；Host prepare/plan/check 决定接受；现有 default PRoot fallback 是限制 | `entry/scene_author_cli.py:103–164`；`scene/authoring.py:91–97,380–487`；`entry/scene_author_sandbox.py:42–55` |
| Task Planner | Request ref、已检查 SceneGraph/capability group → proposal、Task IR table、public task refs | 一次 source-bound structured operation；completed 校验后复用，pending/failed 不自动重发 | 注入 `structured_call`；不获 shell/sim/网络/其他 session/Judge tools | 有明确 Host 模型授权；不能改请求要求/数量/阈值；`semantic_review=unverified` | `entry/task_plan.py:41–108`；`adapters/agent_harness/task_plan.py:12–39` |
| Judge Author | public requirements、checked scene、observations、development cases → `source/conditions/thresholds/capabilities/missing_inputs` | 一次 fresh structured call；每候选保存 request、execution、source | JudgeCodexProvider → 注入 structured Codex；模型不得使用文件/其他 session/expert/hidden eval tools | 构造判据，不自行 freeze；阈值和覆盖由 Host 校验 | `judge/provider.py:164–206`；`judge/protocol.py:79–103,126–167`；`judge/compiler.py:444–459` |
| Judge Reviewer | 原始输入、**当前** candidate、Host tests → verdict、condition_checks、independent_cases、issues | fresh，不看 author session、说明或修订历史；author/reviewer 单一不相交 session 校验 | 同一 provider 技术可复用，但 role/context/operation 独立 | Host 重跑独立 cases 后才能冻结，角色字符串不是执行隔离证明 | `judge/compiler.py:460–479`；`adapters/agent_harness/codex/structured.py:121–135` |
| Expert Author | brief、公开开发 API、dev feedback、预算 → expert source、submit、flags | round 内可 same-role resume；首次 brief、续轮状态 prompt；源码/指令 hash 记录 | SessionRunner + AgentBackend，外层 sandbox；`xh rollout/status/wait/submit` 等 broker client | 不能直接启动受保护 sim/Judge；非 dev seeds 被拒绝；holdout score 不回 author | `expert/round.py:636–729`；`expert/toolbox.py:243–258,326–366`；`expert/agent_tool.py:65–120` |
| Guest Expert（非模型 agent） | pinned 源码 + Host `SceneActions` 的 measured observations → 有界移动/夹爪/投影 IPC | 每 attempt 新进程；不继承作者 CLI session；wall/calls/messages/source 都受限 | AST audit + bwrap，`python -I -S -B` worker；显式 PRoot是 weak路径 | 只允许 observe/capabilities/move/project/budget report；没有 reset/step/wait/Judge/holdout | `adapters/agent_harness/scene_execution.py:31–76,124–142`；`entry/scene_job.py:164–182` |
| CaP Actor | public task、program_contract、skills、execution facts、self_check状态 → code/hypothesis/falsifier/check 或 inspect | 每个 decision 是 fresh structured call；history 由 SearchRunner 显式传入；首次 self-check freeze，后续不得改 | CodexProvider → structured call；engine 经 xh 申请 **开发**执行；模型无 shell/MCP/sim/Judge | privileged_state 是物理状态不是 privileged evaluation；不能读 Judge/hidden result；不接受图像输入 | `cap/codex_provider.py:17–74,99–134,182–187`；`cap/search.py:116–206`；`cap/xh.py:112–143` |
| CaP Distiller / Verifier | Distiller：失败/胜出开发证据 → skill；Verifier：task+skill → fresh program+应用声明 | Distiller与Verifier各自 fresh；Verifier history为空、不看 winning source；Host执行skill verification | 共用 structured技术；Verifier仍通过开发 xh；self-check由Host运行 | skill admission基于开发self-check，不是Frozen Judge生产任务成功 | `cap/search.py:249–274`；`cap/codex_provider.py:128–134,138–159` |
| Host Judge 执行器（非模型 agent） | sealed Episode+externally anchored frozen TaskContract/Scene → `judge-result/1` | 每次 bounded subprocess；冻结 dependency先验证 | AST闭集 Python、无I/O worker；metadata由Host供给 | 独立于生成/开发；error/timeout/aborted不能改成成功；不作为CaP搜索反馈 | `judge/compiler.py:291–342`；`judge/execution.py:29–68,89–145`；`judge/contract_binding.py:179–199` |

本表路径以 `src/datafarm/` 为前缀；`entry/`、`cap/` 等不是仓库根目录同名目录。

### 1.2 共享基础设施不是共享工作流

**[现有]** 共享底座：

- instruction compiler：`src/datafarm/instructions.py:25–59`，角色/catalog/file hash/messages hash；task products不会自动加载。
- SessionRunner：`src/datafarm/adapters/agent_harness/session.py:124–159,173–264`，spec、parser、tick、wall cap、process-group终止。
- backend registry：`src/datafarm/adapters/agent_harness/backends.py:14–32`，Claude / Codex / metered Codex / fake。structured provider目前不是这个 registry 的泛化替代品。
- model Call Ledger：`src/datafarm/adapters/agent_harness/call_log.py:1–6,37–88`，controller追加记录，不保存prompt/response正文，保存digest与provider元数据；各controller绑定使用情况不能仅凭模块存在推断全覆盖。
- Run Ledger：`src/datafarm/ledger/ledger.py:237–336,405–511,559–659`，stage matrix、workers、events、persistence/finalize。
- ArtifactStore / IR refs：`src/datafarm/kernel/store.py:21–151`，不可变内容与hash绑定。
- sandbox spec / registry / bwrap：`src/datafarm/adapters/sandbox/model.py:48–74`、`registry.py:47–76`、`bwrap.py:19–64`。
- source-bound structured call：`src/datafarm/adapters/agent_harness/codex/structured.py:82–135,228–248`，请求/schema/prompt/代码/token/transport fingerprint身份绑定，完成缓存复用，不盲重发pending/failed。

**[现有限制]** Orchestrator native driver、Expert/Scene SessionRunner、Judge/Planner/CaP structured调用是三套生命周期。Scene每轮fresh，Expert round可resume，Judge author/reviewer必须fresh，CaP decision为fresh但有显式history。不能以“统一session”消除这些差异。

## 2. 当前图与目标图

### 2.1 当前架构（简化）

```mermaid
flowchart TB
    OC[Orchestrator driver / supervisor] --> ND[Native Codex driver]
    SC[Scene controller] --> SR[SessionRunner]
    EC[Expert round] --> SR
    SR --> AB[AgentBackend registry]
    JP[Judge Author / Reviewer] --> ST[structured Codex]
    TP[Task Planner] --> ST
    CP[CaP Actor / Distiller / Verifier] --> ST
    EC --> XH[xh Broker]
    CP --> XH
    XH --> SH[可信 scene_job / factory / Sim Host]
    SH --> GE[bwrap Guest Expert IPC]
    GE --> SH
    SH --> EP[sealed Episode]
    EP --> FJ[Host Frozen Judge]
    EP --> RE[同源状态回放 Render]
    RE --> HF[HDF5 / alignment]
    CL[Call Ledger + ArtifactStore + Run Ledger] -.分别接入.-> OC
    CL -.分别接入.-> SC
    CL -.分别接入.-> EC
    CL -.分别接入.-> JP
```

### 2.2 目标架构（全部是建议，不是已有实现）

```mermaid
flowchart TB
    W[独立 workflows: Orchestrator / Scene / Judge / Expert / CaP] --> CR[Common Runtime facade]
    CR --> CT[角色 ContextEnvelope / SessionPolicy]
    CR --> EV[事件 / Budget / Recovery / Provenance]
    CR --> BT[BackendPort: CLI / structured / native / fake]
    CR --> PP[CapabilityPolicy: role + task + attempt + scope]
    PP --> BR[Host Capability Broker]
    BR --> SA[ScenePort: prepare / plan / check]
    BR --> RA[RobotPort: observe / move / gripper]
    BR --> OA[ObservationPort: state / projection / frame]
    BR --> SI[SimPort: Host-only start/reset/step]
    BR --> JU[JudgePort: Host-only freeze/evaluate]
    BR --> RO[RenderPort: source-only replay/export]
    RA --> IS[Isaac adapter]
    RA --> MJ[MuJoCo adapter]
    SI --> IS
    SI --> MJ
    JU --> FR[私有 Frozen bundle / hidden eval]
    BR --> FS[ArtifactStore + Call Ledger + Run Ledger]
    PP --> SB[OS sandbox / finite IPC / no fallback]
```

图中 JudgePort不是所有workflow可见的公共tool。**CaP/Expert拿到的是经角色裁剪的能力视图，不是 Common Runtime 的root对象**。任何tool入口必须由Host授权/验证，不能靠prompt或函数名限制。

## 3. Common Runtime 设计

### 3.1 可复用对象与端口

| 建议抽象 | 建议职责与最小字段 | 复用的现有实现 | 不能被统一掉的语义 |
|---|---|---|---|
| `ExecutionEnvelope` | run_id/task_ref/role/workflow_id/operation_id/attempt_id/source_pin/policy_ref/input_refs/output_schema_ref | ArtifactRef、structured call identity、scene_job pins、round身份 | Host locator与授权不是用户YAML字段；secret不入envelope |
| `ContextEnvelope` | messages或受限artifact视图、file hashes、public_projection_ref、context_hash、provenance | instructions.build_context、public_task/public_request、Judge model_inputs | Judge reviewer不继承authorhistory；CaP不含Judge；跨任务不自动借经验 |
| `SessionPolicy` | fresh / resume_same_role、owner workflow、native/session id、context hash、max sessions | SessionSpec、review_identity、driver native state | Scene每轮fresh；Judge reviewer必须fresh；只有同role已验证native ID可resume |
| `BackendPort` | capability声明、invoke/poll/collect/cancel、parser、receipt；区分 tool_agent 与 structured_decision | AgentBackend/SessionRunner、structured_call、native.run | structured JSON返回不是tool-ready agent；vendor费用未知不得填0 |
| `BudgetEnvelope` | per-call tokens、wall_s、deadline、calls、steps、USD advisory/enforced、reservation+settlement | TaskBudget、expert Budgets、TCP ControlProfile、structured budget | 传输/CLI/Host/sim控制时钟不是一个timeout；子调用必须同账本才可声称全局限额 |
| `CallEvent` | stable operation/request/provider/session IDs、status、digests、timestamps、usage、error class、tool action refs | AgentCallRecord、transcript/execution、RunLedger events | 追加分母，不能把失败替换成后来成功；敏感日志需要过滤，正文按角色分区 |
| `RecoveryRecord` | last durable state、inflight IDs、owner host/boot/PID、provider result、artifact hashes、next action | orchestration.runtime recover_inflight、xh broker polling、structured cache | 不确定是否完成先查询同ID；fresh role切换不能偷偷resume别的角色 |
| `CapabilityGrant` | principal role、operation allowlist、input refs、read/write roots、network/device、budget、strength、expiry | SandboxSpec、TaskAdapter isolation、Broker seed rules | Context过滤不是grant；PRoot不得升级成strong认证 |

这是**facade/adapter**建议，而非要求立即替换所有模块。建议把端口放在满足当前分层规则的位置，并在 `entry` 装配；不要继续让business直接依赖CLI技术细节。依据 `pyproject.toml:49–76`，expert对session/sandbox adapters的known debt需单独迁移验证。

### 3.2 生命周期与恢复

**[建议]** 调用生命周期：

`intent_persisted → authorized → started → running → returned → output_validated → completed`。

终态旁路：`rejected / invalid_response / error / timeout / aborted / outcome_unknown`。它们是**执行状态**，不等于任务verdict。

- 幂等身份绑定输入/输出schema、role、代码、backend/config、tool policy、budget和transport fingerprint。相同operation完成后可复用；未完成/失败不得不留痕重发。
- 异常恢复先查原provider ID/进程identity/ledger/已落盘outputs；不重新执行可能已完成的动作。若输入或source变化建立新operation/batch并保留父ID与失败，不修改旧episode。
- process PID需带host/boot/start-time，以防共享目录与PID重用；现有 `orchestration/runtime.py:62–99,120–178`可复用。
- 角色切换建立fresh上下文；same-role resume需context边界与source pins重新验证。不能将“相同模型”理解为“相同对话”。
- 事件、动作、sim状态各用明确时间域。wall-clock deadline用monotonic；control_step和sim时间不靠wall duration推断。
- 不新增一个与旧账本并行且冲突的“成功状态”。workflow消费common执行状态，再通过自身Host checks决定完成。

### 3.3 超时与预算设计边界

**[现有]** structured config超时有界（`codex/structured.py:23–29,145–192`）；Expert wall/calls（`scene_execution.py:42–73`）；CaP模型calls（`cap/search.py:116–123`）；whole-task USD enforcement要求覆盖descendants（`orchestration/driver.py:127–138`）。不存在一项参数能让GPU步骤、网络、CLI和Judge工作器语义自动相同。

**[建议]** 保持部署可选择600s等总deadline，并在子任务计算remaining，不累加重试延长授权。token用尽、HTTP200但response不完整、transport断流、tool已执行但结果丢失必须不同error分类。未知usage和无descendant coverage不可被折算为已执行费用0。本文不修改现有600s配置、gateway或launchers，也不复测500问题。

## 4. Capability API 建议（v1设计草案）

### 4.1 公共信封，不设冻结任务注册表

**[建议]** 所有接口在初始v1设计中明确required/optional语义：

- Request：`operation_id, task_ref, source_refs, backend_ref, policy_ref, arguments, budget`。
- Response：`status, reason_code, output_refs, source_refs, measurements, availability, coverage, clock, receipt_ref`。
- `availability`区分available/unavailable/unknown/not_applicable；缺接触不能写0、未获取RGB不能写假图、投影不包含遮挡证明。
- `clock`显式区分control_dt/physics_dt/substeps、control_step、source_time_s、frame采样、wall timestamps。
- backend必须返回实测capability和限制，不把“有方法”当“物理正确”。任务adapter/judge/layout继续是run内生成产物，不建plate/drawer固定任务registry。
- 以下operation名字是**设计建议**，不是当前可运行CLI或已注册tools；不在本任务输出实现代码。

### 4.2 Scene API

| 建议方法 | Input → Output | 现有映射 | 缺口/权限 |
|---|---|---|---|
| `scene.propose` | public_request_ref、schema、公开资产索引、diagnostics → layout_ref | Scene Agent + `scene/authoring.py:380–455` | Agent仅写提案；不能直接写accepted |
| `scene.assets.search/probe/fetch` | 查询/候选identity/license/version/显式缓存策略 → candidate/下载状态/bytes hashes/AssetRecord refs | `tools/simready.py:39–56`；assets.simready | online/cache/mirror分别记录；network是部署grant，模型不能自行扩大 |
| `scene.prepare` | layout_ref、robot_package_ref、explicit asset refs → prepared bundle | `tools/scene_assemble.py:40–130` | Host写store；网络与包来源需许可/哈希核验 |
| `scene.plan` | prepared+layout+descriptor → conformance/IK/footprint report | `tools/scene_assemble.py:136–154`；scene.planning | kinematic可达不是collision-free / grasp可行 |
| `scene.check` | exact layout/prepared/runtime_profile/backend + tolerances → checked SceneGraph/evidence | `tools/scene_assemble.py:157–257`；`entry/mujoco_scene_check.py:154` | **Host-only物理accept**；变布局/solver/控制/资产要重查，旧report不能跨backend |

**[现有]** Scene acceptance由Host组合conformance、plan、check决定，kinematic-only必须明确（`scene/authoring.py:463–487`）。**[建议]** 标准化checked ref，而不是让作者返回boolean决定通过。

### 4.3 Robot API

| 建议方法 | 现有能力 | 输出与限制建议 |
|---|---|---|
| `robot.describe/bind` | `simulation/robot_binding.py:51–147,165–274`，URDF descriptor、TCP、mimic、夹爪、limits | profile+source hash+实测mapping；unknown硬件事实不能由模型猜 |
| `robot.observe` | SceneActions / NativeScene / Isaac API，measured state | source control step、world pose、units、q/dq、TCP、width与availability；不推进物理 |
| `robot.move_tcp` | `simulation/tcp_control.py:334–548`；Isaac differential IK / native IK | 请求与achieved分离；position/pose、settle、速度/steps/wall预算；非collision-checked必须声明 |
| `robot.move_gripper` | measured width + blocked finger反馈 | mimic/轴/units保持来源；blocked不是closed成功；目标值与实测值分列 |
| `robot.motion_result` | primitive result/reason_code/state before-after | 每条调用可追溯；状态failed可正常形成Episode，不靠改metric变pass |

不把raw `set_joint_targets/reset/step`提供给CaP Actor或Guest Expert绕过TCP service。现有IPC方法闭集是基线（`scene_execution.py:124–142`；`entry/scene_job.py:164–182`）。

### 4.4 Simulation API

**[建议]** `sim.start/reset/step/snapshot/close` 是Host Runtime adapter端口，不是作者tools。

- `start`输入checked scene/runtime/package refs；输出backend/version/solver/control profile/绑定证明。
- `reset`用同backend初始化/settle并记录state；不是让Agent任意改初态。
- `step`只有Host执行；保证单物理owner、有界动作、完整state recording；step outcome未知令Host不健康并要求requalification。
- `snapshot`不推进物理，返回完整typed state与观测coverage。
- `render`建议拆为离线 `render.replay` 和未来显式 `observation.frame`，避免调用“render”不知是否推进sim。

**[现有]** native `DT=1/120, SUBSTEPS=8`（`mujoco_runtime.py:15–16`）；Judge验证`physics_dt*substeps=control_dt`和完整profile/solver（`judge/contract_binding.py:141–198`）。统一API应保留这一差异，不能强制Isaac/native同一个时钟假设。

**[缺口]** 尚无已实施的统一SimPort；native/Isaac初始化和asset assembly不同。换backend必须新SceneGraph、Episode、RenderManifest、check，不能原样借另后端通过证明。

### 4.5 Observation API

| 建议接口 | 现有证据 | 必须显式的缺口 |
|---|---|---|
| `observation.state` | `scene_measurements.py:32–87`；`mujoco_runtime.py:211–240` | cycle-end接触不是子步contact history；force/normal或coverage不足返回unavailable/unknown |
| `observation.project` | `scene_measurements.py:124–194`；`mujoco_runtime.py:364–379` | 使用同一measured snapshot、source mount/link、OpenCV optical convention；in_frame不代表无遮挡 |
| `observation.frame` | recorded-state renderer能输出RGB；当前CaP没有vision输入 | 未来若增在线图像，必须独立capture与source timestamp/scene/camera绑定，不能由offline图倒推已用vision |
| `observation.geometry` | `judge/geometry_relations.py:1–46`、optional episode measurements | 完整vertices/明确halfspaces才能判断整物体入容器，AABB/中心点不能证明盘子完整入屉；纯几何support不证明承力稳定 |
| `observation.trace/events` | Episode + primitive trace + CaP inspect | 不完整或被截断必须标coverage；context节选不改raw trajectory；dotted IDs用structured paths |

**[现有]** `judge/episode_input.py:36–50`支持optional `episode_measurements`并保留hash；`16–33,53–67`把unavailable/incompletecoverage按缺证据处理。**[UNKNOWN]** 对每个实际backend当前是否生成完整geometry/solver substeps，须分别检查运行原产物；不能由该projection接口存在推出已具备。

### 4.6 Judge API

**[建议]** 分成不同principal的端口：

1. `judge.build_candidate`：Author-only；输入public requirements/scene/observations，不含hidden evaluation；输出candidate，不冻判据。
2. `judge.review_candidate`：fresh Reviewer-only；当前candidate+原始输入+Host tests，不包含Author history。
3. `judge.freeze`：Host-only；通过source/coverage/threshold/cases/execution证据后输出immutable bundle+external anchor。
4. `judge.evaluate`：Host evaluation-only；sealed Episode+matching bundle/scene → verdict/metrics/reasons；任何源码/阈值/依赖变化须新版本。
5. `judge.result`：只有获授权的orchestrator/independent gate读取评估结果；**CaP Actor、Expert Author、Guest Expert均不可访问隐藏holdout结果**。

**[现有]** `judge/compiler.py:222–328,444–479`、`judge/execution.py:89–145`和`judge/contract_binding.py:179–199`已覆盖大部分构建/冻包/评估机制。**[缺口]** 未形成跨backend/角色统一端口与grant；模型actual fresh执行证据仍需Host逐次核实，不能看ready_for_cap标签就免审。

### 4.7 Render / Export 辅助端口

**[建议]** `render.replay(episode_ref,scene_ref,spec_ref)` / `dataset.export(...)` / `dataset.check_alignment(...)`是独立Host operations。

- 复用 `tools/render_episode.py:107–118` native dispatch、`render_native_mujoco.py:247–289`全state读回零physics。
- native限asset appearance、undistorted physical / world-fixed virtual cameras（同文件`221–243`）；未来adapter不得默默接受未实现material/light配置。
- HDF5复用 `adapters/export/hdf5_frames.py:21–94,98–119`，native每流sampling，Isaac原双相机同步；完整source actions/states不为降低FPS而截短。
- state playback、动作重执行、alignment、visibility、task success分开报告。`expert/replay.py:98–154`是动作重执行检查，不能被render的readback代替。
- `entry/episode_gate.py:100–174`重验Judge/HDF5但不能覆盖一切像素/visibility/动作回放；统一Facade不能自动提升证书范围。

## 5. Security Boundary（不可弱化的基础约束）

### 5.1 权限矩阵建议

| Principal | read范围 | write范围 | tools / network / device | 明确禁止 |
|---|---|---|---|---|
| Orchestrator author | 当前run公开stage产物/部署明确授权资源 | 当前run任务产物、状态与提案 | 已批准stage launch；不等于全机权限 | 将自身输出认证成独立gate、继承hidden benchmark到策略上下文 |
| Scene Agent | 删holdout请求、schema、公开asset catalog、Host diagnostics | 单轮layout proposal | 限定SimReady工具；network按grant | 修改Host check/criteria/SceneGraph通过证据、私有Judge/holdout |
| Expert Author | brief、dev feedback、公开工具、source自有文件 | 当前round source/submit | xh broker dev；外层sandbox | hidden seed、直接sim/Judge、其他任务/全store |
| CaP Actor / Distiller / Verifier | role各自public projection；Verifier只task+skill | model response，Host写candidate | structured tools禁用；执行经xh | Judge权限、hidden结果、winning history泄露、任意FS/MCP/shell |
| Guest Expert | pinned code/worker+IPC观测 | IPC response，无store写权 | 无网、无直接device；有限move/observe | reset/step/wait、Judge、holdout、源码替换 |
| Judge Author | public inputs/developmentcases | candidate response | structured无tools；Host executor隔离 | expert source/hidden evaluation、freeze自签 |
| Judge Reviewer | original inputs+currentcandidate+Host tests | review response | fresh session、只读证据 | Author聊天/修订history、修改candidate或criteria |
| Trusted Sim/Scene Host | 精确source refs/package/runtime、必要freeze | ArtifactStore / Episode / check outputs | backend device，有限physics ownership | 执行任意“trusted”argv、篡改raw失败 |
| Host Judge / holdout evaluator | 私有bundle+authorized sealed Episodes/hidden seeds | 独立verdict/receipts | bounded no-I/O Judge worker；Host scheduling | 把private results送CaP/Expert开发 |
| Independent Gate reviewer | 当前subjects/source evidence、授权verdict | gate/review目录 | 独立fresh执行、只读subject | producer write/修改原记录/继承作者session |

矩阵是建议policy，不是已经部署的中央权限服务。

### 5.2 必须保留的现有边界

- **CaP无Judge**：`cap/codex_provider.py:99–134`过滤上下文，`cap/xh.py:125–142`剥离开发Judge反馈，`cap/search.py:1–9`以author self-check开发。统一result query不能泄露hidden分数。
- **Reviewer fresh**：`judge/compiler.py:460–469`；通用review `orchestration/driver.py:175–192`与`task/review_identity.py:23–94`。不同role字段/不同model名称不是隔离证明。
- **Expert无holdout**：Broker `expert/toolbox.py:243–258,365–366`；Agent请求只能dev；正式holdout由Host。
- **Scene由Host验收**：`scene/authoring.py:463–487`；不能让Scene Agent更新自己的check result取代物理执行。
- **可信Host与Guest分离**：`entry/scene_job.py:87–120`、`adapters/agent_harness/scene_execution.py:42–76`；外层Host免mask仅因精确entry/config/factory pins，`expert/adapter.py:546–600`拒任意command与强隔离降级。
- **权限不是prompt**：`codex/structured.py:131–135`明确same-user read isolation不足；`CodexExecBackend.command`会绕过CLI自带sandbox（`codex/exec_backend.py:78–94`），故外层Host sandbox不可缺失。Common Runtime若忘外层sandbox会造成能力扩张。
- **PRoot非strong**：`adapters/sandbox/scene_proot.py:52–61`记录security_boundary=false；`proot.py:350–366`preflight也明确弱隔离。Scene当前default fallback见`entry/scene_author_sandbox.py:42–44`，未来需中央policy显式批准，不能据此无声降级生产。

### 5.3 建议执行方式与威胁模型

**[建议]** Host broker实行deny-by-default，grant绑定run/role/source ref与期限，路径采用规范化+防symlink/越界；Guest不获root store handle；model transport secret仅在受信gateway使用，日志不含key/密码/SSH地址凭证。作者不能通过API introspection拿到Judge handle，网络能力不可由输入内容请求增加。

分别防：prompt injection、跨任务产物污染、Judge/holdout泄露、provider response缓存误用、任意factory/argv冒充trusted、source被换、重复执行已提交job、GPU Host长驻进程和UID泄露。OS sandbox是重要边界，但bwrap/Python AST不是全栈形式化安全证明；模型CLI同UID、宽system roots、任意插件与设备绑定需部署级审计。无授权不读取secret来验证它们。

**[建议]** role permission tests必须覆盖拒绝路径：CaP要求Judge工具、Expert请求hidden种子、Reviewer带resume、Scene自写check、source/solver/anchor改变、weak隔离被标strong、unknown outcome盲重发。不能只测试“正常路径方法存在”。本次不新增测试。

## 6. 必须保持独立的 workflow

| Workflow | 保留理由 |
|---|---|
| Scene提案/Host qualification | 物理可行不能由作者自签；kinematic与physical证据不同 |
| Judge Author → Reviewer → Host cases → freeze | 模型生成、独立审查、确定性执行与immutable authority不同 |
| Expert dev → source freeze → hidden eval | 作者选择反馈与最终留出评估隔离，不能反复暴露测试集 |
| CaP actor self-check / distill / verifier | 开发判别器可不完美；检验数据流有效不等于独立Judge正确；Verifier无winning history |
| Sim capture → recorded-state render → alignment → gate | 运动源、图像、时间、任务成功与可见性各自证据；一项通过不能跨项借用 |
| Evolution候选 → scoped assessment → activation | 普通run不得随意修改全局框架；候选修改不能篡改自身evaluator |

**建议统一的是“怎么执行和留证据”，不是“谁能判断什么”。** 不把Judge强行变为Actor tool；不因框架通路正常就消除物理失败，不因策略不成功就否定可正确记录失败的框架实现。

## 7. 渐进实施前置（未来授权后，不在本次实施）

### P0 — 先冻结边界和可复现基线

1. 确认实际main/feature状态、部署源码pin和资产/许可证、环境manifest；不以本地cached引用冒充远程现状。
2. 解决文档authority歧义：YAML fork vs real-episode上游技能、README native能力旧说明、Request.engine与RenderSpec后端选择差异。记录在`02-project-architecture.md:第7节`，本次不修改。
3. 用已有框架接口smoke和失败Episode界定golden contract；模型Judge independence、GPU/RTX、原始任务成功分别补证，不能把host-authored TCP smoke称CaP盘子任务。
4. 明确工具范围、秘密保管、网络/设备、strong vs weak、hidden evaluation位置和artifact保留策略。缺部署授权时只设计不执行。

### P1 — 无行为变化的 Runtime facade

先包裹existing SessionRunner / structured_call / native driver：统一event与identity schema，但保持原fresh/resume、错误分类、budget与controller。先以只读trace对照/fixture验证引用一致，不替换source运动或失效记录。避免大爆炸重构；role workflow继续独立。

### P2 — Host Capability端口与角色裁剪

在entry装配Scene/Robot/Sim/Observation/Judge ports；先统一manifest、clock、source_refs、availability，后统一方法。对每role生成allowlisted tool view；central broker校验grant，Guest仅有限IPC。backend descriptor声明不支持的能力，不能由facade补假数据。

### P3 — Backend parity与recovery

Isaac/native各自新checked SceneGraph与sealed Episode，逐项验证TCP、mimic、相机、动态frame、投影、全部source state读回、per-stream FPS、raw动作/状态保留、source mutation拒绝。断流/timeout恢复保持ID、失败分母与预算；不默默切backend或降隔离。

### P4 — 只在独立验收后切默认

框架指标：schema/source正确、调用与权限闭合、每attempt可恢复/可评估、完整Episode、clock/frame/action refs一致、失败分类与账本正确。

能力指标：任务成功率、Judge sensitivity/false positives/缺证据率、collision/grasp/IK、图像visibility/像素对齐/RTX质量、动作重执行。分列，不用一个PASS混淆。新workflow先canary，再独立review，再扩大；不把模块“足够聪明”作为框架连通唯一判据，也不借连通waive数据质量gate。

回退保留旧workflow/source pin和已完成operation IDs；重试/修复新batch，不能改原raw轨迹/判据或清掉失败。

## 8. 依赖、缺口与未知清单

| 项 | 现有/可复用 | 实施前尚需确认 |
|---|---|---|
| Python/包 | `pyproject.toml:24–31` Python>=3.11、Pillow、dev/workflow，MuJoCo==3.12.0 extra | 实際环境/版本/lock另列，不由范围推断安装版本 |
| Agent CLI/Backend | registry Claude/Codex/metered/fake，structured Codex，native driver | CLI版本/登录/transport tools开关/真实强隔离；本文不调用模型或读credential |
| Model Gateway/预算 | scoped transport fingerprint、metered gateway、TaskBudget | FYP upstream/current500/timeout/usage coverage，不能由代码存在证实当前可用 |
| Simulation | Isaac Lab/Newton配置绑定与native MuJoCo runtime | GPU/driver/RTX/init和backend版本各自实测，旧服务器/卷存活UNKNOWN |
| Assets/Robot | AssetRecord、package hash、URDF descriptor、migration bundle | 公共下载/缓存完整性、许可、source version、实际TCP/gripper/calibration |
| Media/Data | FFmpeg/Encoder、RenderSpec、Manifest、HDF5 | image visibility、RTX回放、action replay、完整原产物仍在与全新服务器可搬迁性 |
| Security | bwrap/SandboxSpec/Broker/source manifest/fresh身份校验 | 全部署principal+mount/device/net audit；structured fresh不等于同UID保密 |
| Common Runtime/API | 本文提出facade/ports，已有可复用模块 | **未实现**；不引入HexaShell/新的服务依赖，未来接口位置和schema需先review |
| Judge/Observation | optional measurements、geometry relation、clock/source binding | 每backend完整geometry/substep观测/模型能力与actual独立执行证明，不由schema存在推定 |

## 9. 本次交付与非结论

本 sidecar交付此设计和`02-project-architecture.md`，仅新增这两个中文文件。已经给出角色inputs/outputs/session/context/backend/tools/dependencies、Common Runtime、Scene/Robot/Sim/Observation/Judge API、security、对照图与渐进前置。

没有证明：全部模块正确、原盘子抓取成功、5条holdout门槛、RTX可用、机器人许可齐全、新服务器可立即复现、全量测试通过或模型私有执行记录已独立审完。它们要各自证据，不属于本设计-only sidecar的新验收结论。


## 协调者后续只读核验补充

本sidecar未查询远程与硬件的范围限制保持不变；协调者随后通过GitHub只读API核实远程main=`f15ef507bf2a23aaaee2fa51dbe546b0a283ff86`，#56已MERGED，#57为OPEN/draft/head=`d8564f7…`且CI失败（1failed/1570passed/47skipped/161subtests），当前不建议合并。见`git-evidence.json`、`pr57-status.json`、`pr57-ci-failure.log`。当前环境metadata由04补核；模型session receipts与已有HDF5/相机refs由`artifact-readback.json`、`camera-binding-readback.json`、`source-pin-readback.json`补核。distinctsessions不等于同UID读取隔离；对齐不等于visibility。此补充不是新实验或源码修改。
