"""受信任的最小工作进程；生成程序不拥有本文件的 I/O 或操作系统接口。"""
import builtins
import ctypes
import json
import math
import os
from pathlib import Path
import sys
import time
import signal
import tempfile
import threading

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from datafarm.judge.execution import SAFE_BUILTINS, audit_source, validate_worker_resources
from datafarm.judge.protocol import result


def resource_limits(memory_mb, timeout_s, *, file_bytes=0, cpu_hard_s=None):
    """POSIX 使用 rlimit，Windows 使用 Job Object；限额不可用时拒绝执行。"""
    if os.name != 'nt':
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (memory_mb*1024**2, memory_mb*1024**2))
        cpu = max(1, math.ceil(timeout_s))
        hard = max(cpu, math.ceil(cpu_hard_s)) if cpu_hard_s is not None else cpu
        resource.setrlimit(resource.RLIMIT_CPU, (cpu, hard + 1))
        resource.setrlimit(resource.RLIMIT_FSIZE, (file_bytes, file_bytes))
        return
    from ctypes import wintypes as w
    class Basic(ctypes.Structure):
        _fields_ = [('user', ctypes.c_int64), ('job_user', ctypes.c_int64), ('flags', w.DWORD),
                    ('min_ws', ctypes.c_size_t), ('max_ws', ctypes.c_size_t), ('active', w.DWORD),
                    ('affinity', ctypes.c_size_t), ('priority', w.DWORD), ('scheduling', w.DWORD)]
    class IO(ctypes.Structure):
        _fields_ = [(n, ctypes.c_uint64) for n in ('read_ops', 'write_ops', 'other_ops', 'read', 'write', 'other')]
    class Extended(ctypes.Structure):
        _fields_ = [('basic', Basic), ('io', IO), ('process_memory', ctypes.c_size_t),
                    ('job_memory', ctypes.c_size_t), ('peak_process', ctypes.c_size_t), ('peak_job', ctypes.c_size_t)]
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateJobObjectW.restype = w.HANDLE
    kernel.SetInformationJobObject.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
    kernel.GetCurrentProcess.restype = w.HANDLE
    handle = kernel.CreateJobObjectW(None, None)
    limits = Extended()
    limits.basic.flags = 0x100  # JOB_OBJECT_LIMIT_PROCESS_MEMORY
    limits.process_memory = memory_mb*1024**2
    if (not handle or not kernel.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits))
            or not kernel.AssignProcessToJobObject(handle, kernel.GetCurrentProcess())):
        raise RuntimeError('Cannot install Windows worker memory limit')
    # 内核 handle 随进程退出释放；不能在生成代码执行前关闭这个限额容器。


def execute(payload, *, limits_installed=False):
    from datafarm.kernel.measurement_transport import transport_scope
    from datafarm.kernel.measurement_geometry_codec import binary_geometry_scope
    with transport_scope(payload.get("measurement_transport_limits")), binary_geometry_scope(
            payload.get("binary_geometry_limits")):
        return _execute(payload, limits_installed=limits_installed)


def _execute(payload, *, limits_installed=False, prepare_only=False):
    if not limits_installed:
        resource_limits(payload['memory_mb'], payload['timeout_s'])
    episode = payload['episode']
    from datafarm.kernel.measurement_transport import require_binding
    require_binding(episode)
    if 'episode_measurements' in episode and not prepare_only:
        # Direct execute is a trusted helper. The production main path validates
        # the complete envelope once in _validate_and_prepare before fork.
        from datafarm.kernel.episode_measurements import validate_sample_clock
        validate_sample_clock(episode['episode_measurements'], len(episode['actions']),
                              episode['control_dt_s'])
    if prepare_only:
        audit_source(payload["source"])
        return None
    return _evaluate(payload)


