# 场景生成规格（精简版）

目标只有一个：给定一句话（或 `request.yaml`），产出一个**合法场景**，供 e2e 后续阶段复用。实现细节见
[scene-assembly](scene-assembly.md)，布局字段见 [scene-layout](../ir/scene-layout.md)。

## 合法场景的定义

同时满足以下条件，且全部由主机判定（agent 的自述不参与）：

1. 布局能被解析，节点和机器人与 request 一一对应（薄符合性）。
2. 机器人够得着每个 `reach_targets`（运动学 IK），物体没有越出支撑面、互相不重叠（占地）。
3. Isaac Lab 里静置后稳定、无穿透（`check`），并写出 SceneGraph。
4. 固定视角截图经视觉评审，没有发现明显错误（视觉闸门）。

当前只支持简单桌面场景（例如 block-stack），不做抽屉等铰接容器。

## 流程

```mermaid
flowchart TD
    S[一句话] -->|request stage| R[request.yaml]
    R --> L
    subgraph L[scene_author 多轮循环, 每轮一个新 agent 会话]
        A[agent 在 workspace 写 scene-layout.json] --> P[prepare: 资产 → 碰撞包装 + AssetRecord<br/>资产集合不变则复用]
        P --> K[薄符合性 + IK/占地]
        K -->|通过| C[check: 静置 + 穿透 → SceneGraph<br/>+ 固定视角截图]
        C -->|通过| V[视觉评审]
        K -->|失败| D[诊断]
        C -->|失败| D
        V -->|失败| D
        D -->|文本诊断 + 截图写进 host/| A
    end
    V -->|通过| O[scene-layout.json + scene-authoring-report.json]
    O -->|refs stage| REF[refs/scene.json → 下游 load_scene]
```

每一轮：

1. 拼 prompt：角色指令 + request（去掉 holdout）+ 上一轮诊断（逐行）。
2. 起一个新的 agent 会话，工作目录为 `WORK/workspace/`。会话不在沙箱里运行，仓库可读。
3. 读 `workspace/scene-layout.json`。如果缺失、不是 JSON 或 schema 不对，记为诊断。
4. 资产集合变化时由主机 prepare（缺的资产先 fetch）。
5. 薄符合性检查，加上 plan（IK 与占地，in-process，numpy）。这一步失败就不占用 GPU。
6. 用 Isaac Lab 跑 `tools/scene_assemble.py check`，它读取同一 prepared 目录里的 `plan.json`。
7. check 通过后做视觉评审。
8. 在 `attempts.jsonl` 追加一行，并刷新 `workspace/host/`（AssetRecord、位姿与可达性、上一轮结论、截图）。

接受条件：薄符合性 `ok` ∧ IK/占地 `ok` ∧ check `ok` ∧ 视觉 `ok`。到达 `--max-rounds` 仍未接受就停止。

## 薄符合性（`datafarm.scene.conformance`）

保留的检查：

| 检查 | 失败示例 |
|---|---|
| request 每个物体对应一个节点（`count: N` 时为 `<id>.0..N-1`），没有多余节点 | `missing layout node for request object 'object.block'` |
| Each mapped node's `semantic_tag` equals the request object's `category` | `node 'object.cube': semantic_tag 'cube' does not match request category 'nvidia_cube'` |
| 每个节点至少有规则表要求数量的 `reach_targets`（task_object ≥ 1），否则可达性会被空过 | `needs at least 1 reach targets on this node, found 0` |
| 节点引用的资产在 `assets[]` 里声明，且 `role` 与 request 一致 | `asset 'object.block_a' has role 'background', request says 'task_object'` |
| 节点的 `on` 等于 request 的 `constraints.support` | `support 'floor' does not match request support 'object.table'` |
| 机器人 `package_asset`（以及规则表里给出的 `asset_id`）与 request 的机器人一致 | `layout robot package_asset ... does not match` |

删除的检查：receptacle 必须带 probe、task_object 必须带 randomization、关节类型与开合比例、`asset_sources`。
理由：这些是任务可行性或格式偏好，不影响场景合法性；其中真正会出问题的情况，会在 prepare 或 check 阶段自然报错。
`configs/scene-roles.json` 只保留 `roles.<role>.reach_targets_min` 和 `robots` 映射。

