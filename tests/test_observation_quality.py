"""Q1–Q8 and adversarial CPU fixtures; not dynamic GPU/physical qualification."""
from copy import deepcopy
from io import BytesIO
import json
import subprocess
import sys

import numpy as np
from PIL import Image
import pytest

from b_contract_fixtures import SETUP, state
from datafarm.kernel.artifacts import ArtifactDocument, ArtifactRef, IRKind
from datafarm.kernel.io import sha256_json
from datafarm.kernel.store import ArtifactStore
from datafarm.task.observation_quality import evaluate_observation_quality


def fixture(tmp_path, *, values=None, masks=None, events=None, cameras=1, stride=1):
    store = ArtifactStore(tmp_path / "store")
    values = [0, .1, .2, .3, .4] if values is None else values
    setup = deepcopy(SETUP)
    setup["scene_ref"] = store.put_json("ir.scene-graph", {"node_ids": setup["node_ids"]}).to_dict()
    setup["task_ref"] = store.put_json("task-ir-source", {"task_id": "task.a"}).to_dict()
    states = []
    for i, v in enumerate(values):
        s = state(i)
        s["robot"]["q"] = [v]
        velocity = (v - values[i - 1]) / .1 if i else 0
        s["robot"]["dq"] = [velocity]
        s["entities"]["robot"]["joints"] = [
            {"name": "joint", "type": "revolute", "unit": "rad", "q": v, "dq": velocity}]
        s["entities"]["object.a"]["position_m"][0] = v
        states.append(s)
    actions = [{"control_step": i, "application": "actuator_readback",
                "requested_joint_targets": {"joint": v}, "applied_joint_targets": {"joint": v}}
               for i, v in enumerate(values[1:])]
    episode = {"profile": "measured-scene-episode/1", "setup": setup, "state_trace": states,
               "actions": actions, "events": events or [], "contacts": [s["contacts"] for s in states],
               "frame_map": [], "replay": {}, "termination": {"trace_complete": True, "status": "failed"},
               "judgement": "unverified"}
    er = store.put_document(ArtifactDocument(kind=IRKind.EPISODE, artifact_id="episode.a",
            created_at="2026-12-10T00:00:00Z", producer="synthetic-fixture", predecessors=(), evidence=(),
            payload=episode)).to_dict()
    source = {"ref": store.put_json("threshold-source", {"scope": "task.a", "qualification": "fixture"}).to_dict(),
              "basis": "explicit synthetic fixture noise floors; not hardware facts", "scope": "task.a"}
    def t(v):
        return {"value": v, "source": deepcopy(source)}
    spec = {"schema": "datafarm.task-quality-spec/1", "task_id": "task.a", "task_ref": setup["task_ref"],
            "critical_roles": [{"role": "interaction", "entity_id": "object.a",
                                "views": [f"view.{i}" for i in range(cameras)]}],
            "cameras": [{"camera_id": f"camera.{i}", "view_id": f"view.{i}", "variant_id": "raw",
                         "sample_stride_steps": stride} for i in range(cameras)],
            "visibility": {"min_pixels": t(2), "min_visible_samples": t(2), "max_invisible_steps": t(0)},
            "event_windows": [], "motion": {"joints": [{"name": "joint", "entity_id": "robot", "unit": "rad",
                "range": [-1, 1], "min_delta_normalized": .01, "min_velocity_normalized": .01, "source": source}],
                "position_delta_m": t(.01), "rotation_delta_rad": t(.01), "progress_events": ["grasp"],
                "require_task_progress": True, "max_static_steps": t(1), "min_useful_actions": t(1)},
            "segment_policy": {"allow_partial": True, "min_actions": t(1),
                               "context_before_steps": t(0), "context_after_steps": t(0)}}
    capture = {"schema": "datafarm.observation-capture/1", "task_id": "task.a", "episode_ref": er,
               "scene_ref": setup["scene_ref"], "cameras": []}
    steps = list(range(0, len(states), stride))
    if steps[-1] != len(states) - 1:
        steps.append(len(states) - 1)
    for ci, declared in enumerate(spec["cameras"]):
        camera = {k: declared[k] for k in ("camera_id", "view_id", "variant_id")}
        camera["intrinsics_ref"] = store.put_json("camera.intrinsics", {
            "height": 4, "width": 4, "fx": 3, "fy": 3, "cx": 2, "cy": 2}).to_dict()
        frames, extrinsics = [], []
        for index, step in enumerate(steps):
            buf = BytesIO()
            Image.new("RGB", (4, 4), (120, 60, 20)).save(buf, format="PNG")
            f = {"frame_index": index, "control_step": step, "time_s": states[step]["time_s"],
                 "state_sha256": sha256_json(states[step]),
                 "rgb_ref": store.put_bytes("capture.rgb", buf.getvalue(), media_type="image/png").to_dict()}
            labels = np.zeros((4, 4), dtype=np.int32)
            visible = masks[ci][step] if masks is not None else True
            if visible:
                labels[0, :2] = 1
                labels[1, :2] = 2
            # Two geoms may share the target. None/background are explicit.
            mapping = {"schema": "datafarm.segmentation-mapping/1", "episode_ref": er,
                       "scene_ref": setup["scene_ref"], **{k: camera[k] for k in ("camera_id", "view_id", "variant_id")},
                       **{k: f[k] for k in ("frame_index", "control_step", "time_s", "state_sha256")},
                       "method": "native_object_id", "reliable": True,
                       "labels": [{"object_id": 1, "entity_id": "object.a"},
                                  {"object_id": 2, "entity_id": "object.a"},
                                  {"object_id": 9, "entity_id": None}], "background_ids": [0, 9]}
            buf = BytesIO(); np.save(buf, labels, allow_pickle=False)
            f["segmentation"] = {"ref": store.put_bytes("capture.ids", buf.getvalue(),
                                     media_type="application/x-npy").to_dict(),
                                 "mapping_ref": store.put_json("capture.mapping", mapping).to_dict()}
            frames.append(f)
            extrinsics.append({"frame_index": index, "control_step": step, "time_s": f["time_s"],
                "T_world_camera": {"position_m": [0, 0, 1], "quaternion_xyzw": [0, 0, 0, 1]}})
        terminal = deepcopy(frames[-1])
        terminal.update(frame_index=len(frames), event_kind="terminal", episode_ref=er,
                        scene_ref=setup["scene_ref"], intrinsics_ref=camera["intrinsics_ref"],
                        T_world_camera=deepcopy(extrinsics[-1]["T_world_camera"]))
        terminal_mapping = store.load(ArtifactRef.from_dict(terminal["segmentation"]["mapping_ref"]))
        terminal_mapping["frame_index"] = len(frames)
        terminal["segmentation"]["mapping_ref"] = store.put_json("capture.mapping", terminal_mapping).to_dict()
        if steps[-1] % stride:
            frames.pop(); extrinsics.pop()
            terminal["frame_index"] = len(frames)
            terminal_mapping["frame_index"] = len(frames)
            terminal["segmentation"]["mapping_ref"] = store.put_json("capture.mapping", terminal_mapping).to_dict()
        camera["terminal_frame"] = terminal
        camera.update(frames=frames, extrinsics_ref=store.put_json("camera.extrinsics", {"frames": extrinsics}).to_dict())
        capture["cameras"].append(camera)
    return store, er, spec, capture


