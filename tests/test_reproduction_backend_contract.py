"""Static protocols and synthetic readback fixtures only; no simulator or production claim.

Actual existing smoke artifacts are read by the CLI outside CI and indexed in docs.
No GPU, model or private Judge fixture is required by these tests.
"""
from copy import deepcopy
import json
from pathlib import Path

import h5py
import numpy as np
import pytest

from b_contract_fixtures import recorder, state
from datafarm.adapters.export.hdf5_episode import write_episode_hdf5
from datafarm.entry.reproduction_backend_contract import (
    MATRIX, SCHEMA, audit_hdf5, audit_payload, main, readback, static_contract,
)

ROOT = Path(__file__).resolve().parents[1]


def fixture_episode():
    r = recorder()
    r.input({"joint": 0.1}, {"joint": 0.1}, {"call_id": "fixture"})
    r.measured(state(1))
    return r.finish("completed", "SYNTHETIC_READBACK_FIXTURE")


def test_static_protocol_inventory_does_not_claim_runtime():
    result = static_contract(ROOT)
    assert result["schema"] == SCHEMA
    assert result["status"] == "PASS", result
    assert result["evidence_type"] == "Static Verification"
    assert set(result["dynamic"].values()) == {"NOT EXECUTED"}
    assert {r["module"] for r in MATRIX} == {
        "Scene", "Robot API", "Expert", "Simulation", "Observation", "Action",
        "Contact", "Episode", "Camera", "Judge", "HDF5",
    }
    assert all(len(s["sha256"]) == 64 for s in result["sources"])


def test_missing_static_sources_fail_closed(tmp_path):
    result = static_contract(tmp_path)
    assert result["status"] == "FAIL"
    assert all(s["status"] == "FAIL" for s in result["sources"])


def test_fixture_projection_keeps_unavailable_contacts_and_unverified_judge():
    result = audit_payload(fixture_episode())
    assert (result["states"], result["actions"]) == (2, 1)
    assert result["contact_availability"] == ["unavailable"]
    assert result["contact_coverage"] == ["unknown"]
    assert result["solver_measurements"] == "ABSENT"
    assert result["raw_judgement"] == "unverified"
    assert result["judge_evaluation"] == "NOT EXECUTED"
    assert result["raw_replay"] == {"state_playback": "unverified", "action_replay": "unverified"}


@pytest.mark.parametrize("change", ["time", "units", "contacts", "action", "judge"])
def test_bad_fixture_contract_is_not_repaired(change):
    p = fixture_episode()
    if change == "time":
        p["state_trace"][1]["time_s"] += 0.01
    elif change == "units":
        p["state_trace"][0]["units"]["length"] = "cm"
    elif change == "contacts":
        p["contacts"][0]["rows"] = []
        p["state_trace"][0]["contacts"]["rows"] = []
    elif change == "action":
        p["actions"][0]["application"] = "unverified"
    else:
        p["judgement"] = "success"
    before = deepcopy(p)
    with pytest.raises(ValueError):
        audit_payload(p)
    assert p == before


@pytest.fixture
def hdf5_fixture(tmp_path):
    p = fixture_episode()
    ref = {"kind": "episode-ir", "sha256": "a" * 64, "media_type": "application/json"}
    path = tmp_path / "synthetic.h5"
    write_episode_hdf5(p, path, episode_ref=ref)
    # Explicit synthetic RGB/extrinsics; not renderer or camera-binding evidence.
    with h5py.File(path, "a") as h:
        h["meta"].attrs["export_schema"] = "datafarm.episode-hdf5/2"
        group = h.require_group("frames/camera.fixture/variant.fixture")
        group.attrs["camera_convention"] = "opencv"
        group["rgb"] = np.zeros((2, 2, 2, 3), dtype="uint8")
        group["frame_index"] = np.array([0, 1], dtype="int64")
        group["control_step"] = np.array([0, 1], dtype="int64")
        group["time_s"] = np.array([0, .1], dtype="float64")
        group["action_interval_steps"] = np.array([[0, 1]], dtype="int64")
        group["T_world_camera"] = np.array([[0, 0, 0, 0, 0, 0, 1]] * 2, dtype="float64")
    return p, ref, path


