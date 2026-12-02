"""Stage glue for the block-stack example (the runner keeps stage logic out of itself).

Subcommands: refs, facts, scene-group, task-ref, dev-config, judge-inputs,
judge-build, judge-freeze, accept.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from datafarm.kernel.artifacts import ArtifactRef  # noqa: E402
from datafarm.kernel.io import sha256_file, sha256_json  # noqa: E402
from datafarm.kernel.store import ArtifactStore  # noqa: E402


def _json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def _scene_ref(work: Path) -> dict:
    return _json(work / "scene-ref.json")


def _store(work: Path) -> ArtifactStore:
    return ArtifactStore(work / "prepared" / "store")


def cmd_refs(args) -> int:
    work = args.work.resolve()
    report = _json(work / "scene" / "scene-authoring-report.json")
    accepted = report["accepted_layout"]
    prepared = work / "scene" / accepted["prepared_dir"]
    check = work / "scene" / accepted["check_evidence"]
    scene_ref = _json(check)["scene_graph"]
    _write(work / "scene-ref.json", scene_ref)
    (work / "prepared-path.txt").write_text(str(prepared.resolve()) + "\n", encoding="utf-8")
    link = work / "prepared"
    if link.is_symlink() or link.exists():
        if link.is_symlink():
            link.unlink()
        else:
            raise SystemExit(f"{link} exists and is not a symlink")
    link.symlink_to(prepared.resolve(), target_is_directory=True)
    print(json.dumps({"scene_ref": scene_ref, "prepared": str(prepared)}, indent=1))
    return 0


def cmd_facts(args) -> int:
    work = args.work.resolve()
    store = _store(work)
    graph = store.load(ArtifactRef.from_dict(_scene_ref(work)))
    node = next(item for item in graph["nodes"] if item["node_id"] == "object.cube")
    asset = next(item for item in graph["assets"] if item["asset_id"] == node["asset_id"])
    record = store.load(ArtifactRef.from_dict(asset["record"]))
    mass = next((q["value"] for q in record["physical_quantities"] if q["name"] == "mass"), None)
    basis = ("Host AssetRecord inspection of the accepted scene; bbox_m and the measured mass quantity. "
             "These are geometry/mass facts used to define the stacking predicate, not a success tolerance.")
    facts = [
        {"id": "cube.width_m", "value": record["bbox_m"][0], "unit": "m", "purpose": "task_success",
         "origin": "provided", "basis": basis, "requirement_ids": ["goal.object-on-object"]},
        {"id": "cube.height_m", "value": record["bbox_m"][2], "unit": "m", "purpose": "task_success",
         "origin": "provided", "basis": basis, "requirement_ids": ["goal.object-on-object"]},
    ]
    if mass is not None:
        facts.append({"id": "cube.mass_kg", "value": mass, "unit": "kg", "purpose": "cohort",
                      "origin": "provided", "basis": basis, "requirement_ids": ["goal.object-on-object"]})
    _write(work / "task-facts.json", facts)
    print(json.dumps(facts, indent=1))
    return 0


def cmd_scene_group(args) -> int:
    work = args.work.resolve()
    capabilities = _json(work / "capabilities.json")
    group = {"scene_group_id": "group.block-stack", "scene_refs": [_scene_ref(work)],
             "capabilities": [capabilities]}
    _write(work / "scene-group.json", group)
    print(json.dumps({"scene_group": str(work / "scene-group.json")}, indent=1))
    return 0


def cmd_task_ref(args) -> int:
    work = args.work.resolve()
    result = _json(work / "task-plan-result.json")
    store = _store(work)
    table = store.load(ArtifactRef.from_dict(result["table_ref"]))
    task = table["tasks"][0]
    _write(work / "task-ref.json", task["task_ref"])
    _write(work / "public-task-ref.json", result["public_task_refs"][0])
    print(json.dumps({"task_ref": task["task_ref"], "status": task["status"]}, indent=1))
    return 0


def cmd_dev_config(args) -> int:
    work = args.work.resolve()
    config = {
        "store": str((work / "prepared" / "store").resolve()),
        "prepared": str((work / "prepared").resolve()),
        "scene_ref": _scene_ref(work),
        "task_ref": _json(work / "task-ref.json"),
        "control_profile": _json(Path(args.control_profile)),
        "settle_steps": args.settle_steps,
        "max_bytes": args.max_bytes,
    }
    _write(work / "dev-config.json", config)
    print(json.dumps(config, indent=1))
    return 0


def cmd_judge_inputs(args) -> int:
    from datafarm.judge.contract_binding import observation_spec, source_binding
    from datafarm.judge.episode_input import project_episode

    work = args.work.resolve()
    store = _store(work)
    task_ref = _json(work / "task-ref.json")
    scene_ref = _scene_ref(work)
    public = store.load(ArtifactRef.from_dict(_json(work / "public-task-ref.json")))
    binding = source_binding(store, task_ref, scene_ref)
    episode_ref = _json(work / "dev" / "episode-ref.json")
    if "episode_ref" in episode_ref:
        episode_ref = episode_ref["episode_ref"]
    if episode_ref is None:
        raise SystemExit("dev rollout produced no Episode")
    payload = store.load(ArtifactRef.from_dict(episode_ref))["payload"]
    label = args.label or (_json(Path(args.labels))["dev"] if args.labels else "failure")
    cases = [{"id": "dev.recorded.1", "episode": project_episode(payload),
              "expected_outcome": label, "violates": []}]
    observations = observation_spec(payload, public, binding)
    task_doc = store.load(ArtifactRef.from_dict(task_ref))
    graph = store.load(ArtifactRef.from_dict(scene_ref))
    _write(work / "judge" / "task.json", task_doc)
    _write(work / "judge" / "scene.json", graph)
    _write(work / "judge" / "observations.json", observations)
    _write(work / "judge" / "cases.json", cases)
    _write(work / "judge" / "case-sources.json", {"dev.recorded.1": {"label": label,
                                                                     "termination": payload["termination"]}})
    print(json.dumps({"observations": len(observations.get("available_fields", [])), "cases": len(cases),
                      "label": label}, indent=1))
    return 0


def _judge_cli(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", "datafarm.entry.judge_cli", *args],
                          cwd=ROOT, text=True, capture_output=True)


def cmd_judge_build(args) -> int:
    from datafarm.entry.judge_cli import build_provider
    from datafarm.judge.compiler import JudgeCompiler
    from datafarm.judge.protocol import build_input

    work = args.work.resolve()
    out = work / "judge" / "build-result.json"
    if out.exists():
        raise SystemExit(f"{out} exists; judge builds are immutable")
    task = _json(work / "judge" / "task.json")
    scene = _json(work / "judge" / "scene.json")
    observations = _json(work / "judge" / "observations.json")
    cases = _json(work / "judge" / "cases.json")
    inputs = build_input(task, scene, observations, cases)
    provider_config = _json(Path(args.provider_config))
    os.environ["PATH"] = str(Path(provider_config["executable"]).parent) + ":" + os.environ.get("PATH", "")
    provider = build_provider(provider_config)
    deps = {"input-task": work / "judge" / "task.json", "input-scene": work / "judge" / "scene.json",
            "input-observations": work / "judge" / "observations.json", "input-cases": work / "judge" / "cases.json"}
    result = JudgeCompiler(provider, max_candidates=3).build(inputs, work / "judge" / "build", deps)
    _write(out, result)
    print(json.dumps({k: result.get(k) for k in ("status", "bundle", "freeze_ref", "reason")}, indent=1,
                     default=str))
    return 0 if result.get("status") == "frozen" else 2


def cmd_judge_freeze(args) -> int:
    work = args.work.resolve()
    build = _json(work / "judge" / "build-result.json")
    if build.get("status") != "frozen":
        raise SystemExit("judge build is not frozen")
    bundle = build["bundle"]
    anchor = build["freeze_ref"]["sha256"]
    out = work / "judge" / "contract-ref.json"
    result = _judge_cli(["bind-episode-contract", "--store", str((work / "prepared" / "store").resolve()),
                         "--bundle", bundle, "--freeze-sha256", anchor,
                         "--task-ref", str(work / "task-ref.json"),
                         "--scene-ref", str(work / "scene-ref.json"), "--output", str(out)])
    if result.returncode != 0:
        raise SystemExit(f"contract bind failed: {result.stderr[-500:]}")
    _write(work / "judge" / "bundle.txt", {"directory": bundle, "sha256": anchor})
    print(json.dumps({"directory": bundle, "sha256": anchor, "contract": str(out)}, indent=1))
    return 0


def cmd_accept(args) -> int:
    work = args.work.resolve()
    build = _json(work / "judge" / "bundle.txt")
    config = {
        "family": "block-stack",
        "store": str((work / "prepared" / "store").resolve()),
        "prepared": str((work / "prepared").resolve()),
        "scene_ref": _scene_ref(work),
        "task_ref": _json(work / "task-ref.json"),
        "expert": str(Path(args.expert).resolve()),
        "control_profile": _json(Path(args.control_profile)),
        "settle_steps": args.settle_steps,
        "max_bytes": args.max_bytes,
        "task_contract_ref": _json(work / "judge" / "contract-ref.json"),
        "judge_freeze": build,
        "expert_budget": {"timeout_s": 1200, "max_calls": 1000},
        "launcher_args": ["--headless"],
    }
    if args.expert_runtime is not None:
        config["expert_runtime"] = _json(Path(args.expert_runtime))
    out_dir = work / "accept"
    config_path = out_dir / "scene-job-config.json"
    if config_path.exists():
        raise SystemExit(f"{config_path} exists")
    _write(config_path, config)
    factory = ROOT / "src" / "datafarm" / "entry" / "scene_rollout_factory.py"
    rollout = out_dir / "rollout"
    if rollout.exists():
        import time
        rollout.rename(out_dir / ("rollout.prev-" + time.strftime("%Y%m%dT%H%M%SZ")))
    argv = [sys.executable, "-m", "datafarm.entry.scene_job",
            "--factory", str(factory), "--factory-sha256", sha256_file(factory),
            "--config", str(config_path), "--config-sha256", sha256_file(config_path),
            "--expert", str(Path(args.expert).resolve()) + ":TaskExpert",
            "--seed", str(args.seed), "--attempt-id", args.attempt_id, "--output", str(rollout)]
    (out_dir / "scene-job-argv.json").write_text(json.dumps(argv, indent=1), encoding="utf-8")
    code = subprocess.run(argv, cwd=ROOT).returncode
    return code


def _run_module(module: str, args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-m", module, *args], cwd=ROOT, text=True, capture_output=True)


def cmd_task_plan(args) -> int:
    from datafarm.adapters.agent_harness.codex import structured
    from datafarm.entry.codex_gateway import bind_gateway
    from datafarm.entry.task_plan import plan_request

    work = args.work.resolve()
    out = work / "task-plan-result.json"
    if out.exists():
        raise SystemExit(f"{out} exists; planning results are immutable")
    group = _json(work / "scene-group.json")
    provider, gateway = bind_gateway(_json(Path(args.provider_config)))
    if gateway is None:
        raise SystemExit("provider config needs a gateway section")
    os.environ["PATH"] = str(Path(provider["executable"]).parent) + ":" + os.environ.get("PATH", "")

    def call(request, **kwargs):
        return structured.structured_call(request, gateway=gateway, **kwargs)

    result = plan_request(request_yaml=work / "task-request.yaml", scene_refs=group["scene_refs"],
                          capabilities=group["capabilities"], scene_group_id=group["scene_group_id"],
                          store=ArtifactStore(work / "prepared" / "store"), out_dir=work / "task-plan",
                          provider_config=provider, approve_model=True, call=call)
    _write(out, result)
    print(json.dumps({"table_id": result.get("table_id"),
                      "public_tasks": len(result.get("public_task_refs", []))}, indent=1))
    return 0


def cmd_judge_evaluate(args) -> int:
    work = args.work.resolve()
    build = _json(work / "judge" / "bundle.txt")
    out = work / "accept" / "verdict.json"
    if out.exists():
        raise SystemExit(f"{out} exists")
    result = _run_module("datafarm.entry.judge_cli", [
        "evaluate-recorded", "--store", str((work / "prepared" / "store").resolve()),
        "--bundle", build["directory"], "--freeze-sha256", build["sha256"],
        "--episode-ref", str(work / "accept" / "rollout" / "episode-ref.json"),
        "--contract-ref", str(work / "judge" / "contract-ref.json"), "--output", str(out)])
    (work / "accept" / "judge-evaluate.stdout").write_text(result.stdout, encoding="utf-8")
    (work / "accept" / "judge-evaluate.stderr").write_text(result.stderr, encoding="utf-8")
    if result.returncode != 0:
        raise SystemExit(f"judge evaluation failed: {result.stderr[-500:]}")
    value = _json(out)
    print(json.dumps({k: value.get(k) for k in ("outcome", "success", "reason_code")}, indent=1))
    return 0 if value.get("outcome") == "success" else 2


def cmd_export(args) -> int:
    work = args.work.resolve()
    out = work / "accept" / "episode.h5"
    manifest = work / "accept" / "hdf5-manifest.json"
    if out.exists() or manifest.exists():
        raise SystemExit("HDF5 export already exists")
    result = _run_module("datafarm.entry.episode_export", [
        "--store", str((work / "prepared" / "store").resolve()),
        "--episode-ref", str(work / "accept" / "rollout" / "episode-ref.json"),
        "--output", str(out), "--verdict", str(work / "accept" / "verdict.json"),
        "--manifest", str(manifest)])
    (work / "accept" / "export.stdout").write_text(result.stdout, encoding="utf-8")
    (work / "accept" / "export.stderr").write_text(result.stderr, encoding="utf-8")
    if result.returncode != 0:
        raise SystemExit(f"HDF5 export failed: {result.stderr[-500:]}")
    print(json.dumps(_json(manifest), indent=1)[:1000])
    return 0


def cmd_gate(args) -> int:
    work = args.work.resolve()
    build = _json(work / "judge" / "bundle.txt")
    out = work / "accept" / "gate.json"
    if out.exists():
        raise SystemExit(f"{out} exists")
    result = _run_module("datafarm.entry.episode_gate", [
        "--store", str((work / "prepared" / "store").resolve()),
        "--episode-ref", str(work / "accept" / "rollout" / "episode-ref.json"),
        "--verdict", str(work / "accept" / "verdict.json"),
        "--render-out", str(work / "render-out.json"),
        "--hdf5", str(work / "accept" / "episode.h5"),
        "--bundle", build["directory"], "--freeze-sha256", build["sha256"],
        "--output", str(out)])
    print(result.stdout[-2000:])
    return result.returncode



def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="stage_helpers.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, fn in (("refs", cmd_refs), ("facts", cmd_facts), ("scene-group", cmd_scene_group),
                     ("task-plan", cmd_task_plan), ("task-ref", cmd_task_ref),
                     ("judge-inputs", cmd_judge_inputs), ("judge-build", cmd_judge_build),
                     ("judge-freeze", cmd_judge_freeze), ("accept", cmd_accept),
                     ("judge-evaluate", cmd_judge_evaluate), ("export", cmd_export), ("gate", cmd_gate)):
        child = sub.add_parser(name)
        child.set_defaults(func=fn)
        if name in ("refs", "facts", "scene-group", "task-plan", "task-ref", "judge-inputs",
                    "judge-build", "judge-freeze", "accept", "judge-evaluate", "export", "gate"):
            child.add_argument("--work", type=Path, required=True)
        if name == "dev-config":
            pass
        if name == "judge-inputs":
            child.add_argument("--label", choices=["success", "failure"])
            child.add_argument("--labels", type=Path)
        if name in ("judge-build", "task-plan"):
            child.add_argument("--provider-config", type=Path, required=True)
        if name == "accept":
            child.add_argument("--expert", type=Path, required=True)
            child.add_argument("--control-profile", type=Path, required=True)
            child.add_argument("--expert-runtime", type=Path)
            child.add_argument("--settle-steps", type=int, default=120)
            child.add_argument("--max-bytes", type=int, default=400000000)
            child.add_argument("--seed", type=int, required=True)
            child.add_argument("--attempt-id", required=True)
    dev = sub.add_parser("dev-config")
    dev.set_defaults(func=cmd_dev_config)
    dev.add_argument("--work", type=Path, required=True)
    dev.add_argument("--control-profile", type=Path, required=True)
    dev.add_argument("--settle-steps", type=int, default=120)
    dev.add_argument("--max-bytes", type=int, default=400000000)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
