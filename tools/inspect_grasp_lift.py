"""Summarize one measured lift window from an Episode document or state JSONL."""
import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from datafarm.ir.episode_state import validate_state  # noqa: E402
from datafarm.kernel.io import sha256_file  # noqa: E402
from datafarm.simulation.grasp_monitor import VerticalFollowMonitor  # noqa: E402
from datafarm.simulation.robot_semantics import multiply, rotate  # noqa: E402


def relative_pose(tcp, entity):
    x, y, z, w = tcp["quaternion_xyzw"]
    inverse = [-x, -y, -z, w]
    offset = [p - q for p, q in zip(entity["position_m"], tcp["position_m"])]
    return rotate(inverse, offset), multiply(inverse, entity["quaternion_xyzw"])


def world_tilt_deg(quaternion_xyzw):
    x, y, z, w = quaternion_xyzw
    norm_sq = x*x + y*y + z*z + w*w
    dot = 1.0 - 2.0*(x*x + y*y)/norm_sq
    return math.degrees(math.acos(max(-1.0, min(1.0, dot))))


def contact_evidence(contact, target, support, robot_id, fingers):
    rows = contact["rows"] or []
    distances = [row["dist_m"] for row in rows if {row["a"], row["b"]} == {target, support}]
    nearest = min(distances, default=None)
    complete = contact["availability"] == "available" and contact["coverage"] == "complete"
    touching = True if nearest is not None and nearest <= 0 else (False if complete else None)
    finger_distances = dict.fromkeys(fingers)
    for row in rows:
        if {row["a"], row["b"]} != {target, robot_id}:
            continue
        body = row["body_a"] if row["a"] == robot_id else row["body_b"]
        name = body.rsplit("/", 1)[-1]
        if name in finger_distances:
            previous = finger_distances[name]
            finger_distances[name] = row["dist_m"] if previous is None else min(previous, row["dist_m"])
    bilateral = None
    if fingers:
        bilateral = all(d is not None and d <= 0 for d in finger_distances.values())
        if not bilateral and not complete:
            bilateral = None
    return nearest, touching, finger_distances, bilateral


def classify_lift(samples, *, min_lift_m, max_drift_m, min_clear_steps):
    """Identify sustained geometric separation, relative motion, and recontact."""
    first, last = samples[0], samples[-1]
    streak = 0
    clear_start = confirmed = recontact = drift_exceeded = None
    for row in samples:
        step = row["control_step"]
        touching = row["support_geometric_touch"]
        drift = math.dist(first["object_in_tcp_m"], row["object_in_tcp_m"])
        if drift_exceeded is None and drift > max_drift_m:
            drift_exceeded = step
        if touching is False:
            streak += 1
            if confirmed is None and streak >= min_clear_steps:
                clear_start, confirmed = step - streak + 1, step
                recontact = None
        else:
            streak = 0
            if touching is True and confirmed is not None and recontact is None:
                recontact = step
    rise = last["object_z_m"] - first["object_z_m"]
    if any(row["support_geometric_touch"] is None for row in samples):
        outcome = "support_evidence_incomplete"
    elif first["support_geometric_touch"] is not True:
        outcome = "initial_support_not_observed"
    elif confirmed is None:
        outcome = "sustained_liftoff_not_observed"
    elif recontact is not None:
        outcome = "recontact_after_liftoff"
    elif rise < min_lift_m:
        outcome = "lift_height_below_target"
    elif drift_exceeded is not None:
        outcome = "retention_drift_exceeded"
    else:
        outcome = "lift_window_passed"
    return {
        "outcome": outcome,
        "lift_height_below_target": rise < min_lift_m,
        "clearance_start_step": clear_start,
        "clearance_confirmed_step": confirmed,
        "first_recontact_step": recontact,
        "first_drift_over_limit_step": drift_exceeded,
        "min_lift_m": min_lift_m, "max_relative_drift_m": max_drift_m,
        "min_consecutive_clear_steps": min_clear_steps,
    }


def vertical_follow_threshold(rows, max_deficit_m, *, center_of_mass=False):
    """Report when cumulative world-Z follow deficit exceeds a specified limit."""
    first = rows[0]
    initial_object_z = first["object_com_world_m"][2] if center_of_mass else first["object_z_m"]
    monitor = VerticalFollowMonitor(max_deficit_m=max_deficit_m, initial_tcp_z_m=first["tcp_z_m"],
                                    initial_object_z_m=initial_object_z)
    peak, peak_step = 0.0, first["control_step"]
    first_over_limit = None
    for row in rows:
        object_z = row["object_com_world_m"][2] if center_of_mass else row["object_z_m"]
        deficit = monitor.measure(tcp_z_m=row["tcp_z_m"], object_z_m=object_z)
        if deficit > peak:
            peak, peak_step = deficit, row["control_step"]
        if first_over_limit is None and deficit > max_deficit_m:
            first_over_limit = {
                "control_step": row["control_step"], "deficit_m": deficit,
                "support_geometric_touch": row["support_geometric_touch"],
                "bilateral_geometric_contact": row["bilateral_geometric_contact"],
            }
    return {"limit_m": max_deficit_m, "first_over_limit": first_over_limit,
            "peak_deficit_m": peak, "peak_step": peak_step}