def _evaluate(payload):
    episode = payload["episode"]
    tree = audit_source(payload['source'])
    allowed = {name: getattr(builtins, name) for name in SAFE_BUILTINS}
    def import_math(name, *args, **kwargs):
        if name != 'math':
            raise ValueError('Only math available')
        return math
    allowed['__import__'] = import_math
    def geometry(geometry_id, control_step, substep_index):
        # Trusted, explicit selector; no paths, files or implicit expansion.
        for record in payload.get('geometry_evidence', {}).get('records', []):
            if (record['geometry_id'], record['control_step'], record['substep_index']) == (geometry_id, control_step, substep_index):
                return record['vertices_world_m']
        raise ValueError('Requested numeric geometry evidence unavailable')
    from datafarm.judge.public_facts import contact_fact, detachment_fact, relative_pose_fact, window_fact, boundary_fact
    from datafarm.judge.geometry_relations import halfspace_relation, support_plane_relation
    scope = {'__builtins__': allowed, 'math': math, 'result': result, 'geometry': geometry,
             'contact_fact': contact_fact, 'detachment_fact': detachment_fact,
             'relative_pose_fact': relative_pose_fact, 'halfspace_relation': halfspace_relation,
             'support_plane_relation': support_plane_relation, 'window_fact': window_fact,
             'boundary_fact': boundary_fact}
    exec(compile(tree, '<generated-judge>', 'exec'), scope)
    value = scope['evaluate'](episode, payload['contract'], payload['scene'])
    from datafarm.judge.episode_input import unavailable_conditions
    unavailable = unavailable_conditions(episode,payload['contract'],payload.get('geometry_evidence'))
    if unavailable:
        from datafarm.judge.protocol import validate_result
        value = validate_result(value,payload['contract'])
        # Missing prerequisites cannot be asserted true OR false by the source.
        # Other conditions retain actual results; None/error ABI stays unchanged.
        predicates = dict(value['predicate_results'])
        predicates.update({name:None for name in unavailable})
        metrics = dict(value['metrics'])
        metrics['host_missing_evidence'] = unavailable
        value = result(predicates,metrics,value['reason_code'])
    return value


def _rss_bytes():
    if os.name != "nt":
        import resource
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return rss if sys.platform == "darwin" else rss * 1024
    # Windows process peak working set (not Job limit or current RSS).
    from ctypes import wintypes as w
    class Counters(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("faults", w.DWORD)] + [
            (n, ctypes.c_size_t) for n in ("peak", "working", "paged_peak", "paged",
                                         "nonpaged_peak", "nonpaged", "pagefile", "pagefile_peak")]
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = w.HANDLE
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD]
    if psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        return counters.peak
    return None


def _cgroup_mounts(cgroups, mountinfo):
    """Map membership through actual mount roots (including namespaces).

    /proc/self/cgroup membership may be host-relative while mount root is the
    container's subtree. Never append that host path to a namespaced root.
    """
    import posixpath
    def unescape(value):
        import re
        return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), value)
    memberships = []
    for row in cgroups.splitlines():
        _, controllers, relative = row.split(":", 2)
        memberships.append((set(controllers.split(",")) if controllers else set(), relative))
    mapped = []
    for row in mountinfo.splitlines():
        left, right = row.split(" - ", 1)
        fields, filesystem = left.split(), right.split()
        if filesystem[0] not in ("cgroup", "cgroup2"):
            continue
        root, target = unescape(fields[3]), unescape(fields[4])
        mounted_controllers = set(filesystem[2].split(","))
        for controllers, membership in memberships:
            if filesystem[0] == "cgroup2":
                if controllers:
                    continue
                kinds = ("unified",)
            else:
                kinds = tuple(sorted(controllers & mounted_controllers & {"memory", "cpu"}))
                if not kinds:
                    continue
            normalized = posixpath.normpath(membership)
            mount_root = posixpath.normpath(root)
            if not normalized.startswith("/") or not mount_root.startswith("/"):
                continue
            if normalized != mount_root and not normalized.startswith(mount_root.rstrip("/") + "/"):
                continue
            suffix = normalized[len(mount_root):].lstrip("/")
            mapped.append({"controllers": kinds, "membership": membership,
                           "mount_root": root, "mount_point": target,
                           "path": posixpath.join(target, suffix) if suffix else target})
    return mapped


