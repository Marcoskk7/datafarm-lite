# No physics: real binding/SceneActions with an uninitialised NativeScene.
# Read methods are software fixtures, never physical qualification.
from copy import deepcopy
from types import SimpleNamespace
import json
import pytest
from datafarm.adapters.sim.mujoco_runtime import NativeScene
from datafarm.entry.scene_rollout import SceneActions
from datafarm.ir.scene_graph import NATIVE_MUJOCO_BACKEND
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.simulation.robot_binding import bind_robot, digest, discover_urdf
from datafarm.simulation.tcp_control import ControlProfile
from datafarm.task.capabilities import build_capabilities, native_from_host
from datafarm.task.planning import validate_capabilities
from test_scene_layout import URDF
from test_task_capabilities import scene_with_gripper, MOTION
BUDGET = dict(max_actions=10, max_steps=100, max_wall_s=5)

def fixture(tmp_path, *, gripper=True, tcp=True, grip_flag=True):
    tmp_path.mkdir(parents=True,exist_ok=True)
    store, scene_ref = scene_with_gripper(tmp_path, gripper=gripper)
    graph = store.load(ArtifactRef.from_dict(scene_ref))
    graph['backend'] = deepcopy(NATIVE_MUJOCO_BACKEND)
    node = next(n for n in graph['nodes'] if n['semantic_tag'] == 'robot')
    asset = next(a for a in graph['assets'] if a['asset_id'] == node['asset_id'])
    record = store.load(ArtifactRef.from_dict(asset['record']))
    source = URDF
    if gripper:
        source = source.replace(b'</robot>', b'''<link name="finger"/>
<joint name="gripper_joint" type="prismatic"><parent link="end_link"/><child link="finger"/>
<axis xyz="0 1 0"/><limit lower="0" upper=".072" velocity=".2" effort="5"/></joint></robot>''')
    descriptor = discover_urdf(source)
    record['files'][0]['artifact']['sha256'] = descriptor['source_sha256']
    asset['record'] = store.put_json('ir.asset-record', record).to_dict()
    scene_ref = store.put_json('ir.scene-graph', graph).to_dict()
    profile = {'schema_version': 'robot-profile/2', 'model_tcp': 'end_link'}
    if gripper:
        profile['gripper'] = dict(master_joint='gripper_joint', width_range_m=[.01, .055],
                                 joint_per_m=1, joint_offset=0,
                                 calibration_ref=dict(kind='fixture',sha256='b'*64,media_type='application/json'))
    binding = bind_robot(descriptor, profile, joint_names=[j['name'] for j in descriptor['joints'] if j['type'] != 'fixed'])
    binding['position_driven_joints'] = binding['controllable_joints']
    binding['binding_sha256'] = digest({k:v for k,v in binding.items() if k!='binding_sha256'})
    p = ControlProfile(.02,80,.04,.1,.8,{f'j{i}':.1 for i in range(1,7)},.004,.08,12,200,600,30,10,
                       measured_speed_policy='report')
    # No constructor, MuJoCo model, forward, reset, or step: contract only.
    host = NativeScene.__new__(NativeScene)
    host.graph, host.binding, host.profile = deepcopy(graph), binding, p
    host.robot_node = node['node_id']
    host.healthy, host.step_outcome_unknown = True, False
    host.dt_s, host.control_step, host.step_attempts = .02, 0, 0
    host.service = SimpleNamespace(calls=0)
    host.manifest = dict(backend='mujoco_native',binding_sha256=binding['binding_sha256'])
    host.projection_camera_ids = lambda: []
    host.capabilities = lambda: dict(move_tcp=tcp,set_gripper=gripper and grip_flag,tcp_control=dict(
        remaining_control_steps=600,gripper_binary_commands={'0':'close','1':'open'} if gripper else None,
        execution_limits={'measured_speed_policy':'report'},speed_acceptance='unverified'))
    robot = dict(joint_names=binding['joint_names'],q=[0]*len(binding['joint_names']),dq=[0]*len(binding['joint_names']),
                 tcp=dict(position_m=[0,0,.2],quaternion_xyzw=[0,0,0,1],frame_id='world'))
    if gripper:
        robot['gripper'] = dict(width_m=.03,width_range_m=[.01,.055],state_source='measured_master_joint')
    entities = {}
    for n in graph['nodes']:
        rec = store.load(ArtifactRef.from_dict(next(a['record'] for a in graph['assets'] if a['asset_id']==n['asset_id'])))
        entities[n['node_id']] = dict(availability='available',asset_id=n['asset_id'],
            position_m=[0,0,0],quaternion_xyzw=[0,0,0,1],
            joints=[dict(name=j['name'],q=0,dq=0) for j in rec['joints'] if j['type']!='fixed'],
            links={name:dict(position_m=[0,0,0],quaternion_xyzw=[0,0,0,1]) for name in rec['frames'].get('link_frame_ids',{})})
    state = dict(robot=robot,entities=entities,contacts=dict(availability='available',coverage='complete',rows=[]),
                 control_step=0,time_s=0,frame_id='world')
    host.snapshot = lambda step,dt: deepcopy(state)
    host.step = lambda *a: (_ for _ in ()).throw(AssertionError('capability reads must not step'))
    return store, scene_ref, host, SceneActions(host,host,host), state