def evaluate(case):
    store, er, spec, capture = case
    sr = store.put_json("task-quality-spec", spec).to_dict()
    cr = store.put_json("observation-capture", capture).to_dict()
    return evaluate_observation_quality(store, er, sr, cr)


def test_q1_visible_positive_failed_terminal_preserves_useful_attempt(tmp_path):
    case = fixture(tmp_path)
    before = case[0].load_bytes(ArtifactRef.from_dict(case[1]))
    r = evaluate(case)
    assert r["status"] == "pass", r
    assert r["state_action_eligibility"]["status"] == r["rgb_eligibility"]["status"] == "pass"
    role = r["per_camera_eligibility"][0]["roles"][0]
    assert role["first_visible_step"] == 0 and role["last_visible_step"] == 4
    assert role["pixels"][0]["pixel_count"] == 4
    assert r["termination"]["status"] == "failed"
    assert case[0].load_bytes(ArtifactRef.from_dict(case[1])) == before
    assert r["spec_sha256"] and r["source_code_hashes"] and r["threshold_sources"]
    assert r["receipt_sha256"] == sha256_json({k: v for k, v in r.items() if k != "receipt_sha256"})


def test_q2_all_occluded_state_action_survives(tmp_path):
    r = evaluate(fixture(tmp_path, masks=[[False] * 5]))
    assert r["state_action_eligibility"]["status"] == "pass"
    assert r["rgb_eligibility"]["status"] == "fail"
    assert "ENTITY_INVISIBLE_ALL_SAMPLES" in r["reason_codes"]
    assert r["per_camera_eligibility"][0]["roles"][0]["invisible_intervals"] == [{"start_step": 0, "end_step": 4}]


def test_q3_one_of_two_views_visible(tmp_path):
    r = evaluate(fixture(tmp_path, cameras=2, masks=[[False] * 5, [True] * 5]))
    assert r["rgb_eligibility"]["status"] == "pass", r
    assert [c["status"] for c in r["per_camera_eligibility"]] == ["fail", "pass"]


def test_q4_short_grasp_occlusion_with_pre_post_evidence(tmp_path):
    case = fixture(tmp_path, masks=[[True, True, False, True, True]], events=[{"kind": "grasp", "control_step": 2}])
    spec = case[2]
    t = spec["visibility"]["min_pixels"]
    spec["event_windows"] = [{"id": "grasp-context", "event_kind": "grasp", "required": True,
        "before_steps": 1, "after_steps": 1, "roles": ["interaction"], "views": ["view.0"],
        "min_visible_samples": {**t, "value": 2}, "allow_occlusion_steps": {**t, "value": 1}}]
    r = evaluate(case)
    assert r["rgb_eligibility"]["status"] == "pass", r
    assert r["per_camera_eligibility"][0]["roles"][0]["event_windows"][0]["occlusion_tolerated"]


@pytest.mark.parametrize("values", [[0], [0, 0, 0, 0, 0]])
def test_q5_empty_static_excluded(tmp_path, values):
    r = evaluate(fixture(tmp_path, values=values))
    assert r["state_action_eligibility"]["status"] == r["rgb_eligibility"]["status"] == "fail"
    assert "EMPTY_ACTION_EPISODE" in r["reason_codes"] or "NO_USEFUL_MOTION" in r["reason_codes"]


def test_q6_partial_contiguous_segments_preserve_source_steps(tmp_path):
    r = evaluate(fixture(tmp_path, values=[0, .1, .2, .2, .2, .2, .3, .4]))
    assert r["status"] == "fail"
    assert [(s["start_step"], s["end_step"], s["status"]) for s in r["segment_eligibility"]] == [
        (0, 2, "pass"), (2, 5, "fail"), (5, 7, "pass")]
    assert all(s["action_interval"] == "half_open" for s in r["segment_eligibility"])


def test_q7_missing_segmentation_abstains_not_projective_pass(tmp_path):
    case = fixture(tmp_path)
    for f in case[3]["cameras"][0]["frames"]:
        f.pop("segmentation")
    r = evaluate(case)
    assert r["state_action_eligibility"]["status"] == "pass"
    assert r["rgb_eligibility"]["status"] == "abstain", r
    assert r["eligible"] is False


def test_q8_time_mismatch_fails_only_rgb(tmp_path):
    case = fixture(tmp_path)
    case[3]["cameras"][0]["frames"][2]["time_s"] += .1
    r = evaluate(case)
    assert r["state_action_eligibility"]["status"] == "pass"
    assert r["rgb_eligibility"]["status"] == "fail"
    assert "TIME_MAPPING_MISMATCH" in r["reason_codes"]


def revise_mapping(case, camera_index, frame_index, change):
    store, _, _, capture = case
    seg = capture["cameras"][camera_index]["frames"][frame_index]["segmentation"]
    from datafarm.kernel.artifacts import ArtifactRef
    mapping = store.load(ArtifactRef.from_dict(seg["mapping_ref"]))
    change(mapping)
    seg["mapping_ref"] = store.put_json("capture.mapping", mapping).to_dict()


