"""CPU scripted provider/public xh protocol; no live FYP or physical success claim."""
from copy import deepcopy
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from datafarm.cap.io import digest, source_digest, read_json, write_json
from datafarm.cap.library import SkillLibrary
from datafarm.expert.util import UnsafePathError
from datafarm.cap.tool_session import ToolSession, decision, raw_hash
from datafarm.adapters.agent_harness.cap_session import build_tool_session
from test_phase35_actor_protocol import ProtocolBroker, state, SKILL, store_skill

CODE='class Expert:\n    def next_plan(self, observation):\n        return None\n'
REPAIRED=CODE.replace('return None','return {"observed": True}')
CHECK='def check(episode):\n    return episode["trace"][0]["result"].get("ok") is True\n'


def task():
    return {'profile':'datafarm.cap.public-task/1','task_id':'task.one','task_revision':'v1',
        'request_id':'req.one','request_sha256':'a'*64,'scene_id':'scene.one','name':'measured home',
        'instruction':'move home','roles':[{'role':'object','node_id':'object.one','frame_id':'world'}],'goals':[{'id':'g1','text':'move home'}],
        'constraints':[],'forbidden_shortcuts':[],'parameters':[],
        'api':{'move':'move()','observe':'observe()'},
        'program_contract':{'entry_point':'Expert','signature':'next_plan(observation)',
            'return':'bounded plan or None','allowed_imports':['math'],
            'action_semantics':'requested != measured','observation_mode':'privileged_state'},
        'observations':[{'id':'pose','availability':'available','unit':'m','frame_id':'world'}],
        'control_budgets':{'max_actions':20,'max_steps':200,'max_wall_s':30},
        'frame_ids':['world'],'joint_facts':[]}


def action(tool, **args):
    return {'tool':tool,'arguments':json.dumps(args),'hypothesis':'measure actual result',
            'falsifier':'no measured response'}


def setup(tmp_path, **changes):
    broker=ProtocolBroker(tmp_path/'round'); engine=broker.engine()
    source=tmp_path/'public';source.mkdir();(source/'api.py').write_text('PUBLIC API: move observe\n')
    kwargs=dict(provider=SimpleNamespace(config={'model':'scripted'},call=None), task=task(),engine=engine,
        library=SkillLibrary(tmp_path/'skills'),config={'debug_seeds':[0],'validation_seeds':[10],
            'verification_seeds':[30],'max_probes':2,'max_model_calls':12,'max_inspections':4,
            'observation_mode':'privileged_state'},ledger_dir=tmp_path/'host-ledger',
        public_files={'api':{'root':str(source),'path':'api.py','sha256':raw_hash((source/'api.py').read_bytes())}},
        policy={'default_class':'Expert','allowed_imports':['math'],'max_bytes':24000},admit=lambda kind:None)
    kwargs.update(changes)
    return build_tool_session(**kwargs),broker,kwargs


def apply(session,tool,**args): return session.apply(action(tool,**args))


def test_public_paging_parent_diff_and_checks(tmp_path):
    s,b,_=setup(tmp_path)
    with s.locked():
        assert apply(s,'list_public',limit=1)['result']['files'][0]['file_id']=='api'
        first=apply(s,'read_public',file_id='api',limit=6)['result']
        second=apply(s,'read_public',file_id='api',offset=6,limit=100)['result']
        assert first['text']+second['text']=='PUBLIC API: move observe\n'
        v=apply(s,'write_candidate',code=CODE,parent_sha256=None,self_check=CHECK)['result']
        assert v['author']=='fyp_tool_decision' and v['parent_sha256'] is None
        assert apply(s,'read_public',file_id='candidate:'+v['sha256'],limit=100)['result']['text']==CODE
        assert apply(s,'check_candidate',sha256=v['sha256'])['result']['audit']['ok']
        assert apply(s,'patch_candidate',parent_sha256='0'*64,old='None',new='0')['status']=='rejected'
        assert apply(s,'patch_candidate',parent_sha256=v['sha256'],old='None',new='0')['status']=='rejected'
        assert apply(s,'read_public',file_id='../private')['status']=='rejected'
    assert b.attempts==0


