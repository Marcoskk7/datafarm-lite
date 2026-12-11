# Iteration02 独立 HDF5 / Physical Ground Truth QC — 最终六条

**最终结论：Data QC PASS；Task / Physical Ground Truth NOT_PASSED（0/6）。**

本报告只审核本轮新 A/B Dev。12 个 HDF5 全部只读加载；不把 capture、producer stage PASS、Judge 自报或 callback 源码路径当作任务成功。

## 1. 最终覆盖与数据 QC

- **6/6 Episode、12/12 HDF5 PASS**：A 三条（含 verification child A3）+ B 三条；inventory/source/ref/H5 无缺项、无未列项。
- **1920 帧周期 RGB** 全量解码，与 HDF5 像素逐帧相等，最大绝对误差 **0**；**12 帧 terminal RGB PNG/HDF5** 逐像素相等。
- 两路相机 `camera.head` / `camera.left_wrist`，共 **12 streams**：intrinsics、source binding、周期/terminal 时间、原 states 重算 extrinsics 通过；最大矩阵误差 < 1.4e-15。
- states N+1 / actions N、requested/applied 数值、rawaction 与 pre-govern→governed→readback receipt、元数据、SHA 校验通过。**78 个审核输入重新哈希，未改变**。
- 全部相机 Depth 未启用（NOT_APPLICABLE），不声称 Depth 已验证。

| 案例 | 路径标识 | states / actions | 周期 RGB / terminal | Data QC | Physical GT | recorded termination（非成功证据） |
|---|---|---:|---:|---|---|---|
| A1 | `a-0001-s18109` | 501 / 500 | 252 / 2 | PASS | NOT_PASSED | CONTROL_POSITION_UNACHIEVABLE |
| A2 | `a-0002-s14970` | 501 / 500 | 252 / 2 | PASS | NOT_PASSED | CONTROL_POSITION_UNACHIEVABLE |
| A3 | `a-0001-s17795` / verification-round | 501 / 500 | 252 / 2 | PASS | NOT_PASSED | CONTROL_POSITION_UNACHIEVABLE |
| B1 | `a-0001-s18109` | 773 / 772 | 388 / 2 | PASS | NOT_PASSED | SPEED_LIMIT |
| B2 | `a-0002-s14970` | 773 / 772 | 388 / 2 | PASS | NOT_PASSED | SPEED_LIMIT |
| B3 | `a-0003-s17795` | 773 / 772 | 388 / 2 | PASS | NOT_PASSED | SPEED_LIMIT |

## 2. A3 lineage 与尾动作覆盖

- A3 源：`runs/experiment-a/verification-round/rollouts/a-0001-s17795/native-parent/native/episode-ref.json`；导出：`hdf5/experiment-a/verification-a-0001-s17795/`。
- 已逐条核实 `parents[0]=native` → `[1]=native-parent` → `[2]=attempt` → `[3]=rollouts`；六条 `harness-job.json` 均实际位于 **attempt**，purpose=dev。A3 Episode attempt 为 `a-0001`；按完整目录 + Episode ref 区分，不误合并。
- A 两相机最后观测 interval `[496,500]` 覆盖 actions **498、499**，terminal step **500 / 4.166666666667 s**。
- B 两相机最后 interval `[768,772]` 覆盖 actions **770、771**，terminal step **772 / 6.433333333333 s**。
- 这里的覆盖是完整区间端点/source-state 绑定，不表示每个 120Hz 动作都有独立图像。周期恰好命中终态不要求像素不同，也不证明 fresh callback 被执行。

## 3. 独立物理负结果（0/6）

- 使用原 publicTask/source 参数：block root lift ≥ .05 m、transfer ≥ .03 m、target XY [.09,-.12] tol .012 m、release width ≥ .055 m、retreat ≥ .08 m、supported stable tail ≥ 1 s（speed ≤ .01 m/s），sampled penetration ≤ .003 m。
- 六条 block root lift < 8e-16 m，horizontal transfer < 2.5e-12 m，终态 target error ≈ **.040000007 m > .012 m**。lift→transfer→release→retreat→stable 成功链均未发生：**NOT_PASSED**。
- A 首实际 TCP approach 未满足其记录目标；B 首 approach 到达记录目标，但不是原 publicTask 的完整 pregrasp/操作成功。未找到明确 pregrasp 标签不等价于证明从未接近；不造 phase/case。
- **A1/A2/A3 均有严格 source joint bound 负结果**：`left_joint6` 下界 -3.0107 rad，最小 -3.0107000811364504，steps **320、322、324**，超出 **8.113645e-8 rad**。保留原始数值，不以 runtime slop 放宽任务判据。
- B 三条各有两次 **实际 gripper width 速度违规**（0-based action index）：

