"""Sparse capture segment regressions; CPU fixtures, not GPU qualification."""
from copy import deepcopy

import pytest

from datafarm.kernel.artifacts import ArtifactRef
from test_observation_quality import evaluate, fixture, revise_mapping, sync_case


def moving(tmp_path, *, n=12, cameras=1):
    return fixture(tmp_path, values=[i / 10 for i in range(n + 1)],
                   stride=4, cameras=cameras)


def spans(receipt):
    return [(s["start_step"], s["end_step"], s["rgb_eligibility"]["status"])
            for s in receipt["segment_eligibility"]]


@pytest.mark.parametrize("n", [12, 11])
def test_continuous_sparse_capture_and_exact_terminal(tmp_path, n):
    case = moving(tmp_path, n=n)
    before = case[0].load_bytes(ArtifactRef.from_dict(case[1]))
    original = deepcopy(case[2:])
    r = evaluate(case)
    assert r["rgb_eligibility"]["status"] == "pass", r
    assert spans(r) == [(0, n, "pass")]
    assert r["camera_statistics"][0]["frames"][-1]["control_step"] == n
    assert case[0].load_bytes(ArtifactRef.from_dict(case[1])) == before
    assert case[2:] == original


def test_unsampled_invalid_motion_boundary_is_not_crossed(tmp_path):
    case = fixture(tmp_path, values=[0, .1, .2, .2, .2, .2, .3, .4], stride=3)
    r = evaluate(case)
    assert [(s["start_step"], s["end_step"]) for s in r["segment_eligibility"]] == [
        (0, 2), (2, 5), (5, 7)]
    first, bad, last = r["segment_eligibility"]
    assert first["state_action_eligibility"]["status"] == "pass"
    assert last["state_action_eligibility"]["status"] == "pass"
    assert all(s["rgb_eligibility"]["status"] == "fail" for s in (first, last))
    assert "SEGMENT_ENDPOINT_OBSERVATION_MISSING" in first["reason_codes"]
    assert "LONG_STATIC_INTERVAL" in bad["reason_codes"]


@pytest.mark.parametrize("fault", ["occluded", "missing_seg", "unreliable_seg"])
def test_bad_or_unknown_sample_cannot_be_bridged(tmp_path, fault):
    case = moving(tmp_path, n=16)
    if fault == "occluded":
        case = fixture(tmp_path, values=[i / 10 for i in range(17)], stride=4,
                       masks=[[i != 8 for i in range(17)]])
    elif fault == "missing_seg":
        case[3]["cameras"][0]["frames"][2].pop("segmentation")
    else:
        revise_mapping(case, 0, 2, lambda m: m.update(reliable=False))
    r = evaluate(case)
    assert r["rgb_eligibility"]["status"] != "pass"
    assert any(s["start_step"] <= 8 <= s["end_step"] and
               s["rgb_eligibility"]["status"] != "pass" for s in r["segment_eligibility"])
    assert not any(s["start_step"] < 8 < s["end_step"] and
                   s["rgb_eligibility"]["status"] == "pass" for s in r["segment_eligibility"])
    assert spans(r)[0] == (0, 4, "pass")
    assert spans(r)[-1] == (12, 16, "pass")


@pytest.mark.parametrize("fault", ["terminal", "clock", "source"])
def test_endpoint_and_source_failures_remain_closed(tmp_path, fault):
    case = moving(tmp_path)
    frames = case[3]["cameras"][0]["frames"]
    if fault == "terminal":
        frames.pop()
    elif fault == "clock":
        frames[1]["time_s"] += .01
    else:
        frames[1]["state_sha256"] = "f" * 64
    r = evaluate(case)
    assert r["state_action_eligibility"]["status"] == "pass"
    assert r["rgb_eligibility"]["status"] == "fail"
    assert all(s["rgb_eligibility"]["status"] != "pass" for s in r["segment_eligibility"])


@pytest.mark.parametrize("groups,strides", [
    (["__absent__", "__absent__"], [4, 3]),
    (["rig.main", "rig.main"], [4, 4]),
])
def test_multi_camera_sample_boundaries(tmp_path, groups, strides):
    case = fixture(tmp_path, values=[i / 10 for i in range(14)], cameras=2)
    r = evaluate(sync_case(case, groups, strides=strides))
    assert spans(r) == [(0, 13, "pass")]
    assert r["rgb_eligibility"]["status"] == "pass"


