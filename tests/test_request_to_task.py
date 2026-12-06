"""Strict request -> task-request normalization: goal relations, inference and facts."""
from copy import deepcopy
import json
from pathlib import Path

import pytest
import yaml

from datafarm.request.schema import validate_request
from datafarm.task.to_task import build_task_request

ROOT = Path(__file__).resolve().parents[1]
PLATE = yaml.safe_load((ROOT / "examples/request/plate-drawer-airbot.yaml").read_text(encoding="utf-8"))
SOURCE = "a" * 64


def stack_request(goal=True):
    value = {
        "schema": "datafarm.request/1",
        "request_id": "stack-block-001",
        "robot": "airbot_single_g2",
        "task": "stack the block on the base block",
        "scene": {
            "objects": [
                {"object_id": "object.table", "category": "table", "role": "background",
                 "constraints": {"support": "floor"}},
                {"object_id": "object.block", "category": "block", "role": "task_object",
                 "constraints": {"support": "object.table"}},
                {"object_id": "object.block_base", "category": "block", "role": "background",
                 "constraints": {"support": "object.table"}},
            ],
        },
        "episodes": 2,
        "seeds": {"dev": [0, 9], "holdout": [100, 109]},
        "cameras": ["head"],
        "render": {"engine": "isaac_rtx", "views": ["head"], "materials": 1, "lights": 1},
        "dataset": {"format": "hdf5"},
    }
    if goal:
        value["scene"]["goal"] = {"relation": "on", "subject": "object.block", "object": "object.block_base"}
    return validate_request(value).model_dump(by_alias=True, exclude_none=True)


def test_stacked_goal_is_projected_without_invented_thresholds():
    payload, meta = build_task_request(stack_request(), source_sha256=SOURCE)
    assert payload["schema"] == "datafarm.task-request/1"
    assert payload["goals"][0]["id"] == "goal.object-on-object"
    assert "stacked on top of" in payload["goals"][0]["text"]
    assert payload["constraints"] == []
    assert payload["episode_count"] == 2
    assert "parameters" not in payload
    assert meta["goal"] == {"relation": "on", "subject": "object.block", "object": "object.block_base"}
    assert meta["source_request_sha256"] == SOURCE


def test_plate_goal_is_projected_with_preopened_constraint():
    payload, meta = build_task_request(PLATE, source_sha256=SOURCE)
    assert payload["goals"][0]["id"] == "goal.object-in-receptacle"
    assert "ends up inside" in payload["goals"][0]["text"]
    assert payload["constraints"][0]["id"] == "constraint.target-preopened"
    assert payload["constraints"][0]["text"].endswith("is already open at the start.")
    assert "does not require changing" not in payload["constraints"][0]["text"]
    assert meta["goal"]["relation"] == "in"


def test_missing_goal_is_inferred_only_when_roles_are_unambiguous():
    document = deepcopy(PLATE)
    document["scene"].pop("goal")
    payload, meta = build_task_request(document, source_sha256=SOURCE)
    assert payload["goals"][0]["id"] == "goal.object-in-receptacle"
    assert meta["goal"]["relation"] == "in"


def test_ambiguous_missing_goal_fails():
    document = deepcopy(PLATE)
    document["scene"].pop("goal")
    document["scene"]["objects"].append(
        {"object_id": "object.plate2", "category": "plate", "role": "task_object",
         "constraints": {"support": "object.table"}})
    with pytest.raises(ValueError, match="cannot infer"):
        build_task_request(document, source_sha256=SOURCE)


def test_goal_relation_and_roles_are_checked_by_the_request_profile():
    document = deepcopy(PLATE)
    document["scene"]["goal"] = {"relation": "in", "subject": "object.plate", "object": "object.table"}
    with pytest.raises(ValueError, match="role receptacle"):
        build_task_request(document, source_sha256=SOURCE)
    document = deepcopy(PLATE)
    document["scene"]["goal"] = {"relation": "on", "subject": "object.cabinet", "object": "object.table"}
    with pytest.raises(ValueError, match="task_object"):
        build_task_request(document, source_sha256=SOURCE)


def test_facts_are_carried_only_with_the_derived_goal():
    document = stack_request()
    fact = {"id": "block.size_m", "value": 0.047, "unit": "m", "purpose": "task_success",
            "origin": "provided", "basis": "host measurement of the accepted collision mesh",
            "requirement_ids": ["goal.object-on-object"]}
    payload, meta = build_task_request(document, source_sha256=SOURCE, facts=[fact])
    assert payload["parameters"] == [fact]
    assert meta["fact_ids"] == ["block.size_m"]
    bad = deepcopy(fact)
    bad["requirement_ids"] = ["goal.unrelated"]
    with pytest.raises(ValueError, match="must reference goal.object-on-object"):
        build_task_request(document, source_sha256=SOURCE, facts=[bad])


def test_fact_shape_is_strict():
    document = stack_request()
    with pytest.raises(ValueError, match="each fact"):
        build_task_request(document, source_sha256=SOURCE,
                           facts=[{"id": "x", "value": 1.0, "unit": "m",
                                   "requirement_ids": ["goal.object-on-object"]}])


def test_fact_requirement_ids_must_be_a_string_list():
    document = stack_request()
    fact = {"id": "block.size_m", "value": 0.047, "unit": "m", "purpose": "task_success",
            "origin": "provided", "basis": "host measurement",
            "requirement_ids": None}
    with pytest.raises(ValueError, match="requirement_ids"):
        build_task_request(document, source_sha256=SOURCE, facts=[fact])
    fact["requirement_ids"] = "goal.object-on-object"
    with pytest.raises(ValueError, match="requirement_ids"):
        build_task_request(document, source_sha256=SOURCE, facts=[fact])


def test_unknown_goal_fields_are_rejected_by_the_request_profile():
    document = deepcopy(PLATE)
    document["scene"]["goal"]["note"] = "free text"
    with pytest.raises(ValueError):
        build_task_request(document, source_sha256=SOURCE)