def test_unknown_observed_id_abstains(tmp_path):
    case = fixture(tmp_path)
    for i in range(5):
        revise_mapping(case, 0, i, lambda m: m.update(labels=[e for e in m["labels"] if e["object_id"] != 2]))
    r = evaluate(case)
    assert r["rgb_eligibility"]["status"] == "abstain", r
    assert "SEGMENTATION_UNKNOWN_ID" in r["camera_statistics"][0]["frames"][0]["role_visibility"]["interaction"]["reason_codes"]


def test_mapping_wrong_source_state_fails(tmp_path):
    case = fixture(tmp_path)
    revise_mapping(case, 0, 2, lambda m: m.update(state_sha256="f" * 64))
    r = evaluate(case)
    assert r["rgb_eligibility"]["status"] == "fail", r
    assert "SEGMENTATION_BINDING_MISMATCH" in r["reason_codes"]


def test_unreliable_native_ids_abstain(tmp_path):
    case = fixture(tmp_path)
    for i in range(5):
        revise_mapping(case, 0, i, lambda m: m.update(reliable=False))
    assert evaluate(case)["rgb_eligibility"]["status"] == "abstain"


def test_critical_entity_not_in_mapping_abstains_even_zero_pixels(tmp_path):
    case = fixture(tmp_path, masks=[[False] * 5])
    for i in range(5):
        revise_mapping(case, 0, i, lambda m: m.update(labels=[]))
    assert evaluate(case)["rgb_eligibility"]["status"] == "abstain"


def test_absent_camera_and_duplicate_camera_fail_closed(tmp_path):
    case = fixture(tmp_path)
    case[3]["cameras"] = []
    assert evaluate(case)["rgb_eligibility"]["status"] == "fail"
    case = fixture(tmp_path / "duplicate")
    case[3]["cameras"].append(deepcopy(case[3]["cameras"][0]))
    assert "CAMERA_MAPPING_INVALID" in evaluate(case)["reason_codes"]


def test_task_threshold_source_missing_or_wrong_scope_fails(tmp_path):
    case = fixture(tmp_path)
    case[2]["visibility"]["min_pixels"]["source"]["scope"] = "other.task"
    assert "THRESHOLD_SCOPE_MISMATCH" in evaluate(case)["reason_codes"]
    case[2]["visibility"]["min_pixels"]["source"].pop("basis")
    assert "THRESHOLD_SOURCE_MISSING" in evaluate(case)["reason_codes"]


def test_required_event_missing_keeps_earlier_useful_segments(tmp_path):
    case = fixture(tmp_path)
    t = case[2]["visibility"]["min_pixels"]
    case[2]["event_windows"] = [{"id": "release", "event_kind": "release", "required": True,
        "before_steps": 1, "after_steps": 1, "roles": ["interaction"], "views": ["view.0"],
        "min_visible_samples": {**t, "value": 2}, "allow_occlusion_steps": {**t, "value": 1}}]
    r = evaluate(case)
    assert r["status"] == "fail" and "REQUIRED_EVENT_MISSING" in r["reason_codes"]
    assert any(s["status"] == "pass" for s in r["segment_eligibility"])


def test_event_must_use_declared_view_not_other_good_camera(tmp_path):
    case = fixture(tmp_path, cameras=2, masks=[[False] * 5, [True] * 5],
                   events=[{"kind": "grasp", "control_step": 2}])
    t = case[2]["visibility"]["min_pixels"]
    case[2]["event_windows"] = [{"id": "grasp", "event_kind": "grasp", "required": True,
        "before_steps": 1, "after_steps": 1, "roles": ["interaction"], "views": ["view.0"],
        "min_visible_samples": {**t, "value": 2}, "allow_occlusion_steps": {**t, "value": 1}}]
    r = evaluate(case)
    assert r["rgb_eligibility"]["status"] == "fail", r
    assert "EVENT_VISUAL_COVERAGE_MISSING" in r["reason_codes"]


def test_ratio_requires_reliable_declared_unobstructed_area(tmp_path):
    case = fixture(tmp_path)
    t = case[2]["visibility"]["min_pixels"]
    case[2]["visibility"]["min_visible_ratio"] = {**t, "value": .5}
    assert evaluate(case)["rgb_eligibility"]["status"] == "abstain"
    for f in case[3]["cameras"][0]["frames"]:
        c = case[3]["cameras"][0]
        area = {"schema": "datafarm.unobstructed-area/1", "episode_ref": case[1],
                "scene_ref": case[3]["scene_ref"], **{k: c[k] for k in ("camera_id", "view_id", "variant_id")},
                **{k: f[k] for k in ("frame_index", "control_step", "time_s", "state_sha256")},
                "reliable": True, "method": "native_unobstructed_render", "areas": {"object.a": 8}}
        f["segmentation"]["unobstructed_area_ref"] = case[0].put_json("capture.area", area).to_dict()
    assert evaluate(case)["rgb_eligibility"]["status"] == "pass"


def test_mixed_joint_units_are_per_joint_range_normalized(tmp_path):
    case = fixture(tmp_path)
    from datafarm.kernel.artifacts import ArtifactRef
    doc = case[0].load(ArtifactRef.from_dict(case[1]))
    for s in doc["payload"]["state_trace"]:
        value = s["robot"]["q"][0] / 100
        velocity = s["robot"]["dq"][0] / 100
        s["robot"]["joint_names"].append("slide")
        s["robot"]["q"].append(value)
        s["robot"]["dq"].append(velocity)
        s["entities"]["robot"]["joints"].append(
            {"name": "slide", "type": "prismatic", "unit": "m", "q": value, "dq": velocity})
    for a in doc["payload"]["actions"]:
        for k in ("requested_joint_targets", "applied_joint_targets"):
            a[k]["slide"] = a[k]["joint"] / 100
    new_er = case[0].put_document(ArtifactDocument.from_dict(doc)).to_dict()
    case = (case[0], new_er, case[2], case[3])
    case[3]["episode_ref"] = new_er
    for i, f in enumerate(case[3]["cameras"][0]["frames"]):
        f["state_sha256"] = sha256_json(doc["payload"]["state_trace"][i])
        revise_mapping(case, 0, i, lambda m, f=f: m.update(episode_ref=new_er, state_sha256=f["state_sha256"]))
    terminal = case[3]["cameras"][0]["terminal_frame"]
    terminal.update(episode_ref=new_er, state_sha256=sha256_json(doc["payload"]["state_trace"][-1]))
    mapping = case[0].load(ArtifactRef.from_dict(terminal["segmentation"]["mapping_ref"]))
    mapping.update(episode_ref=new_er, state_sha256=terminal["state_sha256"])
    terminal["segmentation"]["mapping_ref"] = case[0].put_json("capture.mapping", mapping).to_dict()
    case[2]["motion"]["joints"].append({**case[2]["motion"]["joints"][0],
                                      "name": "slide", "unit": "m", "range": [-.01, .01]})
    r = evaluate(case)
    assert r["status"] == "pass", r
    joints = r["motion_statistics"]["intervals"][0]["joints"]
    assert joints["joint"]["delta_normalized"] == pytest.approx(joints["slide"]["delta_normalized"])


