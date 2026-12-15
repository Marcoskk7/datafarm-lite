"""只执行无 I/O 的 Python 子集，并对每次判定设置进程资源边界。"""
import ast
from pathlib import Path
import subprocess
import sys
import tempfile

from .protocol import JudgeError, canonical_chunks, check, error_result, finite_tree, result, validate_episode, validate_result

SAFE_BUILTINS = ('abs', 'all', 'any', 'bool', 'dict', 'enumerate', 'float', 'int', 'isinstance',
                 'len', 'list', 'max', 'min', 'range', 'reversed', 'round', 'sorted', 'str', 'sum', 'tuple', 'zip',
                 'ValueError', 'KeyError', 'IndexError', 'TypeError', 'ZeroDivisionError')
METHODS = {'get', 'items', 'keys', 'values', 'append', 'extend', 'copy', 'count', 'index'}
MATH = {'sqrt', 'sin', 'cos', 'tan', 'asin', 'acos', 'atan', 'atan2', 'fabs', 'floor', 'ceil',
        'isfinite', 'hypot', 'degrees', 'radians', 'pi', 'inf', 'isclose',
        'fsum', 'ulp', 'nextafter', 'frexp', 'ldexp', 'prod', 'dist', 'copysign',
        'isnan', 'isinf', 'log', 'log2', 'log10', 'log1p', 'exp', 'expm1', 'trunc', 'modf', 'e', 'tau'}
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
            check(not (isinstance(node.ctx, ast.Store) and node.id == 'result'), 'Do not assign the host result helper')
            check(not node.id.startswith('__') and node.id not in {'open', 'eval', 'exec', 'compile', 'getattr', 'setattr',
                  'globals', 'locals', 'vars', 'input', 'breakpoint', 'help', 'type', 'object', 'memoryview'}, 'Forbidden name')
        if isinstance(node, ast.Import):
            check(all(a.name == 'math' and a.asname in (None, 'math') for a in node.names), 'Only import math allowed')
        if isinstance(node, ast.Attribute):
            check(node.attr in METHODS or (isinstance(node.value, ast.Name) and node.value.id == 'math' and node.attr in MATH),
                  'Forbidden attribute: ' + node.attr)
        if isinstance(node, ast.Call):
            check(isinstance(node.func, ast.Attribute) or
                  (isinstance(node.func, ast.Name) and node.func.id in {*SAFE_BUILTINS, *functions, 'result'}),
                  'Forbidden call target')
        if isinstance(node, ast.FunctionDef):
            check(node.name != 'result', 'Use the host-provided result helper; do not redefine result')
            check(not node.name.startswith('__') and not node.decorator_list and node.returns is None,
                  'Decorators and annotations are not supported')
            check(not node.args.defaults and not node.args.kw_defaults and not node.args.kwonlyargs
                  and node.args.vararg is None and node.args.kwarg is None and not node.args.posonlyargs,
                  'Only positional function parameters supported')
        if isinstance(node, ast.arg):
            check(node.annotation is None and not node.arg.startswith('__') and node.arg != 'result', 'Invalid parameter')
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
    for chunk in canonical_chunks(payload):
        size += len(chunk)
        if size > max_input:
            return False
        stream.write(chunk)
    stream.seek(0)
    return True


def run_source(source, episode, contract, scene, *, timeout_s=10, memory_mb=None, diagnose_execution=False):
    """返回 JudgeResult；执行错误和缺失数据返回 error，不能冒充普通任务失败。"""
    try:
        check(type(diagnose_execution) is bool, 'Explicit boolean diagnostic mode required')
        audit_source(source)
        # Enforce the complete transport cap before logical geometry expansion.
        max_input, default_memory = worker_limits()
        memory_mb = default_memory if memory_mb is None else memory_mb
        validate_worker_resources(max_input, memory_mb, timeout_s)
        from datafarm.kernel.measurement_transport import current_limits
        transport = current_limits()
        transport_args = {} if transport is None else {"measurement_transport_limits": transport}
        payload = dict(**transport_args, source=source, episode=episode, contract=contract, scene=scene,
                       timeout_s=timeout_s, memory_mb=memory_mb, max_input=max_input)
        with tempfile.TemporaryFile(mode='w+b') as input_stream:
            fits = _spool_payload(payload, input_stream, max_input)
            return _run_spooled(source, episode, contract, scene, timeout_s, memory_mb,
                                diagnose_execution, max_input, input_stream, fits)
    except OSError as exc:
        # Only validated Episode metadata can supply authoritative execution
        # classification. Spool create/write/seek/close failures are diagnostics,
        # never replacement task outcomes.
        try:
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
                 diagnose_execution, max_input, input_stream, fits):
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
        finite_tree(episode)
        validate_episode(episode, contract)
        reason = episode['termination']['status']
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
                              stdin=input_stream, capture_output=True, timeout=timeout_s+1)
        check(proc.returncode == 0, 'Judge worker exited: ' + str(proc.returncode))
        check(len(proc.stdout) <= 2*1024*1024, 'Judge result exceeds output limit')
        import json
        response = json.loads(proc.stdout)
        check(response.get('ok') is True, 'Judge worker error: ' + str(response.get('error')))
        value = validate_result(response['result'], contract)
        if execution_error is not None:
            # Diagnostics may observe a failed execution, but never replace the
            # authoritative execution classification or turn it into admission.
            execution_error['metrics'] = {'execution_diagnostics': {
                'schema_version': 'judge-execution-diagnostics/1',
                'metrics': value['metrics'],
                'predicate_results': value['predicate_results'],
                'reason_code': value['reason_code'],
                'task_acceptance': False,
            }}
            return execution_error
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
