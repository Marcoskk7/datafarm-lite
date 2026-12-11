# DataFarm I04 独立官方 metadata 复查

## 结论与范围

**严格 unchanged-METADATA / raw `pip check` 兼容性：FAIL。官方 tested-overrides 安装路径存在：PASS（仅文档及源码事实）。新服务器、GPU、Isaac/RTX、完整 Episode：Unknown / NOT EXECUTED。**

本次是主代理实测之外的独立本地侧审，不是环境安装或验收。先读取用户指定的 `docs/phase3/iteration-04/01-environment-isolation.md` 与 `environment/official-metadata/`；输入快照见 `input-inventory.json`。只在当前 `official-metadata-recheck/` 写新证据，不连接服务器，不安装/卸载依赖、不降低版本、不修改代码或任何已安装 dist-info，不运行 torch/Isaac/GPU。本次未给其他 chat 发消息。

实际官方 HTTPS 抓取窗口：**2026-12-11 10:27:40–10:30:12 UTC（北京时间 18:27:40–18:30:12）**。共 **24 次 GET，24 次 HTTP 200，保存响应合计 1,509,668 bytes**；每次限制 25s、1MiB，启用系统证书校验、禁用自动重定向，无重试、无认证凭据、无 wheel/archive 大包请求。网络失败为 0；本地工具失败/纠正另列，不隐去。

## PASS / FAIL / Unknown 分项

| 检查 | 结果 | 判断边界 |
|---|---|---|
| v3.0.0 标签指向指定源码 | PASS | 当前 tag object 为 `e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4`；不是对服务器 checkout 的验证 |
| 固定源码 VERSION / 根 pyproject / uv.lock | PASS | VERSION=3.0.0；与此前快照 byte hash 一致 |
| 所需版本声明 | PASS | Python >=3.12,<3.13；torch 2.11.0+cu130 lock；Newton 1.6.1；warp-lang 1.17.0；isaacsim[all,extscache] 6.2.0.0 |
| 三个 Sim 包 PEP658 metadata digest | PASS | 新抓 bytes 均匹配 NVIDIA index 公示 metadata digest；不等于下载并检验 wheel 内嵌 METADATA |
| 同版本更正 build | FAIL（未发现） | 所查 NVIDIA isaacsim/core/kernel index 每包只有一个 Linux x86_64 6.2.0.0 文件；其 wheel 公示 digest 与固定 uv.lock 及 PyPI JSON 一致 |
| fsspec 同时满足 Sim pin 与 Lab override | FAIL | `==2026.2.0` 与 `>=2026.6.0` 无交集 |
| urllib3 同时满足 Sim pin 与 Lab 直接要求 | FAIL | `==2.7.0` 与 `>=2.8.0` 无交集 |
| 官方支持的 override 安装说明 | PASS | 版本文档、固定 commit 的 override 文件、官方仓库 COLLABORATOR 回复一致；只是 resolver override 路线 |
| 当前严格 raw pip-check 无冲突解 | FAIL | 官方 override 不更正原始 Sim 声明；不能把 resolver 成功写成 raw pip-check PASS |
| 全 extras 的完整依赖兼容性 | Unknown | 只核对阻塞矛盾及固定版本；没有展开下载所有 extras/安装/运行 resolver |
| 新服务器 / GPU / Isaac startup / RTX / Episode | Unknown | 未连接，未执行；主代理独立实测 |

## 1. 同版本是否有修订/更正

固定源码文件未变：

- 根 `pyproject.toml` SHA256 `5123089f1bbf3afb916140915e4ae36fa0952665da55b693cdce7242acf35f7c`。
- `uv.lock` SHA256 `2d39902630e1424ce00093d0576a2689b3606572f8b9a531330a8d8abeb1eb60`。
- tag JSON SHA256 `66eba78029ec3a02df030bac00b7224bc1bfa078498d51a65dec82c5b495e108`。
- VERSION SHA256 `2985be8b28d3ade858e8d8fb4bc22f565b1bf6020dff982dce141f7721b9999c`。

当前 NVIDIA index 和 PyPI 版本 JSON 交叉核对如下（wheel digest 是**发布方公示值**，未下载 wheel）：

