# Backend interfaces and compatibility boundaries

This maintains the historical Phase 2 interface comparison, not a certificate that both
backends produce equivalent physics or that all image paths pass. Camera/export
restrictions below describe the original Phase 2 source, not the current I04 exporter.
For the current arbitrary-camera selection and explicit synchronization contract, see
the [Phase 3 I04 Camera Contract](../phase3/iteration-04/02-camera-contract.md). Historical source pins and
bounded dynamic results are in [the phase summary](README.md); detailed reports are
recoverable from its fixed main commit. No task/physics experiment ran in this cleanup.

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
| HDF5 | `/1` 原始 state/action；`/2` 加 RGB；float64状态/时间/位姿、int64步/interval、uint8 RGB；JSON保持原文 | 历史 Phase 2 / 原源码 image export **要求 head + left_wrist 两流同步**（非任意相机）；不是当前 I04 限制 | 任意相机每路选一个 variant，可不同显式采样 grid | `adapters/export/hdf5_episode.py`、`hdf5_frames.py:21–92` |

相机存储 interval `[frame[k].step, frame[k+1].step]` 对应两帧间动作，不是每帧只有一个动作；末帧无后续 interval。两后端图像导出均要求 **120 Hz** Episode control clock，state-only export 允许有效正 clock。TCP位置 m、姿态单位 quaternion_xyzw、revolute rad、prismatic m，不以 joint 序号跨后端对应。

## 必须声明的语义缺口

1. **周期末 contact 完整 ≠ solver 子步完整**；共同 IR 不承诺 force/normal，缺失不是零。`episode_measurements/1` 为可选、需 source-bound/complete 的扩展。不能承诺任意后端/历史 Episode 都有该能力。
2. **历史 Phase 2 的 Isaac 图像 HDF5 与 Native 相机覆盖不对称**：原 run-1206 的 head/third-person 渲染不能推断通过其原源码的 Isaac exporter；该历史 exporter 要求 head/left_wrist。历史结果以对应 attempt/source 的原始 receipt 为准，不能仅凭旧接口限制推断 run-1206 导出失败，也不以当前源码追认。当前 I04 exporter 支持显式任意 `camera_ids`，仅对显式 `sync_group` 检查同步，仍要求来源绑定、完整采样与每路唯一 variant；见 [I04 Camera Contract](../phase3/iteration-04/02-camera-contract.md)。历史源码/原配置应分别复现；本次只澄清范围，不修改 exporter 或历史证据。
3. **State Playback ≠ Action Replay**，几何投影 ≠ occlusion，timing/shape 一致 ≠ 图像质量/任务可见性。
4. static AST 检查证明文件/端口存在、语法有效和已记录 hash，不证明函数语义、安装、隔离或物理结果全部正确。矩阵的语义结论来自源码人工逐项核对，不来自 AST 自认证。
5. Episode `source_sha256` 仅记录实际生产来源。本读回工具保留其值，不以当前 checkout hash 自动替换、不判定旧 freeze 在当前代码仍可运行。
6. agent vendor 是部署选择；本新增工具只依赖现有 IR/导出/标准库和读取时的 h5py/NumPy，无 Codex CLI、LLM、网络或 Agent Runtime 必选项。

## Independent readback entrypoints

```bash
python tools/reproduction_backend_contract.py static --root "$SOURCE_CHECKOUT"
python tools/reproduction_backend_contract.py readback   --store "$EXISTING_STORE" --episode-ref "$EPISODE_REF_JSON"   --hdf5 "$EPISODE_H5" --evidence-type historical-smoke-readback
PYTHONPATH=src:tests python -m pytest -q tests/test_reproduction_backend_contract.py
```

Pass actual paths. `--evidence-type` states scope, not readiness. Readback refuses a
missing store and does not create it, alter source data or run the simulator/Judge.
Output is JSON to stdout; failures exit 2. Save a new external receipt for each check.
A static AST/import or fixture pass cannot certify dynamic behavior.

The exporter/reader must be checked at its actual source pin. The historical Phase 2
comparison does not retroactively include Phase 3 camera or terminal-frame extensions.
Current I04 software contracts and scoped Native evidence are documented separately
in the [Phase 3 summary](../phase3/README.md); they do not certify real Isaac capture
or reclassify the original run-1206 result without its matching receipts.
