# 仓库上下文投影取消与CaP来源

本报告为当前范围汇总，不替换独立审核原件。远程基线 `1aadcf310f6c370d456269cdc1955fc2c6d7d463`；物理/采集运行源码 `ae01e5b9f8152670ae940c21471fa7d6de923746`，P0 源码 `fe7573f`。全部是**仿真合成数据，非 real-ready**。仅公共 Dev 18109、14970、17795；未运行 Holdout，历史 0/5 未改。

用户澄清上下文问题属于此聊天窗口。31f9a3f已被d14ff49撤销；不恢复projection源码/测试，不把旧context-only API或清理失败当本任务成功。已被工具拒绝的清理不绕过。

C01真实API采用仓库原流：1generation、1candidate、1actor调用、3保留rollouts、0pending/brokererrors。原响应resp_d6578b949083ad9ab7a73fd4；model fyp-gpt-6.1-sol；input4247/output2164/total6411tokens，latency69.476s。

program SHA c344562b9bcfa5c70e8f809c2e53b4434fb393eb55c363bfbeb604087aad51e8，来自actor响应，不是Codex独立手写initialprogram。公共task+实测P0提示确实输入；manual12手写baseline单独统计。没有多轮长上下文鲁棒性认证。

证据：manifests/cap-provider-summary-11.json；runs/experiment-c-cap-01/provider/和search/program.py；cap-independent-dev-11.json。
