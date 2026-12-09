"""Real subprocess protocol with a scripted CLI, not an LLM or robot claim."""
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from datafarm.cap.codex_provider import public_request, response_schema
from datafarm.entry.cap_provider import build_provider
from datafarm.cap.io import read_json, write_json
from datafarm.cap.search import SearchConfig, SearchRunner
from datafarm.cap.library import SkillLibrary
from datafarm.cap.state_feedback import feedback, validate_feedback
from b_contract_fixtures import state
from test_cap_search import Actor, CHECK, Engine, TASK as LEGACY_TASK

POPEN='datafarm.adapters.agent_harness.codex.structured.subprocess.Popen'


STATE = state(0)
TASK = {'name':'state-fixture','instruction':'Return home', 'api':{'move':'move()'},
        'program_contract':'Return restricted Python with a main function'}
SKILL = {'name':'relative motion','failure_signature':'wrong frame','when_to_apply':'relative request',
         'repair':'read measured pose then add relative displacement','limitations':'fixed reference frame',
         'requires':['move']}
FAKE = r'''
import json,sys,uuid
from pathlib import Path
argv=sys.argv[1:]
request=json.loads(sys.stdin.read().split('REQUEST JSON (data):\n',1)[1])
role=request['role']
if role=='distiller':
    result={'skill':json.loads(Path(__file__).with_name('skill.json').read_text())}
else:
    result={'action':'propose','code':'repaired' if request.get('top_programs') or role=='verifier' else 'bad',
            'hypothesis':'Measured state indicates a frame error; use relative coordinates',
            'expected_failure':'Failure if frame hypothesis is wrong','proposal_applied_as_written':role=='verifier',
            'event_ids':[],'episode_id':None,
            'check':(Path(__file__).with_name('check.py').read_text()
                     if (request.get('self_check') or {}).get('status')=='required' else None)}
Path(argv[argv.index('--output-last-message')+1]).write_text(json.dumps(result))
print(json.dumps({'type':'thread.started','thread_id':str(uuid.uuid4())}),flush=True)
print(json.dumps({'type':'turn.completed','usage':{'input_tokens':10,'output_tokens':10}}),flush=True)
'''


class StateEngine:
    def __init__(self): self.requests=[]
    def evaluate(self, code, seeds, phase):
        self.requests.append((code,phase))
        return {'episodes':[dict(episode_id=f'{phase}-{len(self.requests)}-{s}',seed=s,phase=phase,
                                 execution={'expert_error':False,'execution_status':'completed','reason_code':None},
                                 trace=[{'event_id':0,'api':'move','ok':code=='repaired'}],
                                 privileged_state={'schema_version':'privileged-state/1','availability':'available','initial':STATE,'final':STATE}) for s in seeds]}


class CodexProviderTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        (self.root/'fake.py').write_text(FAKE)
        (self.root/'check.py').write_text(CHECK)
        write_json(self.root/'skill.json',SKILL)
        self.provider=build_provider({'work_root':str(self.root/'provider')})
        self.popen=subprocess.Popen
        self.launches=[]

    def launch(self, argv, **kwargs):
        # Patching subprocess.Popen affects every importer. Only substitute the
        # Codex command; the #18 self-check must run its actual restricted worker.
        if argv[0] != 'codex':
            return self.popen(argv, **kwargs)
        self.launches.append(argv)
        return self.popen([sys.executable,str(self.root/'fake.py'),*argv[1:]],**kwargs)

    def request(self, **kwargs):
        return {**dict(role='actor',task=TASK,observation_mode='privileged_state',
                       self_check={'status':'required'}),**kwargs}

    def test_scripted_cli_full_repair_and_fresh_verifier(self):
        engine=StateEngine()
        config=SearchConfig(max_generations=1,observation_mode='privileged_state',
                            population_schedule='generation',require_skill_attestation=True)
        with patch(POPEN,self.launch):
            report=SearchRunner(self.provider,engine,SkillLibrary(self.root/'skills'),config).run(TASK,self.root/'run')
        self.assertEqual(report['skill_admission']['status'],'sound')
        self.assertTrue(report['ready_for_harness_submission'])
        self.assertEqual(report['success_basis'], 'author_self_check')
        self.assertIn('not requested by CaP', report['heldout_evaluation'])
        receipts=[read_json(p) for p in (self.root/'provider').glob('*/receipt.json')]
        ids=[i for r in receipts for i in r['sessions']]
        self.assertEqual(len(set(ids)),len(ids))
        self.assertTrue(all('resume' not in argv for argv in self.launches))
        v=next(read_json(p) for p in (self.root/'provider').glob('*/request.json') if read_json(p)['role']=='verifier')
        self.assertEqual(v['top_programs'],[])
        self.assertEqual(v['residual_failures'],[])
        self.assertTrue(all(r['cost_usd'] is None for r in receipts))

    def test_cached_result_and_tampering(self):
        with patch(POPEN,self.launch):
            first=self.provider.decide(self.request())
            self.assertEqual(self.provider.decide(self.request()),first)
        self.assertEqual(len(self.launches),1)
        p=next((self.root/'provider').glob('*/decision.json'))
        write_json(p,{**first,'code':'forged'})
        with self.assertRaises(ValueError): self.provider.decide(self.request())

    def test_failed_start_is_not_resubmitted(self):
        with patch(POPEN,side_effect=OSError('missing CLI')):
            with self.assertRaises(OSError): self.provider.decide(self.request())
        with self.assertRaisesRegex(RuntimeError,'pending/failed'):
            self.provider.decide(self.request())

    def test_private_visual_nonfinite_and_verifier_leaks(self):
        for request in (self.request(task={**TASK,'judge_source':'private'}),
                        self.request(task={**TASK,'image_inputs':['x.png']}),
                        self.request(task={**TASK,'state':float('nan')}),
                        {**self.request(),'role':'verifier','winner':{'code':'secret'}},
                        {**self.request(),'role':'verifier'},
                        {**self.request(),'self_check':None},
                        {**self.request(),'observation_mode':'primitive_trace'}):
            with self.assertRaises(ValueError): public_request(request)

    def test_state_contract_and_legacy_state_rejected(self):
        self.assertEqual(feedback([{'before':STATE,'after':STATE}])['availability'],'available')
        with self.assertRaises(ValueError): feedback([{'before':[0,0],'after':[1,0]}])
        with self.assertRaises(ValueError): feedback([])
        self.assertEqual(feedback([],True)['availability'],'unavailable')
        schema=response_schema('distiller',TASK['api'])
        self.assertEqual(schema['properties']['skill']['anyOf'][0]['properties']['requires']['items']['enum'],['move'])

    def test_feedback_current_schema_and_backwards_clock(self):
        envelope = feedback([{'before': state(0), 'after': state(1)}])
        self.assertEqual(validate_feedback(envelope), envelope)
        self.assertEqual(envelope['schema_version'], 'privileged-state/1')
        self.assertNotIn('schema_version', envelope['initial'])
        with self.assertRaisesRegex(ValueError, 'backwards'):
            feedback([{'before': state(1), 'after': state(0)}])
        legacy = {'schema_version': 'privileged-state/1', 'control_step': 0,
                  'frame_id': 'world', 'units': STATE['units'], 'objects': {}}
        with self.assertRaises(ValueError):
            feedback([{'before': legacy, 'after': legacy}])
        unversioned = {'availability': 'available', 'initial': state(0), 'final': state(1)}
        with self.assertRaisesRegex(ValueError, 'did not provide privileged'):
            validate_feedback(unversioned)

    def test_missing_state_is_not_silently_vision_or_legacy(self):
        runner=SearchRunner(Actor(),Engine(),SkillLibrary(self.root/'skills'),
                            SearchConfig(observation_mode='privileged_state'))
        # #18 requires a frozen author self-check before any execution is scored.
        runner.adopt_self_check(CHECK, 'actor')
        with self.assertRaisesRegex(ValueError,'did not provide privileged'):
            runner.execute('bad',[0],'debug')

    def test_generation_members_cannot_see_same_generation_scores(self):
        actor=Actor()
        config=SearchConfig(max_generations=1,population=2,population_schedule='generation')
        SearchRunner(actor,Engine(),SkillLibrary(self.root/'skills'),config).run(LEGACY_TASK,self.root/'generation')
        requests=[r for r in actor.requests if r['role']=='actor']
        for r in requests:
            self.assertTrue(all(c['candidate_id']=='g0-c0' for c in r['top_programs']))

    def test_verifier_without_attestation_cannot_admit(self):
        config=SearchConfig(max_generations=1,require_skill_attestation=True)
        report=SearchRunner(Actor(),Engine(),SkillLibrary(self.root/'skills'),config).run(LEGACY_TASK,self.root/'attestation')
        self.assertEqual(report['skill_admission']['status'],'defective')
        self.assertEqual(SkillLibrary(self.root/'skills').entries(),[])

    def test_timeout_preserves_identity(self):
        (self.root/'sleep.py').write_text('import time; time.sleep(1)')
        def sleep_cli(argv,**kwargs):
            if argv[0]=='taskkill': return self.popen(argv,**kwargs)
            return self.popen([sys.executable,str(self.root/'sleep.py')],**kwargs)
        provider=build_provider({'work_root':str(self.root/'timeout'),'timeout_s':.1})
        with patch(POPEN,sleep_cli):
            with self.assertRaisesRegex(RuntimeError,'timed out'):
                provider.decide(self.request())
        with self.assertRaisesRegex(RuntimeError,'pending/failed'):
            provider.decide(self.request())

    def test_injected_gateway_uses_loopback_key_and_exec_flags(self):
        class Gateway:
            base='http://127.0.0.1:12345/v1'
            client_key='temporary-loopback-only'
            calls=0
            upstream_model='gateway-model'
            request_shape={'tools':[]}
            max_output_tokens=None
        gateway=Gateway()
        def launch(argv,**kwargs):
            self.assertNotIn('personal-token',str(argv))
            self.assertNotIn('personal-token',str(kwargs['env']))
            self.assertEqual(kwargs['env']['OPENAI_API_KEY'],'temporary-loopback-only')
            self.assertGreater(argv.index('--ignore-user-config'),argv.index('exec'))
            self.assertEqual(argv.count('--model'),1)
            gateway.calls+=1
            return self.launch(argv,**kwargs)
        provider=build_provider({'work_root':str(self.root/'gateway'),'model':'gateway-model'},gateway=gateway)
        with patch.dict('os.environ',{'OPENAI_API_KEY':'personal-token'}), patch(POPEN,launch):
            provider.decide(self.request())
        receipt=read_json(next((self.root/'gateway').glob('*/receipt.json')))
        self.assertEqual(receipt['transport']['upstream_requests'],1)
        self.assertEqual(gateway.max_output_tokens,5000)

    def test_schema_and_validator_enforce_self_check(self):
        self.assertIn('check',response_schema('actor',TASK['api'])['required'])
        from datafarm.cap.codex_provider import validate_decision
        base={'action':'propose','code':'x','hypothesis':'h','expected_failure':'f'}
        required=self.request()
        frozen=self.request(self_check={'status':'frozen','source':CHECK})
        self.assertEqual(validate_decision({**base,'check':CHECK},required)['check'],CHECK)
        for value,request in (({**base,'check':None},required),({**base,'check':'import os'},required),
                              ({**base,'check':CHECK},frozen)):
            with self.assertRaises(ValueError): validate_decision(value,request)

    def test_removed_settings_are_rejected(self):
        with self.assertRaises(ValueError):
            build_provider({'work_root':str(self.root/'x'),'fyp_env_file':'unused.env'})

