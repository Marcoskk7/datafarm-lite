# Native online HDF5 streaming 独立软件复审 17

**status: pass；blocking_count: 0。** 只读静态软件复审：未发现本次 diff 新增丢帧、错序、动作/状态语义变化或 gates 放宽。不是物理、视觉、Judge、完整数据 admission、fullsuite 或总体性能认证。

## 实际执行与绑定

- 实际使用 `functions.exec_command` / PowerShell 读 AGENTS/scope、targeted diff、源码、测试、helper、指定日志。执行身份取自真实 host 环境 thread `01a25d92-e63c-7d32-b28f-f3bfdb1f15b2`、session `01a25b03-c832-76f2-bf88-b3f31f398994`，不是自命名 reviewer。本报告不是 runtime admission certificate。
- 本 reviewer 测试/API/物理/重采集/源码修改均 **0**；仅写两份本报告。两次工具写入尝试先失败（PowerShell bare false；Node kernel init），未成功落盘，不充当交付。
- checkout：`C:\Users\31557\.codex\worktrees\phase3-grasp-physical-reliability\datafarm-reproduction-infrastructure`；base `ae01e5b9f8152670ae940c21471fa7d6de923746`；reviewed commit `627288a2163b81647f5776f4d648e7fc504499f1`；观察 HEAD `627288a2163b81647f5776f4d648e7fc504499f1`，两目标路径 porcelain 为空。主线已提交，实际重新读取 base→HEAD targeted diff，helper 无 diff，生产源 exact SHA 与之前一致。
- **CRLF/LF 限定**：两目标工作文件含少量 CRLF（生产源 1 处、测试源 3 处；其余为 LF），Git canonical blob 全为 LF；不把工作字节 SHA 当 canonical SHA。实际 `git hash-object --path` 与 committed blob 相同，raw blob 不同。下表分别列出，JSON sources 含 exact paths 和 newline counts。

| 源（checkout 相对路径；日志为 R 相对路径） | 工作 bytes | 工作 SHA256 |
|---|---:|---|
| `src/datafarm/adapters/export/hdf5_native_online.py` | 27848 | `f538725b11fe9e030f3ef3acc188da75f3e19f2a25bbf1bcb93df5029fd885f5` |
| `tests/test_hdf5_native_online.py` | 21117 | `bd68d93ee060ab8ab66fe1651920fc6458509be6f6a630966103d9ba789f6114` |
| `src/datafarm/adapters/export/hdf5_episode.py` | 11086 | `a361994abe765dbaa612eb62245e1e792beb9bff43e25650be8537e46e900132` |
| `logs/native-online-hdf5-streaming-unit-18.log` | 102 | `a2f00130b9276bd1a2485086a575b1fabcb65a1eaebd43d82609902664587ce8` |

| 源 | commit canonical blob ID | canonical bytes | canonical SHA256 |
|---|---|---:|---|
| `src/datafarm/adapters/export/hdf5_native_online.py` | `cd963c5f29fcaf4186f7eaa91f77a4e2788711b1` | 27847 | `663c229197b505bc7047903092ddd37cc9bafc9477182471cc88ba95216c4f51` |
| `tests/test_hdf5_native_online.py` | `965eeb1c6599d947dfad3f03d324cd897399dd53` | 21114 | `a566eea7f761b86c7b368533dab1debe0076eee8907eb0c0d04357ef64c54c88` |
| `src/datafarm/adapters/export/hdf5_episode.py` | `c4cb7ef8f27678bdc12ade7937992fa5cbfbf5a5` | 11086 | `a361994abe765dbaa612eb62245e1e792beb9bff43e25650be8537e46e900132` |

R：`E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-03-grasp-physical`。报告只绑定上述实际字节，不随后续源码 pin 重绑。

## 逐项结论

### RGB01 — pass
Original SHA/PNG bytes/magic, RGB mode, single frame, uint8 and camera shape validation preserved; no conversion/resampling. Writer authenticates again and writes exactly one frame to rgb[index].