def test_synthetic_hdf5_readback_checks_numeric_and_timing_not_visibility(hdf5_fixture):
    p, ref, path = hdf5_fixture
    result = audit_hdf5(p, path, ref)
    assert result["status"] == "PASS"
    assert result["schema"] == "datafarm.episode-hdf5/2"
    assert result["streams"][0]["frames"] == 2
    assert result["streams"][0]["image_content"] == "NOT EVALUATED"
    assert result["streams"][0]["camera_binding_to_render_manifest"] == "NOT EVALUATED"
    assert "action/interval_steps" in result["datasets_checked"]


@pytest.mark.parametrize("change", ["state", "reference", "frame_time", "interval", "frame_order", "pose", "rgb_dtype", "metadata", "empty_images"])
def test_synthetic_hdf5_mismatch_rejected(hdf5_fixture, change):
    p, ref, path = hdf5_fixture
    with h5py.File(path, "a") as h:
        g = h["frames/camera.fixture/variant.fixture"]
        if change == "state":
            h["state/time_s"][1] = .2
        elif change == "reference":
            h["meta"].attrs["episode_ref"] = json.dumps({**ref, "sha256": "b" * 64})
        elif change == "frame_time":
            g["time_s"][1] = .2
        elif change == "interval":
            g["action_interval_steps"][0] = [0, 0]
        elif change == "frame_order":
            g["frame_index"][1] = 3
        elif change == "pose":
            g["T_world_camera"][0, 6] = 0
        elif change == "rgb_dtype":
            del g["rgb"]
            g["rgb"] = np.zeros((2, 2, 2, 3), dtype="float64")
        elif change == "metadata":
            h["meta"].attrs["control_dt_s"] = .2
        else:
            del h["frames"]
    with pytest.raises(ValueError):
        audit_hdf5(p, path, ref)


def test_readback_missing_store_does_not_create_it(tmp_path):
    missing = tmp_path / "absent-store"
    with pytest.raises(ValueError, match="existing ArtifactStore"):
        readback(missing, tmp_path / "ref.json", None, evidence_type="fixture")
    assert not missing.exists()


def test_cli_requires_explicit_readback_evidence_label():
    with pytest.raises(SystemExit) as exc:
        main(["readback", "--store", "/nonexistent", "--episode-ref", "/nonexistent/ref.json"])
    assert exc.value.code == 2

def test_backend_pins_and_clocks_are_not_interchangeable():
    import ast
    from datafarm.ir import scene_graph, render_spec

    assert scene_graph.BACKEND == {"name": "isaaclab", "version": "3.0.0", "physics": "newton_mjwarp"}
    assert scene_graph.NATIVE_MUJOCO_BACKEND == {"name": "mujoco", "version": "3.12.0", "physics": "mujoco_native"}
    assert scene_graph.CONTROL_HZ == 120
    assert render_spec.ENGINES == ("isaac_rtx", "newton_warp", "mujoco_native")
    tree = ast.parse((ROOT / "src/datafarm/adapters/sim/mujoco_runtime.py").read_text())
    constants = {n.targets[0].id: n.value for n in tree.body if isinstance(n, ast.Assign)
                 and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)}
    assert ast.literal_eval(constants["SUBSTEPS"]) == 8
    assert ast.dump(constants["DT"]) == ast.dump(ast.parse("1 / 120", mode="eval").body)

def test_failed_real_style_termination_is_not_promoted_by_readback():
    """Synthetic negative fixture; readback PASS is not execution/Judge PASS."""
    p = fixture_episode()
    p["termination"].update(status="failed", reason_code="JOINT_LIMIT")
    result = audit_payload(p)
    assert result["termination"] == "failed"
    assert result["trace_complete"] is True
    assert result["raw_judgement"] == "unverified"
    assert result["judge_evaluation"] == "NOT EXECUTED"
