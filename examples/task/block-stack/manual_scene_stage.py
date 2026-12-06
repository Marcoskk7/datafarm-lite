"""Manual-layout scene stage for the block-stack example (PR 3 fallback path).

The one-sentence scene-author path is blocked for this task: the agent's
accepted layouts selected `primitives_block_a01`, and the pinned NVIDIA-cube run
built a layout with `xyz_m`/`quat_zwyz` instead of the schema's
`position_m`/`quaternion_xyzw`. This stage prepares, plans and checks the
hand-authored NVIDIA-cube layout with `tools/scene_assemble.py` and writes the
same `scene-authoring-report.json` shape the runner's `refs` stage reads, with
explicit `source: manual-layout` provenance (no agent call ids, zero rounds).

    python manual_scene_stage.py --layout scene-layout.json --request request.yaml \\
        --work WORK/scene --cache CACHE --robot-package PACKAGE \\
        --prepare-python PY --check-python PY [--env-script ENV] [--probe-s 6]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
TOOL = REPO / "tools" / "scene_assemble.py"
TOLERANCES = {
    "settle_s": 2.0, "probe_s": 6.0, "drift_tol": 0.005, "speed_tol": 0.01,
    "joint_tol_active": 0.02, "joint_tol_passive": 0.005, "penetration_tol": 0.003,
    "nconmax": 4096, "njmax": 8192,
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(argv: list[str], *, env_script: str | None, what: str) -> subprocess.CompletedProcess:
    if env_script:
        argv = ["bash", "-c", 'source "$0" || exit $?; shift; exec "$@"', env_script, *argv]
    completed = subprocess.run(argv, capture_output=True, text=True)
    if completed.returncode != 0:
        tail = ((completed.stdout or "") + (completed.stderr or ""))[-2000:]
        raise SystemExit(f"{what} failed (exit {completed.returncode}):\n{tail}")
    return completed


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="manual_scene_stage.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--layout", type=Path, required=True)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--robot-package", type=Path, required=True)
    parser.add_argument("--prepare-python", default=sys.executable)
    parser.add_argument("--check-python", default=sys.executable)
    parser.add_argument("--env-script")
    parser.add_argument("--probe-s", type=float, default=TOLERANCES["probe_s"])
    args = parser.parse_args(argv)
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    prepared = work / "prepared"
    # A rerun (changed layout, request or package) keeps the previous scene: the e2e runner
    # moves the declared report/layout aside, and this stage moves its working tree aside.
    if prepared.exists() or (work / "scene-authoring-report.json").exists():
        index = 1
        while (work / f"previous-{index}").exists():
            index += 1
        old = work / f"previous-{index}"
        old.mkdir()
        for name in ("prepared", "scene-authoring-report.json", "scene-layout.json"):
            if (work / name).exists():
                os.replace(work / name, old / name)
    layout = work / "scene-layout.json"
    shutil.copyfile(args.layout, layout)
    spec = ["--spec", str(layout), "--work", str(prepared)]
    run([args.prepare_python, str(TOOL), "prepare", *spec, "--cache", str(args.cache),
         "--robot-package", str(args.robot_package)], env_script=None, what="prepare")
    run([args.prepare_python, str(TOOL), "plan", *spec], env_script=None, what="plan")
    tolerances = {**TOLERANCES, "probe_s": args.probe_s}
    check_argv = [args.check_python, str(TOOL), "check", *spec, "--headless"]
    for key in ("settle_s", "probe_s", "drift_tol", "speed_tol", "joint_tol_active",
                "joint_tol_passive", "penetration_tol"):
        check_argv += ["--" + key.replace("_", "-"), f"{float(tolerances[key]):g}"]
    check_argv += ["--nconmax", str(int(tolerances["nconmax"])),
                   "--njmax", str(int(tolerances["njmax"]))]
    run(check_argv, env_script=args.env_script, what="check")
    check = json.loads((prepared / "check.json").read_text(encoding="utf-8"))
    report = {
        "schema": "datafarm.scene-authoring-report/1",
        "source": "manual-layout",
        "request": {"path": str(args.request.resolve()), "sha256": sha256_file(args.request),
                    "request_id": None},
        "accepted": True,
        "stop_reason": "manual layout accepted by the host prepare/plan/check gate",
        "rounds": 0,
        "max_rounds": 0,
        "kinematic_only": False,
        "attempts_log": None,
        "agent_call_ids": [],
        "accepted_layout": {"path": "scene-layout.json", "sha256": sha256_file(layout),
                            "round": 0, "prepared_dir": "prepared", "check_evidence": "check.json"},
        "final": None,
        "verified": ["plan: footprint and kinematic reachability",
                     "check: settle stability, penetration, placement probes (Isaac Lab)"],
        "not_verified": ["scene-author agent not used: layout is hand-authored (source: manual-layout)"],
        "next_step": None,
    }
    (work / "scene-authoring-report.json").write_text(
        json.dumps(report, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"accepted": True, "source": "manual-layout",
                      "scene_graph": check["scene_graph"]["sha256"]}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
