"""Pinned trusted-host routing; fixtures are not production/physics admission."""
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

from datafarm.entry import scene_job
from datafarm.expert.adapter import validate_trusted_scene_rollout, validate_proot_rollout
from datafarm.expert.rollout import (AttemptSpec, LocalRolloutBackend, build_job_script,
                                    prepare_run_dir)
from datafarm.expert.util import ConfigError
from datafarm.kernel.io import sha256_file


def raw_scene(tmp_path):
    return {
        'isolation': {'rollout': {'mode': 'bwrap'}},
        'verifier': {'judge_bundle': {'directory': str(tmp_path / 'judge'), 'sha256': 'f' * 64}},
        'rollout': {
            'backend': 'local',
            'trusted_scene': {'entry': 'datafarm.entry.scene_job',
                'configuration_sha256': 'a' * 64, 'factory_sha256': 'b' * 64,
                'expert_isolation': 'bwrap'},
            'sim': {'argv': [sys.executable, '-m', 'datafarm.entry.scene_job',
                '--factory', str(tmp_path / 'factory.py'), '--factory-sha256', 'b' * 64,
                '--config', str(tmp_path / 'config.json'), '--expert',
                '{run_dir}/expert_snapshot.py:{expert_class}', '--seed', '{seed}',
                '--attempt-id', '{attempt_id}', '--output', '{run_dir}/native-parent/native',
                '--config-sha256', 'a' * 64, '--expert-isolation', 'bwrap'],
                'cwd': '{run_dir}', 'log': 'sim.log',
                'requires_output': 'native-parent/native/episode-ref.json',
                'writable_run_subdirs': ['native-parent'], 'timeout_s': 20},
            'judge': [], 'verdict': {'schema': 'judge-result/1', 'file': 'verdict.json',
                                   'success': 'success'},
        },
    }


class Adapter:
    """Only job-script accessors; no fixture Judge is promoted to a real freeze."""
    def __init__(self, raw):
        self.raw, self.rollout = raw, raw['rollout']

    def isolation(self, which):
        return self.raw['isolation'][which]

    def shell_paths(self, values):
        return values

    def x(self, value, **values):
        values.pop('keep_env', None)
        return ([v.format(**values) for v in value] if isinstance(value, list)
                else value.format(**values))


@pytest.mark.parametrize('mutation', [
    'entry', 'interpreter', 'factory_pin', 'config_pin', 'duplicate', 'extra',
    'expert_path', 'seed', 'attempt', 'output', 'cwd', 'log', 'post_move',
    'fallback', 'none', 'unshare', 'proot', 'weak', 'share_net', 'judge',
    'trusted_extra', 'marker', 'shell_path', 'timeout', 'backend',
])
def test_reject_unpinned_or_downgraded_scene(tmp_path, mutation):
    raw = raw_scene(tmp_path)
    sim, trusted, iso = raw['rollout']['sim'], raw['rollout']['trusted_scene'], raw['isolation']['rollout']
    if mutation == 'entry': sim['argv'][2] = 'untrusted.module'
    elif mutation == 'interpreter': sim['argv'][0] = '/bin/bash'
    elif mutation == 'factory_pin': sim['argv'][6] = 'c' * 64
    elif mutation == 'config_pin': sim['argv'][sim['argv'].index('--config-sha256') + 1] = 'c' * 64
    elif mutation == 'duplicate': sim['argv'][7] = '--factory'
    elif mutation == 'extra': sim['argv'] += ['--arbitrary', 'command']
    elif mutation in ('expert_path', 'seed', 'attempt', 'output'):
        key = {'expert_path': '--expert', 'seed': '--seed', 'attempt': '--attempt-id', 'output': '--output'}[mutation]
        sim['argv'][sim['argv'].index(key) + 1] = '/unbound/value'
    elif mutation == 'cwd': sim['cwd'] = '/'
    elif mutation == 'log': sim['log'] = '../host.log'
    elif mutation == 'post_move': sim['post_sim_move'] = {'from': 'a', 'to': 'b'}
    elif mutation == 'fallback': iso['fallback'] = 'none'
    elif mutation in ('none', 'unshare', 'proot'): iso['mode'] = mutation
    elif mutation == 'weak': iso['acknowledge_weak_isolation'] = True
    elif mutation == 'share_net': iso['share_net'] = True
    elif mutation == 'judge': raw['verifier'] = {}
    elif mutation == 'trusted_extra': trusted['arbitrary'] = True
    elif mutation == 'marker': trusted['expert_isolation'] = 'proot'
    elif mutation == 'shell_path': sim['argv'][4] = '${FACTORY}'
    elif mutation == 'timeout': sim['timeout_s'] = True
    elif mutation == 'backend': raw['rollout']['backend'] = 'fake'
    with pytest.raises(ConfigError):
        validate_trusted_scene_rollout(raw)


