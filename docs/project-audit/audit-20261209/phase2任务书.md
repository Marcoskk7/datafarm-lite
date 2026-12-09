# Phase 2 — DataFarm Lite Reproduction Infrastructure & Environment Standardization

## 1. 任务背景

项目仓库：

https://github.com/Marcoskk7/datafarm-lite

Phase 1 Project Audit 已完成主体工作，审计资料位于：

`docs/project-audit/`

当前项目已经具备场景构建、机器人控制、Agent 驱动的代码生成、Episode 记录、Judge、State Playback、多视角渲染及 HDF5 导出等能力。

PR #57 已合并至 main，扩展了 Native MuJoCo Production Interface、Source-bound Broker Capture、通用 State Replay 和多相机 HDF5 对齐能力。

但当前仍存在以下问题：

- CPU、Isaac Lab、Native MuJoCo、RTX 和 Agent 运行环境缺少统一的部署管理。
- 历史实验依赖特定服务器、绝对路径、临时目录和缓存。
- 机器人资产发布版本与本地展开版本可能存在差异。
- 缺少完整、可移植的依赖清单与自动化环境预检。
- Windows、WSL 和 Linux Server 存在解释器及工具链兼容性问题。
- 服务器销毁后，环境、资产和实验数据恢复困难。
- 历史实验产物可能依赖 content-addressed ArtifactStore，尚未形成完整资源闭包。
- PR #57 合并后的 CI 状态及兼容性问题需要重新核实。
- Isaac 与 MuJoCo 的公共接口和数据契约尚需系统性核对。

本阶段以复现基础设施建设为目标，而不是新增机器人任务能力。

---

## 2. 总体目标

建立一套具有以下能力的复现基础设施：

1. 明确、可追溯的代码基线。
2. 独立管理的运行环境 Profile。
3. 可重复执行的环境安装流程。
4. 完整且可迁移的资产与实验资源闭包。
5. 自动化环境预检与故障诊断。
6. 标准化实验启动入口。
7. 实验资源持久化、备份与恢复。
8. 稳定的软件测试与最小运行验证。
9. 双后端公共契约及能力差异记录。
10. 安装和运行过程中的中断恢复与重复执行保护。

最终应做到：

在满足硬件、权限和外部服务要求的新 Linux 服务器上，按照文档与脚本恢复指定运行环境、迁移实验资源，并完成对应的 Smoke Test，无需依赖开发人员对原服务器环境的个人记忆。

---

## 3. 架构原则与执行范围

### 3.1 核心原则

- Reproducibility First：所有实验必须绑定实际运行源码、环境、资产和配置。
- Backend Independence：不同仿真后端独立部署，共享明确的数据契约。
- Runtime Independence：业务流程不应依赖某个特定 Agent Runtime。
- Resource Identity Independence：资源身份与机器上的实际存储路径解耦。
- Evidence-driven Validation：实际执行证据优先于代码实现和文档声明。
- Fail Closed：必要依赖、权限或隔离不满足时，拒绝对应操作，不静默降级。
- Minimal Change：优先复用现有能力，不建立重复工具链。

本阶段只为未来 Harness 解耦和 Runtime 可插拔留下必要的部署与接口基础，不实际实施统一 Harness。

### 3.2 允许操作

- 创建专用开发分支及隔离工作区。
- 修改环境配置、依赖声明、安装脚本和部署文档。
- 开发或扩展环境预检、资产校验、路径绑定和复现工具。
- 开发实验备份及恢复工具。
- 修复影响安装、部署、CI 和环境兼容性的明确问题。
- 增加相应的自动化测试。
- 在隔离环境中安装依赖并运行最小实验。
- 在获得授权的服务器和存储位置执行部署验证。
- 新增必要的配置转换和部署适配代码。

### 3.3 禁止操作

1. 不重构 Agent Harness、CaP Search、Judge 或 Task Planner。
2. 不改变 Robot API 的核心语义。
3. 不修改 Task Contract、Judge 判据、机器人限位或物理参数以获得通过结果。
4. 不删除历史实验、失败日志、资产缓存或共享 Git 数据库。
5. 不通过关闭测试、降低隔离等级或静默 fallback 掩盖错误。
6. 不覆盖已有实验目录和正常运行环境。
7. 不开展大规模模型调用、批量数据采集或训练。
8. 不引入 HexaShell 或其他新的 Agent Framework。
9. 不将 Codex 或其他 Agent Runtime 固化为新的业务层强制依赖。
10. 不将密钥、Token、SSH 凭据或受保护 Judge 产物提交到 Git。
11. 不擅自升级系统 Driver、修改全局 Python 或破坏现有环境。
12. 不擅自合并 PR 或推送至 main。
13. 不自动进入 Phase 3。

如果发现需要修改核心业务逻辑才能解决的问题，应保留失败证据，提出最小修复方案并等待用户批准。

---

# Task 2.1：固定代码基线与工作区

## 2.1.1 阅读现有资料

首先阅读：

