# Native online HDF5 independent review — manual12

日期：2026-12-10（Asia/Shanghai）。本次已完成有界独立只读审核并持久化，不把之前聊天/SSE中断或本次可选全inventory超时当成功。源码基线：ae01e5b9f8152670ae940c21471fa7d6de923746。

## 结论

**PASS：限定的源码、sealed source绑定、HDF5结构/数值动作与时间映射，以及6张真实RGB切片一致性。未发现此范围具体源码blocker。** 不等同全图像质量、任务成功、CaP来源或dataset admission通过；全部是simulation synthetic / 非real-ready。

已先检查reports，无已完成HDF5独立报告；复用此前两文件只读审核，再核验实际提交与manual12数据。本次没有源码编辑、pytest、API或仿真。没有打开private Judge/Holdout文件。

## 源码及fixture证据

两文件实际hash与此前审核相同，git diff ae01e5b -- 两文件为空：
- src/datafarm/adapters/export/hdf5_native_online.py SHA256 f3bcc5d4b6b36de9fb8147754d0b01fba4bd0855a680a38c3f5d3282325956f3
- tests/test_hdf5_native_online.py SHA256 f1e3e4e4a7ff482953c380e9af418001492ebea30b98979c8b03f387144c12a2
- logs/native-online-hdf5-unit-02.log：67 passed in14.48s；SHA256 3a907972c4497711dc1eb6a5352d7cb168eee53802402504db81650bf30c0b05。没有复跑；这是software fixtures，不是生产AIRBOT测试。

实现先验证sealed Episode/ArtifactStore、SceneGraph/runtime/expert/ref/source/request hashes、完整callback及frame/time/calibration/PNG/完成回执；发布前重新认证来源；新临时HDF5完成后fresh发布，不追加/覆盖原输出。fixture覆盖同step periodic+fresh terminal、缺失/tamper completion、时间错误、原RGB不转换和fresh拒绝旧输出。

## manual12实际核对

- HDF5：hdf5/manual-online-canary-12.h5，**2,761,122,648 bytes**。8MiB块流式SHA256核对通过：a76940ebf1102573089b088b87b3c509b4928afb9cd335cb261fa3380f58fc39。没有全量载入RGB。
- EpisodeRef SHA256 4b1b17585e26ac02f8047f025340cccee159d629c9a5c7a8be7375f5b8ee2f73。store原始Episode文件hash、validate_episode和source_event校验实际通过；6263 states /6262 actions。
- SceneGraph SHA256 a3ed8a6031fb96c51b32b92c2afa1d4cdb6622b6b18984f0439f9b93a83c6d33；scene/runtime/expert bytes按store引用hash核对；graph.runtime_profile与Episode.runtime_ref一致。
- online manifest SHA256 e9be9f9bed2babee44f27794465883bee746140d4457f104ff1549747713a2bc；磁盘manifest与HDF5 provenance完全一致，source pins保持历史值且capture源码与实际hash相符。
- 22条state/action dataset实际逐值核对源Episode，包括q/dq/TCP/gripper/entities、requested/applied、action interval/callID/command，无重采样/舍入改写。contacts/events未做额外逐值对比。
- 共3134 frames；camera.head 1567×360×640×3 uint8，camera.left_wrist 1567×480×640×3 uint8。
- 全部frame的state/action/time/index/sequence/ID/hosttime和extrinsics数据与manifest及Episode核对；1567 callback source+completion、6264 invocation时间顺序、3134 frame completion/JSONL时间与source绑定实际检查通过。
- 映射：图像在当前状态s，前一action=s−1、action_interval=[s−1,s]；初始none以−1表示；observation interval单独保留。每相机末两step为6260 periodic和6262 fresh terminal，末时刻52.18333333333333s；不同callbackID，没有丢尾或把terminal挤入CFR。
- 同step periodic/terminal重复场景在fixture已覆盖，但manual12恰好不同step，不能说manual12实测了同step重复。
- sealed终态status=completed /reason=EXPERT_RETURNED，terminal event SHA ID 36c355dc1e5c73d4c6e4df8df0168e2749c01f6066aa144c9392157300964771。这只是执行返回，不是task success Judge结论。
- close-flush.json实际绑定manifest digest/event episode；status=complete、write_finished=true、pending_writes=0；renderer close/manifest-write时间区间在close区间内且在terminal callback之后。

## 6张真实图像抽查

每相机取initial/index0、midpoint/index783、terminal/index1566；实际读取PNG、校验hash，逐像素对比HDF5单帧切片，**6/6一致**。完整路径/hash存JSON。

| camera | HDF5 frame index | global sequence | state step | sim time(s) |
|---|---:|---:|---:|---:|
| head | 0 | 0 | 0 | 0 |
| head | 783 | 1566 | 3132 | 26.1 |
| head | 1566 | 3132 | 6262 | 52.18333333333333 |
| left_wrist | 0 | 1 | 0 | 0 |
| left_wrist | 783 | 1567 | 3132 | 26.1 |
| left_wrist | 1566 | 3133 | 6262 | 52.18333333333333 |

已直接查看全部6张：head包含机器人、台面/任务物体；wrist三张有大块黑色近场区域/遮挡和部分机构，原因未诊断、视觉可用性未认证。此为视觉能力/产物质量待验证，非HDF5字节对齐缺陷。选取为初始/中点/终态，不冒称抓取前/抬起后/松爪后的语义keyframes。

## 真实失败与未验证（保留，不追加gate）

额外尝试全9406-file inventory逐项复哈希使用150s有界预算，已先完成HDF5整体hash、全部callback/frame回执/时间/extrinsics检查；随后在inventory循环超时退出。**全inventory未完成，未报PASS，没有重跑。** JSON inspection_failures保留实际TimeoutError。之后只做先前尚未完成的6张切片/close核对和报告落盘。

未全量逐像素核对3134 RGB；未重新跑exporter/scene；未判断task success、CaPDev来源、新Judge、视觉校准/遮挡原因。dataset_admission与calibration_pixel_verification仍unverified。现有来源manifest的complete声明与本审核有限证据严格区分。

证据：manifests/manual-online-hdf5-12.json；runs/manual-online-canary-12/capture/<episode_id>/manifest.json及close-flush.json；logs/native-online-hdf5-unit-02.log；本报告同名JSON。审核收尾，不启动其他任务。