def _cgroup_snapshot():
    """Read only counters proven to belong to this process's cgroup mount."""
    if sys.platform != "linux":
        return {"availability": "unavailable", "reason": "not_linux"}
    try:
        mounts = _cgroup_mounts(Path("/proc/self/cgroup").read_text(),
                               Path("/proc/self/mountinfo").read_text())
        results = []
        for mapped in mounts:
            kinds = mapped["controllers"]
            names = (("memory.current", "memory.max", "memory.peak", "memory.events", "cpu.stat")
                     if "unified" in kinds else
                     ("memory.usage_in_bytes", "memory.limit_in_bytes", "memory.max_usage_in_bytes",
                      "memory.failcnt", "memory.stat") if "memory" in kinds else
                     ("cpu.stat", "cpu.cfs_quota_us", "cpu.cfs_period_us"))
            values, failures = {}, {}
            for name in names:
                try:
                    values[name] = (Path(mapped["path"]) / name).read_text().strip()
                except OSError as exc:
                    values[name] = None
                    failures[name] = type(exc).__name__
            results.append({**mapped, "counters": values, "errors": failures,
                            "availability": "observed" if any(v is not None for v in values.values()) else "unknown"})
        observed = any(r["availability"] == "observed" for r in results)
        return {"availability": "observed" if observed else "unknown", "mounts": results,
                "reason": None if observed else "no_readable_matching_cgroup_mount"}
    except (OSError, ValueError, IndexError) as exc:
        return {"availability": "unknown", "reason": type(exc).__name__ + ": " + str(exc)[:200]}


def _portable_cgroup(snapshot):
    """Keep observed counters; replace private locators with stable digests."""
    import hashlib
    output = {k:v for k,v in snapshot.items() if k != 'mounts'}
    output['mounts'] = []
    for mount in snapshot.get('mounts', []):
        row = {k:v for k,v in mount.items() if k not in
               {'path', 'membership', 'mount_root', 'mount_point'}}
        for key in ('path', 'membership', 'mount_root', 'mount_point'):
            if key in mount:
                row[key + '_sha256'] = hashlib.sha256(mount[key].encode()).hexdigest()
        output['mounts'].append(row)
    # Exceptions may include a private filename. Keep its type only.
    if output.get('availability') == 'unknown' and output.get('reason'):
        output['reason'] = output['reason'].split(':', 1)[0]
    return output