@pytest.mark.parametrize('where',['file','directory','root','private'])
def test_no_symlink_or_private_manifest(tmp_path,where):
    s,b,kw=setup(tmp_path)
    source=tmp_path/'public'; target=tmp_path/'secret';target.write_text('PRIVATE')
    if where=='file': (source/'api.py').unlink();(source/'api.py').symlink_to(target)
    elif where=='directory': (source/'link').symlink_to(tmp_path,target_is_directory=True);kw['public_files']['api']['path']='link/secret'
    elif where=='root': (tmp_path/'alias').symlink_to(source,target_is_directory=True);kw['public_files']['api']['root']=str(tmp_path/'alias')
    else: kw['public_files']['api']['path']='Judge/answer.py'
    with pytest.raises((ValueError,OSError,UnsafePathError)): ToolSession(**kw)


@pytest.mark.parametrize('code',[CODE+'\nimport os\n',CODE.replace('return None','return actions.teleport()'),
                                  CODE.replace('return None','return open("x")'), 'def broken('])
def test_exact_ast_api_check_before_execution(tmp_path,code):
    s,b,_=setup(tmp_path)
    with s.locked():
        v=apply(s,'write_candidate',code=code,parent_sha256=None,self_check=CHECK)['result']
        assert not apply(s,'check_candidate',sha256=v['sha256'])['result']['audit']['ok']
        assert apply(s,'rollout_dev',sha256=v['sha256'])['status']=='rejected'
    assert b.attempts==0


def test_model_dynamic_tools_consume_result_repair_and_no_entry_bypass(tmp_path):
    s,b,kw=setup(tmp_path)
    contexts=[]
    # Fixture chooses next tool from actual returned state, never a production queue.
    def call(request,**params):
        contexts.append(deepcopy(request));last=request['last_tool_result'];sha=request['candidate']
        if not last: v=action('read_public',file_id='api',limit=100)
        elif last['tool']=='read_public':
            assert 'move observe' in last['result']['text']
            v=action('write_candidate',code=CODE,parent_sha256=None,self_check=CHECK)
        elif last['tool']=='write_candidate': v=action('check_candidate',sha256=sha)
        elif last['tool']=='check_candidate': v=action('rollout_dev',sha256=sha)
        elif last['tool']=='rollout_dev':
            aid=next(k for k,e in request['episodes'].items() if e['sha256']==sha)
            if len(request['source_difference']['evidence_consumed'])==0:
                v=action('inspect',episode_id=aid,event_ids=[0])
            else: v=action('resume')
        elif last['tool']=='inspect':
            assert last['result']['events'][0]['result']['reason']=='measured obstruction'
            v=action('patch_candidate',parent_sha256=sha,old='return None',new='return {"observed": True}')
        elif last['tool']=='patch_candidate': v=action('rollout_dev',sha256=sha)
        else: v=action('resume')
        return params['validator'](v,request)
    s.provider.call=call
    with patch('datafarm.cap.xh.time.sleep',b.tick): result=s.run()
    assert result['status']=='budget_exhausted' # DEV_ONLY does not falsely submit.
    saved=read_json(s.root/'state.json')['state']
    assert len(saved['versions'])==2 and saved['versions'][1]['parent_sha256']==source_digest(CODE)
    assert saved['versions'][1]['evidence_consumed'][0]['candidate_sha256']==source_digest(CODE)
    assert len(contexts)==12 and b.attempts==2
    assert len(list((s.root/'calls').glob('*/request.json')))==12
    assert not saved['submission']


def test_probe_inspect_window_promotion_dedup_and_resume(tmp_path):
    s,b,kw=setup(tmp_path)
    with s.locked(),patch('datafarm.cap.xh.time.sleep',b.tick):
        probe=apply(s,'probe',code=CODE)['result'];aid=next(iter(probe['episodes']))
        assert apply(s,'probe',code=CODE)['status']=='rejected'
        assert apply(s,'write_candidate',code=CODE,parent_sha256=None,self_check=CHECK)['status']=='rejected'
        assert apply(s,'read_window',episode_id=aid,start_step=0,end_step=1)['result']['events'][0]['api']=='move'
        assert apply(s,'inspect',episode_id='a-9999',event_ids=[0])['status']=='rejected'
        apply(s,'write_candidate',code=REPAIRED,parent_sha256=None,self_check=CHECK)
        sha=s.state['candidate'];apply(s,'rollout_dev',sha256=sha)
        assert apply(s,'rollout_dev',sha256=sha)['result']['status']=='already_executed'
        assert apply(s,'probe',code=CODE+'\n# distinct')['status']=='rejected'
    before=read_json(s.root/'state.json')['state']
    restarted=ToolSession(**kw)
    with restarted.locked():
        assert apply(restarted,'resume')['result']['candidate']==sha
        assert restarted.state['tools']==before['tools']+1
        assert apply(restarted,'submit',sha256=sha)['status']=='rejected'
    assert b.attempts==2


