"""场景视觉闸门的评审逻辑：把 request、节点清单和固定视角截图交给一个多模态模型，要求输出 `{ok, issues}`。

纯逻辑：模型调用经注入的 `StructuredLLM`（`complete_json`），由 `entry/scene_author_cli.py` 接到 fyp_api 网关
（OpenAI 兼容、支持 `image_url`）。截图来自 `tools/scene_snapshot.py`。评审只回答 check 判断不了的视觉问题；
数值稳定性仍以 check 为准。调用失败重试一次，仍失败则抛 `VisualError`，由调用方记成本轮诊断。
"""
from __future__ import annotations

import base64
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from datafarm.request.ports import StructuredLLM, StructuredLLMError

SCHEMA_NAME = "scene_visual_review"
REVIEW_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "ok": {"type": "boolean"},
        "issues": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["ok", "issues"],
}
ATTEMPTS = 2


class VisualError(RuntimeError):
    """视觉评审没能给出结论（出图缺失、模型调用两次都失败、输出不合格）；作为诊断回给 agent。"""


@dataclass(frozen=True)
class VisualResult:
    ok: bool
    issues: tuple[str, ...]
    model: str | None = None
    response_id: str | None = None


def scene_summary(graph: Mapping[str, Any]) -> list[dict[str, Any]]:
    """评审可见的节点清单：id、语义标签、世界位置（m，保留 3 位）。"""
    return [{"node_id": n["node_id"], "semantic_tag": n["semantic_tag"],
             "position_m": [round(float(v), 3) for v in n["pose"]["position_m"]]} for n in graph["nodes"]]


def _image_part(path: Path) -> dict[str, Any]:
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}}


def build_messages(*, instructions: str, request_text: str, graph: Mapping[str, Any],
                   views: Sequence[Mapping[str, Any]], image_dir: Path) -> list[dict[str, Any]]:
    """system = 评审指令；user = request、节点清单、每张图前一行视角说明。"""
    parts: list[dict[str, Any]] = [{"type": "text", "text": (
        f"<request>\n{request_text}</request>\n\n"
        f"Scene nodes (world frame, metres):\n{json.dumps(scene_summary(graph), ensure_ascii=False)}\n")}]
    for view in views:
        path = image_dir / view["file"]
        if not path.is_file():
            raise VisualError(f"snapshot {view['view_id']} is missing ({path.name})")
        parts.append({"type": "text", "text": f"View '{view['view_id']}':"})
        parts.append(_image_part(path))
    return [{"role": "system", "content": instructions}, {"role": "user", "content": parts}]


def _parse(data: Mapping[str, Any]) -> tuple[bool, tuple[str, ...]]:
    ok, issues = data.get("ok"), data.get("issues")
    if not isinstance(ok, bool) or not isinstance(issues, list) or not all(isinstance(i, str) for i in issues):
        raise VisualError("visual review output must be {ok: bool, issues: [str]}")
    issues = tuple(i.strip() for i in issues if i.strip())
    if not ok and not issues:
        raise VisualError("visual review rejected the scene without naming an issue")
    return ok, issues


def review(llm: StructuredLLM, *, instructions: str, request_text: str, graph: Mapping[str, Any],
           views: Sequence[Mapping[str, Any]], image_dir: Path) -> VisualResult:
    """一次评审；模型调用或输出不合格时重试一次。`ok=True` 时附带的 issues 只是备注，不阻止接受。"""
    messages = build_messages(instructions=instructions, request_text=request_text, graph=graph,
                              views=views, image_dir=image_dir)
    errors: list[str] = []
    for _ in range(ATTEMPTS):
        try:
            result = llm.complete_json(messages=messages, schema=REVIEW_SCHEMA, schema_name=SCHEMA_NAME)
            ok, issues = _parse(result.data)
        except (StructuredLLMError, VisualError) as exc:
            errors.append(str(exc))
            continue
        return VisualResult(ok=ok, issues=issues, model=result.model, response_id=result.response_id)
    raise VisualError("; ".join(errors))