def _isolated_judge(payload):
    """Linux fork shares the validated input COW: no pickle or second JSON tree.

    Parent drains a bounded pipe while supervising wall time. wait4 supplies
    actual child CPU/RSS, including signal exits. SIGKILL alone stays UNKNOWN.
    """
    wall = time.monotonic()
    budget = payload["timeout_s"]
    if sys.platform != "linux":
        # A dedicated worker is already isolated from the caller. On Windows
        # an in-worker watchdog measures phase-local CPU rather than installing
        # a cumulative process CPU limit after ingestion.
        cpu_start = time.process_time()
        stopped = threading.Event()
        def watchdog():
            while not stopped.wait(0.01):
                if time.process_time() - cpu_start > budget:
                    os._exit(124)
        thread = threading.Thread(target=watchdog, daemon=True)
        thread.start()
        try:
            value = _evaluate(payload)
        finally:
            stopped.set()
            thread.join()
        return value, {"judge_cpu_time": time.process_time() - cpu_start,
                       "judge_wall_time": time.monotonic() - wall,
                       "peak_rss": _rss_bytes(), "isolation": "dedicated-worker-cpu-watchdog"}
    import select
    read_fd, write_fd = os.pipe()
    supervisor_pid = os.getpid()
    try:
        pid = os.fork()
    except BaseException:
        os.close(read_fd)
        os.close(write_fd)
        raise
    if pid == 0:
        os.close(read_fd)
        try:
            # Own process group allows bounded cleanup even if trusted code
            # unexpectedly creates descendants. Generated code cannot fork.
            os.setsid()
            # If the supervisor is killed externally, do not orphan the Judge.
            parent_pid = supervisor_pid
            libc = ctypes.CDLL(None, use_errno=True)
            if libc.prctl(1, signal.SIGKILL, 0, 0, 0) != 0:  # PR_SET_PDEATHSIG
                raise OSError(ctypes.get_errno(), "Cannot set Judge parent-death signal")
            if os.getppid() != parent_pid or parent_pid == 1:
                os._exit(125)
            # All trusted output travels through the bounded result pipe. Keep
            # inherited host stdout/stderr private to avoid bypassing its cap.
            with open(os.devnull, "wb") as sink:
                os.dup2(sink.fileno(), 1)
                os.dup2(sink.fileno(), 2)
            signal.signal(signal.SIGXCPU, signal.SIG_DFL)
            signal.signal(signal.SIGALRM, signal.SIG_DFL)
            resource_limits(payload["memory_mb"], budget)
            response = {"ok": True, "result": _evaluate(payload)}
        except Exception as exc:
            response = {"ok": False, "error": type(exc).__name__ + ": " + str(exc)[:500]}
        try:
            # Encode bounded tokens, not a potentially unbounded full JSON
            # string/bytes allocation. Parent drains concurrently and checks
            # its own cap; a truncated response is never accepted.
            from datafarm.judge.protocol import canonical_chunks
            size = 0
            for chunk in canonical_chunks(response):
                size += len(chunk)
                if size > 2 * 1024**2:
                    os._exit(126)
                view = memoryview(chunk)
                while view:
                    written = os.write(write_fd, view)
                    if written <= 0:
                        os._exit(127)
                    view = view[written:]
        except Exception:
            os._exit(127)
        finally:
            os.close(write_fd)
        os._exit(0)
    os.close(write_fd)
    os.set_blocking(read_fd, False)
    chunks, size, killed, status, usage = [], 0, None, None, None
    eof = False
    kill_time = None

    def terminate(cause):
        nonlocal killed, kill_time
        if killed is not None:
            return
        killed, kill_time = cause, time.monotonic()
        try:
            os.killpg(pid, signal.SIGKILL)
        except ProcessLookupError:
            # Child may not have completed setsid yet.
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    try:
        # Pipe EOF does NOT mean the child has exited. Conversely, a reaped
        # child does not imply all result bytes have been drained. Supervise
        # both states without any blocking waitpid/wait4 after EOF or kill.
        while status is None or not eof:
            now = time.monotonic()
            if now - wall > budget + 1:
                terminate("JUDGE_WALL_TIME_EXCEEDED")
            if kill_time is not None and now - kill_time > 1:
                break  # Uninterruptible/external state remains UNKNOWN.
            if status is None:
                waited, child_status, child_usage = os.wait4(pid, os.WNOHANG)
                if waited:
                    status, usage = child_status, child_usage
            ready, _, _ = select.select([] if eof else [read_fd], [], [], 0.01)
            if ready:
                chunk = os.read(read_fd, 65536)
                if not chunk:
                    eof = True
                    continue
                size += len(chunk)
                if size > 2 * 1024**2:
                    terminate("JUDGE_OUTPUT_LIMIT_EXCEEDED")
                elif killed is None:
                    chunks.append(chunk)
    finally:
        os.close(read_fd)
        if status is None:
            terminate("JUDGE_SUPERVISOR_CLEANUP")
            # No blocking reap: an uninterruptible child can outlive SIGKILL.
            waited, child_status, child_usage = os.wait4(pid, os.WNOHANG)
            if waited:
                status, usage = child_status, child_usage
    signum = os.WTERMSIG(status) if status is not None and os.WIFSIGNALED(status) else None
    exit_code = os.WEXITSTATUS(status) if status is not None and os.WIFEXITED(status) else None
    diagnostics = {"judge_wall_time": time.monotonic() - wall,
                   "judge_cpu_time": usage.ru_utime + usage.ru_stime if usage else None,
                   "peak_rss": usage.ru_maxrss * 1024 if usage else None,
                   "isolation": "linux-fork-cow", "exit_signal": signum,
                   "exit_code": exit_code, "reaped": status is not None,
                   "termination_cause": killed or (
                       "RLIMIT_CPU_SIGXCPU" if signum == signal.SIGXCPU else
                       "JUDGE_OUTPUT_LIMIT_EXCEEDED" if exit_code == 126 else
                       "UNKNOWN" if signum or exit_code != 0 else "normal")}
    if signum or killed or exit_code != 0:
        return None, diagnostics
    response = json.loads(b"".join(chunks))
    if not response.get("ok"):
        diagnostics["error"] = response.get("error")
        return None, diagnostics
    return response["result"], diagnostics


