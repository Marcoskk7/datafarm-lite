# 04 环境与依赖盘点

> Historical Phase1 snapshot, not a current status certificate. This public derivative redacts deployment locators only; original bytes remain private. See [integration status and provenance](current-integration-status.md) and [public copy hashes](public-provenance.json).

## 1. 范围、时间与证据等级

- 审计标签：`audit-20261209`。
- 被审计 checkout：`${WORKSPACE_ROOT}\datafarm-native-integration`。
- 当前完整 HEAD：`d8564f7c025480bd22abe5abe8cf3a3eead91752`；实际 native production smoke 的执行源码：`8649c679ebb51d286ba23c59a8e59ae6d46e5c62`。不能将文档 HEAD 当作所有历史运行源码。
- 本 sidecar 仅新增本文件及 `05-assets-and-data-inventory.md`。读取已有文件、系统/发行版 metadata、文件哈希与 HDF5；没有启动仿真、GPU 算例、模型请求、安装、删除、Git 写操作或 SSH。
- 采集窗口：本地 `2026-12-09T01:21:45+08:00` 至约 `01:34+08:00`。本次配对实测 `2026-12-09T01:33:42.6039286+08:00` / `2026-12-08T17:33:42.6043393Z` 正常一致。UTC 日期 8 与本地日期 9 是时区差异，**没有发现 clock skew**；不改写历史日志时间。
- `[声明]`：仓库/部署文档要求；`[历史记录]`：既有日志/报告；`[当前安装]`：本机 metadata 或只读系统结果；`[推断]`：由上述有限证据推导；`UNKNOWN`：没有足够证据。metadata 存在不证明导入、仿真或渲染可用。

路径缩写（只用于阅读，不是默认部署位置或连接授权）：

|缩写|绝对根目录|
|---|---|
|`R`|`${WORKSPACE_ROOT}\datafarm-native-integration`|
|`D`|`${WORKSPACE_ROOT}\datafarm-runtime-20261208`|
|`N`|`D\native-production-smoke-20261209`|
|`I`|`${WORKSPACE_ROOT}\IsaacLab-3.0`|
|`G`|`${WORKSPACE_ROOT}\fyp-codex-integration`|

## 2. 仓库声明、锁文件与部署边界

### 2.1 DataFarm Lite 声明

`R\pyproject.toml`，HEAD 如上：

|依赖组|声明，不是安装实测|
|---|---|
|Python / core|Python `>=3.11`；`Pillow>=10,<13`；build `setuptools>=68`|
|dev|`pytest>=8,<10`、`pytest-subtests>=0.14,<1`、`import-linter>=2.1,<3`|
|workflow|PyYAML `>=6,<7`、requests `>=2.31,<3`、NumPy `>=1.26,<3`、OpenCV headless `>=4.8,<5`、h5py `>=3.10,<4`、PyArrow `>=17,<22`、SciPy `>=1.11,<2`、av `>=12,<17`、pydantic `>=2.7,<3`、openai `>=1.68,<3`|
|mujoco|`mujoco==3.12.0`，usd-core/coacd/scipy/trimesh 未精确 pin，h5py `>=3.10,<4`|
|CLI|`datafarm = datafarm.entry.cli:main`|

`git ls-files` 未发现 DataFarm 根级 requirements、运行环境 lock 或 Dockerfile；唯一匹配的 `vendor/trainer/uv.lock` 属于上游训练组件，不能当作此 fork 的 Isaac/native/Agent 环境锁。`configs/` 提供路径/预算/角色/资产模板，不锁定整套系统依赖；源码根没有 `scripts/`，实际外部辅助脚本位于 E 目录其他位置。

`R\docs\deployment.md` 与 `src/datafarm/config.py:17–38,73` 定义 runtime bindings，而不是固定服务器：`ISAAC_PYTHON`、`ISAAC_KIT`、`ISAAC_ENV`、`ANALYSIS_PYTHON`、`MODELS`、`GPU_SCHEDULER` 等需要部署方绑定。当前 `ISAAC_KIT` 默认字符串仍含 `lib/python3.11`，但本地实际 Isaac Python 是 3.12；**默认路径不等于当前可用路径**。本审计未读取用户 `bindings.json` 或任何 secret 配置，也未执行 doctor。

