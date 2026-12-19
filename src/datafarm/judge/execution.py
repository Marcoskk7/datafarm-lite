"""只执行无 I/O 的 Python 子集，并对每次判定设置进程资源边界。"""
import ast
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from .protocol import JudgeError, canonical_chunks, check, error_result, finite_tree, result, validate_episode, validate_result

SAFE_BUILTINS = ('abs', 'all', 'any', 'bool', 'dict', 'enumerate', 'float', 'int', 'isinstance',
                 'len', 'list', 'max', 'min', 'range', 'reversed', 'round', 'sorted', 'str', 'sum', 'tuple', 'zip',
                 'ValueError', 'KeyError', 'IndexError', 'TypeError', 'ZeroDivisionError')
METHODS = {'get', 'items', 'keys', 'values', 'append', 'extend', 'copy', 'count', 'index'}
MATH = {'sqrt', 'sin', 'cos', 'tan', 'asin', 'acos', 'atan', 'atan2', 'fabs', 'floor', 'ceil',
        'isfinite', 'hypot', 'degrees', 'radians', 'pi', 'inf', 'isclose',
        'fsum', 'ulp', 'nextafter', 'frexp', 'ldexp', 'prod', 'dist', 'copysign',
        'isnan', 'isinf', 'log', 'log2', 'log10', 'log1p', 'exp', 'expm1', 'trunc', 'modf', 'e', 'tau'}
HOST_FACTS = {'contact_fact', 'detachment_fact', 'relative_pose_fact',
              'halfspace_relation', 'support_plane_relation', 'window_fact', 'boundary_fact'}
RESERVED_HELPERS = {'result', 'geometry'} | HOST_FACTS
ALLOWED = {ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Import, ast.alias, ast.Return,
           ast.Assign, ast.AugAssign, ast.AnnAssign, ast.Expr, ast.If, ast.For, ast.While,
           ast.Break, ast.Continue, ast.Pass, ast.Try, ast.ExceptHandler, ast.Raise,
           ast.Name, ast.Load, ast.Store, ast.Constant, ast.List, ast.Tuple, ast.Dict, ast.Set,
           ast.Subscript, ast.Slice, ast.Attribute, ast.Call, ast.keyword,
           ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp,
           ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp, ast.comprehension,
           ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
           ast.USub, ast.UAdd, ast.Not, ast.And, ast.Or, ast.Eq, ast.NotEq, ast.Lt,
           ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn, ast.Is, ast.IsNot}


def audit_source(source):
    """闭集语法与能力审计：禁止文件、反射、动态执行、外部库和任意属性访问。"""
    check(isinstance(source, str) and 0 < len(source.encode()) <= 64000, 'Invalid source size')
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        raise JudgeError('Invalid Python syntax') from exc
    for node in tree.body:
        check(isinstance(node, (ast.FunctionDef, ast.Import)) or
              (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)),
              'Only functions, docstrings and import math allowed at top level')
    entries = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'evaluate']
    check(len(entries) == 1 and [a.arg for a in entries[0].args.args] == ['episode', 'task_contract', 'scene_metadata'],
          'Expected evaluate(episode, task_contract, scene_metadata)')
    functions = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    for node in ast.walk(tree):
        check(type(node) in ALLOWED, 'Forbidden syntax: ' + type(node).__name__)
        if isinstance(node, ast.Name):
            check(not (isinstance(node.ctx, ast.Store) and node.id in RESERVED_HELPERS), 'Do not assign host evidence/result helpers')
            check(not node.id.startswith('__') and node.id not in {'open', 'eval', 'exec', 'compile', 'getattr', 'setattr',
                  'globals', 'locals', 'vars', 'input', 'breakpoint', 'help', 'type', 'object', 'memoryview'}, 'Forbidden name')
        if isinstance(node, ast.Import):
            check(all(a.name == 'math' and a.asname in (None, 'math') for a in node.names), 'Only import math allowed')
        if isinstance(node, ast.Attribute):
            check(node.attr in METHODS or (isinstance(node.value, ast.Name) and node.value.id == 'math' and node.attr in MATH),
                  'Forbidden attribute: ' + node.attr)
        if isinstance(node, ast.Call):
            check(isinstance(node.func, ast.Attribute) or
                  (isinstance(node.func, ast.Name) and node.func.id in {*SAFE_BUILTINS, *functions, *RESERVED_HELPERS}),
                  'Forbidden call target')
        if isinstance(node, ast.FunctionDef):
            check(node.name not in RESERVED_HELPERS, 'Use host-provided helpers; do not redefine result/geometry')
            check(not node.name.startswith('__') and not node.decorator_list and node.returns is None,
                  'Decorators and annotations are not supported')
            check(not node.args.defaults and not node.args.kw_defaults and not node.args.kwonlyargs
                  and node.args.vararg is None and node.args.kwarg is None and not node.args.posonlyargs,
                  'Only positional function parameters supported')
        if isinstance(node, ast.arg):
            check(node.annotation is None and not node.arg.startswith('__') and node.arg not in RESERVED_HELPERS, 'Invalid parameter')
    return tree