依据：`hdf5_native_online.py:112-127,292-295,367-375`。

### ORDER01 — pass
Complete expected periodic plus fresh-terminal count/order checked first; stable per-camera manifest rows drive RGB and mapping metadata. Coincident periodic and terminal remain separate, not deduplicated.

依据：`hdf5_native_online.py:181-188,257-291,361-397; tests:104-142,299-337`。

### SEMANTICS01 — pass
Unchanged state/action writer; current-state index, preceding action [s-1,s), initial sentinel, observation intervals, event/callback identities, clocks and camera transforms retained.

依据：`hdf5_native_online.py:342,376-397; hdf5_episode.py:37-89,116-190`。

### TRUST01 — pass
Stored Episode/scene/runtime/expert refs, historical source pins, host timing, calibration, durable callback/frame completion and close receipts remain required. Per-write PNG authentication and final Episode/all-file readback kept. No gate relaxation.

依据：`hdf5_native_online.py:70-101,133-175,189-291,299-315,351-358,402-410`。

### PUBLISH01 — pass
Private staging, flush/close/fsync and exclusive fresh publish kept; no old HDF5 append/overwrite. Ordinary exceptions clean staging and attempt unique fsynced failure receipt then reraise. Receipt I/O failure preserves original error; early preflight outside receipt try is unchanged.

依据：`hdf5_native_online.py:331-343,398-426; hdf5_episode.py:92-97; tests:140-142,219-244,340-368`。

### MEMORY01 — pass
All-frame decoded dictionary and np.stack removed. Decoded RGB live memory no longer O(N*H*W*3); frame plus PNG/Pillow/HDF5 transient workspace. Episode/state/action arrays, manifests/JSONL/callback maps/inventory and metadata remain scale-dependent. No total O(1) or measured RSS claim.

依据：`hdf5_native_online.py:254-295,328-329,367-375; hdf5_episode.py:37-89,133-168; tests:299-337`。

### TEST01 — pass
New tests assert weakref array lifetime, no np.stack, 2N decodes/N integer hyperslab writes, exact per-camera pixels/order; pre-write and post-last-write source tamper refuses publication and preserves failure. Existing tests unchanged. Reviewer read, did not run tests.

依据：`tests/test_hdf5_native_online.py:299-368`。

## RGB 内存与软件证据边界

删除全量 decoded dictionary 与每相机 np.stack，实际去除 decoded RGB 的 `O(N·H·W·3)` cohort 保留。全形状 HDF5 dataset 在磁盘，不创建同形状 numpy cohort；一个 frame 加 PNG/Pillow/HDF5 临时 workspace，不能字面声称整个 RSS 只有一个数组。**Episode/state/action、manifest、JSONL、callback map、inventory 与 metadata 仍按规模驻留，不声称总体 O(1)**。

实际读到 102-byte 保存日志：`70 passed in 16.29s`。本 reviewer 未重跑，日志仅 progress/result，未独立确认 invocation/environment。新两相机 3×5 RGB 测试针对 lifetime、indexed writes、像素/顺序及 tamper 拒绝；原有 last=0,1,3,4、completed/failed 等测试不变。不是巨量 RSS benchmark、fullsuite 或真实 HDF5 recapture 成功证据。

## 非阻塞限定

- 两次 PNG 解码加最终 hashing 带来 CPU/I/O 成本，未 benchmark。
- 继承的 final recheck→publish 间隙、多文件非 snapshot 读取仍存在；不宣称绝对 TOCTOU-free、mutate-and-restore 防御或 producer honesty。diff 未取消或放宽复核。
- fresh publish、stage cleanup、ordinary-exception failure receipt 保留；receipt I/O 失败保留原异常，早期 preflight 在 try 外也是原行为。
- 未来可补 middle-RGB-write exception / concurrent destination 回归；非当前 blocker，本次未执行。

**结论：仅 software scope pass。** `dataset_admission`、`calibration_pixel_verification` 仍 unverified；本报告无 gate 豁免，不认证物理/视觉质量。保留所有旧报告、源码与原始数据。