- `docs/project-audit/` 下的 Phase 1 审计成果。
- Unified Agent Harness Architecture Proposal（如已完成）。
- `AGENTS.md`。
- README。
- 部署文档。
- 分支管理规范。
- PR #57。
- `docs/reference/native-mujoco-production.md`。

优先理解已有实现及工具，不重新建设已经存在的能力。

## 2.1.2 核实代码版本

重新确认：

- 远程 main 的最新完整 Commit SHA。
- PR #57 合并状态和 Merge Commit。
- 合并后 main 的 CI 状态。
- 当前本地 checkout 与远程 main 的关系。
- 本地未提交修改。
- 需要保护的历史 worktree。
- 历史实验实际执行版本。

已知版本线索：

| 版本 | 用途 |
|---|---|
| `be550e3` | run-1206 历史 Isaac 实验 |
| `f15ef50` | PR #57 合并前的 main |
| `8649c67` | Native Production Smoke 实际运行版本 |
| `d8564f7` | PR #57 审计时的 HEAD |
| `67a2753` | PR #57 Merge Commit |

以上均为历史线索，必须核实完整 SHA 和实际关系。

不得直接假定其中任意版本仍为最新 main。

在阶段开始时冻结经过确认的当前开发基线。后续 main 发生变化时，不自动追踪更新，应明确记录是否需要重新固定基线。

## 2.1.3 工作区和分支

建议主任务分支：

`feat/reproduction-infrastructure`

从经过确认的远程 main 创建隔离工作区。

CI 或环境兼容性修复如果涉及独立代码改动，使用单独的 fix 分支，例如：

`fix/ci-native-broker`

历史实验使用独立 Git Worktree 或 Clone。

不得通过切换、重置或清理现有工作区破坏用户修改。

记录基础设施分支和独立修复分支的依赖关系，最终验收必须绑定实际包含相关修复的明确源码版本。

## 2.1.4 审计更新

新增 Phase 1 增量审计记录，覆盖 PR #57 的变化。

保留历史审计文档，不改写历史结论。

### 验收要求

- 所有关键基线具有完整 Commit SHA。
- 历史实验版本与当前开发版本明确分离。
- 原工作区及未提交修改受到保护。
- 新实验产物能够追溯至实际运行源码。

---

# Task 2.2：资产与实验资源依赖闭包

本任务具有高优先级，应在大规模环境迁移、安装或实验执行之前完成。

## 2.2.1 资源依赖分析

根据 Phase 1 资产及实验台账，检查：

- AIRBOT Single / Dual。
- Dual xArm。
- URDF / USD / MJCF / Mesh。
- RobotProfile。
- Control Profile。
- TCP、Gripper 和 Camera 配置。
- SimReady 原始资产。
- 转换后的 MuJoCo 资产。
- SceneGraph。
- Runtime Profile。
- Task Contract。
- Expert Source。
- Frozen Judge 及其依赖。
- Episode ArtifactStore。
- RenderManifest。
- HDF5 和关联配置。
- 历史实验输入、日志及证据。

建立重要资源之间的递归依赖关系。

重点核查 Phase 1 提出的以下问题：

1. Native Scene 的 source locator 是否仍引用 `datafarm-local-debug` 等历史临时资源。
2. 本地 20261113 机器人包与 20261203 发布包之间的实际差异。
3. Episode JSON 是否只是 ArtifactRef，实际数据是否位于 content-addressed store。
4. 历史 worktree 对共享 Git 数据库的依赖。
5. 旧服务器和 `/opt/data/private/isaaclab` 持久卷的现存状态。
6. PR #57 的本地实验产物是否具有完整的可恢复依赖。

不得将单个 JSON、HDF5 或 MJCF 文件存在视为整个资源闭包完整。

## 2.2.2 资源 Manifest

设计或扩展机器可读的 Asset Manifest 与 Artifact Manifest。

至少记录：

- Resource ID。
- Resource Type。
- Source。
- Version / Revision。
- License。
- SHA256。
- File Size。
- Relative Path。
- Required By。
- Dependencies。
- Availability。
- Acquisition Method。

优先复用已有 Manifest、ArtifactRef 和内容寻址机制。

避免出现多个互相冲突的资源定义。

机器人资产许可未确认时标记 UNKNOWN，不擅自公开发布。

缺失资源必须记录来源和恢复方法，不使用未经验证的替代资源冒充历史资产。

## 2.2.3 路径与资源身份解耦

建立统一的 Resource Root 和 Deployment Binding / Locator Mapping 机制。

支持：

- Windows。
- WSL。
- Linux Server。
- 独立持久化存储。

资源定位应遵循：

Resource ID / Content Hash → Deployment Binding → Physical Path

不得在通用配置或业务代码中新增机器专属绝对路径。

对于已经冻结的 SceneGraph、Episode、Judge 和其他内容寻址产物，不得为了路径迁移直接修改其原始字节，破坏内容身份或 Source Binding。

如果现有机制无法支持必要的路径迁移，应先设计最小化部署适配方案，不擅自重构核心 IR 或 ArtifactStore。

