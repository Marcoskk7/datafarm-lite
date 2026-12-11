# 控制接口与实际物理量

本报告为当前范围汇总，不替换独立审核原件。远程基线 `1aadcf310f6c370d456269cdc1955fc2c6d7d463`；物理/采集运行源码 `ae01e5b9f8152670ae940c21471fa7d6de923746`，P0 源码 `fe7573f`。全部是**仿真合成数据，非 real-ready**。仅公共 Dev 18109、14970、17795；未运行 Holdout，历史 0/5 未改。

## 结论
控制口径修复在当前Native后端已实测；原Robot Limits保持不变。测量宽度由两个passive follower的仿射距离计算，不拿master target/velocity冒充两指宽度。shadow第一tick预测与实际状态/后检查一致。

P0 run06 + fresh B07：P0-final-verdict-09.json/md限定通过。run06请求.002m/s有1063cycles在原1e-6m epsilon带内，不能称strict .002 PASS；原.012m/s宽度检查通过。当前manual12全量九关节、宽度与动作/时间核对通过qualified。

## CaP速度负证据（本轮暂缓，不改判据）
独立 cap-physical-ground-truth-11.json/md原结论needs_fix保留：每条place8cycles宽度速度>.012，peak .0324016071088m/s。pureTCP不带active gripper-width envelope，Judge true不等于速度合规。用户暂缓后只将此从当前阻塞项移出，不修改raw/原报告/RobotLimits。其他九关节原q与URDF/profile qvel实际核对无违规。

被暂缓的新passive-aperture草稿仅在runtime/deferred-passive-aperture-16/，未提交/激活；不再速度实验。
