"""Development rollout stage for the block-stack example.

The dev episode feeds the Judge author; it is recorded before a Judge contract
exists, so it composes the trusted factory and `record_scene_episode` directly
instead of going through `scene_job` (which requires a frozen contract for the
PRoot worker path). The acceptance rollout uses `scene_job` with the contract.

usage: dev_rollout_stage.py --config e2e-stage.json --seed 0 --output-dir DIR
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path
import sys
import time

from datafarm.entry import scene_rollout
from datafarm.entry.scene_rollout_factory import create_resources
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.store import ArtifactStore


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="dev_rollout_stage.py", description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--attempt-prefix", default="dev")
    args = parser.parse_args(argv)
    config = json.loads(args.config.read_text(encoding="utf-8"))
    expert_path = Path(config["expert"]).resolve()
    class_name = config.get("expert_class", "TaskExpert")
    output = args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    started = time.time()
    resources = create_resources(config, seed=args.seed)
    store = resources["store"]
    expert_bytes = store.load_bytes(ArtifactRef.from_dict(resources["expert_ref"]))
    spec = importlib.util.spec_from_file_location("task_expert_under_test", expert_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    expert_class = getattr(module, class_name)

    def executor(actions, source):
        if source != expert_bytes:
            raise ValueError("expert source changed before execution")
        try:
            expert_class().run(actions)
        except Exception:
            import traceback
            traceback.print_exc()
            raise

    resources.pop("expert_budget", None)
    close = resources.pop("close", None)
    trace = []
    attempt_id = f"{args.attempt_prefix}.seed-{args.seed}.{int(started)}"
    try:
        result = scene_rollout.record_scene_episode(**resources, expert=None, expert_executor=executor,
                                                   attempt_id=attempt_id, primitive_trace=trace)
    finally:
        if close is not None:
            close()
    summary = {"seed": args.seed, "attempt_id": attempt_id, "expert_ref": resources["expert_ref"],
               "scene_ref": config["scene_ref"], "task_ref": config["task_ref"],
               "task_contract_ref": config.get("task_contract_ref"), **result,
               "timing_s": round(time.time() - started, 2)}
    if result.get("episode_ref"):
        document = store.load(ArtifactRef.from_dict(result["episode_ref"]))
        (output / "episode.json").write_text(json.dumps(document, indent=1), encoding="utf-8")
    (output / "result.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    (output / "episode-ref.json").write_text(json.dumps({"episode_ref": result.get("episode_ref")}), encoding="utf-8")
    (output / "initial-state.json").write_text(json.dumps({"valid": result.get("episode_ref") is not None,
                                                           "family": config["family"]}), encoding="utf-8")
    print("DEV_ROLLOUT", json.dumps({k: summary.get(k) for k in
                                     ("seed", "execution_status", "trace_complete", "episode_ref", "reason_code")}))
    return 0 if result.get("episode_ref") is not None else 2


if __name__ == "__main__":
    raise SystemExit(main())
