# TCP 与 G2 夹爪三轴

只在写抓取/接触代码、定 TCP 或换算夹爪开度时读。

## TCP

- TCP = `left_end_link`（右臂 `right_end_link`），由 profile 的 `model_tcp` 选中；它是 URDF
  命名末端帧，不用 link 原点顶替。
- 固定关节 `left_end_joint` 把它挂在 `left_link6` 上，沿 link6 局部 z 偏 `0.2466 m`。
- 夹薄件时注意：指垫平面在 TCP 原点后方约 `80.6 mm`（TCP 系 `x ≈ -0.0806`），
  按这个偏移算下降深度。

## 关节

| 关节 | 类型 | 行程 | 速度上限 | 下发 |
|---|---|---|---|---|
| `left_g2_joint`（主） | prismatic | `0–0.072 m` | `0.2 m/s` | 可下发 |
| `left_g2_left_joint` | prismatic `+Y` | `0–0.0366 m` | `0.2 m/s` | **mimic ×0.5，只观测** |
| `left_g2_right_joint` | prismatic `−Y` | `0–0.0366 m` | `0.2 m/s` | **mimic ×0.5，只观测** |

两指在 URDF 里是 `mimic joint="left_g2_joint" multiplier="0.5"`，由主关节跟随；
把从动关节放进目标会被绑定层拒绝。

## TCP 帧内的三轴（实测，q=0 时与基座系重合）

- `+X`：接近方向，也是关节 6 的滚转轴与主关节虚拟滑轴；
- `±Y`：钳口闭合行程，两指各沿 ±Y 滑动；
- `Z`：指垫宽度方向。

## 开度

- 映射由碰撞包络推导（`q = joint_offset + joint_per_m · width`），不写死；
  `observe().gripper.width_m` 是实测，不是目标值。
- `move_gripper(1)` 开到标定最大开度，`move_gripper(0)` 闭合到最小；
  整数命令按不超过 20 mm/s 的宽度参考执行，仍受宿主限位与预算约束。
- 返回 `blocked` 只说明运动停滞：可能碰到物体，也可能夹空或到限位。抓没抓住用
  短距离抬升后的实测保持确认，再横移。

## 关节限位（URDF 权威，供规划参考）

| 关节 | lower (rad) | upper (rad) | velocity (rad/s) | effort (N·m) |
|---|---|---|---|---|
| `left_joint1` | −3.1416 | 2.0944 | 3.14 | 18 |
| `left_joint2` | −2.9671 | 0.17453 | 3.14 | 18 |
| `left_joint3` | −0.087266 | 3.1416 | 3.14 | 18 |
| `left_joint4` | −3.0107 | 3.0107 | 6.28 | 3 |
| `left_joint5` | −1.7628 | 1.7628 | 6.28 | 3 |
| `left_joint6` | −3.0107 | 3.0107 | 6.28 | 3 |

右臂同名换 `right_` 前缀，数值以双臂 URDF 为准（`87544e307494`）。限位余量按
`configs/joint-margin-requirements.json`（SR-006）报告。
