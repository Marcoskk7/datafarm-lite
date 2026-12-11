"""Reproduction PRoot wiring/negative controls; fixtures are not Native05 acceptance."""
import copy
import json
import os
from pathlib import Path
import shutil
import sys
import sysconfig

import pytest
from datafarm.entry import reproduction as r
from datafarm.kernel.io import sha256_file
from tests.test_reproduction_runner import deployment_source


def config(tmp_path):
    lib = tmp_path/'stdlib'; lib.mkdir(); (lib/'os.py').write_text('# tiny software fixture')
    value = {'mode':'proot', 'acknowledge_weak_isolation':True,
             'executable':str(Path(sys.executable).resolve()),
             'python':str(Path(sys.executable).resolve()), 'stdlib':str(lib)}
    if sys.platform == 'linux' and os.getuid() == 0:
        value['run_as']={'uid':65534,'gid':65534}
    return value


@pytest.fixture
def runtime_binding(tmp_path, monkeypatch):
    from datafarm.adapters.sandbox import scene_proot
    # No executable stand-in is ever launched: hash/configuration unit tests only.
    monkeypatch.setattr(scene_proot.sys, 'platform', 'linux')
    if os.name != 'posix':
        monkeypatch.setattr(os, 'getuid', lambda:1000, raising=False)
        monkeypatch.setattr(os, 'getgid', lambda:1000, raising=False)
        # _host_path rejects Windows bind syntax; real Linux tests use it unchanged.
        monkeypatch.setattr(scene_proot, '_host_path', lambda p, **k:p.resolve(strict=True))
    value=config(tmp_path); path=tmp_path/'runtime.json'; path.write_text(json.dumps(value))
    return path, r.expert_runtime_binding(path)


def compat():
    return {'ptrace':'passed','rootfs':'dedicated-unbound-host-path-absent',
            'mapping':'rootfs-mapping-nonroot-ok','uid':1000,'gid':1000,'exit_code':7,
            'timed_out':True,'timeout_exit':-9,'security_boundary':False}


def proof(binding):
    actual=compat()
    actual.update(binding['configuration'].get('run_as',{}))
    return {'status':'PASS', 'expert_runtime':binding, 'execution_profile':'PROOT_COMPAT',
            'checks':[{'check_id':k,'status':'PASS','required':True,
                       'actual':actual if k=='proot.compat' else {'calls':1,'timeout_s':2}}
                      for k in ('proot.compat','worker.ipc','worker.ipc-timeout','resource.closure','native-egl')]}


def execution_files(tmp_path, binding):
    r.write_new(tmp_path/'deployment-config.json',{'expert_runtime':binding['configuration'],'expert_runtime_dependencies':binding['dependencies']})
    r.write_new(tmp_path/'preflight.json',proof(binding))
    r.write_new(tmp_path/'broker/harness-job.json',{'isolation_backend':'proot','isolation':'weak',
        'security_boundary':False,'sim_exit':0})
    r.write_new(tmp_path/'broker-exit.json',{'exit':0})
    return {'expert_runtime':binding,'execution_profile':'PROOT_COMPAT'}, {'execution_runtime':r.episode_runtime(binding['runtime'],binding['dependencies'])}


@pytest.mark.parametrize('change',['ack','root-no-user','uid-zero','uid-bool','extra','mode','unavailable'])
def test_runtime_rejects_invalid_explicit_input(runtime_binding, monkeypatch, change):
    from datafarm.adapters.sandbox import scene_proot
    path,binding=runtime_binding; value=copy.deepcopy(binding['configuration'])
    if change=='ack':value['acknowledge_weak_isolation']=False
    elif change=='root-no-user':
        monkeypatch.setattr(os,'getuid',lambda:0); value.pop('run_as',None)
    elif change=='uid-zero':value['run_as']={'uid':0,'gid':65534}
    elif change=='uid-bool':value['run_as']={'uid':True,'gid':65534}
    elif change=='extra':value['require_readonly']=True
    elif change=='mode':value['mode']='bwrap'
    else:value['executable']=str(path.parent/'not-installed')
    path.write_text(json.dumps(value))
    with pytest.raises((ValueError,OSError)):r.expert_runtime_binding(path)


