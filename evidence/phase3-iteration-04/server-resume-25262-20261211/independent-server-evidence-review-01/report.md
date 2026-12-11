# 新 server25262 证据独立复核 01

## 最终结论：ACCEPT（严格有限范围）

接受：本地回收证据及回执一致、当前 Git 源码绑定、选定 CPU 测试结果、明确失败和未执行边界。**不接受 Isaac/RTX、Native 完整运行或新场景资源质量已 PASS 的主张。** 远端资源逐文件独立重算、当前服务器状态和正在进行的新工具重测均 UNVERIFIED。

## 固定范围与执行

本次固定用户指定的 ssh-command-001..039.json 及其精确回收文件、官方 metadata review。只读本地，不连接服务器/HTTP、不运行 producer 脚本或CPU测试、不安装、不改源码、不提交；唯一写入目录为本 review。Git 工作树前后均 clean。第二次本地 SHA 稳定复核全部一致。独立执行详见 pass-02/execution.json 与 final-execution.json；脚本、错误和修正日志保留，非主代理自签。

## 证据结果

| 项目 | 结论 | 实际边界 |
|---|---|---|
| 16项传输回执与本地files | ACCEPT | bytes/SHA256全部匹配；不是服务器再次读取 |
| raw audit 21项执行、42 streams | ACCEPT | 回收tar中的streams/hash/size和21 receipts均一致；原raw目录JSON独立不够完整 |
| 47c0843完整HEAD / bundle / ssh039三个源码SHA | ACCEPT | 与本地Git blobs相同；Windows CRLF不算漂移 |
| source.tar 1058非保护文件 | ACCEPT内容绑定 | 706 byte-exact、352仅CRLF/LF；不能把整个tar称byte-exact HEAD |
| CPU三文件回归 | ACCEPT | 283 passed /0 skipped /0 failures /0 errors，99.68s；83+23+177，软件/fixtures，不是Isaac实际运行 |
| CPU另四文件回归 | ACCEPT其有限结果 | 158 passed /183 skipped，52.10s；183全因ffmpeg/ffprobe，修复后必须新记录 |
| Lab archive pin | ACCEPT本地非保护部分 | archive28,822,389bytes SHA3c85f8...；5424项ledger自洽、5422项非保护内容独立比对；2项保护路径bytes未打开，远端tree未重读 |
| restored resources | UNVERIFIED独立闭包 | 远端记录340/73,090,835及manifest一致；无本地340 payload/每项size/hash重算；旧Native资源不等于新Isaac场景 |
| Native CLI | REJECT PASS主张 | exit2：Native L3 prerequisite failed；run.json未创建、verify未执行 |
| Isaac/RTX/full episode | UNVERIFIED/NOT EXECUTED | inventory、CUDA lib加载、OSMesa、旧Native均不能代签 |
| official metadata review | ACCEPT有限论证 | 53项receipt、report hash、24 bodies/1,509,668bytes全匹配；不是服务器安装测试 |
| ssh039 instruction audit | REJECT PASS主张 | overall exit0但子命令因PATH找不到git失败，须显式PATH另测 |

## 具体问题与误归因防护

1. 原始 torch cu130 METADATA 为 `fsspec>=0.8.5`，不是 `>=2026.6.0`；后者属于 Lab override/lock。urllib3 的 Lab直接下限与Sim pin无交集是真的。官方 tested-overrides 仅是 resolver 路径，不等价 raw pip-check 全部满足。CPU venv pip-check成功也不是 full Isaac环境成功。
2. bwrap/namespace 实际 Permission denied/Operation not permitted，worker IPC 实际 `SCENE_EXPERT_ISOLATION_UNAVAILABLE`。仅 `unshare -Ur true` 成功不能推翻，不能直接归因用户代码、Python版本或CUDA；还未定位seccomp/LSM/capability等具体策略。
3. GL/EGL/Vulkan/NVIDIA图形库在所测进程loader中不可加载；OSMesa非零64×64 RGB证明CPU软件render，不是RTX。driver580.95.05与官方tested595.58.03不同只代表待资格风险，不是实测Isaac失败的归因。
4. 整体shell exit0不代表每个子检查通过；001..039保留安装、库加载、工具和Native失败。instruction audit的PATH失败与源码漂移是不同问题。
5. 源tar含混合换行；CPU运行的是tar source，Native preflight是Git checkout。把tar里的commit注释或hard-coded source_commit当全树byte-exact绑定会过度宣称；本次独立逐blob比较仅作内存换行分类，没有修改证据。
6. raw-audit命令discover显示uv/conda/nvcc unavailable只代表PATH发现；显式conda/nvcc记录成功、uv随后显式可调用，不能写成工具全宿主不存在。
7. 当前snapshot不认证服务器25262映射，也不证明现在远端活着/任务持久运行；不重复读取新server即可接受已有有限日志事实。正在补工具的更新不预先背书。

## 最短下一步（交主代理，不由本review执行）

1. 保留当前失败原件；显式设置隔离sysroot PATH/LD_LIBRARY_PATH，重跑instruction audit和缺媒体工具的四文件回归，记录每项真实exit、JUnit/log与SHA；不要把新结果追写进本快照。
2. 回收安全筛选的资源manifest/per-file hash-size报告并绑定340/73,090,835；受保护条目由有权限隔离执行者验证，不向review暴露hidden seeds/judges。先证明它是目标场景资源，不沿用旧Native质量结论。
3. 在当前授权内修复/定位mount namespace和图形loader阻塞；先取得真实bwrap worker与正确Isaac环境preflight，再做实际Isaac startup、sm120 kernel、RTX非空camera及完整episode证据。Raw依赖政策未获变更授权前保留FAIL，不修改METADATA/不擅自降版。

详细机器证据：review.json、findings.json、newline-binding-addendum.json、pass-02/{transfer-integrity,source-binding,raw-command-completeness,cpu-evidence,lab-archive-verification,resource-runtime-boundary,official-metadata-integrity,input-sha256,execution}.json。pass-02/review.json 的中间 UNVERIFIED 精确bytes条件由本newline addendum解释并supersede，原记录不覆盖。 