def summarize(states, *, target, support, start, end, finger_joints,
              robot_id=None, fingers=(), min_lift_m=None, max_drift_m=None, min_clear_steps=None,
              max_tilt_deg=None, object_com_local_m=None, max_vertical_follow_deficit_m=None):
    if object_com_local_m is not None and (
        len(object_com_local_m) != 3 or not all(math.isfinite(v) for v in object_com_local_m)
    ):
        raise ValueError("Center-of-mass offset must contain three finite values")
    if max_vertical_follow_deficit_m is not None and (
        not math.isfinite(max_vertical_follow_deficit_m) or max_vertical_follow_deficit_m <= 0
    ):
        raise ValueError("Vertical follow deficit limit must be finite and positive")
    rows = []
    for state in states:
        step = state["control_step"]
        if not start <= step <= end:
            continue
        validate_state(state, step=start + len(rows))
        robot = state["robot"]
        tcp, entity = robot["tcp"], state["entities"][target]
        if support not in state["entities"]:
            raise ValueError(f"Unknown support entity: {support}")
        relative, rotation = relative_pose(tcp, entity)
        nearest, touching, finger_distances, bilateral = contact_evidence(
            state["contacts"], target, support, robot_id, fingers
        )
        joints = dict(zip(robot["joint_names"], robot["q"]))
        links = state["entities"].get(robot_id, {}).get("links", {})
        finger_frames = {}
        for name in fingers:
            link = links.get(name)
            if link is not None:
                offset, _ = relative_pose(link, entity)
                finger_frames[name] = {
                    "world_z_m": link["position_m"][2],
                    "object_origin_in_finger_m": offset,
                }
        rows.append({
            "control_step": step, "time_s": state["time_s"],
            "tcp_z_m": tcp["position_m"][2], "object_z_m": entity["position_m"][2],
            "object_in_tcp_m": relative, "object_in_tcp_xyzw": rotation,
            "object_world_tilt_deg": world_tilt_deg(entity["quaternion_xyzw"]),
            "jaw_width_m": robot.get("gripper", {}).get("width_m"),
            "finger_joint_q": {name: joints[name] for name in finger_joints},
            "support_contact_distance_m": nearest,
            "support_geometric_touch": touching,
            "finger_contact_distances_m": finger_distances,
            "bilateral_geometric_contact": bilateral,
            "finger_frames": finger_frames,
        })
        if object_com_local_m is not None:
            world_offset = rotate(entity["quaternion_xyzw"], object_com_local_m)
            tcp_offset = rotate(rotation, object_com_local_m)
            rows[-1].update(
                object_com_world_m=[p + v for p, v in zip(entity["position_m"], world_offset)],
                object_com_in_tcp_m=[p + v for p, v in zip(relative, tcp_offset)],
            )
    if len(rows) != end - start + 1:
        raise ValueError("Lift window lacks contiguous measurements")
    first, last = rows[0], rows[-1]
    tcp_rise = last["tcp_z_m"] - first["tcp_z_m"]
    object_rise = last["object_z_m"] - first["object_z_m"]
    report = {
        "schema_version": "measured-lift-diagnostics/1",
        "target": target, "support": support, "start_step": start, "end_step": end,
        "tcp_rise_m": tcp_rise, "object_rise_m": object_rise,
        "vertical_follow_deficit_m": tcp_rise - object_rise,
        "max_object_translation_in_tcp_m": max(
            math.dist(first["object_in_tcp_m"], row["object_in_tcp_m"]) for row in rows
        ),
        "support_sampling": "cycle_end_snapshot; geometric touch at distance <= 0 m",
        "samples": rows,
    }
    if object_com_local_m is not None:
        com_delta = [b - a for a, b in zip(first["object_com_world_m"], last["object_com_world_m"])]
        report["object_center_of_mass"] = {
            "offset_in_object_frame_m": list(object_com_local_m),
            "offset_source": "caller_supplied",
            "world_delta_m": com_delta,
            "vertical_follow_deficit_m": tcp_rise - com_delta[2],
            "max_translation_in_tcp_m": max(
                math.dist(first["object_com_in_tcp_m"], row["object_com_in_tcp_m"]) for row in rows
            ),
        }
    if max_vertical_follow_deficit_m is not None:
        follow = {"object_origin": vertical_follow_threshold(rows, max_vertical_follow_deficit_m)}
        if object_com_local_m is not None:
            follow["center_of_mass"] = vertical_follow_threshold(
                rows, max_vertical_follow_deficit_m, center_of_mass=True
            )
        report["vertical_follow_threshold"] = follow
    tilt_peak = max(rows, key=lambda row: row["object_world_tilt_deg"])
    report["object_tilt"] = {
        "initial_deg": first["object_world_tilt_deg"], "final_deg": last["object_world_tilt_deg"],
        "max_deg": tilt_peak["object_world_tilt_deg"], "max_step": tilt_peak["control_step"],
    }
    if max_tilt_deg is not None:
        report["object_tilt"].update(
            limit_deg=max_tilt_deg,
            first_over_limit_step=next(
                (r["control_step"] for r in rows if r["object_world_tilt_deg"] > max_tilt_deg), None
            ),
        )
    if min_lift_m is not None:
        report["lift_checkpoint"] = classify_lift(
            rows, min_lift_m=min_lift_m, max_drift_m=max_drift_m, min_clear_steps=min_clear_steps
        )
    if fingers:
        report["finger_frame_motion"] = {}
        for name in fingers:
            frames = [row["finger_frames"].get(name) for row in rows]
            available = [frame for frame in frames if frame is not None]
            motion = {"sample_count": len(available), "expected_samples": len(rows)}
            if len(available) == len(rows):
                first_finger, last_finger = frames[0], frames[-1]
                first_offset = first_finger["object_origin_in_finger_m"]
                last_offset = last_finger["object_origin_in_finger_m"]
                finger_rise = last_finger["world_z_m"] - first_finger["world_z_m"]
                motion.update(
                    finger_world_rise_m=finger_rise,
                    finger_minus_object_world_rise_m=finger_rise - object_rise,
                    object_origin_delta_in_finger_m=[b - a for a, b in zip(first_offset, last_offset)],
                    max_object_origin_drift_in_finger_m=max(
                        math.dist(first_offset, frame["object_origin_in_finger_m"]) for frame in frames
                    ),
                )
            report["finger_frame_motion"][name] = motion
        report["post_close_checkpoint"] = {
            "control_step": first["control_step"],
            "bilateral_geometric_contact": first["bilateral_geometric_contact"],
            "first_bilateral_loss_step": next(
                (row["control_step"] for row in rows
                 if first["bilateral_geometric_contact"] is True and row["bilateral_geometric_contact"] is False),
                None,
            ),
            "jaw_width_range_m": (
                [min(widths), max(widths)] if (widths := [r["jaw_width_m"] for r in rows
                                                          if r["jaw_width_m"] is not None]) else None
            ),
        }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--target", required=True)
    parser.add_argument("--support", required=True)
    parser.add_argument("--start", type=int, required=True)
    parser.add_argument("--end", type=int, required=True)
    parser.add_argument("--finger-joint", action="append", default=[])
    parser.add_argument("--robot-id")
    parser.add_argument("--finger-body", action="append", default=[])
    parser.add_argument("--min-lift-m", type=float)
    parser.add_argument("--max-drift-m", type=float)
    parser.add_argument("--min-clear-steps", type=int)
    parser.add_argument("--max-tilt-deg", type=float, help="Report the first world-tilt violation")
    parser.add_argument("--object-com-local-m", nargs=3, type=float, metavar=("X", "Y", "Z"),
                        help="Model-derived center-of-mass offset from the entity origin in its local frame")
    parser.add_argument("--max-vertical-follow-deficit-m", type=float,
                        help="Report the first cumulative world-Z follow deficit over this limit")
    args = parser.parse_args()
    if args.max_vertical_follow_deficit_m is not None and (
        not math.isfinite(args.max_vertical_follow_deficit_m) or args.max_vertical_follow_deficit_m <= 0
    ):
        parser.error("Vertical follow deficit limit must be finite and positive")
    if args.object_com_local_m is not None and not all(math.isfinite(v) for v in args.object_com_local_m):
        parser.error("Center-of-mass offset must contain three finite values")
    if args.max_tilt_deg is not None and not 0 < args.max_tilt_deg <= 180:
        parser.error("Tilt limit must be in (0, 180] degrees")
    if args.finger_body and (not args.robot_id or len(set(args.finger_body)) != 2
                             or len(args.finger_body) != 2):
        parser.error("Finger diagnostics require --robot-id and two distinct --finger-body labels")
    limits = (args.min_lift_m, args.max_drift_m, args.min_clear_steps)
    if any(value is not None for value in limits) and not all(
        value is not None and math.isfinite(value) and value > 0 for value in limits
    ):
        parser.error("Provide all three positive lift checkpoint limits")
    if args.start < 0 or args.end <= args.start:
        parser.error("Require 0 <= start < end")
    with args.source.open(encoding="utf-8") as source:
        if args.source.suffix == ".jsonl":
            states = (json.loads(line) for line in source if line.strip())
        else:
            document = json.load(source)
            states = document.get("payload", document)["state_trace"]
        report = summarize(states, target=args.target, support=args.support,
                           start=args.start, end=args.end, finger_joints=args.finger_joint,
                           robot_id=args.robot_id, fingers=args.finger_body, min_lift_m=args.min_lift_m,
                           max_drift_m=args.max_drift_m, min_clear_steps=args.min_clear_steps,
                           max_tilt_deg=args.max_tilt_deg, object_com_local_m=args.object_com_local_m,
                           max_vertical_follow_deficit_m=args.max_vertical_follow_deficit_m)
    report["source_sha256"] = sha256_file(args.source)
    print(json.dumps(report, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