### 2.2 本地 Isaac Lab 来源与锁

`I` 是包含环境、资产与报告的工作容器，**本身不是 Git repo**；其嵌套 `I\IsaacLab` 才是源码仓库：

- `[当前读取]` HEAD `e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4`，`VERSION=3.0.0`。
- `environment.yml` 声明 Python 3.12、pip、importlib_metadata。
- `pyproject.toml` 声明 torch 2.11.0、torchvision 0.26.0、Warp 1.17.0、Newton 1.6.1；包含 release-owned override-dependencies。
- `I\environment-freeze.txt`、`verified_wheels.json`、`official-overrides.txt` 是本地历史部署资料，不是 DataFarm 仓库全部依赖锁。
- `I\environment_integrity.json` **明确承认 4 个 metadata override exceptions**（USD provider 与 packaging），不能转述为无冲突 pip check。没有在本次重跑完整依赖一致性验证。

## 3. 本机与 Python 环境矩阵

### 3.1 系统 / GPU

`[当前只读系统结果]`：

- Windows 11 家庭版 中文版，`10.0.26300` / build `26300`，64 位。
- WSL 2 发行版 `Ubuntu-24.04`；`/etc/os-release` 为 Ubuntu **24.04.4 LTS**；内核 `6.6.87.2-microsoft-standard-WSL2`，x86_64。
- Windows 与 WSL 的 nvidia-smi 均识别 `NVIDIA GeForce RTX 4060 Laptop GPU`，driver **596.49**，显存 **8188 MiB**。Windows nvidia-smi 标示 CUDA compatibility **13.2**；这**不是 CUDA Toolkit 安装版本**，也不证明 PyTorch CUDA 运算当前可用。
- 默认 WSL PATH 无 `nvcc`。没有初始化 torch/warp/newton；WSL torch 发行版 metadata 为 `2.11.0`，其运行时 CUDA build/可用性本次为 `UNKNOWN`。Windows Lab metadata 的 `+cu130` 与历史 CUDA 13.0 结果另列，不能混为 13.2 toolkit。
- `df -h`：WSL `/` 约 1007G / 已用17G / 可用940G；E 挂载约1.9T / 已用1.6T / 可用336G。是命令瞬时结果，非已释放磁盘空间证明。

WSL 首次 `--list --verbose` 显示 Stopped；随后对**已有且获授权本地 WSL**执行只读命令可成功启动进入。没有 shutdown、重启服务或连接旧服务器。只读 shell 调用本身已实际验证可用。

### 3.2 解释器位置（不能互换）

|环境|当前解释器 / version|位置与用途|
|---|---|---|
|Windows 基础 Python|`${USER_HOME}\AppData\Local\Programs\Python\Python312\python.exe` / **3.12.10**|已有 C 盘安装；仅分析/metadata，不是完整 DataFarm 仿真环境|
|WSL CPU|`${LEGACY_CPU_ENV}/bin/python` / **3.12.3**|别名解析到 `D/cpu-test-venv`；base `/usr`；轻量 dev/workflow 测试|
|WSL Isaac/native|`${LINUX_HOME}/.venvs/datafarm-isaac-20261205/bin/python` / **3.12.3**|resolved executable `/usr/bin/python3.12`；site-packages 位于同一 `/home` venv，不是 E 路径。既有 WSL 虚拟磁盘在 Windows 哪个盘未核实，不能说所有环境都在 E|
|WSL acceptance 旧环境|`${LINUX_HOME}/.venvs/datafarm-acceptance-20261205/bin/python` / **3.11.18**|base `${LINUX_HOME}/.local/datafarm-b-contract-python311/python`；MuJoCo **3.3.4**，不能当作本次 3.12.0 native 环境|
|Windows Isaac Lab|`I\.venv\Scripts\python.exe` / **3.12.10**|E 内已有 Lab/Newton/资产转换环境；不是完整 Kit|
|Windows Isaac Sim|`D\isaacsim\venv\Scripts\python.exe` / **3.12.10**|E 内独立 Kit/RTX 环境；并没有安装 isaaclab 发行版|

