"""Software wiring: actual SessionRunner subprocess, Research provider, xh client.

Provider decision and broker rollout results are scripted, not model or physics
success. No Judge, holdout source, credentials, or other-role output is loaded.
"""
from contextlib import contextmanager
from dataclasses import replace
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from datafarm.adapters.agent_harness.cap_session import CapSessionBackend, FileProvider, read_message
from datafarm.adapters.agent_harness.session import ParsedSession, SessionRunner, SessionSpec
from datafarm.cap.io import read_json, write_json
from datafarm.entry import cap_session as entry
from test_phase35_actor_protocol import ProtocolBroker, TASK, SKILL, CHECK, decision, store_skill


def settings(tmp_path):
    round_dir = tmp_path/'round'
    broker = ProtocolBroker(round_dir)
    (round_dir/'workspace').mkdir()
    paths = SimpleNamespace(root=round_dir.resolve())
    adapter = SimpleNamespace(budgets=SimpleNamespace(max_usd=None,max_sessions=1,max_concurrent_rollouts=1),agent={'model':'test-model'},
        expert_policy={'default_class':'Expert'},dev_seeds={0,10,30},isolation=lambda role:{})
    config = {'provider':{'model':'test-model','base_url':'http://127.0.0.1:9/v1',
                          'api_key_env':'DO_NOT_SEND_KEY','output_tokens':500,
                          'work_root':str(tmp_path/'private'),'timeout_s':1},
        'task':TASK,'search':{'debug_seeds':[0],'validation_seeds':[10],'verification_seeds':[30],
                             'max_probes':1,'max_model_calls':2,'observation_mode':'privileged_state'},
        'library':str(tmp_path/'skills'), 'engine':{'round_dir':str(round_dir),'expert_class':'Expert',
                    'trace_relative':'primitive.jsonl','timeout_s':5,'poll_s':.02,
                    'observation_mode':'privileged_state'}, 'python':sys.executable,
        'self_check':CHECK,'decision_timeout_s':5}
    return config,paths,adapter,broker


def test_single_session_runs_search_and_submits_through_xh(tmp_path,monkeypatch):
    config,paths,adapter,broker = settings(tmp_path)
    store_skill(tmp_path/'skills',verification={'episodes':[{'secret':'not guidance'}]})
    requests = []
    def structured(request,with_folder=False,**kwargs):
        assert with_folder
        requests.append(request)
        assert request['skills'] == [{'guidance':SKILL}]
        value = decision() if len(requests) == 1 else decision('propose',code='repaired single session')
        value = kwargs['validator'](value,request)
        folder = tmp_path/'private'/str(len(requests))
        write_json(folder/'receipt.json',{'actual_model':'resolved-model','usage':{'input_tokens':17,'output_tokens':9}})
        return value,folder
    monkeypatch.setattr(entry.responses,'structured_call',structured)
    backend = entry.build_backend(config,paths=paths,adapter=adapter)
    assert isinstance(backend,CapSessionBackend)
    assert backend.provider.__class__.__name__ == 'ResearchCodexProvider'
    # Original SessionRunner owns the only process and ticks the xh transport.
    def tick():
        for p in (broker.root/'broker/requests').glob('*.json'):
            if read_json(p)['kind'] == 'submit':
                value=read_json(p)
                write_json(broker.root/'broker/responses'/p.name,
                           {'request_id':value['request_id'],'status':'accepted','submission_id':'s-0001'})
        broker.tick(None)
    spec = SessionSpec(index=1,prompt='original session prompt',cwd=str(paths.root/'workspace'))
    private_sessions = tmp_path/'session-private'
    private_sessions.mkdir()
    env = {'PATH':os.environ['PATH'],'PYTHONPATH':str(Path(__file__).resolve().parents[1]/'src'),
           'PYTHONDONTWRITEBYTECODE':'1','OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'}
    with backend.session(spec,private_sessions):
        parser = backend.parser()
        info = SessionRunner(tick=tick,tick_interval_s=.02,term_grace_s=1).run(
            backend.command(spec),env=env,cwd=spec.cwd,stdin_text=None,
            transcript=private_sessions/'stdout.jsonl',stderr_path=private_sessions/'stderr.log',
            wall_s=15,parser=parser)
    assert info.exit_code == 0, (private_sessions/'stderr.log').read_text()
    settled = backend.settle(parser.finish())
    assert settled.saw_result and not settled.is_error
    assert settled.model == 'resolved-model'
    assert (settled.input_tokens,settled.output_tokens,settled.cost_usd) == (34,18,None)
    assert backend.calls == len(requests) == 2
    assert (paths.root/'workspace/cap-session/submission.json').exists()
    assert read_json(paths.root/'workspace/cap-session/search/report.json')['development_probes'] == 1
    assert 'DO_NOT_SEND_KEY' not in (paths.root/'workspace/cap-session/config.json').read_text()
    assert broker.attempts == 3
    with pytest.raises(ValueError,match='write-once'):
        with backend.session(spec,private_sessions):
            pass


