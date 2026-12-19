# Actor-only CPU protocol fixtures: no paid model, physical claim or Judge.
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pytest

from b_contract_fixtures import state
from datafarm.cap.codex_provider import CodexProvider, public_request
from datafarm.cap.io import digest, read_json, source_digest, write_json
from datafarm.cap.library import SkillLibrary
from datafarm.cap.search import SearchConfig, SearchRunner
from datafarm.cap.xh import XHEngine

TASK = {'name':'move home', 'instruction':'Return to the measured home position',
        'api':{'move':'move()', 'observe':'observe()'}, 'program_contract':'public expert interface'}
SKILL = {'name':'measured home', 'failure_signature':'wrong reference frame',
         'when_to_apply':'home motion uses the wrong reference', 'repair':'read the measured home pose',
         'limitations':'only for a declared home frame', 'requires':['move','observe']}
CHECK = 'def check(episode):\n    return episode["trace"][0]["result"].get("ok") is True\n'


def decision(action='probe', **updates):
    return dict({'action':action, 'code':'micro', 'check':None, 'hypothesis':'measure response',
                 'expected_failure':'no measured displacement', 'episode_id':None, 'event_ids':[],
                 'proposal_applied_as_written':None}, **updates)


def store_skill(root, schema='datafarm.cap.skill/1', **extra):
    payload = {'guidance':deepcopy(SKILL), **extra}
    key = digest(payload)
    write_json(root/(key+'.json'), {'schema':schema,'id':key,'payload':payload})
    return payload


class ProtocolBroker:
    def __init__(self, root):
        self.root, self.attempts = root, 0
        for name in ('requests','responses','results'):
            (root/'broker'/name).mkdir(parents=True)

    def engine(self):
        return XHEngine(self.root, 'Expert', 'primitive.jsonl', timeout_s=2, poll_s=.001,
                        observation_mode='privileged_state')

    def tick(self, _):
        import json
        for path in (self.root/'broker/requests').glob('*.json'):
            request = read_json(path)
            response = self.root/'broker/responses'/path.name
            if response.exists():
                continue
            self.attempts += 1
            aid = f'a-{self.attempts:04d}'
            args = request['args']
            write_json(response, {'request_id':request['request_id'], 'status':'accepted','attempt_id':aid})
            directory = self.root/'rollouts'/aid
            directory.mkdir(parents=True)
            code = (self.root/'workspace'/args['file']).read_text()
            event = {'event':'primitive','event_id':0,'api':'move','start_step':0,'end_step':1,
                     'before':state(0),'after':state(1),
                     'result':{'ok':code.startswith('repaired'),'reason':'measured obstruction'},
                     'extra_private_metadata':'do not forward'}
            (directory/'primitive.jsonl').write_text(json.dumps(event)+'\n')
            write_json(self.root/'broker/results'/(aid+'.json'), {
                'attempt_id':aid,'seed':args['seed'],'expert_sha256':source_digest(code),
                'counted':True,'outcome_class':'executed','run_dir':str(directory),
                'fields':{'execution_status':'completed','reason_code':'EXPERT_RETURNED'}})