def test_unknown_paid_call_never_repeats_on_restart(tmp_path):
    s,b,kw=setup(tmp_path);calls=[]
    def fail(*a,**k): calls.append(1);raise TimeoutError('unsettled')
    s.provider.call=fail
    with pytest.raises(TimeoutError): s.run()
    assert read_json(s.root/'state.json')['state']['calls']==1
    restarted=ToolSession(**kw)
    with pytest.raises(RuntimeError,match='Unresolved prior call'): restarted.run()
    assert len(calls)==1


def test_resume_rejects_source_config_state_tampering_and_lock(tmp_path):
    s,b,kw=setup(tmp_path)
    with s.locked():
        with pytest.raises(BlockingIOError):
            with ToolSession(**kw).locked(): pass
    kw['max_tools']=63
    with pytest.raises(ValueError,match='changed'):
        with ToolSession(**kw).locked(): pass
    saved=read_json(s.root/'state.json');saved['state']['calls']=0; saved['state']['tools']=4
    write_json(s.root/'state.json',saved)
    with pytest.raises(ValueError,match='changed'):
        with s.locked(): pass


def test_skill_cold_hit_filtered_actual_context(tmp_path):
    s,b,kw=setup(tmp_path)
    with s.locked(): assert s.view()['skill_retrieval']['status']=='cold_start'
    # Independent task-version ledger for a separate fixture, not a runtime reset.
    store_skill(tmp_path/'skills',verification={'episodes':[{'secret':'never sent'}]})
    bad=deepcopy(SKILL);bad['requires']=['missing']
    payload={'guidance':bad};key=digest(payload)
    write_json(tmp_path/'skills'/(key+'.json'),{'schema':'datafarm.cap.skill/1','id':key,'payload':payload})
    kw['ledger_dir']=tmp_path/'other-fixture'
    with ToolSession(**kw).locked() as _:
        pass
    other=ToolSession(**kw)
    with other.locked():
        view=other.view();assert view['skills']==[{'guidance':SKILL}]
        assert view['skill_retrieval']['excluded'][0]['missing_apis']==['missing']
        assert 'never sent' not in json.dumps(view)


@pytest.mark.parametrize('value',[{'tool':'read_public'},action('read_public',file_id='api',path='/etc/passwd'),
                                  action('shell',cmd='ls'),{**action('resume'),'arguments':'{"x":1,"x":2}'}])
def test_bad_tool_envelope(value):
    with pytest.raises(ValueError): decision(value)


def test_runtime_public_symlink_rejected_without_read(tmp_path):
    s,b,kw=setup(tmp_path)
    with s.locked():
        p=tmp_path/'public/api.py';p.unlink();p.symlink_to(tmp_path/'missing')
        assert apply(s,'read_public',file_id='api')['status']=='rejected'
        assert s.state['tools']==1 and s.state['pending_tool'] is None


def test_unknown_rollout_preserves_tool_and_probe_reservation(tmp_path):
    s,b,kw=setup(tmp_path)
    s.engine.probe=lambda *a: (_ for _ in ()).throw(TimeoutError('pending stable broker ID'))
    with s.locked(),pytest.raises(TimeoutError): apply(s,'probe',code=CODE)
    saved=read_json(s.root/'state.json')['state']
    assert saved['probes']==[source_digest(CODE)] and saved['pending_tool']==1
    with pytest.raises(RuntimeError,match='Unresolved prior tool'): ToolSession(**kw).run()
    assert b.attempts==0


def test_same_inspect_not_new_repair_evidence_and_limit(tmp_path):
    s,b,_=setup(tmp_path)
    with s.locked(),patch('datafarm.cap.xh.time.sleep',b.tick):
        apply(s,'write_candidate',code=CODE,parent_sha256=None,self_check=CHECK)
        sha=s.state['candidate'];r=apply(s,'rollout_dev',sha256=sha);aid=next(iter(r['result']['episodes']))
        apply(s,'inspect',episode_id=aid,event_ids=[0])
        apply(s,'patch_candidate',parent_sha256=sha,old='return None',new='return 1')
        new=s.state['candidate']
        apply(s,'inspect',episode_id=aid,event_ids=[0])
        assert len(s.state['read_evidence'])==1
        assert apply(s,'patch_candidate',parent_sha256=new,old='return 1',new='return 2')['status']=='rejected'
        assert apply(s,'write_candidate',parent_sha256=new,code=CODE+'\n# repair',self_check=CHECK)['status']=='rejected'