def call(env, **kwargs):
    store, ref, host, actions, _ = env
    return native_from_host(store,ref,host,actions,budgets=BUDGET,**kwargs)

def observations(value):
    return {o['id']:o for o in value['observations']}

def test_native_readonly_factory_reuses_schema_real_range_and_module_contract(tmp_path):
    env=fixture(tmp_path)
    value=call(env)
    assert value['scene_ref']==env[1]
    validate_capabilities(value,env[1])
    assert set(value)=={'schema','scene_ref','api','program_contract','observations','control_budgets'}
    assert set(value['api'])=={'robot.observe','robot.capabilities','robot.move_tcp','robot.move_gripper'}
    assert value['program_contract']['entry_point']=='run'
    assert 'def run(actions)' in value['program_contract']['signature']
    assert value['program_contract']['allowed_imports']==['math']
    text=value['api']['robot.move_gripper']
    assert '[0.01, 0.055]' in text and '0.072' not in text
    assert 'settle_steps >= 12' in text
    assert 'Newton' not in json.dumps(value) and 'TaskExpert' not in json.dumps(value)
    assert 'robot.joint_names/q/dq' in value['api']['robot.observe']
    assert env[2].step_attempts==env[2].control_step==0
    assert not any(k in value['api'] for k in ('renderer','record','reset','variation','robot.execute'))

@pytest.mark.parametrize('tcp,gripper,expected',[(False,False,set()),(True,False,{'robot.move_tcp'}),(False,True,{'robot.move_gripper'})])
def test_api_live_flags_gate_native_worker_motion(tmp_path,tcp,gripper,expected):
    value=call(fixture(tmp_path,tcp=tcp,grip_flag=gripper))
    assert set(value['api'])-{'robot.observe','robot.capabilities'}==expected

def test_missing_gripper_removes_callable_and_observation(tmp_path):
    value=call(fixture(tmp_path,gripper=False))
    assert 'robot.move_gripper' not in value['api']
    assert 'state.robot.gripper' not in observations(value)

def test_missing_state_fields_and_contact_coverage_not_fabricated(tmp_path):
    env=fixture(tmp_path); state=env[-1]
    del state['robot']['tcp']; del state['robot']['dq']; del state['robot']['gripper']
    entity=next(k for k in state['entities'] if k!=env[2].robot_node)
    del state['entities'][entity]['position_m']
    state['contacts']=dict(availability='unavailable',coverage='unknown',rows=None)
    value=call(env); obs=observations(value)
    for key in ('state.robot.tcp','state.robot.joints','state.robot.joints.j1','state.robot.joints.gripper_joint','state.robot.gripper','state.contacts',f'state.entities.{entity}.pose'):
        assert obs[key]['availability']=='unavailable' and obs[key]['reason']
    for key in ('state.contacts.force','state.contacts.position','state.contacts.normal'):
        assert obs[key]['availability']=='unavailable'
    assert 'unknown' in value['api']['robot.observe']

def test_truncated_contacts_are_queryable_not_complete(tmp_path):
    env=fixture(tmp_path);env[-1]['contacts']['coverage']='truncated'
    value=call(env)
    assert observations(value)['state.contacts']['availability']=='available'
    assert 'Contact coverage=truncated' in value['api']['robot.observe']

def test_class_contract_matches_explicit_executor_selection(tmp_path):
    value=call(fixture(tmp_path),class_name='CustomExpert')
    assert value['program_contract']['entry_point']=='CustomExpert.run'
    assert 'def run(self, actions)' in value['program_contract']['signature']

