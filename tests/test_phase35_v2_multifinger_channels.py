# Independent non-collinear finger software substitute; no physical claim.
from copy import deepcopy
import pytest
from datafarm.simulation.effector_channels import EffectorActions
from datafarm.simulation.robot_binding import BindingError, bind_robot, discover_urdf
URDF = b'''<robot name="two_independent_fingers"><link name="base"/>
<link name="finger_x"/><link name="finger_y"/>
<joint name="x" type="prismatic"><parent link="base"/><child link="finger_x"/>
<origin xyz=".02 0 0"/><axis xyz="1 0 0"/><limit lower="0" upper=".03" velocity=".2" effort="5"/></joint>
<joint name="y" type="prismatic"><parent link="base"/><child link="finger_y"/>
<origin xyz="0 .02 0"/><axis xyz="0 1 0"/><limit lower="0" upper=".03" velocity=".2" effort="5"/></joint>
</robot>'''
class Substitute:
    def __init__(self):
        self.commands = []
    def capabilities(self):
        return {'move_gripper': False}
    def observe(self):
        return dict(entities={'robot': dict(joints=[{'name': n} for n in ('x', 'y')],
                    links={n: {'position_m': p} for n, p in (
                        ('finger_x', [.02, 0, 0]), ('finger_y', [0, .02, 0]))})},
                    contacts={'rows': [{'a': 'robot', 'b': 'object'}], 'coverage': 'complete'})
    def execute(self, channel_id, targets):
        self.commands.append((channel_id, deepcopy(targets)))
        return dict(status='software_fixture', physical_execution=False, stepped=False)

def adapter(*, executable=True):
    binding = bind_robot(discover_urdf(URDF), {'schema_version': 'robot-profile/2',
                         'groups': {'finger_x': ['x'], 'finger_y': ['y']}})
    fake = Substitute()
    return EffectorActions(binding, fake, joint_executor=fake.execute if executable else None), fake

def test_two_independent_channels_two_noncollinear_sites_no_width():
    api, fake = adapter()
    api.execute('finger_x', {'joint_position_targets': {'x': .01}})
    api.execute('finger_y', {'joint_position_targets': {'y': .02}})
    assert fake.commands == [('finger_x', {'x': .01}), ('finger_y', {'y': .02})]
    rows = api.observe()['effectors']['channels']
    assert len(rows) == 2 and all(r['width_range_m'] is None for r in rows)
    assert rows[0]['contact_sites'][0]['axis_joint_frame'] == [1, 0, 0]
    assert rows[1]['contact_sites'][0]['axis_joint_frame'] == [0, 1, 0]
    assert rows[0]['contact_sites'][0]['pose_world'] != rows[1]['contact_sites'][0]['pose_world']
    assert api.observe()['stable_grasp'] == 'unknown'

def test_native_missing_independent_execution_explicitly_unsupported():
    api, _ = adapter(executable=False)
    result = api.execute('finger_x', {'joint_position_targets': {'x': .01}})
    assert result['status'] == 'unsupported' and not result['stepped']
    assert not result['physical_execution']
    assert not api.capabilities()['channels'][0]['execution_available']

@pytest.mark.parametrize('channel,command', [
    ('finger_x', {'width_m': .01}),
    ('finger_x', {'joint_position_targets': {'y': .01}}),
    ('finger_x', {'joint_position_targets': {'x': .04}}),
    ('missing', {'joint_position_targets': {'x': .01}}),
])
def test_reject_width_cross_channel_limit_and_unknown(channel, command):
    api, fake = adapter()
    with pytest.raises(BindingError):
        api.execute(channel, command)
    assert not fake.commands

def test_existing_twofinger_binding_uses_same_contract_and_formal_width_port():
    from test_native_gripper_width_governor import make_host
    from datafarm.entry.scene_rollout import SceneActions
    host = make_host()
    actions = SceneActions(host, host, host)
    api = EffectorActions(host.binding, actions)
    row = next(r for r in api.capabilities()['channels'] if r['command_kind'] == 'width_m')
    assert len(row['contact_sites']) == 2
    calls = []
    actions.move_gripper = lambda command: calls.append(command) or {'status': 'software_fixture'}
    api.execute(row['channel_id'], {'width_m': .04})
    assert calls == [{'width_m': .04}]


def test_software_executor_cannot_claim_physical_execution():
    api, _ = adapter()
    api.joint_executor = lambda *args: {'physical_execution': True}
    with pytest.raises(BindingError, match='software fixture'):
        api.execute('finger_x', {'joint_position_targets': {'x': .01}})


def test_missing_contacts_are_unknown_not_zero_contact():
    api, fake = adapter()
    state = fake.observe()
    state['contacts'] = {'availability': 'unavailable', 'rows': None, 'coverage': 'unknown'}
    fake.observe = lambda: state
    assert all(r['contact_pairs'] is None for r in api.observe()['effectors']['channels'])


def test_two_contact_pairs_are_retained_without_stable_grasp_or_drop_inference():
    api, fake = adapter()
    state = fake.observe()
    state['contacts'] = {'availability': 'available', 'coverage': 'complete', 'rows': [
        {'a': 'robot', 'b': 'object', 'body_a': 'finger_x', 'body_b': 'box', 'dist_m': 0},
        {'a': 'object', 'b': 'robot', 'body_a': 'box', 'body_b': 'finger_y', 'dist_m': 0}]}
    # Non-collinear distinct source sites are not forced to a scalar width;
    # a rotation/changed finger ordering alone is not labelled dropped.
    state['entities']['robot']['links']['finger_y']['quaternion_xyzw'] = [0, 0, 1, 0]
    fake.observe = lambda: state
    result = api.observe()
    assert len(result['effectors']['channels'][0]['contact_pairs']) == 1
    assert len(result['effectors']['channels'][1]['contact_pairs']) == 1
    assert result['stable_grasp'] == 'unknown' and 'dropped' not in result