## 视觉闸门

- **出图**：check 通过后，用同一个 Isaac 解释器跑 `tools/scene_snapshot.py`：加载 check 写出的 SceneGraph，
  只写状态、不步进物理，用 Isaac RTX 从 3 个固定虚拟视角（`overhead`、`front`、`behind_robot`，都从避开机器人遮挡的方向看）各渲染一张 PNG。
  视角由 `datafarm.scene.views` 从 SceneGraph 推导（聚焦非 background 节点和机器人基座），不由 agent 指定。
  图片写到 `attempts/<n>/views/`，同步到 `workspace/host/views/` 给下一轮 agent 看。
  单独起进程而不是并进 check：check 跑在不出图的 Newton 物理上，出图需要启动 Kit 和 RTX 相机，两者分开互不影响。
- **评审**：一次多模态调用，输入 request 原文、节点列表（id、语义标签、位姿）和 3 张图，输出
  `{"ok": bool, "issues": ["..."]}`。每条 issue 作为一行诊断 `visual: ...` 回灌给 agent。
  评审调用写进 `agent-calls.jsonl`（component `scene-author/visual`）。
- **接入**：不单独接入 VLM 服务。直接复用现有的 fyp_api 网关（lab30 上 `127.0.0.1:8899/v1`），它已支持图像输入；
  沿用 `adapters/llm/client.py` 的 OpenAI 兼容调用，把 message content 扩展为文本 + `image_url`（base64）。
- **配置**：agent 配置新增 `visual` 节（模型、分辨率、视角列表），端点与其他模型阶段共用同一网关，不经本机中转。
- **失败语义**：评审调用出错时重试一次。仍然失败则本轮不接受，诊断为 `visual could not run: ...`。
- **评审什么**：只评审 check 判断不了的事，比如物体悬空或埋进桌面、尺度明显不对、物体落在机器人身后或画面外、
  数量或颜色与 request 不符。数值层面的稳定性仍以 check 为准。

## 产物与 e2e 接口（不变）

- `WORK/scene-layout.json`：接受的布局。
- `WORK/scene-authoring-report.json`：`accepted_layout = {path, sha256, round, prepared_dir, check_evidence}`。
  e2e 的 `refs` stage 只读这一节。
- `WORK/<prepared_dir>/store/`：SceneGraph 与资产，按内容寻址，下游通过 `load_scene` 复用。
- `WORK/attempts.jsonl`：每轮一行，包含诊断。`WORK/agent-calls.jsonl`：调用与成本账本，并行实验统计成本要用它，因此保留。

## 已删除

| 部分 | 处理 |
|---|---|
| agent 会话的 OS 沙箱（bwrap/proot、可见性探针、仓库快照） | 删除 `entry/scene_author_sandbox.py` 和配置的 `sandbox` 节。“不要抄别的任务的布局”改为角色指令里的规则 |
| `--kinematic-only` | 删除。不跑 check 的布局不算合法 |
| 符合性里的关节、probe、randomization、asset_sources 要求 | 删除，见上 |

保留 `plan`：它是 check 之前的 CPU 前置检查，作用是省 GPU 时间；删掉它会连带改动 `verify_a_line` 和 `mujoco_scene_check`，收益不抵改动。

保留但不再强制：`probes[]`（为空时不跑）、主动/被动关节漂移规则（没有铰接物时不会触发）。

## 后续阶段

1. **并行批跑与踩坑沉淀**：批量入口，一次给 3–5 句话，每句一个独立 `WORK`，check 按 GPU 并发上限排队。
   新建只追加的 `scene-author-known-failures` skill，登记到 `configs/agent-instructions.json` 的 `scene-author` 角色下。
2. **固定接入 e2e**：场景 stage 与具体 task 目录解耦，`refs/scene.json` 作为唯一接口；
   已接受的场景可以直接挂到其他 run 上复用。
3. 已完成（2026-12-12）：agent 路径在 lab30 上从一句话跑到 `refs`，`manual_scene_stage.py` 与 `e2e.manual.json` 已删除。
