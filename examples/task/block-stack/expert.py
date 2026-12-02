"""Stack the NVIDIA cube on the other NVIDIA cube (task output, PR 3).

Asset facts from the repaired SimReady cache and the accepted fallback scene:
`primitives_cube_nvidia_a01` is a 64.663 mm cube with its root origin at the
bottom centre, mass 0.0564 kg, and a CoACD collision hull whose top rests at
0.0587 m. The G2 opens to 0.072 m, so the cube fits with 7.3 mm total clearance.
The fallback layout places the pick cube at (0.22, -0.10) and the base at
(0.30, -0.10) on the floor; the expert shifts the plan by the measured offsets,
so scene-author jitter moves the plan with the cubes.

The class is policy-compliant: no decorators, no *args/**kwargs, only `import math`.
"""
import math

GRIP_OPEN = 0.07
GRIP_CLOSE = 0.050  # below the 58.7 mm collision hull width: the pads press the faces and report blocked
PINCH_BELOW_TCP = 0.005
CARRY_TCP_Z = 0.16
CUBE_H = 0.064663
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
        q = down_quat(0.0)

        def move(p, linear=0.20, tol=0.02, angular=0.8, steps=600, quat_override=None):
            r = robot.move_tcp({"schema_version": "tcp-motion-request/1",
                                "target_pose": {"frame_id": "world", "position_m": p,
                                                "quaternion_xyzw": quat_override or q},
                                "mode": "pose", "max_control_steps": steps, "settle_steps": 5,
                                "linear_speed_m_s": linear, "angular_speed_rad_s": angular,
                                "position_tolerance_m": tol})
            if r["status"] != "completed":
                raise RuntimeError("move_tcp " + r["status"] + " " + r["reason_code"])

        def safe_move(p, linear=0.20, tol=0.02, angular=0.8, steps=600, quat=None):
            for attempt in range(3):
                try:
                    move(p, linear=linear, tol=tol, angular=angular, steps=steps,
                         quat_override=quat)
                    return True
                except RuntimeError as exc:
                    if "JOINT_LIMIT" in str(exc):
                        return False
                    if "SPEED_LIMIT" not in str(exc) or attempt == 2:
                        raise
                    now = robot.observe()["robot"]["tcp"]["position_m"]
                    try:
                        move([now[0], now[1] + 0.004, now[2]], linear=0.25, angular=0.8, tol=0.03,
                             quat_override=quat)
                    except RuntimeError:
                        pass
            return False

        def grip(width, steps=400, speed=0.02):
            return robot.move_gripper({"schema_version": "gripper-motion-request/1", "width_m": width,
                                       "speed_m_s": speed, "tolerance_m": 0.002, "settle_steps": 5,
                                       "max_control_steps": steps})

        def open_grip():
            return robot.move_gripper(1)

        g = open_grip()
        if g["status"] != "completed":
            raise RuntimeError("open gripper " + g["status"] + " " + g["reason_code"])
        bx, by = cube[0], cube[1]
        mid = cube[2] + CUBE_H / 2.0
        obs = robot.observe()["robot"]
        start = obs["tcp"]["position_m"]
        start_q = obs["tcp"]["quaternion_xyzw"]
        # Keep the home orientation during the descent: rotating to the top-down grasp at the
        # home pose drives a wrist joint into its limit. Rotate only at the lower grasp height.
        for k in range(1, 31):
            safe_move([start[0], start[1], start[2] - 0.01 * k], linear=0.25, angular=1.0, tol=0.02,
                      quat=start_q)
        # Rotate to the top-down grasp only after the arm has folded at the lower height;
        # the same rotation at the home pose hits a wrist joint limit.
        safe_move([start[0], start[1], start[2] - 0.30], linear=0.10, angular=0.4, tol=0.02)
        safe_move([bx, by, start[2] - 0.30], linear=0.25, angular=1.0, tol=0.02)
        held = None
        for dz in (0.0, 0.02, 0.0316):
            safe_move([bx, by, mid + dz], linear=0.10, tol=0.006)
            g = grip(GRIP_CLOSE, steps=600)
            if g["status"] not in ("completed", "blocked"):
                raise RuntimeError("close gripper " + g["status"] + " " + g["reason_code"])
            before = robot.observe()["entities"]["object.cube"]["position_m"][2]
            move([bx, by, mid + dz + 0.05], linear=0.15, tol=0.008)
            rise = robot.observe()["entities"]["object.cube"]["position_m"][2] - before
            if rise > 0.015:
                held = dz
                break
            open_grip()
            move([bx, by, mid + 0.12], linear=0.20, tol=0.02)
        if held is None:
            raise RuntimeError("no grasp held")
        carry = [bx, by, CARRY_TCP_Z]
        move(carry, linear=0.12, tol=0.01)
        st = robot.observe()
        cu = st["entities"]["object.cube"]["position_m"]
        off = [cu[i] - st["robot"]["tcp"]["position_m"][i] for i in range(2)]
        off_z = st["robot"]["tcp"]["position_m"][2] - cu[2]
        above = [base[0] - off[0], base[1] - off[1], CARRY_TCP_Z]
        move(above, linear=0.10, angular=0.3, tol=0.008)
        release = [base[0] - off[0], base[1] - off[1], base[2] + CUBE_H + off_z + 0.002]
        move(release, linear=0.15, tol=0.006)
        open_grip()
        move(above, linear=0.10, angular=0.3, tol=0.008)


def run(robot):
    """Module-level entry for the direct recorder; the scene worker uses TaskExpert."""
    return TaskExpert().run(robot)
