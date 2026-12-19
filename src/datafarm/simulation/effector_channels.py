"""Named effector channels on the existing binding; no universal width reduction.

Native independent-finger execution is deliberately unsupported until a guarded
backend exists. A software adapter can implement the same request contract, but
must never advertise that fixture as measured physical execution.
"""
from copy import deepcopy

from datafarm.simulation.robot_binding import BindingError, validate_targets, verify_binding


def effector_contract(binding):
    verify_binding(binding)
    joints = {j['name']: j for j in binding['descriptor']['joints']}
    gripper = binding['semantics'].get('gripper')
    groups = deepcopy(binding['groups'])
    if gripper and not any(gripper['master_joint'] in members for members in groups.values()):
        groups['gripper'] = [gripper['master_joint']]
    channels = []
    for name, members in groups.items():
        width = bool(gripper and members == [gripper['master_joint']])
        followers = [j for j in joints.values() if j.get('mimic')
                     and j['mimic']['joint'] in members]
        sites = [dict(joint=j['name'], link=j['child'],
                      axis_joint_frame=j['axis'], source='robot_descriptor')
                 for j in (followers or [joints[n] for n in members])]
        channels.append(dict(channel_id=name, joint_names=list(members),
                             command_kind='width_m' if width else 'joint_position_targets',
                             width_range_m=deepcopy(gripper['width_range_m']) if width else None,
                             contact_sites=sites))
    return dict(binding_sha256=binding['binding_sha256'], channels=channels,
                frame_convention='world positions in m; XYZW rotations; joint-frame axes',
                contact_is_stable_grasp=False, independent_finger_execution='software_boundary_only')


class EffectorActions:
    """Trusted adapter; SceneActions retains all native width dispatch protections."""
    def __init__(self, binding, scene_actions, *, joint_executor=None):
        self.binding = deepcopy(binding)
        self.scene_actions = scene_actions
        self.joint_executor = joint_executor
        self.contract = effector_contract(binding)

    def capabilities(self):
        result = deepcopy(self.contract)
        for row in result['channels']:
            row['execution_available'] = (self.scene_actions.capabilities().get('move_gripper', False)
                                          if row['command_kind'] == 'width_m'
                                          else self.joint_executor is not None)
            row['unavailable_reason'] = None if row['execution_available'] else 'CAPABILITY_UNAVAILABLE'
        return result

    def execute(self, channel_id, command):
        row = next((r for r in self.contract['channels'] if r['channel_id'] == channel_id), None)
        if row is None:
            raise BindingError('CAPABILITY_UNAVAILABLE: unknown effector channel')
        if row['command_kind'] == 'width_m':
            if not isinstance(command, dict) or set(command) != {'width_m'}:
                raise BindingError('width channel requires an explicit width_m request')
            return self.scene_actions.move_gripper(command)
        if not isinstance(command, dict) or set(command) != {'joint_position_targets'}:
            raise BindingError('independent channel requires joint_position_targets, not width')
        targets = validate_targets(self.binding, command['joint_position_targets'])
        if not set(targets).issubset(row['joint_names']):
            raise BindingError('joint target escapes selected effector channel')
        if self.joint_executor is None:
            return dict(status='unsupported', reason_code='CAPABILITY_UNAVAILABLE',
                        channel_id=channel_id, stepped=False, physical_execution=False)
        result = self.joint_executor(channel_id, targets)
        if not isinstance(result, dict) or result.get('physical_execution') is not False:
            raise BindingError('independent finger executor must explicitly remain a software fixture')
        return deepcopy(result)

    def observe(self):
        state = self.scene_actions.observe()
        contract = deepcopy(self.contract)
        robot_node = next((node for node in state['entities'].values()
                           if node.get('joints') and set(self.binding['joint_names']).issubset(
                               {j['name'] for j in node['joints']})), None)
        links = {} if robot_node is None else robot_node.get('links', {})
        for row in contract['channels']:
            for site in row['contact_sites']:
                site['pose_world'] = deepcopy(links.get(site['link']))
                site['availability'] = 'available' if site['pose_world'] is not None else 'unavailable'
        contact = state.get('contacts', {})
        for row in contract['channels']:
            names = {s['link'] for s in row['contact_sites']}
            row['contact_pairs'] = (deepcopy([c for c in contact.get('rows', [])
                if c.get('body_a') in names or c.get('body_b') in names])
                if contact.get('availability') == 'available' else None)
            row['contact_coverage'] = contact.get('coverage', 'unknown')
        return dict(state=state, effectors=contract, stable_grasp='unknown')
