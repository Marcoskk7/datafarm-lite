"""Software-only regression tests; these do not establish physical success."""
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
from threading import Lock
import unittest
from datafarm.simulation.robot_binding import bind_robot, discover_urdf, digest, BindingError
from datafarm.simulation.tcp_control import ControlProfile, TCPMotionService, ControlFault

SOURCE=b'''<robot name="fixture"><link name="base"/><link name="arm"/><link name="master"/><link name="finger"/>
<joint name="arm_joint" type="revolute"><parent link="base"/><child link="arm"/><limit lower="-1" upper="1" velocity="2" effort="5"/></joint>
<joint name="master_joint" type="prismatic"><parent link="arm"/><child link="master"/><limit lower="0" upper="0.1" velocity="0.2" effort="5"/></joint>
<joint name="finger_joint" type="prismatic"><parent link="master"/><child link="finger"/><limit lower="0" upper="0.05" velocity="0.1" effort="5"/><mimic joint="master_joint" multiplier="0.5"/></joint></robot>'''

def profile(policy='reject'):
    return ControlProfile(dt_s=.1,bandwidth_s_inv=8,damping=.04,max_linear_speed_m_s=.2,
        max_angular_speed_rad_s=1,joint_speed_limits={'arm_joint':.2},position_tolerance_m=.001,
        orientation_tolerance_rad=.03,settle_steps=2,max_control_steps=30,max_total_control_steps=50,
        max_calls=3,max_wall_time_s=5,measured_speed_policy=policy)

class Host:
    def __init__(self):
        self.control_step=self.step_attempts=0
        self.step_outcome_unknown=self.command_pending=False
        self.latest_observation=None
        self.healthy=True
        self.width=0.
        self.events=[];self.targets=[];self.step_events=[];self.held=self.released=False
    def acquire(self):return True
    def release(self):self.released=True
    def cancelled(self):return False
    def joint_speed_limit(self,name):return .2
    def emit(self,event):self.events.append(deepcopy(event))
    def hold(self,names):self.held=True
    def begin(self,names):return {'master_joint':self.width}
    def observe(self):
        return {'joint_names':['finger_joint','master_joint','arm_joint'],
            'q':[self.width*.5,self.width,0.], 'dq':[0.,0.,0.],
            'tcp':{'frame_id':'world','position_m':[0.,0.,0.],'quaternion_xyzw':[0.,0.,0.,1.]},
            'gripper':{'width_m':self.width}}
    def step(self,targets,event):
        self.step_attempts+=1;self.control_step+=1;self.targets.append(dict(targets))
        self.step_events.append(dict(event))
        self.width=min(.02,targets['master_joint']*2)
        return self.observe()

def service(policy='reject', *, maximum_width=.1):
    b=bind_robot(discover_urdf(SOURCE),{'schema_version':'robot-profile/2','groups':{'arm':['arm_joint']},
        'gripper':{'master_joint':'master_joint','width_range_m':[0,maximum_width],'joint_per_m':1,'joint_offset':0,
                   'calibration_ref':{'kind':'fixture','sha256':'a'*64,'media_type':'application/json'}}},
        ['finger_joint','master_joint','arm_joint'],['base','arm','master','finger'])
    b['position_driven_joints']=['master_joint','arm_joint']
    b['runtime_parameters']={'joint_velocity_limits':[.1,.2,2.]}
    b.pop('binding_sha256');b['binding_sha256']=digest(b)
    return TCPMotionService(b,SimpleNamespace(joint_names=['arm_joint'],joint_speed_limits={'arm_joint':.2},manifest={'sha256':'b'*64}),Host(),profile(policy))

