# Entry boundary tests use minimal CPU MuJoCo fixture, not AIRBOT task acceptance.
import pytest
from datafarm.entry.phase35_grounding import run_preparation
from test_phase35_grounding_preflight import factory, TOL

def settings():
    return dict(initial_joint_positions={'slide':0.},settle_steps=10,
                control_profile=dict(dt_s=.02,settle_steps=10))
def checked():
    return dict(ok=True,settle=dict(tolerances=dict(drift_m=TOL.drift_tol,speed_mps=TOL.speed_tol,
        joint_active=TOL.joint_tol_active,joint_passive=TOL.joint_tol_passive)),
        penetration=dict(tolerance_m=TOL.penetration_tol))
def test_development_does_not_authorize_task_or_collection(tmp_path):
    r=run_preparation(lambda:factory(tmp_path),settings(),checked(),purpose='dev-only',
        probes=[dict(phase='micro_motion',api='move_tcp_delta',request=[0,0,.006])])
    assert not r['dev_capability_ready'] and not r['task_qualified']
    assert not r['collection_authorized'] and not r['ready_for_expert']
    assert r['formal_task_success']=='not_evaluated'
@pytest.mark.parametrize('purpose,phase',[('wrong','open'),('dev-only','grasp')])
def test_invalid_scope_rejected_before_simulator(purpose,phase):
    def no_host():raise AssertionError('must reject before factory')
    with pytest.raises(ValueError):
        run_preparation(no_host,{}, {},purpose=purpose,
            probes=[dict(phase=phase,api='move_gripper',request={'width_m':.01})])
def test_source_mismatch_fails_before_development(monkeypatch,tmp_path):
    from datafarm.entry import phase35_grounding as entry
    def reject(*a):raise ValueError('native rollout settings differ from scene check')
    monkeypatch.setattr(entry,'checked_factory',reject)
    paths=[]
    for n in ('layout','check','native-config','probes','prepared'):
        path=tmp_path/(n+'.json');path.write_text('{}');paths.append(path)
    (tmp_path/'prepared.json').write_text('{}')
    args=['--work',str(tmp_path),'--layout',str(paths[0]),'--check',str(paths[1]),
          '--native-config',str(paths[2]),'--probes',str(paths[3]),'--output',str(tmp_path/'out'),
          '--purpose','dev-only']
    assert entry.main(args)==1
    import json
    r=json.loads((tmp_path/'out/result.json').read_text())
    assert not r['dev_capability_ready'] and not r['collection_authorized']
    with pytest.raises(SystemExit):entry.main(args)
