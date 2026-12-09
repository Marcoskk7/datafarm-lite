# 双后端公共契约与兼容性（Phase 2 / G15）

## 范围与结论

检查基线：`67a2753cb7760c5e216d1bbb5e5a10342c012557`（PR #57 merge）。本节由独立执行进行静态源码检查、已有 Native Smoke 产物实际读回，以及当前 WSL Isaac 最小运行；没有修改 Harness、CaP、Judge 或 Robot API，没有重新调用 LLM。

**G15：PASS（本任务限定的接口对照与数据读回检查）**。这不是“双后端运行完全兼容”或任务成功证明。fresh05已完成真实最小Isaac Episode与State HDF5字段读回（限定diagnostic PASS），Scene Check与短保持控制FAIL，G17 **PARTIAL**；Isaac图像导出仍 **NOT EXECUTED**，RTX **BLOCKED**。主任务恢复后的 Native Production 结果另报，不能使用本节历史读回替代。

证据目录（本部署，非通用默认值）：
`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction/backend-audit`。

- `static-contract.json`：21 个源码文件语法/指定类端口检查及 SHA-256。
- `backend-contract-tests-final.log`：CPU 静态/合成 readback fixture 回归：21 passed / 4.39s，无 skip。
- `historical-native-contract-readback.json`：真实历史 Episode/SceneGraph/HDF5 读回，不重跑物理。
- `isaac-minimal-03/state.json`、`robot-observations.json` 和 `isaac-minimal-03.log`：现有 WSL 环境真实加载/reset/观察/3 步保持控制。
- `instruction-context/receipt.json`：实际加载的仓库指令及 hash。

## 共享协议与后端差异矩阵

| 模块 | 共享业务契约 | Isaac Lab / Newton | Native MuJoCo | 源码依据 |
|---|---|---|---|---|
| Scene | `datafarm.scene-graph/1`；m/world；资产、runtime、checks 内容引用 | backend 精确 `isaaclab / 3.0.0 / newton_mjwarp`；USD wrapper / source bundle | backend 精确 `mujoco / 3.12.0 / mujoco_native`；转换后 MJCF package bundle | `ir/scene_graph.py`、`adapters/sim/scene_runtime.py`、`entry/native_scene_rollout.py` |
| Robot API | source-bound joint names/限位/TCP/夹爪；暂存目标不代表执行成功 | 对实际 articulation 位置限位、驱动 stiffness/速度 tensor 读回；自动模型夹爪缺驱动时关闭动作能力 | 验证实际模型 joints/bodies，named actuators；速度来自 URDF；没有宣称碰撞检查规划 | `simulation/isaac_robot.py`、`adapters/sim/mujoco_runtime.py`、`simulation/tcp_control.py` |
| Expert | `run(actions)`、观察驱动、显式预算；broker/freeze/source/seed 校验；强 bwrap 与受信 Host 分离 | 已初始化 Isaac host 由 factory 交付 | 精确 backend/runtime/control/scene-check factory；未知 seed 拒绝 | `entry/scene_job.py`、`expert/rollout.py`、`entry/native_scene_rollout.py` |
| Simulation | reset/step 由 Host 持有；未知物理步结果不重试；失败保留 | `dt_s = simulation.get_physics_dt()`；qualified runtime `solver.num_substeps` 显式应用/核验 | 固定 control `1/120 s`、8 physics substeps (`1/960 s`)；fresh runtime reset | `adapters/sim/isaac_control.py`、`scene_runtime.py`、`mujoco_runtime.py` |
| Observation | `control_step/time_s/units/frame_id/entities/robot/contacts` 精确字段；SI、world、XYZW | `SceneMeasurements` 验证完整节点/joint/link；仅 API.observe 没有完整场景测量 | native snapshot 读取 root/link pose、速度、标量关节；内部 WXYZ→IR XYZW | `ir/episode_state.py`、`adapters/sim/scene_measurements.py`、`mujoco_runtime.py` |
| Action | requested vs applied joint targets；`application=actuator_readback`；动作覆盖 `[k,k+1]` | staging → owned step → refreshed measured state | actuator ctrl readback → owned 8-substep cycle → measured snapshot | `expert/episode.py`、`adapters/sim/isaac_control.py`、`mujoco_runtime.py` |
| Contact | 周期末快照；`unavailable` 必须 `rows=null`；coverage unknown/complete/truncated；dist_m | `nacon <= naconmax` 才能证明检测列表完整；查询失败 unavailable；端点可能 null | 遍历 native detected geometry contacts，cycle-end complete；非几何 contact 拒绝 | `ir/episode_state.py`、`adapters/sim/isaac_scene.py:114`、`scene_measurements.py`、`mujoco_runtime.py` |
| Episode | `measured-scene-episode/1`；完整 N actions/N+1 states；source/ref/provenance；录制时 judge/replay 均 unverified | runtime/source/scene 不能借用 native pin | 同理；不能把旧 Episode 改为新 source 或 backfill verdict | `expert/episode.py` |
| Camera | explicit view/variant/camera IDs；OpenCV optical world extrinsics；source-step frame mapping | RTX 或 NewtonWarp renderer，camera 在 env_0；write/forward/render 不走物理；RTX时域预热 | native EGL；restore/mj_forward 无物理推进；支持 physical/virtual source-bound views | `ir/render_spec.py`、`adapters/render/isaac/playback.py`、`tools/render_native_mujoco.py` |
| Judge | `judge-episode/1`；frozen task-contract observation/source binding；只可使用 available evidence | 完整几何/solver-substep测量需额外来源绑定的 `episode_measurements`，不能由末快照猜出 | 历史当前读回 Episode 不含 `episode_measurements`；不等于没有穿透/瞬时接触 | `judge/episode_input.py`、`judge/contract_binding.py`、`kernel/episode_measurements.py` |
| HDF5 | `/1` 原始 state/action；`/2` 加 RGB；float64状态/时间/位姿、int64步/interval、uint8 RGB；JSON保持原文 | 当前 image export **要求 head + left_wrist 两流同步**（非任意相机） | 任意相机每路选一个 variant，可不同显式采样 grid | `adapters/export/hdf5_episode.py`、`hdf5_frames.py:21–92` |

