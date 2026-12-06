"""Label a block-stack dev episode from the operator-approved stacking thresholds.

MVP shortcut (operator-approved 2026-12-06): the dev episode used as the Judge author's
reference case is labelled by this script instead of an operator review. The thresholds
are the `stack.*` parameters of the task request (from facts.json), the same ones the
Judge must implement, so the dev case is not independent evidence for the Judge; the
independent review model, its own cases and the operator's review of the acceptance
render remain. Real deliveries go back to operator labels.

    python examples/task/block-stack/auto_label.py --episode WORK/dev/episode.json \\
        --episode-ref WORK/dev/episode-ref.json --task-request WORK/task/task-request.yaml \\
        --output WORK/dev/labels.json
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import yaml

SCHEMA = "datafarm.block-stack-labels/2"
CUBE, BASE = "object.cube", "object.cube_base"


def _tilt_rad(q: list[float]) -> float:
    x, y, z, w = q
    # Local +z in world: third column of the rotation matrix.
    zz = 1.0 - 2.0 * (x * x + y * y)
    return math.acos(max(-1.0, min(1.0, zz)))


def evaluate(payload: dict, p: dict[str, float]) -> dict:
    states = payload["state_trace"]
    final = states[-1]
    cube, base = final["entities"][CUBE], final["entities"][BASE]
    dz = cube["position_m"][2] - base["position_m"][2]
    dxy = math.hypot(cube["position_m"][0] - base["position_m"][0], cube["position_m"][1] - base["position_m"][1])
    tilt = _tilt_rad(cube["quaternion_xyzw"])
    contacts = final["contacts"]
    rows = contacts.get("rows") or []
    support = [r["dist_m"] for r in rows if {r.get("a"), r.get("b")} == {CUBE, BASE}]
    robot = [r["dist_m"] for r in rows if CUBE in (r.get("a"), r.get("b"))
             and any(str(r.get(k) or "").startswith("robot.") for k in ("a", "b"))]
    dt = states[1]["time_s"] - states[0]["time_s"]
    window = states[-max(1, int(round(p["stack.rest_window_s"] / dt))):]
    speed = max(math.hypot(*s["entities"][CUBE]["linear_velocity_m_s"]) for s in window)
    checks = {
        "rel_root_z": abs(dz - p["stack.rel_root_z_m"]) <= p["stack.rel_root_z_tolerance_m"],
        "xy_offset": dxy <= p["stack.max_xy_offset_m"],
        "tilt": tilt <= p["stack.max_tilt_rad"],
        "contact_coverage": contacts.get("availability") == "available" and contacts.get("coverage") == "complete",
        "support_contact": bool(support) and min(support) <= p["stack.support_contact_max_dist_m"],
        "penetration": bool(support) and min(support) >= -p["stack.max_penetration_m"],
        "released": all(d >= p["stack.release_contact_dist_m"] for d in robot),
        "resting": speed <= p["stack.rest_max_speed_m_s"],
    }
    measured = {"rel_root_z_m": dz, "xy_offset_m": dxy, "tilt_rad": tilt,
                "support_contact_min_dist_m": min(support) if support else None,
                "robot_contact_min_dist_m": min(robot) if robot else None, "rest_max_speed_m_s": speed}
    return {"success": all(checks.values()), "checks": checks, "measured": measured}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="auto_label.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    for flag in ("episode", "episode-ref", "task-request", "output"):
        parser.add_argument("--" + flag, type=Path, required=True)
    args = parser.parse_args(argv)
    request = yaml.safe_load(args.task_request.read_text(encoding="utf-8"))
    params = {item["id"]: float(item["value"]) for item in request.get("parameters", [])
              if item["id"].startswith("stack.")}
    payload = json.loads(args.episode.read_text(encoding="utf-8"))["payload"]
    sha = json.loads(args.episode_ref.read_text(encoding="utf-8"))["episode_ref"]["sha256"]
    if payload["termination"].get("status") != "completed":
        result = {"success": False, "checks": {"execution_completed": False}, "measured": {}}
    else:
        result = evaluate(payload, params)
    failed = sorted(name for name, ok in result["checks"].items() if not ok)
    basis = ("auto-labelled from the task request stack.* thresholds; " +
             ("all checks pass" if result["success"] else "failed: " + ", ".join(failed)))
    doc = {"schema": SCHEMA, "basis": __doc__.split("\n\n")[1].replace("\n", " "),
           "episodes": {sha: {"label": "success" if result["success"] else "failure",
                              "attempt": "dev (auto)", "basis": basis,
                              "checks": result["checks"], "measured": result["measured"]}}}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"episode": sha, "label": doc["episodes"][sha]["label"], "failed": failed}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