def test_bwrap_declaration_cannot_be_relabelled_proot(tmp_path):
    raw = raw_scene(tmp_path)
    raw['isolation']['rollout'] = {'mode': 'proot', 'acknowledge_weak_isolation': True}
    with pytest.raises(ConfigError):
        validate_proot_rollout(raw)


@pytest.mark.parametrize('override', ['none', 'unshare', 'proot'])
def test_job_rejects_boundary_override(tmp_path, override):
    spec = AttemptSpec('attempt.a', 'dev', 1, 'Expert', tmp_path / 'run', 'job.a')
    with pytest.raises(ConfigError):
        build_job_script(Adapter(raw_scene(tmp_path)), spec, masked=[], isolation_override=override)


def test_job_host_not_wrapped_or_self_certified(tmp_path):
    raw = raw_scene(tmp_path)
    assert validate_trusted_scene_rollout(raw)
    spec = AttemptSpec('attempt.a', 'dev', 1, 'Expert', tmp_path / 'run', 'job.a')
    script = build_job_script(Adapter(raw), spec, masked=[str(tmp_path / 'judge')])
    assert 'XH_BACKEND=bwrap' in script and 'if false; then' in script
    assert 'xh_sandboxed() { local cwd="$1"; shift; (cd "$cwd" && "$@"); }' in script
    assert 'SECURITY_BOUNDARY=true' not in script
    assert '--unshare-net' in script and '--cap-drop ALL' in script


def test_cli_config_pin_checked_before_factory_import(tmp_path):
    factory = tmp_path / 'factory.py'
    factory.write_text('raise AssertionError("factory must not import")', encoding='utf-8')
    config = tmp_path / 'config.json'
    config.write_text('{}', encoding='utf-8')
    args = ['--factory', str(factory), '--factory-sha256', sha256_file(factory),
            '--config', str(config), '--expert', 'none', '--seed', '1',
            '--attempt-id', 'attempt.a', '--output', str(tmp_path / 'out')]
    for extra in ([], ['--config-sha256', '0' * 64]):
        with pytest.raises(SystemExit) as error:
            scene_job.main(args + extra)
        assert error.value.code == 2


@pytest.mark.parametrize('case', ['match', 'mismatch', 'weak_runtime'])
def test_bind_bwrap_requires_same_live_freeze(tmp_path, monkeypatch, case):
    freeze_matches = case != 'mismatch'
    raw = raw_scene(tmp_path)
    raw.update(schema='datafarm.expert-harness.adapter/1',
               identity_profile='datafarm.logical-identity/1', task_id='task.a')
    original = deepcopy(raw)
    factory, config, portable = (tmp_path / n for n in ('factory.py', 'config.json', 'portable.json'))
    factory.write_text('# host fixture', encoding='utf-8')
    portable.write_text('{}', encoding='utf-8')
    bundle, anchor = tmp_path / 'judge', 'f' * 64
    config.write_text(json.dumps({'family': 'family.a', 'judge_freeze': {
        'directory': str(bundle.resolve()), 'sha256': anchor if freeze_matches else 'e' * 64}}))
    if case == 'weak_runtime':
        value = json.loads(config.read_text())
        value['expert_runtime'] = {'mode': 'proot'}
        config.write_text(json.dumps(value))
    monkeypatch.setattr('datafarm.judge.compiler.verify_bundle', lambda *a: {
        'schema_version': 'task-contract/1', 'task_id': 'task.a', 'freeze_id': 'freeze.a',
        'conditions': [{'id': 'condition.a', 'description': 'fixture only'}]})
    monkeypatch.setattr('datafarm.judge.contract_binding.verify_contract', lambda *a, **kw: {
        'task_id': 'task.a', 'task_ref': {}})
    monkeypatch.setattr('datafarm.kernel.store.ArtifactStore', lambda *a: SimpleNamespace(
        document=lambda *a: SimpleNamespace(payload={'task_id': 'task.a'})))
    monkeypatch.setattr(scene_job.ArtifactRef, 'from_dict', lambda x: x)
    kwargs = dict(factory=factory, factory_sha256=sha256_file(factory), config=config,
        store_root=tmp_path, contract_ref_document=portable, bundle=bundle, anchor=anchor)
    if case == 'weak_runtime':
        with pytest.raises(ValueError, match='cannot bind a weak'):
            scene_job.bind_scene_adapter(raw, **kwargs)
    elif freeze_matches:
        bound = scene_job.bind_scene_adapter(raw, **kwargs)
        assert validate_trusted_scene_rollout(bound)
        assert bound['rollout']['trusted_scene']['configuration_sha256'] == sha256_file(config)
        assert bound['isolation']['rollout'] == {'mode': 'bwrap'}
    else:
        with pytest.raises(ValueError, match='same live Judge freeze'):
            scene_job.bind_scene_adapter(raw, **kwargs)
    assert raw == original


