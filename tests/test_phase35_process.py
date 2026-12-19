"""CPU contract tests, including real stdlib subprocess IPC. No physical qualification."""
import json
import subprocess
import pytest

from datafarm.adapters.agent_harness.scene_execution import run_expert, ExpertAuditRejected
from datafarm.adapters.sandbox.scene_runtime import validate_runtime
from datafarm.entry import phase35, reproduction
from datafarm.expert.adapter import TaskAdapter
from datafarm.expert.rollout import AttemptSpec, build_job_script
from datafarm.expert.util import ConfigError
from test_phase35_v2_routing import config
from test_phase35_v2_proot_dev_admission import raw

PROCESS = {'mode':'process','acknowledge_weak_isolation':True}


def test_real_process_ipc_and_audit(tmp_path):
    path = tmp_path/'policy.py'
    path.write_text('def run(actions):\n    assert actions.observe()["x"] == 17\n')
    class Host:
        calls = 0
        def observe(self):
            self.calls += 1
            return {'x':17}
    host = Host()
    run_expert(path, host, timeout_s=5, max_calls=1, runtime=PROCESS, expected_source=path.read_bytes())
    assert host.calls == 1
    with pytest.raises(ValueError, match='differs'):
        run_expert(path, host, timeout_s=5, max_calls=1, runtime=PROCESS, expected_source=b'')
    path.write_text('import os\ndef run(actions):\n    return None\n')
    with pytest.raises(ExpertAuditRejected):
        run_expert(path, host, timeout_s=5, max_calls=1, runtime=PROCESS)
    assert host.calls == 1


@pytest.mark.parametrize('value',[{}, {'acknowledge_weak_isolation':1},
                                   {'fallback':'none'}, {'security_boundary':True}])
def test_explicit_only(value):
    with pytest.raises(ValueError):
        validate_runtime({'mode':'process', **value})


def test_runtime_record(tmp_path):
    path=tmp_path/'runtime.json'
    path.write_text(json.dumps(PROCESS))
    binding=reproduction.expert_runtime_binding(path)
    assert binding['mode']=='process' and binding['runtime']['security_boundary'] is False
    reproduction.check_expert_runtime(binding)
    path.write_text(json.dumps(PROCESS)+'\n')
    with pytest.raises(ValueError):
        reproduction.check_expert_runtime(binding)


def test_process_broker_dev_only(tmp_path):
    value,path=raw(tmp_path)
    value['isolation']['rollout']=PROCESS
    with pytest.raises(ConfigError):
        TaskAdapter(value,path)
    value['rollout']['sim']['argv']+=['--expert-isolation','process']
    del value['rollout']['judge'], value['rollout']['verdict']
    adapter=TaskAdapter(value,path)
    def make(purpose):
        return build_job_script(adapter,AttemptSpec('a-0001',purpose,0,'ToyExpert',tmp_path/'attempt','cpu'),masked=[])
    script=make('dev')
    assert 'XH_BACKEND=process' in script and 'SECURITY_BOUNDARY=false' in script
    assert 'FORMAL_JUDGE_MUST_NOT_RUN' not in script
    subprocess.run(['/bin/bash','-n'],input=script,text=True,check=True)
    with pytest.raises(ConfigError,match='DEV_ONLY'):
        make('holdout')


def test_dev_route():
    names=['task-plan','grounding','expert']
    stages=phase35.routed_config(config(names),'dev-only').stages
    assert stages[-1].command[-1]=='--require-dev-only'
    assert stages[-1].requires_approval
    with pytest.raises(ValueError):
        phase35.routed_config(config(names+['holdout']),'dev-only')
    with pytest.raises(ValueError):
        phase35.routed_config(config(names),'develop')


def test_convert_pinned_dev_adapter_without_proot(tmp_path):
    from datafarm.entry.phase35_process import prepare
    from datafarm.kernel.io import sha256_file
    value,path=raw(tmp_path)
    value['isolation']['agent']={'mode':'proot','acknowledge_weak_isolation':True}
    config=path.parent/'native.json'
    config.write_text('{"dev_only":true}')
    argv=value['rollout']['sim']['argv']
    argv[argv.index('--config')+1]=str(config)
    argv[argv.index('--factory')+1]='/old/native_scene_rollout.py'
    argv[argv.index('--config-sha256')+1]=sha256_file(config)
    value['rollout']['trusted_scene']['configuration_sha256']=sha256_file(config)
    path.write_text(json.dumps(value))
    output=path.parent/'process.json'
    prepare(path,output)
    prepare(path,output)
    adapter=TaskAdapter.load(output)
    assert adapter.isolation('agent')==adapter.isolation('rollout')==PROCESS
    assert json.loads(path.read_text())==value
    assert config.read_text()=='{"dev_only":true}'
    config.write_text('{"dev_only":false}')
    with pytest.raises(ValueError,match='Pinned'):
        prepare(path,output)
