# Phase 3 / Iteration 02 — Judge semantics and validation

日期：2026-12-10。范围：Judge 模块、独立软件验证、新真实 API build/freeze，以及已有 Dev Episode 的结果语义。**交付物是仿真合成数据，不是 real-ready 数据。**

本报告仅新增本文件；未修改 src、测试、原 Judge04、旧实验或 Holdout，未运行新的 API、物理仿真、freeze 或全量测试。所有下述路径相对本轮产物根：

```text
E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture
```

## 1. 验收结论与边界

| 项目 | 结果 | 实际依据与含义 |
| --- | --- | --- |
| 新 sidecar 模块与 opt-in CLI 兼容 | PASS（软件） | 八类 fixture、CLI、投影与依赖漂移定向测试共 55 passed；原 raw 不改写 |
| Responses transport/composition 独立源码审核 | PASS（限定审核范围） | `reports/responses-trust-independent-01.json/.md`，status=pass，blocking_findings=[]；不是物理审核 |
| 新真实 API Judge 生成、独立审查及冻结 | PASS（build/freeze 流程） | 新 manifest status=frozen、ready_for_cap=true；候选 1 被拒且保留，候选 2 冻结；公开 ledger worker exit_code=0 |
| 已有 Dev 结果的证据绑定与解释 | PASS（限定为结果语义） | 实际读取 6 份 classification 和 verdict；均为 ERROR 且带 source_binding/evidence；核对关联 store 对象的 SHA-256 |
| 完整抓取、抬起、搬运等物理操作成功 | NOT PASSED / 未证明 | A 在 500 步控制拒绝；B 在 772 步夹爪实测速率 guard 终止；没有 success/true 的真实 Dev verdict |
| Judge 真实物理准确率 | 未证明 | 没有独立物理成功 Ground Truth；fixture 成功不能作为物理准确率样本 |
| 图像完整性与 HDF5 独立 QC | 不在本报告验收范围 | 当前 sidecar scope=state_action、capture_classification=NOT_EVALUATED；不能以此宣称图像通过 |

**“模块与新冻结流程通过”不等于“控制物理通过”或“端到端通过”。** 生产 manifest 的 `stages.judge.status=PASS` 表示评价过程产生了产物，不表示任务成功。既有负结果保持原样，broker 默认计分未改变。

## 2. 已完成的生产源码边界

源码 worktree：

```text
C:\Users\31557\.codex\worktrees\phase3-control-and-capture-fix\datafarm-reproduction-infrastructure
```

本次只读 Git 核对：分支 `feat/phase3-control-and-capture-fix`，HEAD `3a0dce0b2230d907790674057f156631f85cfc0b`。Judge commit 为 `feat(judge): add source-bound execution classification without changing raw verdicts`。写报告期间观察到其他代理的测试 WIP，不能称整个 checkout clean；本报告未触碰这些文件，也未改任何 freeze 依赖。

已提交模块包括：

- `src/datafarm/judge/execution_classification.py`：独立 source-bound 分类。
- `src/datafarm/judge/contract_binding.py`：显式 `classification=True`，生成不可变 classification_ref；绑定 Episode、raw、契约、任务、场景、expert、runtime、freeze、classifier、control-profile。
- `src/datafarm/entry/judge_cli.py`：仅 `evaluate-recorded --classify-execution` opt-in；JSON 保留原结果全部键和 receipt_ref/episode_ref，再追加 classification_ref，不嵌入新 schema 冒充旧结果。无 flag 保持原行为。
- `src/datafarm/ir/execution_outcome.py`：显式 bound sidecar consumer；不替换 broker 默认分母或评分。
- `src/datafarm/judge/episode_input.py`：先验证 raw terminal event，再把 termination 投影为精确旧字段 `status/reason_code/trace_complete`；单独保留 source_termination_event，不放宽 judge-episode schema、不改原 measurements。
- `src/datafarm/judge/keyframes.py`：新合成 fixture 不继承真实 Episode seal；构造完成后 seal，故意篡改应拒绝，生产 raw 不重新签封。
- `src/datafarm/judge/compiler.py`：freeze 依赖补充 `render/terminal_capture.py`、`ir/common.py`；语义函数漂移会拒绝旧 freeze，不放宽校验。

