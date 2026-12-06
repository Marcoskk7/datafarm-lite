"""Side grasp variant for the NVIDIA cube: approach -y with the home tool orientation.

The robot home tool x points into the scene (-y) and the gripper jaws close along
world x. With the 64.663 mm cube this needs no wrist rotation, avoiding the
joint-limit failure of the top-down grasp at the home/bottom pose. The cube is
gripped on its two x-facing sides, lifted, carried over the base cube and
released. Policy-compliant: no decorators, no *args/**kwargs.
"""

GRIP_CLOSE = 0.050
CUBE_H = 0.064663
CARRY_Z = 0.160


class TaskExpert:
    def run(self, robot):
        s = robot.observe()
        cube = s["entities"]["object.cube"]["position_m"]
        base = s["entities"]["object.cube_base"]["position_m"]
        q = s["robot"]["tcp"]["quaternion_xyzw"]

        def move(p, linear=0.15, tol=0.01, angular=0.5, steps=600):
            r = robot.move_tcp({"schema_version": "tcp-motion-request/1",
                                "target_pose": {"frame_id": "world", "position_m": p,
                                                "quaternion_xyzw": q},
                                "mode": "pose", "max_control_steps": steps, "settle_steps": 5,
                                "linear_speed_m_s": linear, "angular_speed_rad_s": angular,
                                "position_tolerance_m": tol})
            if r["status"] != "completed":
                raise RuntimeError("move_tcp " + r["status"] + " " + r["reason_code"])

        def safe_move(p, linear=0.15, tol=0.01, angular=0.5, steps=600):
            for attempt in range(3):
                try:
                    return move(p, linear=linear, tol=tol, angular=angular, steps=steps)
                except RuntimeError as exc:
                    if "SPEED_LIMIT" not in str(exc) or attempt == 2:
                        raise
                    cur = robot.observe()["robot"]["tcp"]["position_m"]
                    try:
                        move([cur[0], cur[1] + 0.004, cur[2]], linear=0.25, angular=0.8, tol=0.03)
                    except RuntimeError:
                        pass

        def grip(width, steps=600, speed=0.02):
            return robot.move_gripper({"schema_version": "gripper-motion-request/1", "width_m": width,
                                       "speed_m_s": speed, "tolerance_m": 0.002, "settle_steps": 5,
                                       "max_control_steps": steps})

        g = robot.move_gripper(1)
        if g["status"] != "completed":
            raise RuntimeError("open gripper " + g["status"] + " " + g["reason_code"])
        mid = cube[2] + CUBE_H / 2.0
        pre = [cube[0], cube[1] + 0.10, mid + 0.02]
        safe_move(pre, linear=0.15, tol=0.01)
        safe_move([cube[0], cube[1], mid], linear=0.08, tol=0.006)
        g = grip(GRIP_CLOSE, steps=600)
        if g["status"] not in ("completed", "blocked"):
            raise RuntimeError("close gripper " + g["status"] + " " + g["reason_code"])
        before = robot.observe()["entities"]["object.cube"]["position_m"][2]
        safe_move([cube[0], cube[1], mid + 0.08], linear=0.10, tol=0.008)
        rise = robot.observe()["entities"]["object.cube"]["position_m"][2] - before
        if rise <= 0.015:
            raise RuntimeError("no grasp held")
        safe_move([cube[0], cube[1], CARRY_Z], linear=0.12, tol=0.01)
        st = robot.observe()
        cu = st["entities"]["object.cube"]["position_m"]
        off = [cu[i] - st["robot"]["tcp"]["position_m"][i] for i in range(2)]
        off_z = st["robot"]["tcp"]["position_m"][2] - cu[2]
        above = [base[0] - off[0], base[1] - off[1], CARRY_Z]
        safe_move(above, linear=0.10, tol=0.008)
        release = [base[0] - off[0], base[1] - off[1], base[2] + CUBE_H + off_z + 0.002]
        safe_move(release, linear=0.10, tol=0.006)
        robot.move_gripper(1)
        safe_move(above, linear=0.10, tol=0.008)


def run(robot):
    return TaskExpert().run(robot)
