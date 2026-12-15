"""Newton producer sidecars: software fixtures, not physical qualification."""
from copy import deepcopy
import json

import numpy as np
import pytest

from datafarm.adapters.sim.newton_measurements import NewtonMeasurementCapture
from datafarm.kernel import measurement_geometry_codec as codec
from datafarm.kernel.store import ArtifactStore


def fixture(tmp_path, steps=1, count=3):
    c = NewtonMeasurementCapture([], store=ArtifactStore(tmp_path))
    c.count = 4
    entries = []
    sources = ("cooked_geometry", "source_geometry", "backend_source_geometry")
    for i in range(count):
        source = sources[i % 3]
        entry = c._publish_plane((source, i), {"shape_index": i}, np.eye(4))
        entries.append(entry)
    for step in range(steps):
        for sub in range(4):
            row = {"control_step": step, "substep_index": sub,
                   "time_s": (step + (sub + 1) / 4) * .1,
                   "sampling": "post_solver_step", "contacts": {"rows": []},
                   "joints": {"q": [step + sub / 4]}, "body_com_world_m": []}
            for source in sources:
                shapes = []
                for entry in entries:
                    if entry["geometry_source"] != source:
                        continue
                    body = np.eye(4); body[0, 3] = step + sub / 4
                    body[1, 2] = .12345678901234567; body[2, 3] = -0.
                    local = np.eye(4); local[1, 3] = entry["source_identity"]["shape_index"] / 7
                    shapes.append({**c._transform(entry, body, local), "availability": "available",
                                   "position_m": (body @ local)[:3, 3].tolist(),
                                   "rotation_matrix": (body @ local)[:3, :3].reshape(-1).tolist()})
                row[source] = {"coverage": "complete", "availability": "available", "shapes": shapes,
                               "independent_pose_comparison": {"availability": "available", "residual": 1e-8}}
            c.rows.append(row)
    return c, {"actions": [{}] * steps, "setup": {"control_dt_s": .1}}


def test_export_sidecar_preserves_all_matrices_and_hard_evidence(tmp_path):
    c, episode = fixture(tmp_path)
    original = deepcopy(c.rows)
    result = c.export(episode)
    assert result["coverage"] == "complete"
    assert c.rows == original
    stream = result["geometry_transforms"]
    assert stream["schema"] == "binary-transform-stream/1"
    clock = dict(action_count=1, substeps=4, control_dt_s=.1)
    assert codec.validate_binary_transform_stream(c.store, c.geometry_catalog, stream, **clock)["binary_verified"]
    offset = 0
    for raw, hard in zip(original, result["hard_substeps"]):
        restored = codec.resolve_binary_transform_sample(c.store, c.geometry_catalog, stream,
            control_step=raw["control_step"], substep_index=raw["substep_index"], **clock)
        assert hard["contacts"] == raw["contacts"] and hard["joints"] == raw["joints"]
        for source in ("cooked_geometry", "source_geometry", "backend_source_geometry"):
            assert hard[source]["independent_pose_comparison"] == raw[source]["independent_pose_comparison"]
            for before, after in zip(raw[source]["shapes"], hard[source]["shapes"]):
                assert "body_pose" not in after and "shape_transform" not in after
                assert after["transform_record_index"] == offset
                offset += 1
                recovered = next(s for s in restored["shapes"] if s["geometry_id"] == before["geometry_id"])
                for key in ("body_pose", "shape_transform"):
                    assert np.asarray(recovered[key], dtype="<f8").tobytes() == np.asarray(before[key], dtype="<f8").tobytes()
                assert after["position_m"] == before["position_m"]
                assert after["rotation_matrix"] == before["rotation_matrix"]


def test_export_288_substeps_110_entries_with_default_budget(tmp_path):
    c, episode = fixture(tmp_path, steps=72, count=110)
    result = c.export(episode)
    stream = result["geometry_transforms"]
    assert len(stream["samples"]) == 288 and len(stream["geometry_ids"]) == 110
    assert stream["matrices"]["shape"] == [288 * 110, 2, 4, 4]
    assert result["effective_binary_geometry_limits"] == codec.BINARY_GEOMETRY_LIMITS
    nodes, wire = codec._binary_structure(result, codec.current_binary_geometry_limits())
    assert nodes < codec.BINARY_GEOMETRY_LIMITS["max_nodes"]
    assert wire < codec.BINARY_GEOMETRY_LIMITS["max_wire_bytes"]
    assert "body_pose" not in json.dumps(result["hard_substeps"])
    assert result["coverage"] == "complete"


def test_partial_export_preserves_failure_and_missing_source(tmp_path):
    c, episode = fixture(tmp_path)
    c.rows[-1].pop("source_geometry")
    c.rows[-1]["reason_code"] = "BACKEND_READ_UNAVAILABLE"
    c.reason = "BACKEND_READ_UNAVAILABLE"
    result = c.export(episode)
    assert result["coverage"] == "partial"
    assert result["unavailable_reason"] == "BACKEND_READ_UNAVAILABLE"
    assert result["hard_substeps"][-1]["reason_code"] == "BACKEND_READ_UNAVAILABLE"
    assert any(d["geometry_source"] == "source_geometry" for d in result["geometry_unavailable"])
    assert len(result["geometry_transforms"]["samples"]) == 4


def test_export_sidecar_cap_rejects_before_write_without_losing_rows(tmp_path, monkeypatch):
    limits = codec.current_binary_geometry_limits()
    limits["max_artifact_bytes"] = 1
    with codec.binary_geometry_scope(limits):
        c, episode = fixture(tmp_path)
        original = deepcopy(c.rows)
        monkeypatch.setattr(c.store, "put_file", lambda *a, **kw: pytest.fail("write before sidecar cap"))
        with pytest.raises(codec.BinaryGeometryError) as error:
            c.export(episode)
        assert error.value.diagnostics["artifact_bytes"] > error.value.diagnostics["max_artifact_bytes"]
        assert c.rows == original
        assert not list(c.store.root.rglob("*.npy"))