def test_completed_call_crash_readback_does_not_replay_tool(tmp_path):
    s,b,kw=setup(tmp_path)
    with s.locked():
        s.state['calls']=1;s.state['pending_call']=1;s._save()
        v=action('read_public',file_id='api');folder=s.root/'calls/0001'
        write_json(folder/'request.json',{'sequence':1});write_json(folder/'decision.json',v)
        write_json(folder/'decision-binding.json',{'request_sha256':digest({'sequence':1}),'decision_sha256':digest(v)})
        s.apply(v) # simulated crash immediately after applied result before clearing pending_call
        assert s.state['tools']==1
    kw['provider'].call=lambda *a,**k: (_ for _ in ()).throw(TimeoutError('stop after recovery'))
    with pytest.raises(TimeoutError): ToolSession(**kw).run()
    assert read_json(s.root/'state.json')['state']['tools']==1




def test_formal_submit_guard_selection_and_frozen_zero_development(tmp_path):
    from datafarm.cap.tool_session import frozen_candidate
    guards=[]
    s,b,kw=setup(tmp_path,dev_only=False,submit_guard=lambda t,h:guards.append((t,h)))
    # Real xh protocol, explicit synthetic result. No physical acceptance claim.
    def tick(_):
        for path in (b.root/'broker/requests').glob('*.json'):
            body=read_json(path)
            if body['kind']=='submit':
                write_json(b.root/'broker/responses'/path.name,{'status':'accepted','request_id':body['request_id'],
                                                              'submission_id':'s-0001'})
        b.tick(_)
    # Self-check only checks the public recorded execution fact, not the formal Judge.
    check='def check(episode):\n    return episode["execution"]["expert_error"] is False\n'
    with s.locked(),patch('datafarm.cap.xh.time.sleep',tick):
        apply(s,'write_candidate',code=CODE,parent_sha256=None,self_check=check)
        sha=s.state['candidate'];apply(s,'rollout_dev',sha256=sha)
        assert apply(s,'submit',sha256=sha)['status']=='ok'
        assert guards==[(task(),sha),(task(),sha)]
    assert b.attempts==2 # debug + disjoint public selection-validation, not hidden evaluation
    checked=[]
    for _ in range(2): # same task new compatible layout, no development engine/provider
        result=frozen_candidate(ledger_dir=s.root,sha256=sha,task=task(),
                                compatible=lambda *a:checked.append(a))
        assert result['source']==CODE and result['development_calls']==0
    assert len(checked)==2 and b.attempts==2
    changed=task();changed['instruction']='different semantics'
    with pytest.raises(ValueError,match='differs'):
        frozen_candidate(ledger_dir=s.root,sha256=sha,task=changed,compatible=lambda *a:None)
    with pytest.raises(ValueError,match='layout incompatible'):
        frozen_candidate(ledger_dir=s.root,sha256=sha,task=task(),
                         compatible=lambda *a: (_ for _ in ()).throw(ValueError('layout incompatible')))


def test_new_skill_not_injected_after_session_restart(tmp_path):
    s,b,kw=setup(tmp_path)
    with s.locked(): assert s.state['skills']==[]
    store_skill(tmp_path/'skills')
    with ToolSession(**kw).locked(): pass
    other=ToolSession(**kw)
    with other.locked(): assert other.view()['skills']==[]


@pytest.mark.parametrize('args',[{'file_id':4},{'file_id':'api','offset':True},
                                  {'file_id':'api','offset':-1},{'file_id':'api','limit':13000}])
def test_public_argument_and_page_limits(tmp_path,args):
    s,b,_=setup(tmp_path)
    with s.locked():
        if args['file_id']==4:
            with pytest.raises(ValueError): s.apply(action('read_public',**args))
        else: assert s.apply(action('read_public',**args))['status']=='rejected'


def test_private_tool_evidence_not_forwarded_to_model(tmp_path):
    s,b,_=setup(tmp_path)
    with s.locked():
        s.state['last_result']={'tool':'inspect','result':{'judge_source':'NEVER_SEND'}}
        with pytest.raises(ValueError,match='Private'): s.view()