以下使用 `importlib.metadata.version`，不 import 仿真模块：

|distribution|WSL CPU|WSL Isaac/native|Windows Lab|Windows Sim|
|---|---|---|---|---|
|datafarm-lite|无 metadata|无 metadata|未查询|未查询|
|Pillow|12.2.0|**13.0.0**|12.3.0|12.3.0|
|numpy|2.2.6|2.5.5|2.4.6|2.3.1|
|h5py|3.14.0|3.16.0|3.16.0|无 metadata|
|opencv-python-headless|4.14.0.94|无 metadata|未查询|未查询|
|pyarrow|20.0.0|无 metadata|未查询|未查询|
|pytest|9.2.0|9.2.0|未查询|未查询|
|pytest-subtests|0.15.0|无 metadata|未查询|未查询|
|scipy|1.16.3|**1.18.1**|未查询|未查询|
|trimesh|5.2.2|5.2.2|未查询|未查询|
|coacd|无 metadata|1.0.14|未查询|未查询|
|usd-core|无 metadata|26.11|无 metadata（有 usd-exchange）|无 metadata（有 usd-exchange）|
|av / pydantic / openai|14.2.0 / 2.14.4 / 2.54.0|均无 metadata|未查询|未查询|
|PyYAML / requests|此轮表未查询|6.0.4 / 无 metadata|6.0.3 / 2.32.3|6.0.3 / 2.32.3|
|torch|无 metadata|2.11.0|2.11.0+cu130|2.11.0|
|torchvision|无 metadata|无 metadata|0.26.0+cu130|0.26.0|
|isaaclab|无 metadata|28.0.0|28.0.0|无 metadata|
|isaaclab-newton / isaaclab-ov|无 metadata|9.1.4 / 5.1.5|9.1.4 / 5.1.5|无 metadata|
|isaaclab-assets / isaaclab-physx|未查询|2.0.1 / 8.0.0|2.0.1 / 8.0.0|无 metadata|
|isaacsim / isaacsim-kernel / isaacsim-app|均无 metadata|均无 metadata|均无 metadata|均 **6.2.0.0**|
|isaacsim-asset-isolated / robot-schema|未查询|均无 metadata|均6.2.0.0|均无 metadata|
|newton / newton-usd-schemas|无 metadata|1.6.1 / **0.8.0**|1.6.1 / 0.5.0|1.6.1 / 0.5.0|
|warp-lang|无 metadata|1.17.0|1.17.0|**1.20.0**|
|mujoco / mujoco-warp|均无 metadata|均 **3.12.0**|均3.12.0|均3.12.0|
|ovphysx / ovstage|未查询|无 metadata / 0.2.1.385922|0.6.4.72118723 / 0.2.1.385922|均无 metadata|
|usd-exchange / usd-optimize|未查询|均无 metadata|3.0.1 / 1.3.1|3.0.1 / 无 metadata|
|imageio-ffmpeg|无 metadata|0.7.0|无 metadata|无 metadata|

说明：`mjwarp` 名称本身无 distribution metadata，实际项目相关包叫 **mujoco-warp**；不能由前者缺失认定后端缺失。`isaaclab 28.0.0` 是组件发行版版本，不能替代源码 release **3.0.0**。USD 能力不能单凭 `usd-core` 是否存在判断其他 provider 是否提供 pxr。

`[复现风险]` WSL Isaac 的 Pillow13 超出 DataFarm core `<13`；SciPy1.18.1 满足 workflow `>=1.11,<2`，不列为范围冲突。Pillow13 的上述范围冲突已直接确认。WSL Isaac 缺 workflow 多个发行版，轻量 CPU 缺 MuJoCo/CoACD/USD；不能仅切一个 python 就期望全部阶段工作。没有安装 datafarm-lite metadata 不证明源码不可用，历史运行以显式绝对 `PYTHONPATH` 调用；对应配套安装锁仍缺失。

## 4. 历史实测与当前安装不是同一结论

