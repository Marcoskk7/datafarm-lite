# 05 机器人资产、外部资源与数据盘点

> Historical Phase1 snapshot, not a current status certificate. This public derivative redacts deployment locators only; original bytes remain private. See [integration status and provenance](current-integration-status.md) and [public copy hashes](public-provenance.json).

## 1. 范围、时间与结论

被审计 checkout：`${WORKSPACE_ROOT}\datafarm-native-integration`，HEAD `d8564f7c025480bd22abe5abe8cf3a3eead91752`。标签20261209正确；本地12月9日凌晨与UTC12月8日傍晚正常一致，没有发现clock skew。采集时间约本地01:21–01:34+08:00。

仅核已有文件、JSON/URDF XML、SHA-256和只读HDF5，不初始化USD/仿真、不下载、模型、实验、安装、删除、Git写或SSH。只新增04和05文档。`[声明]`、`[历史]`、`[当前核对]`、`UNKNOWN`分开使用。所有Episode/HDF5均为**仿真合成数据，不是real-ready**。

核心结论：
1. 三套机器人URDF、27个USD layer与Git delivery pins匹配，引用mesh均存在；但本地整体展开包与20261203发布包不同，profile等5个文件不匹配。
2. 历史盘子/抽屉柜/桌子在线获取记录存在，当前108个记录文件全部hash匹配；本次不算新的在线获取，先前直连超时不抹除。
3. 新native run的36个migrated包文件hash匹配；两个已有HDF5当前只读重核时序/shape/帧号通过。不能扩大为盘子入抽屉、视觉接受、Action Replay或5留出通过。
4. `/opt/data/private/isaaclab`旧server和volume是否存续仍UNKNOWN，未SSH。

路径缩写仅为阅读方便，不代表部署默认或权限：

|缩写|绝对目录|
|---|---|
|R|`${WORKSPACE_ROOT}\datafarm-native-integration`|
|I|`${WORKSPACE_ROOT}\IsaacLab-3.0`|
|D|`${WORKSPACE_ROOT}\datafarm-runtime-20261208`|
|N|`D\native-production-smoke-20261209`|
|A|`${WORKSPACE_ROOT}\datafarm-lite\runs\acceptance-wsl-20261205-plate-drawer-01`|
|W|`${WORKSPACE_ROOT}\datafarm-mujoco-wrist\runs\wrist-e2e`|

## 2. Git声明、发布包与当前展开资产

`R/robot-assets`只有README、package.json、assets_manifest.json、delivery_manifest.json、files.sha256，不包含机器人mesh/USD二进制包。Git代码MIT不覆盖这些外部资产。

|Name|Source / version / hash|当前状态|
|---|---|---|
|发布包`robot_assets_isaaclab3_validated_20261203`|tag`robot-assets-20261203`；archive`robot_assets_isaaclab3_validated_20261203.tar.gz`；声明SHA`6e1817f8c209246116701da954946c620410b71325d77b34eb29b5d6ea6ba4ae`，19,299,793bytes|仅读取Git manifest；未下载/检查远端可达，不冒充实际archive hash验证|
|发布URL|`https://github.com/Marcoskk7/datafarm-lite/releases/download/robot-assets-20261203/robot_assets_isaaclab3_validated_20261203.tar.gz`|当前在线可用性UNKNOWN|
|本地旧archive|`I/robot_assets_isaaclab3_validated_20261113.zip`；19,304,043bytes；当前SHA`e9ce5bb0aaad944156f0de6f19ff47330649ea5a8ff8c0522ede3f39f459c722`|存在；zip不等于上述tar.gz|
|展开包|`I/assets`、`I/validated_usd`、`I/robot_profiles.py`|A/W/N引用；当前文件可读，不能称完整20261203包|

delivery声明Isaac Lab v3.0.0/source`e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4`；嵌套`I/IsaacLab`实际HEAD和VERSION匹配。isaaclab组件metadata28.0.0不能替代release3.0.0。

### 2.1 三套机器人（路径相对I；SHA为当前实算）

