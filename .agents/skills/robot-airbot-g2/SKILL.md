---
name: robot-airbot-g2
description: >-
  AIRBOT G2 机械臂（airbot_single、airbot_dual 左/右臂）在 datafarm-lite 中的设备知识索引：
  变体与 profile、基座坐标系与安装标定、TCP 与 G2 夹爪三轴、只读→闭环执行台阶、相机边界、
  已实测失效模式。仅在请求或场景涉及 AIRBOT G2 时加载；不用于 xArm、真机驱动或通用任务适配。
---

# AIRBOT G2（`airbot_single` / `airbot_dual`）

本目录是设备知识索引，按当前步骤读对应文件，不要一次全读：

| 当前要做的事 | 读 |
|---|---|
| 组装场景、摆基座、查 mount 标定 | [基座坐标系与安装](references/frames-and-mounting.md) |
| 写抓取代码、定 TCP 与夹爪开度 | [TCP 与夹爪三轴](references/gripper-and-tcp.md) |
| 验收模型语义或启动闭环执行 | [从只读观测到闭环执行](references/execution-ladder.md) |
| 遇到异常 | [已实测失效模式](references/known-failures.md) |

## 变体

| 资产 | 请求 `robot` | profile | URDF sha 前缀 | mount 键 |
|---|---|---|---|---|
| `airbot_single` | `airbot_single_g2`（默认） | `configs/robot-skills/airbot-single.json` | `d6aa3c4b1942` | `airbot_single` |
| `airbot_dual` 左臂 | 每次 rollout 显式选左 | `configs/robot-skills/airbot-dual-left.json` | `87544e307494` | `airbot_dual` |
| `airbot_dual` 右臂 | 每次 rollout 显式选右 | `configs/robot-skills/airbot-dual-right.json` | `87544e307494` | `airbot_dual` |

完整 sha 以 profile 的 `source_sha256` 为准，这里只写前缀防止抄错。双臂模型每次只选一侧，
另一侧留在场景中；同步双臂控制、互碰检查和协同夹持**未实现**，不得假设可用。

## 硬规则

1. 基座位置只认 `configs/robot-mounts.json` 的显式标定；**禁止**用碰撞包围盒底面（"漂浮臂"）。
2. mimic 从动关节（G2 两指）只观测、不下发；只控主关节或走 `move_gripper`。
3. `blocked` 只表示运动停滞，不等于抓稳；用抬升后的实测保持确认。
4. 跨动作先 `observe()` 再发下一个 `move_tcp`，不复用操作前的缓存位姿。
5. 执行台阶 R0 → R1 → R2 → R3 逐级通过，失败留在本级修，不跳级。
6. 相机内参、外参和光学约定以 [SceneGraph 接口](../../../docs/ir/scene-graph.md) 为准，本目录不重抄。
7. 路径没有做碰撞检查（`collision_checked_motion=false`）；速度、限位和物理步进在宿主手里。

任务逻辑不在这里：抓取流程见 [B 线机器人技能](../../../docs/reference/b-robot-skills.md)，
绑定细节见 [Robot API 自动绑定](../../../docs/reference/robot-auto-binding.md)，
执行入口见 [全场景执行](../../../docs/reference/scene-rollout.md)。

数值以 URDF 为权威。URDF 换版后 references 里的数值必须重核；测试只拦 sha 与 mount 键漂移，
不拦关节限位等数值漂移。