def test_empty_window_is_not_repair_evidence_and_consumes_inspection(tmp_path):
    s,b,_=setup(tmp_path)
    with s.locked(),patch('datafarm.cap.xh.time.sleep',b.tick):
        apply(s,'write_candidate',code=CODE,parent_sha256=None,self_check=CHECK)
        sha=s.state['candidate'];r=apply(s,'rollout_dev',sha256=sha);aid=next(iter(r['result']['episodes']))
        for _ in range(s.config.max_inspections):
            assert apply(s,'read_window',episode_id=aid,start_step=100,end_step=101)['result']['events']==[]
        assert not s.state['read_evidence']
        assert apply(s,'inspect',episode_id=aid,event_ids=[0])['status']=='rejected'
        assert apply(s,'patch_candidate',parent_sha256=sha,old='None',new='2')['status']=='rejected'


def test_budget_admission_denial_before_side_effect(tmp_path):
    def deny(kind): raise RuntimeError('original whole-task budget denied')
    s,b,_=setup(tmp_path,admit=deny)
    with s.locked():
        with pytest.raises(RuntimeError,match='budget denied'): apply(s,'probe',code=CODE)
        assert s.state['tools']==0 and s.state['probes']==[]
    with pytest.raises(RuntimeError,match='budget denied'): s.run()
    assert read_json(s.root/'state.json')['state']['calls']==0


def test_model_context_binding_and_explicit_no_h_decide(tmp_path):
    s,b,_=setup(tmp_path)
    s.provider.decide=lambda *a:pytest.fail('H decide must not run')
    s.provider.call=lambda request,**kw: action('resume')
    s.config=__import__('dataclasses').replace(s.config,max_model_calls=1)
    # New fixture instance/config binding, no restart budget reset.
    s.binding['config']=__import__('dataclasses').asdict(s.config);s.binding_sha=digest(s.binding)
    assert s.run()['status']=='budget_exhausted'
    bound=read_json(s.root/'calls/0001/context-binding.json')
    assert bound['request_sha256']==digest(read_json(s.root/'calls/0001/request.json'))
    assert 'Choose exactly ONE tool' in bound['system']


def test_static_ast_error_has_source_bound_repair_evidence_without_rollout(tmp_path):
    s,b,_=setup(tmp_path)
    with s.locked():
        broken=CODE.replace('return None','return actions.teleport()')
        apply(s,'write_candidate',code=broken,parent_sha256=None,self_check=CHECK)
        sha=s.state['candidate'];r=apply(s,'check_candidate',sha256=sha)
        assert r['result']['audit']['ok'] is False
        assert s.view()['last_tool_result']['result']['audit']['violations'][-1]['rule']=='api'
        assert s.state['read_evidence']==[{'candidate_sha256':sha,'kind':'static_check',
                                         'digest':digest(r['result']['audit'])}]
        assert apply(s,'patch_candidate',parent_sha256=sha,old='actions.teleport()',new='None')['status']=='ok'
        new=s.state['candidate']
        assert apply(s,'patch_candidate',parent_sha256=new,old='None',new='0')['status']=='rejected'
    assert b.attempts==0


def test_json_config_bridge_uses_existing_ports_without_launch(tmp_path):
    from datafarm.adapters.agent_harness.cap_session import build_tool_session_from_config
    original,b,kw=setup(tmp_path)
    kw['provider'].call=lambda *a,**k:pytest.fail('factory cannot call model')
    config={'search':kw['config'],'ledger_dir':str(kw['ledger_dir']),
            'public_files':kw['public_files'],'max_tools':8,'wall_s':40}
    ports={k:kw[k] for k in ('provider','task','engine','library','policy','admit')}
    session=build_tool_session_from_config(config,**ports)
    assert session.provider is kw['provider'] and session.engine is kw['engine']
    assert session.dev_only is True and session.native is True
    assert session.max_tools==8 and session.wall_s==40 and b.attempts==0
    assert not (session.root/'state.json').exists()
    with session.locked():
        assert apply(session,'submit',sha256='f'*64)['status']=='rejected'