|Name / Used By|URDF / SHA|USD / SHA|静态完整性 / backend声明|
|---|---|---|---|
|`airbot_single`；请求`airbot_single_g2`映射`airbot_g2_left`；A/W/N|`assets/airbot_g2_left/airbot_g2_left.urdf`；`d6aa3c4b194211adf9f2334c35c9ff928efca2ba270322b89e8b8af9510da17e`|`validated_usd/airbot_single/robot.usda`；`04c3b197dd1a6971e88ade1d95dccac899a5342ae54ad6e2be102c7617871315`|18links/17joints/14collision/26visual；34唯一mesh filename存在；delivery支持Newton/MJWarp与OVPhysX|
|`airbot_dual`；历史binding/model semantics|`assets/airbot_dual_description/urdf/airbot_dual_isaaclab3.urdf`；`87544e307494faf4fce4f498233aba848095c14e17403700aa717c07934972fc`|`validated_usd/airbot_dual/robot.usda`；`5a4ba7c084a0ebc6326ac150a0cd17c465eef62980eaedcee004c461314be2b4`|40links/39joints/29collision/57visual；34唯一mesh filename存在；同上，不是新双臂验收|
|`dualxarm`；两台xArm6 XI1300，历史资产验证|`assets/dualxarm_description/urdf/dualxarm_relative_paths.urdf`；`9bc2363fc1cc037e07dd18d10787515f7655f6eb8d3aaea3338c3f615f2074b8`|`validated_usd/dualxarm/robot.usda`；`cd3f04541e1827fa2d537d9f939eb415bda4e37a9669f9d47b26d85c34bb355e`|18links/17joints/16collision/16visual；18唯一mesh filename存在；delivery只支持Newton/MJWarp、拒绝OVPhysX|

27个delivery列出的USD layer：**27存在、27hash匹配**。这是字节身份，不是composition/真实材质/所有碰撞语义认证。

### 2.2 来源、许可和重要漂移

- `[声明]` AIRBOT Play/G2经NVIDIA IsaacLab-Arena `nvidia_asset_import`导入；single为`airbot_g2_left`。旧source路径`.../IsaacLab-Arena/...`本次未确认存在。
- `[声明]` dualxarm由`dualxarm.SLDASM`于2026-10-21导出，含桌面/260mm stand，两台xArm6；运动学/限位/扭矩/速度参考UFACTORY `xarm_ros2/xarm_description` model1300；源CAD当前UNKNOWN。
- `[当前]` `${WORKSPACE_ROOT}/机器人模型/airbot_dual_description.zip`：1,851,383bytes，SHA`c528c76204ef4e74312e8ed01fded8b71450c0d7800609ced77bef62a5b4b785`；`dualxarm_description.zip`：8,488,694bytes，SHA`b82be013a20c34ef9b22fb4b61a98c0beb21e9d54a1e12d024f27724f3b2aeeb`；均匹配source pins。
- `[许可]` 本地和仓库机器人license均**unknown**。source hash、软件EULA、代码MIT都不产生mesh再分发权利。
- `[当前漂移]` Git20261203发布profile期望`00bd280de649c1699ab759b590b5a0bcf3c52aa7e76fe625a8e441a2d77fe415`；`I/robot_profiles.py`实际`34304ca6461c7d09f0c884df1317cae722136dcb0689cc5369e8d98d1626b966`。本地delivery声明后一hash，内部自洽，不等于损坏。
- 逐Git`robot-assets/files.sha256`126条核对：121匹配、0缺失、5不匹配：`MIGRATION_CHANGES.md`、`README.md`、`assets_manifest.json`、`delivery_manifest.json`、`robot_profiles.py`。**几何相同≠整体包/控制profile相同**。
- `[声明]` 20261203主要是Newton/MJWarp profile multi-contact convex、elliptic cone、impratio10更新以改善carry；本次不改包或将native solver override称为包升级。

## 3. TCP、mimic、碰撞与相机

### AIRBOT模型

当前URDF静态读取：TCP`left_end_link`（右臂`right_end_link`），fixed`left_end_joint`沿link6局部z偏0.2466m；G2 master`left_g2_joint`prismatic0–0.072m、effort10、velocity0.2m/s；两个finger prismatic0–0.0366m，mimic master×0.5，双臂右侧同结构。profile见`configs/robot-skills/airbot-single.json`。

`.agents/skills/robot-airbot-g2/references/gripper-and-tcp.md`中的接近+X、闭合±Y、指垫相对TCP约80.6mm属于历史知识，不是本次硬件标定。`verification/robot-model-semantics-20261114/summary.json`记录width envelope约0–0.07199979m与TCP微小误差；`robot-binding-20261114/summary.json`限定单步live API集成，single有TCP transform fixture。**不是抓取成功证据**。

