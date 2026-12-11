# manual-online-canary-12 独立图像与对齐 QC

**结论：partial / not_verified（语义视觉部分尚未独立完成），非端到端通过。**

本轮按用户最新指示收尾，只保存已取得证据，不等待 export16，不再启动扫描/API/仿真。全部为 **仿真合成数据**，不是实机/real-ready 数据；本次是 native MuJoCo online same-host capture，不是 Isaac RTX。

## 分项结论

| 项目 | 结论 | 独立证据与边界 |
|---|---|---|
| PNG 完整性/可解码 | 通过 |3134 PNG 全量SHA、尺寸、解码；head1567×360×640×3，wrist1567×480×640×3。非纯黑编码不证明物体可辨。|
| 时间/状态/动作来源对齐 | 通过 |1567 sampled callback、6264 invocation；封存 Episode6262 actions/6263 states/14948 events；全 sampled state canonical hash；每图 s 对应已完成 action[s−1,s]，初始null。|
| 每4ticks及terminal | 通过 | 每相机1566 periodic，steps0,4,…,6260；另1terminal6262，末间隔2ticks；30Hz是仿真采样率，不是实时宿主吞吐。|
| detached回执及close | 通过 |3134 frame.write_receipt、1567 callback.completion存在/哈希/身份；actual host UTC+monotonic及render/encode/write顺序；terminal先于close，pending_writes0。|
| 相机link及外参代数 | 通过（仅元数据几何） |head绑定robot.airbot根且全程静态；wrist绑定left_end_link；独立normalized quaternion×offset与全部3134外参差≤7.77e-16；腕部平移最大变化0.070062m。|
| 三时刻物体/夹爪/遮挡视觉可用性 | **未验证** |确实调用view_image打开原腕部及manual/CaP六格图，但本审查上下文只收到编码image_url，不能完成可解释栅格判读。未声称看清抓取/抬起/松爪、无遮挡或视觉质量PASS。|
| 几何到实际像素标定 | **未验证** |正确用47mm块体积中心（不是底面root）；六点均正深度且在画幅内，但未匹配真实可见像素landmark，不能把T/K正确当pixel calibration。|
| HDF5独立读取 | 通过（限定QC） |最终文件SHA核对；3134 RGB逐帧与PNG解码数组完全一致；全部6262 commands、状态索引/时间及映射/回执JSON；未另逐项核对未采样状态全部值，非dataset admission。|

## 冻结来源

- source checkout HEAD：`ae01e5b9f8152670ae940c21471fa7d6de923746`，launch input-pins记dirty0；本worker未改源码。manifest12个source文件hash全部匹配。
- manual12来源：**手写明确基线，非CaP**；expert SHA `4027ed63be3ec40f7c0d79478c41145ee282a162841026936e264de612ccbda6`。
- Episode ID：`episode-5c7e777dc09603e0737e8e34aa2914e0f340edf5fd0b583622726fb378259f34`。
- Episode SHA：`4b1b17585e26ac02f8047f025340cccee159d629c9a5c7a8be7375f5b8ee2f73`。
- Manifest SHA：`e9be9f9bed2babee44f27794465883bee746140d4457f104ff1549747713a2bc`。
- SceneGraph SHA：`a3ed8a6031fb96c51b32b92c2afa1d4cdb6622b6b18984f0439f9b93a83c6d33`；绑定integration-scene-10，不混旧scene/backend。
- HDF5：`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-03-grasp-physical/hdf5/manual-online-canary-12.h5`；2761122648 bytes；SHA `a76940ebf1102573089b088b87b3c509b4928afb9cd335cb261fa3380f58fc39`。

## 语义关键帧定位（已保存原图引用，视觉解释未完成）

