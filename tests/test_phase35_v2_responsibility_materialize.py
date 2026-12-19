"""Routed public materialization preserves parent obligations and unknowns."""
from copy import deepcopy
import pytest
from b_contract_fixtures import planning_fixture
from datafarm.entry.task_plan import plan_request, materialize_routed_plan
from datafarm.entry.phase35 import route_responsibilities


def data(tmp_path, actor_missing=False):
    store,_,scene,cap,c,p=planning_fixture(tmp_path)
    p['tasks'][0]['needed_apis'].append('record.continuous')
    if actor_missing:p['tasks'][0]['needed_observations'].append('missing.geometry')
    config={'work_root':str(tmp_path/'provider'),'base_url':'https://example.invalid/v1',
        'api_key_env':'PRIVATE_TEST','model':'fixed-test','timeout_s':1,'output_tokens':1000}
    result=plan_request(request_yaml=tmp_path/'request.yaml',scene_refs=[scene],capabilities=[cap],
        scene_group_id=c['scene_group_id'],store=store,out_dir=tmp_path/'plan',provider_config=config,
        approve_model=True,transport='responses',call=lambda req,**kw:kw['validator'](p,req))
    v={'requirements':[{'requirement_id':r,'owners':['task','host']} for r in p['tasks'][0]['requirement_ids']],
        'capabilities':[{'task_index':0,'kind':kind,'name':name,
            'owners':['host','quality'] if name=='record.continuous' else ['actor']}
            for kind,field in [('api','needed_apis'),('observation','needed_observations')]
            for name in p['tasks'][0][field]]}
    r=route_responsibilities(c,p,config=config,output=tmp_path/'route',approve_model=True,
        call=lambda req,**kw:kw['validator'](v,req))
    # Exact original proposal, not a generated new task or repaired original output.
    return store,result,r,p


def test_outer_obligation_not_fake_actor_call_or_collection_permission(tmp_path):
    store,result,r,p=data(tmp_path);original=store.load(__import__('datafarm.kernel.artifacts',fromlist=['ArtifactRef']).ArtifactRef.from_dict(result['table_ref']))
    out=materialize_routed_plan(store,result,r,p,tmp_path/'routed')
    row=out['tasks'][0]
    assert row['status']=='dev_inputs_ready' and row['original_status']=='needs_capability'
    assert row['outer_missing'][0]['name']=='record.continuous' and out['collection_authorized'] is False
    ref=__import__('datafarm.kernel.artifacts',fromlist=['ArtifactRef']).ArtifactRef.from_dict(row['public_task_ref'])
    public=store.load(ref)
    assert 'record.continuous' not in public['api'] and len(public['goals'])==2
    assert materialize_routed_plan(store,result,r,p,tmp_path/'routed')==out
    assert store.load(__import__('datafarm.kernel.artifacts',fromlist=['ArtifactRef']).ArtifactRef.from_dict(result['table_ref']))==original


def test_true_actor_missing_blocks_public_input(tmp_path):
    store,result,r,p=data(tmp_path,True);out=materialize_routed_plan(store,result,r,p,tmp_path/'routed')
    row=out['tasks'][0]
    assert row['status']=='needs_actor_capability' and 'public_task_ref' not in row
    assert row['actor_missing'][0]['name']=='missing.geometry' and len(row['outer_missing'])==1


def test_changed_responsibility_source_cannot_rebind_original_task(tmp_path):
    store,result,r,p=data(tmp_path);p['tasks'][0]['name']='changed'
    with pytest.raises(ValueError,match='context differs'):
        materialize_routed_plan(store,result,r,p,tmp_path/'routed')


@pytest.mark.parametrize("field",["requirement_owners","semantic_review","collection_authorized"])
def test_routed_parent_truth_cannot_be_forged(tmp_path,field):
    store,result,r,p=data(tmp_path)
    if field=="requirement_owners":r[field][0]["owners"]=["quality"]
    elif field=="semantic_review":r[field]="verified"
    else:r[field]=True
    with pytest.raises(ValueError,match="verification status differs"):
        materialize_routed_plan(store,result,r,p,tmp_path/"routed")
