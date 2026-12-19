# DEV execution does not grant formal admission; fixtures only.
import pytest
from datafarm.entry.native_scene_rollout import validate_config
from datafarm.entry.scene_job import execute_job


def configuration(tmp_path):
    work=tmp_path/'work';work.mkdir()
    files={}
    for n in ('layout','native_config','expert_snapshot','check'):
        p=tmp_path/n;p.write_text('{}');files[n]=str(p)
    ref=lambda kind:{'kind':kind,'sha256':'a'*64,'media_type':'application/json'}
    return dict(work=str(work),**{n:v for n,v in files.items() if n!='check'},
        scene_check_by_seed={'101':files['check']},task_ref=ref('task-ir'),
        expert_budget={'timeout_s':1500,'max_calls':104},family='dev.single',dev_only=True)


def test_dev_configuration_without_frozen_contract(tmp_path):
    cfg=configuration(tmp_path)
    assert validate_config(cfg,seed=101)==cfg
    cfg['dev_only']=False
    with pytest.raises(ValueError,match='missing required'):validate_config(cfg,seed=101)


@pytest.mark.parametrize('key',['judge_freeze','task_contract_ref'])
def test_dev_cannot_claim_formal_contract(tmp_path,key):
    cfg=configuration(tmp_path);cfg[key]={}
    with pytest.raises(ValueError,match='cannot claim'):validate_config(cfg,seed=101)


@pytest.mark.parametrize('value',[1,'true',None])
def test_dev_marker_is_boolean(tmp_path,value):
    cfg=configuration(tmp_path);cfg['dev_only']=value
    with pytest.raises(ValueError,match='boolean'):validate_config(cfg,seed=101)


def test_dev_scene_requires_runtime_before_factory(tmp_path):
    called=[]
    with pytest.raises(ValueError,match='requires explicit execution runtime'):
        execute_job({'family':'dev.single','dev_only':True},lambda *a,**k:called.append(1),
            tmp_path/'expert.py',101,'dev.attempt',tmp_path/'out')
    assert called==[]
