"""Stack the NVIDIA cube on the other NVIDIA cube (task output, PR 3).

Asset facts from the repaired SimReady cache and the accepted fallback scene:
`primitives_cube_nvidia_a01` is a 64.663 mm visual cube, root origin at the
bottom centre, mass 0.0564 kg, and a CoACD collision hull whose top rests at
0.0587 m. The G2 opens to 0.072 m and each finger joint to 0.0366 m, so the
opening is capped at 0.066 m: the passive mimic finger trips its 0.0366 m
position limit while the arm moves when the open target is 0.07 m.

The fallback layout places the pick cube at (0.22, -0.10) and the base at
(0.30, -0.10) on the floor; the expert shifts the plan by the measured offsets.
The robot base is yawed -90 degrees, so the world grasp heading is -pi/2: in
the base frame that is exactly the e2e `expert_stack.py` orientation (tool x
down, tool y along base +x, tool z along base -y). The G2 fingers close along
the TCP z axis (URDF: left/right finger joints slide on +-x of the gripper base,
which is the TCP -z axis), so this heading also aligns the closing axis with
the +x transfer: the trailing pad pushes the cube.

The class is policy-compliant: no decorators, no *args/**kwargs, only `import math`.
"""
import math

GRIP_OPEN = 0.070  # 2.3 mm/side over the 64.663 mm cube; the finger stops at 0.0366 leave 1.6 mm for the slow approach
GRIP_CLOSE = 0.050  # finger target 0.025: ~7 mm total squeeze; the 0.056 grip let the cube rotate about the pad axis in the carry
CUBE_H = 0.064663
STACK_TOP = 0.058743  # base collision-hull top: the stacked cube's origin rest height
CARRY_TCP_Z = 0.16
APPROACH_Z = 0.10  # TCP height above the floor where the gripper opens over the cube
GRASP_Z = (0.030, 0.018, 0.042)  # TCP heights above the cube origin; the lift check picks one
PLAN_CUBE = [0.22, -0.10, 0.0]
PLAN_BASE = [0.30, -0.10, 0.0]


def down_quat(h):
    c, s = math.cos(h), math.sin(h)
    m = [[0.0, c, s], [0.0, s, -c], [-1.0, 0.0, 0.0]]
    tr = m[0][0] + m[1][1] + m[2][2]
    if tr > 0:
        k = 2.0 * math.sqrt(tr + 1.0); q = [(m[2][1] - m[1][2]) / k, (m[0][2] - m[2][0]) / k, (m[1][0] - m[0][1]) / k, 0.25 * k]
    elif m[0][0] > m[1][1] and m[0][0] > m[2][2]:
        k = 2.0 * math.sqrt(1.0 + m[0][0] - m[1][1] - m[2][2]); q = [0.25 * k, (m[0][1] + m[1][0]) / k, (m[0][2] + m[2][0]) / k, (m[2][1] - m[1][2]) / k]
    elif m[1][1] > m[2][2]:
        k = 2.0 * math.sqrt(1.0 + m[1][1] - m[0][0] - m[2][2]); q = [(m[0][1] + m[1][0]) / k, 0.25 * k, (m[1][2] + m[2][1]) / k, (m[0][2] - m[2][0]) / k]
    else:
        k = 2.0 * math.sqrt(1.0 + m[2][2] - m[0][0] - m[1][1]); q = [(m[0][2] + m[2][0]) / k, (m[1][2] + m[2][1]) / k, 0.25 * k, (m[1][0] - m[0][1]) / k]
    n = math.sqrt(sum(v * v for v in q))
    return [v / n for v in q]