源码文档：`docs/reference/judge-episode-contract.md`、`docs/reference/judge-generation.md`。完整提交文件边界可只读 `git show --stat 3a0dce0`；还包含 fixture 迁移及新增 `tests/test_judge_execution_classification_v1.py`。

## 3. 为什么 raw 仍然 error/null，而不再含义不明

旧 `judge-result/1` 表达 success/failure/error/aborted 和 bool/null。执行未正常完成时不能把缺少任务谓词计算结果强制写成 false；强制改写会把系统故障错误归责于策略，并破坏旧 consumer。

本轮保留原 raw 语义，同时新增 `datafarm.judge-execution-classification/1` sidecar：

| 分类 | 证据要求 | 不允许的替代做法 |
| --- | --- | --- |
| PASS | 完整且 completed 的 Episode、来源及 freeze 验证、有效冻结 Judge success/true | CaP 自报成功，缺结果默认成功 |
| FAIL | 有效独立任务谓词 failure/false；或可信 host command_limit_violation，原请求与冻结上限重算一致 | 将所有 SPEED_LIMIT 白名单映射为 FAIL |
| ERROR | 经 host capture 验证的内部执行/评估故障、匹配终止的 predictor 拒绝或实测控制 guard | 把内部异常作为 CaP 指令违规；把 ERROR 当成功 |
| INVALID | 证据缺失、来源不可信、事件陈旧/不匹配、state/action 不一致、无法归因 | 仅凭 reason 字符串或缺失数据推断 PASS/FAIL |

### SPEED_LIMIT 与 predictor 的区分

1. **指令越界**：`kind=command_limit_violation`，可信 `origin=host_request_validation`；raw_request、parameter、commanded、frozen_limit、unit、control_step 必须匹配原请求和 unchanged runtime control profile，才能 FAIL。
2. **控制执行异常**：`CONTROL_SPEED_UNACHIEVABLE`、`CONTROL_POSITION_UNACHIEVABLE`、`CONTROL_PREDICTION_NUMERICAL_ERROR` 需要 capture_verified 及 tail predictor/termination 证据匹配。`kind=control_prediction_rejected`、`cause=controller_dynamic_response` 是事件来源字段，不凭不存在的 origin 字段归因。position/numerical 原因也要相应 rejection_causes；不能仅通过 code 自证。
3. **局部搜索耗尽**不等于全局物理不可行，不等于 CaP 违反限速。预测拒绝不是 live state 已出现硬速度违规的证明。
4. **实测 guard**可以说明控制执行的异常，例如夹爪宽度速度超阈值；不自动证明用户发出的 command 超 host 上限。缺少可信证据的裸 SPEED_LIMIT 为 INVALID。
5. 图像独立评审另有 source-bound scope：缺图/绑定错误可使图像要求下的综合结果 INVALID，而不把已通过的状态任务判据伪装成物理失败。当前 A/B 未请求此图像 sidecar 审核。

## 4. 独立软件验证：八类 fixture 与 CLI

已实际读取 `logs/judge-independent-host-tests-05.log`：

```text
.......................................................                  [100%]
55 passed in 26.97s
```

这不是“只有八个 test”的数量：八类语义覆盖连同参数化 CLI、投影、freeze 漂移等，共 55 tests。

