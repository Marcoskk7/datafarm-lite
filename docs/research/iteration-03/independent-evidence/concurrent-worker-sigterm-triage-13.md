# Concurrent worker SIGTERM 独立只读调查 13

## 结论

**调查完成；SIGTERM 的直接发送者尚未确证。未发现已审核测试清理代码存在全机误杀路径。**

新取得上一 boot 的完整系统日志：**09:15:23Z 确实发生 global OOM**，直接受害者是 **python PID 2716**（anon-rss 4,840,632 kB），不是三个 ledger child。当时 `Free swap = 0kB`、`Total swap = 2097152kB`。因此 OOM 事件已由证据确认，但 **OOM → 三个 child 的 SIGTERM 因果链仍是有证据支持的候选机制，而非已确认根因**。

只写本报告及同名 JSON。不运行 API、仿真、pytest、kill/shutdown；不改源码、不读 private Judge/Holdout。速度约束已按用户最新指示暂缓，不在本调查中恢复或设为门槛。

## 1. 实际时间线（UTC；北京时间 +8）

| Worker | Sentinel PID / 记录 SID | Child PID | Child start | Child exit | 结果 |
|---|---:|---:|---|---|---|
| fullcpu11 | 398 / 398 | 399 | 09:01:57 | **09:15:23** | -15 |
| capspeed13 | 5293 / 5293 | 5296 | 09:14:05 | **09:15:23** | -15 |
| capexport11 | 556 / 556 | 557 | 09:06:23 | **09:15:24** | -15 |

三个退出发生在一秒窗口，并非严格同一秒。`workers.json.exit_code` 来自 sentinel 等待的 **child**；sentinel 自身对非零 child 返回 1。最终 heartbeat 分别为 09:14:57、09:15:05、09:15:24，三个 sentinel 日志均 0 bytes；它们成功写出了 child 退出事件，不能据此宣称 sentinel 也被 -15 杀死。

fullCPU `runs/full-cpu-11/pytest.log` 为 913 bytes，最后完整进度 **34%**，随后 40 个点；`progress.json` 仍为 testing。**没有 result.json / results.xml**。从 child start 到 exit 约 806 秒，配置 timeout 为 1800 秒；没有 timeout 完成回执。归类 **interrupted/incomplete**，不能算 pass，亦不能编造具体测试断言失败。quiet 日志没有运行中 nodeid，不能只凭百分比确定是哪项测试。

## 2. 只读测试与进程清理审核

- `runs_cli.py:96–105`：每个 sentinel 用 `start_new_session=True` 启动；`ledger_exec.py:32` 的实际 child 继承该 session/group。三个记录 SID 不同，单一正常正 PGID 的 killpg 不会跨越这些组。
- `test_configurable_runtime.py:183–195,302–312`：临时 work 的停止文件/自己创建的 TERM-resistant child；driver `230–263` 为新 session，只清理 own child group。
- `test_pipeline_phases.py:118–134`：phase cap 路径；`phases.py:402–428` 创建新 session，只用 `process.pid` 终止它自己的组。
- `test_e2e_runner.py:289–321,434–449`：临时 PID 文件的 own child；信号为 SIGKILL，monkeypatch 局部恢复。没有按名字扫描全机终止。
- `test_h3_pool.py:32–46,136–143`：只清理 fixture `PROCS`/临时队列自己启动的 worker；H3 pool `127–129` 使用新 session，SIGKILL。
- `test_native_scene_broker.py:231–263`：自己 launch 的 LocalRolloutBackend child；`expert/rollout.py:483–485` 使用新 session，超时 kill own group。
- `runtime.py:92–100` 扫 `/proc` 是 **按指定 PGID 的只读存活检查**，并非把扫到的所有 PID 杀掉；`terminate_group` 还拒绝本 supervisor 的 PGID。
- `batch_exec.py:63–97` 仅对自身 timeout child 的新 group 转发/TERM；agent session `190–192,279–283` 也是 own new-session child。
- 对 canonical `tests/src/tools` 的定向扫描未发现 `pkill/killall/pgrep/psutil` 全机终止或 WSL shutdown 命令；Windows `taskkill` 是 `/PID own-child /T /F`，不是 Linux 本案的全机名称杀进程路径。

**结论边界：没有发现能解释本次三个不同 worker 同时 -15 的测试误杀路径；这不是对任意外部脚本/所有行为的绝对证明。未执行任何杀进程测试。**

