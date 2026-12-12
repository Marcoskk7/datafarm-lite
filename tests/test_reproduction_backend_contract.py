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
from datafarm.render.terminal_capture import terminal_event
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
    hdf5 = next(row for row in result['matrix'] if row['module'] == 'HDF5')
    assert 'arbitrary physical/virtual' in hdf5['specific']
    assert 'explicit variants' in hdf5['specific']
    assert 'requires head+left_wrist' not in hdf5['specific']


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
    # This test authors a failed, trace-complete source fixture. The unchanged
    # seal must reject first; then seal that fixture's actual termination before
    # checking that readback never upgrades execution/Judge to PASS.
    with pytest.raises(ValueError, match="terminal event differs"):
        audit_payload(p)
    p["termination"]["event"] = terminal_event(p)
    result = audit_payload(p)
    assert result["termination"] == "failed"
    assert result["trace_complete"] is True
    assert result["raw_judgement"] == "unverified"
    assert result["judge_evaluation"] == "NOT EXECUTED"


@pytest.mark.parametrize("dataset_path", [
    "state/robots/robot/q", "frames/camera.fixture/variant.fixture/rgb",
])
def test_same_value_external_dataset_rejected_before_readback(hdf5_fixture, dataset_path, monkeypatch):
    p, ref, path = hdf5_fixture
    external = path.with_name("same-value-external.h5")
    with h5py.File(path, "r+") as h, h5py.File(external, "w") as other:
        # The external value is identical; numerical equality alone must not admit it.
        values = h[dataset_path][:]
        other["values"] = values
        del h[dataset_path]
        h[dataset_path] = h5py.ExternalLink(str(external), "/values")
        assert np.array_equal(h[dataset_path][:], values)
    original_getitem = h5py.Group.__getitem__
    def reject_external_dereference(group, name):
        if isinstance(group.get(name, getlink=True), h5py.ExternalLink):
            pytest.fail("audit dereferenced an external dependency")
        return original_getitem(group, name)
    monkeypatch.setattr(h5py.Group, "__getitem__", reject_external_dereference)
    with pytest.raises(ValueError, match="ExternalLink"):
        audit_hdf5(p, path, ref)


@pytest.mark.parametrize("storage", ["external", "virtual"])
@pytest.mark.parametrize("dataset_path", [
    "state/robots/robot/q", "frames/camera.fixture/variant.fixture/rgb",
])
def test_same_value_external_storage_and_vds_rejected(hdf5_fixture, storage, dataset_path):
    p, ref, path = hdf5_fixture
    with h5py.File(path, "r+") as h:
        values = h[dataset_path][:]
        del h[dataset_path]
        if storage == "external":
            raw = path.with_name("external-values.raw")
            dataset = h.create_dataset(dataset_path, shape=values.shape, dtype=values.dtype,
                external=[(str(raw), 0, values.nbytes)])
            dataset[:] = values
        else:
            external = path.with_name("vds-values.h5")
            with h5py.File(external, "w") as other:
                other["values"] = values
            layout = h5py.VirtualLayout(shape=values.shape, dtype=values.dtype)
            layout[:] = h5py.VirtualSource(str(external), "/values", shape=values.shape)
            dataset = h.create_virtual_dataset(dataset_path, layout)
        assert np.array_equal(dataset[:], values)
    reason = "external raw storage" if storage == "external" else "virtual dataset"
    with pytest.raises(ValueError, match=reason):
        audit_hdf5(p, path, ref)


@pytest.mark.parametrize("dependency", ["external_link", "external_storage", "virtual", "soft_link"])
def test_recursive_dependency_audit_precedes_all_metadata_and_values(hdf5_fixture, dependency, monkeypatch):
    p, ref, path = hdf5_fixture
    with h5py.File(path, "r+") as h:
        # A nested, otherwise unused dependency is still outside the file hash.
        group = h.require_group("unused/nested/deeper")
        if dependency == "external_link":
            group["dependency"] = h5py.ExternalLink("absent-external.h5", "/values")
        elif dependency == "external_storage":
            group.create_dataset("dependency", shape=(1,), dtype="float64",
                external=[("absent-external.raw", 0, 8)])
        elif dependency == "virtual":
            layout = h5py.VirtualLayout(shape=(1,), dtype="float64")
            layout[:] = h5py.VirtualSource("absent-vds.h5", "/values", shape=(1,))
            group.create_virtual_dataset("dependency", layout)
        else:
            group["dependency"] = h5py.SoftLink("/state/time_s")
    def premature_read(*args, **kwargs):
        pytest.fail("metadata/values were read before dependency audit completed")
    monkeypatch.setattr(h5py.AttributeManager, "__getitem__", premature_read)
    monkeypatch.setattr(h5py.Dataset, "__getitem__", premature_read)
    reason = {"external_link": "ExternalLink", "external_storage": "external raw storage",
              "virtual": "virtual dataset", "soft_link": "SoftLink"}[dependency]
    with pytest.raises(ValueError, match=reason):
        audit_hdf5(p, path, ref)


