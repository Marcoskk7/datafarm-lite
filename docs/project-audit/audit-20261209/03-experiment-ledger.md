# 03 实验历史与结果台账

> Historical Phase1 snapshot, not a current status certificate. This public derivative redacts deployment locators only; original bytes remain private. See [integration status and provenance](current-integration-status.md) and [public copy hashes](public-provenance.json).

审计日期：2026-12-09（Asia/Shanghai）；HEAD：`d8564f7c025480bd22abe5abe8cf3a3eead91752`，分支 `feat/native-mujoco-replay-admission`。本 sidecar 只读取既有源码、Git 对象、报告、日志、Manifest、图片与 HDF5；没有执行仿真、模型、测试、安装或 SSH。所有数据均为**仿真合成数据，不是 real-ready 数据**。

## 1. 判读规则、路径与版本

- **PASS**：仅明确命名的阶段或检查项，有可读证据支持通过，不代表整个任务/项目通过。
- **PARTIAL**：实际执行了部分链路，仍缺其他阶段、质量、安全或准入证据。
- **FAILED**：有明确失败；后续成功不能删除或回填早先失败。
- **NOT EXECUTED**：资料明确说明未执行。
- **UNKNOWN**：资料不足，含只有历史报告但原始产物当前未确认。

区分**历史报告声明、当前可读原始 JSON/日志、本次只读重哈希/读回、未知**。历史报告中的 PASS 不等于当前 raw 全面复核 PASS；CPU fixture、API smoke、合成渲染也不等于完整 GPU E2E。

| 简写 | 绝对根目录（不构成连接/运行授权） |
|---|---|
| R | `${WORKSPACE_ROOT}\datafarm-native-integration` |
| V | `R\verification` |
| N | `${WORKSPACE_ROOT}\datafarm-runtime-20261208\native-production-smoke-20261209` |
| C | `${WORKSPACE_ROOT}\datafarm-runtime-20261208\cleanup-20261208` |
| H | `${WORKSPACE_ROOT}\datafarm-runtime-20261208\native-replay-integration-20261208` |
| A | `R\docs\project-audit\audit-20261209` |

| 版本线索 | 本次核实的完整 SHA | 时间/意义 |
|---|---|---|
| run-1206 | be550e33d9aac01de7baed026149c12557f5d2d0 | 2026-12-06 22:35:19 +08:00；实际 clean archive，不是后续 merge head |
| 历史 main | 69919756657c0071f1d627a4e304c0c25a5865f1 | 12-08 19:49:29 +08:00，#54 Judge observations |
| 旧缓存 main | 895b0f36811baa88e253ad26bed0419aba2d90aa | #51 e2e preflight |
| 当前 checkout 缓存 origin/main | f15ef507bf2a23aaaee2fa51dbe546b0a283ff86 | 12-08 22:11:18 +08:00，已含 #56 clipping；本 sidecar 没有 fetch，不称实时远程最新 |
| native 实际执行源码 | 8649c679ebb51d286ba23c59a8e59ae6d46e5c62 | native 迁移合并上述 main；N/production-alignment.json 记录此 pin |
| 当前审计 HEAD | d8564f7c025480bd22abe5abe8cf3a3eead91752 | 12-09 01:15:53 +08:00；比 8649c67 仅两份文档变化，不是另一次实验 |

只读 git merge-base 确认祖先关系：be550e3 → 6991975 → 895b0f3 → f15ef50 → 8649c67 → d8564f7。不同版本实验不互相继承验收。参见 A/git-evidence.json；本地 main ref 与缓存 origin/main 也不可混称。

**最新 CI 优先于旧合并建议：PR #57 当前非 merge-ready。** 协调者通过 gh pr checks 实际读取两条 CI 失败；本地 A/pr57-ci-failure.log 支持最新 run48116887009：CPU Python3.11.18，**1 failed / 1570 passed / 47 skipped / 161 subtests，486.63s**。本地258passes仅另环境 targeted，不能覆盖CI。详见 §6。

## 2. 九类主要实验与补充台账

表中版本不明为 UNKNOWN，不能拿目录日期推定实际运行 SHA。每行都区分 Task、Config、Judge、Gate 与数据证据。

