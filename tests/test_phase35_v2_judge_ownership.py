"""Offline explicit responsibility/partial diagnostics and dependency regressions."""
from copy import deepcopy
import json
from pathlib import Path
import pytest
from datafarm.judge import compiler as c
from datafarm.judge.protocol import build_input, validate_candidate, scored_requirements, result
from datafarm.judge.input_assembly import evidence_index, verify_evidence_index
from datafarm.kernel.io import sha256_json
from test_judge_composition import inputs, OfflineFixture


def owned():
    i, candidate, runtime = inputs()
    task=deepcopy(i['task']['original']);obs=deepcopy(i['observations'])
    parent={'id':'batch.views','text':'Two views across four layouts; host provenance remains separate.'}
    task['predicates'].append(parent);task['requirement_ids'].append(parent['id'])
    obs['public_task']['constraints'].append(parent)
    obs['source_binding']['task_ref']['sha256']=sha256_json(task)
    rows=[dict(id='goal.sample',text=task['predicates'][0]['text'],owners=['task','host'],status='unverified'),
          dict(**parent,owners=['quality','batch','host'],status='unverified')]
    i=build_input(task,i['scene'],obs,i['development_cases'],requirement_owners=rows)
    return i,candidate,runtime


def test_projection_does_not_delete_original_ir_or_shared_owners():
    i,candidate,_=owned();before=deepcopy(i)
    assert [r['id'] for r in scored_requirements(i)]==['goal.sample']
    assert len(i['task']['requirements'])==2 and len(i['task']['original']['predicates'])==2
    assert validate_candidate(candidate,i)==[]
    payload=c.model_inputs(i)
    assert payload['task_requirement_ids']==['goal.sample']
    assert payload['requirement_owners']==i['requirement_owners']
    contract=c.contract_for(candidate,i,'identity')
    assert contract['requirement_owners']==i['requirement_owners']
    assert contract['requirements']==i['task']['requirements'] and i==before


@pytest.mark.parametrize('change',['missing','text','status','empty','unknown','duplicate'])
def test_explicit_owners_fail_closed(change):
    i,_,_=owned();rows=deepcopy(i['requirement_owners'])
    if change=='missing':rows.pop()
    elif change=='text':rows[0]['text']='changed'
    elif change=='status':rows[1]['status']='verified'
    elif change=='empty':rows[0]['owners']=[]
    elif change=='unknown':rows[0]['owners']=['inferred']
    else:rows[0]['owners']=['task','task']
    with pytest.raises(ValueError):build_input(i['task']['original'],i['scene'],i['observations'],i['development_cases'],requirement_owners=rows)


def test_non_task_conditions_cannot_claim_single_episode_completion():
    i,candidate,_=owned();candidate['conditions'][0]['requirement_ids'].append('batch.views')
    with pytest.raises(ValueError,match='Condition requirement'):validate_candidate(candidate,i)


def test_shared_provided_parameter_retains_original_binding():
    i,candidate,_=owned()
    spec=dict(id='provided',value=0,unit='m',origin='provided',basis='source rule',requirement_ids=['goal.sample','batch.views'])
    i['task']['provided_thresholds']={'provided':deepcopy(spec)}
    candidate['thresholds']=[spec];candidate['conditions'][0]['threshold_ids']=['provided']
    assert validate_candidate(candidate,i)==[]
    candidate['thresholds'][0]['requirement_ids']=['goal.sample']
    with pytest.raises(ValueError,match='Provided threshold'):validate_candidate(candidate,i)


def test_none_error_abi_preserves_known_false_in_host_report():
    i,candidate,_=inputs();candidate['conditions'].append({**candidate['conditions'][0],'id':'unknown'})
    candidate['source']="def evaluate(episode, task_contract, scene_metadata):\n    return result({'sample': False, 'unknown': None}, {}, 'missing-threshold')"
    contract=c.contract_for(candidate,i,'test')
    reports=c.test_cases(candidate['source'],contract,i['scene'],i['development_cases'])
    assert all(r['result']['outcome']=='error' and r['result']['success'] is None for r in reports)
    assert all(r['known_violations']==['sample'] and r['unknown_conditions']==['unknown'] for r in reports)
    assert result({'sample':False,'unknown':None})['outcome']=='error'