| 区间 | 实际 width 差分速度 m/s | request 限值 m/s | master predicted / measured qvel |
|---|---:|---:|---:|
| [470,471]（闭合） | .035248276720070 | .012 | .011223624397346 |
| [771,772]（终段打开） | .024963403269463 | .012 | .007923608389563 |

速度由相邻 raw states 的实际 width / 实际 dt 独立重算，并用 source URDF opposing finger axes + 两 finger 实际 q 差分交叉核对；两次均超过原 postcheck 的 displacement epsilon。master qvel 较小不能证明两 finger width 安全。源 governor 不包含实际 width 差分检查；原 postcheck 报告与重算相符。

- cycle-end contact coverage 完整；最大 sampled penetration ≈ **3.329153e-6 m < .003 m**，但只证明采样时刻，**不证明 solver substep safety**。
- A 三条 raw state trace 相同；B 三条也相同。六条实际产物不等价于六条不同轨迹，不给 diversity PASS。

## 4. Callback 源审核 ≠ pixel binding ≠ physical pass

- 只读审核 `terminal_capture.capture_view` 和 `tools/render_native_mujoco.py`：callback 调用、终态 restore/place/update_scene/fresh render.copy、同步持久化和 encoder flush 顺序存在。
- 该源码审核为 **SOURCE_AUDITED_ONLY**。本轮 manifest 无 callback 源 SHA / 独立 invocation count，不能证明这12帧实际调用了当前这一份源码。像素/state/event 绑定 PASS 单独保留。
- 已查看六行 terminal contact sheet：A wrist 暗、B wrist 近场表面主导；**不宣称 appearance/occlusion/photorealism 通过，不做相机修复**。
- A3 worker 文件完成后的 child ledger 登记错误来自用户说明，ledger **NOT_AUDITED**；本审核已独立证明文件通过，主线自行补 ledger。

## 5. 证据、保留与停止

- 原始完整结果（不改写）：[final-01 JSON](hdf5-independent-qc-final-01.json)、[原始 MD](hdf5-independent-qc-final-01.md)、[全部 Ground Truth](hdf5-independent-qc-final-01-groundtruth.json)。
- 精简结构化结果：[正式 JSON](hdf5-independent-qc.json)；每条 Ground Truth 独立保留：
  - A1: [groundtruth-a-a-0001-s18109-02.json](groundtruth-a-a-0001-s18109-02.json)
  - A2: [groundtruth-a-a-0002-s14970-02.json](groundtruth-a-a-0002-s14970-02.json)
  - A3: [groundtruth-a-a-0001-s17795-02.json](groundtruth-a-a-0001-s17795-02.json)
  - B1: [groundtruth-b-a-0001-s18109-02.json](groundtruth-b-a-0001-s18109-02.json)
  - B2: [groundtruth-b-a-0002-s14970-02.json](groundtruth-b-a-0002-s14970-02.json)
  - B3: [groundtruth-b-a-0003-s17795-02.json](groundtruth-b-a-0003-s17795-02.json)
- [Terminal contact sheet](hdf5-independent-qc-terminal-contactsheet-02.png)；[发布记录](hdf5-independent-qc-publication-02.json)。
- 已保留全部增量/失败报告、v04 reviewer 和正式报告上一版本 `hdf5-independent-qc-before-final-publication-02.md/json`。
- 未修改 source Episode/H5/inventory/源码；未读旧 private/Holdout/hidden Judge，未调 API/physics，未创建新 Episode。**最终六条 QC 已完成，不再 A3 pending；停止并交回主线提交文档。**

Inventory SHA: `63f2a45600af406888c01fd329133c98ff5c429414dbd1d621d4edf081f68103`
Reviewer SHA: `9d9eede261cf7834ff9cc306e8f5390d4f71b0015676d105ea2eb3a2110cd2a9`
