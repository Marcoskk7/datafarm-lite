"""v2 stage/ownership contracts: no model, simulator or acceptance claims."""
from dataclasses import replace
from pathlib import Path
import sys
import pytest
from datafarm.entry import e2e, phase35


def config(names):
    stages=[]
    for n in names:
        module,verb=phase35.ROUTES[n]
        stages.append(e2e.Stage(n,(sys.executable,'-m',module,*([verb] if verb else [])),(n+'.json',)))
    return e2e.Config('new-task',Path('/tmp/contract-only'),tuple(stages))


def request():
    return {'schema':'datafarm.task-request/1','request_id':'new.intent','demand':'A new task with no registry',
        'original_request_ref':{'kind':'task-request-source','sha256':'a'*64,'media_type':'application/yaml'},
        'goals':[{'id':'goal.new','text':'Original new-task goal'}],
        'variation':[{'id':'batch.layouts','text':'Four different layouts'}],
        'constraints':[{'id':'quality.views','text':'Synchronized two-view output'}]}


def test_original_parent_requirements_all_have_owners_and_stay_unverified():
    r=request();a={'request.demand':['task'],'goal.new':['task'],
                   'batch.layouts':['batch','host'],'quality.views':['quality']}
    rows=phase35.requirement_owners(r,a)
    assert {x['id'] for x in rows}==set(a)
    assert all(x['status']=='unverified' for x in rows)
    assert next(x for x in rows if x['id']=='goal.new')['text']=='Original new-task goal'
    assert r['variation'][0]['text']=='Four different layouts'


@pytest.mark.parametrize('change',['drop','new','bad_owner'])
def test_lost_or_invented_requirement_and_invalid_owner_rejected(change):
    a={'request.demand':['task'],'goal.new':['task'],'batch.layouts':['batch'],'quality.views':['quality']}
    if change=='drop': del a['batch.layouts']
    elif change=='new': a['invented']=['task']
    else: a['goal.new']=['actor-self-certification']
    with pytest.raises(ValueError): phase35.requirement_owners(request(),a)


def test_develop_delegates_existing_runner_and_pins_imported_source():
    c=phase35.routed_config(config(['task-plan','grounding','judge','expert','holdout']),'develop')
    assert any(p.endswith('/cap/search.py') for p in c.stages[0].inputs)
    assert any(p.endswith('/judge/compiler.py') for p in c.stages[0].inputs)
    assert c.stages[0].requires_approval is True
    assert c.stages[-1].command[3]=='eval-holdout'


def test_frozen_collection_contains_zero_model_development_routes():
    c=phase35.routed_config(config(['collect','evaluate','quality','export']),'collect')
    assert not any(s.requires_approval for s in c.stages)
    with pytest.raises(ValueError,match='cannot call'):
        phase35.routed_config(config(['judge','collect','evaluate','quality','export']),'collect')


def test_frozen_gate_missing_or_reordered_rejected():
    with pytest.raises(ValueError,match='Missing'):
        phase35.routed_config(config(['task-plan','expert']),'develop')
    with pytest.raises(ValueError,match='order'):
        phase35.routed_config(config(['expert','judge','holdout']),'develop')


@pytest.mark.parametrize('command',[(sys.executable,'-c','pass'),('other-python','-m','datafarm.entry.scene_job'),
                                   (sys.executable,'-m','datafarm.entry.scene_job','--fake')])
def test_arbitrary_entry_and_fake_collection_refused(command):
    c=config(['collect','evaluate','quality','export'])
    c=replace(c,stages=(replace(c.stages[0],command=command),*c.stages[1:]))
    with pytest.raises(ValueError): phase35.routed_config(c,'collect')


def test_cli_routes_request_and_uses_retained_e2e(monkeypatch,tmp_path):
    c=config(['task-plan','grounding','judge','expert','holdout']);seen=[]
    monkeypatch.setattr(e2e,'load_config',lambda *a,**k:c)
    monkeypatch.setattr(e2e,'run',lambda c,w,**k:seen.append((c,w,k)) or 0)
    assert phase35.main(['run','--config',str(tmp_path/'config'),'--work',str(tmp_path/'run'),
                         '--purpose','develop','--request',str(tmp_path/'request'),'--dry-run'])==0
    assert seen[0][2]['force'] is False and seen[0][2]['dry_run'] is True
    assert seen[0][2]['request_path']==tmp_path/'request'
