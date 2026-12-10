# 全新服务器复现准备度

> Historical Phase1 snapshot, not a current status certificate. This public derivative redacts deployment locators only; original bytes remain private. See [integration status and provenance](current-integration-status.md) and [public copy hashes](public-provenance.json).

## 1. 结论

**具备源码与部分可核验数据基线，但不具备“一台全新服务器直接零补充复现所有历史完整实验”的条件。**

- 本地 native **接口级**复现准备度：**有条件具备**。已有 source-bound scene/store、HDF5、MuJoCo/EGL与bwrap实际运行证据，但source locator仍依赖旧asset目录，需先完整搬运并验证资源闭包；PR57在GitHub Python3.11出现新broker CI失败。
- run-1206 历史完整链：**证据回顾可做，原始原样复跑未准备齐**。be550e3源码可取、历史README有命令与结果；原lab30/`/opt/data/private/isaaclab`持久卷和完整config/store/robot package当前UNKNOWN。
- Isaac Lab/Newton/RTX新服务器：**未准备齐**。本机metadata与历史结果不能替目标服务器的driver/extensions/RTX初始化、同后端场景检查与资产验证。
- 原盘子入抽屉、CaP策略能力、5seed留出：**本轮没有建立新通过基线**。不能用host-authored TCP diagnostic代替。
- Unified Harness：**设计资料已具备，软件未实现**。本任务不引入HexaShell、不重构。

证据：`01-git-and-version-inventory.md`、`03-experiment-ledger.md`、`04-environment-inventory.md`、`05-assets-and-data-inventory.md`、`artifact-readback.json`、`pr57-ci-failure.log`。

## 2. 必需资源清单

| 资源 | 当前状态 | 全新服务器获得途径 / 缺口 | 验证标准 |
|---|---|---|---|
| 主源码 | 可从Git仓库获取 | pin远程main `f15ef507bf2a23aaaee2fa51dbe546b0a283ff86`；native需#57 head `d8564f7…`且不能称已merge | 完整SHA、工作区字节、runtime依赖hash |
| run-1206源码 | 可从Git获取 | `be550e33d9aac01de7baed026149c12557f5d2d0`，不是当前main | git对象/历史原source pin对应 |
| CPU Python | 可公开获取，当前已具备 | pyproject Python>=3.11；dev/workflow声明范围不是lock | interpreter绝对路径、安装包exact versions、独立cpu suite |
| native Python/MuJoCo | 当前WSL已具备；可公开获取 | 文档用Python3.12，MuJoCo==3.12.0；目标机依赖清单见环境表 | actual native model/clock/TCP/frames不以import替代 |
| Isaac Lab/Sim/Newton/Warp/MJWarp | 本地和历史部分已具备；新机未确认 | 安装流程/扩展及版本分散，缺完整可移植lock/container | 新机version+extension+backend init+same-backend check |
| NVIDIA GPU/driver/CUDA/RTX | 目标机未确认 | 需要新服务器信息/用户授权，不能沿用旧SSH | physical/RTX与EGL分开，startup/rawframes |
| AIRBOT package | 本地存在；许可/公开可重新取回能力需逐项确认 | package、URDF、USD、meshes、profiles、TCP/cameras一起保留 | package manifest与成员sha、真实binding/limits/camera |
| xArm | 仓库配置/部分资产证据存在 | 未建立此run基线，来源版本见assets表 | 独立模型检查，不借AIRBOT结果 |
| SimReady对象 | 当前本地cached资源；在线重新获取未执行 | revision/BOM已绑定；旧source_root依赖local-debug残留 | dataset/assetID/revision/license/download/BOM/memberSHA |
| 场景store与migration bundle | 本地已具备，不在Git | 复制完整store/converted assets，只改部署locator不改IR | 全refs闭包、资产hash、不缺host absolute路径 |
| 任务request/layout/native/control config | 本地新run已具备，旧run原版UNKNOWN | 请求/布局是task products，不是通用注册表 | task/scene/runtime/seed/source pins一致 |
| Judge source/freeze/cases/receipts | 新run受保护本地产物已具备 | 由授权Host保管，不上传公开PR；搬迁必须原样完整依赖 | external anchor、source dependencies、distinct execution、deterministic cases |
| Expert | 新rundiagnostic有源码 | host-authored，不是CaP盘子策略；旧run策略另保留 | source/ref/hash，不将修改后expert借旧freeze/capture |
| model/gateway/CLI | 历史调用成功与失败均有 | 用户提供新deployment connection，不读/复制keys | same封装、tools、session/recovery、HTTP与terminal分别记录 |
| 600s超时/output预算 | 用户历史要求及部署经验存在；当前外部gateway WAIT_LIMIT900、run relay590/child600 | 不完全一致；后续独立授权协调，不能由一份README保证所有层一致 | exact settings/usage/timeout trace；unknown cost不是0 |
| bwrap/PRoot | 当前已安装或历史可用，见环境表 | 强bwrap worker CI跨环境未解决；PRoot仅weak兼容 | real worker可启动、IPC拒绝/allowlist、不静默fallback |
| FFmpeg/ffprobe | 本机已有mixed tools/overlay | 新Linux目标最好一致Linux toolchain；当前Windows wrapper不是通用依赖 | decode/frames/timebase、精确版本与stderr |
| 数据目录/容量/备份 | E盘已有；旧云卷UNKNOWN | 指定新持久卷，保留Git DB和artifact closure | 挂载/空间/权限/backup/restore实测 |
| 外部模型权重/训练 | 当前任务不需要 | upstream H3/Seedance/openpi不属于此次必须运行范围 | 若未来授权再获取和另验收，不冒充已train |
| 独立Gate/数据准入 | 原run1206历史PASS；新smoke无全面quality gate | export成功不是admission；需目标明确的独立评审 | state/action/render/Judge refs、物理/视觉/动作replay分列 |

