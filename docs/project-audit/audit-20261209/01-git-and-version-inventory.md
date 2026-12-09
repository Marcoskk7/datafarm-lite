# Git 与版本盘点

> Historical Phase1 snapshot, not a current status certificate. This public derivative redacts deployment locators only; original bytes remain private. See [integration status and provenance](current-integration-status.md) and [public copy hashes](public-provenance.json).

## 1. 本次审计边界与四个不同的“当前版本”

审计对象：`${WORKSPACE_ROOT}\datafarm-native-integration`。审计进入后只读源码与现有证据，只新增本目录文档；没有切分支、提交、推送或运行实验。

| 名称 | 完整 Commit SHA | 事实与用途 |
|---|---|---|
| run-1206 执行源码 | `be550e33d9aac01de7baed026149c12557f5d2d0` | Git 对象存在；历史实验 README 明确使用 `git archive be550e3` 的 `repo-be550e3`，不是后续分支 head |
| 此前 main 线索 | `69919756657c0071f1d627a4e304c0c25a5865f1` | Git 对象存在，#54 merge；已不是最新 main |
| 远程 main（GitHub 只读 API 核验） | `f15ef507bf2a23aaaee2fa51dbe546b0a283ff86` | 与 cached `origin/main` 一致，含 #56；没有把本地 main 当远程 main |
| 本地 `main` 分支 | `fbe14b4d1a11efc0e11e7d11e76bb43ef2cc44f8` | 相对 origin/main **ahead 2 / behind 39**；两个本地提交为 `9e59760e18ce3a58c04e8f5b2249488d5f48a848`、`fbe14b4…`，不能用它声称“最新 main” |
| 本审计 checkout | `d8564f7c025480bd22abe5abe8cf3a3eead91752` | `feat/native-mujoco-replay-admission`；origin/main ahead 3 / behind 0；已推送的 #57 head |
| 原聊天 C 盘 checkout | `895b0f36811baa88e253ad26bed0419aba2d90aa` | clean detached HEAD，保留未更新；不是本审计源码基线 |

证据：`git-evidence.json` 保存 `rev-list`、80 个近期 Commit、40 个本地分支、worktree、GitHub API 与 PR 清单的原始只读输出；`audit-manifest.json` 保存开始时版本及源码字节摘要。run-1206：`verification/e2e-block-stack-20261202/README.md` 的 “Judge freeze and first full chain to gate” 章节（约 508–566 行）。

## 2. 版本关系与实验可比性

```text
be550e3 (run-1206)
  └── 49 个后继提交 ── 6991975 (#54)
       └── 14 个后继提交 ── f15ef50 (远程 main，#56)
            └── native PR 分支：38542e7 → 8649c67 merge main → d8564f7 docs
```

`be550e3...6991975 = 0/49`，`6991975...origin/main = 0/14`，均为祖先关系。Commit 数包括 merge，不是功能数。

- run-1206 → 6991975：**93 个路径，3701 insertions / 447 deletions**。涉及机器人安装/TCP/mimic、source geometry/solver measurements、Judge 输入与独立 cases、Episode/source binding、PRoot/handoff、stage invalidation、批次 cost 等，足以影响物理结果、评估可用性、准入和恢复。
- 6991975 → f15ef50：**20 个路径，632 insertions / 55 deletions**，包含 CaP 精确输出 envelope、e2e preflight/重跑授权、seed-leak/handoff trust、near clipping。不是摘要早期所称的 13 files：后加入 #56 后本次实际是 20。
- main → #57：**20 个路径，2102 insertions / 43 deletions**（包含最后 docs commit）；native factory/broker clock/readback/multiview/HDF5 与回归。独立 review 对前一个 runtime head 检查 19 files；最后文档差异使最终数量 20，不矛盾。

**不能把 run-1206 的 PASS 自动迁到这些新版本。** 当前 smoke 执行源码 `8649c679ebb51d286ba23c59a8e59ae6d46e5c62`；当前 head `d8564f7` 仅补文档。`source-pin-readback.json` 重新核验成功 Episode 11 个 source modules，全部与本 checkout 字节一致。

## 3. 重要 PR 与合并状态

