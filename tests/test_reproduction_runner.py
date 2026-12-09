"""Deployment lifecycle tests; software fixtures, never Production evidence."""
from pathlib import Path
import sys
import pytest
from datafarm.entry.reproduction import Stages,write_new


def test_no_overwrite_and_identity_resume(tmp_path):
    out=tmp_path/'run';s=Stages(out,{'source':'a'})
    with pytest.raises(ValueError,match='fresh'):Stages(out,{'source':'a'})
    assert Stages(out,{'source':'a'},True).state==s.state
    with pytest.raises(ValueError,match='identity'):Stages(out,{'source':'b'},True)
    value=out/'input.json';write_new(value,{'x':1});before=value.read_bytes()
    write_new(value,{'x':1})
    with pytest.raises(ValueError,match='differs'):write_new(value,{'x':2})
    assert value.read_bytes()==before


def test_complete_reuse_checks_hash_and_failed_stage_not_replayed(tmp_path):
    s=Stages(tmp_path/'run',{'a':1});target=s.output/'answer'
    argv=[sys.executable,'-c',"from pathlib import Path; Path("+repr(str(target))+").write_text('ok')"]
    s.stage('probe',argv,outputs=[target]);before=target.stat().st_mtime_ns
    s.stage('probe',argv,outputs=[target]);assert target.stat().st_mtime_ns==before
    target.write_text('changed')
    with pytest.raises(ValueError,match='drifted'):s.stage('probe',argv,outputs=[target])
    with pytest.raises(RuntimeError,match='failed'):s.stage('fault',[sys.executable,'-c','raise SystemExit(7)'])
    assert s.state['stages']['fault']['returncode']==7
    with pytest.raises(ValueError,match='retained'):s.stage('fault',[sys.executable,'-c','pass'])
    assert s.state['status']=='failed'


def test_interrupted_stage_cannot_self_certify(tmp_path):
    s=Stages(tmp_path/'run',{'a':1});s.state['stages']['partial']={'status':'RUNNING','pid':123};s.save()
    resumed=Stages(s.output,{'a':1},True)
    with pytest.raises(ValueError,match='incomplete'):resumed.stage('partial',[sys.executable,'-c','pass'])


def test_rejected_existing_run_never_changes_evidence(tmp_path,monkeypatch):
    from datafarm.entry import reproduction as r
    out=tmp_path/'prior';out.mkdir();marker=out/'run.json';marker.write_text('{"status":"complete"}')
    before=marker.read_bytes()
    monkeypatch.setattr(r,'preflight',lambda *a,**k: (_ for _ in ()).throw(AssertionError('must reject before preflight')))
    assert r.main(['native','--restored',str(tmp_path/'missing'),'--output',str(out)])==2
    assert marker.read_bytes()==before