## 2.2.4 PR #57 原始实验证据

重点检查历史实验目录：

`${WORKSPACE_ROOT}/datafarm-runtime-20261208/native-production-smoke-20261209`

该路径仅作为历史位置线索，不是当前机器的默认路径。

重点整理：

- Native Scene Check。
- Judge Build Result。
- Author / Reviewer Receipts。
- Frozen Judge Bundle。
- Broker Attempt Records。
- Episode Reference 及实际 ArtifactStore。
- Production Alignment Report。
- Production HDF5。
- Integrated Regression Log。
- Historical Replay Alignment Report。
- 原始失败记录。

具体证据路径以 `docs/reference/native-mujoco-production.md` 和实际文件为准。

无法访问时标记缺失及阻塞原因，不编造内容。

### 验收要求

- 选定 Native Smoke 基线具有完整资源依赖清单。
- 必要资源通过存在性和 SHA256 校验。
- 缺失资源可以明确定位。
- 在新的资源根目录中能够解析完整依赖。
- 不依赖原临时工作目录读取迁移后的产物。
- 原始资产及实验结果未被修改、删除或覆盖。

---

# Task 2.3：运行环境标准化

## 2.3.1 Runtime Profiles

建立以下逻辑运行 Profile：

| Profile | 主要职责 |
|---|---|
| `core` | IR、Ledger、ArtifactStore、配置、Judge 逻辑、CPU 测试 |
| `native-mujoco` | Native MuJoCo、机器人执行、EGL 渲染 |
| `isaac-lab` | Isaac Lab、Newton/MJWarp、GPU 物理仿真 |
| `isaac-rtx` | Isaac RTX 渲染及相机输出 |

以下能力作为独立共享或可选能力管理：

- Agent CLI。
- Codex / Claude Code Backend。
- FYP Gateway / OpenRouter。
- Proxy。
- bwrap / PRoot。
- FFmpeg / ffprobe。
- 外部模型服务。

不得强行将所有组件安装至同一个 Python 环境。

Profile 是逻辑运行能力的划分，不要求机械地为每个 Profile 创建完全独立的 Python 安装。

如果部分 Profile 可以安全共享环境，必须明确记录共享关系及兼容性依据。

特定 Agent Runtime 不得成为不需要 Agent 的仿真、Replay 或数据导出任务的强制依赖。

## 2.3.2 环境版本记录

核实并记录：

- 操作系统、架构及容器镜像。
- CPU、GPU、RAM、磁盘容量。
- Python 版本与实际解释器路径。
- NumPy、Pydantic、Pillow。
- HDF5 / h5py。
- OpenCV。
- PyTorch。
- MuJoCo。
- Isaac Lab / Isaac Sim。
- Newton / Warp / MJWarp。
- CUDA Toolkit、Runtime 与 NVIDIA Driver。
- EGL / OpenGL。
- FFmpeg / ffprobe。
- Node.js / Codex CLI。
- bwrap / PRoot。
- 必要环境变量及其用途。
- 外部服务配置。

区分：

1. 仓库声明版本。
2. 历史实验版本。
3. 当前实际安装版本。
4. 尚未核实版本。

不得使用依赖范围推测实际安装版本，也不得使用单个未经验证的 `pip freeze` 覆盖所有平台和 Profile。

## 2.3.3 依赖安装及兼容性处理

优先使用仓库现有依赖管理方式。

重点排查：

- CPU 与 Isaac Python 混用。
- Pillow 版本冲突。
- 缺失 workflow dependencies。
- Python 3.11 / 3.12 行为差异。
- WSL symlink 和解释器路径解析。
- Windows 与 Linux FFmpeg 混用。
- 相对 PYTHONPATH 在子进程切换工作目录后失效。
- Isaac Sim / RTX 的 GPU、显存及 Driver 兼容性。
- Native EGL 初始化。
- bwrap / PRoot 平台限制。

以上为待核实的问题线索，不预设当前仍然存在。

如果需要引入新的包管理工具，先说明必要性、迁移成本及与现有部署方式的关系。

Docker 或容器镜像可作为可选部署方案评估，不强制引入。

## 2.3.4 可重复安装

安装工具应支持：

- 干净环境安装。
- 已存在环境检查。
- 明确指定目标环境路径。
- 版本检查和锁定。
- 重复执行而不破坏正常环境。
- 安装失败诊断。
- 安装日志保存。
- 中断后安全继续或重新执行。

默认不修改全局 Python，不升级系统 Driver，不覆盖用户现有环境。

### 验收要求

- Core 和 Native MuJoCo 在干净 Linux/WSL 环境完成实际安装。
- 各已验证 Profile 具有精确环境清单。
- 关键模块由对应解释器正确加载。
- 安装流程可重复执行。
- Isaac Lab / RTX 受硬件限制时分别标记 BLOCKED。
- 未实际执行的安装流程标记 UNVERIFIED。
- 不得以 MuJoCo 安装成功代替 Isaac 环境验证。

---

# Task 2.4：自动化环境预检与诊断

首先检查现有：