def test_needs_input_executes_complete_diagnostics_without_reviewer_or_freeze(tmp_path):
    i,candidate,_=inputs();candidate['missing_inputs']=['stability duration has no source']
    candidate['source']="def evaluate(episode, task_contract, scene_metadata):\n    return result({'sample': False}, {}, 'known-failure')"
    provider=OfflineFixture(candidate,i['development_cases'])
    state=c.JudgeCompiler(provider,max_candidates=1).build(i,tmp_path/'missing')
    assert state['status']=='needs_input' and [r for r,_ in provider.calls]==['judge_author']
    assert state['diagnostic_host_tests'][0]['known_violations']==['sample']
    assert not (tmp_path/'missing'/'candidate-01'/'frozen').exists()


def test_ownership_roundtrip_fresh_fixture_and_source_dependency_invalidates(tmp_path):
    i,candidate,_=owned();dependency=tmp_path/'public-original.json';dependency.write_text('{}')
    provider=OfflineFixture(candidate,i['development_cases'])
    built=c.JudgeCompiler(provider,max_candidates=1).build(i,tmp_path/'work',dependencies={'public-original':dependency})
    assert built['status']=='frozen' and built['ready_for_cap'] is False
    contract=c.verify_bundle(built['bundle'],built['freeze_ref']['sha256'],allow_fixture=True)
    assert contract['requirement_owners']==i['requirement_owners']
    reviewer=provider.calls[1][1]
    assert {r['id'] for r in reviewer['public_evidence_index']}=={'input','candidate','host-tests','public-original'}
    verify_evidence_index(reviewer['public_evidence_index'])
    assert (Path(built['bundle'])/'reviewer-evidence.json').exists()
    dependency.write_text('{"changed":true}')
    with pytest.raises(ValueError,match='dependency changed'):c.verify_bundle(built['bundle'],built['freeze_ref']['sha256'],allow_fixture=True)
    with pytest.raises(ValueError):verify_evidence_index(reviewer['public_evidence_index'])


def test_index_never_reseals_changed_original(tmp_path):
    p=tmp_path/'public.json';p.write_text('{}');rows=evidence_index({'original':p})
    assert verify_evidence_index(rows)
    p.write_text('[]')
    with pytest.raises(ValueError):verify_evidence_index(rows)


@pytest.mark.parametrize('claimed',[True,False,None])
def test_missing_contact_does_not_erase_independent_fail_or_become_success(claimed):
    from datafarm.judge.episode_input import validate_input
    i,candidate,_=owned()
    field='["state_trace","contacts","rows"]'
    i['observations']['available_fields'].append(field)
    candidate['conditions'].append({**candidate['conditions'][0],'id':'contact','evidence_fields':[field]})
    contract=c.contract_for(candidate,i,'diagnostic')
    episode=deepcopy(i['development_cases'][1]['episode'])
    for state in episode['state_trace']:
        state['contacts'].update(availability='unavailable',coverage='unknown',rows=None)
    episode['contacts']=[s['contacts'] for s in episode['state_trace']]
    validate_input(episode,contract)
    source=("def evaluate(episode, task_contract, scene_metadata):\n"
            "    return result({'sample': episode['state_trace'][-1]['entities']['object.sample']['position_m'][0] == 0, 'contact': "+str(claimed)+"}, {}, 'synthetic')")
    reports=c.test_cases(source,contract,i['scene'],[dict(id='missing',episode=episode,expected_outcome='error',violates=[])])
    r=reports[0]
    assert r['result']['outcome']=='error' and r['result']['success'] is None
    assert r['known_violations']==['sample'] and r['unknown_conditions']==['contact']
    assert r['result']['metrics']['host_missing_evidence']=={'contact':[field]}
    strict=deepcopy(contract);strict.pop('requirement_owners')
    with pytest.raises(ValueError,match='full-trajectory evidence'):validate_input(episode,strict)


def test_owned_missing_data_does_not_bypass_source_binding():
    from datafarm.judge.episode_input import validate_input
    i,candidate,_=owned();contract=c.contract_for(candidate,i,'diagnostic')
    episode=deepcopy(i['development_cases'][0]['episode']);episode['task_id']='changed'
    with pytest.raises(ValueError,match='source binding'):validate_input(episode,contract)
