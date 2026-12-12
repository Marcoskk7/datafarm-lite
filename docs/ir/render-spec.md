# RenderSpec `datafarm.render-spec/1` 与 RenderManifest `datafarm.render-manifest/1`

渲染请求从一条 episode 的 `state_trace` 出发，指定视角、材质、光照和变体，产出图像。渲染器只读状态流，不跑物理，也不改几何、碰撞、动作和接触。

两者都是 A 线普通 JSON（不套 kernel 信封），校验在 `src/datafarm/ir/render_spec.py`。RenderSpec 只有外观字段（视角、材质槽、灯光），几何、位姿、运动不是它的字段，所以任何变体在结构上都改不了它们。渲染产物和帧映射记在 RenderManifest，由 B 线图像 HDF5 导出读取。原始 Episode 保留录制时的帧映射，准入仍由 `datafarm.gate-receipt` 完成。

`newton_warp` 可在无 Kit 的环境中使用。它读取相同的相机标定与 Episode，只支持单组资产材质和后端默认照明。RenderManifest 记录实际后端和版本，图像导出会校验其与 RenderSpec 一致。

## RenderSpec 字段

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `schema` | 是 | 固定 `datafarm.render-spec/1` |
| `episode` | 是 | ArtifactRef，被渲染的 `datafarm.episode-ir` |
| `scene_graph` | 是 | ArtifactRef，该 episode 的 `datafarm.scene-graph/1`；物理相机和材质槽据此解析 |
| `engine` | 是 | `"isaac_rtx"` 使用 Isaac Sim RTX，`"newton_warp"` 使用 Isaac Lab 的 Newton 相机渲染 |
| `views` | 是 | 非空视角数组，见下 |
| `materials` | 是 | 材质覆盖数组；可为空 |
| `lights` | 是 | 灯光数组；SceneGraph 不带灯光，所以每个变体至少要用一盏 |
| `variants` | 是 | 要产出的组合，非空，见下 |
| `output` | 是 | `{format: "mp4", codec: "h264", crf: 0..51}`；文件位置由 ArtifactStore 决定，本文件不带路径 |

`views[i]`：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `view_id` | 是 | spec 内唯一，如 `head`、`third_person` |
| `kind` | 是 | `physical`：SceneGraph 里声明的物理相机，内外参全部取自该相机；`virtual`：渲染时新建 |
| `camera_id` | 视情况 | `physical` 必填，对应 SceneGraph `cameras[].camera_id`；`physical` 不得再给 `pose` / `intrinsics` |
| `pose` / `intrinsics` | 视情况 | `virtual` 必填：世界系 Pose（OpenCV 光学系：z 前、x 右、y 下）与 `{fx, fy, cx, cy, width, height}` |
| `fps` | 是 | 必须整除 120。默认取相机的 `fps`；`render_episode.py spec --fps N` 让所有视角按 N 渲染（A/B 联调首版 30，即每 4 个控制步一帧） |
| `near_clip_m` | 否 | RTX 近裁剪面到光心的光轴距离，单位米。缺省时使用 0.04 m，显式值须大于 0 且小于远裁剪 1000000 m。当前 Newton Warp 不支持该字段。 |

分辨率由 `intrinsics.width/height` 决定，不另设字段。

用 `render_episode.py spec --variants` 生成清单时，可在外观参数表添加 `"near_clip_m_by_view": {"left_wrist": 0.04}`。生成器把被选视角的值写入 RenderSpec，字段随 RenderSpec 的摘要绑定到 RenderManifest。近裁剪只作用于渲染，与 SceneGraph 相机标定和 Episode 的状态及动作坐标无关。

`materials[i]`：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `material_id` | 是 | spec 内唯一，如 `plate.ceramic` |
| `slot` | 是 | SceneGraph 节点的 `semantic_tag`（小写类别标识符），且场景里必须有该标签的节点 |
| `params` | 是 | `{base_color: [r,g,b] ∈ [0,1], metallic: 0..1, roughness: 0..1}`，绑定为 OmniPBR 并覆盖该槽下所有节点的全部网格 |