@pytest.mark.parametrize('change,pattern', [
    ('usd','budget'),('model','model'),('secret','host'),('seed','development'),('round','broker'),('class','class'),
])
def test_entry_refuses_unpinned_or_unsafe_config(tmp_path,change,pattern):
    config,paths,adapter,_ = settings(tmp_path)
    if change == 'usd': adapter.budgets.max_usd=1
    if change == 'model': adapter.agent['model']='different'
    if change == 'secret': adapter.agent['auth']={'env_passthrough':['DO_NOT_SEND_KEY']}
    if change == 'seed': config['search']['verification_seeds']=[999]
    if change == 'round': config['engine']['round_dir']=str(tmp_path/'other')
    if change == 'class': config['engine']['expert_class']='Other'
    with pytest.raises(ValueError,match=pattern):
        entry.build_backend(config,paths=paths,adapter=adapter)


def test_factory_does_not_call_provider_or_construct_second_runner(tmp_path,monkeypatch):
    config,paths,adapter,_ = settings(tmp_path)
    launches=[]
    monkeypatch.setattr(entry,'load_round_adapter',lambda p,a:adapter)
    monkeypatch.setattr(entry,'RoundRunner',lambda p,a,**kw: launches.append((p,a,kw)) or 'single-runner')
    monkeypatch.setattr(entry.responses,'structured_call',lambda *a,**k:pytest.fail('model called at build'))
    assert entry.build_runner(config,round_dir=paths.root,approve_agent_spend=True) == 'single-runner'
    assert len(launches) == 1
    assert launches[0][2]['agent_backend'].name == 'cap-responses'
    assert launches[0][2]['rollout_backend_kind'] == 'local'
    assert launches[0][2]['approve_agent_spend'] is True


def test_host_rejects_mailbox_tampering_before_provider(tmp_path,monkeypatch):
    config,paths,adapter,_ = settings(tmp_path)
    monkeypatch.setattr(entry.responses,'structured_call',lambda *a,**k:pytest.fail('bad context called model'))
    backend=entry.build_backend(config,paths=paths,adapter=adapter)
    spec=SessionSpec(index=1,prompt='',cwd=str(paths.root/'workspace'))
    with backend.session(spec,tmp_path):
        with pytest.raises(RuntimeError,match='unresolved'):
            FileProvider(backend.channel,1).decide({'role':'actor','task':{**TASK,'judge':'private'},
                'observation_mode':'privileged_state','self_check':{'status':'required'}})
    assert backend.calls == 0
    assert backend.settle(ParsedSession()).is_error


def test_message_symlink_and_size_fail_closed(tmp_path):
    target=tmp_path/'target';target.write_text('{}')
    link=tmp_path/'link';link.symlink_to(target)
    with pytest.raises(OSError):read_message(link)
    target.write_text(' '*(2*1024*1024+1))
    with pytest.raises(ValueError,match='bounded'):read_message(target)


def test_settlement_never_trusts_guest_zero_usage(tmp_path):
    config,paths,adapter,_ = settings(tmp_path)
    backend=entry.build_backend(config,paths=paths,adapter=adapter)
    parsed=backend.settle(ParsedSession(input_tokens=0,output_tokens=0,cost_usd=0))
    assert parsed.input_tokens is parsed.output_tokens is parsed.cost_usd is None


@pytest.mark.parametrize('field', ['max_sessions','max_concurrent_rollouts'])
def test_multiple_session_or_rollout_not_enabled_by_sidecar(tmp_path,field):
    config,paths,adapter,_=settings(tmp_path)
    setattr(adapter.budgets,field,2)
    with pytest.raises(ValueError,match='pinned'):
        entry.build_backend(config,paths=paths,adapter=adapter)


def test_secret_not_mounted_with_private_provider_root(tmp_path):
    config,paths,adapter,_=settings(tmp_path)
    config['provider']['work_root']=str(paths.root/'private-provider')
    with pytest.raises(ValueError,match='outside'):
        entry.build_backend(config,paths=paths,adapter=adapter)


def test_bad_operator_check_refused_before_any_model(tmp_path):
    config,paths,adapter,_=settings(tmp_path)
    config['self_check']='import os\ndef check(episode): return True'
    with pytest.raises(ValueError,match='self-check'):
        entry.build_backend(config,paths=paths,adapter=adapter)


def test_timeout_and_call_evidence_required(tmp_path):
    config,paths,adapter,_=settings(tmp_path)
    config['decision_timeout_s']=.5
    with pytest.raises(ValueError,match='timeout'):
        entry.build_backend(config,paths=paths,adapter=adapter)
    config['decision_timeout_s']=5
    config['provider']['call_log']=False
    with pytest.raises(ValueError,match='evidence'):
        entry.build_backend(config,paths=paths,adapter=adapter)


def test_harness_spend_gate_unchanged_for_new_backend(tmp_path):
    from datafarm.expert.round import RoundRunner
    from datafarm.expert.util import HarnessError
    config,paths,adapter,_=settings(tmp_path)
    runner=object.__new__(RoundRunner)
    runner.agent_backend=entry.build_backend(config,paths=paths,adapter=adapter)
    runner.approve_agent_spend=False
    runner.budgets=adapter.budgets
    runner.rollout_backend=None
    runner.rollout_kind='local'
    with pytest.raises(HarnessError,match='approve-agent-spend'):
        runner._check_spend()