| Fixture 类 | 明确期望 | 测试入口/覆盖 |
| --- | --- | --- |
| 完整成功 | PASS，raw 不变 | `test_pass_is_source_bound_and_does_not_mutate_raw` |
| 抓取失败 | FAIL，不是 ERROR | `test_grasp_failure_is_fail_not_error`；run_source 从观测生成失败谓词 |
| 搬运失败 | FAIL；source-bound | `test_transport_failure_requires_independent_evidence` 的 task 变体 |
| 明确指令超限 | FAIL；原请求/host limit 匹配 | 同入口 command/partial-command/raw-claim 变体；伪上限/单位/原请求拒绝 |
| 控制器内部错误 | ERROR，缺可信证据则 INVALID | `test_controller_error_is_error_not_strategy_failure`；含 speed/position/numerical predictor |
| Episode 中断/裸错误字符串 | INVALID，不默认失败/成功 | `test_interruption_without_discriminating_evidence_is_invalid` |
| 图像缺失/图像来源或对齐错误 | task 与 capture 分开；缺证据 INVALID | `test_image_missing_and_alignment_have_separate_source_bound_scope` |
| State/action 与来源不一致 | INVALID | `test_state_action_mismatch_and_forged_evidence_are_invalid` |

附加覆盖：`test_new_freeze_and_explicit_consumer_integrity`、CLI 全 raw 键保留/缺 sidecar fail-closed/仅 recorded 入口 flag、terminal projection、terminal_capture 和 ir.common 的 dependency drift。

之前模块报告记录的 61 passed、21 deselected 为另一组 scoped WSL 执行结果（29.50s，chat exec session 54361）；没有写原始文件日志，因此不伪造 log，本报告主要采用已有独立 55-pass 文件。历史并发源码变更导致的 freeze mismatch/旧 terminal fixture 失败保留，不放宽校验，不宣称当前全 suite 已通过。本次未重复跑测试。

## 5. 新真实 API build/freeze：候选拒绝与冻结

实际读取：`manifests/judge-build-iteration02-result.json`、对应公开 worker log、workers.json、events.jsonl 和 matrix.json。

- Run ID：`PRUN-20261210-0950-p3iter02-judge01`。
- identity：`da53ae47a058883fce803aa8aeb24e57614cf0d1a7d2700397d17a9a2169313e`。
- 新 freeze：`b979e788abfb092af70db782c4ce4ee2b817859445ac34f9062a673b4971d504`。
- TaskContract：`64cacd25676c2b3ff4afb2e83a18255ff80fd06f434741c64ff946e9330f595a`。
- 候选 1：validation_failed；独立 reviewer 指出 **lift 前水平位移可以被错误算作 transport**，要求 lift→transport 顺序。原拒绝原因和 host_tests 保留，未删失败记录。
- 候选 2：frozen；candidate SHA `5fd980e7186b40f7f1636ca01ca608b365cbf27e6be3f5f8fcc3ef4b635b918c`。
- 最终 status=frozen、ready_for_cap=true、elapsed_s=207.7106774。该 ready 指真实模型 build 的准备状态，不是任务成功。
- 公开 ledger 显示两次 persistence check；worker 从 01:56:53Z 至 02:00:22Z，exit_code=0，task/freeze=passed。
- build script 使用项目 ResearchJudgeProvider，gateway `http://127.0.0.1:18743/v1`，请求模型 alias `fyp-gpt-6.1-sol`，timeout_s=600、reasoning_effort=low；不读取/记录凭据值，不把 alias 断言为实际 resolved model。

**API 调用数证据等级：** 主代理明确确认本轮真实 API **4 calls**（两候选 author/reviewer 流程）。公开结果可核对两个 candidate 及拒绝/冻结结果，但公开 worker 输出不包含逐调用 response ID/usage 回执。本次严格不进入 private，因此不能额外宣称独立核验了 4 份逐调用回执；token usage、实际 resolved model、gateway retries、费用等未在本报告逐条验证，不填 0。主代理应保留原 4-call 回执，不能为补报告重发请求。

Responses 审核 `responses-trust-independent-01` 的 pass 是独立只读软件 transport/composition 审核，本身执行 API calls=0、tests_executed=false；不能误作这次 build 的 API 调用记录。该审核在旧 HEAD 完成，build 脚本对相关 transport/composition source hashes 做新鲜度核对；并非整仓库批准。host identity 环境字段/字节 hashes 不等于密码学独立身份认证。

新 freeze 是独立版本，不重签原 Judge04。本次未打开任何 private Judge 源码；freeze 的实时 bundle 校验由已有生产评价路径执行，本报告是公开证据回读，不另跑 verify/build。