@pytest.mark.parametrize('change',['document','stdlib','record','launcher'])
def test_immutable_runtime_hashes_and_resume(runtime_binding, tmp_path, monkeypatch, change):
    path,binding=runtime_binding
    stages=r.Stages(tmp_path/'owned',{'expert_runtime':binding})
    before=stages.path.read_bytes()
    if change=='document':path.write_text(path.read_text()+'\n')
    elif change=='stdlib':(Path(binding['configuration']['stdlib'])/'os.py').write_text('changed')
    elif change=='record':binding=copy.deepcopy(binding);binding['runtime']['python_sha256']='0'*64
    else:binding=copy.deepcopy(binding);binding['scene_proot_sha256']='0'*64
    with pytest.raises(ValueError,match='runtime hash'):r.check_expert_runtime(binding)
    new=r.expert_runtime_binding(path)
    if change in ('document','stdlib'):
        with pytest.raises(ValueError,match='identity'):r.Stages(stages.output,{'expert_runtime':new},True)
    assert stages.path.read_bytes()==before


def fake_prerequisites(monkeypatch, binding, *, egl='PASS', resource='PASS', ipc='ok'):
    monkeypatch.setattr(r,'expert_runtime_binding',lambda p:binding)
    monkeypatch.setattr(r,'check_expert_runtime',lambda b:None)
    monkeypatch.setattr(r,'probe_environment',lambda *a,**kw:{'checks':[
        {'name':k,'level':2,'status':status,'detail':'actual prior failure','required':True}
        for k,status in [('tool:bwrap','BLOCKED'),('bwrap-namespaces','FAIL'),('native-egl',egl)]]})
    monkeypatch.setattr(r,'inventory',lambda:{'packages':{}})
    monkeypatch.setattr(r.subprocess,'run',lambda *a,**kw:__import__('types').SimpleNamespace(returncode=0,stdout='a'*40))
    monkeypatch.setattr(r,'restored_roots',lambda p:({},{}))
    monkeypatch.setattr(r,'verify_manifest',lambda *a:{'status':resource,'files':1,'total_bytes':1})
    monkeypatch.setattr(r,'probe_proot_compat',lambda c:compat())
    from datafarm.adapters.agent_harness import scene_execution
    calls=[]
    def worker(file, actions, **kw):
        calls.append(kw)
        if ipc=='fail':raise RuntimeError('IPC rejected')
        actions.observe()
        if 'while True' in file.read_text():raise TimeoutError('bounded worker')
    monkeypatch.setattr(scene_execution,'run_expert',worker)
    return calls


def test_explicit_proot_preflight_retains_bwrap_failure_not_required(runtime_binding, monkeypatch):
    path,binding=runtime_binding; calls=fake_prerequisites(monkeypatch,binding)
    result=r.preflight(r.ROOT,'native-mujoco',3,restored='fixture',expert_runtime=path)
    rows={x['check_id']:x for x in result['checks']}
    assert result['status']=='PASS' and result['execution_profile']=='PROOT_COMPAT'
    assert rows['bwrap-namespaces']['status']=='FAIL' and not rows['bwrap-namespaces']['required']
    assert len(calls)==2 and all(c['runtime']==binding['configuration'] for c in calls)
    assert result['expert_runtime']==binding


@pytest.mark.parametrize('failure',['egl','resource','ipc','compat'])
def test_proot_does_not_weaken_other_prerequisites(runtime_binding, monkeypatch, failure):
    path,binding=runtime_binding
    fake_prerequisites(monkeypatch,binding,egl='FAIL' if failure=='egl' else 'PASS',
                       resource='FAIL' if failure=='resource' else 'PASS',ipc='fail' if failure=='ipc' else 'ok')
    if failure=='compat':monkeypatch.setattr(r,'probe_proot_compat',lambda c:(_ for _ in ()).throw(RuntimeError('ptrace denied')))
    result=r.preflight(r.ROOT,'native-mujoco',3,restored='fixture',expert_runtime=path)
    assert result['status']=='FAIL'


def test_default_still_requires_bwrap(runtime_binding, monkeypatch):
    _,binding=runtime_binding; calls=fake_prerequisites(monkeypatch,binding)
    result=r.preflight(r.ROOT,'native-mujoco',3,restored='fixture')
    assert result['status']=='FAIL' and result['expert_runtime'] is None
    assert all(c['runtime'] is None for c in calls)
    assert next(x for x in result['checks'] if x['check_id']=='bwrap-namespaces')['required']


