# DataFarm Lite 项目现状：执行摘要

> Historical Phase1 snapshot, not a current status certificate. This public derivative redacts deployment locators only; original bytes remain private. See [integration status and provenance](current-integration-status.md) and [public copy hashes](public-provenance.json).

## 1. 结论

**项目具备源绑定的仿真框架与局部可复核基线；尚不能声称原盘子任务端到端通过、所有环境可复现或native PR可合并。**

本次目标完成的是：清理指定旧patch/worktree、image/HDF5迁移PR、native通用入口/broker/回放/投影/HDF5及回归迁移PR，以及只读审计和统一Harness**设计文档**。没有在审计阶段开发重构、引入HexaShell、安装或重新跑实验。

- image PR [#56](https://github.com/Marcoskk7/datafarm-lite/pull/56) 已合并；远程 main **`f15ef507bf2a23aaaee2fa51dbe546b0a283ff86`**（只读GitHub API核验）。
- native PR [#57](https://github.com/Marcoskk7/datafarm-lite/pull/57) 已提交为草稿，head **`d8564f7c025480bd22abe5abe8cf3a3eead91752`**；**CI失败，不建议当前合并**。代码独立review原5P1闭合不覆盖后来的CI结果。
- 审计checkout：`${WORKSPACE_ROOT}\datafarm-native-integration`；文档未commit/push。
- 原C盘聊天checkout仍clean detached `895b0f3…`；本地名为main的分支是另一旧分叉 `fbe14b4…`，不是实时远程main。
- 全部输出为**仿真合成数据，not real-ready**。

## 2. 分阶段状态

| 事项 | 当前结果 | 证据与边界 |
|---|---|---|
| 旧Judge/惯性patch | 完成指定scope | 六项tracked变更先归档再恢复；39历史untracked保留；不整包旧补丁合入 |
| 指名旧docs/Judge worktree | 已删除 | `datafarm-docs-quick-check`、`datafarm-fix-judge-review-contract` 本次Test-Path=false |
| 扩展中间目录清理 | PARTIAL | `datafarm-local-debug`/`datafarm-gripper-margin` NTFS ACL残留；旧资产source_root还依赖其中路径，不能无条件删；Git DB和bundle保留 |
| image/HDF5迁移 | PR完成且merged | #56；nearclip严格校验软件迁移，真实RTX图像验收不由此保证 |
| native完整入口/broker/回放/对齐 | 实现、局部验收、PR已交付 | 当前20filediff；258相关tests+16subtests历史pass、真实local bwrap/MuJoCo/EGL smoke；跨CI失败保留 |
| 实际production接口链 | PASS（限定接口） | measured TCP diagnostic，25actions26states，Judge success；不是CaP盘子策略或5seed基准 |
| native同源渲染/HDF5对齐 | PASS（限定数据流） | 3views×7frames；已有11966states完整历史replay×100frames/view；当前hash/数组/refs再读核验 |
| wrist可见性 | 未接受 | 实际图像大范围housing遮挡；alignment≠visibility |
| Action Replay | UNVERIFIED | state playback verified不等于动作再次执行一致 |
| 原盘子入打开抽屉 | 未新验收 | 不用方块/TCP diagnostic替代；在线资产/5seed/1秒稳定原任务不在本轮通过证据 |
| 只读项目审计 | 已形成完整台账 | 本目录00–08、manifest及原始只读证据；所有缺口UNKNOWN/OPEN明确 |
| Unified Agent Harness | 设计完成 | 不实施Common Runtime/API/Sandbox重构，不引入HexaShell |

## 3. 可信实验基线

### A. run-1206：历史完整链、单acceptseed

`be550e33d9aac01de7baed026149c12557f5d2d0`；`verification/e2e-block-stack-20261202/README.md:508–566`记录clean archive、dev→independent Judge freeze→accept→render→HDF5→gate PASS，accept7718states，8videos，每1930frames，64.3s。

**历史报告PASS，不是本次原数据全部复核**。原lab30卷/store当前UNKNOWN；没有证明action replay或多seed成功率，dev为MVP auto label。不能向当前main继承通过状态。

### B. 当前native production接口 smoke

实际运行源码 `8649c679ebb51d286ba23c59a8e59ae6d46e5c62`，当前head最后只补文档。场景check5/5IK、forbidden0、penetration3e-6m。真实模型author/reviewer complete、distinct sessions、Compiler freeze。真实broker→strongbwrap→Episode→frozenJudge→EGL→HDF5：success。前面init/IK/jointlimit失败均保留。

**当前可复核 raw**：production Episode/HDF5 hash匹配，11source modules字节匹配；26states/25actions、3流各7frames，timestamps/intervals/长度与camera refs精确。独立model会话有receipt，但same-UID filesystem隔离不是已证明事实，且case覆盖不是所有极端任务质量。

### C. native历史完整状态回放

历史source `f7a8e8c169285da42c7594e2c9ff92476f1b9abed3c3f7bf55db858e459a73d2`，11966states11965actions。final-source1fps三视角各100frames，全部source states验证的已有RenderManifest；本次仅只读核HDF5。没有截改source trajectory，但每controlstep不都有image，尾段视觉coverage另验。

### D. 软件测试与CI

- related local suite历史 **258passed+16subtests**；HDF5补测11passed。日志未自带完整cmd/source指纹，需与source-pin/evidence联合解释。
- full-suite旧日志 **19failed/1433passed/19skipped/34errors**；Git-fixed长测 **2failed/95passed/2errors**，不全绿，不再等待旧terminalsession。
- #57最新GitHub Python3.11：**1failed/1570passed/47skipped/161subtests**，`native_scene_broker…[True]`→`SCENE_EXPERT_PROTOCOL_ERROR`。bwrap probe通过但worker失败，root cause UNKNOWN。

## 4. 最影响复现的九项问题

| 优先级 / 状态 | 问题 | 下一步建议，当前未实施 |
|---|---|---|
| P0 / OPEN | #57 native strong broker CI失败 | 同Ubuntu/Python3.11最小node，保留workerstderr/mounts/interpreter/IPC；先定位再合并 |
| P0 / UNKNOWN | run1206旧服务器卷与原产物闭包 | 确认当前授权实例与挂载，不连旧SSH；从存活backup取得原config/store |
| P0 / OPEN | source locator仍依赖旧local-debug资产，NTFS清理残留 | 先完整复制闭包/hash验，后新的scoped授权清理，保护Git DB |
| P0 / UNKNOWN | AIRBOT许可、package版本和再取得条件 | 从合法来源完整license/package/membermanifest，不以项目MIT代替资产许可 |
| P1 / OPEN | native wrist图像housing遮挡 | 光学/几何诊断与任务可见性验收；不隐藏接触几何/改原actions |
| P1 / BLOCKED或UNKNOWN | 新机Isaac/RTX完整环境、版本与扩展组合 | targetmachine metadata+startup+同源场景/render验证，不能借EGL成功 |
| P1 / OPEN | legacy real-episode指令与YAML fork冲突 | 后续单独协调authority catalog；审计不修改 |
| P1 / UNKNOWN | CLI/Gateway/600s/output预算的全层一致性 | 当前deployment逐层receipt；HTTP200也可terminalfail，不能笼统“500已修复” |
| P2 / UNVERIFIED | CaP原任务能力、actionreplay与多seed基准 | 新batch新独立seed，framework/dataflow与quality分列 |

详尽17类问题见`06-known-issues.md`。临时speedpolicy/nearclip/换backend不是永久修复；costunknown不是0。

## 5. 环境资产与复现准备度

本地WSL原生MuJoCo/EGL、CPU解释器、FFmpeg及E盘部分资产/data均已有证据；Windows基础Python与Linuxworker不能互换。当前GPU为RTX4060 Laptop 8GB，已有Sim6.2 checker因不足10GB失败，另有DLL加载/空RGB历史失败。WSL Isaac Pillow13超出core `<13`，相关环境缺多个workflow发行版；当前外部gateway `WAIT_LIMIT=900`，run relay/child为590/600，**没有证据证明全层600s一致**。新服务器GPU、Isaac/RTX扩展、旧持久卷与assetlicense闭包尚需确认。没有根级全环境lock/container；上游trainer锁不能用于fork仿真环境。

结论：**native接口级有条件可复现；run1206原样及Isaac/RTX/盘子能力全链复现资料尚不充分**。先解决source/resource/CI闭包，再建立新machinebaseline，不提前装依赖或重跑旧目录。

## 6. 后续任务与设计边界

1. 保存source/store/asset/robot闭包，确认license与旧卷。
2. 新授权开发任务处理#57CI最小失败，固定源码复测后再合并；不在本审计修复。
3. 一致Linux依赖manifest+samebackendcanary，独立任务/图像/admission评审。
4. 原盘子CaP新评估，单独报能力维度，不以Judge绝对完美作为框架连通门槛。
5. 之后才评审统一Runtime facade；必须保留roleworkflow、freshReviewer、hiddenholdout、trustedHost/guest隔离，不引入HexaShell到当前阶段。

## 7. 导航与修改检查

- [Git与版本](01-git-and-version-inventory.md)
- [架构与入口](02-project-architecture.md)
- [实验台账](03-experiment-ledger.md)
- [环境](04-environment-inventory.md)
- [资产与数据](05-assets-and-data-inventory.md)
- [Known Issues](06-known-issues.md)
- [证据与最小复现命令](07-evidence-index.md)
- [复现准备度](08-reproduction-readiness.md)
- [统一Harness设计](unified-agent-harness-architecture-proposal.md)

`audit-manifest.json`记录source pin、开始/结束源码摘要、允许/禁止操作和documenthash；原始证据JSON/log均仅新增本目录。最终`git status --short`应仅显示`?? docs/project-audit/`，tracked `git diff --stat/name-only`空，原工作区改动保留；实际终态见`final-checks.json`。审计文档不提交、不推送。
