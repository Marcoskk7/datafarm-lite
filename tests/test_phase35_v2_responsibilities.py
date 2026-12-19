"""Outer responsibility compilation; scripted model not real autonomy."""
from copy import deepcopy
import pytest
from b_contract_fixtures import planning_fixture
from datafarm.entry.phase35 import responsibility_schema, validate_responsibilities, route_responsibilities, capability_obligations
from datafarm.kernel.io import sha256_json


def fixture(tmp_path):
    *_,context,proposal=planning_fixture(tmp_path)
    raw={'requirements':[{'requirement_id':r,'owners':['task','host']} for r in proposal['tasks'][0]['requirement_ids']],
        'capabilities':[{'task_index':0,'kind':kind,'name':name,'owners':['actor']} for kind,field in
            [('api','needed_apis'),('observation','needed_observations')] for name in proposal['tasks'][0][field]]}
    return context,proposal,raw


def test_new_task_names_do_not_select_policies_and_parents_remain(tmp_path):
    from jsonschema import Draft202012Validator
    c,p,v=fixture(tmp_path);p['tasks'][0]['name']='never seen task'
    Draft202012Validator(responsibility_schema(c,p)).validate(v)
    assert validate_responsibilities(v,{'planning':c,'proposal':p})==v


@pytest.mark.parametrize('bad',['drop','duplicate','invent','owners','capability','index','claim'])
def test_responsibility_rejects_source_loss_or_success_claim(tmp_path,bad):
    c,p,v=fixture(tmp_path)
    if bad=='drop':v['requirements'].pop()
    elif bad=='duplicate':v['requirements'][1]=deepcopy(v['requirements'][0])
    elif bad=='invent':v['requirements'][0]['requirement_id']='invented'
    elif bad=='owners':v['requirements'][0]['owners']=['actor']
    elif bad=='capability':v['capabilities'][0]['name']='robot.fake'
    elif bad=='index':v['capabilities'][0]['task_index']=True
    else:v['capabilities'][0]['status']='verified'
    with pytest.raises(ValueError):validate_responsibilities(v,{'planning':c,'proposal':p})


def test_recording_not_actor_api_but_outer_missing_preserved(tmp_path):
    c,p,v=fixture(tmp_path);p['tasks'][0]['needed_apis'].append('record.continuous')
    v['capabilities'].append({'task_index':0,'kind':'api','name':'record.continuous','owners':['host','quality']})
    from datafarm.entry.phase35 import requirement_owners
    r={'proposal':v,'source_proposal_sha256':sha256_json(p),
       'requirement_owners':requirement_owners(c['request'],{x['requirement_id']:x['owners'] for x in v['requirements']}),
       'semantic_review':'unverified','collection_authorized':False}
    out=capability_obligations(c,p,r)
    assert out['capabilities'][-1]['status']=='missing' and out['capabilities'][-1]['scope']=='outer'
    assert all(row['status']=='declared_available' for row in out['capabilities'][:-1])
    assert out['collection_authorized'] is False and p['tasks'][0]['needed_apis'][-1]=='record.continuous'
    r['source_proposal_sha256']='a'*64
    with pytest.raises(ValueError):capability_obligations(c,p,r)


def test_source_bound_model_receipt_retained_and_no_silent_overwrite(tmp_path):
    from datafarm.kernel.io import read_json
    c,p,v=fixture(tmp_path);calls=[]
    def port(request,**kw):calls.append(request);return kw['validator'](v,request)
    config={'work_root':str(tmp_path/'unused'),'base_url':'https://example.invalid/v1',
        'api_key_env':'PRIVATE_TEST','model':'fixed-test','timeout_s':1,'output_tokens':1000}
    args=dict(config=config,output=tmp_path/'output',approve_model=True,call=port)
    result=route_responsibilities(c,p,**args)
    assert result['collection_authorized'] is False and all(r['status']=='unverified' for r in result['requirement_owners'])
    assert route_responsibilities(c,p,**args)==result and len(calls)==2
    # Actual port deduplicates paid calls; scripted test verifies cache revalidation invoked.
    path=next((tmp_path/'output').glob('*/result.json'));raw=read_json(path);raw['collection_authorized']=True
    path.chmod(0o600)
    import json
    path.write_text(json.dumps(raw))
    with pytest.raises(ValueError):route_responsibilities(c,p,**args)
    assert len(calls)==2