def test_requested_motion_does_not_rescue_static_actual_trace(tmp_path):
    case = fixture(tmp_path, values=[0, 0, 0, 0, 0])
    from datafarm.kernel.artifacts import ArtifactRef
    doc = case[0].load(ArtifactRef.from_dict(case[1]))
    for a in doc["payload"]["actions"]:
        a["requested_joint_targets"]["joint"] = 1
    er = case[0].put_document(ArtifactDocument.from_dict(doc)).to_dict()
    case = (case[0], er, case[2], case[3])
    case[3]["episode_ref"] = er
    for i in range(5):
        revise_mapping(case, 0, i, lambda m: m.update(episode_ref=er))
    r = evaluate(case)
    assert r["state_action_eligibility"]["status"] == "fail"
    assert r["motion_statistics"]["intervals"][0]["joints"]["joint"]["requested_applied_error_normalized"] == .5


def test_state_action_not_rejected_for_missing_rgb_segment_endpoint(tmp_path):
    case = fixture(tmp_path, values=[0, .1, .2, .2, .2, .2, .3, .4], stride=3)
    r = evaluate(case)
    assert r["segment_eligibility"][0]["state_action_eligibility"]["status"] == "pass", r
    assert r["segment_eligibility"][0]["rgb_eligibility"]["status"] == "fail"


def test_state_only_spec_returns_rgb_not_applicable(tmp_path):
    case = fixture(tmp_path, cameras=0)
    r = evaluate(case)
    assert r["state_action_eligibility"]["status"] == "pass"
    assert r["rgb_eligibility"]["status"] == "not_applicable"


def test_cli_separate_process_fresh_receipt_and_immutable_store(tmp_path):
    case = fixture(tmp_path)
    store, er, spec, capture = case
    sr, cr = store.put_json("task-quality-spec", spec).to_dict(), store.put_json("observation-capture", capture).to_dict()
    paths = []
    for name, ref in (("episode-ref", er), ("quality-spec-ref", sr), ("capture-ref", cr)):
        p = tmp_path / (name + ".json"); p.write_text(json.dumps(ref), encoding="utf-8"); paths.append(p)
    before = {str(p): p.read_bytes() for p in store.root.rglob("*") if p.is_file()}
    output = tmp_path / "fresh.json"
    cmd = [sys.executable, "-m", "datafarm.entry.observation_quality_cli", "--store", str(store.root),
           "--episode-ref", str(paths[0]), "--quality-spec-ref", str(paths[1]), "--capture-ref", str(paths[2]),
           "--output", str(output)]
    run = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stdout + run.stderr
    receipt = json.loads(output.read_text())
    assert receipt["status"] == "pass" and "datafarm.entry.observation_quality_cli" in receipt["source_code_hashes"]
    content = output.read_bytes()
    assert subprocess.run(cmd, capture_output=True, check=False).returncode == 1
    assert output.read_bytes() == content
    assert {str(p): p.read_bytes() for p in store.root.rglob("*") if p.is_file()} == before


def test_tampered_blob_never_passes(tmp_path):
    case = fixture(tmp_path)
    ref = case[3]["cameras"][0]["frames"][0]["rgb_ref"]
    p = case[0].root / "sha256" / ref["sha256"][:2] / (ref["sha256"] + ".blob")
    p.write_bytes(b"tampered fixture")
    assert evaluate(case)["rgb_eligibility"]["status"] == "fail"



def test_static_actions_without_applied_commands_are_not_useful(tmp_path):
    case = fixture(tmp_path, values=[0, 0, 0, 0, 0])
    doc = case[0].load(ArtifactRef.from_dict(case[1]))
    doc["payload"]["actions"][0]["applied_joint_targets"] = {}
    er = case[0].put_document(ArtifactDocument.from_dict(doc)).to_dict()
    r = evaluate((case[0], er, case[2], case[3]))
    assert r["status"] == "fail" and "ACTION_MAPPING_INVALID" in r["reason_codes"]


def test_short_grasp_without_pre_post_evidence_is_rejected(tmp_path):
    case = fixture(tmp_path, masks=[[True, False, False, False, True]],
                   events=[{"kind": "grasp", "control_step": 2}])
    t = case[2]["visibility"]["min_pixels"]
    case[2]["event_windows"] = [{"id": "grasp", "event_kind": "grasp", "required": True,
        "before_steps": 1, "after_steps": 1, "roles": ["interaction"], "views": ["view.0"],
        "min_visible_samples": {**t, "value": 2}, "allow_occlusion_steps": {**t, "value": 1}}]
    assert evaluate(case)["rgb_eligibility"]["status"] == "fail"


def test_sparse_camera_keeps_terminal_and_counts_step_span(tmp_path):
    case = fixture(tmp_path, values=[i / 10 for i in range(8)], stride=3,
                   masks=[[True, True, True, False, False, False, False, True]])
    r = evaluate(case)
    assert r["rgb_eligibility"]["status"] == "fail"
    assert r["per_camera_eligibility"][0]["roles"][0]["invisible_intervals"] == [{"start_step": 3, "end_step": 6}]
    assert [f["control_step"] for f in r["camera_statistics"][0]["frames"]] == [0, 3, 6, 7]