def test_probe_inspect_repair_consumes_guidance_and_measured_evidence(tmp_path):
    broker = ProtocolBroker(tmp_path/'round')
    store_skill(tmp_path/'skills', source_task='other task', source={'program_sha256':'f'*64},
                verification={'episodes':[{'seed':941,'phase':'verification','secret_marker':'do not send'}]})
    requests = []
    def call(request, schema, validator, **_):
        requests.append(deepcopy(request))
        assert request['skills'] == [{'guidance':SKILL}]
        assert 'secret_marker' not in str(request) and '941' not in str(request)
        if len(requests) == 1:
            assert 'probe' in schema['properties']['action']['enum']
            return validator(decision(), request)
        if len(requests) == 2:
            probe, = request['development_probes']
            assert probe['privileged_state']['final']['control_step'] == 1
            return validator(decision('inspect', code=None, episode_id=probe['episode_id'], event_ids=[0]), request)
        event = request['inspected_evidence'][0]['events'][0]
        assert event['result']['reason'] == 'measured obstruction'
        assert 'extra_private_metadata' not in event
        assert request['probes_remaining'] == request['inspections_remaining'] == 0
        return validator(decision('propose', code='repaired measured home', check=CHECK,
                                 hypothesis='consumed measured obstruction and home guidance'), request)
    config = SearchConfig(debug_seeds=(0,),validation_seeds=(10,),verification_seeds=(30,),
                          max_probes=2,max_model_calls=3,observation_mode='privileged_state')
    runner = SearchRunner(CodexProvider({},call),broker.engine(),SkillLibrary(tmp_path/'skills'),config)
    with patch('datafarm.cap.xh.time.sleep',broker.tick):
        report = runner.run(TASK,tmp_path/'run')
    assert report['provider_decisions'] == 3
    assert report['development_probes'] == report['candidates_evaluated'] == 1
    assert report['ready_for_harness_submission']
    assert broker.attempts == 3  # probe + candidate debug + validation, no skill verification.
    assert read_json(tmp_path/'run/probes/001/record.json')['status'] == 'completed'
    assert 'success' not in read_json(tmp_path/'run/probes/001/episode.json')
    assert read_json(tmp_path/'run/skill-retrieval.json')['status'] == 'retrieved'
    assert read_json(tmp_path/'run/decisions/0003/request.json') == requests[-1]
    assert (tmp_path/'run/program.py').read_text() == 'repaired measured home'


@pytest.mark.parametrize('limit,calls,actions,count', [
    (0,4,[decision()],0), (2,1,[decision()],0),
    (1,4,[decision(),decision(code='different')],1),
    (2,4,[decision(),decision()],1),
])
def test_disabled_reserved_budget_excess_and_duplicate(tmp_path,limit,calls,actions,count):
    broker = ProtocolBroker(tmp_path/'round')
    iterator = iter(actions)
    class Scripted:
        def decide(self, request):
            return next(iterator)
    runner = SearchRunner(Scripted(),broker.engine(),SkillLibrary(tmp_path/'skills'),
                          SearchConfig(max_probes=limit,max_model_calls=calls))
    with patch('datafarm.cap.xh.time.sleep',broker.tick), pytest.raises(ValueError):
        runner.run(TASK,tmp_path/'run')
    assert broker.attempts == count


@pytest.mark.parametrize('events', [[0,0], [True], [], list(range(7)), [-1]])
def test_inspect_rejects_bad_events_before_broker_read(tmp_path, events):
    broker = ProtocolBroker(tmp_path/'round')
    with pytest.raises(ValueError):
        broker.engine().inspect('a-0001', events)
    assert broker.attempts == 0


def test_restart_inspect_reads_only_prior_debug_and_does_not_resubmit(tmp_path):
    broker = ProtocolBroker(tmp_path/'round')
    with patch('datafarm.cap.xh.time.sleep',broker.tick):
        debug = broker.engine().evaluate('micro',[0],'debug')['episodes'][0]
        validation = broker.engine().evaluate('micro',[10],'validation')['episodes'][0]
    restarted = broker.engine()
    assert restarted.inspect(debug['episode_id'],[0])[0]['after']['control_step'] == 1
    assert broker.attempts == 2
    assert len(list((broker.root/'broker/requests').glob('*.json'))) == 2
    for eid in (validation['episode_id'], 'a-9999', '../a-0001'):
        with pytest.raises(ValueError):
            restarted.inspect(eid,[0])
    ref = restarted.cache/'episodes'/(debug['episode_id']+'.json')
    saved = read_json(ref)
    write_json(ref,{**saved,'seed':10})
    with pytest.raises(ValueError,match='bound'):
        restarted.inspect(debug['episode_id'],[0])


