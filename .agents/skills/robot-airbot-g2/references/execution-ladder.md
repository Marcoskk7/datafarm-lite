# 从只读观测到闭环执行

只在验收模型语义或启动执行时读。每级通过才进下一级；失败留在本级修，不跳级。

| 级 | 动作 | 谁持有 | 证据 | 失败时 |
|---|---|---|---|---|
| R0 静态解析 | `python tools/discover_robot.py '<urdf>' --profile '<profile>' --output …` | 本机，无 GPU、无 Isaac | binding JSON（`runtime_bound=false`） | 修 profile 或换 URDF |
| R1 活体绑定 | `tools/check_isaac_robot_binding.py --runtime-root … --asset airbot_single --profile … --output …`；加 `--exercise-model-semantics` 测 TCP FK 与 0.2/0.5/0.8 三档开度 | lab30 的 Isaac Lab 3.0 | 绑定 JSON；FK 位置/角度误差 < 1e-4，开度误差 < 1 mm | 重查资产与运行时，不改运行时增益 |
| R2 场景内检查 | `scene_assemble.py prepare` + SceneGraph 的 `checks.settle / penetration / reachability` | A 线 | 检查字段写进 SceneGraph | 重摆布局或改 mount 标定 |
| R3 闭环执行 | CaP `capabilities → observe → move_tcp → move_gripper → project_target`，经 `record_scene_episode` | B 线 runtime | primitive trace、实测误差、预算码 | 按 `blocked` / `WALL_BUDGET` / `STEP_BUDGET` / `CALL_BUDGET` 回退 |

## 各级注意

- **R0**：静态结果只证明结构与模型语义，不证明 USD 依赖、物理响应或相机。URDF 与 USD
  依赖包在进入流水线时由 ArtifactStore 绑定。
- **R1**：`--asset` 只选部署资产，不是机器人注册表。双臂要先选一侧。
  该脚本不评估抓取、TCP 规划、接触或视觉质量。
- **R2**：可达性只证明"某些目标位姿可达"，单次局部 IK 不收敛不能证明全局不可达，
  结论写进 `notes`。`left_joint3` 的静置下垂只记录、不作门禁，见 [known-failures](known-failures.md)。
- **R3**：路径没有做碰撞检查（`collision_checked_motion=false`）；障碍密集场景由部署方
  补路径和互碰约束。`move_tcp` 的目标帧必须已注册，宿主在动作开始时转到世界系并冻结。
  速度策略、限位和物理步进在宿主手里；实测超速只记录，位置与指令限制照常生效。
  阶段动作未派发且预算不足时，用 `report_budget_rejection` 写入 `primitive.jsonl`。
  跨动作边界先 `observe()` 重新读实测关节角，不复用缓存的抓取前位姿。

## 冒烟场景

R3 的最小验证顺序：复位静置确认实测关节在限位内 → 小幅 `move_tcp` 往返（前后、
±Y）→ `move_gripper(1)` 后 `move_gripper(0)` → 再 `observe()` 比对实测误差。
任何一步出现 `blocked`、超时或未知步进结果，保留失败记录并回到 R1 复核，不带着
未确认的状态继续跑任务。