- `datafarm doctor`。
- Deployment Check。
- Robot Binding 检查工具。
- E2E Preflight。
- Native Scene Check。
- Sandbox Probe。

优先扩展现有入口，不建立职责重复的检查工具链。

## Level 0：基础环境

检查：

- Git SHA。
- 操作系统。
- Python 解释器。
- 必要依赖及版本。
- 配置文件。
- RAM、GPU 和磁盘资源。
- 输出目录读写权限。
- FFmpeg / ffprobe。

## Level 1：仿真后端

按照 Profile 检查：

- MuJoCo 初始化。
- EGL 或明确指定的渲染后端。
- 基本 Reset / Physics Step。
- GPU 可用性。
- Isaac Lab 初始化。
- Newton / MJWarp。
- RTX 渲染能力。

不能仅通过 import 成功判定仿真后端可用。

## Level 2：机器人与资产

检查：

- Asset Manifest。
- URDF / USD / MJCF。
- Mesh 完整性。
- RobotProfile。
- Control Profile。
- TCP / Gripper Binding。
- Camera Binding。
- 资产版本和 Hash。
- SceneGraph 与 Runtime Profile 的一致性。

Control Profile 发生变化时，应按照现有约束重新执行对应后端的场景检查。

## Level 3：Agent 与 Sandbox

检查：

- Agent CLI。
- Provider 配置。
- Gateway 连通性。
- 模型配置结构。
- Timeout / Output Token Budget。
- bwrap / PRoot 能力。
- 实际 Worker 启动。
- IPC 连通性。
- 只读挂载。
- 角色权限边界。

默认不发送付费模型请求。

真实模型调用测试必须显式开启，并遵守仓库已有 Approval 机制。

不得输出凭证内容。

不能将 bwrap probe 成功视为真实 Expert Worker 成功。

不得在 strong bwrap 不可用时静默切换为 PRoot 或无隔离模式。

## Level 4：最小运行验证

在明确授权及资源充足时执行：

- Scene Reset。
- 短程物理 Step。
- Robot Observe。
- 简单 TCP Position Motion。
- Episode Record。
- 最小图像渲染。
- HDF5 导出与读取。

Level 4 只验证基础设施的实际运行能力，不证明完整机器人任务能力。

## 诊断输出

同时支持人类可读报告和机器可读 JSON。

每项至少包含：

- Check ID。
- Profile。
- Status。
- Expected。
- Actual。
- Evidence。
- Failure Reason。
- Suggested Fix。

预检状态统一为：

`PASS / FAIL / WARN / SKIP / BLOCKED / UNKNOWN`

必要依赖失败时应阻止对应实验启动。

### 验收要求

- 能够区分环境、资产、Worker、仿真和外部服务问题。
- 缺失依赖时给出具体诊断。
- 可以按 Profile 选择检查项。
- 能够在不启动完整 E2E 的情况下检查主要前置条件。
- 预检结果可被后续 Runner 使用。
- 不依赖人工逐条检查所有环境参数。

---

# Task 2.5：CI 与环境兼容性回归

## 2.5.1 重新核实 CI 状态

基于当前冻结的 main 版本重新检查 GitHub Actions。

Phase 1 记录的历史失败节点：

`tests/test_native_scene_broker.py::test_real_local_broker_job_host_and_strong_guest[True]`

历史错误：

`SCENE_EXPERT_PROTOCOL_ERROR`

历史 CI 环境线索：

Ubuntu / Python 3.11.18 / CPU。

必须读取实际 CI 日志，不得直接假定当前失败仍具有相同根因。

## 2.5.2 根因调查与修复

1. 获取合并后相关 CI 日志。
2. 确认实际失败节点和运行版本。
3. 在尽可能接近 CI 的环境中进行最小复现。
4. 获取 Worker stderr、stdout、exit code 和 IPC 状态。
5. 检查解释器路径、挂载、权限、依赖和子进程环境。
6. 确认根因。
7. 实施最小化兼容性修复。
8. 增加或完善对应回归测试。
9. 执行目标测试、相关测试及完整 CI 验证。

独立兼容性修复应使用单独的 fix 分支。

如果修复涉及明显的核心业务逻辑修改，记录问题和修复建议，不自动扩大当前阶段范围。

## 2.5.3 禁止的修复方式

- 删除失败测试。
- 无依据增加 skip。
- 放宽 strong bwrap 安全边界。
- 使用 PRoot 作为未声明的 fallback。
- 修改业务成功判据。
- 捕获错误后直接返回成功。
- 将专项测试通过描述为全仓库测试通过。

### 验收要求

- 具有明确的失败归因及修复证据。
- 目标回归测试得到实际验证。
- CI 结果与源码 SHA 绑定。
- 完整 CI 结果有明确记录。
- 未解决问题具有具体根因或调查进展。
- 历史失败证据得到保留。

外部资源阻塞与内部实现缺陷应分别记录。不能将 BLOCKED 当作 PASS。

---

# Task 2.6：标准化复现入口与最小基线

本阶段不要求完成所有历史实验的完整复现。

