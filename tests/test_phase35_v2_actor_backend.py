"""Narrow AgentBackend: actual SessionRunner waiter process, scripted FYP/xh.

No formal sandbox/physics/autonomy claim: isolation callback fixtures are explicitly
scripted; the original TaskAdapter gates are untouched. No new Broker instance.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import sys
import threading
from types import SimpleNamespace

import pytest

from datafarm.adapters.agent_harness.cap_session import ToolSessionBackend,read_message
from datafarm.adapters.agent_harness.session import AgentBackend,SessionRunner,SessionSpec,ParsedSession
from datafarm.cap.io import write_json,read_json
from test_phase35_v2_actor_tools import setup,action,CODE
from test_phase35_v2_actor_completion import PASS_CHECK


def proot_proof(session):
    # Explicit scripted proof only; real original PRoot probe is tested below.
    masks=[str(session.engine.round/'harness'),str(session.root),
           str(Path(session.provider.config['work_root']).resolve())]
    return {'mode':'proot','ok':True,'degraded':False,'checked_masks':len(masks),
            'leaks':0,'umounted':0,'writable_readonly':3,'unwritable_workspace':0,'error':None,
            'acknowledge_weak_isolation':True,'security_boundary':False,'readonly_enforced':False,
            'network_isolated':False,'pid_isolated':False,'uid_isolated':False,'ro_soft':True,
            'functional_path_probe':True}



def backend_fixture(tmp_path,*,formal=False,call=None,admit=None,proof=None,wait=5,join=.2):
    session,broker,kwargs=setup(tmp_path,dev_only=not formal,
                              submit_guard=(lambda t,h:None) if formal else None)
    session.provider.config={'model':'scripted-model','base_url':'http://127.0.0.1:9/v1',
        'work_root':str(tmp_path/'provider-private'),'api_key_env':'PRIVATE_TEST_KEY',
        'timeout_s':1,'output_tokens':300,'call_log':True}
    # Keep source/config binding coherent for this newly created fixture only.
    session.binding['provider_config_sha256']=__import__('datafarm.cap.io',fromlist=['digest']).digest(session.provider.config)
    session.binding_sha=__import__('datafarm.cap.io',fromlist=['digest']).digest(session.binding)
    calls=[]
    def scripted(context,with_folder=False,**params):
        calls.append(deepcopy(context));last=context['last_tool_result']
        if call is not None: value=call(context)
        elif not last: value=action('write_candidate',code=CODE,parent_sha256=None,self_check=PASS_CHECK)
        elif last['tool']=='write_candidate': value=action('rollout_dev',sha256=context['candidate'])
        else: value=action('submit' if formal else 'complete_dev',sha256=context['candidate'])
        value=params['validator'](value,context)
        folder=Path(session.provider.config['work_root'])/str(len(calls))
        write_json(folder/'receipt.json',{'status':'complete','actual_model':'resolved-scripted-model',
                                        'usage':{'input_tokens':17,'output_tokens':9}})
        assert with_folder is True
        return value,folder
    session.provider.call=scripted
    if admit is not None: session.admit=admit
    proof=proof if proof is not None else proot_proof(session)
    backend=ToolSessionBackend(tool_session=session,isolation_check=lambda spec:proof,
                               python=sys.executable,join_timeout_s=join,guest_wait_s=wait)
    spec=SessionSpec(index=1,prompt='Original round prompt: never copied into guest config',
                     cwd=str(broker.root/'workspace'))
    # XHEngine constructor does not create workspace until first source; round prep does.
    Path(spec.cwd).mkdir(exist_ok=True)
    return backend,session,broker,spec,calls


def supervised(backend,broker,spec,tmp_path,wall=8,sandbox=None,guest_env=None):
    directory=tmp_path/'private-sessions';directory.mkdir(exist_ok=True)
    def tick():
        for path in (broker.root/'broker/requests').glob('*.json'):
            body=read_json(path)
            if body['kind']=='submit':
                write_json(broker.root/'broker/responses'/path.name,{'request_id':body['request_id'],
                              'status':'accepted','submission_id':'s-0001'})
        broker.tick(None)
    # Original SessionRunner really supervises the only guest process.
    with backend.session(spec,directory):
        argv=backend.command(spec)
        if sandbox is not None:
            from datafarm.adapters.sandbox import wrap
            argv=wrap(sandbox,argv)
        config=read_message(backend.config_path)
        assert set(config)=={'receipt_path','binding_sha256','session_id','wait_s'}
        assert 'PRIVATE_TEST_KEY' not in json.dumps(config) and 'provider-private' not in json.dumps(config)
        assert 'host-ledger' not in str(argv) and spec.prompt not in str(argv)
        parser=backend.parser()
        info=SessionRunner(tick=tick,tick_interval_s=.02,term_grace_s=.1).run(
            argv,env=guest_env or {'PATH':'/usr/bin:/bin','PYTHONDONTWRITEBYTECODE':'1'},cwd=spec.cwd,
            stdin_text=None,transcript=directory/'guest.jsonl',stderr_path=directory/'guest.stderr',
            wall_s=wall,parser=parser)
    return info,backend.settle(parser.finish()),directory


@pytest.mark.parametrize('formal',[False,True])
def test_original_sessionrunner_bridge_completion_submission_and_receipts(tmp_path,formal):
    b,s,broker,spec,calls=backend_fixture(tmp_path,formal=formal)
    assert isinstance(b,AgentBackend)
    info,parsed,directory=supervised(b,broker,spec,tmp_path)
    assert info.exit_code==0,(directory/'guest.stderr').read_text()
    assert parsed.saw_result and not parsed.is_error
    assert parsed.subtype==('submitted' if formal else 'dev_completed')
    assert parsed.model=='resolved-scripted-model' and parsed.input_tokens==51 and parsed.output_tokens==27
    assert parsed.cost_usd is None and parsed.turns==3 and parsed.tool_uses==3
    assert len(calls)==3 and broker.attempts==(2 if formal else 1)
    assert b.outcome['status']==parsed.subtype
    requests=[read_json(p)['kind'] for p in (broker.root/'broker/requests').glob('*.json')]
    assert ('submit' in requests) is formal
    if not formal:
        assert b.outcome['formal_submission'] is False and b.outcome['collection_eligible'] is False
    # Host result is authoritative even when guest invents text/zero cost.
    parsed=b.settle(ParsedSession(saw_result=True,result_text='done',cost_usd=0,input_tokens=0))
    assert parsed.cost_usd is None and json.loads(parsed.result_text)['status']==b.outcome['status']


def test_completed_backend_restart_no_second_model_or_rollout(tmp_path):
    b,s,broker,spec,calls=backend_fixture(tmp_path)
    info,parsed,_=supervised(b,broker,spec,tmp_path)
    assert info.exit_code==0
    before=read_json(s.root/'state.json')
    resumed=ToolSessionBackend(tool_session=s,isolation_check=b.isolation_check,python=sys.executable,
                               join_timeout_s=.2,guest_wait_s=5)
    spec=SessionSpec(index=2,prompt='resume',cwd=spec.cwd,resume_id='cap-tools-'+b.binding_sha[:24])
    info,parsed,_=supervised(resumed,broker,spec,tmp_path)
    assert info.exit_code==0 and parsed.subtype=='dev_completed'
    assert parsed.turns==parsed.tool_uses==0 and len(calls)==3 and broker.attempts==1
    assert read_json(s.root/'state.json')==before


@pytest.mark.parametrize('proof',[None,{'mode':'proot','ok':True,'degraded':False},
 {'mode':'none','ok':True,'degraded':False},{'mode':'bwrap','ok':False,'degraded':False},
 {'mode':'bwrap','ok':True,'degraded':True},{'mode':'fake','ok':True,'degraded':False}])
def test_original_isolation_failure_before_thread_or_model(tmp_path,proof):
    b,s,broker,spec,calls=backend_fixture(tmp_path,proof=proof if proof is not None else {})
    with pytest.raises(ValueError,match='isolation preflight'):
        with b.session(spec,tmp_path): pass
    assert b.thread is None and not calls and broker.attempts==0
    assert not (s.root/'state.json').exists()


def test_original_admission_denial_is_unresolved_and_never_restarted(tmp_path):
    def deny(kind): raise RuntimeError('original round budget denied')
    b,s,broker,spec,calls=backend_fixture(tmp_path,admit=deny)
    info,parsed,_=supervised(b,broker,spec,tmp_path)
    assert info.exit_code==2 and parsed.is_error and parsed.subtype=='unresolved'
    assert not calls and broker.attempts==0 and read_json(s.root/'state.json')['state']['calls']==0
    with pytest.raises(RuntimeError,match='unresolved'):
        with b.session(spec,tmp_path): pass


def test_host_thread_timeout_fenced_even_after_late_return(tmp_path):
    entered,released=threading.Event(),threading.Event()
    def hang(context):
        entered.set();released.wait(4);return action('resume')
    b,s,broker,spec,calls=backend_fixture(tmp_path,call=hang,wait=.1,join=.05)
    info,parsed,_=supervised(b,broker,spec,tmp_path,wall=1)
    assert entered.is_set() and info.exit_code==75 and parsed.is_error and b.thread.is_alive()
    record=read_json(s.root/'agent-backend.json')['record']
    assert record['status']=='unresolved' and record['host_thread_alive'] is True
    assert read_json(s.root/'state.json')['state']['pending_call']==1
    with pytest.raises(RuntimeError,match='active/unresolved'):
        with b.session(spec,tmp_path): pass
    released.set();b.thread.join(3)
    assert not b.thread.is_alive()
    assert read_json(s.root/'agent-backend.json')['record']['status']=='unresolved'
    assert len(calls)==1 and broker.attempts==0 and not (s.root/'calls/0001/decision.json').exists()
    other=ToolSessionBackend(tool_session=s,isolation_check=b.isolation_check,python=sys.executable,
                             join_timeout_s=.05,guest_wait_s=.1)
    with pytest.raises(RuntimeError,match='unresolved'):
        with other.session(spec,tmp_path): pass
    assert len(calls)==1


def test_guest_config_tamper_cannot_redirect_receipt(tmp_path):
    released=threading.Event()
    def blocked(kind): released.wait(2);raise RuntimeError('no model')
    b,s,broker,spec,calls=backend_fixture(tmp_path,admit=blocked,wait=.2,join=.05)
    with b.session(spec,tmp_path):
        argv=b.command(spec)
        write_json(b.config_path,{'receipt_path':'/etc/passwd'})
        parser=b.parser()
        info=SessionRunner(tick_interval_s=.02,term_grace_s=.1).run(
            argv,env={'PATH':'/usr/bin:/bin'},cwd=spec.cwd,stdin_text=None,
            transcript=tmp_path/'bad.jsonl',stderr_path=tmp_path/'bad.stderr',wall_s=1,parser=parser)
        assert info.exit_code!=0 and 'config changed' in (tmp_path/'bad.stderr').read_text()
    released.set();b.thread.join(3)
    assert b.settle(parser.finish()).is_error and not calls


@pytest.mark.parametrize('change',['usd','cwd','resume'])
def test_original_session_spec_restrictions(tmp_path,change):
    b,s,broker,spec,calls=backend_fixture(tmp_path)
    if change=='usd': spec.max_budget_usd=1
    elif change=='cwd': spec.cwd=str(tmp_path)
    else: spec.resume_id='foreign'
    with pytest.raises(ValueError):
        with b.session(spec,tmp_path): pass
    assert not calls and b.thread is None


def test_original_formal_guard_denial_never_submits(tmp_path):
    b,s,broker,spec,calls=backend_fixture(tmp_path,formal=True)
    def refuse(task,sha): raise RuntimeError('formal Judge not frozen')
    s.submit_guard=refuse
    info,parsed,_=supervised(b,broker,spec,tmp_path)
    assert info.exit_code==2 and parsed.is_error and parsed.subtype=='unresolved'
    assert broker.attempts==1 and len(calls)==3
    assert not any(read_json(p)['kind']=='submit' for p in (broker.root/'broker/requests').glob('*.json'))
    assert read_json(s.root/'state.json')['state']['pending_tool']==3


def test_unresolved_thread_counts_reserved_call_not_zero(tmp_path):
    entered,released=threading.Event(),threading.Event()
    def hang(context): entered.set();released.wait(3);return action('resume')
    b,s,broker,spec,calls=backend_fixture(tmp_path,call=hang,wait=.1,join=.05)
    info,parsed,_=supervised(b,broker,spec,tmp_path,wall=1)
    assert entered.is_set() and parsed.turns==1 and parsed.input_tokens is None
    assert parsed.cost_usd is None and parsed.subtype=='unresolved'
    row=read_json(s.root/'agent-backend.json')['record']
    assert row['pending_call']==1 and row['session_calls']==1
    released.set();b.thread.join(3)
    assert row['status']=='unresolved' and len(calls)==1


def test_guest_receipt_success_cannot_override_private_unresolved(tmp_path):
    b,s,broker,spec,calls=backend_fixture(tmp_path,admit=lambda k:(_ for _ in ()).throw(RuntimeError('denied')))
    supervised(b,broker,spec,tmp_path)
    write_json(b.receipt_path,{'binding_sha256':b.binding_sha,'status':'submitted','candidate_sha256':'f'*64})
    parsed=b.settle(ParsedSession(saw_result=True,result_text='submitted',cost_usd=0,input_tokens=0))
    assert parsed.is_error and parsed.subtype=='unresolved' and b.outcome is None
    assert parsed.cost_usd is None and not calls


def test_private_bridge_tamper_rejected_on_resume(tmp_path):
    b,s,broker,spec,calls=backend_fixture(tmp_path)
    supervised(b,broker,spec,tmp_path)
    saved=read_json(s.root/'agent-backend.json');saved['record']['status']='submitted'
    write_json(s.root/'agent-backend.json',saved)
    with pytest.raises(ValueError,match='binding changed'):
        with b.session(spec,tmp_path): pass
    assert len(calls)==3 and broker.attempts==1


@pytest.mark.parametrize('formal',[False,True])
def test_lifecycle_result_and_dev_only_come_from_host_tool_return(tmp_path,formal):
    b,s,broker,spec,calls=backend_fixture(tmp_path,formal=formal)
    assert b.dev_only is (not formal) and b.result is None
    info,parsed,_=supervised(b,broker,spec,tmp_path)
    assert info.exit_code==0
    result=b.result
    assert result=={**b.outcome,'isolation_mode':'proot','security_boundary':False}
    assert result['status']==('submitted' if formal else 'dev_completed')
    # Guest text and mutable cached outcome are not lifecycle authority.
    b.outcome={'status':'submitted','candidate_sha256':'f'*64}
    assert b.result==result
    result['status']='forged'
    assert b.result['status']==('submitted' if formal else 'dev_completed')
    # Runtime mutation cannot change bound DEV_ONLY mode.
    s.dev_only=formal
    assert b.dev_only is (not formal)
    with pytest.raises(AttributeError): b.dev_only=formal
    assert len(calls)==3


def test_lifecycle_result_never_accepts_guest_or_private_only_fake_completion(tmp_path):
    from datafarm.cap.io import digest
    b,s,broker,spec,calls=backend_fixture(tmp_path)
    supervised(b,broker,spec,tmp_path)
    actual=b.result
    # A freshly hashed bridge record still cannot contradict actual ToolSession.
    record=read_json(s.root/'agent-backend.json')
    record['record']['outcome']['candidate_sha256']='f'*64
    record['record_sha256']=digest(record['record'])
    write_json(s.root/'agent-backend.json',record)
    with pytest.raises(ValueError,match='source/call counters'): _=b.result
    assert actual['formal_submission'] is False and len(calls)==3 and broker.attempts==1


def test_lifecycle_unresolved_and_original_admit_denial_have_no_result(tmp_path):
    b,s,broker,spec,calls=backend_fixture(tmp_path,admit=lambda k:(_ for _ in ()).throw(RuntimeError('denied')))
    supervised(b,broker,spec,tmp_path)
    b.outcome={'status':'dev_completed'}
    assert b.dev_only is True and b.result is None and not calls


def test_lifecycle_thread_timeout_late_return_remains_no_result(tmp_path):
    entered,released=threading.Event(),threading.Event()
    def hang(context): entered.set();released.wait(3);return action('resume')
    b,s,broker,spec,calls=backend_fixture(tmp_path,call=hang,wait=.1,join=.05)
    supervised(b,broker,spec,tmp_path,wall=1)
    assert entered.is_set() and b.result is None
    released.set();b.thread.join(3)
    assert not b.thread.is_alive() and b.result is None and len(calls)==1


def test_lifecycle_completed_restart_result_same_no_recharge(tmp_path):
    b,s,broker,spec,calls=backend_fixture(tmp_path)
    supervised(b,broker,spec,tmp_path);before=b.result
    resumed=ToolSessionBackend(tool_session=s,isolation_check=b.isolation_check,python=sys.executable,
                               join_timeout_s=.2,guest_wait_s=5)
    spec.index=2;spec.resume_id='cap-tools-'+b.binding_sha[:24]
    supervised(resumed,broker,spec,tmp_path)
    assert resumed.result==before and resumed.dev_only is True
    assert len(calls)==3 and broker.attempts==1


@pytest.mark.parametrize('field,value',[
    ('mode','bwrap'),('mode','none'),('security_boundary',True),('functional_path_probe',False),
    ('ok',False),('degraded',True),('leaks',1),('leaks',False),('umounted',1),
    ('unwritable_workspace',1),('checked_masks',0),('error','launch error'),
    ('acknowledge_weak_isolation',False),('ro_soft',False),('readonly_enforced',True),
    ('pid_isolated',True),('network_isolated',True),('uid_isolated',True),
])

def test_explicit_proot_proof_rejects_missing_failed_or_foreign_checks(tmp_path,field,value):
    b,s,broker,spec,calls=backend_fixture(tmp_path)
    proof=proot_proof(s);proof[field]=value
    b.isolation_check=lambda spec:proof
    with pytest.raises(ValueError,match='PRoot launch/mask/workspace'):
        with b.session(spec,tmp_path): pass
    assert b.thread is None and not calls and broker.attempts==0


def test_proot_weak_claims_do_not_require_readonly_pid_network_uid(tmp_path):
    b,s,broker,spec,calls=backend_fixture(tmp_path)
    proof=proot_proof(s)
    proof.update(degraded=False,ro_soft=True,writable_readonly=4,
                 readonly_enforced=False,pid_isolated=False,network_isolated=False,uid_isolated=False)
    b.isolation_check=lambda spec:proof
    supervised(b,broker,spec,tmp_path)
    assert b.security_boundary is False and b.result['security_boundary'] is False
    assert b.result['isolation_mode']=='proot' and len(calls)==3
    saved=read_json(s.root/'agent-backend.json')['record']
    assert saved['isolation_proof']==proof and saved['security_boundary'] is False
    assert read_json(b.receipt_path)['security_boundary'] is False
    with pytest.raises(AttributeError): b.security_boundary=True


def test_changed_backend_source_never_migrates_existing_ledger(tmp_path):
    b,s,broker,spec,calls=backend_fixture(tmp_path)
    supervised(b,broker,spec,tmp_path)
    path=s.root/'agent-backend.json';saved=read_json(path)
    saved['binding_sha256']='f'*64;write_json(path,saved)
    before=path.read_bytes();state=(s.root/'state.json').read_bytes()
    with pytest.raises(ValueError,match='binding changed'):
        with b.session(spec,tmp_path): pass
    assert path.read_bytes()==before and (s.root/'state.json').read_bytes()==state
    assert len(calls)==3 and broker.attempts==1


def real_proot_fixture(tmp_path,session,*,expose_ledger=False):
    import shutil
    from datafarm.adapters.sandbox import SandboxSpec,run_probe,make_empty_file
    from datafarm.adapters.sandbox.python_runtime import python_runtime
    executable=os.environ.get('DATAFARM_TEST_PROOT') or shutil.which('proot')
    configured=Path('/opt/data/private/datafarm-lite/bin/proot')
    if not executable and configured.is_file(): executable=str(configured)
    if not executable: pytest.skip('actual PRoot runtime unavailable; not a sandbox pass')
    proof=proot_proof(session)
    # Only harmless test-owned markers, never real Judge/holdout/credentials.
    masks=[str(session.engine.round/'harness'),str(session.root),
           str(Path(session.provider.config['work_root']).resolve())]
    for path in masks:
        Path(path).mkdir(parents=True,exist_ok=True)
        (Path(path)/'private-marker.txt').write_text('test-owned private marker')
    runtime,env=python_runtime()
    scratch=tmp_path/'probe-scratch';scratch.mkdir(exist_ok=True)
    nominal_ro=tmp_path/'nominal-readonly';nominal_ro.mkdir(exist_ok=True)
    ro=[str(session.engine.round/'broker/responses'),str(session.engine.round/'broker/results'),str(nominal_ro)]
    checked_ro=list(ro)
    if expose_ledger: ro.append(str(session.root))
    sandbox=SandboxSpec(mode='proot',base='allowlist',proot_bin=executable,
        ro=tuple(ro),rw=(str(session.engine.round/'workspace'),),
        masked=tuple(path for path in masks if not (expose_ledger and path==str(session.root))),
        binds=runtime,cwd=str(session.engine.round/'workspace'),
        empty_file=make_empty_file(scratch),share_net=True,run_as=None,ro_soft=True)
    def actual_check(spec):
        result=run_probe(sandbox,masked=masks,readonly_dirs=checked_ro,
                         writable_dirs=[spec.cwd],env=env,timeout=15)
        expected={'HIDDEN '+path for path in masks}|{'WRITABLE '+spec.cwd}
        return {**proof,'ok':result.ok and expected.issubset(result.lines),
                'functional_path_probe':result.error is None and bool(result.lines),
                'masked_paths':masks,
                'leaks':len(result.leaks),'umounted':len(result.umounted),
                'writable_readonly':len(result.writable_readonly),
                'unwritable_workspace':len(result.unwritable_workspace),
                'error':result.error,'actual_probe_lines':result.lines,
                'ro_soft':True,'readonly_enforced':False,'pid_isolated':False,
                'network_isolated':False,'uid_isolated':False}
    return sandbox,env,actual_check


def test_actual_proot_launch_masks_workspace_and_sessionrunner_waiter(tmp_path):
    b,s,broker,spec,calls=backend_fixture(tmp_path)
    sandbox,env,actual_check=real_proot_fixture(tmp_path,s)
    b=ToolSessionBackend(tool_session=s,isolation_check=actual_check,
        python=str(Path(sys.executable).resolve()),join_timeout_s=.2,guest_wait_s=8)
    info,parsed,directory=supervised(b,broker,spec,tmp_path,wall=15,sandbox=sandbox,guest_env=env)
    assert info.exit_code==0,(directory/'guest.stderr').read_text()
    assert parsed.subtype=='dev_completed' and b.result['security_boundary'] is False
    proof=read_json(s.root/'agent-backend.json')['record']['isolation_proof']
    assert proof['functional_path_probe'] is True and proof['leaks']==proof['unwritable_workspace']==0
    assert proof['writable_readonly']==3  # Actually measured on test-owned dirs, not fabricated.
    assert all('HIDDEN '+path in proof['actual_probe_lines'] for path in proof['masked_paths'])
    assert 'WRITABLE '+spec.cwd in proof['actual_probe_lines']
    print('ACTUAL_PROOT_SUCCESS_PROOF',json.dumps(proof,sort_keys=True))
    assert len(calls)==3 and broker.attempts==1


def test_actual_proot_unmasked_private_ledger_rejects_before_host_loop(tmp_path):
    b,s,broker,spec,calls=backend_fixture(tmp_path)
    sandbox,env,actual_check=real_proot_fixture(tmp_path,s,expose_ledger=True)
    proof=actual_check(spec)
    assert proof['functional_path_probe'] is True and proof['leaks']==1 and proof['ok'] is False
    assert 'LEAK '+str(s.root) in proof['actual_probe_lines']
    print('ACTUAL_PROOT_FAILURE_PROOF',json.dumps(proof,sort_keys=True))
    # Consume that same actual failing proof once, no repeated guest probe.
    b.isolation_check=lambda spec:proof
    with pytest.raises(ValueError,match='PRoot launch/mask/workspace'):
        with b.session(spec,tmp_path): pass
    assert b.thread is None and not calls and broker.attempts==0


@pytest.mark.parametrize('field',[
    'security_boundary','functional_path_probe','acknowledge_weak_isolation','ro_soft',
    'checked_masks','leaks','umounted','writable_readonly','unwritable_workspace',
    'readonly_enforced','network_isolated','pid_isolated','uid_isolated','degraded',
])
def test_proot_missing_actual_check_field_refused(tmp_path,field):
    b,s,broker,spec,calls=backend_fixture(tmp_path)
    proof=proot_proof(s);del proof[field]
    b.isolation_check=lambda spec:proof
    with pytest.raises(ValueError,match='PRoot launch/mask/workspace'):
        with b.session(spec,tmp_path): pass
    assert b.thread is None and not calls


def test_actual_proot_launch_failure_never_authorizes_host_thread(tmp_path):
    from datafarm.adapters.sandbox import run_probe
    b,s,broker,spec,calls=backend_fixture(tmp_path)
    sandbox,env,actual_check=real_proot_fixture(tmp_path,s)
    invalid=sandbox.replace(proot_bin=str(tmp_path/'not-a-proot-binary'))
    checked=run_probe(invalid,masked=[str(s.root)],writable_dirs=[spec.cwd],env=env,timeout=2)
    proof={**proot_proof(s),'ok':checked.ok,'functional_path_probe':False,'error':checked.error,
           'leaks':len(checked.leaks),'unwritable_workspace':len(checked.unwritable_workspace)}
    assert checked.ok is False and checked.error
    b.isolation_check=lambda spec:proof
    with pytest.raises(ValueError,match='PRoot launch/mask/workspace'):
        with b.session(spec,tmp_path): pass
    assert b.thread is None and not calls and broker.attempts==0


@pytest.mark.parametrize('reason',['foreign host','round lifecycle closed','source changed'])
def test_actual_runner_gate_callback_refusal_before_thread(tmp_path,reason):
    b,s,broker,spec,calls=backend_fixture(tmp_path)
    def current_runner_preflight(spec):
        raise RuntimeError(reason)
    b.isolation_check=current_runner_preflight
    with pytest.raises(RuntimeError,match=reason):
        with b.session(spec,tmp_path): pass
    assert b.thread is None and not calls and broker.attempts==0
    assert not (s.root/'agent-backend.json').exists()