## 3. WSL / OOM 的证据与未知

上一 boot：`22b9fd6b5e2844fb83cfaace185b6875`；当前 boot：`443923b1-8d06-4944-ba52-3acac21165c6`。

普通 ubuntu 用户看不到完整系统 journal，`sudo -n` 要求密码；随后使用 **WSL root 的只读 journalctl** 成功读取，无配置变更。

### 已确认

1. 09:15:23.636386：python invoked oom-killer（触发进程 PID 7571）。09:15:23.640240：`global_oom, task_memcg=/init.scope, task=python,pid=2716`；紧接 `Out of memory: Killed process 2716`。不要把触发者或受害者自动归属于某个任务。
2. 同秒 PID1 记录 `init.scope: A process of this unit has been killed by the OOM killer.`
3. 当前 `systemctl show init.scope`：**OOMPolicy=stop / KillMode=control-group / KillSignal=15**。POSIX `setsid` 不会另建 systemd cgroup；因此不同 SID 不等于资源/终止域隔离。
4. 09:15:39，完整系统日志出现 PID1 `shutdown.target`、`poweroff.target`、`Shutting down`、`Journal stopped`，不仅是用户 manager 退出。它晚于 child 退出约 15–16 秒。
5. 后续 journal 有 WSL `InitTerminateInstanceInternal`：systemctl poweroff 10 秒未结束，调用 `reboot(RB_POWER_OFF)`。后来发生 boot 切换，**不能把 17:22 新 boot 直接当成 17:15 三个 SIGTERM 的已证原因**。
6. 用户可见 list-boots 的上一 boot 16:58:28→17:20:32 是首/末可见日志，不是准确存活边界；root 日志还能看到09:20:41的后续终止记录。

### 有证据支持但未确证的机制

共同 `/init.scope` 内发生 OOM，若这些 worker 也在该 cgroup，`OOMPolicy=stop` + control-group TERM 可以连带停止不同 session 的 worker。**缺事故时三个 worker 的 `/proc/PID/cgroup`，也缺 SIGTERM 的 sender PID/UID；当前 policy 不能替代事故时 policy 快照。** 该候选比“某个测试全机 kill”有更具体的系统证据，但还不能闭合归因。

### 仍未知

- 三个 TERM 是直接发给 child，还是先给 sentinel 再转发；`ledger_exec.py:39–63` 在 child code<0 时只写 killed-by-signal，丢失 received/forwarded 的区分。
- PID2716是哪项任务、事故 worker是否同一cgroup、旧boot policy、WSL poweroff的触发者。
- 没有证明三个 child 是内核直接 OOM 受害者。内核直接 OOM kill 与 -15 不能混为一谈。

## 4. 后续最小方向（仅建议，未实施）

1. 首选保存本报告 JSON 内实际 old-boot journal；只读复核命令：

```powershell
wsl.exe -d Ubuntu-24.04 -u root -- journalctl -b 22b9fd6b5e2844fb83cfaace185b6875 --utc --since "2026-12-10 09:15:20 UTC" --until "2026-12-10 09:15:41 UTC" --no-pager -o short-iso-precise
```

2. 后续获授权的运行，启动即记录 boot-id、PID/PPID/PGID/SID、cgroup、系统 OOM/资源属性；signal-forwarded 单独写事件，不能被负退出码覆盖。该缺口是**确实存在的可观测性不足**，不是已证明杀进程 bug。
3. 后续考虑支持的 per-run systemd service/cgroup 和内存/并发预算；只用新 session 不够。不要仅改 OOMPolicy 去掩盖失败。fullCPU+渲染/导出同时运行应先测内存占用，不自动重发旧批次。
4. 若必须确定 sender，需要未来明确授权的审计/eBPF信号观测；本次历史日志不能补造 sender。

## 5. 产物与源状态

源码 `ae01e5b9f8152670ae940c21471fa7d6de923746`；完成时 `git status --porcelain` 空。此前速度 WIP 的归档/恢复由主代理执行，本 reviewer 未改源码。

证据：三个 `R/runs/ledger/PRUN-…/{workers.json,events.jsonl,heartbeats,logs}`、`R/runs/full-cpu-11/{configuration.json,progress.json,pytest.log}`、三个 runtime wrapper、列出的源码/测试；精确路径、SHA-256、journal摘录和只读命令在同名 JSON。原失败全部保留，无测试复跑，无任务启动。