# Worker input and memory are sized to the recorded episode. A full-scene trace grows with
# its control steps (a 7.7k-step block-stack episode projects to ~131 MiB and parses into
# ~1.1 GiB of Python objects), so the defaults are set from those, not from short fixtures.
# DATAFARM_JUDGE_MAX_INPUT_MIB / DATAFARM_JUDGE_MEMORY_MIB override them per host.
MAX_INPUT_MIB = 256
MEMORY_MIB = 3072


def worker_limits():
    """Configured input/memory budgets; large capacities require explicit opt-in."""
    import os
    max_input = int(os.environ.get('DATAFARM_JUDGE_MAX_INPUT_MIB', MAX_INPUT_MIB))
    memory = int(os.environ.get('DATAFARM_JUDGE_MEMORY_MIB', MEMORY_MIB))
    check(16 <= max_input <= 4096, 'Invalid judge worker input limit')
    check(256 <= memory <= 32768 and memory >= 4 * max_input, 'Invalid judge worker memory limit')
    return max_input * 1024 * 1024, memory


def ingest_budget():
    """Finite host-authorized ingestion limits, independent of Judge CPU."""
    import os
    import math
    cpu = float(os.environ.get("DATAFARM_JUDGE_MAX_INGEST_CPU_S", "120"))
    wall = float(os.environ.get("DATAFARM_JUDGE_MAX_INGEST_WALL_S", "180"))
    check(math.isfinite(cpu) and 0 < cpu <= 3600, "Invalid ingest CPU budget")
    check(math.isfinite(wall) and 0 < wall <= 7200, "Invalid ingest wall budget")
    return cpu, wall


def validate_worker_resources(max_input, memory_mb, timeout_s):
    """One host/bootstrap policy, checked before spawning or reading input.

    Defaults remain 256 MiB/3072 MiB and a 10 s call timeout. Explicit memory
    overrides retain the legacy 8192 MiB ceiling unless the environment opts in
    to more memory. The environment retains its 4x sizing minimum; explicit
    callers retain the legacy 64 MiB minimum and 60 s timeout ceiling.
    """
    import math
    configured_input, configured_memory = worker_limits()
    check(type(max_input) is int and max_input == configured_input,
          'Worker bootstrap input limit mismatch')
    check(type(memory_mb) is int and 64 <= memory_mb <= max(8192, configured_memory),
          'Invalid worker memory limit')
    check(type(timeout_s) in (int, float) and math.isfinite(timeout_s)
          and 0 < timeout_s <= 60, 'Invalid worker timeout')


def _spool_payload(payload, stream, max_input):
    """Write complete canonical input privately; publish nothing on failure.

    Refuse cap+1 before spawning a worker. No measurement is sampled or removed.
    TemporaryFile owns cleanup, including encoding/validation failure paths.
    """
    size = 0
    cpu_start, wall_start = time.process_time(), time.monotonic()
    cpu_budget, wall_budget = ingest_budget()
    for chunk in canonical_chunks(payload):
        size += len(chunk)
        if size > max_input:
            return False
        check(time.process_time() - cpu_start <= cpu_budget, "INPUT_ENCODING_CPU_TIME_EXCEEDED")
        check(time.monotonic() - wall_start <= wall_budget, "INPUT_ENCODING_WALL_TIME_EXCEEDED")
        stream.write(chunk)
    stream.seek(0)
    return True


