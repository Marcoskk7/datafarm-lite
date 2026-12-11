# Host B PRoot 兼容性恢复验收补充 — 2026-12-10

**总体实验结论：Native MuJoCo + PRoot Compatibility PASS。Native01 新 capture、仓库 verify 与 checker02 独立复核均 PASS（框架兼容性范围，246/246）；temporal PARTIAL、visibility NOT_ACCEPTED 单列保留。Strong Isolation 仍 BLOCKED。Live06 / Live07 FAIL（各子阶段分列）；Live08 实际 PASS，scope=`LIVE_API_AGENT_FROZEN_NATIVE_TCP_SMOKE`。额外独立 API review PASS（27 groups / 220 assertions / 61 files / 8 negative controls）。**

这是新增的 Phase 1/2 恢复证据补充，不覆盖 [2026-12-09 的 BLOCKED 历史报告](../host-b-20261209/README.md)，也不重写失败运行。没有把历史恢复的 HDF5 当作新 capture。全部数据仅为 **仿真合成数据（simulation-synthetic），不是 real-ready 数据**。Live08 三次真实 API200、新 Native08、verify 和 exact acknowledgement 均已通过；独立 API review 已完成并 PASS。stream 断开不作为完成证据。

## 1. 源码、测试及发布基线

| 项目 | 结果与证据范围 |
|---|---|
| 冻结 Phase 2 历史源码 | `b7e5d3d37467ee36a551a5c3282157df18548d21`；历史与失败记录保留 |
| Native01 实际执行、PRoot 修复及本地完整 CPU 测试源码 | `9e58bc85e649a50d6cdc280df20741f99c497c18`；不是未经 pin 的 latest main |
| 已核实的远程 main 基线 | `67a2753cb7760c5e216d1bbb5e5a10342c012557` |
| 集成分支 | `feat/phase1-phase2-integration`；保留 Phase 1/2 有效历史，不纳入 Phase 3 |
| 完整 CPU 软件回归 | 独立 WSL ext4：**1859 passed / 12 skipped / 161 subtests passed**，394.13s；`make test lint audit` exit 0；11 standing rules 无违规，7 import contracts kept，instruction audit `errors: []` |
| PR | [#58](https://github.com/Marcoskk7/datafarm-lite/pull/58)，draft；不推 main、不 force、不合并 |
| 新源码两条 hosted CI | **SUCCESS**：[PR run 48351789490](https://github.com/Marcoskk7/datafarm-lite/actions/runs/48351789490)、[push run 48351772810](https://github.com/Marcoskk7/datafarm-lite/actions/runs/48351772810)；对应 `9e58bc8`；与本次实验源码 SHA 绑定 |

CPU/CI 是软件证据，不是机器人任务或图像质量证据；12 项 skip 不算执行通过。上述测试与 `9e58bc8` 绑定，不自动证明后续提交的测试状态。**最终文档 commit 对应的 source-bound CI：PENDING（独立发布项，不是实验验收待通过）。**

## 2. Native01：新执行而非历史回放冒充

运行身份为 `PRUN-20261210-0030-hostb-proot01`；其旧 bwrap 父运行仍 BLOCKED。实际 Broker/Expert worker → Native MuJoCo TCP → 新 Episode → 未改判据的冻结 Judge → State Playback → HDF5 已执行。生产 `run.json` 的原始状态为 `awaiting_independent_verify`，保持原样；后续独立 checker02 实际 exit 0，246/246 checks PASS，作为新的验收 receipt 补充，而非改写原始运行记录。Native01 ledger 已按该独立 receipt **finalized complete**，grounding/task/episode/render/admission 均 passed，attention 与 gaps 为空。

| 阶段 | 当前状态 | 实际结果 / 不可扩大的结论 |
|---|---|---|
| 独立环境及资源恢复 | PASS，限定 overlay | 独立 Python 3.12.3：Core 44 / Native 54 个包，MuJoCo 3.12.0；精确安装及 repeat 通过；没有复制 Host A venv |
| 同后端 scene plan/check | PASS | 引用实际通过的冻结 SceneGraph；没有修改资产身份、Recipe、Task、机器人限制或 Judge 阈值 |
| PRoot 低层 / IPC | PASS，兼容性 | 实测 ptrace、rootfs/文件映射、非 root worker、stdin/退出码、截止超时，以及真实 scene TCP/夹爪 IPC；不是仅导入成功 |
| Broker / simulator | PASS | 实际新进程，Broker exit 0 / simulator exit 0；PRoot 5.1.0，worker 使用系统 Python 3.10，可信仿真使用独立 Python 3.12.3 |
| 新 Episode | PASS | **26 states / 25 actions**，120Hz，完整 `EXPERT_RETURNED`，不伪造补帧 |
| 冻结 Judge | 执行及独立复核 PASS | `TCP_DISPLACEMENT_MET`；实测 0.009959163515457142m，冻结要求 0.005m；未改变判据；新部署 freeze 与原部署 metadata 可以不同 |
| State Playback | PASS | 从记录状态重建，零物理步；位置/关节误差 0，旋转误差约 2.9802322387695312e-08rad；**不是 Action Replay** |
| HDF5 导出及仓库独立 verify CLI | PASS | 全部 checks PASS；numeric datasets、时间/动作、相机、runtime/闭包绑定及源 MP4 全 21 帧 RGB byte-exact 核对 |
| 额外独立 evaluator / checker02 | **PASS（246/246）** | 实际新执行 exit 0；完整 evaluator result/receipt/ref 一致，retained criteria/author/reviewer/executions 与重新评价一致；第一 checker FAIL receipt 保留。框架兼容性 PASS 不包含 temporal 完整性或任务 visibility |

### Native01 独立验收边界

checker02 的实际结果为 `raw_status:PASS`、`compatibility_status:PASS`、总体 `status:PASS`，**246/246 checks PASS**。独立 evaluator 子进程 exit 0；完整 `result`、`receipt`、`ref` 一致，live bundle、retained source criteria/author/reviewer/executions、distinct bound receipts、reevaluation 与 success outcome 均核对通过。对应 `proot-independent-native01-execution-02.json` 与 `proot-independent-native01-review-02.json`；不以先前 verify 报告替代此次原始读回证据。

独立结果同时保留 **temporal PARTIAL**（state25 存在、最后图像 sample24，action24→25 无后续帧）和 **visibility NOT_ACCEPTED**。这两项不被框架 PASS 覆盖；强隔离、任意/模型生成 Expert、Action Replay、完整盘子任务、跨后端等价及 real-world transfer 均未认证。第一 checker 的 FAIL 不删除、不覆写。

### 实际身份哈希（SHA-256）

| 产物 / 输入 | SHA-256 |
|---|---|
| Native 资源 manifest（340 files / 73,090,835 bytes） | `bb10870458c382cc23c71b87dc9aa1144af9b9feca7c3b39ef86af130c7be64b` |
| 通过检查的 SceneGraph | `906e5f378649db9121194c7f45db437aac2cc6ea5b31b739ed58784d579f0412` |
| 选用冻结 Expert | `bf4bb0eaed6b7d75a7bd91fa342e37d24a24e4ccdf02900925f5325194579820` |
| 原始显式 PRoot runtime document | `68c59dbb0a2f05dc3248d95e9dc9daf89120a81493744e1b87b80327bc0c39fb` |
| 新 Native01 Episode | `6f46a0600f698afe59588c9009d62d6861a7747e6093f71e39e09d24cf486024` |
| 新 Native01 HDF5 | `08f9352aeab2a4bd2606ad29ac2b1771992dd6cbb5b09c2e8edb68533384e11b` |
| 仓库 verify CLI 报告 | `e8a68bec5d0d94f717d43e5e66b0c409864cdc1d35a9f38dd760c07ab2d2784e` |
| 独立 checker02 验收报告 | `16bc191462d7c857ef0091840a2e24a4e5823714750421e9afc6db652341faf3` |

选用 Expert 是既有 host-authored TCP 诊断程序，**不是 CaP 生成的策略，也不是本轮模型生成 Expert**。报告不公开 Judge 源码、原始私有资源、隐种子或凭据。

## 3. 图像、对齐与 Host A/B 对照

三路相机为 `camera.head`、`camera.left_wrist`、`view.third_person`；每路 7 帧。head 为 360×640，另两路为 480×640。30fps 对应 120Hz control steps **0, 4, 8, 12, 16, 20, 24**。全部 21 RGB 帧与各自 source-bound MP4 解码字节一致，相机标定/外参、时间顺序及动作区间核对通过。

**时间覆盖 temporal PARTIAL；任务 visibility NOT_ACCEPTED**：状态 step 25 与 action interval [24,25] 有记录，但没有其后的图像采样。不得补帧、重写动作或把三帧静态抽查称作完整任务可见性验收。head 只见部分机器人，腕部局部较暗，第三人称主要显示桌面；不宣称完整抓取过程可见、photorealism 或任务质量通过。

实际 Host A Native05 与 **新 Host B Native01** 的只读对照（非改写轨迹）：

- dataset 名称/shape/dtype 相容，共 **45 datasets，42 byte-equal**。
- 所有数值状态、requested/applied actions、时间、动作区间、相机 calibration/extrinsics 与 RGB 全等，数值最大差 0。
- 非 byte-equal 的三个 dataset 是 `action/call_id`、`action/command`、`events/records`。主线对照结论：差异仅为调用 `call_id` 及其嵌入元数据，不是动作数值或 RGB 差异。
- `scene/check.json` byte-equal；运行目录、环境/runtime、执行 provenance/receipt 与部分封装 metadata 可不同。
- Host A HDF5 为 `fd8b356e339dd76b5d6a2ed6ec63f4a093d3057589009d5ed5b9feded502488b`，Host B 为 `08f9352aeab2a4bd2606ad29ac2b1771992dd6cbb5b09c2e8edb68533384e11b`。**文件 SHA 不等是正常且应保留的结果**；全文件哈希不是数值/RGB 等价的替代判据，不将其归因为未知的物理或图像错误。

对照来自 `hosta-hostb-proot-comparison-01.json`。Host B Native01 的独立 PASS 来自 checker02 新执行，而不是借用 Host A 历史 PASS；temporal/visibility 限制仍独立保留。

## 4. Live API：Live08 已通过，失败批次保留

| 批次 | 状态 | 已执行 / 尚未执行 |
|---|---|---|
| Live01–03 | 历史 FAIL 保留 | 原模型 tool-choice/JSON/schema 不兼容；不由后来成功覆盖 |
| Live04/05 | 历史 bounded PASS | 真实模型、原仓库 draft/validator/normalizer 与 tool-result roundtrip；不是新生产 Episode |
| **Live06** | **FAIL** | Native01 前置 verify PASS；两次真实模型调用完成；自然语言 plate request → JSON-string envelope → 原 normalizer **exit 0**；实验 checker 对磁盘 B YAML 的 source-ref 校验用法错误；工具返回失败，acknowledgement 又不匹配；**未启动 Native06、无新 Native06 Episode/HDF5** |
| **Live07** | **FAIL（acknowledgement）** | **3 次真实 API 均 HTTP200/completed**，原 normalizer/source-ref 检查 PASS；模型选择冻结工具后，**新 Native07 CLI exit 0 + 独立 verify CLI exit 0 / PASS**，新 Episode/HDF5 已产生；但最后模型仍输出 draft 而非 acknowledgement，严格 roundtrip gate 拒绝，ledger exit 2 / admission failed；不能把阶段 PASS 当总批次 PASS |
| **Live08** | **PASS，限定 scope** | `HOSTB-LIVE-20261210-08` / `PRUN-20261210-0110-hostb-live08`，源码 `9e58bc8`；3 次实际 API200、新 Native08 CLI exit0、verify exit0、exact ack PASS；`LIVE_API_AGENT_FROZEN_NATIVE_TCP_SMOKE`，额外独立 API review PASS。新 Native08 的 checker02 实际结果也已 PASS，temporal/visibility 限制单列 |

Live06 主因：B 文件 ingestion 在原仓库中应绑定 **B YAML 自身字节的 ArtifactRef**；实验 checker 对内存 B 校验时漏掉 `original_request_ref`，产生 `request has missing or unknown fields`。修复限定新实验脚本：调用原 `parse_request(B bytes, B ArtifactRef)`，并独立核对 A→B payload 与 sidecar。没有修改原仓库 schema、normalizer、Judge、Task 或物理数据。secondary acknowledgement mismatch 也保留；不能将此失败误报成网关 500 或 normalizer 程序失败。

Live06 模型 alias `fyp-gpt-6.1-sol`，两次响应 completed/HTTP200，延迟 9.722s / 24.098s；usage 为 2459 input / 479 output、2767 input / 855 output。Client retries 0；Gateway retries 未精确关联时 **UNKNOWN**，不由 HTTP200 推断无重试。使用已有 Gateway，不新增网关；本公开报告不包含 endpoint 认证、原始模型消息或 SSH 信息。

### Live07 已验证内容与 NEW08 修复边界

Live07 的失败记录来自 `live07-observation-01.json`、`live07-ack-mismatch-01.json` 和 bridge 的实际终态。run `HOSTB-LIVE-20261210-07` / ledger `PRUN-20261210-0055-hostb-live07` 保留为 **FAIL**。原 normalizer exit 0；A→B projection、B ingestion/source-ref、机器人与场景 intent 14 项检查全 true。新 Native07 真正执行，不借用 Native01 HDF5：

- Native07 CLI exit 0、独立 verify CLI exit 0，工具结果 `PASS`，`new_episode_generated:true`。
- Native07 HDF5 SHA-256：`70166b5fcaa7f3c8466024954173f5da5ccac700e4919ec2489645a87414c5df`；完整 verify 报告 SHA-256：`8af2b52d051ee2f3f5f6d902bc57c7fbcf593494c8836dca636379a0f10f9ab7`。
- 三次真实 API HTTP200/completed：draft 10.219s（2459 input / 393 output），native selection 11.246s（3026 input / 385 output），ack 21.886s（3376 input / 933 output）。Client retries 0；Gateway retries 未关联仍 UNKNOWN。
- 最后响应不是指定的结果确认 JSON，而是再次输出 plate task draft。主线诊断：沿用的 **system draft 指令与 acknowledgement 阶段冲突**；严格 gate 报 `ValueError: acknowledgement differs from actual result/boundary`，没有修剪响应、把失败改成 PASS 或放松 validator。
- ledger 的 task/normalizer、episode/native、render/verify 为 passed，admission/roundtrip 为 failed，controller exit 2。因此 **API/执行链子项 PASS、Live07 总批次 FAIL**；这不是 HTTP500、物理失败或 HDF5 对齐失败。

### Live08 实际成功：stage-specific system 修复与完整数据流

NEW08 仅移除阶段02/03已经过时的首条 draft system，替换为对应阶段指令；**原 user context、完整 function_call、原 function_call_output 字符串和其他 model output items 都保留**，不截断或改写工具证据。最终阶段只确认实际工具结果，不再要求重写 request draft。没有改变仓库 schema、冻结 Expert、Judge、Task、Robot Limits 或 raw 数据，原 Live06/07 失败批次保留。

实际日志 `live08-bridge-new-01/bridge-stdout.log` 记录 source `9e58bc85e649a50d6cdc280df20741f99c497c18`，run `HOSTB-LIVE-20261210-08`，ledger `PRUN-20261210-0110-hostb-live08`：

| 模型阶段 | HTTP / 状态 | 耗时 | Input / output tokens | Response ID |
|---|---|---|---|---|
| draft | 200 / completed | 12.116s | 2459 / 574 | `resp_0845dde86ebe8640016b198b0ce99487d1bb8d1f1dd51e1a3a` |
| frozen-native selection | 200 / completed | 9.250s | 944 / 219 | `resp_0bfde2be551cf5c4016b198b1c5d4087d1ace56a0b6a97fd52` |
| exact acknowledgement | 200 / completed | 4.123s | 1258 / 99 | `resp_0b01a0fa0c7fc899016b198b4a833887d1b8c83ad05b9e461b` |

- 真实模型 request → 原 normalizer/source-ref/intent 检查 PASS → 模型 function call 选择冻结工具 → **新 Native08** → 独立 verify CLI → 原工具输出回传 → **exact acknowledgement PASS**；report 总状态 `PASS`，failure reason null，source unchanged true。
- 新 Native08 CLI exit0、独立 verify CLI exit0；`new_episode_generated:true`。HDF5 SHA-256 为 `f500acca1b20ab06bfa8ccc267963ebbff98781c7e3f9ecfc300d7cad72644ef`，完整 verify SHA-256 为 `10ca623a302a1bd6f5a067e53a21372d10834ce109e6b682ec9199064cfb4e83`。
- 最终确认值为 `tool_status:PASS`、`request_normalizer_pass:true`、`frozen_tcp_smoke_pass:true`、`plate_grasp_tested:false`、`cap_tested:false`、`strong_isolation_pass:false`，与实际结果精确一致，不靠修剪返回 JSON 过门槛。
- 三次 client retries 均0；未进行精确关联的 Gateway retries 仍 UNKNOWN，不由 HTTP200 推断0。
- 额外 Native08 checker02 在新 receipt `proot-independent-live08-execution-02.json` 中实际 exit0，**246/246 PASS**，完整 evaluator result/receipt/ref 一致；Episode SHA-256 为 `2dc725f9870c79a90a8ccf5ec310156860ebaf459ffeb55fb2841f060f6767fd`。它同时保留 **temporal PARTIAL / visibility NOT_ACCEPTED**，不是任意模型 Expert 或完整任务认证。
- **额外独立 API review PASS**：实际独立本地 checker exit0，27 groups / 220 assertions / 61 files / 8 negative controls 全通过；不借仿真 checker 替代 API 审查。两次工具输出及 call_id 在下一次保存的模型请求中精确消费，完整 function_call/output 与 exact ack 一致。

### 最终独立 API 验收证据

James 的独立本地 checker **exit0 / PASS**，实际检查 **27 groups、220 boolean assertions、61 files、8 negative controls**，全部通过。报告 `live08-api-independent-review-02.json` SHA-256 为 `9b6e1e11293d8a525deae7f1a5a4720adfdf8abf84777f4e4718e565f65f9c72`；执行证据为 `live08-api-independent-execution-02.json`；checker SHA-256 为 `f74e3e88941667378b89eb6b6c12101bf2abcfb82d878eacd56d4096392c240e`。没有重新调用 API，也没有改写输入文件。

两份 tool outputs 及其 call_id 在保存的下一次模型请求边界精确一致，输出 SHA-256 分别为 `72e109a1448c5ff0eb86ca6e67d9ee38ff3be9a3cf32b97725d3bd14347c4b59`、`5dce5cd871f4460ac9593a7f4ce2d6c8d26ca3a7c9327c870a2e80bce6c4db11`。stage02/03 仅替换过时 system，完整 function_call/output、原 user/model items 与最终六字段 exact ack 均保留且核对一致。这里的“消费”证明保存请求中的数据流，不声称能观察模型内部 attention/reasoning。

独立审查保留限制：HTTP/status 来自保存的客户端证据，不是 provider-server 独立证明；Gateway retries/cost UNKNOWN；bridge stdout 的 CRLF 转码与 LF 重建哈希分开记录；远程 source/runtime 由保存身份与 Native checker02 绑定；temporal PARTIAL、visibility NOT_ACCEPTED、弱 PRoot 以及非完整盘子任务均不被 API PASS 覆盖。

允许的成功标签最多为 **LIVE_API_AGENT_FROZEN_NATIVE_TCP_SMOKE**，不宣称自然语言盘子任务已被执行、CaP/Expert 生成或泛化质量通过。

## 5. 环境限制与长期卡点

| 问题 | 当前状态 | 影响 / 处理边界 |
|---|---|---|
| bwrap 强隔离 | **BLOCKED** | Docker/Kubernetes 内 mount propagation `make / slave: Permission denied` / EPERM；PRoot 不修复该平台权限，不删除原 preflight 失败 |
| 显式 PRoot | **PROOT_COMPAT PASS**，Native01 checker02 独立 PASS | 非 root、mapping、IPC、超时/退出正常；`security_boundary:false`、weak isolation；network/pid/read-only 强隔离未建立。仅适用于用户授权的冻结兼容性测试，不执行任意不可信模型代码 |
| Private NFS 原子发布 | **FAIL** | no-replace directory publish Errno22；失败 staging 保留。资源在新 overlay 目录恢复 PASS；不放宽 no-overwrite、不假设实例销毁后的 persistence/quota |
| fresh prepare / robot migration | **PARTIAL / FAIL** | 实际 prepare 新 3 AssetRecords；机器人新记录身份与冻结 Recipe source binding 不匹配，migration 正确拒绝。不能把 locator relocation + plan/check PASS 称作 fresh prepare 全通过 |
| EGL | **VERIFIED software only** | MuJoCo 最小离屏成功；Mesa23.2.1 / llvmpipe LLVM15，非 NVIDIA EGL，**非 RTX/Isaac 验收** |
| 原 Driver / CUDA / PyTorch | 保持原状 | Driver580.95.05、GPU RTX5090；Toolkit12.1 与 driver max API13.0 不同；原 torch2.3.0 CUDA12.1 的 sm_120 warning 未改，不能认证5090 tensor workload |
| 历史 run1206 | **BLOCKED** | 原 closure 未恢复；不借 Native01 通过覆盖 G12 |
| Isaac / RTX | 本轮 **NOT_TESTED** | 保留历史 G17 PARTIAL 与 physics/control FAIL，不进入 Phase3 |
| Live08 / 额外独立 API reviewer | **Live08 PASS / API review PASS** | 实际3API200、新 Native08、verify、exactack及 Native08 checker02 已通过；原 Live06/07 FAIL 保留。独立 API checker 实际 exit0，27 groups / 220 assertions / 61 files / 8 negative controls PASS；不以仿真 checker 代替 API 检查 |

核心区别：**兼容性链跑通 ≠ 强安全隔离通过 ≠ 完整机器人任务质量通过**。冻结标准与失败 raw evidence 均不变。

## 6. 脱敏证据索引、复跑入口与当前状态

[新 G01–G17 JSON](g01-g17.json) 保留旧 Host A 列，单列 Host B 新兼容性 scope、Native01 production/独立验收 PASS 及 Live08 scoped PASS / API review PASS；还记录本补充使用的 private receipt 文件名、大小与 SHA。原文件由操作方保管，**未复制 raw 内容进 Git**。Native01 的独立结论以 checker02 实际 receipt 为准。

最短命令沿用当前 checkout CLI。下面是操作方变量占位，不公开服务器路径；必须指定实际恢复目录、显式 runtime document 与**新的** output/evidence 路径，并按 run ledger 流程登记/启动。冻结历史输入不可覆写：

```bash
cd "$SOURCE_9E58BC8"
PYTHONDONTWRITEBYTECODE=1 MUJOCO_GL=egl PYOPENGL_PLATFORM=egl "$NATIVE_PYTHON" tools/reproduction.py preflight \
  --profile native-mujoco --level 3 --restored "$RESTORED_NATIVE" \
  --expert-runtime "$PROOT_RUNTIME_JSON" --output "$NEW_PREFLIGHT_JSON"
PYTHONDONTWRITEBYTECODE=1 MUJOCO_GL=egl PYOPENGL_PLATFORM=egl "$NATIVE_PYTHON" tools/reproduction.py native \
  --restored "$RESTORED_NATIVE" --expert-runtime "$PROOT_RUNTIME_JSON" --output "$NEW_NATIVE_RUN"
# 已生成的 Native01 可用新 verify receipt 读回；不要覆盖历史输出或重复提交已有 API 请求。
PYTHONDONTWRITEBYTECODE=1 MUJOCO_GL=egl PYOPENGL_PLATFORM=egl "$NATIVE_PYTHON" tools/reproduction.py verify \
  --run "$EXISTING_NATIVE_RUN" --output "$NEW_VERIFY_JSON"
```

当前结论：**Native01 框架兼容性及 checker02 独立验收 PASS，ledger finalized complete；Live08 实际 PASS（`LIVE_API_AGENT_FROZEN_NATIVE_TCP_SMOKE`），新 Native08 checker02 PASS。** temporal PARTIAL / visibility NOT_ACCEPTED / Strong Isolation BLOCKED 与 Live06/07 FAIL 全部保留。独立 API review 已 PASS。**Native MuJoCo + PRoot Compatibility PASS（冻结 TCP 框架兼容性 scope）**；最终文档提交及其 source-bound hosted CI 是单独的发布检查，当前 PENDING，不撤销已通过的实际实验验收。stream 断开不作为完成证据。不进入 Phase3。
