"""Real h5py CPU regressions; NOT Isaac/GPU/readiness qualification."""
from copy import deepcopy

import h5py
import numpy as np
import pytest

from datafarm.adapters.export.quality_hdf5 import write_training_sample
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import sha256_file, sha256_json
from datafarm.task.observation_quality import evaluate_observation_quality
from test_isaac_qualification_contract import quality_readback_fixture, runner


@pytest.mark.parametrize("state_only", [False, True])
def test_storage_embedded_export_reads_back(tmp_path, state_only):
    path, episode, bound, _ = quality_readback_fixture(tmp_path, state_only=state_only)
    with h5py.File(path, "r") as handle:
        datasets = []
        handle.visititems(lambda name, obj: datasets.append(obj)
                          if isinstance(obj, h5py.Dataset) else None)
        assert datasets and all(not d.is_virtual and not d.external for d in datasets)
    result = runner.readback(path, episode, **bound)
    assert result["status"] == "READ_BACK"
    assert result["rgb_frames_compared_pixel_exact"] == (0 if state_only else 3)
    if not state_only:
        assert result["streams"][0]["last_action_interval"] == [4, 5]


def test_storage_missing_vds_donor_fillvalue_cannot_pass(tmp_path):
    path, episode, bound, _ = quality_readback_fixture(tmp_path)
    donor = tmp_path / "nonexistent-donor.h5"
    with h5py.File(path, "r+") as handle:
        rows = handle["action/training_mask"][:]
        assert rows.all()
        layout = h5py.VirtualLayout(shape=rows.shape, dtype=rows.dtype)
        layout[:] = h5py.VirtualSource(str(donor), "mask", shape=rows.shape)
        del handle["action/training_mask"]
        dataset = handle.create_virtual_dataset("action/training_mask", layout, fillvalue=True)
        assert dataset.is_virtual and not donor.exists()
        assert isinstance(handle["action"].get("training_mask", getlink=True), h5py.HardLink)
        np.testing.assert_array_equal(dataset[:], rows)
    with pytest.raises(ValueError, match="HDF5 virtual dataset storage forbidden: action/training_mask"):
        runner.readback(path, episode, **bound)
    assert not donor.exists()


def test_storage_external_dataset_values_cannot_pass(tmp_path):
    path, episode, bound, _ = quality_readback_fixture(tmp_path)
    raw = tmp_path / "external-mask.bin"
    with h5py.File(path, "r+") as handle:
        rows = handle["action/training_mask"][:]
        del handle["action/training_mask"]
        dataset = handle.create_dataset("action/training_mask", shape=rows.shape, dtype=rows.dtype,
                                        external=[(str(raw), 0, rows.nbytes)])
        dataset[:] = rows
        assert dataset.external and not dataset.is_virtual
        assert isinstance(handle["action"].get("training_mask", getlink=True), h5py.HardLink)
        np.testing.assert_array_equal(dataset[:], rows)
    assert raw.exists()
    digest = sha256_file(path)
    with pytest.raises(ValueError, match="HDF5 external dataset storage forbidden: action/training_mask"):
        runner.readback(path, episode, **bound)
    raw.write_bytes(bytes(rows.nbytes))
    assert sha256_file(path) == digest
    with pytest.raises(ValueError, match="HDF5 external dataset storage forbidden: action/training_mask"):
        runner.readback(path, episode, **bound)


@pytest.mark.parametrize("entry", ["soft", "external_link", "alias", "cycle"])
def test_storage_preserves_hardlink_constraints(tmp_path, entry):
    path, episode, bound, _ = quality_readback_fixture(tmp_path)
    with h5py.File(path, "r+") as handle:
        if entry == "soft":
            handle["extra"] = h5py.SoftLink("/missing")
        elif entry == "external_link":
            handle["extra"] = h5py.ExternalLink("missing.h5", "/mask")
        elif entry == "alias":
            handle["action/mask_alias"] = handle["action/training_mask"]
        else:
            handle["action/cycle"] = handle["/"]
    with pytest.raises(ValueError, match="HDF5 (non-hard link entry|hardlink alias/cycle) forbidden"):
        runner.readback(path, episode, **bound)