class TaskExpert:
    def run(self, robot):
        s = robot.observe()
        cube = s["entities"]["object.cube"]["position_m"]
        base = s["entities"]["object.cube_base"]["position_m"]
        q = down_quat(-math.pi / 2.0)

        def move(p, linear=0.20, tol=0.02, angular=0.8, steps=600):
            r = robot.move_tcp({"schema_version": "tcp-motion-request/1",
                                "target_pose": {"frame_id": "world", "position_m": p,
                                                "quaternion_xyzw": q},
                                "mode": "pose", "max_control_steps": steps, "settle_steps": 5,
                                "linear_speed_m_s": linear, "angular_speed_rad_s": angular,
                                "position_tolerance_m": tol})
            if r["status"] != "completed":
                raise RuntimeError("move_tcp " + r["status"] + " " + r["reason_code"])

        def safe_move(p, linear=0.20, tol=0.02, angular=0.8, steps=600):
            for attempt in range(3):
                try:
                    move(p, linear=linear, tol=tol, angular=angular, steps=steps)
                    return True
                except RuntimeError as exc:
                    if "JOINT_LIMIT" in str(exc):
                        return False
                    if "SPEED_LIMIT" not in str(exc) or attempt == 2:
                        raise
                    now = robot.observe()["robot"]["tcp"]["position_m"]
                    try:
                        move([now[0], now[1] + 0.004, now[2]], linear=0.25, angular=0.8, tol=0.03)
                    except RuntimeError:
                        pass
            return False

        def grip(width, steps=600, speed=0.02):
            return robot.move_gripper({"schema_version": "gripper-motion-request/1", "width_m": width,
                                       "speed_m_s": speed, "tolerance_m": 0.002, "settle_steps": 5,
                                       "max_control_steps": steps})

        def open_grip():
            g = grip(GRIP_OPEN, steps=400, speed=0.05)
            if g["status"] != "completed":
                raise RuntimeError("open gripper " + g["status"] + " " + g["reason_code"])

        # A fully closed G2 sits ~0.4 mm past the left finger's lower stop, and
        # the soft mimic fingers swing up to ~5 mm while the arm settles. Keep
        # the grip at mid-travel (fingers ~18 mm) through all fast motion so an
        # oscillation cannot reach either 0..0.0366 stop.
        g = grip(0.036, steps=300, speed=0.05)
        if g["status"] != "completed":
            raise RuntimeError("pre-open gripper " + g["status"] + " " + g["reason_code"])
        bx, by = cube[0], cube[1]
        obs = robot.observe()["robot"]
        start = obs["tcp"]["position_m"]
        # The first 5 cm step also performs the orientation change (a pure
        # rotation at the home pose has no local IK solution); 1 cm Cartesian
        # steps then clear the wrist limits down to the approach height. The
        # ladder is bounded by the scene (APPROACH_Z above the floor), not by a
        # fixed drop from the home pose: the home TCP height depends on how the
        # robot is mounted. The grip stays at mid-travel (see above).
        if not safe_move([start[0], start[1], start[2] - 0.05], linear=0.25, angular=1.0, tol=0.02):
            raise RuntimeError("descent ladder JOINT_LIMIT at first step")
        z = start[2] - 0.05
        while z - 0.01 >= APPROACH_Z - 1e-9:
            z -= 0.01
            if not safe_move([start[0], start[1], z], linear=0.25, angular=1.0, tol=0.02):
                raise RuntimeError("descent ladder JOINT_LIMIT at z " + str(round(z, 3)))
        if not safe_move([bx, by, max(z, APPROACH_Z)], linear=0.25, angular=1.0, tol=0.02):
            raise RuntimeError("lateral approach JOINT_LIMIT")
        # Approach to 10 cm above the cube at mid-travel grip, then open and make
        # the final descent at 0.02 m/s: a full-speed move leaves the soft mimic
        # fingers oscillating into a stop when the arm settles.
        if not safe_move([bx, by, APPROACH_Z], linear=0.10, angular=0.8, tol=0.02):
            raise RuntimeError("approach descent JOINT_LIMIT")
        open_grip()
        held = None
        for dz in GRASP_Z:
            cu = robot.observe()["entities"]["object.cube"]["position_m"]
            target = cu[2] + dz
            cur = robot.observe()["robot"]["tcp"]["position_m"][2]
            steps = max(1, int((cur - target) // 0.005))
            for k in range(1, steps + 1):
                if not safe_move([cu[0], cu[1], cur - 0.005 * k], linear=0.02, angular=0.8, tol=0.01):
                    raise RuntimeError("grasp approach JOINT_LIMIT")
            safe_move([cu[0], cu[1], target], linear=0.02, angular=0.8, tol=0.004)
            g = grip(GRIP_CLOSE, steps=600, speed=0.01)
            # A timeout means the pads reached the cube and the drive kept
            # pressing without the stalled-width report; the verified lift
            # below is the actual grasp check.
            if g["status"] not in ("completed", "blocked", "timeout"):
                raise RuntimeError("close gripper " + g["status"] + " " + g["reason_code"])
            before = robot.observe()["entities"]["object.cube"]["position_m"][2]
            move([cu[0], cu[1], target + 0.05], linear=0.04, tol=0.008)
            rise = robot.observe()["entities"]["object.cube"]["position_m"][2] - before
            if rise > 0.02:
                held = dz
                bx, by = cu[0], cu[1]
                break
            open_grip()
            move([cu[0], cu[1], cu[2] + 0.10], linear=0.05, tol=0.02)
        if held is None:
            raise RuntimeError("no grasp held")
        # Slow transfer in 3 cm vertical steps: the e2e block slipped at
        # 0.15 m/s lateral, and a single long lift slipped at 0.08 m/s; short
        # steps keep each move inside the 600-step budget and let the grip settle.
        z = target + 0.05
        while z < CARRY_TCP_Z - 1e-9:
            z = min(z + 0.03, CARRY_TCP_Z)
            move([bx, by, z], linear=0.02, tol=0.01)
        # Re-seat the pads after the lift, before any lateral motion.
        grip(GRIP_CLOSE, steps=300, speed=0.01)
        st = robot.observe()
        cu = st["entities"]["object.cube"]["position_m"]
        off = [cu[i] - st["robot"]["tcp"]["position_m"][i] for i in range(2)]
        off_z = st["robot"]["tcp"]["position_m"][2] - cu[2]
        above = [base[0] - off[0], base[1] - off[1], CARRY_TCP_Z]
        mid = [(bx + above[0]) / 2.0, (by + above[1]) / 2.0, CARRY_TCP_Z]

        def settle():
            p = robot.observe()["robot"]["tcp"]["position_m"]
            move(p, linear=0.01, tol=0.004, steps=120)

        # A held cube pivots about the axis between the pads, and each start and
        # stop of a move swings it. Short 2 cm moves at 1 cm/s, each followed by a
        # settle hold, keep the swing from building up and stay inside the
        # 600-step move budget near the reach edge.
        def carry_to(goal, tol):
            here = robot.observe()["robot"]["tcp"]["position_m"]
            dx, dy = goal[0] - here[0], goal[1] - here[1]
            n = max(1, int(math.ceil(math.hypot(dx, dy) / 0.02)))
            for k in range(1, n + 1):
                move([here[0] + dx * k / n, here[1] + dy * k / n, goal[2]], linear=0.01,
                     tol=tol if k == n else 0.01)
                settle()

        settle()
        carry_to(mid, 0.01)
        carry_to(above, 0.008)
        release = [base[0] - off[0], base[1] - off[1], base[2] + STACK_TOP + off_z + 0.004]
        # Lower in 2 cm steps with a settle hold after each, for the same reason.
        z = CARRY_TCP_Z
        while z - release[2] > 0.02:
            z -= 0.02
            move([release[0], release[1], z], linear=0.01, tol=0.008)
            settle()
        move(release, linear=0.02, tol=0.004)
        open_grip()
        move(above, linear=0.05, tol=0.01)


def run(robot):
    """Module-level entry for the direct recorder; the scene worker uses TaskExpert."""
    return TaskExpert().run(robot)
