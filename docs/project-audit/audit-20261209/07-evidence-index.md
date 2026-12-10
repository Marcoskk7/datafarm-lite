# 证据索引、可信度和读取方法

> Historical Phase1 snapshot, not a current status certificate. This public derivative redacts deployment locators only; original bytes remain private. See [integration status and provenance](current-integration-status.md) and [public copy hashes](public-provenance.json).

## 证据等级

1. **当前原始字节复核**：直接读取当前已有 Episode/HDF5/RenderManifest/执行 receipt，重新计算 hash 或数组关系；不是新实验。
2. **历史实际记录**：原日志、报告、manifest 表示当时执行过；未重新运行，不自动证实当前硬件或旧卷仍存在。
3. **软件/接口证据**：tests/fixture/API smoke；不能提升为 GPU E2E、任务能力或视觉验收。
4. **仓库声明/源码事实**：功能入口和依赖定义；不证明运行成功。
5. **推断/UNKNOWN**：明确列出，不能用于认证。

审计日期是北京时间 2026-12-09。日志 UTC `2026-12-08T17:…Z` 与本地 `2026-12-09T01:…+08:00` 正常对应，不把跨日误判时钟漂移。

## 仓库内关键证据

| 主题 | 文件/位置 | 口径 |
|---|---|---|
| fork scope | `AGENTS.md`；`README.md:3–12, 183–190` | 仿真合成，not real-ready；README 的 native 限制尚未更新 #57 状态 |
| 版本/PR | `git-evidence.json` | 当前 Git/只读 GitHub API；80 Commit、40 local branches、PR merge 状态 |
| 源码未变基线 | `audit-manifest.json` | tracked 文件字节摘要、branch/head、audit 外 baseline status |
| e2e-runner | `verification/e2e-runner-20261202/README.md` | fake-stage/CPU，不是GPU完整实验 |
| shared | `verification/e2e-shared-20261202/README.md` | 组件partial和负例拒绝 |
| block stack/run1206 | `verification/e2e-block-stack-20261202/README.md:508–566` | 历史 clean be550e3、单acceptseed、gate PASS记录；raw旧服务器UNKNOWN |
| Robot/semantics | `verification/robot-binding-20261114/`；`robot-model-semantics-20261114/` | 模型/绑定接口与局部验证 |
| Scene隔离 | `verification/scene-author-sandbox-20261117/README.md:108–138`、`check.json` | 两次GPU物理检查已执行但失败（61.922mm穿透）；完整任务Episode/Judge/Gate未执行；PRoot weak |
| Isaac Render | `verification/render-isaac-20261117/` | 历史partial；不可映射native EGL成功 |
| A-Line | `verification/a-line/` | 场景范围结果与跳过测试分别记录 |
| Server CaP | `verification/server-cap-state-20261114/` | 5模型调用/9物理round/1holdout等历史记录，非全任务通用保证 |
| CaP schema | `src/datafarm/cap/codex_provider.py`；`docs/reference/cap-codex-aspire.md` | exact envelope修复代码，#55 merged |
| Native 当前能力 | `docs/reference/native-mujoco-production.md`；`tools/render_native_mujoco.py:106–145,247–260` | 20-file最终PR；零物理步、all-state readback |
| 独立读取 | `artifact-readback.json`；`source-pin-readback.json`；`camera-binding-readback.json` | hash/时钟/区间/11个source pins当前复核 |
| CI失败 | `pr57-ci-failure.log`、`pr57-status.json` | 新PR57真实GitHub Python3.11 test failed；不是模拟日志 |
| 保留WIP | `preserved-wip-inventory.json` | 主E副本39 untracked文件hash，审计不改它们 |

详尽模块与源码行号见 `02-project-architecture.md`，实验与限制见 `03-experiment-ledger.md`，权限边界见架构提案。

## E盘已有证据（不在Git，不可当远程用户已取得）