## 3. 复现顺序（仅建议，未执行）

1. 选pin和目标：历史be550e3复跑 / 当前native接口 / 原盘子能力。固定验收维度；不要混分母。
2. 准备一份**新部署manifest**：CPU/Isaac/native interpreter、exact packages、GPU/driver、CLI/provider、limits、bwrap、FFmpeg、资源根。所有未確認为UNKNOWN。
3. 校验输入闭包：source/archive、request、layout、robot package、SimReady BOM、migration bundle、store refs、frozen judge授权边界。先备份旧目录，不先清理依赖。
4. 先解决PR57 CI fixture：同Ubuntu/Python3.11最小节点复现并记录worker stderr，区分mount/interpreter/IPC/fd。当前审计不修。
5. 用新run做same-backend scene check；control/solver/assets改变即重新check。新的scene refs传到Episode，不借旧passed scene。
6. 先一个完整captured Episode验证框架数据流（含可评估失败）；不以policy失败证明framework通路不存在，也不以framework可记录证明任务成功。
7. 同源recorded-state render，all-state readback；HDF5对齐按每流sample网格检查；末段非网格tick的视觉coverage另验。
8. 原任务如需能力基准再冻结Judge，开发3seeds，冻结执行config后5个新独立seed，各一次，保留失败、不可用Episode和hard constraint violations。能力提高不在本审计实现。
9. 最后才独立admission/backup。把通过范围写成“仿真合成”，不能real-ready。

## 4. 关键命令模板（不在审计执行）

下面仅用于后续授权后的复现准备，`FRESH_*`必须是新的输出、不是旧实验文件，不能照抄旧部署凭据或隐藏种子。

```bash
# 主线软件安装（新环境，后续授权时才执行）
python -m pip install -e '.[dev,workflow,mujoco]'
# native broker cwd会变化，必须绝对PYTHONPATH
export PYTHONPATH='/absolute/new-checkout/src'
export MUJOCO_GL=egl
# 最小CI失败节点
python -m pytest -q -s \
 'tests/test_native_scene_broker.py::test_real_local_broker_job_host_and_strong_guest[True]'
# 通用同源render入口已有，先准备符合当前schema的variants/request配置
python tools/render_episode.py spec --work "$FRESH_WORK" --episode "$EPISODE_REF" \
 --variants "$VARIANTS" --render "$RENDER_JSON" --out "$FRESH_SPEC"
python tools/render_episode.py render --work "$FRESH_WORK" --spec "$FRESH_SPEC" --out "$FRESH_RENDER"
python -m datafarm.entry.episode_export --store "$FRESH_WORK/store" --episode-ref "$EPISODE_REF" \
 --render-manifest "$FRESH_RENDER" --verdict "$VERDICT" --output "$FRESH_HDF5"
```

原run的 `run-production-broker-position.py` **不能作为无损复跑命令**：它会写`deployment-config.json/portable-contract.json/broker-adapter.json`和固定attempt目录。后续先复制task resources到新run并改output，不能覆盖历史结果。

源签名：`tools/render_episode.py:282–305`；`src/datafarm/entry/episode_export.py:36–73`；`src/datafarm/entry/native_scene_rollout.py:19–96,203–205`；`docs/reference/native-mujoco-production.md`。

## 5. 最重要的资料缺口

- 旧run1206全量manifest/episodes/HDF5/raw render/原config和包闭包，旧server/卷当前是否仍存活。
- 当前部署可搬迁的exact环境清单与license closure；不以“同名venv”代替。
- native源码跨CI Python/bwrap验证闭合；当前CI明显失败。
- 新online资产获取证据，特别原盘子尺寸/凸边/碰撞及抽屉prismatic检查，而非方块替代。
- 原任务CaP生成来源、冻结Judge数据流与任务能力分列，以及5seed新的评估。
- wrist可见性与RTX同源渲染验收；状态回放与action replay的独立复跑。
- 独立snapshot与test日志的命令/HEAD封装；目前log没有完整指纹，后续应随run记录。
- 长期持久化/备份恢复演练；本次仅盘点，无演练、无新连接。

## 6. 后续建议优先级

**P0**：先保存source/store/robot/asset闭包与许可证；定位#57 CI失败；确认旧卷/新部署授权。\
**P1**：一致Linux环境manifest、同后端scene+capture+render+对齐canary；修正文档authority歧义。\
**P2**：原盘子CaP能力基准、wrist/RTX视觉和action replay；不要用临时nearclip或speed policy绕过代替永久修复。\
**P3**：基线稳定后再评审Common Runtime facade。设计见同目录提案，当前未实现也不需要先引入HexaShell。