- #39 图像 HDF5 基础、#40 native scene、#42 mimic targets、#48 frozen scene/runtime composition、#49 run-1206、#50–#55 后续修复均已 MERGED；详见 `git-evidence.json` GitHub 原始清单。
- [#56](https://github.com/Marcoskk7/datafarm-lite/pull/56) `feat(render): migrate image/HDF5 WIP per-view RTX clipping`：MERGED，merge SHA `f15ef50…`。这仅完成软件迁移，不证明本机 RTX 图像验收。
- [#57](https://github.com/Marcoskk7/datafarm-lite/pull/57) `feat(mujoco): source-bound broker capture, generic replay and aligned HDF5`：OPEN、draft，head `d8564f7…`；无代码 merge conflict **不等于可合并**。远程 test CI **失败**：1 failed /1570 passed /47 skipped /161 subtests，见 `pr57-ci-failure.log`，失败 native strong broker fixture，`SCENE_EXPERT_PROTOCOL_ERROR`。审计只记录、不修复。此项应先诊断再建议合并。
- #47 已 CLOSED、未 merge，由 #48 接替，不能把 closed 等同 merged。

## 4. 工作区与清理结果

- native 审计 checkout 开始时 tracked/untracked 均 clean；manifest 的 baseline_status 空。审计文档未提交、不会进入 #57 已推送提交。
- E 盘 `datafarm-lite` 主工作副本仍在 `fix/acceptance-source-and-judge-contracts`/`55f0e6553f3c0b9e9c9f92d6ddeedde10d64084a`，39 个历史未跟踪测试/诊断 JSON 保留；六项过时 tracked 修改已先归档再 scoped restore。审计期间不动它们。
- 用户点名的 `datafarm-docs-quick-check` 与 `datafarm-fix-judge-review-contract` 已删除；本次 `Test-Path` 再确认 false。旧分支名仍在 Git history 不等于文件夹仍存在。
- 更大清理记录里 `datafarm-local-debug` 和 `datafarm-gripper-margin` 有 NTFS ACL 拒绝残留：**未完全清理，不报全清**。管理员脚本只准备、未执行。旧 asset source_root 仍引用 local-debug 下文件，后续清理还须先做资产闭包迁移，不能见到名称旧就删。
- 共享 `${WORKSPACE_ROOT}/datafarm-lite/.git` 必须保留；`datafarm-runtime-20261208/cleanup-20261208/legacy-common.git` 及 `local-debug-all-refs.bundle` 必须保留，image/wrist/native 历史 worktree 依赖旧 common DB。
- C 盘 b-scene-episode/WIP 已提交的历史快照保留；不能把不同 patch SHA 自动认定新增能力。清理 report 的逐文件等价分析表明旧 Judge/惯性/native 核心已被更一般 main 实现取代。

证据：`${WORKSPACE_ROOT}/datafarm-runtime-20261208/cleanup-20261208/REPORT.md`、`cleanup-verification.json`、`datafarm-lite-authorized-cleanup-final.patch`、`native-cherry-pick-comparison.json`、`scene-wip-content-comparison.txt`。报告为累计进度，早期“尚未完成”由本审计最终状态补充，不覆写原报告。

## 5. 本地分支逐条盘点

下表 counts 为 **branch 独有 / origin/main 独有**，祖先=yes 只证明 Git 关系。非祖先分支可能是已等价移植/不同 cherry-pick，不是应直接合入或可直接删除的判据。此审计不删除任何 branch/worktree。

| 本地分支 | 完整 SHA | counts | tip 已为 main 祖先 |
|---|---|---:|---|
| `docs/B-robot-docs` | `18e35b18a1307d87f1d515dec882f28c7a86ec37` | 0 / 235 | yes |
| `docs/fork-quick-check` | `1505d70324b1b58bf825c5bed50f24fc24b24b84` | 1 / 118 | no |
| `feat/B-action-replay` | `6b4da123cffab75253b7c57f8f98b724ffbbfd5e` | 5 / 216 | no |
| `feat/B-episode-state-runtime` | `d145b6726af59722cd3dcd138659fd081c3f05a7` | 0 / 188 | yes |
| `feat/B-fyp-gateway` | `9d8b0550cc44e52c323256b51d27a9567232c0bf` | 0 / 216 | yes |
| `feat/B-judge-episode-contract` | `a916f95251a8a44586b63512a00ab8954e933e47` | 11 / 216 | no |
| `feat/B-judge-generation` | `2c8d3e4038d267403a023475c520132129141a26` | 3 / 232 | no |
| `feat/B-judge-runtime` | `6009a9ca75649b19eb4c2d75e6f493a464045665` | 0 / 224 | yes |
| `feat/B-proot-runtime` | `c3c6de582bca07b7f5985a3163600f76940ac5b3` | 0 / 231 | yes |
| `feat/B-request-task-plan` | `daffb54693a6bb3b4cfb13d1538c00d4a0a8c584` | 0 / 230 | yes |
| `feat/B-scene-episode` | `cfc570d9c21665e4fce4ffb5d002b48f4ff9f20d` | 0 / 221 | yes |
| `feat/B-scene-harness` | `cba5b0b497b09a74579332b6e3e11a18026049de` | 2 / 220 | no |
| `feat/B-scene-proot` | `cba90c054b9d4904ac8cdfa31530e1bcabefbafd` | 13 / 216 | no |
| `feat/B-task-identifiers` | `adaa8c6a5130f6c4bf9f1e283eb93e795c074056` | 0 / 231 | yes |
| `feat/B-tcp-ik-control` | `6c271bb19a57f9c49ba7b50b24a762c5d617be2a` | 0 / 225 | yes |
| `feat/aspire-cap-repair` | `f937fc8d10db0453236a644816a4de256ae97adc` | 0 / 271 | yes |
| `feat/b-control` | `375aa53b492c9f661289a8bd1d59b75aa2210c1c` | 2 / 259 | no |
| `feat/judge-observations` | `baba79d240fe8dee8f870f2d29fe7537ea5c1177` | 0 / 15 | yes |
| `feat/native-mujoco-replay-admission` | `d8564f7c025480bd22abe5abe8cf3a3eead91752` | 3 / 0 | no |
| `fix/B-adapter-contract` | `ac9e7a40f30cf781d4dbb2a0567f34c8bfc9e29f` | 0 / 229 | yes |
| `fix/B-cap-decision-schema` | `049dfa2778521a22cbd069e4e44ccde8938c1502` | 0 / 226 | yes |
| `fix/B-contract-tests` | `8989ab7e6215750619665ea85460404184aa36f2` | 2 / 187 | no |
| `fix/B-current-contract-tests` | `99e7115ad448e990647c48722273dde75df6ae41` | 0 / 181 | yes |
| `fix/B-harness-template` | `0a76310b83dd57cce182e788974e249fcac52ac0` | 0 / 220 | yes |
| `fix/B-judge-and-quick-check` | `1d17b6a61b82c7340efd9e637d500b120f41bcc2` | 0 / 116 | yes |
| `fix/B-judge-review-contract` | `766bee5d0f415ff640bf17a0f2c3bf0fc69368a6` | 5 / 232 | no |
| `fix/acceptance-regressions` | `253f9f3fc28b5224bf1fcf1b5293a898ee4ae95d` | 0 / 84 | yes |
| `fix/acceptance-source-and-judge-contracts` | `55f0e6553f3c0b9e9c9f92d6ddeedde10d64084a` | 4 / 232 | no |
| `fix/cap-output-contract` | `a8b604c907e8970a2b17d461d30b66006766fb92` | 0 / 13 | yes |
| `fix/judge-observation-dataflow-v1` | `3d74c53822e8e682915afa60358ab8069b94abce` | 9 / 36 | no |
| `fix/judge-runtime-scene-composition` | `96d3ff2c2c76a98f5d0f82a2285fcf148b37af86` | 0 / 78 | yes |
| `fix/kernel-portable-host` | `e008d9f5d67e8a124d52aec96331b6f4eb63c893` | 0 / 228 | yes |
| `fix/pr42-passive-mimic-chain` | `5b1d6f0efb42a306e95add492abeb255dbf8577f` | 0 / 80 | yes |
| `fix/render-per-view-clipping` | `8b9e0a9d5143ddfb93420537960481a422fa71af` | 0 / 1 | yes |
| `main` | `fbe14b4d1a11efc0e11e7d11e76bb43ef2cc44f8` | 2 / 39 | no |
| `refactor/B-codex-structured-call` | `399025c4167a42d6d90b1b247c278e2d6c602956` | 0 / 235 | yes |
| `refactor/B-episode-runtime` | `b2619257239bdc5c8b03be9c23a402ee682b2970` | 14 / 216 | no |
| `refactor/B-runtime-integration` | `60056c31bd361f68a31d33f74f53e3fbb22ad390` | 0 / 222 | yes |
| `refactor/B-scene-integration` | `c0811c52cfaf69304ebdf73fe76c2eb1bfa29513` | 0 / 217 | yes |
| `wip/scene-harness-local` | `1329580e16119bac69ff5587b658893cb4e65f48` | 3 / 220 | no |

## 6. 新服务器基线建议（设计建议，未执行）

保留两个独立 pin：历史复现用 be550e3；新框架用远程 main f15ef50 或未来完成 CI 的 #57 合并 SHA。不要强制把旧实验在新代码上的重新执行称为原实验复现。先声明复现层级（历史文档复核、旧源重跑、新能力测试），再生成新 run 目录；保留原 Episode/contract/freeze/asset 字节。当前没有替用户合并 PR 或重置 main。
