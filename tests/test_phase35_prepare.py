"""Software fixtures only. No external model calls or simulator rollouts."""
import json
from pathlib import Path
from types import SimpleNamespace
import pytest

from b_contract_fixtures import planning_fixture
from datafarm.entry import phase35_prepare as batch, phase35_actor, phase35, scene_job
from datafarm.expert.util import ConfigError
from datafarm.expert.adapter import TaskAdapter, write_holdout_seeds, HoldoutSeed
from datafarm.expert.rollout import AttemptSpec, build_job_script
from datafarm.kernel.io import read_json, sha256_file
from test_phase35_v2_routing import config


@pytest.fixture
def setup(tmp_path, monkeypatch):
    work = tmp_path/'work'
    work.mkdir()
    store, _, scene, cap, context, p = planning_fixture(work)
    for name in ('layout','prepared.json','runtime','check'):
        (work/name).write_text(json.dumps({'scene_graph':scene} if name=='check' else {}))
    (work/'skills').mkdir()
    write_holdout_seeds(work/'holdout.json', [HoldoutSeed(98765432,'test')], note='software')
    host=SimpleNamespace(control_step=0,step_attempts=0,service=SimpleNamespace(calls=0))
    monkeypatch.setattr('datafarm.entry.phase35_grounding.checked_factory',
                        lambda *args:(lambda:host,{}, {'scene_graph':scene}))
    monkeypatch.setattr('datafarm.entry.scene_rollout.SceneActions',lambda *args:None)
    monkeypatch.setattr('datafarm.task.capabilities.native_from_host',lambda *args,**kw:cap)
    p['tasks'][0]['needed_apis'].append('record.continuous')
    calls = []
    def planner(req, **kw):
        calls.append('plan')
        return kw['validator'](p,req)
    def route(req, **kw):
        task = p['tasks'][0]
        v={'requirements':[{'requirement_id':r,'owners':['task','host']} for r in task['requirement_ids']],
           'capabilities':[{'task_index':0,'kind':kind,'name':name,
                'owners':['host'] if name=='record.continuous' else ['actor']}
                for kind,field in [('api','needed_apis'),('observation','needed_observations')]
                for name in task[field]]}
        return kw['validator'](v,req)
    profile=dict(work=str(work),layout=str(work/'layout'),native_config=str(work/'runtime'),
        scene_check_by_seed={str(i):str(work/'check') for i in (1,2,3)},family='test',
        control_budgets=cap['control_budgets'], library=str(work/'skills'),
        expert_runtime=dict(mode='process',acknowledge_weak_isolation=True),
        expert_budget=dict(max_calls=20, timeout_s=30),
        provider=dict(work_root=str(tmp_path/'provider'),base_url='https://example.invalid/v1',
                      api_key_env='NO_KEY',model='scripted',output_tokens=1000),
        budgets=dict(wall_per_session_s=60,total_wall_s=600,max_counted_rollouts=6,
                     max_concurrent_rollouts=1,max_sessions=3),
        holdout=dict(seeds_file=str(work/'holdout.json'),targets='all',max_targets=1),
        search=dict(debug_seeds=[1],validation_seeds=[2],verification_seeds=[3],
                    observation_mode='privileged_state'))
    def run(approve=True):
        return batch.prepare(work/'request.yaml',profile,tmp_path/'generated',
                             approve_model=approve,planner=planner,router=route)
    return run,profile,calls


def test_generated_round(setup):
    run, profile, calls = setup
    result = run()
    assert run(False)==result and calls==['plan']
    item, = result['tasks']
    assert item['outer_missing'][0]['status']=='pending' and not item['collection_authorized']
    argv=item['actor_argv']
    assert '--require-dev-only' in argv and '--approve-agent-spend' not in argv
    adapter=TaskAdapter.load(Path(argv[argv.index('--adapter')+1]))
    path=Path(argv[argv.index('--round-dir')+1])
    assert '--prepare' not in argv
    spec = AttemptSpec('a-1','dev',1,'Expert',path/'rollouts'/'a-1','trial')
    assert 'datafarm.entry.scene_job' in build_job_script(adapter,spec,masked=[])
    spec.purpose = 'holdout'
    with pytest.raises(ConfigError,match='DEV_ONLY'):
        build_job_script(adapter,spec,masked=[])
    cfg=read_json(argv[argv.index('--config')+1])
    runner=phase35_actor.build_runner(cfg, round_dir=path,adapter_path=adapter.path)
    assert runner.agent_backend.dev_only and runner.adapter.rollout['dev_only']
    assert not set(cfg['tools']['public_files']) - {'public-task','scene-geometry'}
    assert 'judge_bundle' not in adapter.verifier


def test_refuse_without_approval(setup):
    run, _, calls=setup
    with pytest.raises(ValueError,match='approval'):
        run(False)
    assert not calls