def test_native_failure_preserves_preflight_and_resume_identity(tmp_path, monkeypatch):
    restored=tmp_path/'restored'; out=tmp_path/'new'; manifest={'manifest_sha256':'a'*64}
    monkeypatch.setattr(r,'restored_roots',lambda p:(manifest,{'run':restored}))
    monkeypatch.setattr(r,'verify_manifest',lambda *a:{'status':'PASS'})
    monkeypatch.setattr(r,'inventory',lambda:{'packages':{}})
    monkeypatch.setattr(r.subprocess,'check_output',lambda *a,**kw:'a'*40)
    failure={'status':'FAIL','checks':[{'check_id':'worker.ipc','status':'FAIL'}]}
    monkeypatch.setattr(r,'preflight',lambda *a,**k:failure)
    with pytest.raises(ValueError,match='retained preflight'):r.native(restored,out)
    before=(out/'preflight.json').read_bytes(); run_before=(out/'run.json').read_bytes()
    monkeypatch.setattr(r,'preflight',lambda *a,**k:(_ for _ in ()).throw(AssertionError('no replay')))
    with pytest.raises(ValueError,match='retained preflight'):r.native(restored,out,resume=True)
    assert (out/'preflight.json').read_bytes()==before and (out/'run.json').read_bytes()==run_before


@pytest.mark.parametrize('change',['mode','weak','security','exit','sim-exit','runtime','episode','preflight','coverage','compat','identity','profile'])
def test_execution_cross_binding_rejects_tamper(runtime_binding, tmp_path, change):
    _,binding=runtime_binding; run=tmp_path/'run';inputs,setup=execution_files(run,binding)
    assert r.audit_expert_execution(run,inputs,setup)['profile']=='PROOT_COMPAT'
    def mutate(path, fn):
        v=r.read(path); fn(v); path.write_text(json.dumps(v))
    if change=='mode':mutate(run/'broker/harness-job.json',lambda v:v.update(isolation_backend='bwrap'))
    elif change=='weak':mutate(run/'broker/harness-job.json',lambda v:v.update(isolation='ok'))
    elif change=='security':mutate(run/'broker/harness-job.json',lambda v:v.update(security_boundary=True))
    elif change=='exit':mutate(run/'broker-exit.json',lambda v:v.update(exit=7))
    elif change=='sim-exit':mutate(run/'broker/harness-job.json',lambda v:v.update(sim_exit=7))
    elif change=='runtime':mutate(run/'deployment-config.json',lambda v:v['expert_runtime'].update(mode='bwrap'))
    elif change=='episode':setup['execution_runtime']=dict(binding['runtime'],python_sha256='0'*64)
    elif change=='preflight':mutate(run/'preflight.json',lambda v:v['expert_runtime'].update(stdlib_sha256='0'*64))
    elif change=='coverage':mutate(run/'preflight.json',lambda v:v['checks'].pop())
    elif change=='compat':mutate(run/'preflight.json',lambda v:v['checks'][0]['actual'].update(exit_code=0))
    elif change=='identity':mutate(run/'preflight.json',lambda v:v['checks'][0]['actual'].update(uid=0))
    else:inputs.pop('execution_profile')
    with pytest.raises(ValueError):r.audit_expert_execution(run,inputs,setup)


def test_default_bwrap_rejects_weak_runtime(runtime_binding, tmp_path):
    _,binding=runtime_binding;run=tmp_path/'run';inputs,setup=execution_files(run,binding)
    with pytest.raises(ValueError,match='bwrap'):r.audit_expert_execution(run,{},setup)