def test_no_progress_joint_wandering_is_not_a_task_attempt(tmp_path):
    case = fixture(tmp_path)
    doc = case[0].load(ArtifactRef.from_dict(case[1]))
    for s in doc["payload"]["state_trace"]:
        s["entities"]["object.a"]["position_m"] = [0, 0, 0]
    er = case[0].put_document(ArtifactDocument.from_dict(doc)).to_dict()
    case = (case[0], er, case[2], case[3])
    case[3]["episode_ref"] = er
    for i, f in enumerate(case[3]["cameras"][0]["frames"]):
        f["state_sha256"] = sha256_json(doc["payload"]["state_trace"][i])
        revise_mapping(case, 0, i, lambda m, f=f: m.update(episode_ref=er, state_sha256=f["state_sha256"]))
    terminal = case[3]["cameras"][0]["terminal_frame"]
    terminal.update(episode_ref=er, state_sha256=sha256_json(doc["payload"]["state_trace"][-1]))
    mapping = case[0].load(ArtifactRef.from_dict(terminal["segmentation"]["mapping_ref"]))
    mapping.update(episode_ref=er, state_sha256=terminal["state_sha256"])
    terminal["segmentation"]["mapping_ref"] = case[0].put_json("capture.mapping", mapping).to_dict()
    r = evaluate(case)
    assert "NO_TASK_PROGRESS" in r["state_action_eligibility"]["reason_codes"]
    case[2]["motion"]["require_task_progress"] = False
    assert evaluate(case)["status"] == "pass"


def test_segmentation_mapping_cannot_assign_foreground_to_background(tmp_path):
    case = fixture(tmp_path)
    for i in range(5):
        revise_mapping(case, 0, i, lambda m: m["background_ids"].append(1))
    assert evaluate(case)["rgb_eligibility"]["status"] == "abstain"


def test_independent_source_state_hash_is_not_repaired(tmp_path):
    case = fixture(tmp_path)
    case[3]["cameras"][0]["frames"][2]["state_sha256"] = "f" * 64
    assert "TIME_MAPPING_MISMATCH" in evaluate(case)["reason_codes"]


def test_capture_binding_mismatch_preserves_state_action_decision(tmp_path):
    case = fixture(tmp_path)
    case[3]["task_id"] = "other"
    r = evaluate(case)
    assert r["state_action_eligibility"]["status"] == "pass"
    assert "CAPTURE_BINDING_MISMATCH" in r["reason_codes"]


def test_actual_gripper_progress_is_range_normalized(tmp_path):
    case = fixture(tmp_path, values=[0, 0, 0, 0, 0], events=[{"kind": "grasp", "control_step": 1},
                 {"kind": "grasp", "control_step": 2}, {"kind": "grasp", "control_step": 3},
                 {"kind": "grasp", "control_step": 4}])
    doc = case[0].load(ArtifactRef.from_dict(case[1]))
    for i, s in enumerate(doc["payload"]["state_trace"]):
        s["robot"]["gripper"] = {"width_m": .08 - i * .01, "width_range_m": [0, .08],
            "state_source": "measured-joint-fingers", "verification": "explicit_profile", "within_defined_range": True}
    er = case[0].put_document(ArtifactDocument.from_dict(doc)).to_dict()
    case = (case[0], er, case[2], case[3]); case[3]["episode_ref"] = er
    for i, f in enumerate(case[3]["cameras"][0]["frames"]):
        f["state_sha256"] = sha256_json(doc["payload"]["state_trace"][i])
        revise_mapping(case, 0, i, lambda m, f=f: m.update(episode_ref=er, state_sha256=f["state_sha256"]))
    terminal = case[3]["cameras"][0]["terminal_frame"]
    terminal.update(episode_ref=er, state_sha256=sha256_json(doc["payload"]["state_trace"][-1]))
    mapping = case[0].load(ArtifactRef.from_dict(terminal["segmentation"]["mapping_ref"]))
    mapping.update(episode_ref=er, state_sha256=terminal["state_sha256"])
    terminal["segmentation"]["mapping_ref"] = case[0].put_json("capture.mapping", mapping).to_dict()
    case[2]["motion"]["gripper"] = {"range_m": [0, .08], "min_delta_normalized": .01,
                                     "source": case[2]["motion"]["joints"][0]["source"]}
    r = evaluate(case)
    assert r["status"] == "pass", r
    assert r["motion_statistics"]["intervals"][0]["gripper_delta_normalized"] == pytest.approx(.125)


def test_label_json_and_integer_png_decode(tmp_path):
    case = fixture(tmp_path)
    for i, f in enumerate(case[3]["cameras"][0]["frames"]):
        labels = np.zeros((4, 4), dtype=np.uint16); labels[0, :] = 1
        if i % 2:
            buf = BytesIO(); Image.fromarray(labels).save(buf, format="PNG")
            ref = case[0].put_bytes("ids", buf.getvalue(), media_type="image/png").to_dict()
        else:
            ref = case[0].put_json("ids", {"schema": "datafarm.instance-labels/1", "width": 4,
                                          "height": 4, "labels": labels.tolist()}).to_dict()
        f["segmentation"]["ref"] = ref
    assert evaluate(case)["status"] == "pass"


def test_color_segmentation_cannot_be_native_object_ids(tmp_path):
    case = fixture(tmp_path)
    for f in case[3]["cameras"][0]["frames"]:
        f["segmentation"]["ref"] = f["rgb_ref"]
    assert evaluate(case)["rgb_eligibility"]["status"] == "abstain"


def test_rgb_missing_is_fail_not_segmentation_abstain(tmp_path):
    case = fixture(tmp_path)
    case[3]["cameras"][0]["frames"][0].pop("rgb_ref")
    assert evaluate(case)["rgb_eligibility"]["status"] == "fail"


def test_endpoint_requirement_preserves_other_valid_camera_segment(tmp_path):
    case = fixture(tmp_path, cameras=2)
    case[3]["cameras"][0]["frames"][2]["time_s"] += .1
    r = evaluate(case)
    assert r["rgb_eligibility"]["status"] == "pass"
    assert any(s["rgb_eligibility"]["status"] == "pass" for s in r["segment_eligibility"])


def test_task_role_cannot_guess_missing_entity(tmp_path):
    case = fixture(tmp_path)
    case[2]["critical_roles"][0]["entity_id"] = "guess.object"
    assert "ROLE_MAPPING_INVALID" in evaluate(case)["reason_codes"]