| 语义 | manual step / time | head/wrist sequence | 定位误差 |
|---|---|---|---|
| 抓取前 |388 /3.233333s |194 /195 |close开始389前1tick |
| 抬起后 |2688 /22.4s |1344 /1345 |lift返回2685后3ticks；已纠正预览2684（它在返回前1tick），旧预览保留 |
| 松爪后 |5332 /44.433333s |2666 /2667 |open返回5330后2ticks，retreat已开始 |

manual block root高度：0.869336→0.928602→0.869336m；measured gripper width：0.060010→0.046873→0.060007m。这是状态证据，不是“亲眼确认抓取成功”。逐图path/SHA/T/K/投影在JSON。

head projected volume-centre uv：266.84,271.12→262.74,260.94→268.76,258.07；wrist451.09,400.35→451.33,400.56→450.90,399.42。未匹配可见轮廓，所以不签署pixel PASS。原图诊断blue mask为0不能证明无物体：资产/材质或遮挡原因未独立判明。也不采用meanRGB低于60为自动失败标准。

## CaP第一条公共Dev追加

- repository CaP program SHA：`c344562b9bcfa5c70e8f809c2e53b4434fb393eb55c363bfbeb604087aad51e8`，与手写manual12明确分开。
- 第一条公共Dev Episode SHA：`e9ddc51dfccd59c35380a925dff97b1d939c287d0ab0d979cdef11bd4ccc40c5`；capture manifest SHA `9285c60b87ff7942a6abeef4259d10dec1663d9be1963f4f3c18289d14dfd148`。
- 抽step172（close173前1tick）、2252（lift返回同tick）、4452（open4449后3ticks），每个head/wrist；仅这六帧做PNG/callback/write/completion哈希和state绑定检查，没有加载CaP巨大trace。
- 三条CaP操作链3/3GT及Judge9/9来自已存在public independent-dev-11报告，**非本轮重新物理/holdout审计**。speed按用户暂缓；其他两条未做视觉审核；同scene/config不等于跨场景泛化。
- CaP第一条六格图已生成并调用view_image；语义视觉同样 **not_verified**。

## 失败/限制保留

1. 首两次审计进程exit1，无Python traceback，原因 **unknown**；原log/progress均保留。最终bounded-cache单进程审计318.197s完成，不把前失败删去。
2. 初审将callback包装kind当command字段导致1565差异；实际仅多`kind=native_measured_state`。去除包装比较后全1565 sampled action command匹配；不改原command/frame。
3. 最终脚本使用`arange/120` exact比较时间的唯一告警，另一次真实h5py读取证实`arange*(1/120)`（源码公式）完全相等；除法差最大7.105427357601002e−15s，是审查公式差异而非数据错帧。raw_final_audit_errors仍在JSON。
4. 视觉工具返回编码载荷：不可冒充已经完成个人视觉判读；遮挡、camera housing、物体可辨与像素投影仍未验证。局部EGL测试与字节一致性不替代这一项。

## 交付路径

- 本报告：`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-03-grasp-physical/reports/manual-online-image-alignment-review-12.md`
- 结构化报告：`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-03-grasp-physical/reports/manual-online-image-alignment-review-12.json`
- manual校正六格原尺寸：`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-03-grasp-physical/reports/manual-online-image-alignment-contact-sheet-12-reviewed.png`
- CaP第一Dev六格：`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-03-grasp-physical/reports/cap-first-dev-image-alignment-contact-sheet-12.png`
- 只读审计脚本/源索引/原失败logs：本reports目录`manual-online-image-alignment-audit-12.py`、`manual-online-image-alignment-source-index-12.json`、`manual-online-image-alignment-audit-12.log`、`manual-online-image-alignment-audit-12-retry.log`。

**最小剩余步骤**：由具备可解释图像入口的独立reviewer直接打开上述两个六格图及其JSON原PNG引用，判读6个manual+6个CaP视图的物体/夹爪/遮挡；需要像素标定时匹配可见特征。无需API、重跑仿真、修改几何或等待新export。当前停写并交主代理；不更改P0/GT判据。
