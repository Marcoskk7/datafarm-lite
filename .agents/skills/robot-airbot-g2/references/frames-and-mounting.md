# 基座坐标系与安装标定

只在下述情形读：组装场景、摆基座、复核 mount 标定，或怀疑"漂浮臂"。

## 两个坐标系不能混

1. **机器人基座系**：URDF 根 link（单臂 `left_base_link`，双臂为 `world` 下的左右基座）。
   mount 标定、关节限位和 FK 都在这里。
2. **支撑面/场景系**：布局、`robot.base_pose` 和相机挂载在这里。SceneGraph 的
   `robot.base_pose` 的 xy 与 yaw 不由手填，由布局的 `mount {edge: "+x|-x|+y|-y", along_m}`
   与安装标定派生；布局里写 `xy_m` 会被拒绝。

## 基座系里的实测几何（q=0）

- TCP 原点在 `(0.2866, 0, 0.2146)`，TCP 姿态与基座系重合。
- 关节轴：joint1 `+Z`、joint2/3 `−Y`、joint4/6 `+X`、joint5 `+Z`。
- 装在 C 型夹上时 `+X` 朝桌面，`−X` 朝夹具一侧。

## 安装标定（唯一来源 `configs/robot-mounts.json`）

| 字段 | `airbot_single` | 含义 |
|---|---|---|
| `support_face_z_m` | `-0.0049` | 压在支撑面上的安装板下表面（基座系 z） |
| `footprint_m` | `[[-0.13325,-0.1385],[0.05625,0.1385]]` | 安装板 xy 占地 |
| `edge_clamp.axis` | `-x` | C 型夹朝外的基座轴 |
| `edge_clamp.edge_plane_m` | `-0.121` | 支撑边必须落到的基座坐标（夹具竖臂内侧） |
| `hardware_collider_prims` | `Geometry/left_base_link/mount_plate_link` | 运行时关掉碰撞的五金 prim |

`airbot_dual` 的键同名、数值不同（`support_face_z_m = 0.0`，footprint 沿 y 加宽），读文件不要抄本表。

**禁止**用基座刚体碰撞包围盒的底面当支撑面：AIRBOT 安装板碰撞是 `physics:approximation=convexHull`，
C 型夹开口被填实，包络比板低 `0.108 m`——用它会得到"漂浮臂"。
`scene_assemble.py prepare` 会拿实测包围盒复核 `robot-mounts.json`；复核失败改标定，不要改布局绕过去。

换机器人包或 URDF 版本时，`support_face_z_m`、`footprint_m`、`edge_plane_m` 和五金 prim 路径都要重量。