Native机器人迁移qualification历史：9joints/7actuators/2mimic equalities/14geoms；thin visual mesh体积太小触发collision-geometry-only fallback的原原因保留。solver、摩擦、exclude-body-pairs和virtual inertia是候选/数值正则化，不是测得真机物理量。

### xArm模型

`configs/robot-skills/dualxarm-left.json`选择`left_link_eef`，右臂独立profile；旧自动TCP候选为0不等于命名profile不存在。此源不含AIRBOT G2结构；本次未做xArm夹爪、抓取、native转换或渲染验收。

### N相机配置读取

`N/scene/layout.json`：head挂`robot.airbot`，offset[-0.1,-0.2785,0.6951]，fx/fy260.77164,cx326.01288,cy179.18658，640×360@30fps；left_wrist挂robot/link`left_end_link`，offset[-0.135822,0.033154,0.09359]，fx607.06732,fy606.77435,cx322.66602,cy253.66576，640×480@30fps。OpenCV optical convention；第三人称是render spec world-fixed virtual view，不是硬件相机。

历史回放与新smoke报告均指出**腕部housing遮挡，任务可见性未接受**。本次只读数据，不新看图、删遮挡或改camera calibration；图像—动作对齐不授予可见性通过。

## 4. 盘子/抽屉柜/桌子SimReady

### 4.1 历史在线与当前缓存

A/asset-provenance.json共同dataset为NVIDIA/Hugging Face `nvidia/simready-assets`，revision **`dd1221ce6cb796f5a62dc6534bf9e902c995bfb2`**，license记录CC-BY-4.0。来源URL模式`https://huggingface.co/datasets/nvidia/simready-assets/tree/<revision>/<asset>`；文件位于`A/asset-cache/<asset>`。

|Asset / package_id|BOM SHA|root USD SHA|当前逐文件核对|
|---|---|---|---|
|dishware_plastic_bigPlate_a01 / `simready.hf.nvidia.simready-assets.dishware_plastic_bigPlate_a01.2026.10.09_005722263920`|`297fcc3047d9ce8677be36350bdcc31343ad6596d41628518ff21cb69051da2f`|`0aec5166bb154f1389893544d0d688a625ce3fe3f1636f505a95ca78affa50d6`|26/26匹配、无缺失|
|fixture_cabinet_b01 / `simready.hf.nvidia.simready-assets.fixture_cabinet_b01.2026.10.09_230820079872`|`fbddb43a34575720fd098f34cc03935bd877de0947073b3f792f2c1314853c1e`|`5d5964fac0814e116d2cf27838b7ed6d0c41748ef7a78cbdf6c8c2c730363855`|46/46匹配、无缺失|
|table_metal_stainless_a03 / `simready.hf.nvidia.simready-assets.table_metal_stainless_a03.2026.10.09_174629469614`|`cbf6ed9d3e2c18e611097f48a931e64173a340166896e1865764251d52f0ee41`|`2b58aced1da3c86a9da79ecdc06bcc0ae49884d9e597a93f8c8afa3599759562`|36/36匹配、无缺失|

root文件名`simready_usd/sm_<asset>_01.usd`；纹理、materials、payloads/source_assets在108个hash核对中。

provenance历史状态是`online_download_verified`，transport是`Windows HTTPS bridge called by WSL SimReady CLI`。之前`online-attempts.json`保留HF直连与hf-mirror search/probe/fetch共10个exit124：约130s，fetch约180s。**桥接成功不抹除直连失败**；本次没有空cache强制在线，当前网络重获能力UNKNOWN。

### 4.2 历史inspection几何（未重算物理）

- 盘子bbox min[-0.086,-0.0885,0.00009]、max[0.086,0.0885,0.0257]m，约172×177×25.61mm；9746vertices/19488triangles，mass0.1858677566kg，approximation`none`。plate-rim-measurement记录外缘z到25.6965mm、内侧更低，支持凸边形状；不证明指垫可抓、转换collider凹面保真或放置成功。
- 柜子articulation_root true；两条prismatic X轴：`joint_part_02_joint_00` range[-4.23193e-6,0.4621757865]m；`joint_part_01_joint_00` range[0,0.4621800184]m。元数据可用≠本次solver全行程无穿透/抽屉空间验收。
- 桌子约1.79995×0.69888×0.85001m、7076vertices/13912triangles，source mass258.39337kg；scene用kinematic。friction/restitution0.4是资产候选，不是现实测量。
- CoACD hull/aggregate inertia/局部drawer空间必须与同backend实际SceneGraph绑定；本次不重新cook或step。

