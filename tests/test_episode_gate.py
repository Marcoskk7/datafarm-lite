"""Independent episode gate: episode/verdict/render/HDF5 re-derivation."""
import json
from pathlib import Path

import pytest

from b_contract_fixtures import recorder, state
from datafarm.adapters.export.hdf5_episode import write_episode_hdf5
from datafarm.entry.episode_gate import run_gate
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.store import ArtifactStore


def fixture(tmp_path: Path, monkeypatch, *, judge_ok: bool = True):
    store = ArtifactStore(tmp_path / "store")
    episode = recorder()
    episode.input({"joint": 0.2}, {"joint": 0.2}, {"call_id": "call.1"})
    measured = state(1)
    measured["robot"]["q"] = [0.2]
    episode.measured(measured)
    payload = episode.finish("completed", "EXPERT_RETURNED")
    ref = store.put_document(episode.document(payload, created_at="2026-12-02T00:00:00Z"))
    (tmp_path / "episode-ref.json").write_text(json.dumps({"episode": ref.to_dict()}), encoding="utf-8")
    verdict = {"schema_version": "judge-result/1", "outcome": "success", "success": True,
               "reason_code": "goal_met", "predicate_results": {"goal": True}}
    (tmp_path / "verdict.json").write_text(json.dumps(verdict), encoding="utf-8")
    hdf5 = tmp_path / "episode.h5"
    write_episode_hdf5(payload, hdf5, episode_ref=ref.to_dict(), judge_result=verdict)
    manifest_ref = store.put_json("ir.render-manifest", {
        "episode": {"sha256": ref.sha256},
        "state_playback": {"status": "verified", "max_position_error_m": 0.0,
                           "max_joint_error": 0.0, "tolerance_m": 0.01},
    })
    (tmp_path / "render-out.json").write_text(json.dumps({"render_manifest": manifest_ref.to_dict()}),
                                              encoding="utf-8")
    import datafarm.judge.compiler as compiler
    monkeypatch.setattr(compiler, "verify_bundle", lambda *args, **kwargs: {})
    fresh = ({"outcome": "success", "success": True, "reason_code": "goal_met",
              "predicate_results": {"goal": True}} if judge_ok else
             {"outcome": "failure", "success": False, "reason_code": "goal_missed",
              "predicate_results": {"goal": False}})
    monkeypatch.setattr(compiler, "evaluate_bundle", lambda *args, **kwargs: fresh)
    common = dict(store=tmp_path / "store", episode_ref=tmp_path / "episode-ref.json",
                  verdict=tmp_path / "verdict.json", render_out=tmp_path / "render-out.json",
                  hdf5=hdf5, bundle=tmp_path / "bundle", freeze_sha256="a" * 64)
    return common, payload, ref, hdf5


def test_gate_passes_only_when_every_independent_check_holds(tmp_path, monkeypatch):
    common, _, ref, _ = fixture(tmp_path, monkeypatch)
    result = run_gate(**common)
    assert result["receipt"].verdict.value == "pass"
    assert all(result["checks"].values())
    assert result["receipt"].subject_sha256 == ref.sha256


def test_gate_rejects_a_recorded_success_the_frozen_judge_does_not_reproduce(tmp_path, monkeypatch):
    common, _, _, _ = fixture(tmp_path, monkeypatch, judge_ok=False)
    result = run_gate(**common)
    assert result["receipt"].verdict.value == "reject"
    assert result["checks"]["judge_reevaluated_success"] is False
    assert result["checks"]["judge_matches_recorded"] is False


def test_gate_rejects_a_tampered_hdf5(tmp_path, monkeypatch):
    import h5py

    common, _, _, hdf5 = fixture(tmp_path, monkeypatch)
    with h5py.File(hdf5, "r+") as handle:
        handle["state/time_s"][1] = 999.0
    result = run_gate(**common)
    assert result["receipt"].verdict.value == "reject"
    assert result["checks"]["hdf5_valid_bitexact"] is False


def test_gate_rejects_a_changed_numeric_dtype(tmp_path, monkeypatch):
    import h5py
    import numpy as np

    common, _, _, hdf5 = fixture(tmp_path, monkeypatch)
    with h5py.File(hdf5, "r+") as handle:
        values = np.asarray(handle["state/control_step"][()], dtype=np.float64)
        del handle["state/control_step"]
        handle.create_dataset("state/control_step", data=values)
    result = run_gate(**common)
    assert result["receipt"].verdict.value == "reject"
    assert result["checks"]["hdf5_valid_bitexact"] is False


