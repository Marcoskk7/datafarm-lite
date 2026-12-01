# B 线机器人技能与控制

## 选择机器人配置

| 部署资产 | RobotProfile | 可选工具 |
|---|---|---|
| `airbot_single` | [AIRBOT 单臂](../../configs/robot-skills/airbot-single.json) | `left_end_link` 与 `left_g2_joint` |
| `airbot_dual` | [AIRBOT 左臂](../../configs/robot-skills/airbot-dual-left.json) / [右臂](../../configs/robot-skills/airbot-dual-right.json) | 同侧的 `*_end_link` 与 G2 主关节 |
| `dualxarm` | [xArm 左臂](../../configs/robot-skills/dualxarm-left.json) / [右臂](../../configs/robot-skills/dualxarm-right.json) | 同侧的 `*_link_eef`，当前资产为末端空载模型 |

这些配置绑定到已检查的 URDF 字节。部署工厂将所选 JSON 传给 `IsaacRobotAPI(articulation, descriptor, profile)`，用同一 TCP 控制链生成 `ControlProfile.joint_speed_limits`，再绑定位置控制服务。URDF 更新后重新核对工具帧和关节来源，再更新配置。运行时能力以实际绑定为准。

AIRBOT 双臂和 dual xArm 每次 rollout 显式选择一侧，另一侧留在场景中。当前动作端口的同步双臂控制、互碰检查和协同夹持均是待实现能力。仓库已有的 xArm 部署资产是双臂模型，表中左右配置用来选择单侧；独立的 xArm 单臂资产需要按其 URDF 绑定。若任务要求 xArm 夹持，部署资产需要带有可驱动夹爪及有来源的开度定义。

## AIRBOT 抓取流程

用 `actions.move_gripper(1)` 一次打开到有效最大开度以内 0.1 mm，目标最低为有效最小开度。用 `actions.move_gripper(0)` 闭合到有效最小开度。`capabilities().gripper_binary_commands` 为可用的命令映射。整数命令采用不超过 20 mm/s 的宽度参考，仍受宿主速度、关节位置和执行预算约束。需要指定开度或速度时使用原有的米制请求。闭爪返回 `blocked` 时继续用实测接触和抬升判断是否抓稳。

1. 启动时调用 `actions.capabilities()`。从 `actions.observe()` 读取实测 TCP、物体位姿和夹爪开度。位姿采用 XYZW，距离与开度使用米。以模型 TCP 为定位参考，并检查场景接触字段是否可用。
2. 空爪且接近路径有足够空间时，默认用 `actions.move_tcp`，在请求中设 `open_gripper: true`。先确认能力 `move_tcp_with_gripper_open`，等手臂和夹爪都到位后再下降。需要预先开爪时单独调用 `move_gripper(1)`，搬运和退离按各自目标执行。闭爪后检查实测开度及双指接触。`blocked` 表示运动停滞，承载能力由短距离抬升后的实测保持情况确认。
3. 抬升初段确认负载保持，横移前检查剩余控制步与墙钟预算。横移后复查积木相对 TCP 的位移和转角，再执行放置、开爪、退离与静置确认。

## 腕部相机视野检查

从 `actions.capabilities()["projection_camera_ids"]` 选择 SceneGraph 声明的相机。在接近前和实际预抓取位姿分别调用一次。

```python
request = {"camera_id": "camera.left_wrist", "target_id": "object.block.0"}
if actions.project_target(request)["in_frame"] is not True:
    return
if actions.move_tcp(approach_request)["status"] != "completed":
    return
if actions.project_target(request)["in_frame"] is not True:
    return
actions.move_gripper(0)
```

接口使用同一控制步的实测挂载连杆、目标根位姿和相机标定，输出每个采样点的 `pixel_px`、`depth_m` 与 `in_frame`。默认投影资产根坐标中包围盒的八个角，也可以用 `points_m` 指定最多 16 个目标根坐标局部点。所有点必须在相机前方和图像范围内才返回 true。相机、挂载或包围盒不可用时返回 `in_frame=null` 和原因码。

目前接受无畸变的物理相机，光学坐标沿用 SceneGraph 约定。此接口判断几何出框，`occlusion_evaluated` 为 false。查询计一次 broker 调用，记录进 primitive trace，物理步数不增加。

## xArm 运动流程

确认 `move_tcp` 已开放，用实测 TCP 建立起点，按任务定义的接近、到达和退离位姿发送有界的位置或姿态请求。用动作结果和实测误差核对到达。默认资产的 `move_gripper` 为 false，应在动作规划前识别夹持任务的工具缺口。

## 执行和安全边界

- CaP 端口提供能力查询、观测、TCP 位姿目标和夹爪开度目标。物理步进、驱动参数、限位与速度策略由宿主持有。能力查询消耗一次 broker 调用额度，物理步数不增加。
- `collision_checked_motion=false` 表示当前闭环跟踪没有经过路径碰撞检查。障碍密集或双臂近距离交互场景需要经过部署方验证的路径和互碰约束。
- 启动运动前检查复位后的实测关节状态，确认机械臂已静置且所有关节（含从动关节）在限位内。速度拒绝应通过动作前后的实测状态定位，诊断模式的通过结果仍需严格速度模式复验。
- `observe_with_budget()` 可一次取得实测状态和剩余墙钟时间。收到超时、不可用或未知步进结果时，保留失败记录，由宿主处理重新资格校验。
- 阶段动作还未派发且预算不足时，用 `actions.report_budget_rejection({phase, reason_code, required, available})` 写入 `primitive.jsonl`。原因码为 `WALL_BUDGET`（秒）、`STEP_BUDGET`（控制步）或 `CALL_BUDGET`（次数）。报告消耗一次 broker 调用额度，物理步数不增加。为报告与回收预留调用额度。
- 仿真作业可在可信 `scene_job` 配置设置 `"measured_speed_policy": "report"`，实测超速仍记入控制事件并标记速度未验收，位置与指令限制继续生效。作业可显式设置专家墙钟预算，PRoot 场景作业的总预算上限为 1800 秒。
- CaP 用实测检查点和自检定位失败阶段。冻结的独立 Judge 在终稿提交后判定。

用 [Robot API 绑定检查](robot-auto-binding.md#runtime-integration-check) 验证所选部署资产和 `--profile`。静态绑定核对工具帧与模型来源，抓取稳定性和碰撞表现需要在完整仿真任务中验证。