def test_restart_preserves_pending_broker_identity(tmp_path):
    broker = ProtocolBroker(tmp_path/'round')
    engine = broker.engine()
    clock = [0.0]
    def advance(_):
        clock[0] += 3
    with patch('datafarm.cap.xh.time.monotonic',lambda:clock[0]), patch('datafarm.cap.xh.time.sleep',advance):
        with pytest.raises(TimeoutError):
            engine.evaluate('micro',[0],'debug')
    ids = [p.name for p in (broker.root/'broker/requests').glob('*.json')]
    with patch('datafarm.cap.xh.time.sleep',broker.tick):
        episode = broker.engine().evaluate('micro',[0],'debug')['episodes'][0]
    assert [p.name for p in (broker.root/'broker/requests').glob('*.json')] == ids
    assert broker.attempts == 1
    assert broker.engine().inspect(episode['episode_id'],[0])


def test_probe_timeout_keeps_reservation_and_intent(tmp_path):
    class Failure:
        calls = 0
        def evaluate(self,*args):
            self.calls += 1
            raise TimeoutError('same broker request remains pending')
    engine = Failure()
    runner = SearchRunner(None,engine,None,SearchConfig(max_probes=2))
    with pytest.raises(TimeoutError):
        runner.probe(decision(),tmp_path)
    assert read_json(tmp_path/'probes/001/record.json')['status'] == 'unresolved'
    with pytest.raises(ValueError,match='Duplicate'):
        runner.probe(decision(),tmp_path)
    assert engine.calls == 1


@pytest.mark.parametrize('key', ['Judge-Source','HIDDEN_SEEDS','judge_code','provider_sessions','Api-Key'])
def test_nested_private_context_blocked_for_custom_provider(tmp_path,key):
    class MustNotCall:
        def decide(self,request):
            pytest.fail('private context reached a provider')
    runner = SearchRunner(MustNotCall(),None,None,SearchConfig(observation_mode='privileged_state'))
    with pytest.raises(ValueError,match='Private'):
        runner.ask({'role':'actor','task':TASK,'self_check':{'status':'required'},
                    'skills':[{'guidance':{key:'forbidden'}}]},tmp_path)
    assert runner.calls == 0


def test_custom_provider_cannot_mutate_caller_history(tmp_path):
    class Mutate:
        def decide(self,request):
            request['skills'][0]['guidance']['repair'] = 'forged'
            return {'action':'inspect'}
    payload = {'role':'actor','task':TASK,'skills':[{'guidance':deepcopy(SKILL)}],
               'self_check':{'status':'required'}}
    runner = SearchRunner(Mutate(),None,None,SearchConfig(observation_mode='privileged_state'))
    runner.ask(payload,tmp_path)
    assert payload['skills'][0]['guidance'] == SKILL
    assert read_json(tmp_path/'decisions/0001/request.json')['skills'] == payload['skills']


@pytest.mark.parametrize('schema', ['datafarm.cap.skill/1','datafarm.cap.skill/2'])
def test_skill_projection_supports_compat_bindings_without_episodes(tmp_path,schema):
    extra = {} if schema.endswith('/1') else dict(source_task_id='task.old',source_task_revision='revision.old',
                                                request_id='request.old',request_sha256='1'*64)
    store_skill(tmp_path,schema=schema,source_task='earlier',verification={'episodes':[{'secret':'not guidance'}]},**extra)
    library = SkillLibrary(tmp_path)
    assert library.retrieve(TASK) == [{'guidance':SKILL}]
    assert library.retrieve({**TASK,'api':{'move':'()'}}) == []
    assert library.retrieval_report['status'] == 'cold_start'
    assert library.retrieval_report['excluded'][0]['missing_apis'] == ['observe']


def test_cold_start_does_not_invent_skills(tmp_path):
    class Cold:
        def decide(self,request):
            assert request['skills'] == []
            return decision('propose',code='repaired cold start',check=CHECK)
    broker = ProtocolBroker(tmp_path/'round')
    config = SearchConfig(debug_seeds=(0,),validation_seeds=(10,),verification_seeds=(30,))
    with patch('datafarm.cap.xh.time.sleep',broker.tick):
        report = SearchRunner(Cold(),broker.engine(),SkillLibrary(tmp_path/'missing'),config).run(TASK,tmp_path/'run')
    assert report['retrieved_skills'] == 0
    assert read_json(tmp_path/'run/skill-retrieval.json')['status'] == 'cold_start'


