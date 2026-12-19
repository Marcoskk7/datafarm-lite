# Source reader/CLI fixtures only, not actual robot task qualification.
from copy import deepcopy
import json
from types import SimpleNamespace
import pytest
from datafarm.entry import phase35 as entry
from datafarm.entry import phase35_grounding
from datafarm.entry.scene_rollout import SceneActions
from datafarm.task import capabilities
from datafarm.kernel.store import ArtifactStore


def setup(tmp_path,monkeypatch):
    work=tmp_path/'source';work.mkdir()
    for name in ('prepared','layout','check','native-config'):
        (work/(name+'.json')).write_text('{}')
    budget={'max_actions':10,'max_steps':100,'max_wall_s':5}
    host=SimpleNamespace(control_step=0,step_attempts=0,service=SimpleNamespace(calls=0))
    seen=[]
    scene_ref={'kind':'ir.scene-graph','media_type':'application/json','sha256':'a'*64}
    capability={'fixture_only':True}
    monkeypatch.setattr(phase35_grounding,'checked_factory',lambda *a:(lambda:host,{}, {'scene_graph':scene_ref}))
    def read(store,ref,actual,actions,**kwargs):
        assert ref==scene_ref and actual is host and isinstance(actions,SceneActions)
        assert actions._api is host and actions._host is host
        seen.append(kwargs)
        return deepcopy(capability)
    monkeypatch.setattr(capabilities,'native_from_host',read)
    kwargs=dict(work=work,layout_path=work/'layout.json',check_path=work/'check.json',
                native_config=work/'native-config.json',budgets=budget,output=tmp_path/'output')
    return kwargs,host,seen


def test_entry_calls_native_factory_no_reset_step_model_or_qualification(tmp_path,monkeypatch):
    kwargs,host,seen=setup(tmp_path,monkeypatch)
    result=entry.native_capability_inputs(**kwargs,class_name='Expert')
    assert seen==[{'budgets':kwargs['budgets'],'class_name':'Expert'}]
    assert result['task_qualified'] is False and result['collection_authorized'] is False
    assert result['formal_task_success']=='not_evaluated'
    assert result['reset_called'] is False and result['control_steps']==result['step_attempts']==0
    assert result['initialization']=='compiled_initialization_unsettled'
    assert json.loads((kwargs['output']/'capabilities.json').read_text())=={'fixture_only':True}
    assert result['capability_ref']['kind']=='task-capabilities'
    with pytest.raises(ValueError,match='already used'):
        entry.native_capability_inputs(**kwargs)
    assert len(seen)==1


def test_entry_rejects_changed_public_source_before_completion(tmp_path,monkeypatch):
    kwargs,host,seen=setup(tmp_path,monkeypatch)
    old=capabilities.native_from_host
    def change(*a,**kw):
        result=old(*a,**kw);kwargs['layout_path'].write_text('{"changed":true}');return result
    monkeypatch.setattr(capabilities,'native_from_host',change)
    with pytest.raises(ValueError,match='source changed'):
        entry.native_capability_inputs(**kwargs)
    assert not (kwargs['output']/'result.json').exists()


@pytest.mark.parametrize('field',['control_step','step_attempts','calls'])
def test_read_capability_cannot_silently_execute_actions(tmp_path,monkeypatch,field):
    kwargs,host,seen=setup(tmp_path,monkeypatch)
    setattr(host.service if field=='calls' else host,field,1)
    with pytest.raises(ValueError,match='unexpectedly executed'):
        entry.native_capability_inputs(**kwargs)


def test_cli_delegates_existing_source_reader(tmp_path,monkeypatch,capsys):
    kwargs,host,seen=setup(tmp_path,monkeypatch)
    budget=tmp_path/'budgets.json';budget.write_text(json.dumps(kwargs['budgets']))
    args=['native-capabilities','--work',str(kwargs['work']),'--layout',str(kwargs['layout_path']),
          '--check',str(kwargs['check_path']),'--native-config',str(kwargs['native_config']),
          '--budgets',str(budget),'--output',str(kwargs['output'])]
    assert entry.main(args)==0
    assert json.loads(capsys.readouterr().out)['task_qualified'] is False
    assert len(seen)==1