## 5. 新native run资产绑定与复现依赖

N/source-copy.json明确`reused_source_bound_migrated_assets_not_online_fetch`，source=W/scene。这里是桌子、两方块、AIRBOT，scene ID仍`scene.transfer_20261130`；N/request.yaml需求为TCP位移>=0.005m，**不是盘子入抽屉**。

N/scene/prepared.json及store AssetRecord：block为`primitives_block_blue_a01`，revision`21b045a878e13d4ca922f0f8ebc2ff1e84bb06d4`、CC-BY-4.0，root USD`63e3d0f4579c7dbced1141784ba10a009a55a850d0d342fb606833e1700dd1cb`；table也为此revision，不是A/dd1221来源。robot source`local:robot_assets_isaaclab3_validated_20261113/airbot_single`、licenseunknown；robot IR bbox0.8是workspace envelope，不是body AABB。

prepared中的table/block source_root仍引用`${WORKSPACE_ROOT}/datafarm-local-debug/runs/stack-local-20261119/assets/...`；本次存在性true。**未来清理这个残留前要确认重建依赖**，不能仅因已生成MJCF就删除原来源。

|Asset / N/scene/mujoco package key|当前Manifest SHA|文件数与历史qualification|
|---|---|---|
|block / `68cb609e342e6ca30326d11f270bbd8fcc43db4a1febf8f72d5a5e42a218ef1e`|`4552a618a575dd499e1c5585f2f5fcf6b21cd43a89dc76a54244d0a8d4184184`|1/1匹配；usd_convex，历史compiled_and_stepped32steps|
|table / `b5869480085fb6ed2f82bba4e4819c128bbe7b1d081598e864357163ff90f3cf`|`fbbeb0f89bc0c457195b940c7485bc53ec7b51fbc6cfd757f8cb64105d459a9e`|1/1匹配；usd_convex，native USD decoder unavailable原记录保留|
|AIRBOT / `b234e4652d1d0eba73b54ab49394462b82a1ca21bf21819d5544e8e1d290bca5`|`a74b79beadee9b36f6bea7fc2c6c354e41d197d773cf1ddfeae313a59a81d892`|34/34匹配，MJCF+meshes；URDF route、2mimic、visual fallback|

共36文件0缺失/0不匹配；没有本次compile/step。migration的cache_hit false是旧迁移记录，不是新在线download。

N/scene/run-config.json（SHA`dd85592770aabc59bd3d9517684879c0651bf1fb21be8711c882e093dc58952c`）controldt1/120、initial master0.002、settle240、solverimpratio10/condim3/solref[0.005,1]、speedpolicy report。历史check：settle2s/physicsdt1/960/1920steps，maxdrift0.0010064183m、penetration3e-6m；graph`906e5f378649db9121194c7f45db437aac2cc6ea5b31b739ed58784d579f0412`。5/5 reach targets由plan/factory历史记录支持；spec的probes为空，没有动态放置probe。新smoke Expert为host-authored diagnostic，不是CaP、hidden-seed benchmark或原任务能力证明。

## 6. Episode、视频、HDF5台账

