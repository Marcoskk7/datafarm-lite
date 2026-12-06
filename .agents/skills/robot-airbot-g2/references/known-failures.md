# AIRBOT G2 已实测失效模式

按"现象 → 原因 → 处理"记录；每条给出证据出处。新坑追加在末尾，不要改写既有条目。

## 1. 漂浮臂：基座悬空

- **现象**：机器人整体比桌面高出约 0.1 m，或碰撞体穿进桌面。
- **原因**：AIRBOT 安装板碰撞是 `physics:approximation=convexHull`，C 型夹开口被填实，
  包络底面比板低 `0.108 m`；拿基座刚体碰撞包围盒底面当支撑面就会抬错。
- **处理**：只用 `configs/robot-mounts.json` 的 `support_face_z_m`；布局写
  `mount {edge, along_m}` 派生 xy 和 yaw，`xy_m` 会被拒绝。
  出处：`src/datafarm/scene/mounts.py`、`src/datafarm/scene/asset_records.py`。

## 2. deinstance overlay 缩放错误

- **现象**：用 overlay 覆盖资产时机器人尺寸不对。
- **处理**：`prepare` 写一个碰撞 wrapper USD，sub-layer 原包并用 `active=false`
  关掉 `hardware_collider_prims`；保留视觉。不要用 deinstance overlay 改尺度。
  出处：`scene_assemble.py prepare` 与 2026-11-19 的 mount 决策记录。

## 3. `left_joint3` 静置下垂

- **现象**：settle 后 `left_joint3` 偏离目标 `0.012745 rad`，按 `joint_tol_active`
  判定会导致所有布局被拒。
- **处理**：关节偏差只记录、不作门禁（commit `cf390b7`）；限位余量按 SR-006 报告。
  出处：2026-11-18 lab30 首次 GPU 场景检查记录。

## 4. `blocked` 不等于抓稳

- **现象**：`move_gripper(0)` 返回 `blocked` 后直接横移，物体掉落。
- **原因**：`blocked` 只表示运动停滞，可能是碰到物体，也可能是夹到空处或关节限位。
- **处理**：闭爪后用短距离抬升的实测保持情况确认抓稳，再横移。
  出处：`docs/reference/b-robot-skills.md` 的 AIRBOT 抓取流程。

## 5. 从动关节不能下发

- **现象**：把 `left_g2_left_joint` / `left_g2_right_joint` 放进目标被拒绝。
- **原因**：两指是 `mimic joint="left_g2_joint" multiplier="0.5"` 的从动关节，
  只观测、由主关节跟随。
- **处理**：只下发 `left_g2_joint` 或走 `move_gripper`。
  出处：URDF 第 477–491 行；`docs/reference/robot-auto-binding.md`。

## 6. 单臂没有右腕相机

- **现象**：请求里声明 `camera.right_wrist` 被拒或渲染出错。
- **处理**：单臂只声明 `camera.head` 和 `camera.left_wrist`；`right_wrist` 只存在于双臂模型，
  且暂时复用左腕手眼标定，上双臂前不得声明。
  出处：`docs/ir/scene-graph.md`。

## 7. 待核对：`T_link_tcp` 文档值与 URDF 不一致

- **现象**：`docs/ir/scene-graph.md` 的示例写 `tcp.link = left_link6`、
  `T_link_tcp.position_m = [0, 0, 0.1266]`；URDF 的 `left_end_joint` 是 `0.2466`。
- **处理**：以 URDF 和 profile 为准（TCP = `left_end_link`）。示例可能是节选或过时值，
  需要 B 线确认后修正文档；在此之前不要把示例数值当事实。