def run_source(source, episode, contract, scene, *, timeout_s=10, memory_mb=None, diagnose_execution=False, diagnose_resources=False,
               geometry_store=None, geometry_requests=None, geometry_limits=None,
               resource_diagnostics_sink=None):
    """返回 JudgeResult；执行错误和缺失数据返回 error，不能冒充普通任务失败。"""
    geometry_preparing = False
    try:
        check(type(diagnose_resources) is bool, "Explicit boolean resource diagnostic mode required")
        check(type(diagnose_execution) is bool, 'Explicit boolean diagnostic mode required')
        check(resource_diagnostics_sink is None or callable(resource_diagnostics_sink),
              "Explicit private diagnostic sink must be callable")
        audit_source(source)
        # Enforce the complete transport cap before logical geometry expansion.
        max_input, default_memory = worker_limits()
        memory_mb = default_memory if memory_mb is None else memory_mb
        validate_worker_resources(max_input, memory_mb, timeout_s)
        from datafarm.kernel.measurement_transport import current_limits
        transport = current_limits()
        transport_args = {} if transport is None else {"measurement_transport_limits": transport}
        geometry_evidence = None
        if geometry_requests is not None:
            check(geometry_store is not None, "Explicit host geometry store required")
            from .episode_input import geometry_receipt
            geometry_preparing = True
            # Account for the unchanged payload before allocating numeric lists.
            # Geometry preparation owns a separate finite ingest-sized phase.
            cpu_start, wall_start = time.process_time(), time.monotonic()
            cpu_budget, wall_budget = ingest_budget()
            def preparation_check():
                check(time.process_time() - cpu_start <= cpu_budget, "GEOMETRY_PREPARATION_CPU_TIME_EXCEEDED")
                check(time.monotonic() - wall_start <= wall_budget, "GEOMETRY_PREPARATION_WALL_TIME_EXCEEDED")
            from datafarm.kernel.measurement_geometry_codec import current_binary_geometry_limits
            base = dict(**transport_args, source=source, episode=episode, contract=contract, scene=scene,
                        timeout_s=timeout_s, memory_mb=memory_mb, max_input=max_input,
                        binary_geometry_limits=current_binary_geometry_limits())
            base_bytes = 0
            for chunk in canonical_chunks(base):
                preparation_check()
                base_bytes += len(chunk)
                check(base_bytes < max_input, "GEOMETRY_PREPARATION_INPUT_LIMIT_EXCEEDED")
            geometry_evidence = geometry_receipt(
                geometry_store, episode, geometry_requests, limits=geometry_limits,
                max_receipt_working_bytes=memory_mb * 1024**2,
                max_receipt_wire_bytes=max_input - base_bytes,
                phase_check=preparation_check)
            preparation_check()
            geometry_preparing = False
        elif geometry_store is not None or geometry_limits is not None:
            check(False, "Geometry store/budget requires explicit requests")
        from datafarm.kernel.measurement_geometry_codec import current_binary_geometry_limits
        payload = dict(**transport_args, source=source, episode=episode, contract=contract, scene=scene,
                       timeout_s=timeout_s, memory_mb=memory_mb, max_input=max_input)
        payload["binary_geometry_limits"] = current_binary_geometry_limits()
        if geometry_evidence is not None:
            payload["geometry_evidence"] = geometry_evidence
        transport_wall, transport_cpu = time.monotonic(), time.process_time()
        with tempfile.TemporaryFile(mode='w+b') as input_stream:
            fits = _spool_payload(payload, input_stream, max_input)
            encoding = {"input_encoding_wall_time": time.monotonic() - transport_wall,
                        "input_encoding_cpu_time": time.process_time() - transport_cpu}
            value = _run_spooled(source, episode, contract, scene, timeout_s, memory_mb,
                                 diagnose_execution, max_input, input_stream, fits, diagnose_resources, resource_diagnostics_sink)
            if diagnose_resources:
                metrics = value.setdefault("metrics", {})
                resources = metrics.setdefault("resource_diagnostics", {})
                resources.update(encoding)
                resources["host_total_wall_time"] = time.monotonic() - transport_wall
            return value
    except (OSError, JudgeError, ValueError, TypeError, KeyError, AttributeError) as exc:
        # Only validated Episode metadata can supply authoritative execution
        # classification. Spool create/write/seek/close failures are diagnostics,
        # never replacement task outcomes.
        try:
            if not geometry_preparing and not isinstance(exc, OSError) and not str(exc).startswith("INPUT_ENCODING_"):
                raise exc
            finite_tree(episode)
            validate_episode(episode, contract)
            status = episode['termination']['status']
            if episode.get('schema_version') == 'judge-episode/1' and status in ('error', 'timeout', 'failed', 'aborted'):
                value = (dict(error_result('aborted'), outcome='aborted') if status == 'aborted'
                         else error_result('EXECUTION_' + status.upper()))
                detail = episode['termination'].get('reason_code')
                if status != 'aborted' and isinstance(detail, str) and detail:
                    value['reason_code'] += ':' + detail[:120]
                value['metrics'] = {'execution_diagnostics': {
                    'schema_version': 'judge-execution-diagnostics/1',
                    'availability': 'unavailable',
                    'reason_code': type(exc).__name__ + ': ' + str(exc)[:500],
                    'task_acceptance': False}}
                return value
        except (JudgeError, ValueError, TypeError, KeyError, AttributeError):
            pass
        return error_result(type(exc).__name__ + ': ' + str(exc)[:500])
    except (JudgeError, ValueError, TypeError, KeyError, AttributeError, subprocess.TimeoutExpired) as exc:
        return error_result(type(exc).__name__ + ': ' + str(exc)[:500])


