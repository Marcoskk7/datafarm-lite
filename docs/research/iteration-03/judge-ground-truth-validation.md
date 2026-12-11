# Judge与独立Ground Truth

本报告为当前范围汇总，不替换独立审核原件。远程基线 `1aadcf310f6c370d456269cdc1955fc2c6d7d463`；物理/采集运行源码 `ae01e5b9f8152670ae940c21471fa7d6de923746`，P0 源码 `fe7573f`。全部是**仿真合成数据，非 real-ready**。仅公共 Dev 18109、14970、17795；未运行 Holdout，历史 0/5 未改。

新Judge10经真实author与独立review生成冻结，candidate1/137.0397s，anchor d0298b8d3e2365417b0672d24ada60321aca9e24ce06c62053cbf09521486aae；author resp_80db02349129f48ae13e7fe4。旧freeze绝对source路径不匹配，未篡改旧bundle，新Scene/Task合法新freeze。

manual12、CaP18109/14970/17795各9predicates均true，评估执行与producer分离。独立GT全量状态/actions/contacts另核，证实本次完整链；不是CaPselfcheck自证。

能力差异：Judge joint_limits通过不代表pureTCP全程.012width速度合规；GT每条检测8placecycles。因此历史GT needs_fix保留，当前依用户仅暂缓速度专项。该差异已揭示Judge观测/判据能力边界，不要求普适极端几何/solver子步判据都正确才认框架数据流通过。

证据：manifests/judge-build-10-result.json（公共摘要）、cap-independent-dev-11.json、manual-online-physical-review-12.json、cap-physical-ground-truth-11.json。生产Episode不含实际子步forces，不借预测填补。
