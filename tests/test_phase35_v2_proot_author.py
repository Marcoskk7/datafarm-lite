# PRoot functional compatibility and truthful weak audit, not secure admission.
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from datafarm.expert.adapter import validate_proot_author
from datafarm.expert.util import ConfigError, HarnessError
from datafarm.expert.round import RoundRunner, agent_sandbox
from datafarm.adapters.sandbox import SandboxSpec


def iso():
    return {'mode':'proot','acknowledge_weak_isolation':True,'base':'allowlist',
            'proot_bin':'/runtime/proot'}


def test_author_selected_explicitly_without_credentials_or_security_claim():
    assert validate_proot_author(iso(),{'auth':{}})


@pytest.mark.parametrize('change',[{'acknowledge_weak_isolation':False},{'base':'root_ro'},
    {'share_net':False},{'run_as':{'uid':65534,'gid':65534}}, {'fallback':'bwrap'},
    {'proot_bin':'relative'}, {'require_readonly':True}])
def test_unsupported_guarantee_or_implicit_backend_rejected(change):
    with pytest.raises(ConfigError):validate_proot_author({**iso(),**change},{})


@pytest.mark.parametrize('auth',[{'env_passthrough':['API_KEY']},{'ro_bind':[{'src':'/private'}]}])
def test_provider_credentials_never_enter_author(auth):
    with pytest.raises(ConfigError,match='credentials'):validate_proot_author(iso(),{'auth':auth})


def adapter():
    return SimpleNamespace(isolation=lambda _:iso(),readable_paths=lambda:[],protected_paths=lambda:[],
        _paths=lambda x:x,agent={})


def paths(tmp_path):
    return SimpleNamespace(**{name:tmp_path/name for name in ('round_json','brief','bin_dir','handoff_in',
        'references','broker','rollouts','submissions','ledger','workspace','agent_home','requests','tmp','harness','holdout_seeds')})


def test_original_author_sandbox_passes_proot_binary_without_fallback(tmp_path,monkeypatch):
    seen=[]
    def resolve(spec,**kwargs):
        seen.append((spec,kwargs));return spec
    monkeypatch.setattr('datafarm.expert.round.resolve_spec',resolve)
    s=agent_sandbox(adapter(),paths(tmp_path))
    assert s.mode=='proot' and s.proot_bin=='/runtime/proot' and s.ro_soft
    assert seen[0][1]=={'fallback':None,'allow_degraded':False}
    with pytest.raises(HarnessError,match='cannot switch'):
        agent_sandbox(adapter(),paths(tmp_path),override='bwrap')


def probe_runner(tmp_path,monkeypatch,missing=False,leak=False):
    r=object.__new__(RoundRunner);r.paths=paths(tmp_path);r.adapter=adapter()
    r.sandbox=SandboxSpec(mode='proot',ro_soft=True)
    r.state=SimpleNamespace(data={'isolation':{}},save=Mock(),violation=Mock())
    r.events=SimpleNamespace(emit=Mock());r._now=lambda:0;r._base_env=lambda:{};r.fatal=None
    def probe(spec,**kwargs):
        return SimpleNamespace(mode='proot',ok=not leak,degraded=False,ro_soft=True,
            leaks=['private'] if leak else [],umounted=[],writable_readonly=['readonly'],
            unwritable_workspace=[],error=None,lines=[] if missing else ['HIDDEN '+p for p in kwargs['masked']],
            to_dict=lambda:{'fixture':True})
    monkeypatch.setattr('datafarm.expert.round.run_probe',probe)
    return r


def test_original_probe_accepts_functional_paths_but_never_strong_boundary(tmp_path,monkeypatch):
    r=probe_runner(tmp_path,monkeypatch)
    assert r._probe_isolation()
    record=r.state.data['isolation']['agent']
    assert record['functional_path_probe'] is True and record['writable_readonly']==1
    assert record['security_boundary'] is False and record['readonly_enforced'] is False
    assert record['network_isolated']==record['pid_isolated']==record['uid_isolated']==False


@pytest.mark.parametrize('missing,leak',[(True,False),(False,True)])
def test_proot_missing_mask_or_leak_fails_before_author(tmp_path,monkeypatch,missing,leak):
    r=probe_runner(tmp_path,monkeypatch,missing,leak)
    assert not r._probe_isolation() and r.fatal
    assert r.state.data['isolation']['agent']['security_boundary'] is False


def test_complete_task_adapter_accepts_explicit_weak_author_not_fallback(tmp_path):
    from xh_helpers import write_adapter
    from datafarm.expert.adapter import TaskAdapter
    import json
    write_adapter(tmp_path)
    raw=json.loads((tmp_path/'adapter.json').read_text())
    raw['isolation']['agent']=iso()
    adapter=TaskAdapter(raw,tmp_path/'adapter.json')
    assert adapter.isolation('agent')['mode']=='proot'
    broken=deepcopy(raw);broken['isolation']['agent']['acknowledge_weak_isolation']=False
    with pytest.raises(ConfigError):TaskAdapter(broken,tmp_path/'adapter.json')