def test_segment_context_is_not_clamped_or_stitched(tmp_path):
    case = fixture(tmp_path, values=[0, .1, .2, .2, .2, .2, .3, .4])
    case[2]["segment_policy"]["context_before_steps"]["value"] = 1
    r = evaluate(case)
    assert r["segment_eligibility"][0]["status"] == "fail"
    assert "SEGMENT_CONTEXT_INCOMPLETE" in r["segment_eligibility"][0]["reason_codes"]
    assert r["segment_eligibility"][0]["context_start_step"] == -1
    assert r["segment_eligibility"][-1]["start_step"] == 5


def test_bad_spec_hash_receives_fail_closed_receipt(tmp_path):
    case = fixture(tmp_path)
    r = evaluate_observation_quality(case[0], case[1], {"kind": "task-quality-spec", "sha256": "f" * 64,
                                    "media_type": "application/json"}, case[0].put_json("capture", case[3]))
    assert r["status"] == "fail" and not r["eligible"]


def test_receipt_inputs_are_immutable_and_repeated_evaluation_fresh(tmp_path):
    case = fixture(tmp_path)
    before = deepcopy(case[2:])
    first, second = evaluate(case), evaluate(case)
    assert case[2:] == before
    assert first["created_at"] != second["created_at"]
    assert first["spec_sha256"] == second["spec_sha256"]
    assert first["receipt_sha256"] != second["receipt_sha256"]


def test_missing_capture_artifact_cannot_destroy_measured_state_action(tmp_path):
    case = fixture(tmp_path)
    sr = case[0].put_json("task-quality-spec", case[2])
    r = evaluate_observation_quality(case[0], case[1], sr, {"kind": "observation-capture",
        "sha256": "f" * 64, "media_type": "application/json"})
    assert r["state_action_eligibility"]["status"] == "pass"
    assert r["rgb_eligibility"]["status"] == "fail"


def selection(case, camera_ids, *, start_step=0, end_step=None, segment=False, require_endpoints=True):
    from datafarm.task.observation_quality import evaluate_camera_selection
    receipt = evaluate(case)
    episode = case[0].document(ArtifactRef.from_dict(case[1])).payload
    before = deepcopy((receipt, episode))
    result = evaluate_camera_selection(receipt, episode, camera_ids, start_step=start_step,
        end_step=len(episode["actions"]) if end_step is None else end_step,
        require_endpoints=require_endpoints, segment=segment)
    assert (receipt, episode) == before
    return result


@pytest.mark.parametrize("segment", [False, True])
def test_selection_complementary_views_pooled_pass_full_and_segment(tmp_path, segment):
    case = fixture(tmp_path, cameras=2, masks=[[True, False, True, False, True],
                                            [False, True, False, True, False]])
    result = selection(case, ["camera.0", "camera.1"], segment=segment)
    assert result["rgb_eligibility"]["status"] == "pass", result
    assert [c["status"] for c in result["per_camera_eligibility"]] == ["fail", "fail"]
    for cid in ("camera.0", "camera.1"):
        assert selection(case, [cid], segment=segment)["rgb_eligibility"]["status"] == "fail"


@pytest.mark.parametrize("segment", [False, True])
def test_selection_cannot_omit_required_event_view(tmp_path, segment):
    case = fixture(tmp_path, cameras=2, events=[{"kind": "grasp", "control_step": 2}])
    t = case[2]["visibility"]["min_pixels"]
    case[2]["event_windows"] = [{"id": "grasp", "event_kind": "grasp", "required": True,
        "before_steps": 1, "after_steps": 1, "roles": ["interaction"], "views": ["view.0"],
        "min_visible_samples": {**t, "value": 2}, "allow_occlusion_steps": {**t, "value": 1}}]
    omitted = selection(case, ["camera.1"], segment=segment)
    assert omitted["rgb_eligibility"]["status"] == "fail"
    assert "EVENT_VIEW_MISSING" in omitted["rgb_eligibility"]["reason_codes"]
    assert selection(case, ["camera.0"], segment=segment)["rgb_eligibility"]["status"] == "pass"
    assert selection(case, ["camera.0", "camera.1"], segment=segment)["rgb_eligibility"]["status"] == "pass"


@pytest.mark.parametrize("segment", [False, True])
def test_selection_cannot_omit_unique_critical_role(tmp_path, segment):
    case = fixture(tmp_path, cameras=2)
    case[2]["critical_roles"] = [{"role": "object", "entity_id": "object.a", "views": ["view.0"]},
                                {"role": "hardware", "entity_id": "robot", "views": ["view.1"]}]
    for i in range(5):
        def owner(mapping):
            for e in mapping["labels"]:
                if e["entity_id"] == "object.a":
                    e["entity_id"] = "robot"
        revise_mapping(case, 1, i, owner)
    assert evaluate(case)["rgb_eligibility"]["status"] == "pass"
    result = selection(case, ["camera.0"], segment=segment)
    assert result["rgb_eligibility"]["status"] == "fail"
    assert "CRITICAL_ROLE_VIEW_MISSING" in result["rgb_eligibility"]["reason_codes"]
    assert selection(case, ["camera.0", "camera.1"], segment=segment)["rgb_eligibility"]["status"] == "pass"


def test_selection_missing_segmentation_abstains(tmp_path):
    case = fixture(tmp_path)
    for f in case[3]["cameras"][0]["frames"]:
        f.pop("segmentation")
    assert selection(case, ["camera.0"])["rgb_eligibility"]["status"] == "abstain"


def test_selection_unaligned_camera_cannot_contribute(tmp_path):
    case = fixture(tmp_path, cameras=2)
    case[3]["cameras"][0]["frames"][2]["time_s"] += .1
    assert selection(case, ["camera.0"])["rgb_eligibility"]["status"] == "fail"
    assert selection(case, ["camera.1"])["rgb_eligibility"]["status"] == "pass"