def test_only_preproposal_actor_may_probe(tmp_path):
    class Late:
        def decide(self,request):
            if not request['top_programs']:
                return decision('propose',code='bad',check=CHECK)
            assert request['probes_remaining'] == 0
            return decision()
    broker = ProtocolBroker(tmp_path/'round')
    runner = SearchRunner(Late(),broker.engine(),SkillLibrary(tmp_path/'s'),SearchConfig(max_probes=2))
    with patch('datafarm.cap.xh.time.sleep',broker.tick),pytest.raises(ValueError,match='not authorized'):
        runner.run(TASK,tmp_path/'run')
    assert not runner.probes
    for role in ('distiller','verifier'):
        with pytest.raises(ValueError):
            public_request({'role':role,'development_probes':[],'observation_mode':'privileged_state'})


@pytest.mark.parametrize('phase,seeds', [('hidden',[0]),('debug',[True]),('debug',[0,0]),('debug',[])])
def test_invalid_engine_schedule_never_enqueues(tmp_path,phase,seeds):
    broker = ProtocolBroker(tmp_path/'round')
    with pytest.raises(ValueError):
        broker.engine().evaluate('micro',seeds,phase)
    assert not list((broker.root/'broker/requests').glob('*.json'))


@pytest.mark.parametrize('events', [[0,0], [True], list(range(7)), [0]])
def test_runner_inspect_authorization_precedes_engine(tmp_path, events):
    class Intruder:
        def decide(self, request):
            return decision('inspect',code=None,episode_id='outside-debug',event_ids=events)
    class MustNotInspect:
        def inspect(self,*args):
            pytest.fail('unauthorized inspection reached engine')
    with pytest.raises(ValueError,match='this search history'):
        SearchRunner(Intruder(),MustNotInspect(),None).program(TASK,[],[],tmp_path)


def test_last_decision_cannot_be_spent_on_inspect(tmp_path):
    class Last:
        def decide(self,request):
            assert request['inspections_remaining'] == 0
            return decision('inspect',code=None,episode_id='known',event_ids=[0])
    class MustNotInspect:
        def inspect(self,*args):
            pytest.fail('last decision inspection must not execute')
    history = [{'candidate_id':'c','code':'bad','hypothesis':'failed',
                'debug':{'success_rate':0,'score':0,'episodes':[{'episode_id':'known'}]}}]
    with pytest.raises(ValueError,match='budget'):
        SearchRunner(Last(),MustNotInspect(),None,SearchConfig(max_model_calls=1)).program(TASK,history,[],tmp_path)


def test_invalid_feedback_keeps_probe_reservation(tmp_path):
    class BadState:
        def evaluate(self,code,seeds,phase):
            return {'episodes':[{'episode_id':'bad-state','seed':seeds[0],'phase':phase,
                                 'execution':{'expert_error':False}, 'privileged_state':{}}]}
    runner = SearchRunner(None,BadState(),None,SearchConfig(max_probes=2,observation_mode='privileged_state'))
    with pytest.raises(ValueError,match='privileged'):
        runner.probe(decision(),tmp_path)
    assert len(runner.probes) == 1
    assert read_json(tmp_path/'probes/001/record.json')['status'] == 'unresolved'