def test_proot_deployment_and_actual_outer_backend_script(runtime_binding, deployment_source):
    _,binding=runtime_binding
    run,store,setup,roots,inputs,bundle,anchor,*_=deployment_source
    inputs.update(expert_runtime=binding,execution_profile='PROOT_COMPAT',python=sys.executable,root=str(r.ROOT))
    setup['execution_runtime']=r.episode_runtime(binding['runtime'],binding['dependencies'])
    job=r.read(run/'broker/harness-job.json');job.update(isolation_backend='proot',isolation='weak',security_boundary=False)
    (run/'broker/harness-job.json').write_text(json.dumps(job))
    config_value=r.native_deployment_config(run/'scene',setup['task_ref'],setup['task_contract_ref'],bundle,anchor,
                                             expert_runtime=binding['configuration'],runtime_dependencies=binding['dependencies'])
    (run/'deployment-config.json').write_text(json.dumps(config_value));digest=sha256_file(run/'deployment-config.json')
    argv=[sys.executable,'-m','datafarm.entry.scene_job','--factory',str(r.ROOT/'src/datafarm/entry/native_scene_rollout.py'),
          '--factory-sha256',inputs['factory_sha256'],'--config',str(run/'deployment-config.json'),
          '--expert','{run_dir}/expert_snapshot.py:{expert_class}','--seed','{seed}',
          '--attempt-id','{attempt_id}','--output','{run_dir}/native-parent/native','--config-sha256',digest]
    bound={'isolation':{'rollout':{'mode':'proot','acknowledge_weak_isolation':True}},
           'verifier':{'judge_bundle':{'directory':str(bundle),'sha256':anchor}},
           'rollout':{'trusted_scene':{'entry':'datafarm.entry.scene_job','configuration_sha256':digest,
                      'factory_sha256':inputs['factory_sha256']},'sim':{'argv':argv,'writable_run_subdirs':['native-parent']},
                      'verdict':{'schema':'judge-result/1'}}}
    (run/'adapter.json').write_text(json.dumps(bound))
    assert r.audit_deployment_inputs(run,store,setup,roots,inputs,bundle,anchor)['runtime_binding']=='PASS'
    from datafarm.expert.rollout import LocalRolloutBackend,AttemptSpec
    class Adapter:
        raw=bound;rollout=bound['rollout']
        def isolation(self, n):return bound['isolation'][n]
        def shell_paths(self, p):return p
        def x(self, value, **kw):
            kw.pop('keep_env',None)
            return [s.format(**kw) for s in value] if isinstance(value,list) else value.format(**kw)
    backend=LocalRolloutBackend(Adapter(),masked=[str(bundle)])
    script=backend.write_job(AttemptSpec('attempt.phase2.native.101','dev',101,'Expert',run/'broker','job.native'))
    text=script.read_text()
    assert 'XH_BACKEND=proot' in text and 'datafarm.entry.scene_job' in text
    assert 'ISO=weak; SECURITY_BOUNDARY=false' in text
    assert 'exec(' not in text and 'expert_snapshot.py:Expert' in text
    # Hash/command audit cannot silently re-label the guest as strong bwrap.
    bound['rollout']['sim']['argv']+=['--expert-isolation','bwrap']
    (run/'adapter.json').write_text(json.dumps(bound))
    with pytest.raises(ValueError):r.audit_deployment_inputs(run,store,setup,roots,inputs,bundle,anchor)


@pytest.mark.parametrize('command',['native','preflight'])
def test_cli_explicit_runtime_is_forwarded(tmp_path, monkeypatch, command):
    called=[]
    (tmp_path/'runtime').write_text('{}')
    monkeypatch.setattr(r,'native',lambda *a,**k:called.append(k) or {'status':'PASS'})
    monkeypatch.setattr(r,'preflight',lambda *a,**k:called.append(k) or {'status':'PASS'})
    args=[command,'--output',str(tmp_path/'out'),'--expert-runtime',str(tmp_path/'runtime')]
    args+=['--restored',str(tmp_path/'restored')] if command=='native' else ['--profile','native-mujoco']
    assert r.main(args)==0 and called[0]['expert_runtime']==tmp_path/'runtime'


REAL_PROOT=pytest.mark.skipif(sys.platform!='linux' or shutil.which('proot') is None,
                             reason='requires real local Linux PRoot; never a Production acceptance')