def test_selection_segment_filters_only_windows_touching_context(tmp_path):
    case = fixture(tmp_path, cameras=2, values=[i / 10 for i in range(9)],
                   events=[{"kind": "release", "control_step": 7}])
    t = case[2]["visibility"]["min_pixels"]
    case[2]["event_windows"] = [{"id": "release", "event_kind": "release", "required": True,
        "before_steps": 1, "after_steps": 1, "roles": ["interaction"], "views": ["view.0"],
        "min_visible_samples": {**t, "value": 2}, "allow_occlusion_steps": {**t, "value": 1}}]
    assert selection(case, ["camera.1"], start_step=0, end_step=3,
                     segment=True)["rgb_eligibility"]["status"] == "pass"
    assert selection(case, ["camera.1"], start_step=6, end_step=8,
                     segment=True)["rgb_eligibility"]["status"] == "fail"
    assert selection(case, ["camera.0"], start_step=6, end_step=8,
                     segment=True)["rgb_eligibility"]["status"] == "pass"
    assert selection(case, ["camera.0"], start_step=5, end_step=6,
                     segment=True)["rgb_eligibility"]["status"] == "fail"


def test_selection_absent_required_event_full_fail_segment_preserves_attempt(tmp_path):
    case = fixture(tmp_path)
    t = case[2]["visibility"]["min_pixels"]
    case[2]["event_windows"] = [{"id": "release", "event_kind": "release", "required": True,
        "before_steps": 1, "after_steps": 1, "roles": ["interaction"], "views": ["view.0"],
        "min_visible_samples": {**t, "value": 2}, "allow_occlusion_steps": {**t, "value": 1}}]
    assert selection(case, ["camera.0"])["rgb_eligibility"]["status"] == "fail"
    assert selection(case, ["camera.0"], segment=True)["rgb_eligibility"]["status"] == "pass"


@pytest.mark.parametrize("ids", [[], ["absent"], ["camera.0", "camera.0"], "camera.0"])
def test_selection_invalid_or_empty_subset_never_passes(tmp_path, ids):
    assert selection(fixture(tmp_path), ids)["rgb_eligibility"]["status"] == "fail"


def test_selection_context_endpoints_required_without_clamping(tmp_path):
    case = fixture(tmp_path, values=[i / 10 for i in range(8)], stride=3)
    assert selection(case, ["camera.0"], start_step=1, end_step=6,
                     segment=True)["rgb_eligibility"]["status"] == "fail"
    assert selection(case, ["camera.0"], start_step=3, end_step=7,
                     segment=True)["rgb_eligibility"]["status"] == "pass"


def test_selection_rejects_different_episode_readback(tmp_path):
    from datafarm.task.observation_quality import evaluate_camera_selection
    case = fixture(tmp_path)
    receipt = evaluate(case)
    episode = case[0].document(ArtifactRef.from_dict(case[1])).payload
    episode["state_trace"][1]["robot"]["q"][0] += .01
    result = evaluate_camera_selection(receipt, episode, ["camera.0"], start_step=0, end_step=4)
    assert "SELECTION_SOURCE_MISMATCH" in result["rgb_eligibility"]["reason_codes"]


def test_selection_short_grasp_occlusion_keeps_context_exception(tmp_path):
    case = fixture(tmp_path, masks=[[True, True, False, True, True]],
                   events=[{"kind": "grasp", "control_step": 2}])
    t = case[2]["visibility"]["min_pixels"]
    case[2]["event_windows"] = [{"id": "grasp", "event_kind": "grasp", "required": True,
        "before_steps": 1, "after_steps": 1, "roles": ["interaction"], "views": ["view.0"],
        "min_visible_samples": {**t, "value": 2}, "allow_occlusion_steps": {**t, "value": 1}}]
    for segment in (False, True):
        result = selection(case, ["camera.0"], segment=segment)
        assert result["rgb_eligibility"]["status"] == "pass", result
        assert result["per_camera_eligibility"][0]["roles"][0]["event_windows"][0]["occlusion_tolerated"]


def test_selection_duplicate_stream_camera_identity_fails(tmp_path):
    from datafarm.task.observation_quality import evaluate_camera_selection
    case = fixture(tmp_path)
    receipt = evaluate(case)
    receipt["camera_statistics"].append(deepcopy(receipt["camera_statistics"][0]))
    receipt.pop("receipt_sha256")
    receipt["receipt_sha256"] = sha256_json(receipt)
    episode = case[0].document(ArtifactRef.from_dict(case[1])).payload
    result = evaluate_camera_selection(receipt, episode, ["camera.0"], start_step=0, end_step=4)
    assert "CAMERA_SELECTION_AMBIGUOUS_OR_MISSING" in result["rgb_eligibility"]["reason_codes"]


@pytest.mark.parametrize("start,end", [(True, 4), (-1, 4), (0, 5), (2, 2), (3, 1)])
def test_selection_invalid_source_span_rejected(tmp_path, start, end):
    assert selection(fixture(tmp_path), ["camera.0"], start_step=start,
                     end_step=end)["rgb_eligibility"]["status"] == "fail"


def sync_case(case, groups, *, echo=True, strides=None, time_offsets=None):
    """Reseal actual CPU capture clocks, including internal segmentation echoes."""
    store, _, spec, capture = case
    for i, group in enumerate(groups):
        declared, camera = spec["cameras"][i], capture["cameras"][i]
        if group != "__absent__":
            declared["sync_group"] = group
            if echo:
                camera["sync_group"] = group
        stride = strides[i] if strides else declared["sample_stride_steps"]
        declared["sample_stride_steps"] = stride
        last = camera["frames"][-1]["control_step"]
        keep = set(range(0, last + 1, stride))
        ext = store.load(ArtifactRef.from_dict(camera["extrinsics_ref"]))["frames"]
        pairs = [(f, e) for f, e in zip(camera["frames"], ext) if f["control_step"] in keep]
        for index, (frame, pose) in enumerate(pairs):
            frame["frame_index"] = pose["frame_index"] = index
            offset = time_offsets[i] if time_offsets else 0
            frame["time_s"] += offset
            pose["time_s"] = frame["time_s"]
            mapping = store.load(ArtifactRef.from_dict(frame["segmentation"]["mapping_ref"]))
            mapping.update(frame_index=index, time_s=frame["time_s"])
            frame["segmentation"]["mapping_ref"] = store.put_json("capture.mapping", mapping).to_dict()
        terminal = camera["terminal_frame"]
        terminal["frame_index"] = len(pairs)
        terminal["time_s"] += time_offsets[i] if time_offsets else 0
        mapping = store.load(ArtifactRef.from_dict(terminal["segmentation"]["mapping_ref"]))
        mapping.update(frame_index=terminal["frame_index"], time_s=terminal["time_s"])
        terminal["segmentation"]["mapping_ref"] = store.put_json("capture.mapping", mapping).to_dict()
        camera["frames"] = [f for f, _ in pairs]
        camera["extrinsics_ref"] = store.put_json("camera.extrinsics", {"frames": [e for _, e in pairs]}).to_dict()
    return case