@pytest.mark.parametrize('name',['_Private','bad-name','class','',12])
def test_invalid_class_name_rejected(tmp_path,name):
    with pytest.raises(ValueError,match='class_name'):
        call(fixture(tmp_path),class_name=name)

def test_wrong_scene_host_and_action_sources_rejected(tmp_path):
    env=fixture(tmp_path);env[2].graph['scene_id']='changed'
    with pytest.raises(ValueError,match='scene differs'):
        call(env)
    env=fixture(tmp_path/'other')
    other=NativeScene.__new__(NativeScene)
    env[3]._host=other
    with pytest.raises(ValueError,match='bound'):
        call(env)

def test_record_descriptor_source_mismatch_rejected(tmp_path):
    env=fixture(tmp_path);env[2].binding['descriptor']['source_sha256']='a'*64
    env[2].binding['binding_sha256']=digest({k:v for k,v in env[2].binding.items() if k!='binding_sha256'})
    with pytest.raises(ValueError,match='descriptor differs'):
        call(env)

def test_scene_ref_wrong_kind_or_missing_bytes_rejected(tmp_path):
    env=fixture(tmp_path);store,ref,host,actions,_=env
    with pytest.raises(ValueError):
        native_from_host(store,{**ref,'kind':'task-ir'},host,actions,budgets=BUDGET)
    with pytest.raises(Exception,match='missing artifact'):
        native_from_host(store,{**ref,'sha256':'f'*64},host,actions,budgets=BUDGET)

def test_unhealthy_or_unknown_step_cannot_publish(tmp_path):
    env=fixture(tmp_path);env[2].step_outcome_unknown=True
    with pytest.raises(ValueError,match='requalification'):
        call(env)

def test_inconsistent_live_clock_and_width_rejected(tmp_path):
    env=fixture(tmp_path)
    original=env[3].capabilities
    env[3].capabilities=lambda:{**original(),'control_dt_s':.01}
    with pytest.raises(ValueError,match='profile differ'):
        call(env)
    env=fixture(tmp_path/'other');original=env[3].capabilities
    env[3].capabilities=lambda:{**original(),'gripper_width_range_m':[0,.072]}
    with pytest.raises(ValueError,match='range/binding differs'):
        call(env)

@pytest.mark.parametrize('budget',[{'max_actions':31,'max_steps':100,'max_wall_s':5},{'max_actions':10,'max_steps':601,'max_wall_s':5}])
def test_budget_cannot_exceed_native_envelope(tmp_path,budget):
    store,ref,host,actions,_=fixture(tmp_path)
    with pytest.raises(ValueError,match='budgets exceed'):
        native_from_host(store,ref,host,actions,budgets=budget)

def test_private_runtime_config_not_in_public_payload(tmp_path):
    env=fixture(tmp_path)
    env[2].private_runtime_config={'secret':'DO_NOT_PUBLISH','renderer':'host','reset':'host'}
    value=call(env)
    assert 'DO_NOT_PUBLISH' not in json.dumps(value)
    assert 'private_runtime_config' not in json.dumps(value)

def test_legacy_build_capabilities_unchanged(tmp_path):
    env=fixture(tmp_path)
    value=build_capabilities(env[0],env[1],motion=MOTION,budgets=BUDGET)
    assert value['program_contract']['entry_point']=='TaskExpert.run'
    assert 'Newton' in value['api']['robot.move_tcp']
    assert 'settle_steps >= 5' in value['api']['robot.move_tcp']


def test_corrupt_scene_bytes_rejected_before_host_reads(tmp_path):
    env=fixture(tmp_path)
    store,ref,host,actions,_=env
    path=store._path(ref['sha256'],ref['media_type'])
    path.write_text('{}')  # disposable test artifact only
    with pytest.raises(Exception,match='digest mismatch'):
        native_from_host(store,ref,host,actions,budgets=BUDGET)


def test_wrong_measurement_host_and_nonboolean_live_flag_rejected(tmp_path):
    env=fixture(tmp_path);env[3]._measurements=object()
    with pytest.raises(ValueError,match='bound'):
        call(env)
    env=fixture(tmp_path/'other');original=env[3].capabilities
    env[3].capabilities=lambda:{**original(),'move_tcp':'yes'}
    with pytest.raises(ValueError,match='profile differ'):
        call(env)