## 6. 真实 Dev A/B 结果与 source-bound 原因

实际读取所有六个 `hdf5/**/classification.json` 和 `judge-verdict.json`，以及 `reports/dev-export-a-01.json`、`reports/dev-export-b-01.json`。三条 A 包含独立 verification-round 导出，不能和 B 混作一次 Holdout。

| 已保存目录（hdf5 下） | State/Action | 原 raw outcome / success | sidecar task 分类与原因 |
| --- | --- | --- | --- |
| experiment-a/a-0001-s18109 | 501 / 500 | error / null | ERROR / HOST_CONTROLLER_EXECUTION_ERROR:CONTROL_POSITION_UNACHIEVABLE |
| experiment-a/a-0002-s14970 | 501 / 500 | error / null | ERROR / 同上 |
| experiment-a/verification-a-0001-s17795 | 501 / 500 | error / null | ERROR / 同上 |
| experiment-b/a-0001-s18109 | 773 / 772 | error / null | ERROR / HOST_CONTROLLER_EXECUTION_ERROR:SPEED_LIMIT |
| experiment-b/a-0002-s14970 | 773 / 772 | error / null | ERROR / 同上 |
| experiment-b/a-0003-s17795 | 773 / 772 | error / null | ERROR / 同上 |

六份 sidecar 的 source_binding.freeze_sha256 都是新 b979…，capture_verified=true；它表示状态/动作 capture 校验，不是 RGB 审核。六份均 scope=state_action、capture_classification=NOT_EVALUATED、capture_reason_code=IMAGES_NOT_REQUESTED、image_review_ref=null。

### A：500 步 predictor 拒绝，不把预检当实际硬违规

代表 Episode SHA：`2caf8fb4e25c70615d44c8981365ed5860d24ce6be259cd332afeb295bfe8d31`。

实际按 sidecar 指向读取公开 store 原 Episode：
`runs/integration-scene-01/store/sha256/2c/2caf8fb4e25c70615d44c8981365ed5860d24ce6be259cd332afeb295bfe8d31.json`，文件 SHA 与引用匹配。

- evidence location：`["payload","events",1490]`。
- kind=control_prediction_rejected，cause=controller_dynamic_response，control_step=500。
- rejection_causes 包含 POSITION_UNSAFE、TCP_SPEED_UNSAFE；11 个 trials 的 acceptable 全为 false。
- termination status=error、reason=CONTROL_POSITION_UNACHIEVABLE、step=500、time_s=4.166666666666667，与事件相符。
- raw reason `EXECUTION_ERROR:CONTROL_POSITION_UNACHIEVABLE`；sidecar ERROR，未改成 task FAIL。

这能解释一次有限 predictor 搜索拒绝，不能证明 global 不可行，更不证明完整抓取搬运成功。

### B：772 步夹爪宽度速度实测 guard

代表 Episode SHA：`52f45d4cf9729c8807716cde24eeb75e6b79d1b7cfd15590b9a9de23b3b3c2fd`。

实际读取公开 store：
`runs/integration-scene-01/store/sha256/52/52f45d4cf9729c8807716cde24eeb75e6b79d1b7cfd15590b9a9de23b3b3c2fd.json`，SHA 与引用匹配。

- evidence `["payload","events",1405]`：step=471，component=gripper_width_velocity，measured=0.0352482767200699，limit=0.012，policy=reject。
- evidence `["payload","events",2310]`：step=772，同组件，measured=**0.0249634032694646 m/s > 0.012 m/s**，policy=reject。
- 这是 **夹爪宽度变化速率**，不是夹爪开口宽度 0.0249634 m；单位不可混淆。
- termination status=failed、reason=SPEED_LIMIT、step=772、time_s=6.433333333333334。
- raw reason `EXECUTION_FAILED:SPEED_LIMIT`、outcome=error、success=null；sidecar `HOST_CONTROLLER_EXECUTION_ERROR:SPEED_LIMIT`、task_classification=ERROR。

