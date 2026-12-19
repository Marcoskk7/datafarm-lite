"""Native CPU MuJoCo runtime for a source-bound single-scene B rollout."""
from __future__ import annotations

from copy import deepcopy
from threading import Lock
import time
import math

from datafarm.adapters.sim.isaac_ik import control_chain
from datafarm.ir.episode_state import UNITS
from datafarm.simulation.robot_binding import bind_robot, digest, validate_targets
from datafarm.simulation.robot_semantics import compose
from datafarm.simulation.tcp_control import ControlFault, TCPMotionService


DT = 1 / 120
SUBSTEPS = 8


def runtime_clock(runtime_physics=None):
    """Validate an explicit clock without changing the historical module defaults."""
    if runtime_physics is None:
        return {'physics_dt_s': DT / SUBSTEPS, 'control_dt_s': DT, 'substeps': SUBSTEPS}
    keys = {'physics_dt_s', 'control_dt_s', 'substeps'}
    if not isinstance(runtime_physics, dict) or set(runtime_physics) != keys:
        raise ValueError('runtime_physics requires physics_dt_s, control_dt_s and substeps')
    clock = dict(runtime_physics)
    for key in ('physics_dt_s', 'control_dt_s'):
        value = clock[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise ValueError(f'{key} must be positive and finite')
    substeps = clock['substeps']
    if isinstance(substeps, bool) or not isinstance(substeps, int) or substeps < 1:
        raise ValueError('substeps must be a positive integer')
    period = clock['physics_dt_s'] * substeps
    if not math.isfinite(period) or not math.isclose(period, clock['control_dt_s'], rel_tol=1e-12, abs_tol=0):
        raise ValueError('control_dt_s must equal physics_dt_s * substeps')
    return clock


def _prediction_fault(trials):
    # Exploratory candidate failure does not prove every candidate position-unsafe.
    causes = [{cause for tick in [trial, *trial['stationary_command_horizon']]
               for cause in tick.get('hard_rejection_causes', tick['rejection_causes'])} for trial in trials]
    union = set().union(*causes)
    position_feasible = [i for i, reasons in enumerate(causes) if 'POSITION_UNSAFE' not in reasons]
    reason = ('CONTROL_PREDICTION_NUMERICAL_ERROR'
              if union & {'NONFINITE_STATE', 'SIMULATION_WARNING'}
              else 'CONTROL_POSITION_UNACHIEVABLE' if causes and not position_feasible
              else 'CONTROL_SPEED_UNACHIEVABLE')
    return reason, position_feasible


def xyzw(q):
    return [float(q[1]), float(q[2]), float(q[3]), float(q[0])]


def wxyz(q):
    return [q[3], *q[:3]]


def build_scene(graph, packages, *, solver=None, replay_cameras=(), runtime_physics=None):
    import mujoco
    import numpy as np

    solver = solver or {}
    clock = runtime_clock(runtime_physics)
    if set(solver) - {'impratio', 'contact', 'noslip_iterations'}:
        raise ValueError('unsupported native solver setting')
    spec = mujoco.MjSpec()
    spec.option.timestep = clock['physics_dt_s']
    spec.option.cone = mujoco.mjtCone.mjCONE_ELLIPTIC
    spec.option.integrator = mujoco.mjtIntegrator.mjINT_IMPLICITFAST
    impratio = solver.get('impratio', 1.0)
    if not np.isfinite(impratio) or impratio <= 0:
        raise ValueError('impratio must be positive and finite')
    spec.option.impratio = impratio
    if 'noslip_iterations' in solver:
        noslip = solver['noslip_iterations']
        if isinstance(noslip, bool) or not isinstance(noslip, int) or noslip < 0:
            raise ValueError('noslip_iterations must be a nonnegative integer')
        spec.option.noslip_iterations = noslip
    spec.worldbody.add_geom(name='ground', type=mujoco.mjtGeom.mjGEOM_PLANE, size=[5, 5, .1])
    for camera in replay_cameras:
        intrinsic = camera['intrinsics']
        width, height = intrinsic['width'], intrinsic['height']
        # OpenCV indexes pixel centers. MuJoCo offsets the frustum center in right/up axes.
        spec.worldbody.add_camera(name=camera['camera_id'], resolution=[width, height],
                                  sensor_size=[.036, .036 * height / width],
                                  focal_pixel=[intrinsic['fx'], intrinsic['fy']],
                                  principal_pixel=[(width - 1) / 2 - intrinsic['cx'],
                                                   (height - 1) / 2 - intrinsic['cy']])
        spec.visual.global_.offwidth = max(spec.visual.global_.offwidth, width)
        spec.visual.global_.offheight = max(spec.visual.global_.offheight, height)
    nodes = {node['node_id']: node for node in graph['nodes']}
    for name, node in nodes.items():
        pose = node['pose']
        if pose['frame_id'] != 'world':
            raise ValueError(f'{name}: native MuJoCo requires resolved world placement')
        asset = mujoco.MjSpec.from_file(str(packages[node['asset_id']] / 'model.xml'))
        # A free joint must stay at world level. Use the imported asset root directly.
        roots = list(asset.worldbody.bodies)
        if len(roots) != 1 or list(asset.worldbody.geoms):
            raise ValueError(f'{name}: asset must have a single explicit root body')
        if node['semantic_tag'] != 'robot' and roots[0].name != 'asset_root':
            raise ValueError(f'{name}: asset root is not bound')
        frame = spec.worldbody.add_frame(pos=pose['position_m'], quat=wxyz(pose['quaternion_xyzw']))
        spec.attach(asset, prefix=f'{name}/', frame=frame)
    if 'contact' in solver:
        contact = solver['contact']
        if set(contact) != {'solref', 'solimp', 'condim'} or contact['condim'] not in (1, 3, 4, 6):
            raise ValueError('contact override requires solref, solimp and condim')
        for key, size in (('solref', 2), ('solimp', 5)):
            if len(contact[key]) != size or not np.isfinite(contact[key]).all():
                raise ValueError(f'invalid {key} in contact override')
        for geom in spec.geoms:
            geom.solref = contact['solref']
            geom.solimp = contact['solimp']
            geom.condim = contact['condim']
    return spec.compile()


def measured_frame_pose(graph, frame_id, state):
    """Resolve a world pose from one measured snapshot, never the layout initial state."""
    frames = {frame['frame_id']: frame for frame in graph.get('frames', [])}
    tcp_frame = graph.get('robot', {}).get('tcp', {}).get('frame_id')

    def resolve(name, seen):
        if name == 'world':
            return {'frame_id': 'world', 'position_m': [0, 0, 0], 'quaternion_xyzw': [0, 0, 0, 1]}
        if name == tcp_frame:
            tcp = state.get('robot', {}).get('tcp')
            if tcp is None or tcp.get('frame_id', 'world') != 'world':
                raise ValueError('measured TCP world pose unavailable')
            return deepcopy(tcp)
        if name in state['entities']:
            value = state['entities'][name]
            return {'frame_id': 'world', 'position_m': deepcopy(value['position_m']),
                    'quaternion_xyzw': deepcopy(value['quaternion_xyzw'])}
        if name in seen or name not in frames:
            raise ValueError('frame not observable: ' + str(name))
        frame = frames[name]
        parent = resolve(frame['parent_frame_id'] or 'world', seen | {name})
        return {'frame_id': 'world', **compose(parent, frame['pose'])}

    return resolve(frame_id, set())


class NativeScene:
    def __init__(self, model, graph, descriptor, robot_profile, control_profile, *, recorder=None, cancelled=None, runtime_physics=None):
        import mujoco

        self.mj, self.model, self.data = mujoco, model, mujoco.MjData(model)
        self.graph, self.profile, self.recorder, self._cancel = graph, control_profile, recorder, cancelled
        clock = runtime_clock(runtime_physics)
        if (not math.isclose(control_profile.dt_s, clock['control_dt_s'], rel_tol=0, abs_tol=1e-12)
                or not math.isclose(model.opt.timestep, clock['physics_dt_s'], rel_tol=0, abs_tol=1e-12)):
            raise ValueError('native model/control clocks differ')
        self.runtime_physics = clock
        self.dt_s, self.physics_dt_s, self.substeps = clock['control_dt_s'], clock['physics_dt_s'], clock['substeps']
        self.control_step, self.step_attempts = 0, 0
        self.healthy, self.step_outcome_unknown = True, False
        self.command_pending = False
        self.deadline = None
        self.latest_observation = None
        self.on_state_call = None  # Opt-in same-host capture; absent by default.
        self._lock = Lock()
        self.robot_node = next(n['node_id'] for n in graph['nodes'] if n['semantic_tag'] == 'robot')
        self.robot_prefix = self.robot_node + '/'
        self.nodes = {n['node_id']: n['asset_id'] for n in graph['nodes']}
        scalar_joints = {int(mujoco.mjtJoint.mjJNT_HINGE), int(mujoco.mjtJoint.mjJNT_SLIDE)}
        self.joints = {model.joint(i).name: model.joint(i) for i in range(model.njnt)
                       if int(model.jnt_type[i]) in scalar_joints}
        self.bodies = {model.body(i).name: model.body(i) for i in range(1, model.nbody)}
        names = [name.removeprefix(self.robot_prefix) for name in self.joints if name.startswith(self.robot_prefix)]
        bodies = [name.removeprefix(self.robot_prefix) for name in self.bodies if name.startswith(self.robot_prefix)]
        if 'asset_robot_root' in bodies:
            bodies[bodies.index('asset_robot_root')] = descriptor['root_link']
            body = self.bodies.pop(self.robot_prefix + 'asset_robot_root')
            self.bodies[self.robot_prefix + descriptor['root_link']] = body
        expected = {j['name'] for j in descriptor['joints'] if j['type'] != 'fixed'}
        if set(names) != expected or not set(bodies) <= set(descriptor['links']):
            raise ValueError(f'native name mismatch: joints {sorted(set(names) ^ expected)}, '
                             f'bodies {sorted(set(bodies) - set(descriptor["links"]))}')
        self.binding = bind_robot(descriptor, robot_profile, joint_names=names, body_names=bodies)
        self.drives = {name: model.actuator(f'{self.robot_prefix}drive_{name}').id
                       for name in self.binding['controllable_joints']
                       if mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_ACTUATOR, f'{self.robot_prefix}drive_{name}') >= 0}
        self.binding['position_driven_joints'] = list(self.drives)
        self.binding['binding_sha256'] = digest({k: v for k, v in self.binding.items() if k != 'binding_sha256'})
        self.joint_names = control_chain(self.binding)
        self.joint_speed_limits = {j['name']: j['limits']['velocity'] for j in descriptor['joints'] if j['limits']}
        self.manifest = {'backend': 'mujoco_native', 'version': mujoco.__version__, 'substeps': self.substeps,
                         'binding_sha256': self.binding['binding_sha256']}
        if runtime_physics is not None:
            self.manifest['runtime_physics'] = deepcopy(clock)
        self.manifest['sha256'] = digest(self.manifest)
        self.service = TCPMotionService(self.binding, self, self, control_profile)
        self.roots = {name: self.bodies[name + ('/' + descriptor['root_link'] if name == self.robot_node else '/asset_root')]
                      for name in self.nodes}
        self.mj.mj_forward(self.model, self.data)

    def reset(self, initial, settle_steps):
        if self.control_step or self.step_attempts:
            raise ValueError('native runtime reset requires a fresh rollout')
        if set(initial) != set(self.drives):
            raise ValueError('initial positions must cover all native position drives')
        self.mj.mj_resetData(self.model, self.data)
        self.set_targets(initial)
        for name, value in initial.items():
            self.data.qpos[self.joints[self.robot_prefix + name].qposadr[0]] = value
        for joint in self.binding['descriptor']['joints']:
            mimic = joint['mimic']
            if mimic:
                model_joint = self.joints[self.robot_prefix + mimic['joint']]
                follower = self.joints[self.robot_prefix + joint['name']]
                self.data.qpos[follower.qposadr[0]] = mimic['offset'] + mimic['multiplier'] * self.data.qpos[model_joint.qposadr[0]]
        for node in self.graph['nodes']:
            for name, value in node.get('joint_state', {}).items():
                joint = self.joints[f"{node['node_id']}/{name}"]
                if joint.limited[0] and not joint.range[0] <= value <= joint.range[1]:
                    raise ValueError(f'{name}: initial state exceeds compiled limits')
                self.data.qpos[joint.qposadr[0]] = value
        self.mj.mj_forward(self.model, self.data)
        for _ in range(settle_steps):
            self._advance()

    def body_pose(self, body):
        return {'position_m': self.data.xpos[body.id].tolist(), 'quaternion_xyzw': xyzw(self.data.xquat[body.id])}

    def read_joint(self, name):
        joint = self.joints[name]
        return float(self.data.qpos[joint.qposadr[0]]), float(self.data.qvel[joint.dofadr[0]])

    def observe(self):
        if not self.healthy:
            raise ControlFault('HOST_REQUALIFICATION_REQUIRED')
        names = self.binding['joint_names']
        q, dq = zip(*(self.read_joint(self.robot_prefix + name) for name in names))
        result = {'joint_names': list(names), 'q': list(q), 'dq': list(dq)}
        tcp = self.binding['semantics']['tcp']
        result['tcp'] = {'frame_id': 'world', **compose(self.body_pose(self.bodies[self.robot_prefix + tcp['link']]), tcp)}
        gripper = self.binding['semantics']['gripper']
        if gripper is not None:
            measured = gripper.get('width_observation')
            width = self._gripper_width(self.data)
            low, high = gripper['width_range_m']
            result['gripper'] = dict(width_m=width, width_range_m=[low, high],
                                     state_source='measured_finger_joints' if measured else 'measured_master_joint',
                                     verification=gripper.get('verification', 'explicit_profile'),
                                     within_defined_range=low - 1e-8 <= width <= high + 1e-8)
        self.latest_observation = result
        return result

    # Opt-in preserves the five-argument contract of other simulator hosts.
    govern_gripper_width = True

    def _gripper_width(self, data):
        """Use identical measured finger semantics for prediction and readback."""
        gripper = self.binding['semantics']['gripper']
        measured = gripper.get('width_observation')
        def position(name):
            return float(data.qpos[self.joints[self.robot_prefix + name].qposadr[0]])
        if measured:
            return measured['offset_m'] + sum(
                coefficient * position(name)
                for name, coefficient in measured['joint_coefficients'].items())
        return (position(gripper['master_joint']) - gripper['joint_offset']) / gripper['joint_per_m']

    def snapshot(self, step, dt):
        import numpy as np

        entities = {}
        for node, root in self.roots.items():
            prefix = node + '/'
            velocity = np.empty(6)
            self.mj.mj_objectVelocity(self.model, self.data, self.mj.mjtObj.mjOBJ_XBODY, root.id, velocity, 0)
            joints = []
            for name, joint in self.joints.items():
                if name.startswith(prefix):
                    q, dq = self.read_joint(name)
                    sliding = int(self.model.jnt_type[joint.id]) == int(self.mj.mjtJoint.mjJNT_SLIDE)
                    joints.append(dict(name=name.removeprefix(prefix), type='prismatic' if sliding else 'revolute',
                                       unit='m' if sliding else 'rad', q=q, dq=dq))
            entities[node] = dict(availability='available', asset_id=self.nodes[node], **self.body_pose(root),
                                  linear_velocity_m_s=velocity[3:].tolist(), angular_velocity_rad_s=velocity[:3].tolist(),
                                  joints=joints, links={name.removeprefix(prefix): self.body_pose(body)
                                                       for name, body in self.bodies.items() if name.startswith(prefix)})
        rows = []
        for contact in self.data.contact[:self.data.ncon]:
            if min(contact.geom) < 0:
                raise ValueError('non-geometry contacts unsupported')
            bodies = [self.model.body(int(self.model.geom_bodyid[geom])).name for geom in contact.geom]
            pair = [name.split('/', 1) for name in bodies]
            rows.append(dict(a=pair[0][0] if len(pair[0]) == 2 else None, b=pair[1][0] if len(pair[1]) == 2 else None,
                             body_a=pair[0][-1], body_b=pair[1][-1], dist_m=float(contact.dist)))
        return dict(control_step=step, time_s=step * dt, units=UNITS, frame_id='world', entities=entities,
                    robot=self.observe(), contacts=dict(control_step=step, availability='available', coverage='complete',
                                                        sampling='cycle_end_snapshot', rows=rows))

    def compute(self, target, mode):
        import numpy as np

        current = self.observe()['tcp']
        tcp = self.binding['semantics']['tcp']
        body = self.bodies[self.robot_prefix + tcp['link']]
        jacp, jacr = np.empty((3, self.model.nv)), np.empty((3, self.model.nv))
        self.mj.mj_jac(self.model, self.data, jacp, jacr, np.asarray(current['position_m']), body.id)
        columns = [int(self.joints[self.robot_prefix + name].dofadr[0]) for name in self.joint_names]
        error = np.asarray(target['position_m']) - current['position_m']
        jacobian = jacp[:, columns]
        if mode == 'pose':
            q = np.asarray(wxyz(current['quaternion_xyzw']))
            inverse, rotation, angular = np.empty(4), np.empty(4), np.empty(3)
            self.mj.mju_negQuat(inverse, q)
            self.mj.mju_mulQuat(rotation, np.asarray(wxyz(target['quaternion_xyzw'])), inverse)
            self.mj.mju_quat2Vel(angular, rotation if rotation[0] >= 0 else -rotation, 1.)
            error = np.concatenate((error, angular))
            jacobian = np.vstack((jacobian, jacr[:, columns]))
        inverse = np.linalg.solve(jacobian @ jacobian.T + self.profile.damping ** 2 * np.eye(len(error)), jacobian).T
        q = np.asarray([self.read_joint(self.robot_prefix + name)[0] for name in self.joint_names])
        limits = [self.binding['effective_position_limits'][name] for name in self.joint_names]
        lower = np.asarray([bounds[0] if bounds else -np.inf for bounds in limits])
        upper = np.asarray([bounds[1] if bounds else np.inf for bounds in limits])
        delta = inverse @ error
        margin = self.profile.joint_limit_margin
        if self.profile.joint_limit_avoidance_gain:
            push = np.maximum(0., lower + margin - q) - np.maximum(0., q - upper + margin)
            delta += self.profile.joint_limit_avoidance_gain * ((np.eye(len(q)) - inverse @ jacobian) @ push)
        # Clipping an unconstrained IK answer discards the task contribution of
        # a saturated joint. Resolve that residual on the remaining joints rather
        # than repeatedly driving into the same source boundary.
        free = np.ones(len(q), dtype=bool)
        fixed_delta = np.zeros(len(q))
        for _ in range(len(q)):
            saturated = free & ((q + delta < lower) | (q + delta > upper))
            if not saturated.any():
                break
            fixed_delta[saturated] = np.clip(q[saturated]+delta[saturated],
                                              lower[saturated], upper[saturated])-q[saturated]
            free[saturated] = False
            delta = fixed_delta.copy()
            if not free.any():
                break
            reduced = jacobian[:, free]
            residual = error-jacobian @ fixed_delta
            delta[free] = reduced.T @ np.linalg.solve(
                reduced @ reduced.T + self.profile.damping**2*np.eye(len(error)), residual)
        target_q = np.clip(q + delta, lower, upper)
        return dict(zip(self.joint_names, target_q.tolist(), strict=True))

    def govern_targets(self, targets, state, linear_limit, angular_limit, joint_limits, *, gripper_width_limit=None):
        """Bound predicted response on owned shadow data, not just reference rate.

        A finite local search is not a global feasibility proof. Tracking-lag and
        signed-velocity candidates preserve the source limits and physics; all
        real steps still undergo the original measured safety checks.
        """
        import numpy as np
        from datafarm.simulation.tcp_control import pose_error

        if gripper_width_limit is not None:
            if (not math.isfinite(gripper_width_limit) or gripper_width_limit <= 0
                    or self.binding['semantics']['gripper'] is None):
                raise ControlFault('INVALID_ARGUMENT')
        started = time.monotonic()
        candidate = self.mj.MjData(self.model)
        indices = {name: self.binding['joint_index'][name] for name in joint_limits}
        tcp = self.binding['semantics']['tcp']
        body = self.bodies[self.robot_prefix + tcp['link']]
        original = dict(targets)
        measured = {name: state['q'][indices[name]] for name in joint_limits}
        velocity = {name: state['dq'][indices[name]] for name in joint_limits}
        previous = self.begin(joint_limits)
        slop = self.profile.measured_joint_position_slop
        bounds = {name: self.binding['effective_position_limits'][name] for name in joint_limits}
        shadow_steps = 0
        report_speed = self.profile.measured_speed_policy == 'report'
        # Requested/profile speed caps are advisory only under report. Source
        # robot speeds remain independent hard bounds, including passive fingers.
        model_speeds = self._model_speed_limits() if report_speed else {}
        if report_speed:
            self._check_model_motion()

        def check_cancelled():
            if self.cancelled():
                raise ControlFault('CANCELLED')
            deadline = getattr(self, 'control_prediction_deadline', None)
            if deadline is not None and time.monotonic() >= deadline:
                raise ControlFault('WALL_TIME_LIMIT')

        def constrain(proposed):
            # Measured servo lag and signed speed determine a command reserve,
            # not a new hardware position limit or a mutation of source actions.
            for name in joint_limits:
                lo, hi = previous[name]-joint_limits[name]*self.dt_s, previous[name]+joint_limits[name]*self.dt_s
                if bounds[name] is not None:
                    lower, upper = bounds[name]
                    lag = previous[name]-measured[name]
                    lower_reserve = (max(0., -lag) + max(0., -velocity[name])*3*self.dt_s + 2*slop
                                     if name in self.joint_names else 0.)
                    upper_reserve = (max(0., lag) + max(0., velocity[name])*3*self.dt_s + 2*slop
                                     if name in self.joint_names else 0.)
                    lower_ref = min(upper, lower+lower_reserve)
                    upper_ref = max(lower_ref, upper-upper_reserve)
                    value = min(upper_ref, max(lower_ref, proposed[name]))
                    # Preserve rate and exact range even if reserve is infeasible.
                    proposed[name] = min(upper, max(lower, min(hi, max(lo, value))))
                else:
                    proposed[name] = min(hi, max(lo, proposed[name]))
            return proposed

        def pose_at(data):
            return {'frame_id': 'world', **compose(
                {'position_m': data.xpos[body.id].tolist(),
                 'quaternion_xyzw': xyzw(data.xquat[body.id])}, tcp)}

        def inspect(data, last_pose, last_width):
            current_pose = pose_at(data)
            dp, dr = pose_error(last_pose, current_pose)
            positions = {name: float(data.qpos[self.joints[self.robot_prefix+name].qposadr[0]]) for name in joint_limits}
            signed = {name: float(data.qvel[self.joints[self.robot_prefix+name].dofadr[0]]) for name in joint_limits}
            # All bound joints are facts only here; passive mimic joints are
            # not new command targets and their measurements are never idealized.
            observed_joints = {}
            for joint in self.binding['descriptor']['joints']:
                name = joint['name']
                if name not in self.binding['joint_index']:
                    continue
                live = self.joints[self.robot_prefix+name]
                q = float(data.qpos[live.qposadr[0]])
                mimic = joint['mimic']
                residual = None
                if mimic:
                    master = self.joints[self.robot_prefix+mimic['joint']]
                    residual = q-mimic['offset']-mimic['multiplier']*float(data.qpos[master.qposadr[0]])
                observed_joints[name] = dict(q=q, dq=float(data.qvel[live.dofadr[0]]),
                    qpos_address=int(live.qposadr[0]), dof_address=int(live.dofadr[0]),
                    observation_index=self.binding['joint_index'][name],
                    effective_bounds=self.binding['effective_position_limits'][name],
                    mimic_residual=residual, commanded=name in joint_limits)
            warnings = data.warning.number.tolist()
            finite_state = bool(np.isfinite(data.qpos).all() and np.isfinite(data.qvel).all()
                                and np.isfinite(data.ctrl).all() and np.isfinite([dp, dr]).all())
            position_violations = [dict(joint=n, measured=q, lower=bounds[n][0], upper=bounds[n][1],
                below_limit=max(0., bounds[n][0]-q), above_limit=max(0., q-bounds[n][1]),
                qpos_address=int(self.joints[self.robot_prefix+n].qposadr[0]),
                dof_address=int(self.joints[self.robot_prefix+n].dofadr[0]), observation_index=indices[n])
                for n,q in positions.items() if bounds[n] is not None
                and not bounds[n][0]-slop <= q <= bounds[n][1]+slop]
            position_ok = not position_violations
            width = self._gripper_width(data) if gripper_width_limit is not None else None
            width_delta = abs(width-last_width) if width is not None else None
            finite_state = finite_state and (width is None or math.isfinite(width))
            width_safe = (width is None or (math.isfinite(width)
                          and width_delta <= gripper_width_limit*self.dt_s+1e-6))
            causes = []
            if not width_safe: causes.append('GRIPPER_WIDTH_SPEED_UNSAFE')
            if any(warnings): causes.append('SIMULATION_WARNING')
            if not finite_state: causes.append('NONFINITE_STATE')
            if not position_ok: causes.append('POSITION_UNSAFE')
            if dp/self.dt_s > linear_limit+1e-6 or dr/self.dt_s > angular_limit+1e-6: causes.append('TCP_SPEED_UNSAFE')
            if any(abs(signed[n]) > v+1e-6 for n,v in joint_limits.items()): causes.append('JOINT_SPEED_UNSAFE')
            model_speed_violations = [dict(joint=n, measured=abs(observed_joints[n]['dq']), limit=v)
                for n,v in model_speeds.items() if abs(observed_joints[n]['dq']) > v+1e-6]
            model_position_violations = [dict(joint=n, measured=row['q'], limits=row['effective_bounds'])
                for n,row in observed_joints.items() if report_speed and row['effective_bounds'] is not None
                and not row['effective_bounds'][0]-slop <= row['q'] <= row['effective_bounds'][1]+slop]
            if model_speed_violations: causes.append('MODEL_JOINT_SPEED_UNSAFE')
            if model_position_violations and 'POSITION_UNSAFE' not in causes: causes.append('POSITION_UNSAFE')
            advisory = [cause for cause in causes if report_speed and cause in
                        ('GRIPPER_WIDTH_SPEED_UNSAFE', 'TCP_SPEED_UNSAFE', 'JOINT_SPEED_UNSAFE')]
            hard_causes = [cause for cause in causes if cause not in advisory]
            return current_pose, width, dict(gripper_width_m=width,
                gripper_width_velocity_m_s=width_delta/self.dt_s if width_delta is not None else None,
                gripper_width_limit_m_s=gripper_width_limit, gripper_width_safe=width_safe,
                gripper_width_displacement_slop_m=1e-6, linear_m_s=dp/self.dt_s, angular_rad_s=dr/self.dt_s,
                joint_velocity={n:abs(v) for n,v in signed.items()}, signed_joint_velocity=signed,
                joint_position=positions, position_bounds=bounds, measured_position_slop=slop,
                position_safe=bool(position_ok), position_violations=position_violations,
                observed_joint_state=observed_joints,
                finite_state=finite_state, warnings=warnings,
                rejection_causes=causes, hard_rejection_causes=hard_causes,
                advisory_speed_causes=advisory, measured_speed_policy=self.profile.measured_speed_policy,
                model_joint_speed_limits=model_speeds, model_speed_violations=model_speed_violations,
                model_position_violations=model_position_violations,
                acceptable=not hard_causes)

        trials = []
        candidates = [('scaled_reference', f, {**original, **{n:measured[n]+f*(original[n]-measured[n]) for n in joint_limits}})
                      for f in (tuple(i/16 for i in range(16, -1, -1)) if gripper_width_limit is not None
                                else (1., .75, .5, .25, .125, .0625, 0.))]
        if gripper_width_limit is not None:
            # Preserve the servo preload rather than re-anchor every reference at
            # measured q. The latter can drift away from a closing target under
            # gravity/equality load even when every predicted interval is safe.
            candidates = [('continuous_reference', f, {**original, **{
                n: previous[n]+f*(original[n]-previous[n]) for n in joint_limits}})
                for f in (1., .75, .5, .25, .125, .0625, .03125, .015625, 0.)] + candidates
        candidates += [('signed_velocity_brake', f, {**original, **{n:measured[n]-f*velocity[n]*self.dt_s for n in joint_limits}})
                       for f in (.5, 1., 2., 3.)]
        for strategy, fraction, proposed in candidates:
            check_cancelled()
            proposed = constrain(proposed)
            validate_targets(self.binding, proposed)
            self.mj.mj_copyData(candidate, self.model, self.data)
            for name, value in proposed.items(): candidate.ctrl[self.drives[name]] = value
            last_pose = state['tcp']
            last_width = self._gripper_width(self.data) if gripper_width_limit is not None else None
            ticks = []
            for _ in range(3):
                check_cancelled()
                self.mj.mj_step(self.model, candidate, nstep=self.substeps)
                shadow_steps += self.substeps
                self.mj.mj_forward(self.model, candidate)
                last_pose, last_width, tick = inspect(candidate, last_pose, last_width)
                ticks.append(tick)
                if not tick['acceptable']: break
            check_cancelled()
            acceptable = len(ticks)==3 and all(t['acceptable'] for t in ticks)
            trials.append(dict(strategy=strategy, fraction=fraction, candidate_targets=proposed,
                **ticks[0], stationary_command_horizon=ticks[1:],
                all_ticks_acceptable=acceptable))
            # Keep the historical trial acceptable field as full-horizon result.
            trials[-1]['acceptable'] = acceptable
            if acceptable:
                return proposed, dict(schema='native-control-governor/1', trials=trials,
                    adjusted=proposed != original, physical_state_mutated=False, limits_changed=False,
                    prediction_substeps=shadow_steps, prediction_candidates=len(trials),
                    prediction_elapsed_s=time.monotonic()-started, maximum_prediction_substeps=3*self.substeps*len(candidates))
        causes = sorted({c for t in trials for tick in [t, *t['stationary_command_horizon']] for c in tick['rejection_causes']})
        reason, position_feasible = _prediction_fault(trials)
        mapping = {name: dict(observation_index=indices[name],
            qpos_address=int(self.joints[self.robot_prefix+name].qposadr[0]),
            dof_address=int(self.joints[self.robot_prefix+name].dofadr[0]),
            measured=measured[name], previous_reference=previous[name], requested_reference=original[name],
            effective_bounds=bounds[name], compiled_bounds=self.joints[self.robot_prefix+name].range.tolist())
            for name in joint_limits}
        self.emit(dict(kind='control_prediction_rejected', control_step=self.control_step,
            cause='controller_dynamic_response', rejection_causes=causes, search_exhausted=True,
            reason_code=reason, position_nonrejecting_candidate_indices=position_feasible,
            joint_mapping=mapping, position_feasibility_scope='observed_ticks_only_early_exit_not_global',
            global_infeasibility_proven=False, candidate_targets=original, trials=trials,
            prediction_substeps=shadow_steps, prediction_elapsed_s=time.monotonic()-started,
            linear_limit_m_s=linear_limit, angular_limit_rad_s=angular_limit))
        raise ControlFault(reason)

    def _model_speed_limits(self):
        # Native URDF descriptor and host source limits, never request/profile caps.
        descriptors = {joint['name']: joint for joint in self.binding['descriptor']['joints']}
        limits = {}
        for name in self.binding['joint_names']:
            source = descriptors[name]['limits']
            velocity = source['velocity'] if source is not None else None
            host_limit = self.joint_speed_limit(name)
            if (velocity is None or not math.isfinite(velocity) or velocity <= 0
                    or not math.isfinite(host_limit) or host_limit <= 0):
                raise ControlFault('CAPABILITY_UNAVAILABLE')
            limits[name] = min(velocity, host_limit)
        return limits

    def _check_model_motion(self):
        # Measured report-policy safety stays hard on model position/velocity.
        import numpy as np

        if (self.data.warning.number.any() or not np.isfinite(self.data.qpos).all()
                or not np.isfinite(self.data.qvel).all() or not np.isfinite(self.data.ctrl).all()):
            raise ControlFault('SIMULATION_ERROR')
        violations = []
        speeds = self._model_speed_limits()
        for name in self.binding['joint_names']:
            q, dq = self.read_joint(self.robot_prefix+name)
            bounds = self.binding['effective_position_limits'][name]
            slop = self.profile.measured_joint_position_slop
            if bounds is not None and not bounds[0]-slop <= q <= bounds[1]+slop:
                violations.append(dict(joint=name, kind='position', measured=q, limits=bounds))
            if abs(dq) > speeds[name]+1e-6:
                violations.append(dict(joint=name, kind='velocity', measured=abs(dq), limit=speeds[name]))
        if violations:
            self.emit(dict(kind='model_motion_limit', control_step=self.control_step,
                           measured_speed_policy='report', violations=violations))
            raise ControlFault('SIMULATION_ERROR')


    def _advance(self):
        import numpy as np

        self.mj.mj_step(self.model, self.data, nstep=self.substeps)
        self.mj.mj_forward(self.model, self.data)
        if self.data.warning.number.any() or not np.isfinite(self.data.qpos).all():
            raise ControlFault('SIMULATION_ERROR')

    def acquire(self):
        return self._lock.acquire(blocking=False)

    def release(self):
        self._lock.release()

    def cancelled(self):
        return ((self.deadline is not None and time.monotonic() >= self.deadline)
                or (self._cancel is not None and self._cancel()))

    def set_deadline(self, deadline):
        self.deadline = deadline

    def emit(self, event):
        if self.recorder is not None:
            self.recorder.event(event)

    def resolve_pose(self, pose):
        key = pose['frame_id']
        if key == 'world':
            return pose
        try:
            parent = self._resolve_frame_from_state(key, self.snapshot(self.control_step, self.dt_s))
        except (KeyError, StopIteration, ValueError):
            raise ControlFault('UNKNOWN_FRAME') from None
        return {'frame_id': 'world', **compose(parent, pose)}

    def begin(self, names):
        return {name: float(self.data.ctrl[self.drives[name]]) for name in names}

    def set_targets(self, targets):
        if not targets.keys() <= self.drives.keys():
            raise ControlFault('CAPABILITY_UNAVAILABLE')
        for name, value in validate_targets(self.binding, targets).items():
            self.data.ctrl[self.drives[name]] = value

    def step(self, targets, event):
        if self.recorder is not None:
            try:
                self.recorder.ensure_capacity(targets, event)
            except ValueError:
                raise ControlFault('RECORDING_BUDGET_EXHAUSTED') from None
        self.set_targets(targets)
        if self.recorder is not None:
            self.recorder.input(targets, self.begin(self.drives), event)
        self.step_attempts += 1
        try:
            self._advance()
            self.control_step += 1
            if self.profile.measured_speed_policy == 'report':
                self._check_model_motion()
            self.command_pending = False
            if self.recorder is not None:
                self.recorder.measured(self.snapshot(self.control_step, self.dt_s))
        except Exception:
            self.healthy = False
            self.step_outcome_unknown = True
            raise ControlFault('SIMULATION_ERROR') from None
        if self.on_state_call is not None:
            self.on_state_call(self.snapshot(self.control_step, self.dt_s), deepcopy(event))
        return self.observe()

    def hold(self, names):
        if not self.healthy:
            return dict(status='unavailable', reason_code='HOST_REQUALIFICATION_REQUIRED', stepped=False)
        targets = {name: self.read_joint(self.robot_prefix + name)[0] for name in names}
        try:
            self.set_targets(targets)
        except ValueError:
            return dict(status='unavailable', reason_code='JOINT_LIMIT', stepped=False)
        self.command_pending = True
        return dict(status='staged', targets=targets, stepped=False, physical_stop_verified=False)

    def joint_speed_limit(self, name):
        return self.joint_speed_limits[name]

    def capabilities(self):
        return dict(move_tcp=self.healthy, set_gripper=self.binding['semantics']['gripper'] is not None,
                    tcp_control=self.service.capabilities())

    def move_tcp(self, request):
        return self.service.move_tcp(request)

    def move_gripper(self, request):
        return self.service.move_gripper(request)

    def projection_camera_ids(self):
        from datafarm.adapters.sim.scene_measurements import SceneMeasurements
        return SceneMeasurements.projection_camera_ids(self)

    @property
    def api(self):
        return self

    def _resolve_frame_from_state(self, frame_id, state):
        return measured_frame_pose(self.graph, frame_id, state)

    def project_target(self, request, step, dt):
        if not self.healthy or self.step_outcome_unknown or step != self.control_step or dt != self.dt_s:
            raise ControlFault('CAPABILITY_UNAVAILABLE')
        from datafarm.adapters.sim.scene_measurements import SceneMeasurements
        return SceneMeasurements.project_target(self, request, step, dt)