|Data|绝对位置（缩写见上）/当前SHA|内容与当前验收边界|
|---|---|---|
|production smoke HDF5|N/production-episode.h5，916338bytes；`1c272cf5153e6bd3dbbdadd1f8a7dfebdce98e89f47b9421bbc76a333add20a9`|26states/25actions，head/wrist/third-person各7frames；本次只读重核严格递增state time、dt≈1/120、连续frame IDs、frame time来自对应state、RGB/extrinsics shape匹配|
|production原Episode|N/scene/store/sha256/bd/bd56eac2effa2960e29b1c3331aa41b282fe39adef742104267bbeb5bbc3657c.json，304098bytes|字节hash=文件名digest，当前匹配；Judge成功来自独立历史verdict，非本sidecar新评。native-parent Episode-ref本身judgementunverified/task_successnull，不与后续receipt混淆|
|历史1fps新HDF5|N/replay-1fps.h5，51948193bytes；`c4204750bf1ede1579ab83de0a16f796977033d4d5bbbd9521880bc63d16ad34`|11966states/11965actions完整保留，三流各100frames；当前时序/帧号/shape重核通过。图像只采到step11880，不是截断原Episode，最后states仍在；不要求每control step有图像|
|历史30fps三流HDF5|D/native-replay-integration-20261208/generic-all-views.h5，411142695bytes；`196c06737d0cf332538bd4c75a3be59f8b876f3ab3959c22bb30db45ef48797a`|当前只重算hash；每流2992frames与对齐来自历史报告，不称本次全量解码|
|历史source完整JSON|N和W的scene/store/sha256/f7/f7a8e8c169285da42c7594e2c9ff92476f1b9abed3c3f7bf55db858e459a73d2.json，134619662bytes|两份实际hash均=f7a8…a73d2，当前匹配|
|历史pointer|W/capture/episode.json，147bytes，`1e198cb27ff7a59c7349c361d022519351868be7c0c49591ed44b74fdf220bce`|仅ArtifactRef，不是Episode轨迹；须带store一起迁移|
|旧wrist HDF5|W/image-action.h5，258829846bytes|仅存在性/size，未hash/完整核对，不能借用新文件PASS|
|新smoke视频|N/production-render-media/head.baseline.mp4、left_wrist.baseline.mp4、third_person.baseline.mp4及manifest.json|存在；本次未逐帧decode/视觉审核，腕部可见性仍未接受|
|RTX空图|D/isaacsim/rtx-smoke-001/rgb.npy，128bytes|失败证据，不是图像交付；详04|

HDF5 T_world_camera为7维pose序列，不说成4×4shape。production head RGB7×360×640×3、其他7×480×640×3；1fps相应100帧。每流action_interval_steps为frames−1，顶层原actions为25/11965，粒度不同。当前使用`h5py.File(path,'r')`未改数据；未重render/export/物理/Judge。

**State replay不等于Action Replay**，原action_replay仍unverified。对齐通过不证明抓取、松爪、撤离1秒稳定、视觉quality或任务success。

## 7. 其他资源、持久化与复现缺口

- 本机`datafarm-lite/runs`有plate/drawer、acceptance、robot-binding、model-semantics、多版Judge/recorder/replay；D有cap-generation-test-001至004、speed-policy-v1、judge-observation-*等。这里只做有界核查，不承诺所有v号已经分类或可删除。
- 外部`E:/.../runs`有gripper-combined-both、stack-blocks-20261118；`server-runs`目录存在不代表旧server数据同步完整。
- `configs/external-assets.json`列PaliGemma tokenizer、H3、DINO/SAM等上游training/video-model资源；当前权重完整性、实际位置、访问权UNKNOWN。不是fork native/RTX必要前置，不下载或以H3证明视觉通过。
- `E:/.../datafarm-lite/.git`、D/cleanup-20261208/legacy-common.git、local-debug-all-refs.bundle均存在；分别被主/旧linked worktrees依赖，不能清理。bundle验证结论来自历史，当前只核存在；它不是全资产/数据备份。
- cleanup报告记local-debug/gripper-margin NTFS Access denied；finish-cleanup-admin.ps1只存在，未执行。prepared仍有local-debug来源引用，未来清理须先独立确认引用和备份。
- `/opt/data/private/isaaclab`、旧lab30实例/卷/SimReady/AIRBOT/run-1206当前**UNKNOWN**；未SSH。`verification/e2e-block-stack-20261202/README.md`的run-1206 PASS是历史记录，rawserverstore/HDF5/资产当前存续不能据此确认。

复现准备度：本机native接口smoke/历史状态回放有可读source-bound数据和converted包，但完全rebuild仍依赖原缓存、准确profile版本、媒体wrapper/launcher、环境lock。原盘子任务、RTX、5留出、机器人许可和旧server基线不具备完整复现证明。

只记录后续建议：先保全N/W大store与converted包及source cache；核清20261113/20261203差异与许可；分别固定native/RTX环境；旧server先获得授权再只读核卷；新的任务/视觉/Action Replay评估应建新批次，保留旧失败。

## 8. 证据文件hash索引

以下为当前重新计算的文件字节SHA；不是package key/IR ref/archive期望值。机器人本体、数据和迁移manifest hash见上表。