@pytest.mark.parametrize("group", [None, "", " ", "rig main", 3, "Rig.main", "r" * 129])
def test_sync_group_invalid_preserves_state_action(tmp_path, group):
    r = evaluate(sync_case(fixture(tmp_path), [group]))
    assert r["state_action_eligibility"]["status"] == "pass"
    assert r["rgb_eligibility"]["status"] == "fail"
    assert "SYNC_GROUP_INVALID" in r["reason_codes"]


@pytest.mark.parametrize("fault", ["stride", "echo", "missing", "clock"])
def test_sync_group_fault_excludes_all_members_but_keeps_other_group(tmp_path, fault):
    case = sync_case(fixture(tmp_path, cameras=3), ["rig.main", "rig.main", "rig.other"],
                     strides=[1, 2, 1] if fault == "stride" else None,
                     time_offsets=[-6e-10, 6e-10, 0] if fault == "clock" else None)
    if fault == "echo":
        case[3]["cameras"][0]["sync_group"] = "rig.other"
    if fault == "missing":
        case[3]["cameras"].pop(0)
    r = evaluate(case)
    assert r["state_action_eligibility"]["status"] == r["rgb_eligibility"]["status"] == "pass"
    assert [c["alignment"]["status"] for c in r["camera_statistics"]] == ["fail", "fail", "pass"]
    assert [c["sync_group"] for c in r["per_camera_eligibility"]] == ["rig.main", "rig.main", "rig.other"]
    from datafarm.task.observation_quality import evaluate_camera_selection
    episode = case[0].document(ArtifactRef.from_dict(case[1])).payload
    for ids in (["camera.0"], ["camera.1"], ["camera.0", "camera.1"]):
        selected = evaluate_camera_selection(r, episode, ids, start_step=0, end_step=4)
        assert selected["rgb_eligibility"]["status"] == "fail"
    assert all([c["status"] for c in s["per_camera_eligibility"]] == ["fail", "fail", "pass"]
               for s in r["segment_eligibility"])


@pytest.mark.parametrize("groups,strides,offsets", [
    (["rig.main", "rig.main"], [2, 2], [0, 5e-10]),
    (["rig.main", "rig.other"], [1, 2], [0, 0]),
    (["__absent__", "__absent__"], [1, 2], [0, 0])])
def test_sync_group_valid_and_independent_clocks(tmp_path, groups, strides, offsets):
    r = evaluate(sync_case(fixture(tmp_path, cameras=2), groups, echo=False,
                           strides=strides, time_offsets=offsets))
    assert r["status"] == "pass", r
    assert [c["sync_group"] for c in r["camera_statistics"]] == [g if g != "__absent__" else "" for g in groups]


def test_sync_group_three_members_compare_full_time_spread(tmp_path):
    case = sync_case(fixture(tmp_path, cameras=3), ["rig.main"] * 3,
                     time_offsets=[0, -6e-10, 6e-10])
    r = evaluate(case)
    assert r["state_action_eligibility"]["status"] == "pass"
    assert r["rgb_eligibility"]["status"] == "fail"
    assert all(c["alignment"]["status"] == "fail" for c in r["camera_statistics"])


@pytest.mark.parametrize("echo", [None, "", "rig.other"])
def test_sync_group_independent_stream_rejects_spurious_echo(tmp_path, echo):
    case = fixture(tmp_path, cameras=2)
    case[3]["cameras"][0]["sync_group"] = echo
    r = evaluate(case)
    assert r["state_action_eligibility"]["status"] == r["rgb_eligibility"]["status"] == "pass"
    assert [c["alignment"]["status"] for c in r["camera_statistics"]] == ["fail", "pass"]


def test_sync_group_independent_dimensions_preserved(tmp_path):
    case = sync_case(fixture(tmp_path, cameras=2), ["rig.main", "rig.other"], strides=[1, 2])
    store, _, _, capture = case
    camera = capture["cameras"][1]
    calibration = store.load(ArtifactRef.from_dict(camera["intrinsics_ref"]))
    calibration.update(width=8)
    camera["intrinsics_ref"] = store.put_json("camera.intrinsics", calibration).to_dict()
    camera["terminal_frame"]["intrinsics_ref"] = camera["intrinsics_ref"]
    for frame in camera["frames"] + [camera["terminal_frame"]]:
        buf = BytesIO(); Image.new("RGB", (8, 4), (120, 60, 20)).save(buf, format="PNG")
        frame["rgb_ref"] = store.put_bytes("capture.rgb", buf.getvalue(), media_type="image/png").to_dict()
        labels = np.zeros((4, 8), dtype=np.int32); labels[0, :4] = 1
        buf = BytesIO(); np.save(buf, labels, allow_pickle=False)
        frame["segmentation"]["ref"] = store.put_bytes("capture.ids", buf.getvalue(),
            media_type="application/x-npy").to_dict()
    assert evaluate(case)["status"] == "pass"


@pytest.mark.parametrize("hidden_step", [0, 4])
@pytest.mark.parametrize("segment", [False, True])
def test_q4_unrecovered_window_edge_is_not_tolerated(tmp_path, hidden_step, segment):
    case = fixture(tmp_path, masks=[[i != hidden_step for i in range(5)]],
                   events=[{"kind": "grasp", "control_step": 2}])
    t = case[2]["visibility"]["min_pixels"]
    case[2]["event_windows"] = [{"id": "grasp-context", "event_kind": "grasp", "required": True,
        "before_steps": 2, "after_steps": 2, "roles": ["interaction"], "views": ["view.0"],
        "min_visible_samples": {**t, "value": 2}, "allow_occlusion_steps": {**t, "value": 1}}]
    result = selection(case, ["camera.0"], segment=segment)
    assert result["rgb_eligibility"]["status"] == "fail"
    window = result["per_camera_eligibility"][0]["roles"][0]["event_windows"][0]
    assert not window["occlusion_tolerated"]
    assert "EVENT_VISUAL_COVERAGE_MISSING" in window["reason_codes"]