重点建立可执行、可迁移、可验证的复现入口。

## Baseline A：Core Software

目标：

- 干净环境安装。
- Schema / IR 验证。
- 核心软件测试。
- Ledger / ArtifactStore。
- Manifest 解析。
- HDF5 基础读写。

不需要 GPU 或 LLM。

优先复用现有 Makefile、测试入口和 CLI。

## Baseline B：Native MuJoCo Production Smoke

参考 PR #57 的 Native Production Smoke。

目标链路：

Native Scene Check
→ Source-bound Factory
→ Production Broker
→ Strong bwrap Isolation
→ Expert Execution
→ Sealed Episode
→ Frozen Judge Evaluation
→ Multi-view State Playback
→ HDF5 Export & Alignment

重点检查：

- SceneGraph。
- Factory Source Pin。
- Configuration Hash。
- Runtime Profile。
- Control Profile。
- Asset / Robot Package Pins。
- Private Task IR。
- Frozen Judge Contract。
- Expert Snapshot。
- Seed Authorization。

未知 Seed、错误 Source Pin 或不满足强隔离的执行必须被拒绝。

优先复用来源一致、版本匹配的固定 Expert 和 Frozen Judge，不进行无必要的 LLM 重新生成。

### 历史对照证据

PR #57 的诊断实验记录包括：

- 25 Actions。
- 26 States。
- 三路相机各 7 Frames。
- Frozen Judge Success。
- HDF5 Alignment Pass。

历史完整 Episode Replay 包括：

- 11,966 States。
- 11,965 Actions。
- 三路相机。
- 显式 1 FPS 采样下每路 100 Frames。
- 完整源状态读回。

上述数据只作为对应历史配置的参考，不作为不同实验配置下必须机械匹配的输出数量。

如原始历史 Episode 可恢复，可执行低成本的 Replay / Export 回归检查；不将其作为额外的大规模任务实验。

### 必须保留的证据边界

- TCP 位移 Smoke 不代表完整抓放任务成功。
- 人工诊断 Expert 不代表 CaP 自动生成成功。
- State Playback 不代表 Action Replay。
- 图像时序与几何对齐不代表视觉可见性验收。
- 复用已有资产不代表全新在线资产获取成功。
- 仿真合成数据不代表 Real-ready 数据。

## Baseline C：Historical Isaac Block Stack Readiness

以 run-1206 及经核实的历史 Commit 为参考。

本阶段负责：

- 整理实际运行源码。
- 恢复环境和依赖线索。
- 核实机器人包、资产、配置和输入产物。
- 整理历史 Expert 与 Judge。
- 准备可执行复现入口。
- 记录预期输出和验收标准。
- 明确无法恢复的依赖及阻塞条件。

不要求在本阶段完成完整历史 Isaac E2E。

如果原始配置或资产无法恢复，不得使用近似配置冒充原实验复现。

如果使用当前代码重新构建 Block Stack，应使用新的实验 ID，作为新的实验基线。

## Baseline D：Current Isaac Minimal Runtime Smoke

在具备必要 GPU、Driver 和 Isaac 环境时执行：

- Isaac 初始化。
- 机器人加载。
- Scene Reset。
- Robot Observe。
- 短程控制。
- 最小 Episode Record。
- 对应数据字段检查。

Isaac RTX 渲染能力单独验证，不将物理仿真通过等同于 RTX 通过。

不要求完整 Block Stack、Judge 重新生成或完整 Agent E2E。

硬件不可用时记录 BLOCKED，并提供实际缺失条件。

## 统一运行记录

所有复现入口必须记录：

- Run ID。
- Git SHA。
- Environment Fingerprint。
- Asset Manifest。
- Artifact Manifest。
- Backend。
- Robot Profile。
- Control Profile。
- Task Configuration。
- Seed。
- 实际执行命令。
- Stage Status。
- Output Artifacts。
- Failure Reason。
- Replay / Export 类型。

每次运行使用独立输出目录，避免覆盖历史结果。

### 验收要求

- Core 基线实际执行。
- Native Production Smoke 实际执行。
- Historical Isaac 的复现资源和运行入口明确。
- Isaac Minimal Smoke 在硬件可用时实际执行。
- 所有实验结论与真实证据一致。

---

# Task 2.7：实验持久化、备份与恢复

针对服务器可能因闲置、到期或资源调整被销毁的问题，建立持久化机制。

## 2.7.1 资源分类

可重新获取资源：

- Git 源码。
- 公共 Python 包。
- 具有明确版本的公开资产。
- 可合法重新下载的模型权重。
- 可重复生成的非关键中间产物。

高优先级持久化资源：

- 实际实验配置。
- Source Snapshot。
- Task Contract。
- Frozen Judge 及其依赖。
- Expert Source。
- SceneGraph。
- Episode ArtifactStore。
- RenderManifest。
- HDF5。
- Run Ledger。
- 失败日志。
- 验收报告。
- 未提交且有研究价值的实验代码。

## 2.7.2 备份恢复工具

支持：