此证据是实测控制执行 guard，不是 host_request_validation 的原指令越界证据，因此不能按 SPEED_LIMIT 字符串直接归责 CaP 或改成 FAIL。broker raw-outcomes 中 B 仍为 counted=true/expert_error/false，这是保留的旧统计路径，与 opt-in sidecar ERROR 分别呈现；没有改分母或重算成漂亮成功率。

### 已回读的引用表

| 目录（hdf5 下） | Episode SHA | classification_ref SHA |
| --- | --- | --- |
| experiment-a/a-0001-s18109 | 2caf8fb4e25c70615d44c8981365ed5860d24ce6be259cd332afeb295bfe8d31 | f352a512472d035f294d5d9179ab3146183e5b49a4f7842c9ba2748a5c5c18bd |
| experiment-a/a-0002-s14970 | 3563ad42d33351e73a19b128b9bf1a4954a78cac936f2d2ed842bc9afa0cf1a2 | 9ca07256203129a6ebff989d6b6668db20bff087b643da98f797b0e6702cf859 |
| experiment-a/verification-a-0001-s17795 | 399786193835a7fee4b75f6d00d540d6dd30efdbcade344ae620c1d809a7d71b | 344bc858ce674f86bc1779eefcb8916c808e4ab772d4f5e622798ec3a5d06781 |
| experiment-b/a-0001-s18109 | 52f45d4cf9729c8807716cde24eeb75e6b79d1b7cfd15590b9a9de23b3b3c2fd | 0c8e10541f38937b1e7fa9ddbf87dba30085bf61ad2e5711cfaeb6ca4d145f8a |
| experiment-b/a-0002-s14970 | 947144493b5c0a97eac67114649aedd117820c5c85c0d2e08c03a64ff26c715e | 6c9621dfaab96c9872d25ba3266bd84998b465ee6bb99f212fd594dd0b7b8719 |
| experiment-b/a-0003-s17795 | d11e3cd306a7a76a396c0b0e9acde9c7422bf4b89258db5d7ac9a72d970884aa | b39fbee22b5de089e2a96482ddf2e6776d4d140f23271d4f539f48ef9da2df6f |

本次分别读取 verdict 引用的 classification/raw-result/receipt store 对象并计算文件 SHA，18 个关联对象与引用匹配。对 A1/B1 原 Episode 另外核验文件 SHA 并回读事件。这是局部 hash/证据回查，不替代完整 independent HDF5 QC 或 actor authenticity 校验。

## 7. 实际命令与最短复核入口

### 7.1 已发生的生产命令（从公开 workers.json 回读）

以下是已有 worker argv 的等价 shell 展示，**本次没有执行，不要重发已有 run**：

```bash
PY='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/environments/native/bin/python'
RUN='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-02-control-capture'
"$PY" "$RUN/build-judge-iteration02.py"
"$PY" "$RUN/export-dev-cohort.py" a
"$PY" "$RUN/export-dev-cohort.py" b
```

Judge build 调用 `JudgeCompiler(provider,max_candidates=3,trusted_responses=trust).build(...)`，保存新 manifest。export worker **实际使用 Python** `evaluate_episode(store,epref,contract,bundle,anchor,classification=True)`，再保存独立 sidecar、raw verdict 和 HDF5，不冒称 A/B 实际用了 CLI flag。已公开 export-a worker 同时存在 exit_code=1 的 recovery 尝试，不能用后来产物抹掉该失败；本报告不验收 export recovery。

### 7.2 软件定向最短复跑（仅建议，未在本次执行）

```bash
cd '/mnt/c/Users/31557/.codex/worktrees/phase3-control-and-capture-fix/datafarm-reproduction-infrastructure'
PY='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/environments/native/bin/python'
PYTHONPATH=src:tests "$PY" -B -m pytest -q -p no:cacheprovider tests/test_judge_execution_classification_v1.py
```

55-pass log 没有保存 argv 头；上面是从当前测试入口给出的复跑命令，不伪称从 log 找到了完整原始 argv。不要为此启动全量 suite 或修改 freeze 依赖。

### 7.3 生产 opt-in CLI 入口（可用接口示例，不是本次重跑）