def test_missing_entity_links_joints_and_wrong_asset_not_advertised(tmp_path):
    env=fixture(tmp_path)
    for key,value in env[-1]['entities'].items():
        if key!=env[2].robot_node:
            value['asset_id']='wrong_asset'
            value.pop('links',None)
            value.pop('joints',None)
    result=observations(call(env))
    for key,row in result.items():
        if key.startswith('state.entities.'):
            assert row['availability']=='unavailable'


def test_extra_host_service_flags_not_actor_callables(tmp_path):
    env=fixture(tmp_path);original=env[3].capabilities
    env[3].capabilities=lambda:{**original(),'renderer':True,'recording':True,'reset':True,'variation':True,
                               'multifinger':True,'private_runtime_config':'DO_NOT_PUBLISH'}
    value=call(env)
    assert set(value['api'])=={'robot.observe','robot.capabilities','robot.move_tcp','robot.move_gripper'}
    assert 'DO_NOT_PUBLISH' not in json.dumps(value)


def test_false_motion_flags_leave_only_read_worker_contract(tmp_path):
    value=call(fixture(tmp_path,tcp=False,grip_flag=False))
    assert 'move_tcp' not in value['program_contract']['signature']
    assert 'move_gripper' not in value['program_contract']['signature']


def test_actual_profile_limits_used_in_native_description(tmp_path):
    env=fixture(tmp_path)
    from dataclasses import replace
    env[2].profile=replace(env[2].profile,settle_steps=17,max_linear_speed_m_s=.07,
                           max_angular_speed_rad_s=.6,position_tolerance_m=.003)
    value=call(env)
    tcp=value['api']['robot.move_tcp']
    assert 'settle_steps >= 17' in tcp
    assert 'linear_speed_m_s <= 0.07' in tcp
    assert 'angular_speed_rad_s <= 0.6' in tcp
    assert 'position_tolerance_m <= 0.003' in tcp


def test_bad_pose_or_contact_endpoints_remain_unavailable(tmp_path):
    env=fixture(tmp_path)
    env[-1]['robot']['tcp']['quaternion_xyzw']=[0,0,0,2]
    env[-1]['contacts']['rows']=[dict(a='outside',b=None,body_a='a',body_b='b',dist_m=0)]
    value=observations(call(env))
    assert value['state.robot.tcp']['availability']=='unavailable'
    assert value['state.contacts']['availability']=='unavailable'


def test_backend_and_runtime_binding_mismatch_rejected(tmp_path):
    env=fixture(tmp_path);env[2].manifest['backend']='not_native'
    with pytest.raises(ValueError,match='runtime binding'):
        call(env)
    env=fixture(tmp_path/'other');env[2].manifest['binding_sha256']='a'*64
    with pytest.raises(ValueError,match='runtime binding'):
        call(env)


def test_repeated_capability_reads_preserve_host_and_return_detached_records(tmp_path):
    env=fixture(tmp_path)
    before=deepcopy((env[2].graph,env[2].binding,env[-1]))
    first=call(env)
    first['api']['robot.observe']='mutated outside host'
    second=call(env)
    assert second['api']['robot.observe']!='mutated outside host'
    assert (env[2].graph,env[2].binding,env[-1])==before
    assert env[2].control_step==env[2].step_attempts==env[2].service.calls==0


def test_program_wall_1500_is_not_single_motion_wall_30(tmp_path):
    from dataclasses import replace
    env=fixture(tmp_path)
    env[2].profile=replace(env[2].profile,max_wall_time_s=30)
    store,ref,host,actions,_=env
    profile_before=host.profile.to_dict()
    budget=dict(max_actions=10,max_steps=100,max_wall_s=1500)
    value=native_from_host(store,ref,host,actions,budgets=budget)
    assert value['control_budgets']==budget
    assert 'max_wall_time_s <= 30' in value['api']['robot.move_tcp']
    assert 'per-motion wall limit=30 s' in value['api']['robot.move_gripper']
    assert 'whole-program wall allowance' in value['api']['robot.capabilities']
    assert host.profile.to_dict()==profile_before  # no per-motion relaxation


def test_stricter_approved_program_wall_is_preserved_not_enlarged(tmp_path):
    env=fixture(tmp_path)
    store,ref,host,actions,_=env
    budget=dict(max_actions=10,max_steps=100,max_wall_s=2)
    value=native_from_host(store,ref,host,actions,budgets=budget)
    assert value['control_budgets']['max_wall_s']==2
    assert host.profile.max_wall_time_s==10


