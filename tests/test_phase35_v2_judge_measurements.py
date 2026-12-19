"""Two task identities share public facts; no task verdicts or calibrated thresholds."""
from copy import deepcopy
import pytest
from b_contract_fixtures import state
from datafarm.judge.public_facts import window_fact, boundary_fact, detachment_fact
from datafarm.judge.geometry_relations import halfspace_relation
from datafarm.judge.execution import run_source, audit_source
from test_b_judge_episode import data, contract
from datafarm.judge.episode_input import project_episode


@pytest.mark.parametrize('node',['object.a','object.door'])
def test_cross_task_clock_drift_velocity_and_missing_channel(node):
    a,b=state(2),state(3)
    for s in (a,b):s['entities'][node]=deepcopy(s['entities']['object.a'])
    dt=b['time_s']-a['time_s'];b['entities'][node]['position_m'][0]+=.02
    before=deepcopy([a,b]);fact=window_fact([a,b],node,dt)
    assert fact['duration_s']==pytest.approx(dt)
    assert fact['maximum_origin_drift_m']==pytest.approx(.02)
    assert 'stable' not in fact and [a,b]==before
    b['entities'][node].pop('linear_velocity_m_s')
    fact=window_fact([a,b],node,dt)
    assert fact['maximum_linear_speed_m_s'] is None and fact['maximum_origin_drift_m']==pytest.approx(.02)


@pytest.mark.parametrize('mode',['same_step','sparse','wrong_time','unknown_pose'])
def test_window_unknown_is_not_stability_failure(mode):
    a,b=state(2),state(3);dt=b['time_s']-a['time_s']
    if mode=='same_step':b['control_step']=2
    elif mode=='sparse':b['control_step']=4
    elif mode=='wrong_time':b['time_s']+=.1
    else:b['entities']['object.a']['availability']='unavailable'
    f=window_fact([a,b],'object.a',dt)
    assert f['unknown']
    assert (f['duration_s'] is None) if mode!='unknown_pose' else (f['maximum_origin_drift_m'] is None)


def test_full_footprint_is_not_centre_only_and_missing_geometry_unknown():
    s=state(0);s['entities']['object.a']['position_m']=[.99,0,0]
    verts=[[-.02,-.02,0],[-.02,.02,0],[.02,-.02,0],[.02,.02,0]]
    source={'kind':'public-geometry','sha256':'a'*64}
    f=boundary_fact(s,'object.a',verts,source)
    planes=[{'normal':n,'offset_m':1} for n in ([1,0,0],[-1,0,0],[0,1,0],[0,-1,0])]
    assert not halfspace_relation(f['vertices_world_m'],planes)['contained']
    assert halfspace_relation([[.99,0,0]],planes)['contained']
    assert boundary_fact(s,'object.a',None,source)['vertices_world_m'] is None
    assert f['source']==source


def test_current_release_remains_new_not_old_opening_or_same_cycle():
    a,b=state(2),state(3)
    for s in (a,b):s['contacts'].update(availability='available',coverage='complete',rows=[])
    assert detachment_fact(a,b,'object.a',['pad'])['detached_transition'] is False
    a['contacts']['rows']=[dict(a='object.a',b='robot',body_a='box',body_b='pad',dist_m=0)]
    assert detachment_fact(a,b,'object.a',['pad'])['detached_transition'] is True
    b['control_step']=2
    assert detachment_fact(a,b,'object.a',['pad'])['within_cycle_order'] is None
    assert detachment_fact(a,b,'object.a',['pad'])['detached_transition'] is None


def test_added_facts_are_available_to_actual_isolated_worker():
    p=data();e=project_episode(p)
    source="""def evaluate(episode, task_contract, scene_metadata):
    states = episode['state_trace']
    w = window_fact(states, 'object.a', episode['control_dt_s'])
    b = boundary_fact(states[0], 'object.a', [[0,0,0]], ['supplied-test-only'])
    return result({'goal': w['duration_s'] > 0 and b['vertices_world_m'] is not None}, {'window':w}, 'fixture')
"""
    assert run_source(source,e,contract(p),{})['outcome']=='success'
    for helper in ('window_fact','boundary_fact'):
        with pytest.raises(ValueError):audit_source('def '+helper+'(s):\n    return s\ndef evaluate(episode, task_contract, scene_metadata):\n    return result({}, {}, "fixture")')


def test_door_open_does_not_erase_explicit_retreat_failure():
    # Independent second-task truth, not a deployed predicate or new hard rule.
    from datafarm.judge.protocol import result
    measured={'door_open':True,'required_retreat':False,'contact_order':None}
    assert result(measured)['outcome']=='error'
    assert measured['required_retreat'] is False
    not_required={'door_open':True}
    assert result(not_required)['outcome']=='success'