相机存储 interval `[frame[k].step, frame[k+1].step]` 对应两帧间动作，不是每帧只有一个动作；末帧无后续 interval。两后端图像导出均要求 **120 Hz** Episode control clock，state-only export 允许有效正 clock。TCP位置 m、姿态单位 quaternion_xyzw、revolute rad、prismatic m，不以 joint 序号跨后端对应。

## 必须声明的语义缺口

1. **周期末 contact 完整 ≠ solver 子步完整**；共同 IR 不承诺 force/normal，缺失不是零。`episode_measurements/1` 为可选、需 source-bound/complete 的扩展。不能承诺任意后端/历史 Episode 都有该能力。
2. **Isaac 图像 HDF5 与 Native 相机覆盖不对称**：原 run-1206 历史 head/third-person 渲染不能推断可按当前 Isaac exporter 直接导出；当前 exporter 明确要求 head/left_wrist。历史源码/原配置应分别复现。本阶段只揭示差异，不修改 exporter 或历史证据。
3. **State Playback ≠ Action Replay**，几何投影 ≠ occlusion，timing/shape 一致 ≠ 图像质量/任务可见性。
4. static AST 检查证明文件/端口存在、语法有效和已记录 hash，不证明函数语义、安装、隔离或物理结果全部正确。矩阵的语义结论来自源码人工逐项核对，不来自 AST 自认证。
5. Episode `source_sha256` 仅记录实际生产来源。本读回工具保留其值，不以当前 checkout hash 自动替换、不判定旧 freeze 在当前代码仍可运行。
6. agent vendor 是部署选择；本新增工具只依赖现有 IR/导出/标准库和读取时的 h5py/NumPy，无 Codex CLI、LLM、网络或 Agent Runtime 必选项。

## 动态证据：分别报告

| 执行 | 实际结果 | 未验证项 |
|---|---|---|
| 历史 native 产物 readback | PASS：hash校验后读到 Episode `bd56eac2effa2960e29b1c3331aa41b282fe39adef742104267bbeb5bbc3657c`；26 states/25 actions；scene `906e5f…` native3.12；27 dataset 精确值/dtype与 JSON一致；三路各7帧，frame IDs、time、interval、OpenCV位姿shape/单位四元数通过 | 未新建场景/物理/独立Judge；图像像素内容、源 RenderManifest 相机绑定未在本工具复核；不是 restored Native Production |
| 当前 WSL Isaac 最小 | PASS（限定范围）：AIRBOT Single load/reset，4 observations通过 `validate_robot`，3步位置保持控制，dt=1/120；真实GPU Newton/MJWarp，不是fixture/Native fallback | 没有完整SceneGraph/Sealed Episode/Judge/HDF5、不是完整动作轨迹能力；RTX未执行 |
| 当前 Isaac Episode/State HDF5公共契约 | fresh05 PASS（实际最小诊断记录/字段读回）：2states/1action、27datasets精确一致；raw termination failed/JOINT_LIMIT | Scene Check漂移/穿透FAIL；不是qualified Production；图像/RTX未执行 |
| run-1206 | BLOCKED 原样复跑；完整源码可取，实际config/store等缺原件 | 见[历史/Isaac准备度](07-historical-and-isaac.md) |

历史 HDF5 hash 重新核验：`1c272cf5153e6bd3dbbdadd1f8a7dfebdce98e89f47b9421bbc76a333add20a9`。原始录制 judgement/action_replay 仍 unverified，本工具不执行 Judge、不将历史 `production-alignment.json` 的 success 改入原 Episode。

