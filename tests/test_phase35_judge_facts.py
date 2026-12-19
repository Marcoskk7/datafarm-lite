"""Independent synthetic truth tables: software evidence, no model/simulator calls."""
from copy import deepcopy
import math
import pytest
from b_contract_fixtures import state
from datafarm.judge.public_facts import contact_fact, detachment_fact, relative_pose_fact
from datafarm.judge.geometry_relations import halfspace_relation, support_plane_relation
from datafarm.judge.execution import HOST_FACTS, audit_source, run_source
from datafarm.judge.protocol import JudgeError
from datafarm.judge.compiler import runtime_dependencies


def sample(step, contact, coverage='complete'):
    s = state(step)
    rows = None if contact is None else ([] if not contact else [
        dict(a='object.a', b='robot', body_a='box', body_b='finger.left', dist_m=0)])
    s['contacts'].update(availability='unavailable' if contact is None else 'available',
                         coverage='unknown' if contact is None else coverage, rows=rows)
    return s


@pytest.mark.parametrize('before,after,expected', [
    (True, False, True), (False, False, False), (True, True, False),
    (False, True, False), (None, False, None), (True, None, None)])
def test_new_detachment_truth(before, after, expected):
    a, b = sample(2, before), sample(3, after)
    original = deepcopy([a,b])
    fact = detachment_fact(a,b,'object.a',['finger.left'])
    assert fact['detached_transition'] is expected
    assert fact['interval_steps'] == [2,3]
    assert fact['within_cycle_order'] is None
    assert [a,b] == original


@pytest.mark.parametrize('step', [2,4])
def test_same_step_or_sparse_gap_does_not_date_release(step):
    assert detachment_fact(sample(2,True),sample(step,False),'object.a',['finger.left'])['detached_transition'] is None


def test_old_aperture_and_detached_relocation_never_create_release():
    a,b = sample(3,False),sample(4,False)
    a['robot']['gripper'] = b['robot']['gripper'] = {'width_m': .072}
    b['entities']['object.a']['position_m'] = [1,1,0]
    assert detachment_fact(a,b,'object.a',['finger.left'])['detached_transition'] is False


def test_contact_unknown_absence_and_symmetric_body_identity():
    assert contact_fact(sample(0,False,'partial'),'object.a',['finger.left'])['contact'] is None
    s = sample(0,True,'partial')
    assert contact_fact(s,'object.a',['finger.left'])['contact'] is True
    row = s['contacts']['rows'][0]
    row['a'],row['b'],row['body_a'],row['body_b'] = row['b'],row['a'],row['body_b'],row['body_a']
    assert contact_fact(s,'object.a',['finger.left'])['contact'] is True
    s['contacts']['coverage'] = 'complete'
    assert contact_fact(s,'object.a',['robot'])['contact'] is False
    s['contacts']['rows'][0]['dist_m'] = .01
    assert contact_fact(s,'object.a',['finger.left'])['contact'] is False
    s['contacts']['rows'][0]['dist_m'] = float('nan')
    assert contact_fact(s,'object.a',['finger.left'])['contact'] is None


def test_relative_pose_rotated_origin_and_quaternion_sign():
    s = state(0)
    s['entities']['robot']['position_m'] = [1,0,0]
    q = [0,0,math.sqrt(.5),math.sqrt(.5)]
    s['entities']['robot']['quaternion_xyzw'] = q
    s['entities']['object.a']['position_m'] = [1,1,0]
    s['entities']['object.a']['quaternion_xyzw'] = [-v for v in q]
    fact = relative_pose_fact(s,'object.a','robot')
    assert fact['position_in_reference_m'] == pytest.approx([1,0,0])
    assert fact['rotation_angle_rad'] == 0
    assert 'not geometric centres' in fact['semantics']
    s['entities']['object.a']['availability'] = 'unavailable'
    assert relative_pose_fact(s,'object.a','robot')['position_in_reference_m'] is None
    s = state(0); s['frame_id'] = 'camera'
    assert relative_pose_fact(s,'object.a','robot')['rotation_angle_rad'] is None


def test_complete_boundary_and_support_are_not_origin_or_force():
    planes = [{'normal':n,'offset_m':1} for n in ([1,0,0],[-1,0,0],[0,1,0],[0,-1,0])]
    assert not halfspace_relation([[-.5,0,0],[1.1,0,0]],planes)['contained']
    fact = support_plane_relation([[0,0,0],[.1,0,.2]],{'normal':[0,0,1],'offset_m':0},[0,0,.1],planes)
    assert fact['minimum_signed_gap_m'] == 0
    assert fact['physical_support_verified'] is None


@pytest.mark.parametrize('helper', sorted(HOST_FACTS))
def test_host_helpers_cannot_be_shadowed(helper):
    for code in [f'def {helper}(x):\n    return x\n', f'    {helper} = 0\n', f'    for {helper} in []:\n        pass\n']:
        source = ('def evaluate(episode, task_contract, scene_metadata):\n'
                  '    return result({}, {}, "test")\n' + code if code.startswith('def') else
                  'def evaluate(episode, task_contract, scene_metadata):\n' + code + '    return result({}, {}, "test")\n')
        with pytest.raises(JudgeError): audit_source(source)
    with pytest.raises(JudgeError):
        audit_source(f'def evaluate(episode, task_contract, scene_metadata):\n    pass\ndef f({helper}):\n    pass\n')


def test_helpers_reach_actual_worker_without_import_permission():
    from test_b_judge_episode import data, contract
    from datafarm.judge.episode_input import project_episode
    p=data(); e=project_episode(p)
    source = """def evaluate(episode, task_contract, scene_metadata):
    s = episode['state_trace'][0]
    pose = relative_pose_fact(s, 'object.a', 'robot')
    contact = contact_fact(s, 'object.a', ['finger.left'])
    detach = detachment_fact(s, episode['state_trace'][1], 'object.a', ['finger.left'])
    return result({'goal': pose['rotation_angle_rad'] == 0}, {'contact':contact, 'detach':detach}, 'synthetic')
"""
    verdict=run_source(source,e,contract(p),{})
    assert verdict['outcome'] == 'success', verdict
    assert verdict['metrics']['detach']['detached_transition'] is None
    assert any(p.name=='public_facts.py' for p in runtime_dependencies())