@pytest.mark.parametrize('change',['override','relative','missing','search','provider'])
def test_json_bridge_refuses_unsafe_or_implicit_config(tmp_path,change):
    from datafarm.adapters.agent_harness.cap_session import build_tool_session_from_config
    s,b,kw=setup(tmp_path)
    config={'search':kw['config'],'ledger_dir':str(kw['ledger_dir']),'public_files':kw['public_files']}
    kw['provider'].call=lambda *a,**k:pytest.fail('no paid call')
    ports={k:kw[k] for k in ('provider','task','engine','library','policy','admit')}
    if change=='override': config['isolation']='none'
    if change=='relative': config['ledger_dir']='relative'
    if change=='missing': del config['search']
    if change=='search': config['search']=[]
    if change=='provider': ports['provider']=SimpleNamespace(config={},decide=lambda *a:None)
    with pytest.raises(ValueError): build_tool_session_from_config(config,**ports)
    assert b.attempts==0


def test_no_judge_proot_gate_still_rejects_even_with_dev_outcome():
    from datafarm.expert.adapter import validate_proot_rollout
    from datafarm.expert.util import ConfigError
    from datafarm.expert.rollout import dev_outcome_file
    options={'--factory':'/public/factory.py','--factory-sha256':'b'*64,'--config':'/public/runtime.json',
        '--config-sha256':'a'*64,'--expert':'{run_dir}/expert_snapshot.py:Expert','--seed':'{seed}',
        '--attempt-id':'{attempt_id}','--output':'{run_dir}/native-parent/native'}
    raw={'isolation':{'rollout':{'mode':'proot','acknowledge_weak_isolation':True}},
        'rollout':{'trusted_scene':{'entry':'datafarm.entry.scene_job','configuration_sha256':'a'*64,
            'factory_sha256':'b'*64},'sim':{'argv':['/public/python','-m','datafarm.entry.scene_job',
            *[v for pair in options.items() for v in pair]]},'dev_outcome':{'file':'execution.json'}},'verifier':{}}
    assert dev_outcome_file(raw['rollout'],'dev')=='execution.json'
    with pytest.raises(ConfigError,match='independently frozen structured Judge'): validate_proot_rollout(raw)


def test_explicit_author_instruction_port_appends_and_reaches_later_call(tmp_path):
    s,b,kw=setup(tmp_path)
    from dataclasses import replace
    s.config=replace(s.config,max_model_calls=2)
    s.binding['config']['max_model_calls']=2;s.binding_sha=digest(s.binding)
    original='PUBLIC FIRST: preserve task truth, same request, two repairs only.'
    later='PUBLIC CONTINUE: model calls left one; inspect own development only.'
    s.bind_author_instructions(original,session_index=1,backend_source_sha256='b'*64)
    contexts=[];systems=[]
    def call(request,**params):
        contexts.append(deepcopy(request));systems.append(params['system'])
        if len(contexts)==1:
            s.bind_author_instructions(later,session_index=2,backend_source_sha256='b'*64)
        return action('resume')
    s.provider.call=call;result=s.run()
    assert result['status']=='budget_exhausted' and result['calls']==2
    assert contexts[0]['author_session_index']==1 and contexts[1]['author_session_index']==2
    assert original in systems[0] and later not in systems[0]
    assert original in systems[1] and later in systems[1]
    assert len(s._author_snapshots())==2 and s.state['calls']==2
    assert read_json(s.root/'calls/0001/context-binding.json')['system']==systems[0]
    assert read_json(s.root/'calls/0002/context-binding.json')['system']==systems[1]
    before=(s.root/'author-instructions/000001.json').read_bytes()
    with pytest.raises(ValueError,match='changed prompt/source'):
        s.bind_author_instructions(original+'changed',session_index=1,backend_source_sha256='b'*64)
    assert (s.root/'author-instructions/000001.json').read_bytes()==before


def test_author_instruction_aggregate_budget_refuses_without_truncating_history(tmp_path):
    s,b,kw=setup(tmp_path)
    s.bind_author_instructions('a'*60000,session_index=1,backend_source_sha256='b'*64)
    first=(s.root/'author-instructions/000001.json').read_bytes()
    with pytest.raises(ValueError,match='history exceeds budget'):
        s.bind_author_instructions('b'*50000,session_index=2,backend_source_sha256='b'*64)
    assert (s.root/'author-instructions/000001.json').read_bytes()==first
    assert not (s.root/'author-instructions/000002.json').exists()
    assert not (s.root/'state.json').exists()


NATIVE_CODE='class Expert:\n    def run(self, actions):\n        actions.observe()\n        actions.move_tcp({})\n'