保持资产原材质的写法是不把该槽放进变体的 `material_set`，所以没有 `mode` 字段。

`lights[i]`：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `light_id` | 是 | 如 `dome.warm` |
| `type` | 是 | `dome` / `distant` / `sphere` |
| `intensity` | 是 | > 0，USD `inputs:intensity` |
| `color_temperature` | 是 | 1000–15000 K，启用色温 |
| `pose` | 视情况 | `distant` / `sphere` 必填，世界系；`dome` 不得给 |
| `radius_m` | 视情况 | `sphere` 必填 |

`variants[i]`：

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `variant_id` | 是 | 如 `head.m0.l1`，对应 `frame_map[].variant_id` |
| `view` | 是 | `views` 中的 `view_id` |
| `material_set` | 是 | 生效的 `material_id` 列表，可为空，同一槽最多一个 |
| `light_set` | 是 | 生效的 `light_id` 列表，非空 |

## RenderManifest 字段

一次渲染的产物清单，由 `tools/render_episode.py` 写出。

| 字段 | 说明 |
| --- | --- |
| `schema` | 固定 `datafarm.render-manifest/1` |
| `render_spec` / `episode` / `scene_graph` | 输入的 ArtifactRef |
| `engine` | RTX 为 `{name: "isaac_rtx", isaac_sim, isaac_lab}`，Newton 为 `{name: "newton_warp", newton, isaac_lab}`，记录实际运行的版本 |
| `streams[]` | 每个变体一条：`{variant_id, view_id, camera_id, video, intrinsics, extrinsics, frame_count}`；`video` 是 `video/mp4`，`extrinsics` 是逐帧 `T_world_camera`（OpenCV 光学系）JSON |
| `frame_map[]` | `{camera_id, variant_id, frame_index, control_step, status, intrinsics, extrinsics, image}`，`status` 为 `ok` / `missing` / `error`，后两者带 `reason`。三个 ref 指向该条 stream 的文件 |
| `state_playback` | `{status: verified/failed/unverified, max_position_error_m, max_joint_error, tolerance_m, notes}`：回放后从仿真读回的位姿、关节与 `state_trace` 的最大偏差。Isaac 渲染另记 `max_rotation_error_rad`（实体根姿态）、`camera_placement`（每路相机读回位姿对目标位姿的最大位置/旋转偏差，腕部相机即逐帧朝向核对）及对应容差 |

虚拟视角的 `camera_id` 是 `view.<view_id>`。校验会检查每个变体都有对应的 stream，`frame_index` 从 0 起连续，`control_step` 依次为 0、120/fps、2·120/fps……

## 示例（2 视角 × 2 材质 × 2 光照 = 8 个变体，节选）

```json
{
  "schema": "datafarm.render-spec/1",
  "episode": {"kind": "episode-ir", "sha256": "…", "media_type": "application/json"},
  "scene_graph": {"kind": "ir.scene-graph", "sha256": "…", "media_type": "application/json"},
  "engine": "isaac_rtx",
  "views": [
    {"view_id": "head", "kind": "physical", "camera_id": "camera.head", "fps": 10},
    {"view_id": "third_person", "kind": "virtual", "fps": 10,
     "pose": {"frame_id": "world", "position_m": [1.2, -0.8, 1.4], "quaternion_xyzw": [0.1, 0.3, 0.2, 0.9]},
     "intrinsics": {"fx": 320.0, "fy": 320.0, "cx": 320.0, "cy": 240.0, "width": 640, "height": 480}}
  ],
  "materials": [
    {"material_id": "plate.ceramic", "slot": "plate",
     "params": {"base_color": [0.9, 0.9, 0.88], "metallic": 0.0, "roughness": 0.35}},
    {"material_id": "plate.steel", "slot": "plate",
     "params": {"base_color": [0.8, 0.8, 0.82], "metallic": 1.0, "roughness": 0.2}}
  ],
  "lights": [
    {"light_id": "dome.warm", "type": "dome", "intensity": 1000.0, "color_temperature": 3200},
    {"light_id": "dome.cool", "type": "dome", "intensity": 1000.0, "color_temperature": 6500}
  ],
  "variants": [
    {"variant_id": "head.m0.l0", "view": "head", "material_set": ["plate.ceramic"], "light_set": ["dome.warm"]},
    {"variant_id": "third_person.m1.l1", "view": "third_person", "material_set": ["plate.steel"], "light_set": ["dome.cool"]}
  ],
  "output": {"format": "mp4", "codec": "h264", "crf": 18}
}
```