def _run_spooled(source, episode, contract, scene, timeout_s, memory_mb,
                 diagnose_execution, max_input, input_stream, fits, diagnose_resources=False, resource_diagnostics_sink=None):
    execution_error = None
    try:
        if not fits:
            # Preserve the already recorded execution classification when a
            # requested diagnostic cannot fit transport; never evaluate it.
            terminal = episode.get('termination', {})
            status = terminal.get('status')
            if episode.get('schema_version') == 'judge-episode/1' and status in ('error', 'timeout', 'failed', 'aborted'):
                execution_error = (dict(error_result('aborted'), outcome='aborted') if status == 'aborted'
                                   else error_result('EXECUTION_' + status.upper()))
                detail = terminal.get('reason_code')
                if status != 'aborted' and isinstance(detail, str) and detail:
                    execution_error['reason_code'] = 'EXECUTION_' + status.upper() + ':' + detail[:120]
            check(False, f'Episode exceeds {max_input // 2**20} MiB worker input limit')
        # Worker validates once during ingestion. Classification here only reads
        # the already projected terminal metadata; it never scores a task.
        reason = episode['termination']['status']
        if reason != 'completed':
            validate_episode(episode, contract)
        if reason == 'aborted':
            return dict(error_result('aborted'), outcome='aborted')
        if episode.get('schema_version') == 'judge-episode/1' and reason in ('error', 'timeout', 'failed'):
            # 保留记录器的具体原因，供 harness 区分 expert 责任与宿主/基础设施故障。
            detail = episode['termination'].get('reason_code')
            value = error_result('EXECUTION_' + reason.upper())
            if isinstance(detail, str) and detail:
                value['reason_code'] = 'EXECUTION_' + reason.upper() + ':' + detail[:120]
            if not diagnose_execution:
                return value
            execution_error = value
        validate_worker_resources(max_input, memory_mb, timeout_s)
        proc = subprocess.run([sys.executable, '-I', '-S', '-B', str(Path(__file__).with_name('worker.py')),
                               str(max_input), str(memory_mb), str(timeout_s)],
                              stdin=input_stream, capture_output=True, timeout=ingest_budget()[1] + timeout_s + 2)
        if proc.returncode != 0:
            signal_number = -proc.returncode if proc.returncode < 0 else None
            detail = {"processing_stage": "worker", "exit_signal": signal_number,
                      "termination_cause": "UNKNOWN", "peak_rss": None,
                      "judge_cpu_time": None, "ingest_cpu_time": None}
            value = execution_error or error_result('Judge worker exited: ' + str(proc.returncode))
            value["metrics"] = {"execution_diagnostics": {
                "availability": "unavailable", "task_acceptance": False,
                "reason_code": 'Judge worker exited: ' + str(proc.returncode),
                "resource_diagnostics": detail}}
            return value
        check(len(proc.stdout) <= 2*1024*1024, 'Judge result exceeds output limit')
        import json
        response = json.loads(proc.stdout)
        if resource_diagnostics_sink is not None:
            resource_diagnostics_sink(response.get("private_resource_diagnostics", {}))
        if response.get('ok') is not True:
            value = execution_error or error_result('Judge worker error: ' + str(response.get('error')))
            value['metrics'] = {'execution_diagnostics': {
                'availability': 'unavailable', 'task_acceptance': False,
                'reason_code': 'Judge worker error: ' + str(response.get('error')),
                **({'resource_diagnostics': response.get('resource_diagnostics', {})} if diagnose_resources or execution_error is not None else {})}}
            if not diagnose_resources and execution_error is None:
                value['metrics'] = {}
            return value
        value = validate_result(response['result'], contract)
        if execution_error is not None:
            # Diagnostics may observe a failed execution, but never replace the
            # authoritative execution classification or turn it into admission.
            execution_error['metrics'] = {'execution_diagnostics': {
                'schema_version': 'judge-execution-diagnostics/1',
                'resource_diagnostics': response.get('resource_diagnostics', {}),
                'metrics': value['metrics'],
                'predicate_results': value['predicate_results'],
                'reason_code': value['reason_code'],
                'task_acceptance': False,
            }}
            return execution_error
        if diagnose_resources and response.get("resource_diagnostics"):
            value["metrics"] = {**value["metrics"], "resource_diagnostics": response["resource_diagnostics"]}
        return value
    except (JudgeError, ValueError, TypeError, KeyError, AttributeError, OSError, subprocess.TimeoutExpired) as exc:
        diagnostic_error = type(exc).__name__ + ': ' + str(exc)[:500]
        if execution_error is not None:
            execution_error['metrics'] = {'execution_diagnostics': {
                'schema_version': 'judge-execution-diagnostics/1',
                'availability': 'unavailable', 'reason_code': diagnostic_error,
                'task_acceptance': False,
            }}
            return execution_error
        return error_result(diagnostic_error)