def _validate_and_prepare(payload):
    from datafarm.judge.episode_input import validate_input, is_binary_measurement
    if is_binary_measurement(payload['episode'].get('episode_measurements')):
        # Binary descriptor validation requires NumPy. -I -S intentionally skips
        # site startup hooks; expose only this interpreter's installed packages,
        # never a host-supplied PYTHONPATH or generated import capability.
        import sysconfig
        # Python 3.12 -S does not initialize a venv prefix. Recover only the
        # active executable's standard venv package directory, not PYTHONPATH.
        executable_root = Path(sys.executable).parent.parent
        if (executable_root / 'pyvenv.cfg').is_file():
            package_dir = (executable_root / 'Lib/site-packages' if os.name == 'nt' else
                           executable_root / ('lib/python%d.%d/site-packages' % sys.version_info[:2]))
            if str(package_dir) not in sys.path:
                sys.path.append(str(package_dir))
        for key in ('purelib', 'platlib'):
            location = sysconfig.get_path(key)
            if location not in sys.path:
                sys.path.append(location)
    validate_input(payload["episode"], payload["contract"],
                   geometry_evidence=payload.get("geometry_evidence"))
    _execute(payload, limits_installed=True, prepare_only=True)


def ingest_stage_budgets(ingest_cpu, ingest_wall):
    """Host-only finite stage caps; defaults retain the effective overall caps."""
    budgets = {}
    for stage in ("input_read", "json_parse", "validation"):
        values = []
        for kind, default, ceiling in (("CPU", ingest_cpu, 3600),
                                       ("WALL", ingest_wall, 7200)):
            name = "DATAFARM_JUDGE_MAX_" + stage.upper() + "_" + kind + "_S"
            try:
                value = float(os.environ.get(name, default))
            except (ValueError, TypeError):
                raise ValueError("Invalid " + stage + " " + kind + " budget") from None
            if not math.isfinite(value) or not 0 < value <= ceiling:
                raise ValueError("Invalid " + stage + " " + kind + " budget")
            values.append(value)
        budgets[stage] = tuple(values)
    return budgets


