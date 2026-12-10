# 完整操作链分阶段验收

本报告为当前范围汇总，不替换独立审核原件。远程基线 `1aadcf310f6c370d456269cdc1955fc2c6d7d463`；物理/采集运行源码 `ae01e5b9f8152670ae940c21471fa7d6de923746`，P0 源码 `fe7573f`。全部是**仿真合成数据，非 real-ready**。仅公共 Dev 18109、14970、17795；未运行 Holdout，历史 0/5 未改。

|阶段|manual12 独立GT|真实CaP C01三条独立GT|
|---|---|---|
|接近、闭合|完成；双侧contact建立|完成；不是仅API返回|
|抬升|actual root +.059713821m，411liftcycles双侧|+.069023548m，186liftcycles双侧|
|保持与搬运|278carrycycles双侧，横移.037664651m|93carrycycles双侧，保持到place|
|放置、松爪|释放后table support/no finger|释放后table support/no finger|
|撤离后稳定|121ticks/1.00833s|200ticks/1.66667s|
|原九关节位置/URDF-profile速度|qualified无违规|无违规（宽度速度例外单列）|
|穿透|cycle max.253330mm|cycle max.334401mm|
|速度专项|原报告原值保留|8placecycles/条，用户暂缓，不认证|

**按最新范围：完整物理操作链 INITIAL SUCCESS，manual1/1，真实CaP3/3。** 固定scene重复不可称随机场景鲁棒性。生产Episode未存actualsubsteps/forces，P0可提供配置资格但不能替代本run缺失观测。

证据：manual-online-physical-review-12.json/md；cap-physical-ground-truth-11.json/md；P0-final-verdict-09.json/md。