运行根 **S**：
`${WORKSPACE_ROOT}\datafarm-runtime-20261208\native-production-smoke-20261209`。
WSL等价路径：`${WORKSPACE_ROOT_WSL}/datafarm-runtime-20261208/native-production-smoke-20261209`。

| 相对 S 路径 | 支持的结论 | 明确不支持 |
|---|---|---|
| `scene/check.json`, `check.log` | 新同后端场景 check: 5/5 IK、forbidden0、penetration3e-6m、drift0.0010064183m | 新在线下载、盘子/抽屉任务成功 |
| `factory-probe.json` | 实际factory创建资源；runtime/scene refs | 文件自身标judge/capture not_run，不应倒推后续没执行 |
| `judge-failure-8000.json` | HTTP200 terminal incomplete/max_output_tokens | HTTP500、冻结通过 |
| `judge-author-budget-12000/failure-evidence.json` | HTTP200 response.failed/other | 通用提高上限永久修复 |
| `judge-author-low-12000/diagnostic.json` | 12000/high→low的诊断变量 | 降低Judge成功判据 |
| `judge-build-final/candidate-01/author-execution.json`, `reviewer-execution.json` | distinct sessions、complete、usage/prompt/input/output hashes | 同用户filesystem安全隔离；所有极端cases正确 |
| `judge-build-final-result.json`；`candidate-01/all-tests.json` | 已有Compiler freeze、5确定性case（4独立reviewer） | 新的隐藏seed能力基准 |
| `broker-attempt-101*/` 四次attempt、各log | init failure/IK timeout/jointlimit/position success都保留 | 删除失败后的成功率 |
| `broker-attempt-101-position/native-parent/native/episode-ref.json`, `verdict.json` | strong bwrap实际链路、25actions26states、measured TCP约9.96mm≥5mm | CaP生成、盘子放抽屉、1秒稳定、5seed合格 |
| `production-render.json`, `production-render-media/` | 3views ×7frames、manifest state_playback verified | action replay verified、完整视觉质量 |
| `production-episode.h5`, `production-hdf5.json`, `production-alignment.json` | 现有状态/动作+三个RGB流同源时间区间对齐 | 腕部无遮挡 |
| `camera.left_wrist-3-production.png` | 当前实际目视确认大范围housing遮挡，visibility未接受 | 仅黑色图像就认定时间对齐失败 |
| `camera.head-3-production.png` | 当前实际目视可见桌子、机器人、方块场景 | 已发生盘子抓取放置 |
| `replay-1fps.h5`, `replay-1fps-render.json`, `replay-1fps-alignment.json` | 历史完整11966states11965actions，100frames/view，显式1fps | 新capture或截掉trajectory；末尾每控制step均有image |
| `integrated-regression.log` | 历史258passed16subtests，无skip | 全量suite通过；日志本身没有cmd/HEAD指纹，source绑定靠其他证据 |

完整HDF5保留所有源state/action。RGB是采样网格：production最后采样step24而源终态step25；historical最后采样step11880而源终态step11965。相邻帧的 `action_interval_steps` 数量 **Nframes−1**，精确等于相邻采样steps。不是每个control tick一张图片，也不保证尾端图像覆盖；尾端视觉检查须另列要求。

元数据在HDF5 `/meta` attrs，不是root attrs。Episode原有 `judgement:unverified` 与 RenderManifest verified及单独 Judge success 并存，export没有反写原IR，避免伪造证据。

### 关键完整哈希