# Host factory + recording/authority are explicitly fixtures. The job script,
# scene_job CLI, subprocess, strong bwrap worker and IPC are real local executions.
FACTORY = r'''from pathlib import Path
from types import SimpleNamespace
from datafarm.entry import scene_job
from datafarm.adapters.agent_harness import scene_execution
from datafarm.kernel.io import sha256_file


def create_resources(config, seed):
    expert = Path(config['expert_snapshot'])
    private = Path(config['judge_freeze']['directory'])
    store = Path(config['store'])
    assert (private / 'marker').read_text() == 'private fixture'
    (store / 'host-wrote').write_text('trusted host store is writable')
    source = expert.read_bytes()
    ref = {'kind': 'expert.source', 'sha256': sha256_file(expert), 'media_type': 'text/x-python'}
    checks = []
    def verify(*args, **kwargs):
        assert (private / 'marker').read_text() == 'private fixture'
        checks.append('authority fixture')
    import datafarm.judge.contract_binding
    datafarm.judge.contract_binding.verify_contract = verify
    real_wrap = scene_execution.wrap
    def wrapped(spec, command):
        assert spec.mode == 'bwrap' and spec.base == 'allowlist' and not spec.share_net
        assert not spec.rw and str(private) not in spec.ro and str(store) not in spec.ro
        (store / 'worker-spec').write_text('strong-bwrap-no-private-binds')
        import subprocess
        isolated = real_wrap(spec, ['/bin/sh', '-c',
            'test ! -r "$1/marker" && test ! -e "$2/host-wrote"',
            'probe', str(private), str(store)])
        subprocess.run(isolated, check=True, timeout=5, env={'PATH': '/usr/bin:/bin'})
        return real_wrap(spec, command)
    scene_execution.wrap = wrapped
    class Actions:
        def observe(self):
            assert (private / 'marker').read_text() == 'private fixture'
            return {'robot': {'q': [0.25]}}
    def record(**kw):
        kw['expert_executor'](Actions(), source)
        assert len(checks) >= 3
        (store / 'ipc-finished').write_text('actual strong guest returned')
        return {'episode_ref': ref, 'fixture_only': True}
    scene_job.record_scene_episode = record
    import __main__
    __main__.record_scene_episode = record
    return {'store': SimpleNamespace(load_bytes=lambda _: source), 'expert_ref': ref,
            'task_ref': {}, 'scene_ref': {}, 'task_contract_ref': {},
            'expert_budget': {'timeout_s': 8, 'max_calls': 1}}
'''


