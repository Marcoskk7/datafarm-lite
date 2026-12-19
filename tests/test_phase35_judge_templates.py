"""Lossless layouts, bounded source-located previews and role prompt contracts."""
from copy import deepcopy
import pytest
from b_contract_fixtures import state, reading
from datafarm.judge.compiler import model_inputs, restore_layout, episode_layout, repair_evidence
from datafarm.judge.protocol import JudgeError, sha
from datafarm.judge.provider import role_system, response_schema


def test_roundtrip_preserves_missing_empty_null_and_arbitrary_node_keys():
    episodes=[dict(state_trace=[state(0)],actions=[],node_ids=['object.a']),
              dict(state_trace=[state(0)],actions=[],node_ids=['object.a'],contacts=None),
              dict(actions=[],contacts=[],extra={'literal.dot':None}),
              dict(state_trace=[],actions=[],contacts=[])]
    cases=[dict(id=str(i),expected_outcome='success',episode=e) for i,e in enumerate(episodes)]
    original=deepcopy(cases)
    summaries=model_inputs({'development_cases':cases})['development_case_summary']
    for i,e in enumerate(episodes): assert restore_layout(summaries,i)==episode_layout(e)
    assert 'state_trace' not in restore_layout(summaries,2)
    assert restore_layout(summaries,1)['contacts'] is None
    assert cases==original
    restore_layout(summaries,1)['node_ids'].append('new')
    assert summaries[0]['layout']['node_ids']==['object.a']


@pytest.mark.parametrize('keys', [['absent'],['x','x'],['x'],[None]])
def test_bad_sharing_refused(keys):
    with pytest.raises(JudgeError): restore_layout([{'layout':{'x':1}}, {'layout':{'x':2},'copy_from_first_layout':keys}],1)


def test_preview_limits_source_unknown_and_no_private_case_selection():
    states=[state(i) for i in range(12)]
    for s in states:
        s['contacts'].update(availability='available',coverage='complete',rows=[])
        for i in range(7): s['entities']['extra.'+str(i)] = reading()
    for i in (4,5): states[i]['contacts'].update(availability='unavailable',coverage='unknown',rows=None)
    row=dict(a='object.a',b='robot',body_a='box',body_b='finger',dist_m=0)
    states[8]['contacts']['rows']=[deepcopy(row) for _ in range(7)]
    cases=[dict(id=str(i),episode={'state_trace':deepcopy(states)}) for i in range(4)]
    original=deepcopy(cases)
    windows=repair_evidence(cases,[dict(id=str(i),passed=i==0) for i in range(4)]+[dict(id='not-public',passed=False)])
    assert [w['id'] for w in windows]==['1','2']
    for w in windows:
        assert w['episode_sha256']==sha(cases[int(w['id'])]['episode'])
        assert w['sparse'] and w['state_count']==12
        assert len(w['samples']) <= 10
        for s in w['samples']:
            assert s['source']==['state_trace',s['state_index']]
            assert not s['pose_preview_complete']
            assert len(s['pose_preview'])==6
            if s['control_step']==4:
                assert s['contact_preview'] is None
                assert not s['contact_preview_complete']
            if s['control_step']==8:
                assert s['row_count']==7 and len(s['contact_preview'])==6
                assert not s['contact_preview_complete']
    assert cases==original


def test_pair_reordering_does_not_invent_contact_change():
    states=[state(i) for i in range(3)]
    row=dict(a='object.a',b='robot',body_a='box',body_b='finger',dist_m=0)
    for s in states: s['contacts'].update(availability='available',coverage='complete',rows=[deepcopy(row)])
    states[1]['contacts']['rows']=[dict(a='robot',b='object.a',body_a='finger',body_b='box',dist_m=0)]
    w,=repair_evidence([dict(id='x',episode={'state_trace':states})],[dict(id='x',passed=False)])
    assert w['contact_changes']==0


def test_both_roles_get_facts_without_schema_changes_or_success_rules():
    for role in ('judge_author','judge_reviewer'):
        prompt=role_system(role,response_schema(role))
        for text in ('THIS contact-to-detached transition','old gripper','unknown substep order',
                     'natural settling delay','empty-grasp','physical_support_verified remains None',
                     'These helpers do not decide task success','contact_fact','detachment_fact'):
            assert text in prompt
    assert 'independent_cases' in response_schema('judge_reviewer')['properties']
