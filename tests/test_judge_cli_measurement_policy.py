"""CPU-only CLI scope wiring; no provider, simulator or Judge execution."""
import json
from types import SimpleNamespace

import pytest

from datafarm.entry import judge_cli as cli
from datafarm.kernel.measurement_geometry_codec import validate_transport_limits
from datafarm.kernel.measurement_transport import current_limits, transport_scope


@pytest.fixture
def invocation(tmp_path, monkeypatch):
    import datafarm.judge.contract_binding as glue
    import datafarm.kernel.store as stores

    seen = []
    limits = validate_transport_limits()
    limits['max_nodes'] = 123456
    policy = tmp_path / 'policy.json'
    policy.write_text(json.dumps({'schema': 'measurement-transport-limits/1', 'limits': limits}))
    inputs = tmp_path / 'input.json'
    inputs.write_text('{}')
    output = tmp_path / 'output.json'
    ref = SimpleNamespace(to_dict=lambda: {'reference': 'preserved'})

    def record(name, value):
        def call(*args, **kwargs):
            seen.append((name, current_limits()))
            return value
        return call

    monkeypatch.setattr(stores, 'ArtifactStore', record('store', object()))
    monkeypatch.setattr(glue, 'bind_contract', record('bind', ref))
    monkeypatch.setattr(glue, 'evaluate_episode', record('recorded', ({'result': {'outcome': 'failure'}}, ref)))
    monkeypatch.setattr(cli, 'build_input', record('inputs', {}))
    monkeypatch.setattr(cli, 'build_provider', record('provider', object()))
    monkeypatch.setattr(cli, 'JudgeCompiler', record('compiler', SimpleNamespace(build=record('build', {'status': 'frozen'}))))
    monkeypatch.setattr(cli, 'evaluate_bundle', record('evaluate', {'outcome': 'failure'}))
    monkeypatch.setattr(cli, 'verify_bundle', record('verify', {'task_id': 'task', 'freeze_id': 'freeze', 'public_task': {}}))
    monkeypatch.setattr(cli, 'attach_adapter', record('attach', {}))
    monkeypatch.setattr(cli, 'write_json', record('write', None))

    def args(command):
        common = ['--bundle', str(tmp_path / 'bundle'), '--freeze-sha256', 'f' * 64]
        if command == 'build':
            return [command, *[v for key in ('task', 'scene', 'observations', 'cases', 'provider-config')
                              for v in ('--' + key, str(inputs))], '--work', str(tmp_path / 'work')]
        if command in ('bind-episode-contract', 'evaluate-recorded'):
            keys = ('task-ref', 'scene-ref') if command == 'bind-episode-contract' else ('episode-ref', 'contract-ref')
            return [command, *common, '--store', str(tmp_path / 'store'), '--output', str(output),
                    *[v for key in keys for v in ('--' + key, str(inputs))]]
        if command == 'evaluate':
            return [command, *common, '--episode', str(inputs), '--output', str(output)]
        if command == 'attach':
            return [command, *common, '--adapter', str(inputs), '--episode-relative', 'episode.json',
                    '--output', str(output), '--public-task-output', str(tmp_path / 'public.json')]
        return [command, *common]

    return SimpleNamespace(args=args, policy=policy, limits=limits, seen=seen, output=output)


COMMANDS = ('build', 'bind-episode-contract', 'evaluate-recorded', 'evaluate', 'verify', 'attach')


@pytest.mark.parametrize('command', COMMANDS)
@pytest.mark.parametrize('explicit', [False, True])
def test_scope_covers_dispatch_and_restores_parent(invocation, command, explicit):
    parent = validate_transport_limits()
    parent['max_nodes'] = 654321
    args = invocation.args(command)
    if explicit:
        args += ['--measurement-transport-policy', str(invocation.policy)]
    with transport_scope(parent):
        assert cli.main(args) == 0
        assert current_limits() == parent
    assert current_limits() is None
    expected = invocation.limits if explicit else None
    assert invocation.seen
    assert all(scope == expected for _, scope in invocation.seen)
    required = {'build': 'build', 'bind-episode-contract': 'bind', 'evaluate-recorded': 'recorded',
                'evaluate': 'evaluate', 'verify': 'verify', 'attach': 'attach'}[command]
    assert required in [name for name, _ in invocation.seen]


