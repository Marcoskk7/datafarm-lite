"""Self-contained offline composition regressions; no task assets or model calls.

Synthetic fixture provider never represents independent/model execution evidence.
"""
from copy import deepcopy
import json
import pytest
from datafarm.judge import compiler as c
from datafarm.judge.protocol import build_input, sha, validate_composition, validate_composition_record
from datafarm.kernel.io import sha256_json


def inputs():
    ref = lambda kind, digest='a'*64: {'kind':kind,'sha256':digest,'media_type':'application/json'}
    roles=[{'role':'object','node_id':'object.sample','frame_id':'world'}]
    goals=[{'id':'goal.sample','text':'Synthetic sample x equals zero.'}]
    graph={'scene_id':'scene.sample','nodes':[{'node_id':'object.sample'}]}
    task={'profile':'request-task/1','task_id':'task.sample','task_revision':'rev.sample','request_id':'request.sample','demand':'Synthetic sample x equals zero.','scene_id':'scene.sample','roles':roles,'stage_graph':{'stages':[],'sync':[]},'predicates':goals,'forbidden_shortcuts':[],'skill_evidence':[],'requirement_ids':['goal.sample'],'parameters':[]}
    binding={'task_id':'task.sample','task_revision':'rev.sample','node_ids':['object.sample'],'task_ref':ref('task-ir',sha256_json(task)),'scene_ref':ref('ir.scene-graph',sha256_json(graph)),'request_ref':ref('task-request'),'original_request_ref':ref('task-request-source')}
    public={'profile':'datafarm.cap.public-task/1','task_id':'task.sample','task_revision':'rev.sample','request_id':'request.sample','request_sha256':'a'*64,'scene_id':'scene.sample','name':'Synthetic regression','instruction':task['demand'],'roles':roles,'goals':goals,'constraints':[],'forbidden_shortcuts':[],'parameters':[],'api':{'observe':'Read synthetic state'},'program_contract':{'entry_point':'main','signature':'main(api)','return':'None','allowed_imports':['math'],'action_semantics':'measured readback','observation_mode':'privileged_state'},'observations':[{'id':'pose','availability':'available','unit':'m','frame_id':'world'}],'control_budgets':{'max_actions':4,'max_steps':4,'max_wall_s':30},'frame_ids':['world'],'joint_facts':[]}
    field='["state_trace","entities","object.sample","position_m"]'
    obs={'profile':'judge-episode/1','source_binding':binding,'public_task':public,'available_fields':[field],'capabilities':['pose']}
    units={'length':'m','angle':'rad','time':'s'}
    def state(step):
        return {'control_step':step,'time_s':step*.1,'units':units,'frame_id':'world','entities':{'object.sample':{'availability':'available','asset_id':'asset.sample','position_m':[0.,0.,0.],'quaternion_xyzw':[0.,0.,0.,1.],'linear_velocity_m_s':[0.,0.,0.],'angular_velocity_rad_s':[0.,0.,0.],'joints':[],'links':{}}},'robot':{'joint_names':['sample_joint'],'q':[0.],'dq':[0.]},'contacts':{'control_step':step,'sampling':'cycle_end_snapshot','availability':'available','coverage':'complete','rows':[]}}
    states=[state(0),state(1)]
    ep={'schema_version':'judge-episode/1','task_id':'task.sample','task_revision':'rev.sample','scene_ref':binding['scene_ref'],'node_ids':binding['node_ids'],'units':units,'frame_id':'world','control_dt_s':.1,'state_trace':states,'actions':[{'control_step':0,'requested_joint_targets':{},'applied_joint_targets':{},'application':'actuator_readback','command':'fixture'}],'contacts':[s['contacts'] for s in states],'events':[],'termination':{'status':'completed','reason_code':'synthetic_fixture','trace_complete':True}}
    bad=deepcopy(ep);bad['state_trace'][-1]['entities']['object.sample']['position_m'][0]=1.
    cases=[{'id':'positive','episode':ep,'expected_outcome':'success','violates':[]},{'id':'negative','episode':bad,'expected_outcome':'failure','violates':['sample']}]
    candidate={'source':"def evaluate(episode, task_contract, scene_metadata):\n    return result({'sample': episode['state_trace'][-1]['entities']['object.sample']['position_m'][0] == 0}, {}, 'synthetic_fixture')",'conditions':[{'id':'sample','requirement_ids':['goal.sample'],'description':'Synthetic predicate','measurement':'Measured synthetic x equals zero','unit':'bool','threshold_ids':[],'evidence_fields':[field]}],'thresholds':[],'required_capabilities':['pose'],'missing_inputs':[]}
    runtime={'scene_id':graph['scene_id'],'source_graph':deepcopy(graph),'source_scene_graph_sha256':sha256_json(graph),'host_numeric_policy':{'algorithm':'synthetic-policy','limit':1},'geometry_trust':{'policy_id':'geometry.sample','source_episode_sha256':None},'hard_attestation':{'policy_id':'safety.sample','source_episode_sha256':None,'hard_results':None,'executed_substep_count':0},'trusted_geometry_samples':None}
    return build_input(task,graph,obs,cases),candidate,runtime


class OfflineFixture:
    fingerprint='offline-composition-regression'
    def __init__(self,candidate,cases):
        self.candidate=candidate;self.cases=cases;self.calls=[]
    def complete(self,role,payload):
        self.calls.append((role,deepcopy(payload)))
        if role=='judge_author':value=deepcopy(self.candidate)
        else:
            value={'verdict':'pass','issues':[],'condition_checks':[{'condition_id':'sample','faithful':True,'thresholds_supported':True,'observables_sufficient':True,'reason':'Synthetic protocol regression, not physical acceptance.'}],'independent_cases':[{'id':'review-'+x['id'],'episode_json':json.dumps(x['episode']),'scene_json':None,'expected_outcome':x['expected_outcome'],'violates':x['violates']} for x in self.cases]}
        return value,{'kind':'scripted_fixture','role':role,'receipt':{'sessions':['offline-'+role]}}