def mismatched_capture(tmp_path, mismatch):
    path, episode, bound, _ = quality_readback_fixture(tmp_path, state_only=True)
    store = bound["store"]
    original = store.load(ArtifactRef.from_dict(bound["receipt_ref"]))
    capture = store.load(ArtifactRef.from_dict(bound["capture_ref"]))
    if mismatch == "task":
        capture["task_id"] = "task.other"
    elif mismatch == "scene":
        capture["scene_ref"] = store.put_json("ir.scene-graph", {"different_scene": True}).to_dict()
    else:
        document = store.load(ArtifactRef.from_dict(bound["episode_ref"]))
        document["artifact_id"] = "episode.other"
        capture["episode_ref"] = store.put_json("episode-ir", document).to_dict()
    cr = store.put_json("observation-capture", capture).to_dict()
    receipt = evaluate_observation_quality(store, bound["episode_ref"], original["quality_spec_ref"], cr)
    assert receipt["state_action_eligibility"]["status"] == "pass"
    assert receipt["rgb_eligibility"]["status"] == "fail"
    assert "CAPTURE_BINDING_MISMATCH" in receipt["reason_codes"]
    rr = store.put_json("observation-quality-receipt", receipt).to_dict()
    return path, episode, {**bound, "capture_ref": cr, "receipt_ref": rr}, receipt


@pytest.mark.parametrize("mismatch", ["task", "scene", "episode"])
def test_storage_state_only_binding_mismatch_export_readback_agree(tmp_path, mismatch):
    _, episode, bound, _ = mismatched_capture(tmp_path, mismatch)
    path = tmp_path / "state-only.h5"
    exported = write_training_sample(bound["store"], bound["episode_ref"], bound["receipt_ref"], path,
                                     modalities=("state_action",))
    result = runner.readback(path, episode, **bound)
    assert exported["modalities"] == result["modalities"] == ["state_action"]
    assert result["status"] == "READ_BACK" and result["rgb_frames_compared_pixel_exact"] == 0
    with h5py.File(path, "r") as handle:
        assert "frames" not in handle
        np.testing.assert_array_equal(handle["state/control_step"][:], np.arange(6))
        np.testing.assert_array_equal(handle["action/interval_steps"][:], [[i, i + 1] for i in range(5)])
    rgb_path = tmp_path / "rgb-rejected.h5"
    with pytest.raises(ValueError, match="RGB not admitted"):
        write_training_sample(bound["store"], bound["episode_ref"], bound["receipt_ref"], rgb_path)
    assert not rgb_path.exists()
    with pytest.raises(ValueError, match="HDF5 capture Episode/task/scene mismatch"):
        runner.readback(path, episode, **{**bound, "modalities": ("state_action", "rgb")})


def test_storage_state_only_still_re_evaluates_receipt(tmp_path):
    path, episode, bound, receipt = mismatched_capture(tmp_path, "task")
    forged = deepcopy(receipt)
    forged["state_action_eligibility"]["reason_codes"] = ["FORGED_STATE_DECISION"]
    forged["receipt_sha256"] = sha256_json({k: v for k, v in forged.items() if k != "receipt_sha256"})
    rr = bound["store"].put_json("observation-quality-receipt", forged).to_dict()
    with pytest.raises(ValueError, match="quality receipt re-evaluation mismatch: state_action_eligibility"):
        runner.readback(path, episode, **{**bound, "receipt_ref": rr})


def test_storage_state_only_still_requires_external_source_refs(tmp_path):
    path, episode, bound, _ = quality_readback_fixture(tmp_path, state_only=True)
    alternate = bound["store"].put_json("observation-capture", {"unrelated": True}).to_dict()
    with pytest.raises(ValueError, match="HDF5 external capture source mismatch"):
        runner.readback(path, episode, **{**bound, "capture_ref": alternate})
    changed = deepcopy(episode)
    changed["termination"]["reason_code"] = "WRONG_EXTERNAL_EPISODE"
    with pytest.raises(ValueError, match="HDF5 external Episode source mismatch"):
        runner.readback(path, changed, **bound)
