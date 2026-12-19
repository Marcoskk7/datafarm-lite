"""Host trust is operator-selected, never inferred from a live provider."""
import pytest
from datafarm.entry import judge_cli

def args(tmp_path):
    out=['build']
    for name in ['task','scene','observations','cases','provider-config','work']:
        out += ['--'+name,str(tmp_path/name)]
    return out

def setup(monkeypatch):
    monkeypatch.setattr(judge_cli,'read_json',lambda _: {})
    monkeypatch.setattr(judge_cli,'build_input',lambda *a: {})

def test_absent_trust_is_not_inferred(monkeypatch,tmp_path):
    setup(monkeypatch); seen=[]
    monkeypatch.setattr(judge_cli,'configured_provider',lambda *a: object())
    class Compiler:
        def __init__(self,*a,**kw): seen.append(kw)
        def build(self,*a,**kw): return {'status':'frozen'}
    monkeypatch.setattr(judge_cli,'JudgeCompiler',Compiler)
    assert judge_cli.main(args(tmp_path))==0
    assert seen[0]['trusted_responses'] is None

def test_invalid_host_trust_rejected_before_provider(monkeypatch,tmp_path):
    setup(monkeypatch)
    monkeypatch.setattr(judge_cli,'configured_provider',lambda *a: pytest.fail('paid provider must not start'))
    with pytest.raises(SystemExit) as e:
        judge_cli.main(args(tmp_path)+['--provider-factory','datafarm.entry.research_provider:build_judge_provider','--responses-host-trust',str(tmp_path/'trust')])
    assert e.value.code==2

def test_trust_cannot_promote_default_cli(monkeypatch,tmp_path):
    setup(monkeypatch)
    monkeypatch.setattr(judge_cli,'configured_provider',lambda *a: pytest.fail('provider must not start'))
    with pytest.raises(SystemExit) as e:
        judge_cli.main(args(tmp_path)+['--responses-host-trust',str(tmp_path/'trust')])
    assert e.value.code==2
