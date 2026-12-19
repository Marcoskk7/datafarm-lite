"""Explicit FYP transport and typed materialization; scripted provider fixture."""
import json
from pathlib import Path
import pytest
from b_contract_fixtures import planning_fixture
from datafarm.adapters.agent_harness.task_plan import TaskPlanProvider
from datafarm.entry.task_plan import plan_request, materialize_plan


def response_config(tmp_path):
    return {'work_root':str(tmp_path/'responses'),'base_url':'https://example.invalid/v1',
            'api_key_env':'TEST_PRIVATE_TOKEN','model':'fixed-test-model','timeout_s':10}


def test_explicit_transport_preserves_default_and_rejects_unknown(tmp_path):
    assert TaskPlanProvider({'work_root':str(tmp_path/'codex')}).transport=='codex'
    p=TaskPlanProvider(response_config(tmp_path),transport='responses')
    assert p.call.__module__=='datafarm.adapters.llm.responses'
    with pytest.raises(ValueError,match='transport'):
        TaskPlanProvider({},transport='arbitrary')


def test_unseen_task_typed_projection_resume_and_immutable_inputs(tmp_path):
    store,_,scene,cap,context,proposal=planning_fixture(tmp_path)
    calls=[]
    def scripted(req,**kw):
        calls.append(req)
        return kw['validator'](proposal,req)
    args=dict(request_yaml=tmp_path/'request.yaml',scene_refs=[scene],capabilities=[cap],
        scene_group_id=context['scene_group_id'],store=store,out_dir=tmp_path/'plan',
        provider_config=response_config(tmp_path),approve_model=True,transport='responses',call=scripted)
    result=plan_request(**args)
    assert result['identity']['transport']=='responses' and len(calls)==1
    index=materialize_plan(store,result,tmp_path/'plan')
    row=next(x for x in index['tasks'] if x['status']=='planned')
    public_path=tmp_path/'plan'/result['operation_id']/'inputs'/row['inputs']['public-task']
    public=json.loads(public_path.read_text())
    assert public['request_id']==context['request']['request_id']
    assert set(r['id'] for k in ('goals','constraints','forbidden_shortcuts') for r in public[k])==set(
        ['request.demand',*[r['id'] for k in ('goals','constraints','forbidden_shortcuts','variation')
                           for r in context['request'].get(k,[])]])
    assert plan_request(**args)==result and len(calls)==1
    assert materialize_plan(store,result,tmp_path/'plan')==index
    public_path.chmod(0o600)  # simulate tampering as the file owner, including non-root CI
    public_path.write_text('{}')
    with pytest.raises(ValueError):materialize_plan(store,result,tmp_path/'plan')
    assert len(calls)==1


def test_failed_planner_never_reissues_paid_invocation(tmp_path):
    store,_,scene,cap,context,proposal=planning_fixture(tmp_path);calls=[]
    def broken(*a,**kw):calls.append(1);raise RuntimeError('explicit simulated model failure')
    args=dict(request_yaml=tmp_path/'request.yaml',scene_refs=[scene],capabilities=[cap],
        scene_group_id=context['scene_group_id'],store=store,out_dir=tmp_path/'plan',
        provider_config=response_config(tmp_path),approve_model=True,transport='responses',call=broken)
    with pytest.raises(RuntimeError):plan_request(**args)
    with pytest.raises(RuntimeError,match='pending/failed'):plan_request(**args)
    assert len(calls)==1


@pytest.mark.parametrize('bad_field,bad_value', [
    ('name', 'x' * 257), ('name', '   '), ('name', 'bad\x00name'),
    ('role', 'AIRBOT two-finger grasping and transport robot'),
    ('observation', 'Needed capability, with no supplied observation ID: geometry'),
    ('episode_count', 100001),
])
def test_wire_schema_rejects_same_host_invalid_values(tmp_path, bad_field, bad_value):
    from jsonschema import Draft202012Validator
    from copy import deepcopy
    from datafarm.task.planning import proposal_schema, validate_proposal
    *_, context, proposal = planning_fixture(tmp_path)
    candidate = deepcopy(proposal)
    t = candidate['tasks'][0]
    if bad_field == 'role': t['roles'][0]['role'] = bad_value
    elif bad_field == 'observation': t['needed_observations'] = [bad_value]
    else: t[bad_field] = bad_value
    assert list(Draft202012Validator(proposal_schema(context)).iter_errors(candidate))
    with pytest.raises(ValueError): validate_proposal(candidate, context)


def test_wire_schema_keeps_missing_capabilities_and_unseen_task(tmp_path):
    from jsonschema import Draft202012Validator
    from datafarm.task.planning import proposal_schema, validate_proposal
    *_, context, proposal = planning_fixture(tmp_path)
    proposal['tasks'][0]['name'] = 'Unseen manipulation'
    proposal['tasks'][0]['roles'][0]['role'] = 'new-manipulation.role'
    proposal['tasks'][0]['needed_observations'].append('geometry.new-measurement')
    Draft202012Validator(proposal_schema(context)).validate(proposal)
    assert validate_proposal(proposal, context) == proposal

def test_covered_unresolved_are_exclusive_and_capability_unknown_retained(tmp_path):
    from datafarm.task.planning import validate_proposal
    *_, context, proposal = planning_fixture(tmp_path)
    proposal['tasks'][0]['needed_observations'].append('geometry.required-but-unavailable')
    assert validate_proposal(proposal, context) == proposal
    proposal['unresolved'] = [{'requirement_id':'goal.place','reason':'No exact geometry declared'}]
    with pytest.raises(ValueError, match='already covered'): validate_proposal(proposal, context)
