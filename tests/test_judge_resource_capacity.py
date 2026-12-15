"""Finite opt-in budgets, unchanged data and trusted ingestion regressions."""
import io
import json

import pytest

from datafarm.judge import execution, protocol, worker

MIB = 2**20
SOURCE = "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'measured')"


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch):
    for name in ('MAX_INPUT_MIB', 'MEMORY_MIB', 'MAX_TIMEOUT_S'):
        monkeypatch.delenv('DATAFARM_JUDGE_' + name, raising=False)


def opt_in(monkeypatch):
    monkeypatch.setenv('DATAFARM_JUDGE_MAX_INPUT_MIB', '4096')
    monkeypatch.setenv('DATAFARM_JUDGE_MEMORY_MIB', '32768')


def test_defaults_and_actual_envelope(monkeypatch):
    assert execution.worker_limits() == (256 * MIB, 3072)
    execution.validate_worker_resources(256 * MIB, 3072, 10)
    with pytest.raises(protocol.JudgeError):
        execution.validate_worker_resources(256 * MIB, 32768, 10)
    with pytest.raises(protocol.JudgeError):
        execution.validate_worker_resources(256 * MIB, 3072, 61)
    opt_in(monkeypatch)
    capacity, memory = execution.worker_limits()
    assert capacity > 2234608763
    assert memory == 32768
    execution.validate_worker_resources(capacity, 32768, 60)
    execution.validate_worker_resources(capacity, 16384, 10)
    execution.validate_worker_resources(capacity, 64, 10)
    monkeypatch.setenv('DATAFARM_JUDGE_MEMORY_MIB', '16383')
    with pytest.raises(protocol.JudgeError):
        execution.worker_limits()


@pytest.mark.parametrize('name,value', [
    ('MAX_INPUT_MIB', '4097'), ('MAX_INPUT_MIB', '15'),
    ('MEMORY_MIB', '32769'), ('MEMORY_MIB', '255'),
    ('MAX_INPUT_MIB', 'True'), ('MEMORY_MIB', 'nan'),
    ('MAX_INPUT_MIB', '16.5'), ('MEMORY_MIB', 'inf')])
def test_invalid_environment_before_spool_or_spawn(monkeypatch, name, value):
    monkeypatch.setenv('DATAFARM_JUDGE_' + name, value)
    monkeypatch.setattr(execution.tempfile, 'TemporaryFile', lambda **kw: pytest.fail('spooled'))
    monkeypatch.setattr(execution.subprocess, 'run', lambda *a, **kw: pytest.fail('spawned'))
    verdict = execution.run_source(SOURCE, {}, {}, {})
    assert verdict['outcome'] == 'error'


@pytest.mark.parametrize('memory,timeout', [
    (True, 10), (3072.0, 10), (3072, True), (3072, float('nan')),
    (3072, float('inf')), (3072, 0), (32769, 10), (3072, 901)])
def test_invalid_explicit_resources(memory, timeout):
    with pytest.raises(protocol.JudgeError):
        execution.validate_worker_resources(256 * MIB, memory, timeout)


def invoke_worker(monkeypatch, raw, args):
    order = []
    class Input:
        def read(self, size):
            order.append(('read', size))
            value = getattr(self, 'remaining', raw)
            self.remaining = b''
            return value
    output = io.StringIO()
    monkeypatch.setattr(worker.sys, 'stdin', type('Stdin', (), {'buffer': Input()})())
    monkeypatch.setattr(worker.sys, 'stdout', output)
    monkeypatch.setattr(worker, 'resource_limits', lambda *a, **kw: order.append(('limits', a)))
    def execute(payload, *, limits_installed=False):
        assert limits_installed
        order.append(('execute', payload))
        return {'observed': payload.get('episode')}
    monkeypatch.setattr(worker, '_validate_and_prepare', lambda value: None)
    monkeypatch.setattr(worker, '_isolated_judge', lambda value: (execute(value, limits_installed=True), {}))
    worker.main(args)
    return json.loads(output.getvalue()), order


def test_opt_in_bootstrap_precedes_full_read(monkeypatch):
    opt_in(monkeypatch)
    payload = dict(max_input=4096 * MIB, memory_mb=32768, timeout_s=60,
                   episode={'episode_measurements': {'tail': [0, 1, 2]}})
    response, order = invoke_worker(monkeypatch, json.dumps(payload).encode(),
                                   [str(4096 * MIB), '32768', '60'])
    assert response['ok']
    assert [row[0] for row in order] == ['limits', 'read', 'read', 'execute']
    assert order[1][1] == MIB
    assert order[3][1] == payload