def test_broken_sync_group_cannot_supply_segment_evidence(tmp_path):
    case = fixture(tmp_path, values=[i / 10 for i in range(13)], cameras=2)
    r = evaluate(sync_case(case, ["rig.main", "rig.main"], strides=[4, 3]))
    assert r["rgb_eligibility"]["status"] == "fail"
    assert all(s["rgb_eligibility"]["status"] != "pass" for s in r["segment_eligibility"])


def test_disallowed_good_view_cannot_rescue_occlusion(tmp_path):
    case = fixture(tmp_path, values=[i / 10 for i in range(13)], stride=4,
                   cameras=2, masks=[[False] * 13, [True] * 13])
    case[2]["critical_roles"][0]["views"] = ["view.0"]
    r = evaluate(case)
    assert r["rgb_eligibility"]["status"] == "fail"
    assert all(s["rgb_eligibility"]["status"] != "pass" for s in r["segment_eligibility"])


@pytest.mark.parametrize("context", [1, 4])
def test_context_is_not_clamped_to_episode(tmp_path, context):
    case = moving(tmp_path)
    case[2]["segment_policy"]["context_before_steps"]["value"] = context
    r = evaluate(case)
    s = r["segment_eligibility"][0]
    assert s["context_start_step"] == -context
    assert "SEGMENT_CONTEXT_INCOMPLETE" in s["reason_codes"]
    assert s["rgb_eligibility"]["status"] == "fail"


@pytest.mark.parametrize("context,expected", [(1, "fail"), (4, "pass")])
def test_in_bounds_context_still_requires_actual_endpoints(tmp_path, context, expected):
    values = [0] * 5 + [(i - 4) / 10 for i in range(5, 13)] + [.8] * 4
    case = fixture(tmp_path, values=values, stride=4)
    p = case[2]["segment_policy"]
    p["context_before_steps"]["value"] = context
    p["context_after_steps"]["value"] = context
    r = evaluate(case)
    s = next(s for s in r["segment_eligibility"] if s["start_step"] == 4 and s["end_step"] == 12)
    assert s["state_action_eligibility"]["status"] == "pass"
    assert s["rgb_eligibility"]["status"] == expected
    if expected == "fail":
        assert "SEGMENT_ENDPOINT_OBSERVATION_MISSING" in s["reason_codes"]


def test_existing_event_requires_complete_original_window(tmp_path):
    # Event is sealed in the original Episode, not added to statistics.
    case = fixture(tmp_path, values=[i / 10 for i in range(13)], stride=4,
                   events=[{"kind": "grasp", "control_step": 4}])
    t = case[2]["visibility"]["min_pixels"]
    case[2]["event_windows"] = [{"id": "grasp-context", "event_kind": "grasp",
        "required": True, "before_steps": 8, "after_steps": 4,
        "roles": ["interaction"], "views": ["view.0"],
        "min_visible_samples": {**t, "value": 2},
        "allow_occlusion_steps": {**t, "value": 1}}]
    r = evaluate(case)
    assert r["rgb_eligibility"]["status"] == "fail"
    assert "EVENT_CONTEXT_INCOMPLETE" in r["segment_eligibility"][0]["reason_codes"]


def test_permitted_alternative_survives_unknown_camera(tmp_path):
    case = moving(tmp_path, cameras=2)
    case[3]["cameras"][0]["frames"][1].pop("segmentation")
    r = evaluate(case)
    assert spans(r) == [(0, 12, "pass")]
    assert [c["status"] for c in r["segment_eligibility"][0]["per_camera_eligibility"]] == [
        "abstain", "pass"]


