"""Summarize one measured lift window from an Episode document or state JSONL."""
import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from datafarm.ir.episode_state import validate_state  # noqa: E402
from datafarm.kernel.io import sha256_file  # noqa: E402
from datafarm.simulation.robot_semantics import multiply, rotate  # noqa: E402


def relative_pose(tcp, entity):
    x, y, z, w = tcp["quaternion_xyzw"]
    inverse = [-x, -y, -z, w]
    offset = [p - q for p, q in zip(entity["position_m"], tcp["position_m"])]
    return rotate(inverse, offset), multiply(inverse, entity["quaternion_xyzw"])


def summarize(states, *, target, support, start, end, finger_joints):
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
        contact = state["contacts"]
        distances = [row["dist_m"] for row in (contact["rows"] or [])
                     if {row["a"], row["b"]} == {target, support}]
        nearest = min(distances, default=None)
        touching = None
        if nearest is not None and nearest <= 0:
            touching = True
        elif contact["availability"] == "available" and contact["coverage"] == "complete":
            touching = False
        joints = dict(zip(robot["joint_names"], robot["q"]))
        rows.append({
            "control_step": step, "time_s": state["time_s"],
            "tcp_z_m": tcp["position_m"][2], "object_z_m": entity["position_m"][2],
            "object_in_tcp_m": relative, "object_in_tcp_xyzw": rotation,
            "jaw_width_m": robot.get("gripper", {}).get("width_m"),
            "finger_joint_q": {name: joints[name] for name in finger_joints},
            "support_contact_distance_m": nearest,
            "support_geometric_touch": touching,
        })
    if len(rows) != end - start + 1:
        raise ValueError("Lift window lacks contiguous measurements")
    first, last = rows[0], rows[-1]
    tcp_rise = last["tcp_z_m"] - first["tcp_z_m"]
    object_rise = last["object_z_m"] - first["object_z_m"]
    return {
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--target", required=True)
    parser.add_argument("--support", required=True)
    parser.add_argument("--start", type=int, required=True)
    parser.add_argument("--end", type=int, required=True)
    parser.add_argument("--finger-joint", action="append", default=[])
    args = parser.parse_args()
    if args.start < 0 or args.end <= args.start:
        parser.error("Require 0 <= start < end")
    with args.source.open(encoding="utf-8") as source:
        if args.source.suffix == ".jsonl":
            states = (json.loads(line) for line in source if line.strip())
        else:
            document = json.load(source)
            states = document.get("payload", document)["state_trace"]
        report = summarize(states, target=args.target, support=args.support,
                           start=args.start, end=args.end, finger_joints=args.finger_joint)
    report["source_sha256"] = sha256_file(args.source)
    print(json.dumps(report, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
