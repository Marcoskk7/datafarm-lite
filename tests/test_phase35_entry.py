# Composition routing tests, never model/physical acceptance.
import pytest
from datafarm.entry import judge_cli

def test_default_transport_preserved(monkeypatch):
    seen=[]
    monkeypatch.setattr(judge_cli, 'build_provider', lambda c: seen.append(c) or 'codex')
    assert judge_cli.configured_provider({'model':'fixed'}) == 'codex'
    assert seen == [{'model':'fixed'}]

def test_explicit_responses_existing_factory(monkeypatch):
    from datafarm.entry import research_provider
    seen=[]
    monkeypatch.setattr(research_provider, 'build_judge_provider', lambda c: seen.append(c) or 'responses')
    assert judge_cli.configured_provider({'model':'fixed'}, 'datafarm.entry.research_provider:build_judge_provider') == 'responses'
    assert seen == [{'model':'fixed'}]

def test_no_arbitrary_or_fallback_factory():
    with pytest.raises(ValueError, match='Unsupported'):
        judge_cli.configured_provider({}, 'untrusted:factory')

def test_cli_accepts_factory_before_provider(monkeypatch,tmp_path):
    monkeypatch.setattr(judge_cli,'read_json',lambda _: {})
    monkeypatch.setattr(judge_cli,'build_input',lambda *a: {})
    seen=[]
    monkeypatch.setattr(judge_cli,'configured_provider',lambda c,f: seen.append(f) or object())
    class Compiler:
        def __init__(self,*a,**k):pass
        def build(self,*a,**k):return {'status':'frozen'}
    monkeypatch.setattr(judge_cli,'JudgeCompiler',Compiler)
    args=['build']
    for flag in ['task','scene','observations','cases','provider-config','work']:
        args += ['--'+flag,str(tmp_path/flag)]
    args += ['--provider-factory','datafarm.entry.research_provider:build_judge_provider']
    assert judge_cli.main(args) == 0
    assert seen == ['datafarm.entry.research_provider:build_judge_provider']
