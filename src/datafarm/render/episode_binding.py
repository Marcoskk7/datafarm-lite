"""渲染与 B 线录制的绑定（纯 CPU）：读 `episode-ref.json`，按 Episode 的 `setup.scene_ref` 锁定场景并核对资产。

B 线录制输出的 `episode-ref.json` 顶层键是 `episode_ref`（失败时为 null，并带 `failure_ref` / `reason_code`）；
A 线旧文件是 `{"episode": ref}`。两者都接受，`episode_ref` 优先。场景只从 Episode 的 `setup.scene_ref` 来，
工作目录里的 `check.json` / RenderSpec 只能复述同一个引用；`prepared.json` 解析出的资产记录必须与
`setup.asset_refs` 一致，否则说明工作目录里的场景或资产已不是录制时的版本。
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from datafarm.ir.common import check, ref


def episode_ref(document: Any) -> dict[str, str]:
    """从 `episode-ref.json` 取 Episode 引用；引用为空或缺失时报错并带上 B 线给出的失败原因。"""
    check(isinstance(document, Mapping), "episode ref file must be a JSON object")
    key = "episode_ref" if "episode_ref" in document else "episode"
    check(key in document, "episode ref file has neither 'episode_ref' nor 'episode'")
    value = document[key]
    if value is None:
        detail = {k: document[k] for k in ("reason_code", "execution_status", "failure_ref") if k in document}
        check(False, f"episode ref file has {key}=null (recording produced no sealed Episode): {detail}")
    ref(value, key)
    check(value["kind"] == "episode-ir", f"{key}.kind must be 'episode-ir', got {value['kind']!r}")
    return dict(value)


def scene_ref(payload: Mapping[str, Any], *, claimed: Mapping[str, Any] | None = None,
              claimed_by: str = "scene graph reference") -> dict[str, str]:
    """Episode 的 `setup.scene_ref`；`claimed` 是调用方另外拿到的场景引用，必须与之相同。"""
    setup = payload.get("setup")
    check(isinstance(setup, Mapping), "episode payload has no setup")
    value = setup.get("scene_ref")
    ref(value, "episode setup.scene_ref")
    check(value["kind"] == "ir.scene-graph", "episode setup.scene_ref must reference an ir.scene-graph")
    if claimed is not None:
        check(dict(claimed) == dict(value),
              f"{claimed_by} {claimed.get('sha256')} differs from the episode's setup.scene_ref {value['sha256']}")
    return dict(value)


def check_resolved(payload: Mapping[str, Any], resolved: Mapping[str, Any]) -> None:
    """`scene_runtime.load_scene` 的结果必须就是录制时的场景：同一引用、同一节点表、同一批资产记录。"""
    setup = payload["setup"]
    check(dict(resolved["scene_ref"]) == dict(setup["scene_ref"]), "resolved scene differs from setup.scene_ref")
    nodes = [n["node_id"] for n in resolved["graph"]["nodes"]]
    check(nodes == list(setup.get("node_ids", nodes)),
          f"scene nodes {nodes} differ from the recorded setup.node_ids {setup.get('node_ids')}")
    recorded = setup.get("asset_refs")
    check(isinstance(recorded, list), "episode setup.asset_refs must be a list")
    resolved_refs = [dict(r) for r in resolved["asset_refs"]]
    recorded_refs = [dict(r) for r in recorded]
    if resolved_refs != recorded_refs:
        missing = [r["sha256"][:12] for r in recorded_refs if r not in resolved_refs]
        extra = [r["sha256"][:12] for r in resolved_refs if r not in recorded_refs]
        check(False, "prepared.json resolves asset records that differ from the episode's setup.asset_refs "
                     f"(recorded only: {missing}, prepared only: {extra}, order differs: {not missing and not extra})")

