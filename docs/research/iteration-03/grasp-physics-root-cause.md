# 抓取物理根因与修复证据

本报告为当前范围汇总，不替换独立审核原件。远程基线 `1aadcf310f6c370d456269cdc1955fc2c6d7d463`；物理/采集运行源码 `ae01e5b9f8152670ae940c21471fa7d6de923746`，P0 源码 `fe7573f`。全部是**仿真合成数据，非 real-ready**。仅公共 Dev 18109、14970、17795；未运行 Holdout，历史 0/5 未改。

## 已证实的软件缺口
实际follower aperture与master量口径不同；原短期governor可耗尽safe候选，close reference重锚actual会漂向opening；对应bounded candidate refinement与servo preload保持已修。不能将这些失败直接归因于CaP/LLM。

whole-finger convex pad单点接触rocking为已记录几何风险，未删除必要collision或提高摩擦/质量/刚度制造成功；当前不宣称已普适消除rocking。

## 单变量回归
run05→06仅将close/release max_control_steps1800→2400（原profile允许），speed/model/solver/limits相同，前2189状态与targets canonical SHA相同。05原GRIPPER_NONCONVERGENCE保留；06root lift .059713821m、carry .037664651m、carry relative drift .143842mm、max penetration .253330mm、solver niter max12/warnings0。证明当前固定scene可完成真实接触链，不证明零滑移或普适可靠。

## 新运行独立证据
manual12独立 pass_with_qualification；真实CaP三条独立链成立，lift .069023548m、retreat后200ticks=1.66667s稳定，无attachment捷径证据。新Episode只存cycle contacts/distances，无实际8substeps/contact forces/internal iterates，不借P0 force日志填补。

## 基础设施问题另列
concurrent-worker-sigterm-triage-13.json/md确认上一boot同秒globalOOM；sender/完整因果仍未知。exporter当前全量保留decodedRGB和np.stack是直接源码资源风险；修复属于导出可靠性，不能因此宣布历史SIGTERM根因完全确认。
