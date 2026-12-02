"""Fallback task IR for the block-stack example (debug path, not the task planner).

The full runner uses `datafarm.entry.task_plan`; this helper builds the same
`request-task/1` payload deterministically so the expert and scene can be
validated without a model call.

    python examples/task/block-stack/fallback_task.py --check WORK/check.json \\
        --store WORK/store --request examples/task/block-stack/request.yaml --work WORK
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

import yaml  # noqa: E402

from datafarm.adapters.inputs.request_yaml import load_request  # noqa: E402
from datafarm.kernel.artifacts import ArtifactDocument, ArtifactRef, IRKind  # noqa: E402
from datafarm.kernel.identifiers import storage_key  # noqa: E402
from datafarm.kernel.io import sha256_file  # noqa: E402
from datafarm.kernel.store import ArtifactStore  # noqa: E402
from datafarm.task.request_profile import validate_task_payload  # noqa: E402
from datafarm.task.to_task import build_task_request  # noqa: E402


def _facts(store: ArtifactStore, scene_ref: dict) -> list[dict]:
    graph = store.load(ArtifactRef.from_dict(scene_ref))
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
    return facts


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="fallback_task.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", type=Path, required=True)
    parser.add_argument("--store", type=Path, required=True)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args(argv)
    store = ArtifactStore(args.store)
    scene_ref = json.loads(args.check.read_text(encoding="utf-8"))["scene_graph"]
    graph = store.load(ArtifactRef.from_dict(scene_ref))
    args.work.mkdir(parents=True, exist_ok=True)
    source = args.request.read_bytes()
    payload, _ = build_task_request(yaml.safe_load(source), source_sha256=sha256_file(args.request),
                                    facts=_facts(store, scene_ref))
    task_yaml = args.work / "task-request.yaml"
    task_yaml.write_text(yaml.safe_dump(payload, sort_keys=False, allow_unicode=True), encoding="utf-8")
    request, request_ref = load_request(task_yaml, store)
    task_id = storage_key("task", {"request_id": request["request_id"], "scene_group_id": "group.block-stack", "slot": 0})
    task_revision = storage_key("task-revision", {"request_ref": request_ref.sha256, "scene_ref": scene_ref["sha256"],
                                                  "task_id": task_id})
    role_nodes = [("block_to_stack", "object.cube", "world"), ("base_block", "object.cube_base", "world"),
                  ("manipulator", "robot.airbot", "robot.airbot"), ("manipulation_tcp", "robot.airbot", "tcp.left")]
    known = {node["node_id"] for node in graph["nodes"]}
    roles = [{"role": role, "node_id": node, "frame_id": frame} for role, node, frame in role_nodes]
    if any(item["node_id"] not in known for item in roles):
        raise SystemExit("fallback task role references an unknown scene node")
    requirements = ["request.demand"] + [item["id"] for item in payload["goals"]] + \
                   [item["id"] for item in payload.get("constraints", [])]
    task_payload = {
        "profile": "request-task/1", "task_id": task_id, "task_revision": task_revision,
        "request_id": request["request_id"], "scene_id": graph["scene_id"], "demand": request["demand"],
        "roles": roles, "stage_graph": {"stages": [], "sync": []},
        "predicates": [{"id": "request.demand", "text": request["demand"]}, *request["goals"],
                       *request.get("constraints", [])],
        "forbidden_shortcuts": request.get("forbidden_shortcuts", []), "skill_evidence": [],
        "requirement_ids": requirements, "parameters": request.get("parameters", []),
    }
    validate_task_payload(task_payload)
    document = ArtifactDocument(kind=IRKind.TASK, artifact_id=task_revision,
                                created_at=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                                producer="e2e-block-stack.fallback", predecessors=(request_ref,),
                                evidence=(ArtifactRef.from_dict(scene_ref),), payload=task_payload)
    task_ref = store.put_document(document)
    (args.work / "scene-ref.json").write_text(json.dumps(scene_ref, indent=1) + "\n", encoding="utf-8")
    (args.work / "task-ref.json").write_text(json.dumps(task_ref.to_dict(), indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"task_ref": task_ref.to_dict(), "task_id": task_id,
                      "scene_id": graph["scene_id"], "task_request": str(task_yaml)}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