@pytest.mark.parametrize('args', [[str(256 * MIB), '32768', '10'],
                                  [str(256 * MIB), '3072', '61'],
                                  [str(4096 * MIB), '3072', '10']])
def test_unapproved_bootstrap_before_read(monkeypatch, args):
    response, order = invoke_worker(monkeypatch, b'{}', args)
    assert not response['ok'] and order == []


@pytest.mark.parametrize('field,value', [('max_input', 1), ('memory_mb', 16384),
                                        ('timeout_s', 10), ('timeout_s', True)])
def test_opt_in_payload_cannot_change_bootstrap(monkeypatch, field, value):
    opt_in(monkeypatch)
    payload = dict(max_input=4096 * MIB, memory_mb=32768, timeout_s=60)
    payload[field] = value
    response, order = invoke_worker(monkeypatch, json.dumps(payload).encode(),
                                   [str(4096 * MIB), '32768', '60'])
    assert not response['ok'] and 'mismatch' in response['error']
    assert [row[0] for row in order] == ['limits', 'read', 'read']


def test_complete_measurements_exact_cap_and_cap_plus_one():
    payload = {'episode': {'episode_measurements': {'geometry': [[1, 2, 3]],
                                                  'tail': [{'step': 240}]}},
               'source': SOURCE, 'scene': {}, 'contract': {}}
    expected = protocol.canonical(payload)
    stream = io.BytesIO()
    assert execution._spool_payload(payload, stream, len(expected))
    assert stream.read() == expected
    assert not execution._spool_payload(payload, io.BytesIO(), len(expected) - 1)


@pytest.mark.parametrize('status', ['timeout', 'failed', 'error', 'aborted'])
def test_oversize_refusal_before_spawn_preserves_failure(monkeypatch, status):
    from test_b_judge_episode import data, contract, seal_fixture
    from datafarm.judge.episode_input import project_episode
    raw = data()
    raw['termination'].update(status=status, reason_code='LOCAL_IK_NONCONVERGENCE')
    seal_fixture(raw)
    episode = project_episode(raw)
    monkeypatch.setattr(execution, '_spool_payload', lambda *a: False)
    monkeypatch.setattr(execution.subprocess, 'run', lambda *a, **kw: pytest.fail('spawned'))
    verdict = execution.run_source(SOURCE, episode, contract(raw), {}, diagnose_execution=True)
    expected = 'aborted' if status == 'aborted' else 'EXECUTION_' + status.upper() + ':LOCAL_IK_NONCONVERGENCE'
    assert verdict['reason_code'] == expected
    assert verdict['success'] is None
    assert verdict['metrics']['execution_diagnostics']['availability'] == 'unavailable'


def test_host_passes_requested_budget_without_changing_default_timeout(monkeypatch):
    from test_b_judge_episode import data, contract
    from datafarm.judge.episode_input import project_episode
    opt_in(monkeypatch)
    seen = []
    def launch(argv, **kwargs):
        payload = json.load(kwargs['stdin'])
        seen.append(payload)
        assert argv[-3:] == [str(4096 * MIB), '32768', '10']
        assert kwargs['timeout'] == execution.ingest_budget()[1] + 12
        return type('Process', (), {'returncode': 0, 'stdout': b'{"ok": false, "error": "test refusal"}'})()
    monkeypatch.setattr(execution.subprocess, 'run', launch)
    raw = data()
    verdict = execution.run_source(SOURCE, project_episode(raw), contract(raw), {})
    assert seen[0]['episode'] == project_episode(raw)
    assert seen[0]['timeout_s'] == 10
    assert verdict['outcome'] == 'error'


def test_worker_cap_plus_one_refused_before_execution(monkeypatch):
    monkeypatch.setattr(execution, 'worker_limits', lambda: (64, 256))
    response, order = invoke_worker(monkeypatch, b'x' * 65, ['64', '256', '10'])
    assert not response['ok'] and 'exceeds limit' in response['error']
    assert [row[0] for row in order] == ['limits', 'read']