@pytest.mark.skipif(os.name != 'posix', reason='real bwrap job requires Linux')
@pytest.mark.parametrize('available', [True, False])
def test_real_local_broker_job_host_and_strong_guest(tmp_path, monkeypatch, available):
    from datafarm.adapters.sandbox.bwrap import probe
    if available:
        ok, reason = probe()
        if not ok: pytest.skip('actual bwrap unavailable: ' + reason)
    private, store = tmp_path / 'private', tmp_path / 'store'
    private.mkdir(); store.mkdir()
    (private / 'marker').write_text('private fixture')
    factory, config = tmp_path / 'factory.py', tmp_path / 'config.json'
    factory.write_text(FACTORY, encoding='utf-8')
    config.write_text(json.dumps({'family': 'family.a', 'store': str(store),
        'judge_freeze': {'directory': str(private), 'sha256': 'f' * 64}}))
    raw = raw_scene(tmp_path)
    raw['verifier']['judge_bundle']['directory'] = str(private)
    raw['rollout']['trusted_scene'].update(factory_sha256=sha256_file(factory),
                                          configuration_sha256=sha256_file(config))
    argv = raw['rollout']['sim']['argv']
    argv[6], argv[argv.index('--config-sha256') + 1] = sha256_file(factory), sha256_file(config)
    adapter = Adapter(raw)
    spec = AttemptSpec('attempt.a', 'dev', 1, 'Expert', tmp_path / 'run', 'job.a')
    prepare_run_dir(spec, b'class Expert:\n    def run(self, actions):\n        actions.observe()\n', adapter)
    if not available:
        shim = tmp_path / 'bin'; shim.mkdir()
        target = shim / 'bwrap'; target.write_text('#!/bin/sh\nexit 1\n'); target.chmod(0o755)
        monkeypatch.setenv('PATH', str(shim) + ':' + os.environ['PATH'])
    monkeypatch.setenv('PYTHONPATH', str(Path(__file__).resolve().parents[1] / 'src'))
    backend = LocalRolloutBackend(adapter, masked=[str(private), str(store)])
    backend.launch(spec)
    proc = backend.procs[spec.attempt_id]
    try:
        proc.wait(timeout=25)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, 9); proc.wait()
        pytest.fail('fixture broker job timed out')
    job = json.loads((spec.run_dir / 'harness-job.json').read_text())
    if available:
        assert proc.returncode == 0 and job['sim_exit'] == 0, (spec.run_dir / 'sim.log').read_text()
        assert job['isolation'] == 'ok' and job['isolation_backend'] == 'bwrap'
        assert job['security_boundary'] is None  # no production certificate
        assert (store / 'host-wrote').exists() and (store / 'ipc-finished').exists()
        assert (store / 'worker-spec').read_text() == 'strong-bwrap-no-private-binds'
        result = json.loads((spec.run_dir / 'native-parent/native/episode-ref.json').read_text())
        assert result['fixture_only'] is True
    else:
        assert proc.returncode == 97 and job['isolation'] == 'unavailable'
        assert job['sim_exit'] is None and not (store / 'host-wrote').exists()


def test_cli_cannot_switch_strong_guest_to_proot(tmp_path):
    config, factory = tmp_path / 'config.json', tmp_path / 'factory.py'
    config.write_text(json.dumps({'expert_runtime': {'mode': 'proot'}}))
    factory.write_text('raise AssertionError("must not import weak host")')
    with pytest.raises(SystemExit) as error:
        scene_job.main(['--factory', str(factory), '--factory-sha256', sha256_file(factory),
            '--config', str(config), '--config-sha256', sha256_file(config),
            '--expert-isolation', 'bwrap', '--expert', 'none', '--seed', '1',
            '--attempt-id', 'attempt.a', '--output', str(tmp_path / 'out')])
    assert error.value.code == 2


def test_adapter_validation_cannot_ignore_trusted_declaration(tmp_path, monkeypatch):
    from xh_helpers import base_raw
    from datafarm.expert.adapter import TaskAdapter
    (tmp_path / 'brief.md').write_text('fixture brief')
    raw = base_raw(tmp_path)
    raw['rollout'] = raw_scene(tmp_path)['rollout']
    raw['isolation']['rollout'] = {'mode': 'none'}
    # No fixture freeze admission is needed to reject the declaration itself.
    with pytest.raises(ConfigError, match='exact bwrap isolation'):
        TaskAdapter(raw, tmp_path / 'adapter.json')


def test_expanded_command_cannot_escape_pin(tmp_path):
    class Changed(Adapter):
        def x(self, value, **kw):
            result = super().x(value, **kw)
            if isinstance(result, list): result[0] = '/bin/sh'
            return result
    spec = AttemptSpec('attempt.a', 'dev', 1, 'Expert', tmp_path / 'run', 'job.a')
    with pytest.raises(ConfigError, match='expansion changed'):
        build_job_script(Changed(raw_scene(tmp_path)), spec, masked=[])
