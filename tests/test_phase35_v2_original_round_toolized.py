"""Actual original RoundRunner/PRoot/ONE Broker software fixtures, NOT FYP/physics/qualification."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from datafarm.adapters.agent_harness.cap_session import ToolSessionBackend, build_tool_session
from datafarm.adapters.sandbox.python_runtime import python_runtime
from datafarm.cap.io import digest, read_json, source_digest, write_json
from datafarm.cap.library import SkillLibrary
from datafarm.cap.xh import XHEngine
from datafarm.entry.phase35_actor import admission, frozen_submit_guard
from datafarm.expert.adapter import validate_proot_rollout
from datafarm.expert.util import ConfigError
from datafarm.expert.layout import RoundPaths
from datafarm.expert.round import RoundRunner, prepare_round
import datafarm.expert.round as round_module
from datafarm.expert.rollout import FakeRolloutBackend, Outcome
from datafarm.expert.util import Clock
from test_phase35_v2_actor_tools import task, action
from xh_helpers import write_adapter
from b_contract_fixtures import state

CODE = 'class ToyExpert:\n    def next_plan(self, observation):\n        return None\n'
CHECK = 'def check(episode):\n    return episode["trace"][0]["result"].get("ok") is True\n'
import shutil
PROOT = os.getenv('PROOT') or shutil.which('proot')
MODES = ['process', pytest.param('proot', marks=pytest.mark.skipif(not PROOT, reason='optional PRoot unavailable'))]


def software_outcome(spec, source):
    """Controlled public trace only; no candidate execution or simulator/Judge."""
    assert spec.purpose == 'dev'
    ok = b'return {"observed": True}' in source
    event = {'event': 'primitive', 'event_id': 0, 'api': 'observe',
             'start_step': 0, 'end_step': 1, 'before': state(0), 'after': state(1),
             'result': {'ok': ok, 'reason': 'software fixture repaired' if ok else 'software fixture obstruction'}}
    (spec.run_dir/'primitive.jsonl').write_text(json.dumps(event)+'\n')
    return Outcome('executed', True, None, {'execution_status': 'complete',
                   'reason_code': 'SOFTWARE_FIXTURE_ONLY'}, None, True, 0, 0.0,
                   'controlled software fixture; NOT physics or task acceptance')


def fixture(tmp_path, *, mode, deny=False):
    runtime, env = python_runtime() if mode == 'proot' else ([], {})
    iso = {'mode':mode, 'acknowledge_weak_isolation':True, 'base':'allowlist'}
    if mode == 'proot':
        iso.update(proot_bin=PROOT, extra_ro=[src for src, _, _ in runtime])
    private = tmp_path/'private'; private.mkdir()
    provider_root = private/'provider'; provider_root.mkdir()
    ledger = private/'tool-ledger'; ledger.mkdir()
    public = tmp_path/'public'; public.mkdir()
    api = public/'api.txt'; api.write_text('SOFTWARE_FIXTURE_ONLY public API: observe; requested != measured\n')
    (private/'private-marker').write_text('SYNTHETIC_PRIVATE_MARKER_NOT_A_KEY')
    adapter = write_adapter(tmp_path/'task', {
        'workspace': {'readable': [str(public)], 'protected': [str(private)]},
        'agent': {'model': 'scripted-software-fixture', 'python': str(Path(sys.executable).resolve()), 'env': env},
        'budgets': {'max_usd': None, 'max_sessions': 1, 'wall_per_session_s': 30,
                    'total_wall_s': 60, 'max_counted_rollouts': 6, 'max_concurrent_rollouts': 1},
        'isolation': {'agent': iso},
    })
    paths = RoundPaths(tmp_path/'round')
    prepare_round(adapter, paths.root, clock=Clock(), round_id='original-round-software-fixture')
    engine = XHEngine(paths.root, 'ToyExpert', 'primitive.jsonl', timeout_s=10,
                      poll_s=.02, observation_mode='privileged_state')
    public_task = task(); public_task['task_id'] = adapter.task_id
    public_task['program_contract']['entry_point'] = 'ToyExpert'
    calls = []
    provider = SimpleNamespace(config={'model': 'scripted-software-fixture',
        'base_url': 'http://127.0.0.1:9/v1', 'work_root': str(provider_root),
        'api_key_env': 'SOFTWARE_FIXTURE_NEVER_NETWORK', 'timeout_s': 1,
        'output_tokens': 300, 'call_log': True}, call=None)
    def scripted(context, with_folder=False, **params):
        assert with_folder is True
        calls.append(deepcopy(context))
        assert context['public_author_instructions']
        instructions = context['public_author_instructions'][-1]
        assert instructions['session_index'] == 1
        assert '--- PROJECT INSTRUCTION:' in instructions['text']
        assert instructions['text'] in params['system']
        assert hashlib.sha256(params['system'].encode()).hexdigest() == context['actual_system_sha256']
        last, sha = context['last_tool_result'], context['candidate']
        if last is None: value = action('list_public', limit=1)
        elif last['tool'] == 'list_public': value = action('read_public', file_id=last['result']['files'][0]['file_id'])
        elif last['tool'] == 'read_public' and last['result']['next_offset'] is not None:
            value = action('read_public', file_id=last['result']['file_id'], offset=last['result']['next_offset'], limit=100)
        elif last['tool'] == 'read_public':
            assert 'requested != measured' in last['result']['text']
            value = action('write_candidate', code=CODE, parent_sha256=None, self_check=CHECK)
        elif last['tool'] in ('write_candidate','patch_candidate'): value = action('check_candidate', sha256=sha)
        elif last['tool'] == 'check_candidate':
            assert last['result']['audit']['ok']; value = action('rollout_dev', sha256=sha)
        elif last['tool'] == 'rollout_dev': value = action('complete_dev', sha256=sha)
        elif last['tool'] == 'complete_dev':
            assert last['status'] == 'rejected'; value = action('submit', sha256=sha)
        elif last['tool'] == 'submit':
            assert last['status'] == 'rejected' and 'DEV_ONLY' in last['reason']
            aid = next(a for a,e in context['episodes'].items() if e['sha256']==sha)
            value = action('inspect', episode_id=aid, event_ids=[0])
        elif last['tool'] == 'inspect':
            assert last['result']['events'][0]['result']['reason'] == 'software fixture obstruction'
            value = action('read_window', episode_id=last['result']['source']['episode_id'], start_step=0, end_step=1)
        elif last['tool'] == 'read_window':
            assert last['result']['events'][0]['result']['ok'] is False
            value = action('patch_candidate', parent_sha256=sha, old='return None', new='return {"observed": True}')
        else: raise AssertionError(last)
        value = params['validator'](value, context)
        folder = provider_root/f'{len(calls):04d}'
        write_json(folder/'request.json', context)
        write_json(folder/'receipt.json', {'status':'complete','actual_model':'SCRIPTED_SOFTWARE_FIXTURE_NOT_FYP',
                                         'usage':{'input_tokens':1,'output_tokens':1}})
        return value, folder
    provider.call = scripted
    def admit(kind): return admission(runner,paths,adapter,tmp_path,None)(kind)
    tools = build_tool_session(provider=provider, task=public_task, engine=engine,
        library=SkillLibrary(private/'skills'), config={'debug_seeds':[0], 'validation_seeds':[10],
        'verification_seeds':[30], 'max_model_calls':16, 'max_probes':2, 'max_inspections':4,
        'observation_mode':'privileged_state'}, ledger_dir=ledger,
        public_files={'api':{'root':str(public),'path':api.name,'sha256':hashlib.sha256(api.read_bytes()).hexdigest()}},
        policy=adapter.expert_policy, admit=admit, native=False, dev_only=True, wall_s=30,
        submit_guard=frozen_submit_guard(public_task,adapter,dev_only=True))
    def current_proof(spec):
        assert Path(spec.cwd)==paths.workspace
        assert runner.state.status=='running' and runner.state.data['run_host']==socket.gethostname()
        assert runner.adapter.sha256==adapter.sha256 and runner.sandbox.mode==mode
        assert not runner.interrupted and not runner.fatal
        assert runner.guard.check('tool-author-preflight')[0]
        assert runner._probe_isolation() # ORIGINAL, not a JSON authorization or mock success.
        if deny: runner.approve_agent_spend=False # Test original admission rejects BEFORE dispatch.
        return deepcopy(runner.state.data['isolation']['agent'])
    backend = ToolSessionBackend(tool_session=tools,isolation_check=current_proof,execution_mode=mode,
        python=str(Path(sys.executable).resolve()),guest_wait_s=20,join_timeout_s=1)
    rollout = FakeRolloutBackend(outcome_fn=software_outcome)
    runner = RoundRunner(paths,adapter,clock=Clock(),agent_backend=backend,rollout_backend=rollout,
        approve_agent_spend=True,tick_interval_s=.02,poll_interval_s=.02,term_grace_s=.2,drain_timeout_s=1)
    return runner,backend,tools,rollout,calls,private


def execute(runner):
    probes,brokers=[],[]
    original_probe, original_broker = round_module.run_probe, round_module.Broker
    def spy_probe(*args, **kwargs):
        assert 'SOFTWARE_FIXTURE_NEVER_NETWORK' not in kwargs['env']
        result=original_probe(*args,**kwargs)
        probes.append({'masked':list(kwargs['masked']), 'result':result.to_dict()})
        return result
    def spy_broker(*args, **kwargs):
        result=original_broker(*args,**kwargs);brokers.append(result);return result
    # Spies delegate unchanged to actual implementations; they never manufacture proof/results.
    with patch.object(round_module,'run_probe',spy_probe),patch.object(round_module,'Broker',spy_broker):
        result=runner.run()
    write_json(runner.paths.root.parent/'software-evidence.json', {'scope':'SOFTWARE_FIXTURE_ONLY_NOT_FYP_PHYSICS_OR_QUALIFICATION',
        'result':result,'actual_original_probes':probes,'broker_instances':len(brokers)})
    return result,probes,brokers


@pytest.mark.parametrize('mode', MODES)
def test_original_round_prompt_tool_repair_and_dev_exit(tmp_path, mode):
    runner,backend,tools,rollout,calls,private=fixture(tmp_path,mode=mode)
    result,probes,brokers=execute(runner)
    assert result['status']=='dev_completed', result
    assert len(brokers)==1 and brokers[0] is runner.broker
    assert len(probes)==(2 if mode=='proot' else 0)
    for row in probes:
        assert str(private) in row['masked']
        assert row['result']['ok'] is True and row['result']['leaks']==[]
        assert all('HIDDEN '+path in row['result']['lines'] for path in row['masked'])
    proof=runner.state.data['isolation']['agent']
    assert proof['mode']==mode and proof['security_boundary'] is False
    assert proof['readonly_enforced'] is False and proof['network_isolated'] is False
    if mode == 'proot':
        assert proof['writable_readonly']>0 and proof['unwritable_workspace']==0
    else:
        assert proof['workspace_ready'] and 'checked_masks' not in proof
    assert len(rollout.launched)==2 and runner.broker.counted()==2
    assert len(calls)==14 and not runner.broker.in_flight_ids()
    assert runner.state.data['sessions'][0]['exit_code']==0
    assert runner.state.data['sessions'][0]['status']=='ok'
    print('ACTUAL_ROUND_SOFTWARE', result['status'], 'probes',len(probes),'ONE_BROKER',len(brokers),
          'scripted_decisions',len(calls),'controlled_attempts',len(rollout.launched))
    saved=read_json(tools.root/'state.json')['state']
    assert len(saved['versions'])==2 and saved['versions'][1]['parent_sha256']==source_digest(CODE)
    assert saved['versions'][1]['evidence_consumed'] and saved['dev_completion']
    assert not saved['submission'] and not runner.state.data['submissions']
    assert runner.state.data.get('stop') is None
    assert not (runner.paths.workspace/'expert.py').exists()
    receipt=read_json(runner.paths.root/'agent-instructions-001.json')
    snapshot=read_json(tools.root/'author-instructions/000001.json')['snapshot']
    assert receipt['expanded_prompt_sha256']==snapshot['prompt_sha256']
    for folder in sorted((tools.root/'calls').iterdir()):
        req,bind=read_json(folder/'request.json'),read_json(folder/'context-binding.json')
        assert bind['request_sha256']==digest(req) and bind['actual_system_sha256']==req['actual_system_sha256']
        assert snapshot['text'] in bind['system']
        assert 'SYNTHETIC_PRIVATE_MARKER_NOT_A_KEY' not in json.dumps(req)
    guest=(runner.paths.sessions/'session-001.jsonl').read_text()
    assert 'dev_completed' in guest and 'SCRIPTED_SOFTWARE_FIXTURE_NOT_FYP' not in guest
    assert str(private) not in guest
    config=read_json(backend.config_path)
    assert set(config)=={'receipt_path','binding_sha256','session_id','wait_s'}
    before=read_json(tools.root/'state.json')
    assert runner.run()['status']=='dev_completed' # Original terminal resume; no call or rollout replay.
    assert read_json(tools.root/'state.json')==before and len(calls)==14 and len(rollout.launched)==2


@pytest.mark.parametrize('mode', MODES)
def test_original_round_admission_denial_no_dispatch(tmp_path, mode):
    runner,backend,tools,rollout,calls,private=fixture(tmp_path,mode=mode,deny=True)
    result,probes,brokers=execute(runner)
    assert len(probes)==(2 if mode=='proot' else 0) and all(p['result']['ok'] for p in probes)
    assert len(brokers)==1 and not calls and not rollout.launched
    assert result['status']!='dev_completed' and backend.result is None
    assert not runner.state.data['submissions']
    state=read_json(tools.root/'state.json')['state']
    assert state['calls']==state['tools']==0 and state['submission'] is None
    record=read_json(tools.root/'agent-backend.json')['record']
    assert record['status']=='unresolved'
    before=read_json(tools.root/'state.json')
    assert runner.run()['status']==result['status']
    assert read_json(tools.root/'state.json')==before and not calls and not rollout.launched


def test_formal_proot_missing_frozen_judge_remains_blocked():
    # Negative interface check only, no fabricated Judge bundle or physical execution.
    raw={'isolation':{'rollout':{'mode':'proot','acknowledge_weak_isolation':True}},
         'verifier':{},'rollout':{'trusted_scene':{'entry':'datafarm.entry.scene_job',
             'configuration_sha256':'a'*64,'factory_sha256':'b'*64},
             'verdict':{'schema':'judge-result/1'},'sim':{'argv':[sys.executable,'-m','datafarm.entry.scene_job',
             '--factory','/fixture/factory','--factory-sha256','b'*64,
             '--config','/fixture/config','--config-sha256','a'*64,
             '--expert','/fixture/expert','--seed','0','--attempt-id','a-1','--output','/fixture/output']}}}
    with pytest.raises(ConfigError,match='independently frozen structured Judge'):
        validate_proot_rollout(raw)