- 生成 Backup Manifest。
- 按递归依赖确定备份文件。
- SHA256 校验。
- 存储容量统计。
- 恢复至新目录。
- Locator Mapping。
- 恢复后依赖闭包检查。
- 检测缺失或损坏产物。
- 备份及恢复过程日志。

受保护的 Judge 必须遵守原角色权限边界。

凭据应通过独立安全机制恢复，不将其写入普通实验备份包。

不得将 Git 仓库视为完整实验数据备份。

不得将唯一副本保存在临时服务器的非持久化目录。

## 2.7.3 实际恢复演练

至少完成一次真实资源包备份与恢复：

1. 选择 Native Smoke 最小实验资源闭包。
2. 生成 Backup Manifest。
3. 将完整资源恢复至新的目录。
4. 验证所有资源 Hash。
5. 验证递归依赖。
6. 验证 ArtifactRef 解析。
7. 验证 Episode 和 HDF5 读取。
8. 使用恢复后的资源启动一次真实 Native Production Smoke。

第 8 项可以直接与 Task 2.6 的 Native Smoke 合并执行，避免重复消耗资源。

验证过程中不得依赖原临时目录中的隐式资源。

条件允许时，在独立环境或不同机器上进行恢复验证；否则明确记录验证范围仅为新目录迁移。

### 验收要求

- 明确哪些资源必须持久化。
- 完成至少一次真实备份和恢复演练。
- 恢复后的资源能够正确解析及实际运行。
- 原始文件未被修改。
- 所有资源身份及 Hash 可追溯。
- 不依赖服务器实例生命周期保存唯一副本。

---

# Task 2.8：双后端公共契约与兼容性检查

对 Isaac Lab 和 Native MuJoCo 当前实现进行接口与数据契约层面的对照。

重点检查：

| 模块 | 检查内容 |
|---|---|
| Scene | SceneGraph、资产及 Runtime Profile |
| Robot API | 能力声明、接口语义、坐标系、单位 |
| Expert | 程序契约、权限、执行预算 |
| Simulation | Reset、Step、Physics Clock |
| Observation | Robot State、Object State、Measured Feedback |
| Action | 控制模式、命令格式、单位 |
| Contact | 接触语义及字段可用性 |
| Episode | Schema、时间戳、Provenance |
| Camera | Identity、Extrinsics、Frame Mapping |
| Judge | Observation Contract、Source Binding |
| HDF5 | 字段、数据类型、采样与 Action Interval |

明确区分：

- 共享业务协议。
- 后端专属实现。
- 实际能力差异。
- 尚未实现的接口。
- 不同后端之间的潜在语义不一致。

本阶段执行静态接口检查，以及基于现有最小 Smoke 产物的数据契约检查。

不要求两个仿真器产生完全一致的物理轨迹。

不新增完整的跨后端物理对照实验。

不实施 Robot API、Agent Harness 或仿真后端的架构重构。

同时检查部署配置是否保留 Agent Runtime 可替换性，避免新增对 Codex 或其他单一 Agent 的业务层硬依赖。

### 验收要求

- 形成双后端公共契约对照矩阵。
- 关键语义差异具有源码或运行证据。
- 未支持能力得到明确声明。
- 静态检查与动态验证结果分别记录。
- 不将单后端通过推断为双后端兼容。

---

# Task 2.9：中断恢复与重复执行保护

检查本阶段新增或扩展的部署、预检、资源恢复和实验启动工具。

重点验证：

1. 安装中断后是否能够安全继续或重新执行。
2. 重复安装是否会破坏正常环境。
3. 重复预检是否产生不必要副作用。
4. 资源恢复中断后是否会遗留被误认为完整的产物。
5. 已存在输出目录时是否会意外覆盖历史结果。
6. 已完成阶段是否可以安全复用。
7. 不完整产物是否会被误判为完成。
8. 中断后是否存在重复提交付费模型请求的风险。
9. 缓存资源是否具有完整性检查。
10. 失败任务是否具有明确退出码和诊断信息。

优先使用低成本测试及故障注入验证。

模型调用重复保护可以使用不产生费用的测试替身进行验证，但必须标明证据类型。

本阶段只验证基础设施层面的恢复行为，不重构现有 Orchestrator 的任务级 Recovery 机制。

### 验收要求

- 安装和检查工具可安全重复执行。
- 至少完成一次实际中断恢复或故障注入验证。
- 不完整产物不会被当作已完成结果。
- 历史输出不会被覆盖。
- 未经授权不会重复发送付费模型请求。
- 不能恢复的行为得到明确记录。

---

## 4. 复现与证据分类

所有实验报告必须明确区分以下类型：

### 环境及输入保真度

- Exact Reproduction：关键源码、配置、资产、环境和输入经过核实并保持一致。
- Approximate Reproduction：存在明确记录的环境、版本或资源差异。

### 实验执行范围

- Static Verification：仅进行静态代码或配置检查。
- Software Regression：执行软件回归测试。
- Smoke Test：验证基础运行能力。
- Frozen-artifact Reproduction：复用冻结的 Scene、Expert、Judge 等产物。
- Full Agent E2E：重新执行完整的 Agent 生成及任务执行流程。

