# Iteration03 当前执行计划与范围

本报告为当前范围汇总，不替换独立审核原件。远程基线 `1aadcf310f6c370d456269cdc1955fc2c6d7d463`；物理/采集运行源码 `ae01e5b9f8152670ae940c21471fa7d6de923746`，P0 源码 `fe7573f`。全部是**仿真合成数据，非 real-ready**。仅公共 Dev 18109、14970、17795；未运行 Holdout，历史 0/5 未改。

## 最新有效指示
用户原话：**“速度约束可以先暂缓考虑”**。因此本轮不以速度合规为阻塞项，不更改 Robot Limits、不删除超速证据、不认证速度安全。另用户已澄清上下文问题是本对话窗口，不是仓库 CaP；31f9a3f 已由 d14ff49 revert，不恢复 context projection。

## 已完成与收尾
1. 恢复实际 Native MuJoCo 编译模型、MJB 和运行参数，而非默认模板；Task3.0 P0 独立09限定通过。
2. 修复 measured two-finger aperture 预测/后检查和候选搜索、servo preload；不改机器人限位、物块质量/摩擦/碰撞模型。
3. 新同后端 SceneGraph plan/check通过；新 source-bound Judge10真实生成和冻结。
4. 手写 baseline manual12 完整操作链作为对照；真实仓库 CaP C01 经 SearchRunner→XH→Broker→bwrap 完成三条 Dev，全量独立物理 GT 证实链路。
5. 同 advancing MjData 在线 head/wrist RGB，fresh terminal、host时钟和完成回执；manual12及CaP18109 HDF5已经发布。
6. 处理 export RGB全量内存积累风险；独立核对CaP HDF5；完成当前source CPU测试与lint/audit、报告和普通分支push。

不开展速度专项、全新API搜索、Holdout、大规模采集、训练、Isaac/RTX环境改造、隐藏attachment、PR/main merge。视觉可用性/腕部遮挡单独记为未验证后续项。三公共标签共用固定场景，是三次重复，不是泛化认证。

## 原计划
旧provisional11在 reports/history/provisional-11/，保留旧pending和历史决策，不将其当当前状态。