def test_limit_install_failure_before_read(monkeypatch):
    output = io.StringIO()
    class Input:
        def read(self, size):
            pytest.fail('read without installed limits')
    def refuse(*args, **kwargs):
        raise RuntimeError('limit installation failed')
    monkeypatch.setattr(worker.sys, 'stdin', type('Stdin', (), {'buffer': Input()})())
    monkeypatch.setattr(worker.sys, 'stdout', output)
    monkeypatch.setattr(worker, 'resource_limits', refuse)
    worker.main([str(256 * MIB), '3072', '10'])
    assert 'limit installation failed' in json.loads(output.getvalue())['error']


def test_opt_in_actual_worker_and_unchanged_output_cap(monkeypatch):
    from test_b_judge_episode import data, contract
    from datafarm.judge.episode_input import project_episode
    opt_in(monkeypatch)
    raw = data()
    verdict = execution.run_source(SOURCE, project_episode(raw), contract(raw), {}, timeout_s=60)
    assert verdict['outcome'] == 'success', verdict
    monkeypatch.setattr(execution.subprocess, 'run', lambda *a, **kw:
                        type('Process', (), {'returncode': 0, 'stdout': b'x' * (2 * MIB + 1)})())
    verdict = execution.run_source(SOURCE, project_episode(raw), contract(raw), {})
    assert verdict['outcome'] == 'error'
    assert 'output limit' in verdict['reason_code']


def test_complete_measurements_reach_current_worker_metadata(tmp_path, monkeypatch):
    from copy import deepcopy
    from test_binary_measurement_callers import fixture
    from datafarm.kernel import measurement_geometry_codec as codec
    from datafarm.kernel.episode_measurements import bind_measurements
    from datafarm.judge.episode_input import project_episode
    store, ep, capture = fixture(tmp_path)
    ep['episode_measurements'] = bind_measurements(ep, capture, store=store)
    projected = project_episode(ep)
    expected = deepcopy(projected['episode_measurements'])
    # Actual file hashes were verified at binding; Worker must consume those
    # current descriptors/clocks, not old expanded JSON geometry.
    assert expected['geometry_catalog']['entries']
    assert all(entry['arrays']['vertices_local']['ref']['sha256'] for entry in
               expected['geometry_catalog']['entries'].values())
    seen = []
    original = codec.validate_binary_transform_metadata
    def metadata(catalog, transforms, **kwargs):
        assert catalog == expected['geometry_catalog']
        assert transforms == expected['geometry_transforms']
        seen.append(kwargs)
        return original(catalog, transforms, **kwargs)
    monkeypatch.setattr(codec, 'validate_binary_transform_metadata', metadata)
    monkeypatch.setattr(codec, 'consume_geometry', lambda *a, **kw: pytest.fail('old geometry consumption'))
    monkeypatch.setattr(worker, 'resource_limits', lambda *a: None)
    payload = dict(episode=deepcopy(projected), source=SOURCE, contract={}, scene={},
                   memory_mb=512, timeout_s=10)
    assert worker.execute(payload)['success'] is True
    assert seen and seen[0]['action_count'] == len(projected['actions'])
    assert projected['episode_measurements'] == expected


@pytest.mark.parametrize('memory', [64, 128, 256])
def test_legacy_explicit_memory_reaches_bounded_worker(monkeypatch, memory):
    from test_b_judge_episode import data, contract
    from datafarm.judge.episode_input import project_episode
    raw = data()
    seen = []
    def launch(argv, **kwargs):
        payload = json.load(kwargs['stdin'])
        assert payload['memory_mb'] == memory
        assert argv[-2] == str(memory)
        seen.append(payload)
        return type('Process', (), {'returncode': 1, 'stdout': b''})()
    monkeypatch.setattr(execution.subprocess, 'run', launch)
    verdict = execution.run_source(SOURCE, project_episode(raw), contract(raw), {}, memory_mb=memory)
    assert len(seen) == 1 and verdict['outcome'] == 'error'
    payload = dict(max_input=256 * MIB, memory_mb=memory, timeout_s=10)
    response, order = invoke_worker(monkeypatch, json.dumps(payload).encode(),
                                   [str(256 * MIB), str(memory), '10'])
    assert response['ok']
    assert order[0][0] == 'limits'
    assert order[0][1][0] == memory
    assert order[0][1][1] > 10.0


def test_timeout_ceiling_environment_does_not_change_legacy_limit(monkeypatch):
    monkeypatch.setenv('DATAFARM_JUDGE_MAX_TIMEOUT_S', '900')
    with pytest.raises(protocol.JudgeError):
        execution.validate_worker_resources(256 * MIB, 3072, 61)