class _IngestStages:
    """Reuse process timers, without resetting cumulative RLIMIT_CPU.

    POSIX REAL/PROF timers interrupt blocking reads and Python work. Python
    handlers can be delayed by C calls holding the GIL (including JSON parsing);
    end checks detect overruns but are NOT a hard realtime C-call deadline.
    Platforms without setitimer have cooperative/end checks only. The existing
    host timeout and overall process resource limits remain the final backstop.
    No threads, subprocesses or copies of the input tree are introduced here.
    """
    def __init__(self, budgets, cpu, wall, cpu_start, wall_start, diagnostics):
        self.budgets, self.cpu, self.wall = budgets, cpu, wall
        self.cpu_start, self.wall_start = cpu_start, wall_start
        self.diagnostics = diagnostics
        self.stage = None
        self.timer_failure_reason = None
        self.saved = {}
        self.saved_cpu_handler = None
        self.timers = hasattr(signal, "setitimer") and hasattr(signal, "ITIMER_PROF")

    def install(self):
        if sys.platform == "linux":
            self.saved_cpu_handler = signal.signal(signal.SIGXCPU, self._overall_cpu_expired)
        if self.timers:
            for signum, timer in ((signal.SIGALRM, signal.ITIMER_REAL),
                                  (signal.SIGPROF, signal.ITIMER_PROF)):
                self.saved[signum] = (signal.getsignal(signum), signal.getitimer(timer), timer)
                signal.signal(signum, self._expired)
        self.diagnostics["ingest_stage_enforcement"] = (
            "posix-timers-with-python-handler-delay" if self.timers else "cooperative-checks")
        self.diagnostics["ingest_stage_budgets"] = {
            name: {"max_cpu_s": cap[0], "max_wall_s": cap[1]}
            for name, cap in self.budgets.items()}

    def _stop_timers(self):
        if self.timers:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.setitimer(signal.ITIMER_PROF, 0)

    def _fail(self, reason):
        self._stop_timers()
        raise TimeoutError(reason)

    def _overall_cpu_expired(self, signum, frame):
        self.timer_failure_reason = self.timer_failure_reason or "INGEST_CPU_TIME_EXCEEDED"
        self.diagnostics["timer_failure_reason"] = self.timer_failure_reason
        self._fail(self.timer_failure_reason)

    def _expired(self, signum, frame):
        # A timer may be rounded by the kernel; rearm if it fired just early.
        try:
            self.check()
            self._arm()
        except TimeoutError as exc:
            # Import machinery can replace a handler exception with ImportError.
            # Record only a failure actually raised by a timer handler.
            self.timer_failure_reason = self.timer_failure_reason or str(exc)
            self.diagnostics["timer_failure_reason"] = self.timer_failure_reason
            raise

    def check(self):
        now_cpu, now_wall = time.process_time(), time.monotonic()
        if now_cpu - self.cpu_start >= self.cpu:
            self._fail("INGEST_CPU_TIME_EXCEEDED")
        if now_wall - self.wall_start >= self.wall:
            self._fail("INGEST_WALL_TIME_EXCEEDED")
        if self.stage is not None:
            cap_cpu, cap_wall = self.budgets[self.stage]
            if now_cpu - self.stage_cpu >= cap_cpu:
                self._fail(self.stage.upper() + "_CPU_TIME_EXCEEDED")
            if now_wall - self.stage_wall >= cap_wall:
                self._fail(self.stage.upper() + "_WALL_TIME_EXCEEDED")

    def _arm(self):
        if not self.timers:
            return
        cpu = self.cpu - (time.process_time() - self.cpu_start)
        wall = self.wall - (time.monotonic() - self.wall_start)
        if self.stage is not None:
            cap_cpu, cap_wall = self.budgets[self.stage]
            cpu = min(cpu, cap_cpu - (time.process_time() - self.stage_cpu))
            wall = min(wall, cap_wall - (time.monotonic() - self.stage_wall))
        signal.setitimer(signal.ITIMER_REAL, max(wall, 0.000001))
        signal.setitimer(signal.ITIMER_PROF, max(cpu, 0.000001))

    def phase(self, stage):
        from contextlib import contextmanager
        @contextmanager
        def scope():
            self.check()
            self.stage = stage
            self.stage_cpu, self.stage_wall = time.process_time(), time.monotonic()
            self.diagnostics["processing_stage"] = stage
            completed = False
            try:
                self._arm()
                yield
                if self.timer_failure_reason is not None:
                    self._fail(self.timer_failure_reason)
                self.check()
                completed = True
            except BaseException as exc:
                if self.timer_failure_reason is not None:
                    if isinstance(exc, TimeoutError) and str(exc) == self.timer_failure_reason:
                        raise
                    raise TimeoutError(self.timer_failure_reason) from exc
                raise
            finally:
                # Failure must unwind with timers disabled: rearming an
                # expired overall timer could replace the original exception.
                self._stop_timers()
                self.diagnostics[stage + "_cpu_time"] = time.process_time() - self.stage_cpu
                self.diagnostics[stage + "_wall_time"] = time.monotonic() - self.stage_wall
                self.stage = None
                if completed:
                    self._arm()
        return scope()

    def close(self):
        for _, (_, _, timer) in self.saved.items():
            signal.setitimer(timer, 0)
        for signum, (handler, previous, timer) in self.saved.items():
            signal.signal(signum, handler)
            signal.setitimer(timer, *previous)
        self.saved.clear()
        if self.saved_cpu_handler is not None:
            signal.signal(signal.SIGXCPU, self.saved_cpu_handler)
            self.saved_cpu_handler = None