- checked SceneGraph：`906e5f378649db9121194c7f45db437aac2cc6ea5b31b739ed58784d579f0412`
- native runtime：`841748c35e5fc1e658496bccdd7910eebae848ca43868ba48c3cb86c0e7fe961`
- Judge freeze：`9ab749cc4fffee5cfbb583dce7ac847e5d0bd8d93f6a250dff5afba9b4dd1ab8`
- production Episode：`bd56eac2effa2960e29b1c3331aa41b282fe39adef742104267bbeb5bbc3657c`
- production Judge receipt：`f65879358d84aa3916abf8cfab49c2660c26ebed4ed31f14c5f215af0ed42e44`
- production RenderManifest：`40355f3daecf00cc3d3e0f380ebb0beeb549a8b5ef53671277cb2e0f4dc555ce`
- production HDF5：`1c272cf5153e6bd3dbbdadd1f8a7dfebdce98e89f47b9421bbc76a333add20a9`
- historical source Episode：`f7a8e8c169285da42c7594e2c9ff92476f1b9abed3c3f7bf55db858e459a73d2`
- historical 1fps HDF5：`c4204750bf1ede1579ab83de0a16f796977033d4d5bbbd9521880bc63d16ad34`

HDF5与production Episode hashes本次重新计算；freeze/runtime/scene refs从原证据读取，不声称再次执行freeze或物理check。

## 其他历史与清理证据

`${WORKSPACE_ROOT}/datafarm-runtime-20261208/cleanup-20261208/`：
- `REPORT.md` 累计迁移/清理；`cleanup-verification.json` 路径存在性；`local-debug-all-refs.bundle` 和 `legacy-common.git` 是需保护的Git备份。
- `native-full-tests.log`: 19failed/1433passed/19skipped/34errors；`native-git-fixed-tests.log`: 2failed/95passed/2errors，已终止，不能重复等待其旧PID。
- `attribution-readonly-20261208/REPORT.md`: 环境/H3/PRoot基线归因，原阶段后续终态由本审计补充。
- `finish-cleanup-admin.ps1`: scoped两目录的管理员清理草案，未执行；不能无条件运行，尤其需先核资产闭包。

另一个**同级目录**，不位于cleanup内：`${WORKSPACE_ROOT}/datafarm-runtime-20261208/native-replay-integration-20261208/generic-all-views.h5`。更早30fps三视角2992frame/stream，历史已有readback报告；本次不重跑完整解码。

`/opt/data/private/isaaclab` 与 lab30旧服务器：只在历史文档看到，当前没有确认可用连接或持久卷，不连接旧SSH、不猜已销毁实例当前状态。

## 本次命令与最小后续命令

审计实际执行仅 `git status/rev-parse/log/branch/worktree/diff/rev-list`、GitHub只读PR/CI查询、文件读取/hash/HDF5读取和系统metadata查询。前置阶段执行了 `gh pr create --draft`；此操作发生在审计边界前，不把它当审计允许操作。

最小CI排查（**建议，审计没有执行**）：
```bash
PYTHONPATH=src:tests python -m pytest -q -s \
 'tests/test_native_scene_broker.py::test_real_local_broker_job_host_and_strong_guest[True]'
```
用CI同款Ubuntu/Python3.11，先记录resolved interpreter、sandbox mounts、worker stderr/stdout/exit和IPC；现有`sim.log`只报protocol，不能判root cause。不要把`bwrap probe`通过等同真实Python worker可启动，也不放宽production隔离。

已存在HDF5的只读快速核验（**建议，不需要GPU/模型**）：
```python
import hashlib, h5py
from pathlib import Path
p = Path('production-episode.h5')
with p.open('rb') as f: print(hashlib.file_digest(f, 'sha256').hexdigest())
with h5py.File(p, 'r') as f:
    print(f['state/time_s'].shape, f['action/interval_steps'].shape)
    print(list(f['frames']))
    print(dict(f['meta'].attrs))
```

重跑render/export必须新out文件，具体已实现CLI签名见 `tools/render_episode.py:282–305` 和 `src/datafarm/entry/episode_export.py:36–73`；新run须先完整搬运source-bound store/机器人包/资产闭包、保持freeze依赖pin。不是在本审计运行旧broker脚本（其会覆盖现有deployment/config文件）。