## 可执行的只读入口

```bash
python tools/reproduction_backend_contract.py static --root "$SOURCE_CHECKOUT"
python tools/reproduction_backend_contract.py readback \
  --store "$EXISTING_STORE" --episode-ref "$EPISODE_REF_JSON" \
  --hdf5 "$EPISODE_H5" --evidence-type historical-smoke-readback
PYTHONPATH="$SOURCE_CHECKOUT/src:$SOURCE_CHECKOUT/tests" \
  python -m pytest -q tests/test_reproduction_backend_contract.py
```

参数是部署显式输入，不从旧机器路径自动寻找。`--evidence-type` 必填；fixture/current/historical 标签只是执行范围说明，不授予 readiness。readback不存在的store拒绝且不创建；不改输入数据。输出 JSON 到 stdout，失败退出2；已有报表用新文件名保存，避免覆盖。tests 全部是静态/合成fixture，不需要GPU/模型/受保护Judge；本地真实读回单独保存于证据目录。


### G17历史补测结论（attempt04；外部资源阻塞已由fresh05解除）

完整Episode不能由上述robot-only PASS推出。实际 unchanged layout plan5/5 PASS，但Isaac同后端Scene Check240s超时，栈证明等待默认GroundPlane USD的 `omni.client.copy`；原URL单独TLS握手15s超时，限定缓存没有原文件。因此attempt04当时完整Episode录制/字段动态验证是 **BLOCKED**；该外部获取阻塞在fresh05已解除，不回填04为PASS。详见07文档第6节及 `backend-audit/isaac-minimal-04/state.json`。原minimal03 physics端口PASS与RTX硬件BLOCKED分别保留。

### fresh05补足当前Isaac Episode/State HDF5动态字段检查

最新主worktree执行SHA `d5e6d085761497c19ec9929731ff4ed771d82c4f`。原ground USD+两张纹理在线取得，唯一locator变化`GroundPlaneCfg.usd_path`指向同字节本地原文件。当前Isaac Scene Check实际FAIL（7.596mm drift、6.621mm penetration），失败SceneGraph ref `3953b2…`保持原字节；**未改成PASS**。

使用仓库原 `record_scene_episode`/SceneMeasurements/IsaacRobotAPI/Recorder录制真实最小诊断，sealed Episode **`7c566bec344b8349e8885a12145b1732901017e25ff335b21939d38a9483434f`**，2states/1action，SI/world、9joint names/q/dq、TCP/夹爪、4entity状态和每cycle7contacts；action actuator_readback、完整trace。短保持实际 **JOINT_LIMIT/failed**，原judgement/actionreplay仍unverified，无Judge。

State HDF5 `/1` **`4b3c0289ef772b5d6eb135333f0e178d2dde52f630a94f1ff95565949d1314f9`**；独立readback 27 datasets精确值/dtype PASS。真实运行不是fixture；但本次使用可信Host人工诊断callable，不是强bwrap/Agent Production。无图像字段/RTX/physical acceptance。**G15动态字段范围已补足，G17 PARTIAL：记录通过与物理失败分列，不能READY。** 07文档第7节给出全部路径。

### 最终停止与交接边界

G17为**PARTIAL**：真实最小Episode记录/字段链及State HDF5读回已完成；现有Isaac场景物理检查和短保持控制不合格，不是资源获取失败或Native fallback。04失败、05wrapper失败、05物理/限位失败全部保留。Phase2不再修改physics/criteria/limits，不继续能力实验，不对readback PASS作物理READY推断。后续能力诊断须另立范围。

本次仅交接07/08文档与`test_reproduction_backend_contract.py`增量，原已集成的contract工具不改；无核心变更、无run原件修改/删除。主任务统一commit actual source，独立执行不提交其他并行文件。

## 最终源码与实际动态证据补充

本节最初静态基线67a2753、21fixture测试、historical readback及Isaac05
d5e6d08身份均保留。最终 b7e5d3d exactarchive完整软件回归
1828passed/8skipped/161subtests、0failures/errors；不是把早期fixture改称production。
Native05（b7e5d3d）在新精确锁定环境和恢复资源中实际完成生产链，
`evidence/review-final-native05.json`另一次独立执行核对全部27numeric/text
datasets、三路各7帧decodedRGB、source camera/pose/time/actioninterval、
自包含HDF5及真实strong-bwrap IPC，PASS。

因此G15的最终动态字段依据是当前Native05和真实Isaac05最小诊断记录，
不是只靠历史readback或AST端口存在。Isaac05物理资格/短控制仍FAIL，
G17 PARTIAL；RTX/Isaac图像未验证，跨后端物理轨迹等价未测。
各数据源实际源码不同，不回填或混用source pin。见[最终验收](10-acceptance-report.md)。