@pytest.mark.parametrize('command', COMMANDS)
@pytest.mark.parametrize('invalid', ['missing', 'malformed', 'schema', 'limits'])
def test_invalid_policy_fails_before_dispatch(invocation, command, invalid):
    if invalid == 'missing':
        invocation.policy.unlink()
    elif invalid == 'malformed':
        invocation.policy.write_text('{')
    elif invalid == 'schema':
        invocation.policy.write_text(json.dumps({'schema': 'wrong', 'limits': invocation.limits}))
    else:
        invocation.policy.write_text(json.dumps({'schema': 'measurement-transport-limits/1',
                                                 'limits': {**invocation.limits, 'max_nodes': True}}))
    parent = validate_transport_limits()
    with transport_scope(parent):
        with pytest.raises(SystemExit) as exc:
            cli.main(invocation.args(command) + ['--measurement-transport-policy', str(invocation.policy)])
        assert exc.value.code == 2
        assert current_limits() == parent
    assert not invocation.seen
    assert not invocation.output.exists()
    assert current_limits() is None


@pytest.mark.parametrize('command', COMMANDS)
def test_dispatch_failure_restores_scope(invocation, monkeypatch, command):
    def fail(*args, **kwargs):
        assert current_limits() == invocation.limits
        raise ValueError('controlled downstream failure')
    monkeypatch.setattr(cli, 'verify_bundle' if command == 'verify' else 'read_json', fail)
    parent = validate_transport_limits()
    with transport_scope(parent):
        with pytest.raises(SystemExit) as exc:
            cli.main(invocation.args(command) + ['--measurement-transport-policy', str(invocation.policy)])
        assert exc.value.code == 2
        assert current_limits() == parent
    assert current_limits() is None


@pytest.mark.parametrize('bound', ['missing', 'matching', 'mismatched'])
def test_cli_real_codec_policy_and_no_scope_leak(tmp_path, monkeypatch, bound):
    """Real CLI I/O, binding checks and codec; only Judge dispatch is replaced.

    This establishes resource-policy enforcement, not a real Judge verdict.
    """
    from datafarm.kernel import measurement_geometry_codec as codec
    from datafarm.kernel.measurement_transport import KEY, require_binding

    limits = codec.validate_transport_limits()
    limits['max_nodes'] = 1000
    # A deliberately tiny default guard, not reduced observations or altered data.
    monkeypatch.setattr(codec, 'MAX_NODES', 2)
    policy = tmp_path / 'policy.json'
    policy.write_text(json.dumps({'schema': 'measurement-transport-limits/1', 'limits': limits}))
    value = {'source_geometry': {'points_local_m': [[1, 2, 3], [4, 5, 6]]}}
    if bound != 'missing':
        value[KEY] = codec.transport_limits_digest(limits) if bound == 'matching' else '0' * 64
    source = tmp_path / 'episode.json'
    source.write_text(json.dumps(value))
    original = source.read_bytes()
    calls = []

    def evaluate(bundle, episode, anchor, **kwargs):
        calls.append(current_limits())
        # Use existing real consumers: metadata cannot authorize a policy.
        require_binding(episode)
        codec.validate_geometry_encoding(episode, limits=current_limits())
        return {'codec_validated': True}

    monkeypatch.setattr(cli, 'evaluate_bundle', evaluate)

    def run(name, explicit):
        output = tmp_path / (name + '.json')
        args = ['evaluate', '--bundle', str(tmp_path / 'unused'), '--freeze-sha256', 'a' * 64,
                '--episode', str(source), '--output', str(output)]
        if explicit:
            args += ['--measurement-transport-policy', str(policy)]
        return args, output

    args, output = run('default-before', False)
    with pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 2 and not output.exists()
    assert current_limits() is None

    args, output = run('explicit', True)
    if bound == 'matching':
        assert cli.main(args) == 0
        assert json.loads(output.read_bytes()) == {'codec_validated': True}
    else:
        # A missing or mismatched binding is rejected even with a larger resource cap.
        with pytest.raises(SystemExit) as exc:
            cli.main(args)
        assert exc.value.code == 2 and not output.exists()
    assert current_limits() is None

    args, output = run('default-after', False)
    with pytest.raises(SystemExit) as exc:
        cli.main(args)
    assert exc.value.code == 2 and not output.exists()
    assert current_limits() is None
    assert calls == [None, limits, None]
    assert source.read_bytes() == original