def test_gate_rejects_an_empty_text_dataset_with_the_wrong_type_or_shape(tmp_path, monkeypatch):
    import h5py
    import numpy as np

    common, _, _, hdf5 = fixture(tmp_path, monkeypatch)
    with h5py.File(hdf5, "r") as handle:
        assert handle["events/records"].shape == (0,)  # 夹具无事件，空 UTF-8 数据集本身合法
    assert run_gate(**common)["receipt"].verdict.value == "pass"
    for replacement in (np.zeros((0,), dtype=np.int64), np.zeros((0, 2), dtype=h5py.string_dtype("utf-8"))):
        with h5py.File(hdf5, "r+") as handle:
            del handle["events/records"]
            handle.create_dataset("events/records", data=replacement)
        result = run_gate(**common)
        assert result["checks"]["hdf5_valid_bitexact"] is False, replacement.dtype


def test_gate_rejects_changed_hdf5_metadata(tmp_path, monkeypatch):
    import h5py

    common, _, _, hdf5 = fixture(tmp_path, monkeypatch)
    with h5py.File(hdf5, "r+") as handle:
        handle["meta"].attrs["quaternion_order"] = "wxyz"
    result = run_gate(**common)
    assert result["receipt"].verdict.value == "reject"
    assert result["checks"]["hdf5_valid_bitexact"] is False


def test_gate_rejects_playback_without_measurements(tmp_path, monkeypatch):
    common, _, ref, _ = fixture(tmp_path, monkeypatch)
    store = ArtifactStore(tmp_path / "store")
    manifest_ref = store.put_json("ir.render-manifest", {
        "episode": {"sha256": ref.sha256},
        "state_playback": {"status": "verified"},
    })
    (tmp_path / "render-out.json").write_text(json.dumps({"render_manifest": manifest_ref.to_dict()}),
                                              encoding="utf-8")
    result = run_gate(**common)
    assert result["receipt"].verdict.value == "reject"
    assert result["checks"]["state_playback_verified"] is False


def test_gate_rejects_a_recorded_verdict_the_fresh_judge_contradicts(tmp_path, monkeypatch):
    common, _, _, _ = fixture(tmp_path, monkeypatch)
    verdict = json.loads((tmp_path / "verdict.json").read_text(encoding="utf-8"))
    verdict["success"] = False
    verdict["reason_code"] = "goal_missed"
    (tmp_path / "verdict.json").write_text(json.dumps(verdict), encoding="utf-8")
    result = run_gate(**common)
    assert result["receipt"].verdict.value == "reject"
    assert result["checks"]["judge_matches_recorded"] is False


def test_gate_marks_a_fixture_judge_as_non_production(tmp_path, monkeypatch):
    common, _, _, _ = fixture(tmp_path, monkeypatch)
    result = run_gate(**common, allow_fixture=True)
    assert result["notes"]["judge_qualification"] == "software_fixture"
    result = run_gate(**common)
    assert result["notes"]["judge_qualification"] == "production_evaluation"


def test_gate_usage_errors_exit_one():
    from datafarm.entry.episode_gate import main

    with pytest.raises(SystemExit) as exc:
        main([])
    assert exc.value.code == 1


def test_gate_rejects_an_unbound_hdf5_without_crashing(tmp_path, monkeypatch):
    common, payload, _, _ = fixture(tmp_path, monkeypatch)
    unbound = tmp_path / "unbound.h5"
    write_episode_hdf5(payload, unbound)
    common["hdf5"] = unbound
    result = run_gate(**common)
    assert result["receipt"].verdict.value == "reject"
    assert result["checks"]["hdf5_valid_bitexact"] is True
    assert result["checks"]["hdf5_bound_to_episode"] is False


def test_gate_rejects_missing_episode_artifact(tmp_path, monkeypatch):
    common, _, ref, _ = fixture(tmp_path, monkeypatch)
    (tmp_path / "store" / "sha256" / ref.sha256[:2] / (ref.sha256 + ".json")).unlink()
    with pytest.raises(Exception):
        run_gate(**common)


def test_gate_accepts_the_extra_frames_of_an_image_export(tmp_path, monkeypatch):
    import h5py

    common, _, _, hdf5 = fixture(tmp_path, monkeypatch)
    with h5py.File(hdf5, "r+") as handle:
        handle.create_dataset("frames/camera.head/head.m0.l0/frame_index", data=[0])
        handle["meta"].attrs["export_schema"] = "datafarm.episode-hdf5/2"
    result = run_gate(**common)
    assert result["checks"]["hdf5_valid_bitexact"] is True
    with h5py.File(hdf5, "r+") as handle:
        handle["state/time_s"][1] = 999.0  # the shared state datasets are still checked bit-exactly
    assert run_gate(**common)["checks"]["hdf5_valid_bitexact"] is False
