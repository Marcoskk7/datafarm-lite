"""Trusted binary budgets survive process boundaries, without input authorization."""
import json
import importlib.util
from pathlib import Path
from datafarm.entry import quality_export
from datafarm.kernel.measurement_geometry_codec import (
    BINARY_GEOMETRY_POLICY_SCHEMA, binary_geometry_scope,
    current_binary_geometry_limits)


def test_quality_export_uses_explicit_binary_policy_and_restores_scope(tmp_path, monkeypatch):
    original = current_binary_geometry_limits()
    limits = {**original, "max_wire_bytes": original["max_wire_bytes"] + 1}
    policy = tmp_path / "policy.json"
    policy.write_text(json.dumps({"schema": BINARY_GEOMETRY_POLICY_SCHEMA, "limits": limits}))
    episode = tmp_path / "episode.json"
    receipt = tmp_path / "receipt.json"
    episode.write_text(json.dumps({"episode_ref": "episode"}))
    receipt.write_text(json.dumps({"quality_receipt_ref": "receipt"}))
    calls = []
    def export(*args, **kwargs):
        calls.append(current_binary_geometry_limits())
        return {"status": "TEST_STUB"}
    monkeypatch.setattr(quality_export, "write_training_sample", export)
    assert quality_export.main(["--store", str(tmp_path / "store"),
        "--episode-ref", str(episode), "--quality-receipt-ref", str(receipt),
        "--output", str(tmp_path / "sample.h5"), "--binary-geometry-policy", str(policy)]) == 0
    assert calls == [limits]
    assert current_binary_geometry_limits() == original


def test_finish_pipeline_passes_binary_policy_to_quality_child(tmp_path, monkeypatch):
    script = Path(__file__).parents[1] / "tools/isaac_lab_qualification.py"
    spec = importlib.util.spec_from_file_location("binary_policy_qualification", script)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    original = current_binary_geometry_limits()
    limits = {**original, "max_wire_bytes": original["max_wire_bytes"] + 1}
    calls = []
    def run(command, **kwargs):
        path = command[command.index("--binary-geometry-policy") + 1]
        calls.append(json.loads(Path(path).read_text()))
        (tmp_path / "quality").mkdir()
        (tmp_path / "quality/quality-ref.json").write_text("{}")
    monkeypatch.setattr(runner.subprocess, "run", run)
    report = {"capture": {"capture_ref": {}, "episode_ref": {}}}
    with binary_geometry_scope(limits):
        runner.finish_pipeline(report, {"quality_spec_ref": {}},
            type("Store", (), {"root": tmp_path})(), tmp_path)
    assert calls == [{"schema": BINARY_GEOMETRY_POLICY_SCHEMA, "limits": limits}]
    assert current_binary_geometry_limits() == original