## 与 B 线录制的绑定

`tools/render_episode.py spec --episode` 直接读 B 线录制输出的 `episode-ref.json`：顶层 `episode_ref`（兼容旧的 `episode`）；引用为 null 时带上 B 线的 `reason_code` 报错。场景只按 Episode 的 `setup.scene_ref` 加载，工作目录的 `check.json`（若有）和 RenderSpec 的 `scene_graph` 都必须等于它；`prepared.json` 解析出的资产记录和节点表必须与 `setup.asset_refs`、`setup.node_ids` 一致。`spec` 和 `render` 两步都做这项核对，不一致时在加载 Isaac 之前报错。原始 Episode 不改，`frame_map` 只留在 RenderManifest。

120 Hz 控制、30 fps 渲染时，第 i 帧对应 `state_trace[4i]`，第 i 帧到第 i+1 帧之间的动作是 `actions[4i:4i+4]`；按帧号切片动作由 HDF5 导出完成。

## 约定

- **物理视角也由 A 渲染**。B 在 headless `newton_mjwarp` 下只产出状态流，不产出图像。单臂 MVP 的 `camera.head`、`camera.left_wrist` 的每一帧都由 A 从 `state_trace` 回放渲染（没有 `camera.right_wrist`）；腕部相机挂在机器人 link 上（SceneGraph `cameras[].link`），外参随每帧关节状态由 Isaac 的 link 位姿得出。
- 回放只写状态、不步进物理：每帧写入 `state_trace[k].robot` 的关节 q（含夹爪 mimic）、`entities[node]` 的根位姿和该实体自己的 `joints[]`，然后只做渲染更新。只渲染 `control_step` 为 120/fps 整数倍的状态，不插值。
- 一条物理 episode 派生的多个材质/光照变体仍只算一条物理轨迹；变体不改变几何、碰撞、动作或接触。
- 无效帧记 `missing` / `error`，不复制上一帧冒充同步。
- 这是物理渲染，不是照片级重建：不得称为"真实图像"或 real-ready 数据。


## Native MuJoCo

`mujoco_native` 要求同后端已检查的 SceneGraph、完整 sealed Episode、严格匹配的资产包与 runtime。
仅支持一组原始资产材质/后端默认照明；材质和灯光改写及 RTX near-clip 参数不适用。
物理相机与世界系 virtual 视角都可渲染；动态 mount/frame 按记录状态解析，原始 URDF 根 link 别名按 source bytes 恢复。
回放验收逐项检查所有 source states 的 root/joint/link/TCP，不执行物理步；视频 fps 只是采样，不删原始动作或状态。
Manifest engine 为 `{name:"mujoco_native",mujoco:<version>}`。Native HDF5 默认保留全部相机流，每相机恰选一变体，
允许不同 fps 并逐流保存 control_step/time_s/action_interval_steps。状态对齐通过不代表可见性或任务通过；action replay 仍独立。


## Iteration 02: native terminal-event capture (offline replay)