if __name__=='__main__': unittest.main()


def test_actor_prompt_names_the_exact_output_envelope():
    from datafarm.cap.codex_provider import SYSTEM
    schema = response_schema("actor", TASK["api"])
    for key in schema["required"]:
        assert '"' + key + '"' in SYSTEM
    assert "NOT decision" in SYSTEM and "NOT program" in SYSTEM
    assert "INSIDE check(episode)" in SYSTEM
    assert "For distiller" in SYSTEM


def test_wrong_envelope_from_real_model_is_not_repaired_by_host():
    from datafarm.cap.codex_provider import validate_decision
    request = {"role": "actor", "self_check": {"status": "required"}}
    with unittest.TestCase().assertRaisesRegex(ValueError, "Unknown decision action"):
        validate_decision({"decision": "propose", "program": "def run(actions): pass",
                           "check": CHECK, "hypothesis": "h", "expected_failure": "f"}, request)


def test_self_check_generator_rejection_is_explained_not_relaxed():
    from datafarm.cap.codex_provider import SYSTEM, validate_decision
    from datafarm.cap.self_check import validate
    bad = "def collect(episode):\n    yield episode\ndef check(episode):\n    return bool(list(collect(episode)))\n"
    with unittest.TestCase().assertRaisesRegex(ValueError, "unsupported syntax: Yield"):
        validate(bad)
    request = {"role": "actor", "self_check": {"status": "required"}}
    value = {"action": "propose", "code": "x", "check": bad,
             "hypothesis": "h", "expected_failure": "f"}
    with unittest.TestCase().assertRaisesRegex(ValueError, "unsupported syntax: Yield"):
        validate_decision(value, request)
    assert "no yield or yield from" in SYSTEM
    assert "build a list with append" in SYSTEM
    assert "Self-check classes are forbidden" in SYSTEM
    assert "program_contract explicitly requests a class" in SYSTEM
    good = "def collect(episode):\n    rows = []\n    for row in episode.get('trace', []):\n        rows.append(row)\n    return rows\ndef check(episode):\n    return bool(collect(episode))\n"
    assert validate(good) == good