def test_restart_rejects_source_result_and_trace_tampering(tmp_path):
    broker = ProtocolBroker(tmp_path/'round')
    with patch('datafarm.cap.xh.time.sleep',broker.tick):
        episode = broker.engine().evaluate('micro',[0],'debug')['episodes'][0]
    aid = episode['episode_id']
    result = broker.root/'broker/results'/(aid+'.json')
    raw = read_json(result)
    write_json(result,{**raw,'seed':999})
    with pytest.raises(ValueError,match='bound'):
        broker.engine().inspect(aid,[0])
    write_json(result,raw)
    trace = Path(raw['run_dir'])/'primitive.jsonl'
    trace.write_text('{"event":"primitive","event_id":0,"api":"move","result":{"text":"'+'x'*24000+'"}}\n')
    with pytest.raises(ValueError,match='context budget'):
        broker.engine().inspect(aid,[0])
    trace.write_text(' '*(8*1024*1024+1))
    with pytest.raises(ValueError,match='evidence budget'):
        broker.engine().inspect(aid,[0])
    trace.unlink()
    outside = tmp_path/'outside.jsonl'
    outside.write_text('{"event":"primitive","event_id":0,"api":"move"}\n')
    trace.symlink_to(outside)
    with pytest.raises(ValueError,match='outside'):
        broker.engine().inspect(aid,[0])
    source = broker.root/'workspace'/('cap-'+source_digest('micro')+'.py')
    source.write_text('modified')
    with pytest.raises(ValueError,match='modified'):
        broker.engine().inspect(aid,[0])
    assert broker.attempts == 1


@pytest.mark.parametrize('limit', [-1,7,True])
def test_skill_retrieval_budget_rejected(tmp_path,limit):
    with pytest.raises(ValueError,match='limit'):
        SkillLibrary(tmp_path).retrieve(TASK,limit)


def test_malformed_compat_skill_not_injected(tmp_path):
    payload = {'guidance':{**SKILL,'repair':' '}}
    key = digest(payload)
    write_json(tmp_path/(key+'.json'), {'schema':'datafarm.cap.skill/1','id':key,'payload':payload})
    with pytest.raises(ValueError,match='nonempty'):
        SkillLibrary(tmp_path).retrieve(TASK)


def test_public_cli_keeps_factory_contract_and_operator_self_check(tmp_path,monkeypatch,capsys):
    from datafarm.cap import cli
    broker = ProtocolBroker(tmp_path/'round')
    class Scripted:
        def decide(self,request):
            assert request['self_check'] == {'status':'frozen','source':CHECK}
            assert request['development_probes'][0]['status'] == 'completed'
            return decision('propose',code='repaired through cli')
    # Exercise the existing CLI entry; only deployment factories are injected.
    actor = Scripted()
    class ProbeThenActor:
        calls = 0
        def decide(self,request):
            self.calls += 1
            return decision() if self.calls == 1 else actor.decide(request)
    provider = ProbeThenActor()
    factories = []
    def factory(spec,config):
        factories.append((spec,config))
        return broker.engine() if spec == 'datafarm.cap.xh:build_engine' else provider
    monkeypatch.setattr(cli,'factory',factory)
    for name,payload in [('task.json',TASK),('engine.json',{'round_dir':str(broker.root)}),
                         ('config.json',{'max_probes':1,'max_model_calls':2,'debug_seeds':[0],
                                         'validation_seeds':[10],'verification_seeds':[30]})]:
        write_json(tmp_path/name,payload)
    (tmp_path/'check.py').write_text(CHECK)
    args = ['--task',str(tmp_path/'task.json'),'--config',str(tmp_path/'config.json'),
            '--engine-config',str(tmp_path/'engine.json'),'--provider-factory','fixture:provider',
            '--self-check',str(tmp_path/'check.py'),'--library',str(tmp_path/'skills'),
            '--output',str(tmp_path/'cli-run')]
    with patch('datafarm.cap.xh.time.sleep',broker.tick):
        assert cli.main(args) == 0
    assert len(factories) == 2
    assert read_json(tmp_path/'cli-run/report.json')['development_probes'] == 1
    assert 'ready_for_harness_submission' in capsys.readouterr().out


