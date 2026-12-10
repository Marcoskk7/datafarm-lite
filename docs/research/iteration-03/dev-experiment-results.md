# 公共Dev实验与对照结果

本报告为当前范围汇总，不替换独立审核原件。远程基线 `1aadcf310f6c370d456269cdc1955fc2c6d7d463`；物理/采集运行源码 `ae01e5b9f8152670ae940c21471fa7d6de923746`，P0 源码 `fe7573f`。全部是**仿真合成数据，非 real-ready**。仅公共 Dev 18109、14970、17795；未运行 Holdout，历史 0/5 未改。

## 真实CaP C01
PRUN-20261210-1628-p3iter03-cap01，真实SearchRunner→XH→Broker→bwrap→scene_job/nativeEpisode。1actor/1candidate/3retainedattempts；0pending/brokererrors。program c344562b9bcfa5c70e8f809c2e53b4434fb393eb55c363bfbeb604087aad51e8，未注入手写initialprogram。

|Dev|FrozenJudge成功|Judge稳定时长s|cycle最大穿透m|EpisodeSHA|
|---|---|---:|---:|---|
|18109|是|2.658333|0.000334401|e9ddc51dfccd59c35380a925dff97b1d939c287d0ab0d979cdef11bd4ccc40c5|
|14970|是|2.658333|0.000334401|22e6ca67aeeed359cc849919197cdab50d25fbe87def129c8492b212dc34e667|
|17795|是|2.658333|0.000334401|f7ad0d2878f6a82d94532d80e76af1f42fde01f931a5888138744907eb501324|

独立GT另证实链3/3；after-retreat实际1.66667s（不混Judge终态稳定2.65833s）。每条width8cycles超.012，原needs_fix不改，用户暂缓后当前完整链3/3 INITIAL SUCCESS。三条statecanonicalhash同一固定scene，非随机泛化。

## 人工对照与失败分母
manual12：PRUN-20261210-1616-p3iter03-manualonline12，手写baseline1/1独立GT/Judge成功。manual11大写attemptID在physics前schema拒绝，保留独立失败，不计入真实CaP三条。P0原01..05失败及历史Holdout0/5完整保留。新增speeddiagnostic13因SIGTERM无结果，不当CaP成功；已取消context-only实验不混主线。

全量CPU06原13failed/2141passed/12skipped/34errors保留；CPU11在34%后SIGTERM无完整结果，不能报绿。新的CPU结果仅以完成日志为准。
