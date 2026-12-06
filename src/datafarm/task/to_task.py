"""Strict `datafarm.request/1` -> `datafarm.task-request/1` normalization.

The projection carries only what the request states. Unknown or ambiguous end
relations fail instead of being guessed. The output YAML is the B-line source;
the A-line request bytes are recorded in the sidecar metadata and in the
`original_request_ref` used for validation, not written into the YAML (B's
ingestion pins the YAML it reads).
"""
from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from typing import Any

from datafarm.kernel.artifacts import ArtifactRef
from datafarm.request.schema import RequestDoc, validate_request as validate_a_request
from datafarm.task.request_profile import validate_request as validate_task_request

META_SCHEMA = "datafarm.request-to-task/1"
MAX_FACTS = 256
FACT_FIELDS = {"id", "value", "unit", "purpose", "origin", "basis", "requirement_ids"}
ALLOWED_FACT_FIELDS = FACT_FIELDS | {"evidence_ref"}
GOAL_IDS = {"in": "goal.object-in-receptacle", "on": "goal.object-on-object"}


def _goal(scene: Mapping[str, Any]) -> dict[str, str]:
    objects = {o["object_id"]: o for o in scene["objects"]}
    goal = scene.get("goal")
    if goal is None:
        task_objects = [o for o in scene["objects"] if o["role"] == "task_object"]
        receptacles = [o for o in scene["objects"] if o["role"] == "receptacle"]
        if len(task_objects) != 1 or len(receptacles) != 1:
            raise ValueError(
                "request has no scene.goal and cannot infer one: "
                f"found {len(task_objects)} task_object and {len(receptacles)} receptacle objects")
        goal = {"relation": "in", "subject": task_objects[0]["object_id"],
                "object": receptacles[0]["object_id"]}
    subject = objects.get(goal["subject"])
    target = objects.get(goal["object"])
    if subject is None or target is None:
        raise ValueError("scene.goal must reference object_ids in scene.objects")
    if subject["role"] != "task_object":
        raise ValueError("scene.goal subject must have role task_object")
    if goal["relation"] == "in" and target["role"] != "receptacle":
        raise ValueError("scene.goal relation 'in' requires the target role receptacle")
    if goal["relation"] == "on" and target["role"] not in ("receptacle", "background"):
        raise ValueError("scene.goal relation 'on' requires the target role receptacle or background")
    return {"relation": goal["relation"], "subject": goal["subject"], "object": goal["object"]}


def _goal_text(goal: Mapping[str, str], objects: Mapping[str, Mapping[str, Any]]) -> str:
    subject, target = objects[goal["subject"]], objects[goal["object"]]
    if goal["relation"] == "in":
        return (f"The {subject['category']} ({subject['object_id']}) ends up inside the "
                f"{target['category']} ({target['object_id']}).")
    return (f"The {subject['category']} ({subject['object_id']}) ends up stacked on top of the "
            f"{target['category']} ({target['object_id']}).")


def _constraints(goal: Mapping[str, str], objects: Mapping[str, Mapping[str, Any]]) -> list[dict[str, str]]:
    target = objects[goal["object"]]
    state = (target.get("constraints") or {}).get("joint_state")
    if state is None:
        return []
    return [{"id": f"constraint.target-{'preopened' if state == 'open' else 'closed'}",
             "text": f"The {target['category']} ({target['object_id']}) is already {state} at the start."}]


def _facts(value: Any, goal_id: str) -> list[dict[str, Any]]:
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_FACTS:
        raise ValueError(f"facts must be a list of at most {MAX_FACTS} parameters")
    copied = deepcopy(value)
    for item in copied:
        if not isinstance(item, Mapping) or set(item) - ALLOWED_FACT_FIELDS or not FACT_FIELDS <= set(item):
            raise ValueError("each fact needs exactly id, value, unit, purpose, origin, basis, requirement_ids")
        requirement_ids = item["requirement_ids"]
        if not isinstance(requirement_ids, list) or any(not isinstance(entry, str) for entry in requirement_ids):
            raise ValueError(f"fact {item['id']} requirement_ids must be a list of goal ids")
        if goal_id not in requirement_ids:
            raise ValueError(f"fact {item['id']} must reference {goal_id}")
    return copied


def build_task_request(request: Mapping[str, Any], *, source_sha256: str, facts: Any = None) -> tuple[dict, dict]:
    """Return `(task_request_without_source_ref, sidecar_metadata)`.

    The returned payload is validated against the B request profile with a
    source reference bound to the A-line request bytes; the caller writes the
    YAML without that field and B ingestion pins the YAML it reads.
    """
    document: RequestDoc = validate_a_request(request)
    request = document.model_dump(by_alias=True, exclude_none=True)
    scene = request["scene"]
    objects = {o["object_id"]: o for o in scene["objects"]}
    goal = _goal(scene)
    goal_id = GOAL_IDS[goal["relation"]]
    payload = {
        "schema": "datafarm.task-request/1",
        "request_id": request["request_id"],
        "demand": request["task"],
        "goals": [{"id": goal_id, "text": _goal_text(goal, objects)}],
        "constraints": _constraints(goal, objects),
        "task_count": 1,
        "episode_count": int(request["episodes"]),
    }
    parameters = _facts(facts, goal_id)
    if parameters:
        payload["parameters"] = parameters
    reference = ArtifactRef(kind="task-request-source", sha256=source_sha256,
                            media_type="application/yaml")
    candidate = {**payload, "original_request_ref": reference.to_dict()}
    validate_task_request(candidate)
    meta = {
        "schema": META_SCHEMA,
        "source_request_sha256": source_sha256,
        "goal": goal,
        "derivation": "strict template; no threshold or relation beyond the request profile",
        "fact_ids": [item["id"] for item in parameters],
    }
    return payload, meta