两类标签可以组合使用，不视为互斥分类。

例如，某次实验可以同时属于 Approximate Reproduction 和 Frozen-artifact Smoke Test。

本阶段不得将：

- 软件测试通过描述为真实仿真成功。
- Fixture 描述为 Production。
- Smoke 描述为完整任务验收。
- State Playback 描述为 Action Replay。
- HDF5 对齐描述为视觉质量通过。
- 历史证据描述为当前代码的运行结果。

---

## 5. 建议交付结构

优先遵循当前仓库目录规范。

以下仅为建议结构，不要求机械复制。

```text
reproduction/
  README.md
  profiles/
    core/
    native-mujoco/
    isaac-lab/
    isaac-rtx/
  manifests/
    environment.schema.json
    assets.schema.json
    artifacts.schema.json
    deployment.example.json
  baselines/
    core/
    native-smoke/
    historical-run-1206/
    isaac-smoke/
  scripts/
    install
    preflight
    collect-environment
    verify-assets
    reproduce-smoke
    backup
    restore
```

第二阶段报告：

```text
docs/reproduction/
  00-summary.md
  01-baseline-and-version.md
  02-environment-profiles.md
  03-assets-and-storage.md
  04-deployment-and-preflight.md
  05-ci-regression.md
  06-reproduction-entrypoints.md
  07-backup-and-restore.md
  08-backend-compatibility.md
  09-recovery-and-idempotency.md
  10-acceptance-report.md
```

允许根据现有架构合理调整目录和命名。

优先扩展现有工具和 Schema，不维护两套职责重复的工具链。

所有文档中的命令、脚本、配置字段必须对应真实实现。

不得用尚未实现的伪命令作为可执行交付。

实验大文件及机器专属 Manifest 应保存至明确授权的持久化位置，Git 中只保存适合版本管理的代码、Schema、模板和经过脱敏的证据索引。

---

## 6. 阶段执行顺序

按照以下依赖顺序推进：

1. 固定代码基线及工作区。
2. 保护历史实验并整理资源闭包。
3. 建立资源定位与迁移机制。
4. 标准化运行环境。
5. 调查 CI 与环境兼容性问题。
6. 实现分级预检。
7. 建立标准化复现入口。
8. 完成资源备份与恢复演练。
9. 使用恢复后的资源执行 Native Production Smoke。
10. 在条件允许时执行 Isaac Minimal Smoke。
11. 检查双后端公共契约。
12. 验证中断恢复与重复执行保护。
13. 完成阶段验收。

环境建设、资源整理和 CI 调查可在依赖满足后并行，但必须使用独立工作区及环境，避免相互污染。

遇到外部资源不可用时，记录 BLOCKED，并继续其他不依赖该资源的任务。

不得因单个 Isaac GPU 环境不可用而停止全部基础设施工作。

---

## 7. 最终验收矩阵

| ID | 验收项目 | 要求 |
|---|---|---|
| G01 | 代码基线 | 完整 SHA、版本关系、工作区状态明确 |
| G02 | 环境隔离 | Core、Native、Isaac Lab、RTX Profile 明确管理 |
| G03 | 干净环境安装 | Core 和 Native 完成实际安装验证 |
| G04 | 环境清单 | 精确版本、解释器和系统依赖可追溯 |
| G05 | 资产闭包 | Native 基线递归依赖完整、Hash 正确 |
| G06 | 路径可迁移 | 新资源根目录不依赖旧临时目录 |
| G07 | 环境预检 | 分级检测、JSON 输出、故障诊断 |
| G08 | CI 回归 | 根因、目标测试及完整 CI 结果有记录 |
| G09 | Native Smoke | 在新环境完成真实最小生产链路 |
| G10 | HDF5 验证 | Episode、相机流、时间及动作区间对齐 |
| G11 | 备份恢复 | 实际恢复资源并验证可运行性 |
| G12 | 历史复现准备 | run-1206 资源、入口及缺失项明确 |
| G13 | 文档 | 安装、检查、运行、诊断及恢复流程完整 |
| G14 | 安全与完整性 | 无凭据泄漏、历史数据覆盖或权限降级 |
| G15 | Backend Contract | 双后端公共契约及能力差异有证据 |
| G16 | Idempotency & Recovery | 重复执行、中断恢复及防覆盖能力验证 |
| G17 | Isaac Minimal Smoke | 硬件可用时完成 Isaac 最小运行验证 |

每个验收项必须提供：

- 实际状态。
- 使用的源码版本。
- 执行环境。
- 命令或测试入口。
- 实际证据路径。
- 失败或阻塞原因。
- 剩余限制。
- 后续建议。

阶段验收状态统一为：

`PASS / PARTIAL / FAIL / BLOCKED / NOT EXECUTED / NOT IMPLEMENTED`

不得使用“代码已经实现”代替实际运行验证。

---

## 8. Readiness 评估及完成条件