|证据|历史记录的版本/结果|本次解释|
|---|---|---|
|`R\verification\server-cap-state-20261114\environment-summary.json`|Python3.12.16，isaaclab28.0.0 / newton1.6.1 / MuJoCo3.12.0 / Warp1.17.0 / torch2.11.0+cu130 / NumPy2.4.6 / imageio-ffmpeg0.8.1|旧 server metadata，不代表当前 WSL（Python3.12.3、NumPy2.5.5、imageio-ffmpeg0.7.0）|
|`I\environment_verified.json`|Windows Lab CUDA available、matmul/freefall/empty-scene 历史实测；CUDA13.0；源码e3f7d9ff…|与当前 Lab 多个 metadata 对得上，但本次未重跑计算；不能当RTX验证|
|`N\integrated-regression.log`|258 passed /16 subtests /84.22s|既有测试日志，不是本 sidecar 新跑；不可声称完整套件全绿|
|`N\production-alignment.json`、`production-episode.h5`|native broker smoke，26states/25actions/三流各7frames|本次只读 HDF5 重核 state clock、frame ID、source time与shape；没有新的物理运行|
|`N\replay-1fps-alignment.json`|历史11966states/11965actions、三流各100frames|本次核已有 HDF5；源状态回放与动作重执行不同，Action Replay仍 unverified|
|`D\RTX-ENVIRONMENT-FINAL.md`与`isaacsim`原日志|compatibility failed，空RGB、DLL load failure|仍然是尚未通过的RTX路径，不用native EGL结果替代|

## 5. 渲染入口、驱动与媒体依赖

### 5.1 RTX / WSL Vulkan

- `[当前安装]` Windows Sim6.2.0.0 在 E；本次不初始化 Kit、不重复接受 EULA。
- `[历史原始证据]` `D\isaacsim\compatibility-001\stdout.log:52–54`：VRAM `8.59 GB` < minimum `10 GB`；`terminal.json` semantic FAILED / exit1。
- `[历史原始证据]` `D\isaacsim\rtx-smoke-001\stderr.log:2,20–32`：`omni.scene.optimizer.core` DLL load failed；`:52` 为 `ValueError: cannot write empty image`；`rgb.npy` 当前128 bytes。`terminal.json` exit0 **仅为进程退出，不是出图成功**。
- 既有收尾报告将长路径列为 DLL 排查方向；原异常有乱码，本次没有独立证明唯一根因，空图也不能唯一归因VRAM/DLL。
- `[当前读取]` WSL `/usr/share/vulkan/icd.d` 列出 Mesa/asahi/gfxstream/intel/lvp/nouveau/radeon/virtio，未见 NVIDIA ICD 文件；ldconfig有 Mesa EGL/GLX。此目录观察不穷尽全部Vulkan供应入口；**不能据此证明GPU EGL或RTX已经通过/必然不可能**。
- `[历史可用入口]` `tools/render_episode.py spec/render` → `tools/render_native_mujoco.py` + `MUJOCO_GL=egl`；既有 native图像输出是MuJoCo/EGL，不是Isaac RTX。Renderer实际使用GPU还是Mesa软件设备本次未查询，不冒充RTX或GPU吞吐证据。

### 5.2 FFmpeg 与 PATH

|入口|当前只读版本结果|边界|
|---|---|---|
|Windows `ffmpeg.exe` / `ffprobe.exe`|均8.1-full_build-www.gyan.dev|已有 WinGet 安装在 C 盘，未在本次安装/移动|
|WSL默认 PATH|无ffmpeg、无ffprobe|只说明默认PATH缺，不能说机器完全没媒体工具|
|`D/cleanup-20261208/attribution-readonly-20261208/media-bin/ffmpeg`|7.0.2-static，johnvansickle，gcc8|已有Linux可执行文件；版本与Windows不同|
|同目录`ffprobe`|输出Windows8.1版本|已有包装入口调用Windows媒体工具；不是与Linux7.0.2同一build|