def test_judge_rejects_wrong_sources(setup,tmp_path):
    run,profile,_=setup
    path=run()['tasks'][0]['judge_packet']
    with pytest.raises(ValueError,match='measured'):
        batch.judge(path,None)
    Path(profile['native_config']).write_text('{"different":true}')
    with pytest.raises(ValueError,match='binding changed'):
        batch.judge(path,None)


def test_frozen_collection_rejects_dev_before_factory(setup,tmp_path):
    run,_,_=setup
    item=run()['tasks'][0]
    deployment=Path(item['judge_packet']).with_name('deployment.json')
    factory=Path(scene_job.__file__)
    stages=phase35.routed_config(config(['collect','evaluate','quality','export']),'collect').stages
    assert '--require-frozen' in stages[0].command
    with pytest.raises(SystemExit,match='2'):
        scene_job.main(['--factory',str(factory),'--factory-sha256',sha256_file(factory),
            '--config',str(deployment),'--config-sha256',sha256_file(deployment),'--require-frozen',
            '--output',str(tmp_path/'out'),'--expert','unused','--seed','1','--attempt-id','attempt'])
    with pytest.raises(ValueError,match='Separate'):
        phase35.routed_config(config(['task-plan','grounding','judge','expert','holdout','collect']),'develop')


def test_real_judge_composition_from_same_store(setup, tmp_path):
    from test_judge_composition import inputs
    run, _, _ = setup
    path = run()['tasks'][0]['judge_packet']
    packet = read_json(path)
    store = batch.ArtifactStore(packet['store'])
    binding = packet['binding']
    scene = store.load(batch.ArtifactRef.from_dict(binding['scene_ref']))
    public = store.load(batch.ArtifactRef.from_dict(packet['public_task_ref']))
    fixture = inputs()[0]
    state = fixture['development_cases'][0]['episode']['state_trace'][0]
    entity = state['entities']['object.sample']
    state['entities'] = {n['node_id']:dict(entity,asset_id=n['asset_id']) for n in scene['nodes']}
    obs = dict(profile='judge-episode/1', source_binding=binding, public_task=public,
               available_fields=['["state_trace","time_s"]'],capabilities=['pose'])
    args = {k:batch._write(tmp_path,k,v) for k,v in dict(observations=obs,initial_state=state,cases=[]).items()}
    result = batch.judge(path, **args)
    assert result['status']=='inputs_validated' and not result['frozen']
    assert result['build_prefix'].count('--store')==1
    from datafarm.expert.episode import EpisodeRecorder
    from datafarm.kernel.io import utc_now
    recorder = EpisodeRecorder(dict(**binding, episode_id='fixture', attempt_id='dev1',
        runtime_ref=scene['runtime_profile'], expert_ref=store.put_json('expert',{}).to_dict(),
        source_sha256={'fixture':'a'*64}, asset_refs=[a['record'] for a in scene['assets']],
        control_dt_s=0.1), max_steps=10, max_bytes=1000000)
    recorder.initial(state)
    payload=recorder.finish('completed','fixture')
    ref=store.put_document(recorder.document(payload,created_at=utc_now()))
    refpath=batch._write(tmp_path,'episode-ref',dict(episode_ref=ref.to_dict()))
    derived=batch.judge(path,args['cases'],episode=refpath)
    assert derived['status']=='inputs_validated' and not derived['collection_authorized']
    obs['source_binding']['task_id']='different'
    Path(args['observations']).write_text(json.dumps(obs))
    with pytest.raises(ValueError,match='Cross-task'):
        batch.judge(path, **args)


def test_cache_only_no_new_request(tmp_path):
    with pytest.raises(RuntimeError, match='Missing cached'):
        batch.responses.structured_call({},config=dict(work_root=str(tmp_path),model='fixture',
            api_key_env='NO_KEY',base_url='https://example.invalid',output_tokens=50),
            system='fixture',schema={'type':'object','properties':{},'additionalProperties':False,'required':[]},
            validator=lambda *args:None,role='fixture',cache_only=True)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize('key,value', [
    ('expert_runtime',{'mode':'process','acknowledge_weak_isolation':False}),
    ('scene_check_by_seed',{}), ('judge_freeze',{}), ('expert_budget',{'max_calls':1,'timeout_s':2000})])
def test_bad_profile_stops_before_spend(setup,key,value):
    run,profile,calls=setup
    profile[key]=value
    with pytest.raises(ValueError):
        run()
    assert calls==[]


def test_pinned_plan_root_miss_never_resubmits(setup,tmp_path):
    run,profile,calls=setup
    profile['plan_root']=str(tmp_path)
    with pytest.raises(ValueError,match='approval'):
        run()
    assert calls==[]


def test_reject_changed_owners(setup):
    run,_,_=setup
    path=Path(run()['tasks'][0]['judge_packet'])
    packet=read_json(path)
    packet['owners'][0]['owners']=['quality']
    path.write_text(json.dumps(packet))
    with pytest.raises(ValueError,match='Changed requirement owners'):
        batch.judge(path,None)
