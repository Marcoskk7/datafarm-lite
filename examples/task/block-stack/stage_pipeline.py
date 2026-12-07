"""Task-output pipeline glue for the block-stack example (PR 3).

Each subcommand is one runner stage. It reads the accepted scene/task refs from
`WORK` and calls the repository entries; it never re-implements a planner, the
recorder, the Judge or the gate.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(HERE))

PY = sys.executable


def load(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, sort_keys=True), encoding="utf-8")


def scene_info(work: Path) -> dict:
    return load(work / "refs" / "scene.json")


def cmd_refs(work: Path) -> int:
    report = load(work / "scene" / "scene-authoring-report.json")
    layout = report["accepted_layout"]
    prepared = (work / "scene" / layout["prepared_dir"]).resolve()
    check = load(prepared / "check.json")
    write(work / "refs" / "scene.json", {
        "scene_ref": check["scene_graph"], "prepared": str(prepared),
        "store": str(prepared / "store"), "check": str(prepared / "check.json"),
    })
    return 0


def cmd_capabilities(work: Path) -> int:
    from datafarm.kernel.store import ArtifactStore
    from datafarm.task.capabilities import build_capabilities
    info = scene_info(work)
    motion = load(REPO / "examples/task/block-stack/motion.json")
    budgets = load(REPO / "examples/task/block-stack/budgets.json")
    value = build_capabilities(ArtifactStore(info["store"]), info["scene_ref"],
                               motion=motion, budgets=budgets)
    write(work / "task" / "capabilities.json", value)
    write(work / "task" / "scene-ref.json", info["scene_ref"])
    return 0


def stage_provider_config(work: Path, stage: str) -> Path:
    """Per-stage copy of the run's provider config with its own `work_root`.

    The FYP gateway budget (requests, output tokens, a one-hour deadline) lives under
    `work_root`. Sharing one across stages lets an operator review between task-plan and
    judge-build outlive the window, and the later stage is refused before any request.
    """
    config = load(work / "codex-provider.json")
    config["work_root"] = str(work / "provider" / stage)
    path = work / "provider" / f"{stage}.codex-provider.json"
    write(path, config)
    return path


def cmd_task_plan(work: Path) -> int:
    import plan_task_stage
    info = scene_info(work)
    os.environ["SCENE_PREP"] = info["prepared"]
    os.environ["TASK_DIR"] = str(work / "task")
    os.environ["PLAN_OUT"] = "plan"
    os.environ["CODEX_PROVIDER_CONFIG"] = str(stage_provider_config(work, "task-plan"))
    return plan_task_stage.main()


def cmd_dev(work: Path, seed: int) -> int:
    import dev_rollout_stage
    info = scene_info(work)
    table = load(work / "task" / "task-table.json")
    entry = table["tasks"][0]
    config = {
        "family": "block-stack", "store": info["store"], "prepared": info["prepared"],
        "scene_ref": info["scene_ref"], "task_ref": entry["task_ref"],
        "expert": str(REPO / "examples/task/block-stack/expert.py"),
        "control_profile": load(REPO / "examples/task/block-stack/control-profile.json"),
        "settle_steps": 120, "max_bytes": 400_000_000,
        "expert_budget": {"timeout_s": 900, "max_calls": 1000},
        "launcher_args": ["--headless"],
    }
    cfg = work / "dev" / "dev-config.json"
    write(cfg, config)
    return dev_rollout_stage.main(["--config", str(cfg), "--seed", str(seed),
                                   "--output-dir", str(work / "dev")])


def cmd_judge_build(work: Path, labels_path: Path) -> int:
    from datafarm.entry.judge_cli import build_provider
    from datafarm.judge.compiler import JudgeCompiler
    from datafarm.judge.contract_binding import bind_contract, observation_spec, source_binding
    from datafarm.judge.episode_input import project_episode
    from datafarm.judge.protocol import JudgeError, build_input
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.kernel.store import ArtifactStore
    info = scene_info(work)
    store = ArtifactStore(info["store"])
    table = load(work / "task" / "task-table.json")
    entry = table["tasks"][0]
    plan = load(work / "task" / "plan-result.json")
    scene_ref = info["scene_ref"]
    task_doc = store.load(ArtifactRef.from_dict(entry["task_ref"]))
    graph = store.load(ArtifactRef.from_dict(scene_ref))
    public = store.load(ArtifactRef.from_dict(plan["public_task_refs"][0]))
    binding = source_binding(store, entry["task_ref"], scene_ref)
    episode_ref = load(work / "dev" / "episode-ref.json")["episode_ref"]
    episode = load(work / "dev" / "episode.json")
    payload = episode["payload"]
    # Operator labels are a run input, not source: writing one must not change the source pin
    # (that would invalidate the run that recorded the episode). The runner hashes the file
    # into this stage's identity.
    labels = load(labels_path)
    if labels.get("schema") != "datafarm.block-stack-labels/2":
        raise ValueError(f"{labels_path} must be datafarm.block-stack-labels/2 (keyed by episode sha256)")
    # An operator label belongs to one recorded episode; a new dev rollout needs its own entry.
    entry_label = labels["episodes"].get(episode_ref["sha256"])
    if entry_label is None:
        print(f"no operator label for dev episode {episode_ref['sha256']}; add it to {labels_path}", file=sys.stderr)
        return 2
    label = entry_label["label"]
    cases = [{"id": "dev.recorded.1", "episode": project_episode(payload),
              "expected_outcome": label, "violates": []}]
    observations = observation_spec(payload, public, binding)
    judge = work / "judge"
    inputs = build_input(task_doc, graph, observations, cases)
    case_sources = {"dev.recorded.1": {"label": label, "episode_sha256": episode_ref["sha256"],
                                       "label_basis": entry_label["basis"], "termination": payload["termination"]}}
    files = {"case-sources.json": case_sources, "input-task.json": task_doc, "input-scene.json": graph,
             "input-observations.json": observations}
    provider_config = load(stage_provider_config(work, "judge-build"))
    os.environ["PATH"] = str(Path(provider_config["executable"]).parent) + ":" + os.environ.get("PATH", "")
    provider = build_provider(provider_config)
    compiler = JudgeCompiler(provider, max_candidates=3)
    result = _build_judge(work, judge, files,
                          lambda deps: compiler.build(inputs, judge / "build", deps), JudgeError)
    write(judge / "build-result.json", result)
    if result.get("status") != "frozen":
        return 2
    bundle = Path(result["bundle"])
    anchor = result["freeze_ref"]["sha256"]
    contract = bind_contract(store, entry["task_ref"], scene_ref, bundle, anchor)
    write(judge / "task-contract-ref.json", contract.to_dict())
    (judge / "anchor.txt").write_text(anchor + "\n", encoding="utf-8")
    write(judge / "freeze.json", {"bundle": str(bundle.resolve()), "sha256": anchor})
    return 0


def _reusable_judge(judge: Path, files: dict) -> bool:
    """Keep a frozen build whose inputs are unchanged; the compiler checks the rest of its identity.

    An exhausted build would collide with its own candidate folders and an interrupted one leaves a
    stale build lock, so anything not frozen (or with changed/malformed inputs) starts fresh.
    """
    for name, value in files.items():
        path = judge / name
        try:
            if not path.is_file() or load(path) != json.loads(json.dumps(value, sort_keys=True)):
                return False
        except json.JSONDecodeError:
            return False  # a write interrupted mid-file: treat as changed and set the attempt aside
    try:
        return load(judge / "build" / "build.json").get("status") == "frozen"
    except (OSError, json.JSONDecodeError):
        return False


def _set_aside(work: Path, judge: Path) -> None:
    index = 1
    while (work / f"judge.previous-{index}").exists():
        index += 1
    os.replace(judge, work / f"judge.previous-{index}")


def _build_judge(work: Path, judge: Path, files: dict, build, identity_error) -> dict:
    """Reuse a frozen judge with unchanged inputs; set every other earlier attempt aside.

    The compiler checks its full identity (provider fingerprint, compiler source) against a reused
    build and refuses a change; that build is then kept as judge.previous-<n> and compiled afresh.
    """
    if judge.exists() and not _reusable_judge(judge, files):
        _set_aside(work, judge)

    def attempt() -> dict:
        judge.mkdir(parents=True, exist_ok=True)
        for name, value in files.items():
            if not (judge / name).exists():
                write(judge / name, value)
        return build({"input-" + key: judge / f"input-{key}.json" for key in ("task", "scene", "observations")})

    try:
        return attempt()
    except identity_error as exc:
        if "Build inputs/code changed" not in str(exc):
            raise
        _set_aside(work, judge)
        return attempt()


# Defaults are the lab30 PlatforMAX layout. Another deployment passes --proot/--expert-python/
# --expert-stdlib in the e2e stage command, which is part of the stage identity, so a change reruns it.
RUNTIME_DEFAULTS = {
    "executable": "/home/isaac/tools/proot/bin/proot",
    "python": "/opt/data/private/isaaclab/python-runtimes/cpython-3.12.16-linux-x86_64-gnu/bin/python3.12",
    "stdlib": "/opt/data/private/isaaclab/python-runtimes/cpython-3.12.16-linux-x86_64-gnu/lib/python3.12",
}


def cmd_accept_config(work: Path, runtime_paths: dict | None = None) -> int:
    from datafarm.adapters.sandbox.scene_proot import validate_runtime
    info = scene_info(work)
    table = load(work / "task" / "task-table.json")
    entry = table["tasks"][0]
    contract = load(work / "judge" / "task-contract-ref.json")
    freeze = load(work / "judge" / "freeze.json")
    runtime = {"mode": "proot", "acknowledge_weak_isolation": True,
               **{key: (runtime_paths or {}).get(key) or default for key, default in RUNTIME_DEFAULTS.items()}}
    validate_runtime(runtime)
    config = {
        "family": "block-stack", "store": info["store"], "prepared": info["prepared"],
        "scene_ref": info["scene_ref"], "task_ref": entry["task_ref"],
        "expert": str(REPO / "examples/task/block-stack/expert.py"),
        "control_profile": load(REPO / "examples/task/block-stack/control-profile.json"),
        "settle_steps": 120, "max_bytes": 400_000_000,
        "task_contract_ref": contract,
        "expert_budget": {"timeout_s": 900, "max_calls": 1000},
        "expert_runtime": runtime,
        # scene_job checks this exact {directory, sha256} shape against the bound contract.
        "judge_freeze": {"directory": freeze["bundle"], "sha256": freeze["sha256"]},
        "launcher_args": ["--headless"],
    }
    write(work / "accept" / "accept-config.json", config)
    return 0


def cmd_accept(work: Path, seed: int) -> int:
    from datafarm.entry import scene_job
    from datafarm.kernel.io import sha256_file
    factory = REPO / "src" / "datafarm" / "entry" / "scene_rollout_factory.py"
    config = work / "accept" / "accept-config.json"
    output = work / "accept" / "rollout"
    if output.exists():
        # Keep the earlier attempt's evidence (episode ref, worker logs) next to the new one.
        index = 1
        while (output.parent / f"rollout.previous-{index}").exists():
            index += 1
        os.replace(output, output.parent / f"rollout.previous-{index}")
    return scene_job.main([
        "--factory", str(factory), "--factory-sha256", sha256_file(factory),
        "--config", str(config), "--config-sha256", sha256_file(config),
        "--expert", str(REPO / "examples/task/block-stack/expert.py") + ":TaskExpert",
        "--seed", str(seed), "--attempt-id", f"accept.seed-{seed}",
        "--output", str(output)])


def cmd_judge_eval(work: Path) -> int:
    from datafarm.judge.contract_binding import evaluate_episode
    from datafarm.kernel.store import ArtifactStore
    info = scene_info(work)
    episode_ref = load(work / "accept" / "rollout" / "episode-ref.json")
    if "episode_ref" in episode_ref:
        episode_ref = episode_ref["episode_ref"]
    contract = load(work / "judge" / "task-contract-ref.json")
    freeze = load(work / "judge" / "freeze.json")
    receipt, _ = evaluate_episode(ArtifactStore(info["store"]), episode_ref, contract,
                                  freeze["bundle"], freeze["sha256"])
    write(work / "accept" / "verdict.json", receipt["result"])
    write(work / "accept" / "judge-receipt.json", receipt)
    result = receipt["result"]
    if result.get("outcome") != "success" or result.get("success") is not True:
        print(f"judge verdict is {result.get('outcome')!r}; not rendering or exporting this episode", file=sys.stderr)
        return 2
    return 0


def cmd_render_spec(work: Path) -> int:
    info = scene_info(work)
    render = {"engine": "isaac_rtx", "views": ["head", "third_person"], "materials": 2, "lights": 2}
    return subprocess.run([PY, str(REPO / "tools" / "render_episode.py"), "spec",
                           "--work", info["prepared"],
                           "--episode", str(work / "accept" / "rollout" / "episode-ref.json"),
                           "--variants", str(REPO / "examples/task/block-stack/appearance.v1.json"),
                           "--render", json.dumps(render), "--fps", "30",
                           "--out", str(work / "accept" / "render-spec.json")], check=False).returncode


def cmd_render(work: Path) -> int:
    info = scene_info(work)
    return subprocess.run([PY, str(REPO / "tools" / "render_episode.py"), "render",
                           "--work", info["prepared"],
                           "--spec", str(work / "accept" / "render-spec.json"),
                           "--out", str(work / "accept" / "render-out.json"),
                           "--headless"], check=False).returncode


def cmd_export(work: Path) -> int:
    from datafarm.entry.episode_export import main as export_main
    info = scene_info(work)
    return export_main(["--store", info["store"],
                        "--episode-ref", str(work / "accept" / "rollout" / "episode-ref.json"),
                        "--output", str(work / "accept" / "episode.h5"),
                        "--verdict", str(work / "accept" / "verdict.json"),
                        "--manifest", str(work / "accept" / "hdf5-manifest.json")])


def cmd_gate(work: Path) -> int:
    from datafarm.entry.episode_gate import main as gate_main
    info = scene_info(work)
    freeze = load(work / "judge" / "freeze.json")
    return gate_main(["--store", info["store"],
                      "--episode-ref", str(work / "accept" / "rollout" / "episode-ref.json"),
                      "--verdict", str(work / "accept" / "verdict.json"),
                      "--render-out", str(work / "accept" / "render-out.json"),
                      "--hdf5", str(work / "accept" / "episode.h5"),
                      "--bundle", freeze["bundle"], "--freeze-sha256", freeze["sha256"],
                      "--output", str(work / "accept" / "gate.json")])


COMMANDS = {
    "refs": lambda args: cmd_refs(args.work),
    "capabilities": lambda args: cmd_capabilities(args.work),
    "task-plan": lambda args: cmd_task_plan(args.work),
    "dev": lambda args: cmd_dev(args.work, args.seed),
    "judge-build": lambda args: cmd_judge_build(args.work, args.labels),
    "accept-config": lambda args: cmd_accept_config(args.work, {"executable": args.proot,
                                                                "python": args.expert_python,
                                                                "stdlib": args.expert_stdlib}),
    "accept": lambda args: cmd_accept(args.work, args.seed),
    "judge-eval": lambda args: cmd_judge_eval(args.work),
    "render-spec": lambda args: cmd_render_spec(args.work),
    "render": lambda args: cmd_render(args.work),
    "export": lambda args: cmd_export(args.work),
    "gate": lambda args: cmd_gate(args.work),
}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="examples/task/block-stack/stage_pipeline.py", description=__doc__)
    parser.add_argument("stage", choices=sorted(COMMANDS))
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--labels", type=Path, help="operator labels (judge-build); a run input, not source")
    parser.add_argument("--proot", help="accept-config: PRoot executable (default: lab30 path)")
    parser.add_argument("--expert-python", help="accept-config: expert Python (default: lab30 path)")
    parser.add_argument("--expert-stdlib", help="accept-config: expert stdlib directory (default: lab30 path)")
    args = parser.parse_args(argv)
    if args.stage == "judge-build" and args.labels is None:
        parser.error("judge-build requires --labels")
    args.work = args.work.resolve()
    return COMMANDS[args.stage](args)


if __name__ == "__main__":
    raise SystemExit(main())