class SpeedModeTests(unittest.TestCase):
    def test_default_and_roundtrip(self):
        values=profile().to_dict();values.pop('measured_speed_policy')
        self.assertEqual(ControlProfile.from_dict(values).measured_speed_policy,'reject')
        self.assertEqual(ControlProfile.from_dict(profile('report').to_dict()).measured_speed_policy,'report')
        with self.assertRaises(BindingError):profile('ignore')
    def test_capabilities_publish_copy_not_mutable_profile(self):
        s=service('report');caps=s.capabilities()
        self.assertEqual(caps['speed_acceptance'],'unverified')
        caps['execution_limits']['joint_speed_limits']['arm_joint']=999
        self.assertEqual(s.profile.joint_speed_limits['arm_joint'],.2)
    def test_strict_preserves_readback_and_records_error(self):
        s=service();r=s.move_gripper({'schema_version':'gripper-motion-request/1','width_m':.02,'speed_m_s':.02,'tolerance_m':.001,'settle_steps':2,'max_control_steps':30})
        self.assertEqual(r['reason_code'],'SPEED_LIMIT')
        self.assertEqual(r['width_m'],s.host.width)
        self.assertTrue(s.host.held and s.host.released)
        self.assertEqual([e for e in s.host.events if e['kind'] == 'measured_speed_limit'][-1]['component'], 'gripper_width_velocity')
    def test_binary_open_leaves_margin_and_explicit_width_can_reach_maximum(self):
        fixture = service()
        limits = replace(fixture.profile, max_control_steps=60, max_total_control_steps=180)
        motion = TCPMotionService(fixture.binding, fixture.backend, fixture.host, limits)
        host = motion.host
        apply = host.step

        def track_width(targets, event):
            apply(targets, event)
            host.width = targets["master_joint"]
            return host.observe()

        host.step = track_width
        self.assertEqual(motion.capabilities()["gripper_binary_commands"], {"0": "close", "1": "open"})
        explicit_max = {"schema_version": "gripper-motion-request/1", "width_m": .1,
                        "speed_m_s": .02, "tolerance_m": .001, "settle_steps": 2, "max_control_steps": 60}
        for command, width in ((1, .0999), (0, 0.), (explicit_max, .1)):
            result = motion.move_gripper(command)
            self.assertEqual(result["status"], "completed")
            self.assertAlmostEqual(result["width_m"], width)
            self.assertAlmostEqual(host.step_events[-1]["width_m"], width)
        for invalid in (True, 0.0, 2, "1"):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ControlFault, "INVALID_ARGUMENT"):
                motion.move_gripper(invalid)
    def test_binary_open_clamps_to_minimum_when_travel_is_smaller_than_margin(self):
        motion = service(maximum_width=.00005)
        self.assertEqual(motion.move_gripper(1)["status"], "completed")
        self.assertEqual(motion.host.step_events[-1]["width_m"], 0.)

    def test_tcp_open_shares_ticks_and_waits_for_gripper(self):
        motion = service(maximum_width=.01)
        motion = TCPMotionService(motion.binding, motion.backend, motion.host, replace(motion.profile, max_calls=4))
        host = motion.host
        host.resolve_pose = lambda target: target
        host.begin = lambda names: {name: 0. for name in names}
        motion.backend.compute = lambda reference, mode: {"arm_joint": .01}
        apply = host.step

        def track_width(targets, event):
            apply(targets, event)
            host.width = targets["master_joint"]
            return host.observe()

        host.step = track_width
        self.assertIsNotNone(motion.capabilities()["gripper_binary_commands"])
        result = motion.move_tcp({"target_pose": host.observe()["tcp"], "gripper": 1})
        self.assertEqual(result["requested"]["schema_version"], "tcp-motion-request/1")
        self.assertEqual(result["reason_code"], "TARGET_REACHED")
        self.assertEqual(result["step_attempts"], 6)
        self.assertEqual(motion.calls, 1)
        self.assertEqual(motion.total_steps, 6)
        self.assertEqual(set(host.targets[0]), {"arm_joint", "master_joint"})
        self.assertAlmostEqual(host.targets[0]["master_joint"], .002)
        self.assertAlmostEqual(host.targets[-1]["master_joint"], .0099)
        self.assertEqual(result["gripper"]["settled_steps"], 2)
        for command, width in ((0, 0.), ({"width_m": .004}, .004)):
            host.begin = lambda names: {n: host.width if n == "master_joint" else .01 for n in names}
            result = motion.move_tcp({"schema_version": "tcp-motion-request/1",
                                      "target_pose": host.observe()["tcp"], "gripper": command})
            self.assertEqual(result["reason_code"], "TARGET_REACHED")
            self.assertTrue(result["tcp_reached"])
            self.assertAlmostEqual(host.targets[-1]["master_joint"], width)

        def arm_only(targets, event):
            self.assertNotIn("master_joint", targets)
            return track_width({**targets, "master_joint": host.width}, event)

        host.step = arm_only
        result = motion.move_tcp({"schema_version": "tcp-motion-request/1", "target_pose": host.observe()["tcp"]})
        self.assertEqual(result["reason_code"], "TARGET_REACHED")
        self.assertNotIn("gripper", result)
        self.assertAlmostEqual(host.width, .004)

    def test_standalone_gripper_width_accepts_short_request(self):
        motion = service("report")
        result = motion.move_gripper({"width_m": .02})
        self.assertEqual(result["reason_code"], "SETTLED")
        self.assertAlmostEqual(result["width_m"], .02)

    def test_tcp_open_applies_strict_gripper_speed_guard_and_holds_both_targets(self):
        motion = service(maximum_width=.01)
        host = motion.host
        host.resolve_pose = lambda target: target
        host.begin = lambda names: {name: 0. for name in names}
        motion.backend.compute = lambda reference, mode: {"arm_joint": .01}
        held = []
        host.hold = lambda names: held.extend(names)
        result = motion.move_tcp({"schema_version": "tcp-motion-request/1",
                                  "target_pose": host.observe()["tcp"], "gripper": 1})
        self.assertEqual(result["reason_code"], "SPEED_LIMIT")
        self.assertEqual(result["step_attempts"], 1)
        self.assertEqual([e for e in host.events if e["kind"] == "measured_speed_limit"][-1]["component"], "gripper_width_velocity")
        self.assertEqual(held, ["arm_joint", "master_joint"])

    def test_tcp_gripper_rejects_unsupported_or_invalid_request_without_stepping(self):
        motion = service()
        motion.binding["position_driven_joints"] = ["arm_joint"]
        motion.binding.pop("binding_sha256")
        motion.binding["binding_sha256"] = digest(motion.binding)
        self.assertIsNone(motion.capabilities()["gripper_binary_commands"])
        request = {"schema_version": "tcp-motion-request/1", "target_pose": motion.host.observe()["tcp"]}
        self.assertEqual(motion.move_tcp({**request, "gripper": 0})["reason_code"], "CAPABILITY_UNAVAILABLE")
        for invalid in (True, 2, {"width_m": True}, {"width_m": .11}):
            result = service().move_tcp({**request, "gripper": invalid})
            self.assertEqual(result["reason_code"], "INVALID_ARGUMENT")
            self.assertEqual(result["step_attempts"], 0)

    def test_tcp_gripper_stall_stops_arm_and_retains_closing_target(self):
        motion = service(maximum_width=.01)
        host = motion.host
        host.width = .01
        host.resolve_pose = lambda target: target
        host.begin = lambda names: {n: host.width if n == "master_joint" else 0. for n in names}
        motion.backend.compute = lambda reference, mode: {"arm_joint": .01}
        apply = host.step

        def blocked_width(targets, event):
            apply(targets, event)
            host.width = .01
            return host.observe()

        held = []
        host.step = blocked_width
        host.hold = lambda names: held.extend(names)
        target = {**host.observe()["tcp"], "position_m": [.1, 0, 0]}
        result = motion.move_tcp({"schema_version": "tcp-motion-request/1",
                                  "target_pose": target, "gripper": 0})
        self.assertEqual((result["status"], result["reason_code"]), ("blocked", "GRIPPER_BLOCKED"))
        self.assertFalse(result["tcp_reached"])
        self.assertEqual(host.targets[-1]["master_joint"], 0.)
        self.assertEqual(held, ["arm_joint"])
    def test_report_continues_but_reference_stays_limited(self):
        s=service('report');r=s.move_gripper({'schema_version':'gripper-motion-request/1','width_m':.02,'speed_m_s':.02,'tolerance_m':.001,'settle_steps':2,'max_control_steps':30})
        self.assertEqual(r['status'],'completed');self.assertEqual(r['speed_acceptance'],'unverified')
        self.assertTrue(s.host.events);self.assertFalse(s.host.held)
        self.assertTrue(r['call_id'])
        self.assertEqual((r['start_step'], r['end_step']), (0, len(s.host.step_events)))
        self.assertTrue(all(event['call_id'] == r['call_id'] for event in s.host.step_events))
        targets=[x['master_joint'] for x in s.host.targets]
        for a,b in zip([0.]+targets,targets):self.assertLessEqual(abs(b-a),.002+1e-12)
    def test_gripper_waits_for_command_even_when_readback_is_in_tolerance(self):
        s = service("report")
        s.host.width = .02
        s.host.begin = lambda names: {"master_joint": 0.0}
        result = s.move_gripper({
            "schema_version": "gripper-motion-request/1", "width_m": .02,
            "speed_m_s": .02, "tolerance_m": .001, "settle_steps": 2, "max_control_steps": 30,
        })
        self.assertEqual(result["status"], "completed")
        self.assertAlmostEqual(s.host.targets[-1]["master_joint"], .02)
        self.assertGreaterEqual(s.host.step_attempts, 11)

    def test_gripper_zero_step_exit_preserves_preload_and_tcp_reference(self):
        request = {
            "schema_version": "gripper-motion-request/1", "width_m": .03,
            "speed_m_s": .02, "tolerance_m": .001, "settle_steps": 2, "max_control_steps": 30,
        }
        for reason in ("CANCELLED", "CALL_BUDGET", "CONTROL_BUDGET"):
            with self.subTest(reason=reason):
                s = service("report")
                s.host.width = .045
                s.host.begin = lambda names: {"master_joint": .04}
                completed = {"end_step": 0}
                s._completed_tcp = completed
                if reason == "CANCELLED":
                    s.host.cancelled = lambda: True
                elif reason == "CALL_BUDGET":
                    s.calls = s.profile.max_calls
                else:
                    s.total_steps = s.profile.max_total_control_steps
                result = s.move_gripper(request)
                self.assertEqual(result["reason_code"], reason)
                self.assertFalse(s.host.held)
                self.assertEqual(s.host.targets, [])
                self.assertIs(s._completed_tcp, completed)

    def test_tcp_waits_for_command_when_measured_pose_reaches_target_early(self):
        s = service("report")
        target = {"frame_id": "world", "position_m": [0, 0, .01],
                  "quaternion_xyzw": [0, 0, 0, 1]}
        s.host.resolve_pose = lambda value: value
        s.host.begin = lambda names: {"arm_joint": 0.0}
        s.backend.compute = lambda reference, mode: {"arm_joint": 0.0}
        initial_observe = s.host.observe

        def observe():
            state = initial_observe()
            if s.host.control_step:
                state["tcp"] = target
            return state

        def step(targets, event):
            s.host.step_attempts += 1
            s.host.control_step += 1
            s.host.step_events.append(deepcopy(event))
            return observe()

        s.host.observe = observe
        s.host.step = step
        result = s.move_tcp({
            "schema_version": "tcp-motion-request/1", "target_pose": target,
            "linear_speed_m_s": .01, "settle_steps": 2, "max_control_steps": 30,
        })
        self.assertEqual(result["status"], "completed")
        self.assertEqual(s.host.step_attempts, 11)
        self.assertEqual(s.host.step_events[-2]["reference"], target)

    def test_control_applied_event_reports_target_readback(self):
        from datafarm.adapters.sim.isaac_control import IsaacControlHost

        requested = {"arm_joint": .02}
        readback = {"arm_joint": .019999999552965164, "master_joint": .04}
        events, staged = [], []
        robot = SimpleNamespace(write_data_to_sim=lambda: None, update=lambda dt: None)
        api = SimpleNamespace(robot=robot, _stage_joint_targets=staged.append,
                              binding={"joint_names": list(readback)}, observe=lambda: {"q": [0, .045]},
                              _motion_lock=Lock())
        sim = SimpleNamespace(get_physics_dt=lambda: .1, step=lambda render: None)
        host = IsaacControlHost(api, sim, event_sink=events.append)
        host.begin = lambda names: {name: readback[name] for name in names}
        self.assertTrue(host.acquire())
        try:
            host.step(requested, {})
        finally:
            host.release()
        self.assertEqual(staged, [requested])
        self.assertEqual(events[0]["applied"], requested)
        self.assertEqual(events[-1]["applied"], {"arm_joint": readback["arm_joint"]})

    def test_hold_rejected_beyond_limit_keeps_host_healthy(self):
        from datafarm.adapters.sim.isaac_control import IsaacControlHost
        from datafarm.simulation.robot_binding import BindingError

        def reject(targets):
            raise BindingError("Target exceeds authored position limit: arm_joint")
        robot = SimpleNamespace(write_data_to_sim=lambda: None, update=lambda dt: None)
        api = SimpleNamespace(robot=robot, _stage_joint_targets=reject, binding={"joint_index": {"arm_joint": 0}},
                              observe=lambda: {"q": [1.0001]}, _motion_lock=Lock())
        host = IsaacControlHost(api, SimpleNamespace(get_physics_dt=lambda: .1, step=lambda render: None))
        self.assertEqual(host.hold(["arm_joint"])["reason_code"], "JOINT_LIMIT")
        self.assertTrue(host.healthy)
        self.assertFalse(host.command_pending)

    def test_hold_observation_or_drive_errors_still_require_requalification(self):
        from datafarm.adapters.sim.isaac_control import IsaacControlHost
        from datafarm.simulation.robot_binding import BindingError

        def fail(message):
            def raiser(*args):
                raise BindingError(message)
            return raiser
        robot = SimpleNamespace(write_data_to_sim=lambda: None, update=lambda dt: None)
        sim = SimpleNamespace(get_physics_dt=lambda: .1, step=lambda render: None)
        for observe, stage in ((fail("NONFINITE_STATE"), lambda t: None),
                               (lambda: {"q": [0.0]}, fail("CAPABILITY_UNAVAILABLE: no active position drive"))):
            api = SimpleNamespace(robot=robot, _stage_joint_targets=stage, observe=observe,
                                  binding={"joint_index": {"arm_joint": 0}}, _motion_lock=Lock())
            host = IsaacControlHost(api, sim)
            self.assertEqual(host.hold(["arm_joint"])["reason_code"], "HOLD_ERROR")
            self.assertFalse(host.healthy)

    def test_report_does_not_bypass_passive_position_or_nonfinite(self):
        s=service('report');obs=s.host.observe();obs['q'][0]=-.001
        with self.assertRaisesRegex(ControlFault,'JOINT_LIMIT'):s._state(obs,s._joint_speeds)
        self.assertEqual(s.host.events[-1], {
            "kind": "measured_joint_position_limit", "control_step": 0,
            "joint": "finger_joint", "measured": -.001, "lower_limit": 0,
            "upper_limit": .05, "measured_slop": 0,
        })
        obs=s.host.observe();obs['dq'][0]=float('nan')
        with self.assertRaisesRegex(ControlFault,'NONFINITE_STATE'):s._state(obs,s._joint_speeds)
    def test_passive_speed_is_checked(self):
        s=service();obs=s.host.observe();obs['dq'][0]=.11
        with self.assertRaisesRegex(ControlFault,'SPEED_LIMIT'):s._state(obs,s._joint_speeds)
        s=service('report');s._state(obs,s._joint_speeds)
        self.assertEqual(s.host.events[-1]['joint'],'finger_joint')
    def test_measured_position_slop_never_expands_command_bounds(self):
        from dataclasses import replace
        from datafarm.simulation.robot_binding import validate_targets

        s = service("report")
        observed = s.host.observe()
        observed["q"][1] = -2.3e-8
        with self.assertRaisesRegex(ControlFault, "JOINT_LIMIT"):
            s._state(observed, s._joint_speeds)
        s.profile = replace(s.profile, measured_joint_position_slop=1e-7)
        self.assertEqual(s._state(observed, s._joint_speeds)["q"][1], -2.3e-8)
        with self.assertRaises(BindingError):
            validate_targets(s.binding, {"master_joint": -2.3e-8})
        observed["q"][0] = -.0227
        with self.assertRaisesRegex(ControlFault, "JOINT_LIMIT"):
            s._state(observed, s._joint_speeds)
        with self.assertRaises(BindingError):
            replace(s.profile, measured_joint_position_slop=1e-4)

    def test_vertical_reference_is_reused_only_for_adjacent_compatible_lift(self):
        from dataclasses import replace

        s = service()
        base = s.host.observe()["tcp"]
        previous_target = {**base, "position_m": [0, 0, .008]}
        target = {**base, "position_m": [0, 0, .020]}
        measured = {**base, "position_m": [0, 0, .0075]}
        previous = {"end_step": 0, "target": previous_target, "reference": previous_target,
                    "applied": {"arm_joint": .012}, "started_upward": True}
        request = {"mode": "pose", "target_pose": target,
                   "position_tolerance_m": .002, "orientation_tolerance_rad": .03}
        self.assertIsNone(s._vertical_reference_seed(previous, request, target, measured, previous["applied"]))
        s.profile = replace(s.profile, continue_vertical_reference=True)
        seed = s._vertical_reference_seed(previous, request, target, measured, previous["applied"])
        self.assertEqual(seed, previous_target)
        dwell = {**request, "target_pose": previous_target}
        self.assertEqual(
            s._vertical_reference_seed(previous, dwell, previous_target, measured, previous["applied"]),
            previous_target,
        )
        lower = {**target, "position_m": [0, 0, .0075]}
        self.assertIsNone(s._vertical_reference_seed(previous, request, lower, measured, previous["applied"]))
        shifted = {**target, "position_m": [.01, 0, .020]}
        self.assertIsNone(s._vertical_reference_seed(previous, request, shifted, measured, previous["applied"]))
        self.assertIsNone(s._vertical_reference_seed(previous, request, target, measured, {"arm_joint": 0.}))
        s.host.control_step = 1
        self.assertIsNone(s._vertical_reference_seed(previous, request, target, measured, previous["applied"]))

    def test_actor_cannot_select_report_mode(self):
        s=service();arg={'schema_version':'tcp-motion-request/1','target_pose':s.host.observe()['tcp'],'measured_speed_policy':'report'}
        with self.assertRaisesRegex(ControlFault,'INVALID_ARGUMENT'):s._request(arg)
    def test_stall_noise_floor_is_explicit_positive_and_does_not_change_goal(self):
        values=profile().to_dict();values['gripper_stall_width_m']=.0001
        p=ControlProfile.from_dict(values)
        self.assertEqual(p.gripper_stall_width_m,.0001)
        self.assertEqual(p.position_tolerance_m,.001)
        for invalid in (0.,-1.,float('nan')):
            values['gripper_stall_width_m']=invalid
            with self.assertRaises(BindingError):ControlProfile.from_dict(values)

    def test_noise_floor_only_changes_blocked_detection_not_success(self):
        outcomes=[]
        for floor in (1e-5, .0001):
            s=service('report');values=s.profile.to_dict();values['gripper_stall_width_m']=floor
            values.update(dt_s=.01,max_control_steps=100,max_total_control_steps=200)
            s.profile=ControlProfile.from_dict(values);s._profile_hash=digest(s.profile.to_dict())
            s.host.width=.03
            def noisy_step(targets,event):
                s.host.step_attempts+=1;s.host.control_step+=1
                s.host.targets.append(dict(targets))
                s.host.width=.03 + (.00002 if s.host.control_step%2 else -.00002)
                return s.host.observe()
            s.host.step=noisy_step
            r=s.move_gripper({'schema_version':'gripper-motion-request/1','width_m':.02,
                'speed_m_s':.02,'tolerance_m':.001,'settle_steps':2,'max_control_steps':100})
            outcomes.append(r['status'])
            self.assertGreater(abs(r['width_m']-.02),.001)
            if floor==.0001:self.assertEqual(r['reason_code'],'GRIPPER_BLOCKED')
        self.assertEqual(outcomes,['timeout','blocked'])

    def test_rate_limiter_identical_between_modes(self):
        results=[]
        for mode in ('reject','report'):
            s=service(mode);results.append(s._targets({'arm_joint':.5},s.host.observe(),{'arm_joint':0.},s._joint_speeds))
        self.assertEqual(results[0],results[1]);self.assertAlmostEqual(results[0][0]['arm_joint'],.02)

if __name__=='__main__':unittest.main()


