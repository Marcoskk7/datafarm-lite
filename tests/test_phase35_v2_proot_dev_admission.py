"""Purpose-bound PRoot DEV_ONLY admission; no model/physics/frozen Judge fixture."""
from copy import deepcopy
import subprocess
import sys

import pytest

from datafarm.expert.adapter import TaskAdapter, validate_proot_rollout
from datafarm.expert.rollout import AttemptSpec, build_job_script
from datafarm.expert.util import ConfigError
from xh_helpers import write_adapter


def raw(tmp_path):
    adapter=write_adapter(tmp_path/'task')
    value=deepcopy(adapter.raw)
    value['isolation']['rollout']={'mode':'proot','acknowledge_weak_isolation':True}
    value['rollout']={'backend':'local','dev_only':True,
        'dev_outcome':{'schema':'execution-summary/1','file':'native/execution-summary.json'},
        'trusted_scene':{'entry':'datafarm.entry.scene_job','configuration_sha256':'a'*64,'factory_sha256':'b'*64},
        'sim':{'argv':[sys.executable,'-m','datafarm.entry.scene_job',
            '--factory','/fixture/factory','--factory-sha256','b'*64,
            '--config','/fixture/config','--config-sha256','a'*64,
            '--expert','{expert_file}','--seed','{seed}',
            '--attempt-id','{attempt_id}','--output','{run_dir}/native'], 'cwd':'{run_dir}'},
        'judge':[{'name':'must-not-run','argv':['/bin/false','FORMAL_JUDGE_MUST_NOT_RUN']}],
        'verdict':{'schema':'judge-result/1','file':'verdict.json','success':'success'}}
    return value,adapter.path


def test_dev_only_adapter_and_original_job_script_no_judge(tmp_path):
    value,path=raw(tmp_path)
    adapter=TaskAdapter(value,path)
    assert 'judge_bundle' not in adapter.verifier
    assert validate_proot_rollout(value,purpose='dev')
    spec=AttemptSpec('a-0001','dev',0,'ToyExpert',tmp_path/'attempt','software-admission')
    script=build_job_script(adapter,spec,masked=['/fixture/private'])
    assert 'FORMAL_JUDGE_MUST_NOT_RUN' not in script
    assert 'datafarm.entry.scene_job' in script and '--config-sha256' in script
    assert 'SECURITY_BOUNDARY=false' in script and 'XH_BACKEND=proot' in script
    result=subprocess.run(['/bin/bash','-n'],input=script,text=True,capture_output=True)
    assert result.returncode==0,result.stderr


@pytest.mark.parametrize('purpose',[None,'holdout','formal','submit','validation','DEV'])
def test_dev_config_cannot_enter_formal_even_with_judge_marker(tmp_path,purpose):
    value,path=raw(tmp_path)
    value['verifier']['judge_bundle']={'marker':'not a freeze'}
    with pytest.raises(ConfigError,match='DEV_ONLY.*formal/holdout/submit'):
        validate_proot_rollout(value,purpose=purpose)


def test_original_job_builder_rejects_holdout_for_dev_adapter(tmp_path):
    value,path=raw(tmp_path);adapter=TaskAdapter(value,path)
    spec=AttemptSpec('a-0001','holdout',0,'ToyExpert',tmp_path/'attempt','not-authorized')
    with pytest.raises(ConfigError,match='DEV_ONLY'):
        build_job_script(adapter,spec,masked=[])
    assert not spec.run_dir.exists()


@pytest.mark.parametrize('enabled',[False,None,1,'true'])
def test_dev_exception_needs_exact_host_boolean(tmp_path,enabled):
    value,_=raw(tmp_path);value['rollout']['dev_only']=enabled
    with pytest.raises(ConfigError):validate_proot_rollout(value,purpose='dev')


@pytest.mark.parametrize('change',[None,{}, {'schema':'wrong','file':'summary.json'},
    {'schema':'execution-summary/1','file':'/absolute'},
    {'schema':'execution-summary/1','file':'../escape'},
    {'schema':'execution-summary/1','file':'.'},
    {'schema':'execution-summary/1','file':'summary\n.json'},
    {'schema':'execution-summary/1','file':'summary.json','extra':True}])
def test_dev_exception_needs_valid_dev_outcome(tmp_path,change):
    value,_=raw(tmp_path);value['rollout']['dev_outcome']=change
    with pytest.raises(ConfigError,match='dev_outcome'):validate_proot_rollout(value,purpose='dev')


@pytest.mark.parametrize('change',['command','pin','isolation','missing_trusted'])
def test_dev_keeps_trusted_command_pin_and_weak_isolation_gate(tmp_path,change):
    value,_=raw(tmp_path)
    if change=='command':value['rollout']['sim']['argv'][2]='arbitrary.command'
    elif change=='pin':value['rollout']['sim']['argv'][6]='c'*64
    elif change=='isolation':value['isolation']['rollout']['acknowledge_weak_isolation']=False
    else:del value['rollout']['trusted_scene']
    with pytest.raises(ConfigError):validate_proot_rollout(value,purpose='dev')


@pytest.mark.parametrize('purpose',[None,'dev','holdout'])
def test_formal_config_still_requires_frozen_judge(tmp_path,purpose):
    value,path=raw(tmp_path);del value['rollout']['dev_only']
    with pytest.raises(ConfigError,match='independently frozen structured Judge'):
        validate_proot_rollout(value,purpose=purpose)
    with pytest.raises(ConfigError,match='independently frozen structured Judge'):
        TaskAdapter(value,path)