|Evidence|SHA-256|
|---|---|
|R/robot-assets/package.json|`301c25c9722540e8ecdc9d2fe5a65a7042b4c176e5d90e0d451f9aaf43cbd6ce`|
|R/robot-assets/assets_manifest.json|`630686f761ea882cc578338ef0093ec88b4fe013068cdc8cd6214f4ef699ebfd`|
|R/robot-assets/delivery_manifest.json|`59104b62822e2d615e9f3d31b951124c03aa8ecb1e12c72e94d97ea1b84fafdf`|
|R/robot-assets/files.sha256|`9e0fe37d1c8f891ec6421582b01776843e27e18ee4be638fb737a513b1af2961`|
|I/delivery_manifest.json|`fd552109d11bbe7813f07eb43880404c8c6d81dd22d95fc90e8f627dd5db53ba`|
|I/assets_manifest.json|`852ea8bab7f23a29c41f22fd3177c14acb2c02e4d462674fa0ba00beabea3a31`|
|R/configs/robot-skills/airbot-single.json|`f97a72dfa7aae69c79b9b1012ba30f411423067abc57943dc61324e55f375e71`|
|R/configs/robot-skills/dualxarm-left.json|`a3c2c49469569f8f3c4cba5a061ace3c54ece797428ded7715a478bc3c1f5e0f`|
|R/tools/simready.py|`23701d816130bfbe62b5fa10a4e1bcf83325ed79ca643f343ff6cdac601346da`|
|R/tools/fetch_robot_assets.py|`602890b3731ac1aafe0ee808a61ffc4b320b62593e9e36bf1eec16d22e7a713a`|
|A/asset-provenance.json|`7f9d287262960d9442ae9ad0e49c995ce7cfe0f01eea95bd0959a8f0a65bf6f1`|
|A/online-attempts.json|`19ea2269df6a3b1063c753f6105b0ad268beb5f73adfa44a71832ea13cd07bce`|
|A/robot-provenance.json|`ca7d326c6ac2890296b5c02718999df2200bf971c463265503fb8b5244a5b739`|
|A/plate-rim-measurement.json|`b409a1c10e6e1ee824542e944342a8c7a10a8e4512cda901c59432fcfdda065d`|
|A/fixture_cabinet_b01.inspection.json|`19a1517601238349a4668fbf6e76175310411b7f32cf3ba5bfff34d9f9125579`|
|A/dishware_plastic_bigPlate_a01.inspection.json|`208016690f93b1ab485be92132d3208a1db3e5fc5abbe34a930bf1036c6db743`|
|A/table_metal_stainless_a03.inspection.json|`f632537955914d38c454048304ea785880ef70b17baf1f87294e51a7a3e9e700`|
|N/source-copy.json|`577d44f67aef3190c150ba1377cf0eb1c2c4f587ad78709dfc78ece24a233bc9`|
|N/scene/prepared.json|`7afcd7ce2cabe95049f98ef3dacd1f81bd9cbe72e4a9ed91ced5612b5b878718`|
|N/scene/layout.json|`61d6240f3cdc8753388d1b1901b645bbfe98ff7a744c4eaa1035a5b673eb8398`|
|N/scene/check.json|`455c1391862702f52675bfa80f69c0402de5909c48363feea852917d826a2dfd`|
|N/scene/mujoco/migration.json|`6ea785a55f73af61ea84c1d05550795f9dd18300a71dc272a4deb58bbe1fa798`|
|N/production-hdf5.json|`ca31967942df4628e922b8e90af46face3ea8726f876b161a38a84814c448b48`|
|N/production-alignment.json|`facdc06ed0bcfb08401a2b42b4d9d45a31bc06d52f81c5f4d26ede2139b34dc3`|
|N/replay-1fps-alignment.json|`71bb2b6ae97172412ab4f6b0131d0e78ef57d432f8645a6e7b293727a6cb15f3`|
|D/cleanup-20261208/REPORT.md|`af542085e95d26347cc3cb5bb04d61c9a4ef5077d6cdbb79ebd42b962350f72a`|
|R/docs/reference/native-mujoco-production.md|`55c02141ab0df7c1a561117096ffaceca069cb3809cb1f693c46bdbc0f4f08cc`|

方法：`Get-FileHash -Algorithm SHA256 -LiteralPath <文件>`或rb模式`hashlib.file_digest`；files.sha256逐行对I相对路径；SimReady逐provenance.files对A/cache；native逐manifest.files；HDF5使用r模式核time_s、control_step、frame_index、shape。没有额外新增JSON、修改manifest/数据，未读secret、private Judge或hidden holdout。