| 包 / Linux x86_64 6.2.0.0 | 公示 wheel SHA256（与固定 lock 一致） | 本次实抓 metadata SHA256 | PyPI 上传时间 UTC |
|---|---|---|---|
| isaacsim | `0ee5a58dca1e927fbf6e54732c35352a41bd704bd2a7d798f5ccbc6420e16d00` | `15883e2432da25fe0c4705f199ca7497017c2eb8bb4bd62b77070b9f4a2c5f26` | 2026-10-13T02:49:02.500021Z |
| isaacsim-core | `a3963605f12926477588411c76385f8e76d0b55553032acf2004d932544c376a` | `211a5a90263f3371c7413b3dbb326ba24e18049c4e2a44195e92ab416619d65e` | 2026-10-13T02:49:13.971259Z |
| isaacsim-kernel | `f6b49ed4fa67569c90d69c835e7700bb339b57ce67aecfe6b5b76c52b0c0b3b4` | `2d96735b97e59584359c4b0897037da6fd3ae2b2f6b0ae385c9eaa02e3a3914d` | 2026-10-13T02:49:59.513766Z |

三者未被当前 PyPI inventory 标为 yanked，NVIDIA 相应链接也没有 data-yanked。完整三个 index 的 6.2 文件集仅显示标准 aarch64、x86_64、Windows 三种；未见 build tag / post / 同版本替代 Linux x86_64 artifact。固定 lock 的 wheel hash 提供旧发布身份基线，当前发布身份未变。只能得出**所查公开渠道没有更正**，不能证明未检索渠道、私有包或未来 publication 不存在。

当前 Lab v3 安装 HTML hash 与 12月10日不同；可见文本对比只有页脚 `Last updated on Dec 10` → `Dec 11`，不是依赖兼容性更正。差异保存在 `lab-installation-visible-text.diff.txt`。release JSON 显示 `v3.0.0` 非 prerelease，published 2026-10-20T02:05:51Z / updated 2026-10-20T02:32:48Z；release 文案/时间本身不能替代固定 commit 或 raw metadata。

## 2. 当前实际冲突链与一项纠正

当前抓取原文：

```text
isaacsim-core 6.2.0.0:
  Requires-Dist: fsspec==2026.2.0
isaacsim-kernel 6.2.0.0:
  Requires-Dist: urllib3==2.7.0
  Requires-Dist: numpy==2.3.1
Lab exact root pyproject:
  project.dependencies: urllib3>=2.8.0
  tool.uv.override-dependencies: fsspec>=2026.6.0, urllib3>=2.8.0
Lab exact tools/wheel_builder/uv-overrides.txt:
  fsspec>=2026.6.0
  urllib3>=2.8.0
```

**重要纠正：**本次直接抓取官方 `torch-2.11.0+cu130-cp312-cp312-manylinux_2_28_x86_64.whl.metadata`，实际 `Requires-Dist: fsspec>=0.8.5`，不是 >=2026.6.0。该 metadata SHA256 为 `3f58d2a0bbf02637643e6bb9b9d5926a0e577b38b37bf82ca930145529e3aafe`。Lab 源码注释 / PR #8510 的“PyTorch 2.11 requires 2026.6.0”说法未被本次 raw torch metadata 支持。**不能再把这个下限归因于 torch；它确实存在于指定 Lab workspace 的 override 及 lock。**

因此：单独 torch 与 Sim 的 fsspec 不构成这里证明的无交集；“严格遵循 Lab 官方 override/lock + 原始 Sim pin”仍无交集。urllib3 是 Lab 的直接下限 + Sim pin 的实际 raw 依赖矛盾，更强且独立。仅 constraints、--no-deps、改变安装次序均不能让相互排斥的要求同时成立。

NumPy 在当前 kernel 仍 pin 2.3.1，而固定 lock 选 2.5.1（根仅 numpy>=2）；这意味着原 workspace 原封不动安装也不自动等于 raw pip-check 成功。未重新检索 numba/cmeel/onnxruntime-gpu 的当前 metadata，不替主代理验证另外四项旧失败，不建议降版本。

## 3. 官方解决路线：存在，但不满足当前严格 raw 验收