@pytest.mark.parametrize('wall',[0,-1,True,'1500',float('nan'),float('inf'),3601])
def test_invalid_or_over_executor_program_wall_rejected(tmp_path,wall):
    store,ref,host,actions,_=fixture(tmp_path)
    with pytest.raises(ValueError):
        native_from_host(store,ref,host,actions,budgets=dict(max_actions=10,max_steps=100,max_wall_s=wall))


def test_mixed_robot_q_dq_units_are_per_named_joint_including_master(tmp_path):
    value=call(fixture(tmp_path))
    obs=observations(value)
    assert obs['state.robot.joints']['availability']=='available'
    assert obs['state.robot.joints']['unit']=='per_joint: rad or m; dq rad/s or m/s'
    assert len(obs['state.robot.joints']['unit'])<=80
    validate_capabilities(value,value['scene_ref'])
    assert 'Source joint types by joint_names=' in value['api']['robot.observe']
    assert "'gripper_joint': 'prismatic'" in value['api']['robot.observe']
    assert obs['state.robot.joints.j1']['unit']=='rad'
    assert obs['state.robot.joints.gripper_joint']['unit']=='m'
    assert all(obs[f'state.robot.joints.j{i}']['availability']=='available' for i in range(1,7))
    assert 'including mimic/master readback' in value['api']['robot.observe']
    assert 'rad/s or m/s' in value['api']['robot.observe']


def test_homogeneous_arm_only_joint_vector_keeps_rad_alias(tmp_path):
    value=call(fixture(tmp_path,gripper=False))
    obs=observations(value)
    assert obs['state.robot.joints']['unit']=='rad'
    assert obs['state.robot.joints']['availability']=='available'


def test_mixed_joint_alias_selects_by_name_not_array_index(tmp_path):
    env=fixture(tmp_path)
    robot=env[-1]['robot']
    robot['joint_names']=list(reversed(robot['joint_names']))
    robot['q']=[0.01]*len(robot['joint_names'])
    robot['dq']=[0.02]*len(robot['joint_names'])
    obs=observations(call(env))
    assert obs['state.robot.joints']['availability']=='available'
    assert obs['state.robot.joints']['unit']=='per_joint: rad or m; dq rad/s or m/s'
    assert obs['state.robot.joints.j1']['unit']=='rad'
    assert obs['state.robot.joints.gripper_joint']['unit']=='m'
    assert all(o['availability']=='available' for k,o in obs.items() if k.startswith('state.robot.joints.'))


def test_mixed_joint_missing_q_coverage_never_looks_measured(tmp_path):
    env=fixture(tmp_path)
    env[-1]['robot']['q']=[]
    obs=observations(call(env))
    assert all(o['availability']=='unavailable' for k,o in obs.items() if k.startswith('state.robot.joints.'))


@pytest.mark.parametrize('defect',['q_missing','dq_missing','q_short','dq_nan','q_bool',
                                   'missing_master','duplicate_name','unknown_extra'])
def test_aggregate_requires_all_native_named_joint_q_dq_coverage(tmp_path,defect):
    env=fixture(tmp_path)
    robot=env[-1]['robot']
    if defect=='q_missing':
        del robot['q']
    elif defect=='dq_missing':
        del robot['dq']
    elif defect=='q_short':
        robot['q'].pop()
    elif defect=='dq_nan':
        robot['dq'][-1]=float('nan')
    elif defect=='q_bool':
        robot['q'][-1]=True
    elif defect=='missing_master':
        i=robot['joint_names'].index('gripper_joint')
        robot['joint_names']=robot['joint_names'][:i]+robot['joint_names'][i+1:]
        robot['q'].pop(i); robot['dq'].pop(i)
    elif defect=='duplicate_name':
        robot['joint_names']=robot['joint_names'][:-1]+[robot['joint_names'][0]]
    elif defect=='unknown_extra':
        robot['joint_names']=robot['joint_names']+['untyped_extra']
        robot['q'].append(0); robot['dq'].append(0)
    value=call(env)
    aggregate=observations(value)['state.robot.joints']
    assert aggregate['availability']=='unavailable' and aggregate['reason']
    assert aggregate['unit']=='per_joint: rad or m; dq rad/s or m/s'
    assert observations(value)['state.robot.joints.gripper_joint']['unit']=='m'
    validate_capabilities(value,value['scene_ref'])
    assert env[2].step_attempts==env[2].control_step==env[2].service.calls==0
