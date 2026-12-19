"""Judge composition root: scripted ports test wiring, not model/physics evidence."""
from copy import deepcopy
import json
from pathlib import Path
import pytest
from datafarm.entry import judge_cli as cli


def base(tmp_path):
    flags = ['build']
    for k in ('task', 'scene', 'observations', 'cases', 'provider-config', 'work'):
        flags += ['--' + k, str(tmp_path / k)]
    return flags


def test_explicit_owners_reach_formal_compiler_and_dependencies(monkeypatch, tmp_path):
    owners = [{'id':'req','text':'original','owners':['task','host'],'status':'unverified'}]
    monkeypatch.setattr(cli, 'read_json', lambda p: owners if Path(p).name=='owners' else {})
    calls = []
    def build(*a, **kw):
        calls.append(('inputs', deepcopy(kw)))
        return {'bound':True}
    monkeypatch.setattr(cli, 'build_input', build)
    monkeypatch.setattr(cli, 'configured_provider', lambda *a: object())
    class Compiler:
        def __init__(self, *a, **kw): pass
        def build(self, inputs, work, deps, **kw):
            calls.append(('compiler',inputs,deps,kw)); return {'status':'frozen'}
    monkeypatch.setattr(cli, 'JudgeCompiler', Compiler)
    assert cli.main(base(tmp_path)+['--requirement-owners',str(tmp_path/'owners')])==0
    assert calls[0][1]['requirement_owners']==owners
    assert calls[1][2]['input-requirement-owners']==tmp_path/'owners'
    assert calls[1][3]['runtime_scene'] is None


@pytest.mark.parametrize('flags', [ ['--store','s'], ['--initial-state','s'],
    ['--runtime-config','s'], ['--store','s','--initial-state','s','--runtime-config','s'] ])
def test_partial_assembly_rejected_before_model(monkeypatch,tmp_path,flags):
    monkeypatch.setattr(cli,'read_json',lambda p:{})
    monkeypatch.setattr(cli,'configured_provider',lambda *a:pytest.fail('No paid call'))
    with pytest.raises(SystemExit) as exc: cli.main(base(tmp_path)+flags)
    assert exc.value.code==2


def test_original_dependencies_cannot_be_overridden(monkeypatch,tmp_path):
    monkeypatch.setattr(cli,'read_json',lambda p:{'input-task':'other'} if Path(p).name=='deps' else {})
    monkeypatch.setattr(cli,'build_input',lambda *a:{})
    monkeypatch.setattr(cli,'configured_provider',lambda *a:pytest.fail('No paid call'))
    with pytest.raises(SystemExit) as exc:
        cli.main(base(tmp_path)+['--dependencies',str(tmp_path/'deps')])
    assert exc.value.code==2


def test_assembly_cli_persists_current_binding_no_provider(monkeypatch,tmp_path):
    flags=['assemble']
    for k in ('task','scene','observations','cases','store','initial-state','runtime-config','requirement-owners'):
        flags+=['--'+k,str(tmp_path/k)]
    output=tmp_path/'out'
    monkeypatch.setattr(cli,'configured_provider',lambda *a:pytest.fail('No paid call'))
    monkeypatch.setattr(cli,'compose_inputs',lambda args:{'inputs':{'original':True},'runtime_scene':{'source_graph':{}},
        'dependencies':{'task':tmp_path/'task'},'evidence_index':[{'id':'task'}]})
    assert cli.main(flags+['--output',str(output)])==0
    assert json.loads((output/'inputs.json').read_text())=={'original':True}
    assert json.loads((output/'dependencies.json').read_text())=={'task':str(tmp_path/'task')}
    before=(output/'inputs.json').read_bytes()
    with pytest.raises(SystemExit): cli.main(flags+['--output',str(output)])
    assert (output/'inputs.json').read_bytes()==before


def test_derived_runtime_reaches_compiler_without_manual_mapping(monkeypatch,tmp_path):
    expected={'source_graph':{'id':'current'}};calls=[]
    monkeypatch.setattr(cli,'compose_inputs',lambda args:{'inputs':{},'runtime_scene':expected,'dependencies':{'source':tmp_path/'source'}})
    monkeypatch.setattr(cli,'read_json',lambda p:{})
    monkeypatch.setattr(cli,'configured_provider',lambda *a:object())
    class Compiler:
        def __init__(self,*a,**kw):pass
        def build(self,*a,**kw):calls.append(kw);return {'status':'needs_input'}
    monkeypatch.setattr(cli,'JudgeCompiler',Compiler)
    assert cli.main(base(tmp_path))==2
    assert calls[0]['runtime_scene']==expected
