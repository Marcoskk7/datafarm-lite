"""Scene visual gate: fixed views derive from the SceneGraph; review sends images and parses {ok, issues}."""
import base64
from pathlib import Path

import numpy as np
import pytest

from datafarm.adapters.llm.fake import FakeStructuredLLM
from datafarm.render.plan import pose_matrix
from datafarm.request.ports import StructuredLLMError, StructuredResult
from datafarm.scene import views, visual

GRAPH = {"nodes": [
    {"node_id": "robot.arm", "asset_id": "robot", "semantic_tag": "robot",
     "pose": {"frame_id": "world", "position_m": [-0.4, 0.0, 0.75], "quaternion_xyzw": [0, 0, 0, 1]}},
    {"node_id": "object.table", "asset_id": "table", "semantic_tag": "table",
     "pose": {"frame_id": "world", "position_m": [0.0, 0.0, 0.0], "quaternion_xyzw": [0, 0, 0, 1]}},
    {"node_id": "object.block", "asset_id": "block", "semantic_tag": "block",
     "pose": {"frame_id": "world", "position_m": [0.1, 0.1, 0.75], "quaternion_xyzw": [0, 0, 0, 1]}},
]}
RECORDS = {
    "table": {"role": "background", "collision": {"bbox_min_m": [-0.6, -0.4, 0.0], "bbox_max_m": [0.6, 0.4, 0.75]},
              "frames": {}},
    "block": {"role": "task_object", "collision": {"bbox_min_m": [-0.025, -0.025, 0.0],
                                                   "bbox_max_m": [0.025, 0.025, 0.05]}, "frames": {}},
}


def test_fixed_views_look_at_the_task_area_from_three_sides():
    out = views.fixed_views(GRAPH, RECORDS, width=320, height=240)
    assert [v["view_id"] for v in out] == list(views.VIEW_IDS)
    target, _, base = views.focus(GRAPH, RECORDS)
    # background table is excluded: the focus spans the robot base and the block only
    assert np.allclose(target[:2], [(-0.4 + 0.125) / 2, (0.0 + 0.125) / 2])
    for view in out:
        assert view["kind"] == "virtual" and view["intrinsics"]["width"] == 320
        world = pose_matrix(view["pose"])
        eye, forward = world[:3, 3], world[:3, 2]
        to_target = (target - eye) / np.linalg.norm(target - eye)
        assert np.dot(forward, to_target) > 0.999  # optical z points at the focus
    overhead, front, behind = (pose_matrix(v["pose"]) for v in out)
    assert overhead[2, 3] > front[2, 3] > target[2] and overhead[2, 2] < -0.7  # steep look down from above
    # the robot sits at -x of the block: overhead and front look from the far (+x) side, behind_robot from -x
    assert overhead[0, 3] > target[0] and front[0, 3] > target[0]
    assert behind[0, 3] < base[0]


def _views(tmp_path):
    for name in ("top", "side"):
        (tmp_path / f"{name}.png").write_bytes(b"\\x89PNG fake " + name.encode())
    return [{"view_id": "top", "file": "top.png"}, {"view_id": "side", "file": "side.png"}]


def test_review_sends_each_image_as_a_data_url_and_parses_the_verdict(tmp_path):
    llm = FakeStructuredLLM([{"ok": False, "issues": ["object.block floats above object.table", " "]}])
    result = visual.review(llm, instructions="REVIEW", request_text="task: stack\\n", graph=GRAPH,
                           views=_views(tmp_path), image_dir=tmp_path)
    assert not result.ok and result.issues == ("object.block floats above object.table",)
    messages = llm.calls[0]["messages"]
    assert messages[0] == {"role": "system", "content": "REVIEW"}
    parts = messages[1]["content"]
    images = [p for p in parts if p["type"] == "image_url"]
    assert len(images) == 2
    assert images[0]["image_url"]["url"] == ("data:image/png;base64,"
                                             + base64.b64encode((tmp_path / "top.png").read_bytes()).decode())
    assert "object.block" in parts[0]["text"] and "task: stack" in parts[0]["text"]
    assert llm.calls[0]["schema"] == visual.REVIEW_SCHEMA


class FlakyLLM:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.count = 0

    def complete_json(self, *, messages, schema, schema_name):
        outcome = self.outcomes[self.count]
        self.count += 1
        if isinstance(outcome, Exception):
            raise outcome
        return StructuredResult(data=outcome, model="m", response_id="r", input_tokens=None, output_tokens=None)


def test_review_retries_once_then_fails(tmp_path):
    llm = FlakyLLM([StructuredLLMError("http_502", status="error"), {"ok": True, "issues": []}])
    assert visual.review(llm, instructions="", request_text="", graph=GRAPH, views=_views(tmp_path),
                         image_dir=tmp_path).ok
    assert llm.count == 2

    bad = FlakyLLM([{"ok": "yes"}, {"ok": False, "issues": []}])
    with pytest.raises(visual.VisualError, match="must be|without naming"):
        visual.review(bad, instructions="", request_text="", graph=GRAPH, views=_views(tmp_path), image_dir=tmp_path)
    assert bad.count == 2


def test_missing_snapshot_is_a_visual_error(tmp_path):
    with pytest.raises(visual.VisualError, match="snapshot top is missing"):
        visual.review(FlakyLLM([]), instructions="", request_text="", graph=GRAPH,
                      views=[{"view_id": "top", "file": "top.png"}], image_dir=Path(tmp_path))


def test_visual_config_requires_an_llm_and_rejects_unknown_keys():
    from datafarm.entry.scene_author_cli import visual_config
    llm = {"model": "gpt-6.1-sol", "base_url": "http://127.0.0.1:8899/v1"}
    assert visual_config({"llm": llm})["width"] == 640
    with pytest.raises(ValueError, match="mandatory"):
        visual_config(None)
    with pytest.raises(ValueError, match="unknown keys"):
        visual_config({"llm": llm, "views": 4})
    with pytest.raises(ValueError, match="positive integer"):
        visual_config({"llm": llm, "width": 0})
