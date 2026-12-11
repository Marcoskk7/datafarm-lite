"""Native one-interval prediction bounds dynamics without touching source limits."""
from copy import deepcopy
import numpy as np
import pytest

from datafarm.adapters.sim.mujoco_runtime import DT, NativeScene
from datafarm.simulation.robot_binding import discover_urdf
from datafarm.simulation.tcp_control import ControlFault, ControlProfile, pose_error


def host(tmp_path):
    mj=pytest.importorskip('mujoco')
    urdf=b'<robot name="fixture"><link name="base"/><link name="tool"/><joint name="slide" type="prismatic"><parent link="base"/><child link="tool"/><axis xyz="1 0 0"/><limit lower="-.1" upper=".1" effort="100" velocity="1"/></joint></robot>'
    model=mj.MjModel.from_xml_string('''<mujoco><option timestep=".0010416666666666667" gravity="0 0 0" integrator="implicitfast"/><worldbody><body name="robot/base"><body name="robot/tool"><joint name="robot/slide" type="slide" axis="1 0 0" range="-.1 .1"/><geom type="sphere" size=".01" mass=".1"/></body></body></worldbody><actuator><position name="robot/drive_slide" joint="robot/slide" kp="300" kv="10"/></actuator></mujoco>''')
    graph={'nodes':[{'node_id':'robot','asset_id':'robot','semantic_tag':'robot'}]}
    profile=ControlProfile(DT,80,.04,.1,1.,{'slide':.1},.002,.08,6,240,500,10,10)
    robot_profile={'schema_version':'robot-profile/2','groups':{'arm':['slide']},'tcp':{'link':'tool','position_m':[0,0,0],'quaternion_xyzw':[0,0,0,1],'calibration_ref':{'kind':'fixture','media_type':'application/json','sha256':'a'*64}}}
    h=NativeScene(model,graph,discover_urdf(urdf),robot_profile,profile)
    h.reset({'slide':0},0)
    return h


def test_prediction_leaves_owned_state_and_clock_bitwise_unchanged(tmp_path):
    h=host(tmp_path);before=h.observe();q=h.data.qpos.copy();v=h.data.qvel.copy();u=h.data.ctrl.copy();warm=h.data.qacc_warmstart.copy()
    targets,evidence=h.govern_targets({'slide':.05},before,.02,1.,{'slide':.1})
    assert evidence['adjusted'] and evidence['physical_state_mutated'] is False
    for actual,old in ((h.data.qpos,q),(h.data.qvel,v),(h.data.ctrl,u),(h.data.qacc_warmstart,warm)):np.testing.assert_array_equal(actual,old)
    assert h.control_step==h.step_attempts==0 and evidence['limits_changed'] is False
    after=h.step(targets,{})
    assert pose_error(before['tcp'],after['tcp'])[0]/DT<=.02+1e-6
    assert abs(after['dq'][h.binding['joint_index']['slide']])<=.1+1e-6


def test_prediction_reports_unachievable_existing_velocity(tmp_path):
    h=host(tmp_path);h.data.qvel[:]=2.;h.mj.mj_forward(h.model,h.data);before=h.observe()
    with pytest.raises(ControlFault,match='CONTROL_SPEED_UNACHIEVABLE'):
        h.govern_targets({'slide':.05},before,.001,1.,{'slide':.001})
    assert h.control_step==h.step_attempts==0
    assert h.data.qvel[0]==2.


@pytest.mark.parametrize('fraction,accepted',[(.5,True),(.999999,True),(1.,True),(1.000001,False)])
def test_requested_velocity_boundary_is_not_relaxed(tmp_path,fraction,accepted):
    h=host(tmp_path);s=h.service;request={'target_pose':h.observe()['tcp'],'linear_speed_m_s':s.profile.max_linear_speed_m_s*fraction}
    p=s.profile.to_dict();events=[];h.emit=events.append
    if accepted:
        parsed=s._request(request);assert parsed['linear_speed_m_s']==request['linear_speed_m_s']
    else:
        with pytest.raises(ControlFault,match='INVALID_ARGUMENT'):s._request(request)
        assert events[-1]['kind']=='command_limit_violation'
        assert events[-1]['commanded']>events[-1]['frozen_limit'] and events[-1]['unit']=='m/s'
        assert events[-1]['raw_request']==request
    assert s.profile.to_dict()==p and h.step_attempts==0


def test_service_uses_native_prediction_then_keeps_poststep_checks(tmp_path):
    h=host(tmp_path);target=deepcopy(h.observe()['tcp']);target['position_m'][0]=.01;events=[];h.emit=events.append
    result=h.move_tcp({'target_pose':target,'mode':'position','linear_speed_m_s':.02,'max_control_steps':200})
    assert result['status']=='completed' and result['reason_code']=='TARGET_REACHED'
    assert h.control_step>0 and not any(e['kind']=='measured_speed_limit' for e in events)


def test_prediction_checks_original_position_limits_in_horizon(tmp_path):
    h=host(tmp_path);h.data.qpos[0]=.09999;h.data.ctrl[0]=.09999;h.data.qvel[0]=.08;h.mj.mj_forward(h.model,h.data)
    before=h.observe();original=h.profile.to_dict()
    try:
        targets,evidence=h.govern_targets({'slide':.1},before,.1,1.,{'slide':.1})
    except ControlFault as error:
        assert error.code=='CONTROL_POSITION_UNACHIEVABLE'
    else:
        h.step(targets,{})
        assert -.1-1e-7<=h.data.qpos[0]<=.1+1e-7
    assert h.profile.to_dict()==original


def test_prediction_rejects_cancelled_without_real_step(tmp_path):
    h=host(tmp_path);h._cancel=lambda:True
    with pytest.raises(ControlFault,match='CANCELLED'):
        h.govern_targets({'slide':.05},h.observe(),.02,1.,{'slide':.1})
    assert h.control_step==h.step_attempts==0


def test_prediction_reports_position_causes_and_bounded_cost(tmp_path):
    h=host(tmp_path);h.data.qpos[0]=.09999;h.data.ctrl[0]=.09999;h.data.qvel[0]=.08
    h.mj.mj_forward(h.model,h.data);events=[];h.emit=events.append
    with pytest.raises(ControlFault,match='CONTROL_POSITION_UNACHIEVABLE'):
        h.govern_targets({'slide':.1},h.observe(),.1,1.,{'slide':.1})
    e=events[-1];assert 'POSITION_UNSAFE' in e['rejection_causes']
    assert e['prediction_substeps']<=264 and e['global_infeasibility_proven'] is False
    for t in e['trials']:
        assert t['candidate_targets'] and t['position_bounds']['slide']==[-.1,.1]
        assert 'finite_state' in t and 'warnings' in t and 'signed_joint_velocity' in t


def test_prediction_preserves_all_integration_state_and_model(tmp_path):
    h=host(tmp_path);mj=h.mj
    spec=mj.mjtState.mjSTATE_INTEGRATION;before=np.zeros(mj.mj_stateSize(h.model,spec))
    mj.mj_getState(h.model,h.data,before,spec)
    arrays={k:getattr(h.model,k).copy() for k in ('jnt_range','dof_damping','actuator_gainprm','actuator_biasprm','geom_friction','body_mass')}
    h.govern_targets({'slide':.05},h.observe(),.02,1.,{'slide':.1})
    after=np.zeros_like(before);mj.mj_getState(h.model,h.data,after,spec)
    np.testing.assert_array_equal(before,after)
    for k,v in arrays.items():np.testing.assert_array_equal(getattr(h.model,k),v)