def test_cli_real_codec_same_unbound_input_default_rejects_policy_passes(tmp_path, monkeypatch, capsys):
    """Isolate actual codec cap widening from the separate source-binding guard."""
    from datafarm.kernel import measurement_geometry_codec as codec

    limits = codec.validate_transport_limits()
    limits['max_nodes'] = 1000
    monkeypatch.setattr(codec, 'MAX_NODES', 2)
    source = tmp_path / 'episode.json'
    source.write_text(json.dumps({'source_geometry': {'points_local_m': [[1, 2, 3], [4, 5, 6]]}}))
    original = source.read_bytes()
    policy = tmp_path / 'policy.json'
    policy.write_text(json.dumps({'schema': 'measurement-transport-limits/1', 'limits': limits}))

    def evaluate(bundle, episode, anchor, **kwargs):
        codec.validate_geometry_encoding(episode, limits=current_limits())
        return {'codec_validated': True}

    monkeypatch.setattr(cli, 'evaluate_bundle', evaluate)
    for name, explicit in [('before', False), ('explicit', True), ('after', False)]:
        output = tmp_path / (name + '.json')
        args = ['evaluate', '--bundle', str(tmp_path / 'unused'), '--freeze-sha256', 'a' * 64,
                '--episode', str(source), '--output', str(output)]
        if explicit:
            args += ['--measurement-transport-policy', str(policy)]
            assert cli.main(args) == 0
            assert json.loads(output.read_bytes()) == {'codec_validated': True}
        else:
            with pytest.raises(SystemExit) as exc:
                cli.main(args)
            assert exc.value.code == 2 and not output.exists()
            assert 'node cap' in capsys.readouterr().err
        assert current_limits() is None
        assert source.read_bytes() == original


@pytest.mark.parametrize('command', COMMANDS)
def test_binary_policy_scope_covers_dispatch(invocation, command, monkeypatch, tmp_path):
    from datafarm.kernel.measurement_geometry_codec import (
        current_binary_geometry_limits, binary_geometry_scope, BINARY_GEOMETRY_POLICY_SCHEMA)
    selected=current_binary_geometry_limits(); selected['max_nodes']=765432
    policy=tmp_path/'binary.json'
    policy.write_text(json.dumps({'schema':BINARY_GEOMETRY_POLICY_SCHEMA,'limits':selected}))
    observed=[]
    original=cli.write_json
    original_input=cli.build_input
    original_verify=cli.verify_bundle
    def record_call(fn):
        def invoke(*args, **kw):
            observed.append(current_binary_geometry_limits())
            return fn(*args, **kw)
        return invoke
    monkeypatch.setattr(cli, "build_input", record_call(original_input))
    monkeypatch.setattr(cli, "verify_bundle", record_call(original_verify))
    def write(*args, **kw):
        observed.append(current_binary_geometry_limits()); return original(*args,**kw)
    monkeypatch.setattr(cli,'write_json',write)
    parent=current_binary_geometry_limits();parent['max_nodes']=234567
    with binary_geometry_scope(parent):
        assert cli.main(invocation.args(command)+['--binary-geometry-policy',str(policy)])==0
        assert current_binary_geometry_limits()==parent
    assert observed and all(v==selected for v in observed)


@pytest.mark.parametrize('command', COMMANDS)
def test_invalid_binary_policy_refuses_before_dispatch(invocation,command,tmp_path):
    policy=tmp_path/'invalid-binary.json';policy.write_text('{"schema":"wrong","limits":{}}')
    with pytest.raises(SystemExit) as error:
        cli.main(invocation.args(command)+['--binary-geometry-policy',str(policy)])
    assert error.value.code==2
    assert not invocation.seen