@REAL_PROOT
def test_real_proot_compat_and_worker_ipc(tmp_path, monkeypatch):
    from datafarm.adapters.agent_harness import scene_execution
    value={'mode':'proot','acknowledge_weak_isolation':True,'executable':shutil.which('proot'),
           'python':'/usr/bin/python3','stdlib':sysconfig.get_path('stdlib',vars={'base':'/usr','platbase':'/usr'})}
    # Use system worker stdlib, not the test venv's interpreter configuration.
    import subprocess
    value['stdlib']=subprocess.check_output(['/usr/bin/python3','-c','import sysconfig; print(sysconfig.get_path("stdlib"))'],text=True).strip()
    if os.getuid()==0:value['run_as']={'uid':65534,'gid':65534}
    actual=r.probe_proot_compat(value)
    assert actual['exit_code']==7 and actual['timed_out'] and actual['security_boundary'] is False
    monkeypatch.setattr(scene_execution,'probe_available',lambda _:(_ for _ in ()).throw(AssertionError('no bwrap fallback')))
    p=tmp_path/'expert.py';p.write_text('def run(actions):\n    assert actions.observe()["canary"]==7\n')
    class Actions:
        calls=0
        def observe(self):self.calls+=1;return {'canary':7}
    actions=Actions();scene_execution.run_expert(p,actions,timeout_s=10,max_calls=1,runtime=value,expected_source=p.read_bytes())
    assert actions.calls==1
    p.write_text('def run(actions):\n    raise ValueError("private-detail-must-not-echo")\n')
    with pytest.raises(scene_execution.ExpertRaised, match='exception: ValueError') as error:
        scene_execution.run_expert(p,Actions(),timeout_s=10,max_calls=1,runtime=value,expected_source=p.read_bytes())
    assert 'private-detail-must-not-echo' not in str(error.value)
    p.write_text('def run(actions):\n    actions.observe()\n    while True:\n        pass\n')
    actions=Actions()
    with pytest.raises(TimeoutError):scene_execution.run_expert(p,actions,timeout_s=2,max_calls=1,runtime=value,expected_source=p.read_bytes())
    assert actions.calls==1


def test_legacy_dictionary_run_keeps_old_scope(runtime_binding, tmp_path):
    _, binding = runtime_binding
    run = tmp_path/'legacy'
    inputs, setup = execution_files(run, binding)
    inputs = {'expert_runtime':binding['configuration'], 'expert_runtime_record':binding['runtime'],
              'expert_runtime_dependencies':binding['dependencies']}
    old = proof(binding)
    old.pop('expert_runtime');old.pop('execution_profile')
    old['checks']=[r for r in old['checks'] if r['check_id'] not in ('proot.compat','worker.ipc-timeout')]
    next(row for row in old['checks'] if row['check_id']=='worker.ipc')['actual']={
        'runtime':binding['runtime'],'mode':'proot','isolation':'weak','security_boundary':False}
    (run/'preflight.json').write_text(json.dumps(old))
    result=r.audit_expert_execution(run,inputs,setup)
    assert result['profile']=='legacy-proot-dictionary' and result['security_boundary'] is False
    # Claiming the new profile does not waive the two missing canaries.
    inputs['execution_profile']='PROOT_COMPAT'
    with pytest.raises(ValueError):r.audit_expert_execution(run,inputs,setup)


@pytest.mark.parametrize('change',['bytecode','libpython'])
def test_path_binding_detects_executable_dependency_drift(runtime_binding,change):
    path,binding=runtime_binding
    lib=Path(binding['configuration']['stdlib'])
    target=lib/'__pycache__/hidden.pyc' if change=='bytecode' else lib.parent/'libpython-fixture.so'
    target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(b'changed executable input')
    with pytest.raises(ValueError,match='runtime hash'):r.check_expert_runtime(binding)


@pytest.mark.parametrize('change',['ipc-runtime','dependencies','episode'])
def test_real_legacy_format_still_rejects_identity_drift(runtime_binding,tmp_path,change):
    _,binding=runtime_binding;run=tmp_path/'legacy';inputs,setup=execution_files(run,binding)
    inputs={'expert_runtime':binding['configuration'],'expert_runtime_record':binding['runtime'],
            'expert_runtime_dependencies':binding['dependencies']}
    old={'status':'PASS','checks':[{'check_id':k,'status':'PASS','required':True,
        'actual':{'mode':'proot','isolation':'weak','security_boundary':False,'runtime':binding['runtime']} if k=='worker.ipc' else 'passed'}
        for k in ('worker.ipc','resource.closure','native-egl')]}
    assert 'expert_runtime' not in old
    (run/'preflight.json').write_text(json.dumps(old))
    assert r.audit_expert_execution(run,inputs,setup)['profile']=='legacy-proot-dictionary'
    if change=='ipc-runtime':
        old['checks'][0]['actual']['runtime']=dict(binding['runtime'],python_sha256='0'*64)
        (run/'preflight.json').write_text(json.dumps(old))
    elif change=='dependencies':inputs['expert_runtime_dependencies']=dict(binding['dependencies'],sha256='0'*64)
    else:setup['execution_runtime']=dict(setup['execution_runtime'],security_boundary=True)
    with pytest.raises(ValueError):r.audit_expert_execution(run,inputs,setup)