@pytest.fixture(scope='module')
def bundles(tmp_path_factory):
    root=tmp_path_factory.mktemp('composition-regression')
    i,candidate,runtime=inputs();out={}
    for mode in ('legacy','composition'):
        provider=OfflineFixture(candidate,i['development_cases']);work=root/mode
        result=c.JudgeCompiler(provider,max_candidates=1).build(i,work,runtime_scene=runtime if mode=='composition' else None)
        assert result['status']=='frozen' and result['ready_for_cap'] is False
        out[mode]=(result,provider,work)
    return i,candidate,runtime,out


@pytest.mark.parametrize('mode',['legacy','composition'])
def test_real_roundtrip_and_fixture_not_production(bundles,mode):
    i,_,runtime,out=bundles;result,provider,_=out[mode];bundle=result['bundle'];anchor=result['freeze_ref']['sha256']
    contract=c.verify_bundle(bundle,anchor,allow_fixture=True)
    assert contract['ready_for_cap'] is False
    assert contract['source_binding']==i['observations']['source_binding']
    assert contract['scene_sha256']==sha(runtime if mode=='composition' else i['scene'])
    for case in i['development_cases']:
        assert c.evaluate_bundle(bundle,case['episode'],anchor,allow_fixture=True)['outcome']==case['expected_outcome']
    with pytest.raises(ValueError):c.verify_bundle(bundle,anchor)
    if mode=='composition':
        assert {role for role,_ in provider.calls}=={'judge_author','judge_reviewer'}
        assert all(p['inputs']['scene_composition']['runtime_scene']==runtime for _,p in provider.calls)
    else:assert all('scene_composition' not in p['inputs'] for _,p in provider.calls)


@pytest.mark.parametrize('target',['scene.json','task-contract.json','composition.json'])
def test_frozen_mutations_rejected(bundles,target):
    from pathlib import Path
    result=bundles[3]['composition'][0];path=Path(result['bundle'])/target;raw=path.read_bytes()
    try:
        obj=json.loads(raw)
        if target=='scene.json':obj['host_numeric_policy']['limit']=2
        elif target=='task-contract.json':obj['scene_sha256']='0'*64
        else:obj['runtime_scene_sha256']='0'*64
        path.write_text(json.dumps(obj))
        with pytest.raises(ValueError):c.verify_bundle(result['bundle'],result['freeze_ref']['sha256'],allow_fixture=True)
    finally:path.write_bytes(raw)
    c.verify_bundle(result['bundle'],result['freeze_ref']['sha256'],allow_fixture=True)


@pytest.mark.parametrize('target',['policy','header','episode'])
def test_runtime_host_mutations_rejected(bundles,target):
    i,_,runtime,out=bundles;result=out['composition'][0];episode=i['development_cases'][0]['episode'];host=deepcopy(runtime)
    for key in ('geometry_trust','hard_attestation'):host[key]['source_episode_sha256']=sha(episode)
    assert c.evaluate_bundle(result['bundle'],episode,result['freeze_ref']['sha256'],allow_fixture=True,host_scene=host)['outcome']=='success'
    if target=='policy':host['host_numeric_policy']['limit']=2
    elif target=='header':host['geometry_trust']['policy_id']='changed'
    else:host['hard_attestation']['source_episode_sha256']='0'*64
    with pytest.raises(ValueError):c.evaluate_bundle(result['bundle'],episode,result['freeze_ref']['sha256'],allow_fixture=True,host_scene=host)


@pytest.mark.parametrize('target',['source_graph','source_pin','header','initial_measurements'])
def test_preprovider_rejects_invalid_composition(tmp_path,target):
    i,candidate,runtime=inputs();provider=OfflineFixture(candidate,i['development_cases'])
    if target=='source_graph':runtime['source_graph']['scene_id']='changed'
    elif target=='source_pin':runtime['source_scene_graph_sha256']='0'*64
    elif target=='header':runtime['hard_attestation']['source_episode_sha256']='0'*64
    else:runtime['trusted_geometry_samples']=[{}]
    with pytest.raises(ValueError):c.JudgeCompiler(provider).build(i,tmp_path/'reject',runtime_scene=runtime)
    assert not provider.calls and not (tmp_path/'reject').exists()


def test_resume_policy_mutation_rejected_before_provider(bundles):
    i,candidate,runtime,out=bundles;runtime=deepcopy(runtime);runtime['host_numeric_policy']['limit']=2
    provider=OfflineFixture(candidate,i['development_cases'])
    with pytest.raises(ValueError):c.JudgeCompiler(provider,max_candidates=1).build(i,out['composition'][2],runtime_scene=runtime)
    assert not provider.calls


def test_composition_record_version_and_digest():
    i,_,runtime=inputs();record=validate_composition(i,runtime)
    for key in ('schema_version','runtime_scene_sha256','graph_sha256'):
        changed=deepcopy(record);changed[key]='unknown'
        with pytest.raises(ValueError):validate_composition_record(i,changed)


def test_baseline_count_cannot_be_boolean(tmp_path):
    i, candidate, runtime = inputs()
    runtime['hard_attestation']['executed_substep_count'] = False
    provider = OfflineFixture(candidate, i['development_cases'])
    with pytest.raises(ValueError, match='baseline contains episode measurements'):
        c.JudgeCompiler(provider).build(i, tmp_path / 'reject-bool', runtime_scene=runtime)
    assert not provider.calls