```bash
"$PY" -B -m datafarm.entry.judge_cli evaluate-recorded \
  --store "$STORE" --bundle "$NEW_BUNDLE" --freeze-sha256 "$NEW_ANCHOR" \
  --episode-ref "$EPISODE_REF_JSON" --contract-ref "$CONTRACT_REF_JSON" \
  --output "$FRESH_VERDICT_JSON" --classify-execution
```

STORE 使用本轮 `runs/integration-scene-01/store`；bundle/anchor 从新 manifest 读取，Episode/契约引用必须匹配已有记录，输出使用新路径。无 flag 保持旧行为。若要新版本，使用独立 build 目录、独立模型作者/reviewer、新冻结依赖与 anchor；不得重签原 Judge04。本次已冻结，无需再次 build。

### 7.4 最短只读复核（PowerShell）

```powershell
$r='E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture'
Get-Content -LiteralPath "$r\manifests\judge-build-iteration02-result.json" -Raw
Get-Content -LiteralPath "$r\logs\judge-independent-host-tests-05.log" -Raw
Get-Content -LiteralPath "$r\hdf5\experiment-b\a-0001-s18109\judge-verdict.json" -Raw
Get-Content -LiteralPath "$r\hdf5\experiment-b\a-0001-s18109\classification.json" -Raw
```

## 8. 证据文件哈希与已知限制

下列为本次实际计算的文件 SHA-256（不是内部 canonical artifact 引用）：

| 文件 | SHA-256 |
| --- | --- |
| manifests/judge-build-iteration02-result.json | 9639671e99d71a3bdb9fd77787a3ba15979a489edff6896e77a00f6c81446911 |
| reports/responses-trust-independent-01.json | d2dd8324344a4115b57e4a35a59d9c259851687201daa3e1e0f4d3ae8d4f2920 |
| reports/judge-module-final-sidecar-report-01.md | f946444a07720d67b7ab20e470381ee3e484a2d0d1ac7b3248de42a287ecc1c2 |
| logs/judge-independent-host-tests-05.log | fa65a5f7fce64da8937143e2f4cb3f143ce626b1668059ba9945cbdf04c1055d |
| reports/dev-control-failure-evidence-01.json | ebcb8f81e8327086ba91bafcc62045d9db7f8dda45fe34ad8b7057db4f977254 |

已知限制：

- 独立 55-pass 是软件 fixture/接口证明；不能证明 Judge 能处理所有极端物理案例，更不能量化物理准确率。
- 真实 API build 通过；逐调用 provider ID、usage、retry/billing 本次没有读取私有回执。4 calls 的确认来自主代理，公开候选记录及 worker 完成是本次独立可查证据。
- 公开 Judge run.json 的 `code.available=false`，原因是 WSL 无法解析 Windows worktree 的 Git 路径（fatal: not a git repository）。本次 Windows Git 确认 3a0dce0，脚本 manifest 记录 source_commit；不能把 ledger 的 Git 自动采集写成 PASS，也不能声称该缺陷已修复。它不等同于实际 build/freeze 失败。
- 当前新 sidecar 是 opt-in，旧 raw/broker 的模糊聚合仍保留；调用方必须显式读取 classification_ref。不能说所有下游已统一切换。
- state_action sidecar 的 capture_verified 不是图像 PASS；图像与 HDF5 留给独立 QC，不能借用阶段状态认证。
- 未访问/修改原 Judge04、旧 private 或任何 Holdout；没有新的 Holdout 成绩，原 0/5 不变。
- 控制还有真实 Dev 阻碍：A 的局部 predictor position rejection，B 的夹爪宽度实测速率 guard；没有独立 Ground Truth 支持的完整成功记录，因此本轮物理操作链仍 NOT PASSED。

**最终结论：Judge 软件语义、兼容入口及新真实 API 冻结流程已完成；已有异常能被保留并 source-bound 解释。真实完整抓取搬运成功与物理准确率未证明。报告写入后停止，不继续 API、物理、Holdout 或源码修改。**