def test_sparse_event_occlusion_retains_original_tolerance(tmp_path):
    case = fixture(tmp_path, values=[i / 10 for i in range(17)], stride=4,
                   masks=[[i != 8 for i in range(17)]],
                   events=[{"kind": "grasp", "control_step": 8}])
    t = case[2]["visibility"]["min_pixels"]
    case[2]["event_windows"] = [{"id": "grasp-context", "event_kind": "grasp",
        "required": True, "before_steps": 4, "after_steps": 4,
        "roles": ["interaction"], "views": ["view.0"],
        "min_visible_samples": {**t, "value": 2},
        "allow_occlusion_steps": {**t, "value": 1}}]
    r = evaluate(case)
    assert r["rgb_eligibility"]["status"] == "pass"
    # Candidate boundaries still record sampled occlusion. Final review may
    # apply the ORIGINAL event tolerance with real pre/post context, not a new
    # permissive segment rule. The whole Episode remains independently judged.
    assert [(s["start_step"], s["end_step"]) for s in r["segment_eligibility"]] == [
        (0, 4), (4, 12), (12, 16)]
    middle = r["segment_eligibility"][1]
    assert middle["rgb_eligibility"]["status"] == "pass"
    assert middle["per_camera_eligibility"][0]["roles"][0]["event_windows"][0]["occlusion_tolerated"]
    case[2]["event_windows"][0]["allow_occlusion_steps"]["value"] = 0
    rejected = evaluate(case)
    assert rejected["rgb_eligibility"]["status"] == "fail"
    assert rejected["segment_eligibility"][1]["rgb_eligibility"]["status"] == "fail"


def test_sparse_segment_rechecks_original_sample_threshold(tmp_path):
    case = moving(tmp_path)
    case[2]["visibility"]["min_visible_samples"]["value"] = 5
    r = evaluate(case)
    assert spans(r) == [(0, 12, "fail")]
    assert "INSUFFICIENT_VISIBLE_SAMPLES" in r["segment_eligibility"][0]["reason_codes"]



def test_forbidden_dense_view_does_not_fragment_sparse_role(tmp_path):
    case = fixture(tmp_path, values=[i / 10 for i in range(13)], cameras=2)
    sync_case(case, ["__absent__"] * 2, strides=[4, 1])
    case[2]["critical_roles"][0]["views"] = ["view.0"]
    r = evaluate(case)
    assert r["rgb_eligibility"]["status"] == "pass"
    assert spans(r) == [(0, 12, "pass")]


def two_role_case(tmp_path):
    case = fixture(tmp_path, values=[i / 10 for i in range(13)], cameras=2)
    sync_case(case, ["__absent__"] * 2, strides=[4, 1])
    role = case[2]["critical_roles"][0]
    role["views"] = ["view.0"]
    case[2]["critical_roles"].append({**role, "role": "secondary", "views": ["view.1"]})
    return case


def test_different_role_clocks_do_not_fragment_continuous_motion(tmp_path):
    r = evaluate(two_role_case(tmp_path))
    assert r["rgb_eligibility"]["status"] == "pass"
    assert spans(r) == [(0, 12, "pass")]


@pytest.mark.parametrize("camera,step", [(0, 4), (1, 6)])
def test_each_role_unknown_sample_remains_a_boundary(tmp_path, camera, step):
    case = two_role_case(tmp_path)
    frame = next(f for f in case[3]["cameras"][camera]["frames"] if f["control_step"] == step)
    frame.pop("segmentation")
    r = evaluate(case)
    assert r["rgb_eligibility"]["status"] == "abstain"
    assert not any(s["start_step"] < step < s["end_step"] and
                   s["rgb_eligibility"]["status"] == "pass" for s in r["segment_eligibility"])


def test_event_restricted_sparse_clock_not_fragmented_by_dense_alternative(tmp_path):
    case = fixture(tmp_path, values=[i / 10 for i in range(13)], cameras=2,
                   events=[{"kind": "grasp", "control_step": 4}])
    sync_case(case, ["__absent__"] * 2, strides=[4, 1])
    t = case[2]["visibility"]["min_pixels"]
    case[2]["event_windows"] = [{"id": "grasp-context", "event_kind": "grasp",
        "required": True, "before_steps": 4, "after_steps": 4,
        "roles": ["interaction"], "views": ["view.0"],
        "min_visible_samples": {**t, "value": 2},
        "allow_occlusion_steps": {**t, "value": 0}}]
    r = evaluate(case)
    assert spans(r) == [(0, 12, "pass")]
    case[3]["cameras"][0]["frames"][1].pop("segmentation")
    rejected = evaluate(case)
    assert rejected["rgb_eligibility"]["status"] != "pass"
    assert not any(s["start_step"] < 4 < s["end_step"] and
                   s["rgb_eligibility"]["status"] == "pass" for s in rejected["segment_eligibility"])