Native production capture is **offline_terminal_event_recorded_state_replay**,
not online photography, physical action replay or real-ready data. `EpisodeRecorder.finish`
seals `termination.event` (`datafarm.terminal-event/1`) with outcome/reason, expected and
last-recorded control step, canonical terminal-state digest and source simulation time.
It does not certify images or task success. Partial final actions have no terminal state;
their unclosed interval is explicit. Old Episodes remain immutable: only explicit
`--allow-legacy-terminal-replay` derives an event and records `event_origin=legacy_derived`.

`tools/render_native_mujoco.py` consumes the sealed event, restores and checks recorded
states without physics steps, renders every periodic view and an independent terminal
image, then waits for the CFR encoder and immutable artifact writes. New RenderSpec
`capture={schema: datafarm.capture-policy/1, terminal_required: true}` is native-only.
Per-view `modalities` defaults to `[rgb]`; `[rgb,depth]` explicitly enables depth.
RenderManifest `terminal_capture` (`datafarm.terminal-capture/1`) binds Episode,
SceneGraph, RenderSpec, event, per-variant camera/calibration/pose, state/time, images,
status/reason and encode/write flush completion. Failure diagnostics persist without
publishing a complete capture. Capture output directories and HDF5 destinations must be fresh.

Periodic `frame_map` and CFR video stay unchanged, strictly on the 120/fps grid. Terminal
RGB is a separate lossless PNG artifact, not another CFR frame; depth is metric optical-axis
distance stored as an NPY artifact with pickle disabled. Every periodic depth sample is also
source-step aligned when depth is enabled. No prior frame is copied to pad an ending.
A stationary image can legitimately equal a prior image; pixel inequality is not provenance.

HDF5 keeps the legacy periodic datasets unchanged and adds per-camera/per-variant:

- `terminal/{rgb,control_step,time_s,T_world_camera}`, source digest/status/artifact refs;
- `terminal/depth` and periodic `depth` only for explicitly enabled depth;
- `observation_intervals/{start_step,end_step,start_time_s,end_time_s,start_kind,end_kind,start_index,end_index}`.

Kinds are `periodic` or `terminal`; terminal index 0 addresses the independent image, not
an invented video frame. Periodic steps 0,4,...,116 with terminal step 118 cover raw actions
through [116,118). At a grid-aligned end, the terminal endpoint replaces the final periodic
endpoint in this interval index (the video remains untouched), with no zero-length interval.
Zero-action Episodes have a terminal image and no action intervals. This is endpoint coverage
at the declared sampling rate, not per-control-step visual/contact coverage.

All semantic timestamps come from the same Episode `state_trace[k].time_s`; completion wall
time is not a camera time. Export checks actual CFR presentation timestamps as well as source
step alignment. `meta.image_completeness=complete` requires bound terminal capture and flushed
artifacts. Native image export rejects missing tails, failed captures or partial source traces.
Legacy non-native image exports retain `unknown_legacy` completeness; state/action export
remains independent. HDF5 explicitly flushes and closes before fresh publication; failures
leave no apparently complete dataset at the requested final destination.

Production usage (new output paths, not original datasets):

```bash
python tools/render_native_mujoco.py --work RUN --episode-ref RUN/episode-ref.json \
  --output RUN/render-terminal-01 --hdf5 RUN/terminal-01.h5
# Optional: --spec RUN/native-spec.json --depth --encode-timeout-s 120
# Only old sealed Episodes: --allow-legacy-terminal-replay (recorded as legacy-derived)
python -m datafarm.entry.episode_export --store RUN/store \
  --episode-ref RUN/episode-ref.json --render-manifest RUN/render-terminal-01/manifest.json \
  --output RUN/terminal-export-02.h5 --manifest RUN/terminal-export-02.h5.json
```

The first command triggers renderer/GPU access and is NOT a software-only test command.
No rendering or physical qualification is implied by passing PNG/MP4/HDF5 software fixtures.
