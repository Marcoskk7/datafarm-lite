"""请求 → 场景布局的薄符合性检查。

确定性、纯 Python：不启动仿真，也不做文件 I/O（`load_role_rules` 除外）。只检查布局和 request 的对应关系：
节点映射、语义类别、资产角色、支撑面、每个节点的最少可达性目标数、机器人。物理与几何合法性交给 plan 和 check。
规则取值在 `configs/scene-roles.json`（`datafarm.scene-roles/1`），本模块只解释规则。
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from datafarm.request.schema import RequestDoc

RULES_SCHEMA = "datafarm.scene-roles/1"
DEFAULT_SUPPORT = "floor"
REQUIRED_ROLES = ("task_object", "receptacle", "background")
ROLE_RULE_KEYS = frozenset({"reach_targets_min"})


@dataclass(frozen=True)
class ConformanceReport:
    """`ok` = 没有 problems。"""

    ok: bool
    problems: list[str]


def load_role_rules(path: str | Path) -> dict[str, Any]:
    """读取并轻校验角色规则表；未知键、缺失角色和类型错误都直接报错。"""
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(document, Mapping):
        raise ValueError("scene role rules must be an object")
    if document.get("schema") != RULES_SCHEMA:
        raise ValueError(f"scene role rules schema must be {RULES_SCHEMA}")

    roles = document.get("roles")
    if not isinstance(roles, Mapping):
        raise ValueError("scene role rules needs a 'roles' object")
    missing = [role for role in REQUIRED_ROLES if role not in roles]
    if missing:
        raise ValueError(f"scene role rules missing roles {missing}")
    for role, rule in roles.items():
        if not isinstance(rule, Mapping):
            raise ValueError(f"roles.{role} must be an object")
        unknown = set(rule) - ROLE_RULE_KEYS
        if unknown:
            raise ValueError(f"roles.{role} has unknown keys {sorted(unknown)}")
        if "reach_targets_min" in rule and (not isinstance(rule["reach_targets_min"], int)
                                            or rule["reach_targets_min"] < 0):
            raise ValueError(f"roles.{role}.reach_targets_min must be a non-negative integer")

    robots = document.get("robots")
    if not isinstance(robots, Mapping):
        raise ValueError("scene role rules needs a 'robots' object")
    for name, rule in robots.items():
        if not isinstance(rule, Mapping) or not isinstance(rule.get("package_asset"), str):
            raise ValueError(f"robots.{name} must declare a package_asset string")
        if "asset_id" in rule and not isinstance(rule["asset_id"], str):
            raise ValueError(f"robots.{name}.asset_id must be a string")
    return document


def check_conformance(request: RequestDoc, layout: Mapping[str, Any], rules: Mapping[str, Any]) -> ConformanceReport:
    """检查 scene-layout 是否对应 request；问题按请求物体与布局顺序排列。

    `count>1` 的请求物体按 `<object_id>.<i>`（i 从 0 起）命名各自的布局节点；`count=1` 时
    node_id 必须等于 object_id。
    """
    problems: list[str] = []
    nodes = list(layout.get("nodes") or [])
    by_id: dict[str, list[Mapping[str, Any]]] = {}
    for node in nodes:
        by_id.setdefault(node.get("node_id"), []).append(node)
    assets = {entry.get("asset_id"): entry for entry in (layout.get("assets") or [])}
    robot = layout.get("robot") or {}
    robot_node_id = robot.get("node_id") if isinstance(robot, Mapping) else None

    expected_ids: dict[str, list[str]] = {}
    for obj in request.scene.objects:
        expected_ids[obj.object_id] = ([obj.object_id] if obj.count == 1
                                       else [f"{obj.object_id}.{index}" for index in range(obj.count)])

    for obj in request.scene.objects:
        role_rule = (rules.get("roles") or {}).get(obj.role) or {}
        for node_id in expected_ids[obj.object_id]:
            matches = by_id.get(node_id, [])
            if not matches:
                problems.append(f"missing layout node for request object '{obj.object_id}' "
                                f"(expected node_id '{node_id}')")
                continue
            if len(matches) > 1:
                problems.append(f"duplicate layout node '{node_id}': request object "
                                f"'{obj.object_id}' must map to exactly one node")
                continue
            node = matches[0]
            if node.get("semantic_tag") != obj.category:
                problems.append(f"node '{node_id}': semantic_tag '{node.get('semantic_tag')}' "
                                f"does not match request category '{obj.category}'")
            asset_id = node.get("asset_id")
            asset = assets.get(asset_id)
            if asset is None:
                problems.append(f"node '{node_id}': asset '{asset_id}' is not declared in layout assets")
            elif asset.get("role") != obj.role:
                problems.append(f"node '{node_id}': asset '{asset_id}' has role "
                                f"'{asset.get('role')}', request says '{obj.role}'")

            support = obj.constraints.support or DEFAULT_SUPPORT
            allowed = ({DEFAULT_SUPPORT} if support == DEFAULT_SUPPORT
                       else set(expected_ids.get(support, [support])))
            actual_support = node.get("on", DEFAULT_SUPPORT)
            if actual_support not in allowed:
                problems.append(f"node '{node_id}': support '{actual_support}' does not match "
                                f"request support '{support}'")

            min_targets = int(role_rule.get("reach_targets_min", 0))
            targets = [t for t in (layout.get("reach_targets") or []) if t.get("node") == node_id]
            if len(targets) < min_targets:
                problems.append(f"node '{node_id}' ({obj.role}): needs at least {min_targets} reach "
                                f"targets on this node, found {len(targets)}")

    expected = {node_id for ids in expected_ids.values() for node_id in ids}
    for node_id in by_id:
        if node_id not in expected and node_id != robot_node_id:
            problems.append(f"layout node '{node_id}' is not in the request")

    if not isinstance(robot, Mapping) or not robot.get("asset_id"):
        problems.append("layout has no robot block with asset_id")
    else:
        robot_rule = (rules.get("robots") or {}).get(request.robot)
        if robot_rule is None:
            problems.append(f"no robot rule for request robot '{request.robot}'")
        else:
            expected_asset = robot_rule.get("asset_id")
            if expected_asset is not None and robot.get("asset_id") != expected_asset:
                problems.append(f"layout robot asset_id '{robot.get('asset_id')}' does not match "
                                f"request robot '{request.robot}' (expected '{expected_asset}')")
            expected_package = robot_rule.get("package_asset")
            if robot.get("package_asset") != expected_package:
                problems.append(f"layout robot package_asset '{robot.get('package_asset')}' does not "
                                f"match request robot '{request.robot}' (expected '{expected_package}')")

    return ConformanceReport(ok=not problems, problems=problems)