@pytest.mark.parametrize("target", ["internal", "dangling", "cycle", "external_chain"])
def test_soft_links_rejected_without_following_targets(hdf5_fixture, target, monkeypatch):
    p, ref, path = hdf5_fixture
    with h5py.File(path, "r+") as h:
        group = h.require_group("unused/nested")
        if target == "external_chain":
            group["external"] = h5py.ExternalLink("absent.h5", "/values")
            destination = "/unused/nested/external"
        else:
            destination = {"internal": "/state/time_s", "dangling": "/missing",
                           "cycle": "/unused/nested/alias"}[target]
        group["alias"] = h5py.SoftLink(destination)
    original_getitem = h5py.Group.__getitem__
    def reject_link_dereference(group, name):
        if isinstance(group.get(name, getlink=True), (h5py.SoftLink, h5py.ExternalLink)):
            pytest.fail("audit followed a soft/external link")
        return original_getitem(group, name)
    monkeypatch.setattr(h5py.Group, "__getitem__", reject_link_dereference)
    with pytest.raises(ValueError, match="SoftLink"):
        audit_hdf5(p, path, ref)


@pytest.mark.parametrize("cycle", ["self", "ancestor", "root"])
def test_hard_link_group_cycles_fail_closed(hdf5_fixture, cycle):
    p, ref, path = hdf5_fixture
    with h5py.File(path, "r+") as h:
        group = h.require_group("unused/nested")
        group["cycle"] = {"self": group, "ancestor": h["unused"], "root": h}[cycle]
    with pytest.raises(ValueError, match="group cycle"):
        audit_hdf5(p, path, ref)


def test_acyclic_internal_hard_link_aliases_remain_self_contained(hdf5_fixture):
    p, ref, path = hdf5_fixture
    with h5py.File(path, "r+") as h:
        group = h.require_group("unused/nested")
        group["time_alias"] = h["state/time_s"]
        h["unused"]["group_alias"] = group
    assert audit_hdf5(p, path, ref)["status"] == "PASS"


def test_state_only_normal_export_remains_schema_one(tmp_path):
    payload = fixture_episode()
    reference = {"kind": "episode-ir", "sha256": "a" * 64, "media_type": "application/json"}
    path = tmp_path / "state-only.h5"
    write_episode_hdf5(payload, path, episode_ref=reference)
    result = audit_hdf5(payload, path, reference)
    assert result["status"] == "PASS"
    assert result["schema"] == "datafarm.episode-hdf5/1"
    assert result["streams"] == []


def test_image_export_requires_schema_two(hdf5_fixture):
    p, ref, path = hdf5_fixture
    with h5py.File(path, "r+") as h:
        h["meta"].attrs["export_schema"] = "datafarm.episode-hdf5/1"
    with pytest.raises(ValueError, match="schema/streams inconsistent"):
        audit_hdf5(p, path, ref)


@pytest.mark.parametrize("group_path", ["meta", "state", "frames"])
def test_same_value_external_groups_rejected_without_dereference(hdf5_fixture, group_path, monkeypatch):
    p, ref, path = hdf5_fixture
    external = path.with_name("external-group.h5")
    with h5py.File(path, "r+") as h, h5py.File(external, "w") as other:
        h.copy(group_path, other, name="same-group")
        del h[group_path]
        h[group_path] = h5py.ExternalLink(str(external), "/same-group")
    original_getitem = h5py.Group.__getitem__
    def reject_external_dereference(group, name):
        if isinstance(group.get(name, getlink=True), h5py.ExternalLink):
            pytest.fail("audit dereferenced an external group dependency")
        return original_getitem(group, name)
    monkeypatch.setattr(h5py.Group, "__getitem__", reject_external_dereference)
    with pytest.raises(ValueError, match="ExternalLink"):
        audit_hdf5(p, path, ref)
