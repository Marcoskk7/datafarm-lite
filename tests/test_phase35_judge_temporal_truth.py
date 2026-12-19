"""Independent public counterexample expectations, not a production task registry.

The local policy here is explicitly a TEST composition for grasp/lift/carry/place.
It asserts ordering at actual detachment, never at a later detached target state.
"""
import pytest
from test_phase35_judge_facts import sample
from datafarm.judge.public_facts import detachment_fact


def trace(rows):
    values=[]
    for i,(contact,lift,target,support) in enumerate(rows):
        s=sample(i,contact)
        s.update(lift=lift,target=target,support=support)
        values.append(s)
    return values


def independent_policy(states):
    # Test truth composition; no fit to stored trajectory or case identity.
    lifted=False; dropped=False; released=False
    for a,b in zip(states,states[1:]):
        if a['contacts']['rows'] is None or b['contacts']['rows'] is None: return None
        if a['lift'] and a['contacts']['rows']: lifted=True
        transition=detachment_fact(a,b,'object.a',['finger.left'])['detached_transition']
        if transition is None: return None
        if transition:
            if lifted and a['target'] and b['target']: released=True
            elif lifted: dropped=True
    return released and not dropped and states[-1]['target'] and states[-1]['support']


@pytest.mark.parametrize('rows,expected', [
    ([(False,False,False,True),(True,False,False,True),(True,True,False,False),
      (True,True,True,False),(False,False,True,False),(False,False,True,True)],True),
    # Legal local alignment + empty close/open retry before effective grasp.
    ([(False,False,False,True),(False,False,False,True),(False,False,False,True),
      (True,True,False,False),(True,True,True,False),(False,False,True,True)],True),
    # Detached before target, then relocate/lower while already detached.
    ([(True,True,False,False),(False,False,False,False),
      (False,False,True,True),(False,False,True,True)],False),
    # Real transport drop cannot be erased by a later regrasp.
    ([(True,True,False,False),(False,False,False,True),(True,True,False,False),
      (True,True,True,False),(False,False,True,True)],False),
    # Never grasp / no lift / never release / slide out after brief arrival.
    ([(False,False,False,True),(False,False,True,True)],False),
    ([(True,False,False,True),(True,False,True,True),(False,False,True,True)],False),
    ([(True,True,False,False),(True,True,True,True)],False),
    ([(True,True,True,False),(False,False,True,True),(False,False,False,True)],False),
    ([(None,False,False,True),(False,False,True,True)],None),
])
def test_declared_truth_not_provider_answers(rows,expected):
    assert independent_policy(trace(rows)) is expected