def native_check_session(tmp_path,api,*,native=True):
    public=task();public['api']=api
    s,b,kw=setup(tmp_path,task=public,native=native)
    return s,b


def test_native_robot_capability_matches_existing_scene_actions(tmp_path):
    s,b=native_check_session(tmp_path,{'robot.observe':'measured state','robot.move_tcp':'bounded TCP'})
    report=s._check(NATIVE_CODE)
    assert report['ok'],report
    assert b.attempts==0


@pytest.mark.parametrize('method',['observe','observe_with_budget','capabilities','report_budget_rejection',
                                   'move_tcp','move_gripper','project_target'])
def test_native_mapping_only_declared_robot_method(tmp_path,method):
    s,b=native_check_session(tmp_path,{'robot.'+method:'declared SceneActions operation'})
    code='class Expert:\n    def run(self, actions):\n        actions.'+method+'()\n'
    assert s._check(code)['ok']
    # A plain key must not accidentally grant a native robot operation.
    s.task['api']={method:'legacy only'}
    assert any(v['rule']=='api' for v in s._check(code)['violations'])
    assert b.attempts==0


@pytest.mark.parametrize('method',['teleport','state','raw_state','reset','step','request'])
def test_native_unknown_raw_state_reset_and_ipc_not_authorized_even_if_declared(tmp_path,method):
    s,b=native_check_session(tmp_path,{'robot.'+method:'not a public SceneActions method'})
    code='class Expert:\n    def run(self, actions):\n        actions.'+method+'()\n'
    report=s._check(code)
    assert not report['ok'] and any(v['rule']=='api' for v in report['violations'])
    assert b.attempts==0


@pytest.mark.parametrize('native,api,ok',[
    (False,{'observe':'legacy measured','move_tcp':'legacy TCP'},True),
    (False,{'robot.observe':'native measured','robot.move_tcp':'native TCP'},False),
    (True,{'observe':'legacy measured','move_tcp':'legacy TCP'},False),
])
def test_native_vs_legacy_direct_api_key_contract_unchanged(tmp_path,native,api,ok):
    s,b=native_check_session(tmp_path,api,native=native)
    assert s._check(NATIVE_CODE)['ok'] is ok and b.attempts==0


@pytest.mark.parametrize('code',[
    NATIVE_CODE+'\nimport os\n',
    NATIVE_CODE.replace('actions.observe()','actions.__dict__'),
    NATIVE_CODE.replace('actions.observe()','open("private")'),
    NATIVE_CODE.replace('actions.observe()','yield 1'),
])
def test_native_mapping_does_not_relax_original_ast(tmp_path,code):
    s,b=native_check_session(tmp_path,{'robot.observe':'measured','robot.move_tcp':'TCP'})
    assert not s._check(code)['ok'] and b.attempts==0


@pytest.mark.parametrize('attribute',['state','raw_state','reset','step','request','teleport'])
def test_native_private_state_or_alias_access_is_not_an_action_capability(tmp_path,attribute):
    s,b=native_check_session(tmp_path,{'robot.'+attribute:'not authorized'})
    code='class Expert:\n    def run(self, actions):\n        value = actions.'+attribute+'\n'
    assert any(v['rule']=='api' for v in s._check(code)['violations'])
    assert b.attempts==0


def test_native_method_list_matches_actual_worker_public_methods(tmp_path):
    import ast
    from datafarm.adapters.agent_harness import scene_worker
    tree=ast.parse(Path(scene_worker.__file__).read_text())
    cls=next(n for n in ast.walk(tree) if isinstance(n,ast.ClassDef) and n.name=='Actions')
    methods={n.name for n in cls.body if isinstance(n,ast.FunctionDef)}-{'request'}
    expected={'observe','observe_with_budget','capabilities','report_budget_rejection',
              'move_tcp','move_gripper','project_target'}
    assert methods==expected
    s,b=native_check_session(tmp_path,{'robot.'+name:'existing' for name in methods})
    code='class Expert:\n    def run(self, actions):\n'+''.join('        actions.'+name+'()\n' for name in sorted(methods))
    assert s._check(code)['ok'] and b.attempts==0


def test_legacy_attribute_access_still_uses_original_call_only_check(tmp_path):
    s,b=native_check_session(tmp_path,{'observe':'legacy'},native=False)
    code='class Expert:\n    def run(self, actions):\n        value = actions.state\n        actions.observe()\n'
    assert s._check(code)['ok'] and b.attempts==0