def main(argv=None):
    """Bound ingest independently, then execute against the validated COW tree."""
    wall, cpu = time.monotonic(), time.process_time()
    stages = None
    private_cgroup_before = _cgroup_snapshot()
    diagnostics = {"schema_version": "judge-resource-diagnostics/1", "processing_stage": "bootstrap",
                   "cgroup_before": _portable_cgroup(private_cgroup_before)}
    try:
        from datafarm.judge.protocol import check
        from datafarm.judge.execution import ingest_budget
        args = sys.argv[1:] if argv is None else argv
        check(len(args) == 3, 'Expected trusted worker bootstrap limits')
        max_input, memory_mb, timeout_s = int(args[0]), int(args[1]), float(args[2])
        validate_worker_resources(max_input, memory_mb, timeout_s)
        ingest_cpu, ingest_wall = ingest_budget()
        stage_budgets = ingest_stage_budgets(ingest_cpu, ingest_wall)
        # On Linux the Judge runs in a fresh fork child. The parent's CPU
        # guard covers only its ingest/supervision work, never child CPU time.
        # Windows uses the phase-local watchdog in this dedicated worker.
        parent_cpu = ingest_cpu if sys.platform == "linux" else ingest_cpu + math.ceil(timeout_s) + 2
        resource_limits(memory_mb, parent_cpu, file_bytes=max_input,
                        cpu_hard_s=max(parent_cpu + 2, timeout_s))
        stages = _IngestStages(stage_budgets, ingest_cpu, ingest_wall, cpu, wall, diagnostics)
        stages.install()
        # Spool bounded chunks; raw bytes are released before Judge execution.
        with tempfile.TemporaryFile(mode="w+b") as spool:
            with stages.phase("input_read"):
                size = 0
                while True:
                    stages.check()
                    chunk = sys.stdin.buffer.read(min(1024**2, max_input + 1 - size))
                    stages.check()
                    if not chunk:
                        break
                    size += len(chunk)
                    check(size <= max_input, "Worker input exceeds limit")
                    spool.write(chunk)
                del chunk
                spool.seek(0)
            with stages.phase("json_parse"):
                payload = json.load(spool)
        check(type(payload.get('max_input')) is int and payload['max_input'] == max_input,
              'Worker payload input limit mismatch')
        check(type(payload.get('memory_mb')) is int and payload['memory_mb'] == memory_mb,
              'Worker payload memory limit mismatch')
        check(type(payload.get('timeout_s')) in (int, float) and payload['timeout_s'] == timeout_s,
              'Worker payload timeout mismatch')
        with stages.phase("validation"):
            from datafarm.kernel.measurement_transport import transport_scope
            from datafarm.kernel.measurement_geometry_codec import binary_geometry_scope
            with transport_scope(payload.get("measurement_transport_limits")), binary_geometry_scope(
                    payload.get("binary_geometry_limits")):
                _validate_and_prepare(payload)
        diagnostics.update(ingest_wall_time=time.monotonic() - wall,
                           ingest_cpu_time=time.process_time() - cpu,
                           input_bytes=size, peak_rss=_rss_bytes(),
                           max_ingest_cpu_s=ingest_cpu, max_ingest_wall_s=ingest_wall,
                           max_judge_cpu_s=timeout_s)
        check(diagnostics["ingest_cpu_time"] <= ingest_cpu, "INGEST_CPU_TIME_EXCEEDED")
        check(diagnostics["ingest_wall_time"] <= ingest_wall, "INGEST_WALL_TIME_EXCEEDED")
        stages.close()
        if sys.platform == "linux":
            # Ingest is finished. Reserve bounded parent supervision CPU without
            # charging child CPU or trying to raise the inherited hard ceiling.
            import resource
            _, hard_cpu = resource.getrlimit(resource.RLIMIT_CPU)
            resource.setrlimit(resource.RLIMIT_CPU, (min(math.ceil(ingest_cpu + 2), hard_cpu), hard_cpu))
        diagnostics["processing_stage"] = "judge"
        value, judge_metrics = _isolated_judge(payload)
        peak = diagnostics["peak_rss"]
        diagnostics.update(judge_metrics)
        diagnostics["peak_rss"] = max(peak or 0, diagnostics.get("peak_rss") or 0) or None
        if value is None:
            response = {"ok": False, "error": diagnostics.get("error") or
                        "Judge execution terminated: " + diagnostics.get("termination_cause", "UNKNOWN")}
        else:
            diagnostics["processing_stage"] = "complete"
            response = {"ok": True, "result": value}
    except Exception as exc:
        response = {'ok': False, 'error': type(exc).__name__ + ': ' + str(exc)[:500]}
    finally:
        if stages is not None:
            stages.close()
    private_cgroup_after = _cgroup_snapshot()
    diagnostics["cgroup_after"] = _portable_cgroup(private_cgroup_after)
    diagnostics["total_wall_time"] = time.monotonic() - wall
    diagnostics.setdefault("ingest_cpu_time", time.process_time() - cpu)
    diagnostics.setdefault("peak_rss", _rss_bytes())
    response["resource_diagnostics"] = diagnostics
    response["private_resource_diagnostics"] = {"cgroup_before": private_cgroup_before,
                                                "cgroup_after": private_cgroup_after}
    sys.stdout.write(json.dumps(response, ensure_ascii=True, allow_nan=False))


if __name__ == '__main__':
    main()