def test_probe_and_identical_candidate_have_distinct_broker_attempts(tmp_path):
    broker = ProtocolBroker(tmp_path/'round')
    engine = broker.engine()
    with patch('datafarm.cap.xh.time.sleep',broker.tick):
        probe = engine.probe('micro',0)['episodes'][0]
        candidate = engine.evaluate('micro',[0],'debug')['episodes'][0]
        assert engine.probe('micro',0)['episodes'][0] == probe
        assert engine.evaluate('micro',[0],'debug')['episodes'][0] == candidate
    assert probe['episode_id'] != candidate['episode_id']
    assert broker.attempts == 2
    restarted = broker.engine()
    assert restarted.inspect(probe['episode_id'],[0])
    assert restarted.inspect(candidate['episode_id'],[0])
    assert {read_json(p)['args']['note'] for p in (broker.root/'broker/requests').glob('*.json')} == {'CaP debug','CaP probe'}


def test_actual_public_factories_are_importable_without_model_calls(tmp_path):
    from datafarm.cap.cli import factory
    broker = ProtocolBroker(tmp_path/'round')
    engine = factory('datafarm.cap.xh:build_engine', {'round_dir':str(broker.root),'expert_class':'Expert',
                     'trace_relative':'primitive.jsonl','observation_mode':'privileged_state'})
    provider = factory('datafarm.entry.cap_provider:build_provider',{'work_root':str(tmp_path/'provider')})
    assert isinstance(engine,XHEngine)
    assert isinstance(provider,CodexProvider)
    assert not list((broker.root/'broker/requests').glob('*.json'))
    assert not (tmp_path/'provider').exists()


def test_inspection_budget_exhaustion_stops_before_second_read(tmp_path):
    class Repeater:
        def decide(self,request):
            return decision('inspect',code=None,episode_id='known',event_ids=[0])
    class Evidence:
        reads = 0
        def inspect(self,episode,ids):
            self.reads += 1
            return [{'event_id':0,'api':'move','result':{'reason':'blocked'}}]
    engine = Evidence()
    history = [{'candidate_id':'c','code':'bad','hypothesis':'failed',
                'debug':{'success_rate':0,'score':0,'episodes':[{'episode_id':'known'}]}}]
    with pytest.raises(ValueError,match='budget'):
        SearchRunner(Repeater(),engine,None,SearchConfig(max_inspections=1)).program(TASK,history,[],tmp_path)
    assert engine.reads == 1


@pytest.mark.parametrize('updates', [dict(check=CHECK),dict(episode_id='private'),
                                      dict(code=' '),dict(expected_failure=''),dict(event_ids=[0])])
def test_malformed_probe_never_executes(tmp_path,updates):
    class Forbidden:
        def evaluate(self,*args):
            pytest.fail('malformed probe executed')
    with pytest.raises(ValueError,match='Invalid probe'):
        SearchRunner(None,Forbidden(),None,SearchConfig(max_probes=1)).probe(decision(**updates),tmp_path)


def test_model_decision_budget_is_not_reset_after_failed_provider(tmp_path):
    from datafarm.cap.search import BudgetExhausted
    class Failed:
        calls = 0
        def decide(self,request):
            self.calls += 1
            raise TimeoutError('decision identity is unresolved')
    provider = Failed()
    runner = SearchRunner(provider,None,None,SearchConfig(max_model_calls=1))
    with pytest.raises(TimeoutError):
        runner.ask({'role':'actor'},tmp_path)
    with pytest.raises(BudgetExhausted):
        runner.ask({'role':'actor'},tmp_path)
    assert provider.calls == runner.calls == 1
    assert read_json(tmp_path/'decisions/0001/request.json')['role'] == 'actor'


def test_probe_cannot_be_promoted_unchanged_to_candidate(tmp_path):
    broker = ProtocolBroker(tmp_path/'round')
    actions = iter([decision(),decision('propose',check=CHECK)])
    class Scripted:
        def decide(self,request):
            return next(actions)
    runner = SearchRunner(Scripted(),broker.engine(),SkillLibrary(tmp_path/'s'),SearchConfig(max_probes=1))
    with patch('datafarm.cap.xh.time.sleep',broker.tick),pytest.raises(ValueError,match='promoted unchanged'):
        runner.run(TASK,tmp_path/'run')
    assert broker.attempts == 1
    assert not (tmp_path/'run/history.json').exists()