最终分别给出以下四个维度的准备度。

### Infrastructure Readiness

主要依据：

G01–G08、G11、G13、G14、G16。

判断部署、资源迁移、预检、CI 和恢复基础设施是否具备实际使用条件。

### Native MuJoCo Readiness

主要依据：

对应环境 Profile、G05、G07、G09–G11、G14、G15。

判断是否能够在新环境和迁移后的资源目录中完成真实 Native Production Smoke。

### Isaac Lab / RTX Readiness

分别记录 Isaac Lab 物理运行能力和 Isaac RTX 渲染能力。

主要依据：

对应环境 Profile、G07、G15、G17 及独立 RTX 验证证据。

不能将 Isaac 初始化成功视为完整物理任务成功，也不能将 Isaac Lab 可用等同于 RTX 可用。

### Historical Reproduction Readiness

主要依据：

G01、G04–G06、G11、G12。

判断历史 run-1206 的源码、环境、资产和实验输入是否具备完整恢复条件。

准备度状态统一为：

- READY：必要条件已通过实际验证。
- CONDITIONAL：具有明确、有限的外部前置条件或待补验证。
- NOT READY：必要内部能力失败、缺失或无法满足要求。

不得将不同维度合并为一个笼统 PASS。

### 阶段核心完成条件

Phase 2 应以以下成果为核心：

1. Core 和 Native 的干净环境安装完成实际验证。
2. Native Smoke 的完整资源闭包得到恢复及校验。
3. 使用恢复后的资源完成真实 Native Production Smoke。
4. Episode、Frozen Judge、State Playback 和 HDF5 对齐具有实际证据。
5. 基础设施工具能够安全重复执行及处理中断。
6. CI 兼容性问题得到处理，或具有明确、可复查的未解决原因。
7. G01–G17 验收矩阵和完整使用文档已经交付。
8. 未发生历史数据损坏、权限降级或证据替换。

外部硬件或历史资源阻塞可以导致对应 Readiness 为 CONDITIONAL 或 NOT READY，但不应阻止其他独立任务完成。

如果 Core、Native 最小生产链路、资源恢复或必要安全边界仍存在内部失败，则不能宣称 Phase 2 核心目标已经达成。

允许在资源确实不足或需要用户决策时结束当前执行并交付阻塞报告，但必须明确区分“当前任务执行结束”和“阶段验收通过”。

---

## 9. 最终汇报要求

完成后提交：

`docs/reproduction/10-acceptance-report.md`

报告包含：

1. Executive Summary。
2. 当前代码版本、分支和 PR 状态。
3. 各 Runtime Profile 的安装及验证结果。
4. 环境配置及精确版本清单。
5. CI 失败归因、修复及回归结果。
6. 资产闭包及路径迁移结果。
7. Native Production Smoke 实际执行证据。
8. Isaac Lab / RTX 最小运行验证情况。
9. HDF5、Episode 和多相机数据对齐结果。
10. 双后端公共契约检查结果。
11. 备份恢复演练结果。
12. 中断恢复与重复执行验证。
13. G01–G17 逐项验收矩阵。
14. 四项 Readiness 独立评估。
15. 尚未解决的问题及阻塞条件。
16. 新增、修改文件和 Git 状态。
17. 第三阶段需要的硬件、服务器、资产和实验资源。

同时提供从一台符合要求的新服务器出发的可执行部署路径：

Environment Install
→ Asset Restore
→ Deployment Binding
→ Preflight
→ Baseline Smoke
→ Data Verification
→ Evidence Report

如果未在独立服务器上实际执行该流程，必须明确记录验证范围，不得宣称已经完成跨服务器复现。

所有重要结论必须有实际日志、测试输出或产物证据。

---

## 10. 阶段停止条件与后续边界

Phase 2 完成后停止，等待用户审核。

以下工作留到 Phase 3：

- 完整历史 Isaac Lab E2E 复现。
- 当前 Isaac Lab 完整任务回归。
- Native MuJoCo 完整抓取放置任务。
- 新任务实验基线。
- CaP 自动生成 Expert。
- 多 Seed 稳定性验证。
- Action Replay。
- 完整数据质量与视觉验收。
- 正式控制器及 Agent 能力评估。

以下工作留到 Phase 4：

- Data Collection Pipeline 精简。
- 批量 Rollout 优化。
- Domain Randomization。
- 数据采集吞吐量优化。
- 减少不必要的 Agent 和 Judge 生成调用。
- 数据质量控制及交付流程优化。

以下工作留到 Phase 5：

- Unified Agent Harness。
- Pluggable Agent Runtime。
- Codex / HexaShell / Claude Code Adapter。
- Common Capability API。
- 统一权限与 Sandbox 抽象。
- Scene / CaP / Judge 工作流适配。
- Skill Composition 和跨后端研究。

本阶段不要求解决所有机器人控制和任务能力问题。

Phase 2 最重要的成果是可运行、可验证、可迁移、可恢复的复现基础设施，而不是新增功能数量。

严格按照当前阶段边界执行，不自动扩大任务范围。