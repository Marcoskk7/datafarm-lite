"""Real entry/admission scope tests; no model or simulation success claim."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import json
import pytest
from datafarm.entry.phase35_actor import admission, task_lock, costed_provider, verify_public_binding
from test_phase35_v2_actor_tools import task


def public_adapter():
    public=task()
    payload={'profile':'request-task/1','task_id':public['task_id'],'task_revision':public['task_revision'],
        'request_id':public['request_id'],'scene_id':public['scene_id'],'demand':public['instruction'],
        'roles':public['roles'],'stage_graph':{'stages':[],'sync':[]},
        'predicates':public['goals']+public['constraints'],'forbidden_shortcuts':public['forbidden_shortcuts'],
        'requirement_ids':[p['id'] for p in public['goals']+public['constraints']+public['forbidden_shortcuts']],
        'parameters':public['parameters'],'skill_evidence':[]}
    return public,SimpleNamespace(task_id=public['task_id'],raw={'task_ir':payload})


def test_exact_original_task_binding():
    public,adapter=public_adapter()
    assert verify_public_binding(public,adapter)==public
    for field,value in [('instruction','changed'),('task_revision','v2'),('goals',[{'id':'g1','text':'changed'}])]:
        changed=deepcopy(public);changed[field]=value
        with pytest.raises(ValueError):verify_public_binding(changed,adapter)


def fixture(tmp_path):
    import socket
    paths=SimpleNamespace(workspace=tmp_path/'workspace')
    adapter=SimpleNamespace(sha256='a'*64)
    r=SimpleNamespace(paths=paths,adapter=adapter,state=SimpleNamespace(status='running',
        data={'run_host':socket.gethostname(),'sessions':[{}],'stop':None}),
        interrupted=False,fatal=None,approve_agent_spend=True,
        _session_stop=Mock(return_value=None),guard=SimpleNamespace(check=Mock(return_value=(True,[]))),
        broker=SimpleNamespace(accepting_rollouts=Mock(return_value=(True,'ok',''))))
    return r,paths,adapter,admission(r,paths,adapter,tmp_path,None)


def test_active_last_session_reads_remain_legal_after_rollout_budget(tmp_path):
    r,_,_,admit=fixture(tmp_path)
    r.broker.accepting_rollouts.return_value=(False,'budget','exhausted')
    admit('model');admit('tool:inspect');admit('tool:complete_dev')
    assert r.broker.accepting_rollouts.call_count==0
    with pytest.raises(ValueError,match='exhausted'):admit('tool:rollout_dev')


@pytest.mark.parametrize('kind',['tool:shell','tool:reset','tool:set_state','tool:holdout','invalid'])
def test_no_extra_author_permissions(tmp_path,kind):
    _,_,_,admit=fixture(tmp_path)
    with pytest.raises(ValueError):admit(kind)


@pytest.mark.parametrize('reason',['interrupted','fatal','stopped','host','manifest','wall','approval'])
def test_actual_active_round_failure_refuses_before_action(tmp_path,reason):
    r,_,_,admit=fixture(tmp_path)
    if reason=='interrupted':r.interrupted=True
    elif reason=='fatal':r.fatal='failed'
    elif reason=='stopped':r.state.data['stop']={'reason':'flagged_for_human'}
    elif reason=='host':r.state.data['run_host']='different-host'
    elif reason=='manifest':r.guard.check.return_value=(False,['changed'])
    elif reason=='wall':r._session_stop.return_value='round_wall'
    else:r.approve_agent_spend=False
    with pytest.raises(ValueError):admit('model')


def test_existing_task_driver_lock_cannot_be_taken_twice(tmp_path):
    with task_lock(tmp_path):
        with pytest.raises(BlockingIOError):
            with task_lock(tmp_path):pass


def test_enforced_usd_is_not_silently_null_or_relabelled(tmp_path):
    config={'work_root':str(tmp_path/'provider'),'base_url':'https://example.invalid/v1',
        'api_key_env':'PRIVATE_TEST','model':'gpt-6.1-sol','timeout_s':1,'output_tokens':1000,'call_log':True}
    with pytest.raises(ValueError,match='cannot enforce'):
        costed_provider(config,budget=SimpleNamespace(enforced=True),ledger=tmp_path/'ledger')


def test_cli_entry_has_no_fake_or_isolation_fallback(capsys):
    from datafarm.entry.phase35_actor import main
    with pytest.raises(SystemExit) as exc:main(['--help'])
    assert exc.value.code==0
    text=capsys.readouterr().out
    assert '--prepare' in text and '--approve-agent-spend' in text
    assert '--fake' not in text and '--isolation' not in text