Windows工具路径：`${USER_HOME}\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-8.1-full_build\bin\`。

`[缺口]` 跨宿主ffprobe wrapper、media-bin PATH、DrVFS含空格路径与Python绝对路径是部署的一部分；只复制源码不够。没有执行编码/解码实验、渲染或修复wrapper。

## 6. Agent CLI、网关、代理与隔离

|项目|当前/历史证据|结论|
|---|---|---|
|Windows Node|`C:\Program Files\nodejs\node.exe --version` → **v24.14.1**|当前安装，不证明插件/模型能力|
|Windows Codex CLI|`${USER_HOME}\AppData\Local\Programs\OpenAI\Codex\bin\codex.exe --version` → **0.141.0**|当前CLI版本；未读登录信息或调用模型|
|WSL默认 PATH|node/codex/tailscale均无入口|部署须显式调用已有Windows/launcher或供应独立Linux入口；本次不设置|
|bwrap / PRoot|`/usr/bin/bwrap` **0.9.0**，`/usr/bin/proot` **5.1.0**|仅版本；真实隔离可用性来自此前regression/broker记录，不是本次启动guest验证|
|native隔离|`src/datafarm/adapters/agent_harness/scene_execution.py:42–76`，`docs/reference/native-mujoco-production.md`|强bwrap默认fail-closed；PRoot为显式weak，不可当等价强隔离|
|本地FYP gateway|`G\gateway.py`源码存在；Windows127.0.0.1:18743监听（瞬时PID98608）|监听不证明upstream可用；未读key、未请求health/model，当前上游与500问题UNKNOWN|
|网关等待常量|`G\gateway.py:23–25` CONNECT_TIMEOUT10 / **WAIT_LIMIT900** /heartbeat15|当前外部脚本声明；不可声称所有层已统一600s|
|run-specific launcher|`N\launcher-judge_author`与reviewer的`task-policy.json`：relay590 / child600；author默认output8000、reviewer12000|已读取非secret任务策略。不同attempt可能有独立policy；不覆盖或将其变成通用配置|
|流式桥接|上述`relay.py`拒绝非`stream=True`；`launch.py`对role/output/timeout设边界|源码能力，不证明目前上游schema执行效果|
|代理/Tailscale|本次WSL环境变量**名字**中未发现proxy/tailscale/gateway；WSLss仅DNS监听；旧server报告有1055代理|未读环境变量值或proxy.env；Windows其他未枚举代理/网关转发及当前上游连通性UNKNOWN|
|OpenRouter/外部权重服务|仅仓库接口或历史报告|本次不查询凭证、不连接，当前账户/endpoint/配额UNKNOWN|

`N` 原调用成功/失败记录均应保留：预算截断、上游failed与completed不是同一个attempt，不能由现在监听推断已经修复。`G`为外部辅助目录，不是DataFarm源码；其`.local-key`只在文件名清单出现，**没有读取内容**。本次未读取`.env`、key、credentials、config.toml、SSH材料或模型隐私judge/holdout。

## 7. 新服务器复现缺口与后续建议（只记录）

1. **环境不能合并当成一个**：先选择CPU、WSL native/Isaac physics、Windows Kit，再分别固定源码/包/系统清单；WSL既有venv不是E内新Sim环境。
2. **缺 fork级完整lock**：保存CPU与native实际依赖及平台wheel的hash清单；嵌套IsaacLab lock已有但不覆盖全DataFarm及外部launcher。Pillow13/core范围冲突需后续授权处理。
3. **RTX未验收**：当前8GB设备未满足6.2 checker10GB门槛；更强显存机器、DLL路径与Replicator非空/时序检查为后续任务，不在审计修复。
4. **Agent启动依赖未封装**：WindowsCLI + E launcher + WSL broker + absolute PYTHONPATH/FFmpeg PATH组合需独立部署说明；590/600与外部900等待层需区分。
5. **metadata≠能力**：本次无CUDA/Kit/EGL/bwrap启动测试；历史通过只能在历史scope内引用。未来迁机需要新的最小资格检查，不能复制PASS文本。
6. **外部server UNKNOWN**：`/opt/data/private/isaaclab`、旧lab30实例与卷是否存续均未验证；本机`server-runs`存在也不证明旧卷完整。**没有SSH**。
7. **数据与资产**：source-bound native包/历史HDF5可读，但robot package profile与仓库release不同、机器人license unknown，详见05；完整离线复现/合法再分发资料仍不完整。

### 可复制的只读复核命令（本次用过，不代表仿真实验）

```powershell
Get-Date -Format o
(Get-Date).ToUniversalTime().ToString('o')
git -C '${WORKSPACE_ROOT}\datafarm-native-integration' rev-parse HEAD
wsl.exe --list --verbose
nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader
node --version
codex --version
wsl.exe -d Ubuntu-24.04 -- ${LINUX_HOME}/.venvs/datafarm-isaac-20261205/bin/python -B -c "import sys,importlib.metadata as m; print(sys.version,sys.executable); print({n:m.version(n) for n in ['isaaclab','newton','warp-lang','mujoco','mujoco-warp','torch','numpy']})"
wsl.exe -d Ubuntu-24.04 -- ${LEGACY_CPU_ENV}/bin/python -B -c "import sys,importlib.metadata as m; print(sys.version,sys.executable); print({n:m.version(n) for n in ['numpy','h5py','pyarrow','pytest']})"
wsl.exe -d Ubuntu-24.04 -- bwrap --version
wsl.exe -d Ubuntu-24.04 -- proot --version
```

之前若用PowerShell拼接bash脚本遇CRLF `head: invalid number of lines: 12\r`，属于采集命令错误，已通过后续结果读取需要的版本；不当作仿真故障。单个probe非零不可掩盖为全命令成功。

## 8. 证据文件 SHA-256

以下为本次重新计算的**文件字节hash**，不是解释器/全部环境内容hash：

|证据路径|SHA-256|
|---|---|
|`R\pyproject.toml`|`ea9f25acfd6ad0ab88fa41ef7efa1fae3f4140053a084ff997f091cb6f7a641e`|
|`R\docs\deployment.md`|`91fd73a7849af69190ca5a77d3432821efc2aadf4841e0e90d03bd637253ec2c`|
|`I\IsaacLab\uv.lock`|`96446f68283c1442e37bd204a5c023ba103517309c8fc33822ee1846efe528c2`|
|`I\IsaacLab\environment.yml`|`3881c337afff77be6c787b9005a90ae1f3bd21396b265e864b3a7d1af983016d`|
|`I\environment_verified.json`|`1bbe213a9df8f858d9e30d98c1b53a840c08787cc07805245dc33f28d7b98f59`|
|`I\environment-freeze.txt`|`21664c67d56be487054451f018b1d9c9e36cb2987f824dfe1ebbd615c804ce2a`|
|`I\official-overrides.txt`|`e45033bb3ea6c3a9a8602a90eb70df391787ae95ca5a2b3a1db23fbb49384846`|
|`G\gateway.py`|`357868112c757432e86e260abc56cfc6a6177678d4bf49099de417a88a923fbb`|
|`G\start_gateway.ps1`|`2f06c10c6d623d4447e53422510b32124b218828afcd3a63e43b7087e964301e`|
|`R\verification\server-cap-state-20261114\environment-summary.json`|`59c77e0dac44821bc31e9d3351a5c2ef176def386a5a63126855deba660e7385`|
|`D\RTX-ENVIRONMENT-FINAL.md`|`8e655683c0523d99f28ec75ebc074bc79ed706014433f66e21f0e29724cc6b91`|
|`D\isaacsim\compatibility-001\terminal.json`|`6f977126e3d68124b0b70db61aded1c59d50b6760ef005125a5647930991a904`|
|`D\isaacsim\rtx-smoke-001\terminal.json`|`cf352d7c41c20781f27381838af5242bf9bca73159ad0f98587eb18cb8e63ccc`|
|`N\integrated-regression.log`|`b74e62c81aee71939a72d0c2621c00d9bbb1d055914afa53c0797f62a2abc973`|

本机版本采集输出保存在此审计的命令执行历史和本文件，未额外新增环境JSON。涉及新服务器的检查未执行，版本应保持UNKNOWN。