官方版本文档：
[Installing the isaacsim extra](https://isaac-sim.github.io/IsaacLab/v3.0.0/source/isaaclab/installation.html#installing-the-isaacsim-extra) 明说：

> Isaac Sim 6.2 pins dependencies that conflict with Isaac Lab. Install the isaacsim extra with the tested overrides.

固定 commit 的 `tools/wheel_builder/uv-overrides.txt`（213 bytes，SHA256 `fbc357faef059cbe371d5ef203ed1e87b9b2f24e00223600823c668f9fb71cdb`）包含所需两个下限，并保持 torch/Newton/USD 原版本。版本文档给的是 `uv pip install "isaaclab[isaacsim]==3.0.0" --overrides <official-file> --extra-index-url https://pypi.nvidia.com --torch-backend cu130 --index-strategy unsafe-best-match`。

[官方 COLLABORATOR 对 #9267 的回复](https://github.com/isaac-sim/IsaacLab/issues/9267#issuecomment-7197224558)，2026-11-26T16:07:59Z，明确确认 urllib3 是已知 pin conflict，指向相同 release override 文件，并称 resolver 会 cleanly resolve 到 urllib3==2.8.0。保存的 comments 有作者 association 和时间；不是仅根据 issue 已 closed 就推断修复。

[release/3.0.0 backport PR #8513](https://github.com/isaac-sim/IsaacLab/pull/8513) 在 2026-10-13T06:43:22Z 已 merged；合并 SHA `e47b32c5154b1196dd68d75466c5314d1d3028e6`。其声明测试的是 `uv lock --check` 与 focused CI，不是本机/服务器的 raw pip-check 或 RTX。

[uv 官方解释](https://docs.astral.sh/uv/concepts/resolution/#dependency-overrides)：overrides 允许覆盖包声明，resolver 会 ignore all declared requirements on 被覆盖包、用 override 替换；不是 constraints 的求交集，也不是修订原始发行 metadata。因此这是一条**官方支持的 resolver 安装路径**，而不是一份“所有原始 METADATA 同时成立”的证明。文档中 published-wheel 示例也不能替代当前固定源码 tree 的身份验证。

固定 checkout 的根 override + uv.lock 与 `uv run --extra isaacsim ...` 属同一路线；只说“保留官方 workspace 并执行 uv”不应再附带“原始 pip check 必然 PASS”的承诺。本侧审不执行这些安装/运行命令，也不把它们当成豁免 raw 检查的授权。

版本文档还列出独立下载 Sim、source build、容器路线，但**未获得其能在不修改 metadata / 不降低版本 / 同一 strict raw pip-check 规则下消除此两矛盾的证据**。Kitless/no-Sim extra、另一 backend、把环境分开均不能作为当前 full IsaacSim/RTX I04 的等价通过。不建议借这些路线绕过验收或擅改范围。

## 4. 交给主代理的最小判断

1. 若当前门禁仍要求原始 raw `pip check` 0 冲突：本次公开 metadata 证据为 **FAIL**，不得用 uv resolver 成功、安装成功或 GPU tensor 成功冲掉该结果。无需再期待同一公开 artifact 通过安装顺序解决。
2. 若将来明确授权采用官方 tested-overrides 兼容性政策：应独立登记政策与来源、保留全部原始冲突、固定版本/源码/包 origin；不能伪称 raw pip-check PASS。该政策变更**本次未获授权，也未实施**。
3. 严格规则下可等待/询问 upstream 官方 corrected publication；没有新 artifact 和新的 metadata hash 不能判定已修复。本次没有提交 issue、访问服务器、升级驱动或改变环境。
4. 新服务器实际已安装版本、来源/隔离、raw pip check、GPU、Isaac startup、RTX RGB、物理/episode 仍由主代理新日志决定。此报告不为其代签。

## 5. 失败、保留和审计完整性

- repository context CLI 真实退出 1：Windows 缺 `fcntl`；`context-cli.stderr.txt` / `context-cli-result.json` 保留。用仓库现有 `datafarm.instructions.write_context` 直接加载成功，无代码改动；`instruction-context/receipt.json` 保存 14 个指令资产 hash。所有 Python 用 `-B`，不写 repo pycache。
- 第一次 inline TOML 读取使用 Windows GBK 默认，UnicodeDecodeError（byte 1768）；显式 UTF-8 重读成功。输入 bytes 未变；见 failures-and-limitations.json。
- 第一次本地 metadata hash 比较误把 PEP658 `sha256=` 当 `sha256:`，产生 false；原 `index-and-build-checks.json` 保留，修正后的 **index-and-build-checks-v2.json 才是有效结果**。三条 metadata hash 均 PASS；无源证据改写，无网络重试。见 derived-check-correction.json。
- 旧 combined manifest 可用 20 个含 path/hash 的记录均再次 rehash 匹配；初始 404/503/证书失败仍存在旧输入，不被本次 24 次成功请求覆盖。
- GitHub 搜索限制每 query 10 items；Lab fsspec 21/urllib3 22 条结果未穷尽；Sim query 5 条全部返回。搜索为空/旧 issue closed 不能证明不存在其他官方修复。官方支持结论优先取固定源码、版本文档、实际维护者回复。coverage 见 official-search-coverage.json。
- 本地仅执行 stdlib 解析/hash/版本次序一致性断言，结果见 local-consistency-checks.json；没有 repository CPU 测试套件、pip resolver、安装或运行测试。
- `sources/*.body` 是实际保存的官方响应原文，extracted/diff/excerpts 是派生材料。fetch server Date/Last-Modified/ETag 等有则逐条记录；客户端 UTC 是抓取窗口，不把缓存服务器日期当作实际测试时间。所有 SHA256 都针对明确保存 bytes。

## 6. 实际来源清单

逐次完整 URL、时间、状态、header、byte count、hash 和本地路径见 `https-manifest-combined.json`。下面每条均为 HTTP 200：

| ID | URL | 完成时间 UTC | bytes | SHA256 |
|---|---|---|---:|---|
| lab-tag | [lab-tag](https://api.github.com/repos/isaac-sim/IsaacLab/git/ref/tags/v3.0.0) | 2026-12-11T10:27:41.5002016+00:00 | 337 | `66eba78029ec3a02df030bac00b7224bc1bfa078498d51a65dec82c5b495e108` |
| lab-exact-pyproject | [lab-exact-pyproject](https://raw.githubusercontent.com/isaac-sim/IsaacLab/e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4/pyproject.toml) | 2026-12-11T10:27:44.2092183+00:00 | 16519 | `5123089f1bbf3afb916140915e4ae36fa0952665da55b693cdce7242acf35f7c` |
| lab-exact-uv-lock | [lab-exact-uv-lock](https://raw.githubusercontent.com/isaac-sim/IsaacLab/e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4/uv.lock) | 2026-12-11T10:27:44.8079933+00:00 | 460615 | `2d39902630e1424ce00093d0576a2689b3606572f8b9a531330a8d8abeb1eb60` |
| lab-v300-installation | [lab-v300-installation](https://isaac-sim.github.io/IsaacLab/v3.0.0/source/isaaclab/installation.html) | 2026-12-11T10:27:45.3927956+00:00 | 224024 | `0294fa60c5452614724ec469da31a318b0d165ea88f293c9cae3670f38ab371a` |
| lab-v300-release | [lab-v300-release](https://api.github.com/repos/isaac-sim/IsaacLab/releases/tags/v3.0.0) | 2026-12-11T10:27:45.9642520+00:00 | 37943 | `797c2ec35cd52a7d81790516f49994b1aa518291e54b8dd43f9f95aae4f7cc97` |
| sim-620-install-python | [sim-620-install-python](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/install_python.html) | 2026-12-11T10:27:47.8719353+00:00 | 144613 | `3b6ed229c3625ee9b9cb695bd13f23ab379c265e3c1db535bd0ad6c231f5f4a5` |
| nvidia-isaacsim-index | [nvidia-isaacsim-index](https://pypi.nvidia.com/isaacsim/) | 2026-12-11T10:27:49.2165823+00:00 | 25701 | `a17512811328080b6b02d2d96fd5370bf5d0911b63a037de328e40137d2eeae6` |
| nvidia-core-index | [nvidia-core-index](https://pypi.nvidia.com/isaacsim-core/) | 2026-12-11T10:27:49.8465409+00:00 | 25991 | `327f715d15a02f417e628300b2390baa264391e591554e8be667cb212f17a101` |
| nvidia-kernel-index | [nvidia-kernel-index](https://pypi.nvidia.com/isaacsim-kernel/) | 2026-12-11T10:27:50.9785379+00:00 | 26107 | `46916e7f02c69872fd19419e6595188f8a6cc24ee9bf6ba3d64a98f85ab6982c` |
| nvidia-isaacsim-linux-metadata | [nvidia-isaacsim-linux-metadata](https://pypi.nvidia.com/isaacsim/isaacsim-6.2.0.0-cp312-none-manylinux_2_35_x86_64.whl.metadata) | 2026-12-11T10:27:51.8213627+00:00 | 2720 | `15883e2432da25fe0c4705f199ca7497017c2eb8bb4bd62b77070b9f4a2c5f26` |
| nvidia-core-linux-metadata | [nvidia-core-linux-metadata](https://pypi.nvidia.com/isaacsim-core/isaacsim_core-6.2.0.0-cp312-none-manylinux_2_35_x86_64.whl.metadata) | 2026-12-11T10:27:52.5153335+00:00 | 3019 | `211a5a90263f3371c7413b3dbb326ba24e18049c4e2a44195e92ab416619d65e` |
| nvidia-kernel-linux-metadata | [nvidia-kernel-linux-metadata](https://pypi.nvidia.com/isaacsim-kernel/isaacsim_kernel-6.2.0.0-cp312-none-manylinux_2_35_x86_64.whl.metadata) | 2026-12-11T10:27:53.3973087+00:00 | 2144 | `2d96735b97e59584359c4b0897037da6fd3ae2b2f6b0ae385c9eaa02e3a3914d` |
| pypi-isaacsim-620-json | [pypi-isaacsim-620-json](https://pypi.org/pypi/isaacsim/6.2.0.0/json) | 2026-12-11T10:27:54.0737794+00:00 | 5500 | `e1ff200adb8778ee32b6026fe6834eeff21243e0a418df9149ba618958dab197` |
| pypi-core-620-json | [pypi-core-620-json](https://pypi.org/pypi/isaacsim-core/6.2.0.0/json) | 2026-12-11T10:27:54.5055541+00:00 | 5438 | `07f0fc2cf6adfdeffb7133923b9227e6c7ad8b2a6151a43f78515ef8516de68b` |
| pypi-kernel-620-json | [pypi-kernel-620-json](https://pypi.org/pypi/isaacsim-kernel/6.2.0.0/json) | 2026-12-11T10:27:54.9146954+00:00 | 4882 | `db895a5f91f5ecaa3aca917aba08eaffe5edee1bbddcf18ba3a37002183e163f` |
| uv-overrides-documentation | [uv-overrides-documentation](https://docs.astral.sh/uv/concepts/resolution/) | 2026-12-11T10:27:55.6538017+00:00 | 160253 | `c87dbb2b0a2e918aba46607ebaa1ff8d307ad38c90f0a0ca985346e4d17e539d` |
| lab-exact-version | [lab-exact-version](https://raw.githubusercontent.com/isaac-sim/IsaacLab/e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4/VERSION) | 2026-12-11T10:29:08.9462583+00:00 | 6 | `2985be8b28d3ade858e8d8fb4bc22f565b1bf6020dff982dce141f7721b9999c` |
| lab-exact-wheel-overrides | [lab-exact-wheel-overrides](https://raw.githubusercontent.com/isaac-sim/IsaacLab/e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4/tools/wheel_builder/uv-overrides.txt) | 2026-12-11T10:29:09.4691588+00:00 | 213 | `fbc357faef059cbe371d5ef203ed1e87b9b2f24e00223600823c668f9fb71cdb` |
| torch-cu130-linux-metadata | [torch-cu130-linux-metadata](https://download-r2.pytorch.org/whl/cu130/torch-2.11.0%2Bcu130-cp312-cp312-manylinux_2_28_x86_64.whl.metadata) | 2026-12-11T10:29:10.7840362+00:00 | 29852 | `3f58d2a0bbf02637643e6bb9b9d5926a0e577b38b37bf82ca930145529e3aafe` |
| lab-issues-fsspec | [lab-issues-fsspec](https://api.github.com/search/issues?q=repo%3Aisaac-sim%2FIsaacLab%20fsspec&per_page=10) | 2026-12-11T10:29:11.9514209+00:00 | 155873 | `613bdcbfa2cfde6960123e80105a36f2182ef2ca45d1bd0d9717a345e691fabd` |
| lab-issues-urllib3 | [lab-issues-urllib3](https://api.github.com/search/issues?q=repo%3Aisaac-sim%2FIsaacLab%20urllib3&per_page=10) | 2026-12-11T10:29:12.8347277+00:00 | 80495 | `9b3af3cfdc2dc05aa57a25b221685f9e0fa890967028ec8bcd09a52fba52fcfc` |
| sim-issues-dependencies | [sim-issues-dependencies](https://api.github.com/search/issues?q=repo%3Aisaac-sim%2FIsaacSim%20fsspec%20OR%20urllib3&per_page=10) | 2026-12-11T10:29:13.8525603+00:00 | 67239 | `c1eda4ce4c7a5c8022ad51f2568918e1537a257178526c6e283f38e49f8fa32b` |
| lab-9267-comments | [lab-9267-comments](https://api.github.com/repos/isaac-sim/IsaacLab/issues/9267/comments?per_page=20) | 2026-12-11T10:30:11.4308813+00:00 | 4562 | `48bf3ea10373fc9181d11f1fb706a2640d0e338747e040f44014fbbcb03b7217` |
| lab-8513-backport | [lab-8513-backport](https://api.github.com/repos/isaac-sim/IsaacLab/pulls/8513) | 2026-12-11T10:30:12.0824584+00:00 | 25622 | `b2aa88efe5f849afca00d8075bfe62db19b6c9691b2c9e88ae33ab9fa937bcda` |

生成时间 UTC：2026-12-11T10:34:10.505021+00:00。**最终严格 metadata 判定 FAIL；动态环境/GPU/真实任务判定 Unknown。**