| ID / 日期 | Branch / Commit | Environment / Backend / Robot | Task / Configuration | Result / Judge / Gate | Episode / HDF5 / Evidence / Limitations |
|---|---|---|---|---|---|
| E2E Runner / 12-02 | feat/e2e-runner；cd6403e93c1d52ad4377749de77464dfc432d5b9 | lab30，Python3.12.16；CPU fake，无robot | three stages one/two/three，E2E_WORK | PARTIAL；历史 dry-run、stop/resume、rerun、force正确；Judge/GPU NOT EXECUTED | 无任务Episode/HDF5；V/e2e-runner-20261202/README.md。71 targeted；旧91c29ad全量1226pass/6fail/16skip，H3 ffmpeg不支持fps_mode；不是GPU E2E |
| E2E Shared / 12-02 | feat/e2e-shared；529c34062c196a5509b45a5410907cd8bc4e2338 + gate-note，最终snapshot UNKNOWN | lab30 CPU+Isaac；PRoot；AIRBOT G2 | plate-drawer request normalizer、22-scene-floor capabilities、旧失败Episode gate、observe factory | PARTIAL；negative gate FAILED为正确拒绝；任务Judge PASS NOT EXECUTED | no-op 0actions/1state；旧HDF5另fresh export只有报告；V/e2e-shared-20261202/README.md。58 targeted、1215pass/6fail/16skip全量；stale freeze不匹配当前source；PRoot弱隔离 |
| E2E Block Stack 初期 / 12-03 | feat/e2e-block-stack，daa2935 merged，迭代混合pin UNKNOWN | lab30 Isaac Lab3.0/Newton-MJWarp；AIRBOT G2 | NVIDIA cubes floor fallback，examples/task/block-stack/scene-layout.json、e2e.json | PARTIAL；scene 3/3IK、约1mm drift、17µm penetration；dev多次FAILED；初期Judge/accept/gate NOT EXECUTED | Episode8984e00d/5d53efd3/240bb573等历史摘要；V/e2e-block-stack-20261202/README.md:9–424。手写expert，不是CaP；speed/joint/IK/grip失败；缓存补下载不是空缓存获取 |
| run-1203 / 12-04 | 85fe7fa2f21a7611b17795966800dff8353236d6；启动器另修ee72596，切换按报告 | lab30同后端，robot_assets_isaaclab3_validated_20261203 | manual NVIDIA scene、e2e.run-1203.json | PARTIAL；request→dev成功；Judge freeze/accept/gate NOT EXECUTED | dev d08aa609a65bfa49a11ac8f9b6aa678f407a27c7467263641b4fbfdd7aca3e2e，dev-review；README:425–451。spawn_error、503失败保留；third-person过远；raw现存UNKNOWN |
| run-1203b/c/d / 12-04～06 | b=9912ba1d8f4baf4a19f50a67b2d1affc860cc698；labels=8bbe922ac9b0ae1e420af8e5822aa0e1e2efebe3；c/d混合修补 | lab30 Isaac/Newton-MJWarp、AIRBOT G2 1203包 | label输入、floor mount、slow carry、Judge构建 | PARTIAL；b/c stack报告；d5种Judge/accept前置FAILED | f5e8cba3/bb1a5351/1c66f06c，README:453–527。原dev不作accept；服务器结束上传失败；hot patch混版本 |
| run-1206 / 12-06 | **be550e33d9aac01de7baed026149c12557f5d2d0** | lab30 CPU venv+Lab3.0/Newton-MJWarp；AIRBOT G2 1203包 | clean repo-be550e3，e2e.run-1206.json | PARTIAL（本审计）；历史报告全链PASS，Judge STACK_SATISFIED、gate pass | 7718states、8videos、76MB HDF5；README:508–566。raw/config未本地找到；1acceptseed；ActionReplay unverified；非plate、非CaP；详§3 |
| Robot Binding / 11-14 | 最终commit UNKNOWN，summary有文件hash | Windows CPU、Lab3.0（package28.0.0）/Newton1.6.1、torch2.11.0+cu130；AIRBOT single/dual动态、dualxarm静态 | check_isaac_robot_binding.py，discovery+one step | PARTIAL；单/双9/18moving、7/14driven、2/4mimic target拒绝；任务Judge/Gate NOT EXECUTED | 无完整Episode/HDF5；V/robot-binding-20261114/README.md、summary.json。12新测试、27combinedpass/2skip；完整pytest未跑；真实TCP/抓放/xArm GPU/相机未验 |
| Robot Model Semantics / 11-14 | 最终commit UNKNOWN，summary源码hash | Windows+Lab/Newton同上；AIRBOT single动态、dual/xArm静态 | named left_end_link、FK、14.4/36/57.6mm free-space ramp | PARTIAL；模型一致性局部PASS；任务Judge/Gate NOT EXECUTED | V/robot-model-semantics-20261114/single-live-final.json、single-live-step-failure.json、summary.json。26CPU tests；abrupt目标~0.122m开度误差保留；模型一致≠硬件标定/抓取 |
| Request Drafting 1a / 11-17（补充） | feat/A-request-authoring，f8efb788f6c4a87590e1d1f16908cdeedcc98493 + parser fix | lab30run Python3.12.16、openai2.54.0/pydantic2.14.3；FYP/litellm，无物理 | zh/en plate-drawer、mug-shelf；llm.json/request_draft.py | PARTIAL；5最终request成功，zh首失败保留；物理Judge/Gate NOT EXECUTED | V/request-drafting-1a-20261117/evidence/*/request.yaml、request.draft.json、agent-calls.jsonl。json_schema upstream400、json_object fence修；33测试，不是任务执行 |
| Scene Authoring 1b / 11-17 | feat/A-request-authoring，f8efb788f6c4a87590e1d1f16908cdeedcc98493 | lab30run RTX4090、Lab3.0/Sim6.2；CPU uv与Isaac venv分离；Claude2.1.325 | plate-drawer request，scene-author.json、prepare/conformance/plan/check | PARTIAL；第1prepare拒绝、第2accepted；4/4IK、1.028mm drift、54µm penetration；scene check局部PASS；TaskJudge/Gate NOT EXECUTED | V/request-authoring-1b-20261117/attempts.jsonl、scene-authoring-report.json、prepared/854fc489b3884bc0/check.json。isolation:none；报告生成时check未跑，后续raw另证；不证明grasp |
| Scene Author Sandbox / 11-17 | 612823e55b870a7e8f493823a0bc47f305fad296 **加未提交sandbox包** | lab30run RTX4090、Lab3.0/Sim6.2；PRoot5.1.0、AIRBOT G2 | plate-drawer、scene-author.json/sandbox-spec.json | FAILED（physical）；author一轮accepted/2IK不代替physics；TaskJudge NOT EXECUTED | V/scene-author-sandbox-20261117/check.json、check-run1.json、isolation-probe.json、attempts.jsonl。61.922mm柜桌penetration、0.040919joint drift；ro_soft/readonly_enforced=false；probe两次不同 |
| Isaac RTX Render / 日志11-16UTC，记录11-17 | 实际commit UNKNOWN | lab30 RTX4090、Lab3.0/Sim6.2；driver580.95.05/Vulkan（历史log）；AIRBOT single | synthetic_episode.py --steps240 --drawer0.25，render-spec.json | PARTIAL；12×21=252frames、state playback局部PASS；synthetic outcome=aborted；admission NOT EXECUTED | V/render-isaac-20261117/render-manifest.json、summary.json、render.out、views-m0-l0.png。HDF5 NOT EXECUTED；无抓取；wrist视觉未核、right_wrist无参；视频不在Git |
| A-Line / 11-19复跑 | commit UNKNOWN；spec f1123a2164b450388db45bb78eb79a483ad22b48da7aec7907c24338d47504f0 | lab30 Isaac venv3.12.16、Lab3.0/Newton；AIRBOT夹装 | examples/scene/plate-drawer-airbot.json、verify_a_line.py | PARTIAL（全任务）；8执行scene gates PASS、tests SKIP；10/10IK；抓放/TaskJudge/Gate NOT EXECUTED | V/a-line/verify-a-line.json、check.json、plan.json、scene-graph.json、verify.out；无Episode/HDF5。历史cache重hash非本次empty fetch；README和log穿透值不同不能混合 |
| Server Capability State / 11-14 | translate-view/PR#2，实际commit UNKNOWN，program/source hashes见summary | server Lab3.0/Newton-MJWarp；Codex0.141/FYP；AIRBOT single G2；MuJoCo仅离屏render | 手工固定scene，非接触J1+0.12/J2+0.08后归位；run_fixed_scene.py/frozen-program.json | PARTIAL；1/1独立holdout；9相关物理回合7成功2诊断失败；fixed Judge、independent重算、skill sound，无training gate | V/server-cap-state-20261114/summary.json、provider-receipts.json、pytest-final.txt。1050actions/1051states；HDF5仅summary；5模型调用含Distiller格式失败；H3 motion fidelity FAILED；非抓放/自动scene |

## 3. run-1206：历史全链到底证明什么

出处：[Block Stack README:508–566](../../../verification/e2e-block-stack-20261202/README.md)。本次读到README及be550e3 Git对象，**未连接服务器、未重新读取原accept Episode、冻结Judge、8视频、HDF5或Gate receipt**。

| Stage | 历史记录 | 本次边界 |
|---|---|---|
| request/scene/refs/task-request/capabilities | ok，首次1.5min | 报告；raw UNKNOWN |
| task-plan | FYP ok，27s | 首次缺WORK/codex-provider.json，无模型调用；复制并改work_root后完成；raw receipt UNKNOWN |
| dev-rollout/dev-label | ee1bbcf9、15.7min；auto success | MVP operator-approved auto label，不是operator逐帧独立复核 |
| judge-build | candidate1 freeze8c4fe6ff、7.7min | author3100/reviewer1494output complete；dev+2keyframe cases确定性匹配，原freeze未读 |
| accept-config/rollout | 2b1e991b、7718states、EXPERT_RETURNED、16.4min | 1acceptseed，完整ref SHA/raw当前UNKNOWN |
| judge-eval | success/STACK_SATISFIED、2min | relative z0.06442m、xy1.2mm、tilt0.0015rad、4base contacts、deepest0.30mm、robot-cube0、0.5s rest max speed0.0097m/s；**非plate稳定1s判据** |
| render-spec/render | 8视频=head/third_person×2material×2light，64.3s/1930frames，9min | 历史6时刻visual检查；无wrist接受记录 |
| export | accept/episode.h5、76MB、sha前缀675c6593，44s | 不补造完整hash；raw当前UNKNOWN |
| gate | pass、9项true、2.6min | episode/trace、freeze/复判/匹配、render/state-playback、HDF5 bitexact/binding为历史记录，不代替当前raw核验 |
| Action Replay | **unverified** | 未验收；state playback≠applied-action重新执行 |

run-1203d五次失败保留：early-close/BrokenPipe(c399d7e)、32MiB输入/内存(fb3eb24)、reviewer缺layout/null contact歧义(197c65f)、joint_names/case输出预算(48d7cfa)、judge_freeze bundle/directory键错(be550e3)。不是一个笼统“Judge未冻结”原因；hot patch混版本后另clean run，不回填旧失败。

精确e2e.run-1206.json在当前tree和be550e3 examples/task/block-stack tree均未找到；e2e.manual.json/e2e.json是模板，不能冒充实际config。旧路径/opt/data/private/isaaclab/e2e-block-stack-20261202/run-1206及卷现存为UNKNOWN；没有证据证明已经全丢或仍在。

## 4. 最新 native 实测：N（12-09本地，日志12-08T17:xxZ）

实际源码8649c67；d8564f7只改docs。运行文档/Manifest：WSL Ubuntu-24.04、${LINUX_HOME}/.venvs/datafarm-isaac-20261205/bin/python、MuJoCo3.12.0/EGL、strong bwrap。不是本sidecar重新启动验证。

### 场景、Judge与broker尝试

N/source-copy.json明确 **reused_source_bound_migrated_assets_not_online_fetch**；fresh同backend check：5/5IK、2ssettle、drift0.0010064183041043173m、penetration3e-6m、forbidden contacts0。scene/check.json、plan.json、check.log。factory-probe.json中factory passed，但当时judge_freeze/production_capture=not_run，后续另外证明。

N/request.yaml只请求measured TCP displacement≥0.005m；Expert是**host-authored diagnostic，不是CaP，不是plate-drawer**。同一公开seed101反复调试，即使job写purpose=holdout，也不能当独立holdout基准。

| Attempt / 变化 | 实际结果 | 状态与证据 |
|---|---|---|
| broker-attempt-101，relative PYTHONPATH=src | 初始化sim_exit1，无Episode，wrapper读缺ref又FileNotFound | FAILED；production-broker.log及原sim.log；broker exit0不等于成功 |
| broker-attempt-101-import-fix，absolute PYTHONPATH，pose budget240 | timeout LOCAL_IK_NONCONVERGENCE；240actions/241states | FAILED任务/PARTIAL失败记录链；c295e0d4…、Judge error/null；production-broker-import-fixed.log |
| broker-attempt-101-longer，同pose仅budget1200 | failed JOINT_LIMIT，trace_complete=true | FAILED；610f7a8c…、EXECUTION_FAILED:JOINT_LIMIT；production-broker-longer.log |
| broker-attempt-101-position，position x+0.01m | completed、25actions/26states、TCP_DISPLACEMENT_MET | **PASS接口smoke**，不是任务准入；production-broker-position.log、harness-job.json、verdict.json、native-parent/native/episode-ref.json |

成功Episode **bd56eac2effa2960e29b1c3331aa41b282fe39adef742104267bbeb5bbc3657c**；Judge receipt **f65879358d84aa3916abf8cfab49c2660c26ebed4ed31f14c5f215af0ed42e44**；checked graph **906e5f378649db9121194c7f45db437aac2cc6ea5b31b739ed58784d579f0412**。store= N/scene/store/sha256/<前2位>/<SHA>.json。本次只读hash匹配、receipt指同Episode；A/source-pin-readback.json的11模块与当前source一致。原episode-ref judgement/task_success仍unverified/null，单独Judge receipt才给success；不改raw。

| 模型调用 | 终态 / 预算 | 证据 |
|---|---|---|
| author a667b927… 8000/high | FAILED；HTTP200 response.incomplete/max_output_tokens，8000output；**非HTTP500** | N/judge-failure-8000.json；judge-provider-work/judge_author/a667b927…/receipt.json |
| author bd0d5534… 12000/high | FAILED；运行记录response.failed/other，receipt exit1，内部根因UNKNOWN | N/judge-author-budget-12000/ 下receipt与transport-terminal.json |
| author a2267d2e… 12000/low | 生成PASS complete；8783output/7147reasoning | N/judge-author-low-12000/ 下receipt |
| reviewer788b11a8… 12000/low | 生成PASS complete；7539output/4142reasoning、独立session | N/judge-provider-work/judge_reviewer/ 下receipt；A/artifact-readback.json |
| JudgeCompiler final | 流程记录PASS，candidate1 frozen/ready_for_cap；报告5 deterministic cases，4reviewer cases | N/judge-build-final-result.json；本审计**未读hidden Judge/holdout** |

freeze=9ab749cc4fffee5cfbb583dce7ac847e5d0bd8d93f6a250dff5afba9b4dd1ab8。author/reviewer sessions分别01a25698…/01a2569c…，request_sha不同，完整metadata见artifact-readback.json；隔离原文 **fresh CLI session; read-only sandbox; not same-user read isolation**。只能证明独立sessions已记录，不全面认证同用户filesystem读取隔离或所有极端判据能力。全部历史模型失败与unknown费用保留。

### 同源回放与HDF5：本次只读重新核对

| 项 | production接口smoke | historical full-state replay |
|---|---|---|
| states/actions | 26/25 | 11966/11965，未截trajectory |
| views | head/left_wrist/third_person，各7frames@30fps | 三视图各100frames@1fps |
| frame_map/source steps | 21条；各0…24每4steps | 300条；各0…11880每120steps；原states保留末step11965 |
| HDF5 | N/production-episode.h5，916338bytes | N/replay-1fps.h5，51948193bytes |
| SHA256重算 | 1c272cf5153e6bd3dbbdadd1f8a7dfebdce98e89f47b9421bbc76a333add20a9 | c4204750bf1ede1579ab83de0a16f796977033d4d5bbbd9521880bc63d16ad34 |
| read-only检查 | N/N+1、step/time单调、帧号连续、图像time精确匹配state、相邻frame intervals、RGB/extrinsics数量全部PASS | 同左PASS；低频末帧后85controls仍保留，不是删除action尾部 |
| state playback | Manifest verified、zero physics/root-joint-link readback记录；本审计未重新跑MuJoCo | 同左；source ref f7a8e8c169285da42c7594e2c9ff92476f1b9abed3c3f7bf55db858e459a73d2 |
| 其他边界 | ActionReplay unverified；wrist遮挡未接受；完整dataset gate NOT EXECUTED | 同左；旧fixture回放不是新capture/plate/CaP |

证据：A/artifact-readback.json、source-pin-readback.json；N/production-alignment.json、production-hdf5.json、production-render.json、replay-1fps-alignment.json。本sidecar重新read-only hash/time/interval检查与现有报告一致，没有导出或重编码。

直接查看既有N/camera.left_wrist-3-production.png，大片黑色housing遮挡，**可见性未接受**。0/3/6图片只是TCP smoke采样，不是抓取前/抬起后/松爪后三时刻——它没有这些动作。

历史${WORKSPACE_ROOT}/datafarm-mujoco-wrist/runs/wrist-e2e/capture/episode.json是**ref wrapper，不是state正文**；正文按f7a8…解store。H/generic-all-views.h5、generic-all-alignment.json三视角各2992frames@30fps是另一个回放产物，不与N的100frames相加，也不算新trial。

## 5. 历史证据的冲突与可读性

- RobotModel raw final SHA24322caae041a4b9965d0d35a687ffc26e197247ef4691dde86f5faa0a78a4fd、failure640d3ffb6eb09a80db2b3a23208a85a99b440b32dcd1b5f51b2982f43e2f2c31，本次匹配summary；只证明原记录字节没变，不重做硬件校准。
- RTX Manifest SHA b9366271184d2b9068390f9acc0cf6da1c5452968829e1af485106c48b6ff187，本次12streams/252frame_map/status全ok；synthetic aborted不能准入。
- A-Line verify JSON SHA08cf5c3a81c382230dd7f9ff356088bef47d3a7a59ff9d65871cc457cc90cbe0，8PASS+testsSKIP；pytest-a-line.txt另36pass/19subtests，不能改写这次SKIP。README穿透0.18mm、verify.out61µm、check.json58µm，缺匹配run metadata，原因UNKNOWN，分别引用。
- scene1b报告生成时check未跑，后续check54µm/stable=true；sandbox布局后续check61.922mm/stable=false；不是同一布局互相翻转结论。
- server-cap-state summary HDF540b739b60abd322228d2c274b27a9adf66296701cd909e7bf205658283858c11、270816bytes、state-video211frames@24fps、H3 124frames@24fps；原HDF5不在该verification目录，本次只读summary，不说已raw读回。H3 fidelity not_accepted且upstream-only。
- NVIDIA cube初期缺payload/texture，mirror503后人工30/30BOM；CC-BY-4.0、revision99bb6c7c…、64.663mm/0.056423kg。robot1203 archive6e1817f8c209246116701da954946c620410b71325d77b34eb29b5d6ea6ba4ae。都是历史获取报告，不能给机器人unknown许可套SimReady标签。

## 6. 软件、CI与尚未执行事项

| 证据 | 原始结果 | 当前结论 |
|---|---|---|
| N/integrated-regression.log | 258pass、16subtests、84.22s，无skip记录 | targeted相关集合PASS；log自身缺完整argv/HEAD，结合运行docs归属；**非full-suite** |
| N/hdf5-regression.log→hdf5-regression-fixed.log | 1fail/10pass（frame_map缺intrinsics/extrinsics）→11pass/9.20s | 失败后fixture修复保留，非模型/物理成功 |
| C/native-full-tests.log | 19fail/1433pass/19skip/34errors/145subtests、670.47s | **FAILED**，不报全绿 |
| C/native-git-fixed-tests.log | 2fail/95pass/2errors、7416.51s | **FAILED终态**，旧“still live”报告过时；source changed while creating snapshot明确；phase stopped≠done、2setup缺stderr，原因待定 |
| C/attribution-readonly-20261208/REPORT.md | Git-pointer、Windows concat、主干219≠220、PRoot/dev/shm等对照 | 只接受已做对照范围；34errors不全部断言Git，未发现WIP因果不等于无回归 |
| PR57 run48116887009 | Python3.11.18；1fail/1570pass/47skip/161subtests、486.63s | **FAILED，非merge-ready**；scene_job→fixture record→run_expert SCENE_EXPERT_PROTOCOL_ERROR；bwrap available，worker stderr未露，根因UNKNOWN |

CI：[pr57-ci-failure.log](pr57-ci-failure.log):5–9 Python、97–98 protocol、127 summary；[run48116887009](https://github.com/Marcoskk7/datafarm-lite/actions/runs/48116887009)、[PR57](https://github.com/Marcoskk7/datafarm-lite/pull/57)。协调者通过 gh pr checks 实际读取两个 CI 均 fail；本sidecar直接可读最新日志，不猜另一run ID/统计或之后实时状态。本阶段没有修复或复跑。

**NOT EXECUTED/UNKNOWN**：本次empty-cache在线资产链；CaP plate-drawer策略；3dev+5独立holdout；plate完整释放入抽屉/撤离1s稳定；完整applied-action replay；生产dataset独立准入；新RTX环境重新初始化；旧服务器卷现存核验；新服务器完整复现。

## 7. 审计结论

已证实的是各自限定范围：本地native真实TCP接口链、同源回放/HDF5对齐、历史model一致性与A-Line scene检查。run-1206是最完整的**历史报告基线**，不是当前raw全面核验后的PASS基线。PR57 CI明确失败、腕部visibility未接受、ActionReplay未验、plate/CaP留出未执行；**不能报告端到端通过或merge-ready**。
