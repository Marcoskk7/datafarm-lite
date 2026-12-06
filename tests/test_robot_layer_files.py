import hashlib
import json
import pytest
from datafarm.entry.scene_files import verified_robot_layer_files


def manifest(root, members):
    (root / "delivery_manifest.json").write_text(json.dumps({
        "layer_sha256": {"unrelated.usd": "ignored"},
        "assets": {"robot": {"layer_sha256": members}}}))


def test_selected_layers_are_verified(tmp_path):
    raw = b"robot layer"
    (tmp_path / "robot.usda").write_bytes(raw)
    members = {"robot.usda": hashlib.sha256(raw).hexdigest()}
    manifest(tmp_path, members)
    assert verified_robot_layer_files(tmp_path, "robot") == members
    (tmp_path / "robot.usda").write_bytes(b"changed")
    with pytest.raises(ValueError, match="hash mismatch"):
        verified_robot_layer_files(tmp_path, "robot")


def test_layer_cannot_escape_package(tmp_path):
    manifest(tmp_path, {"../other.usd": "0" * 64})
    with pytest.raises(ValueError, match="Unsafe"):
        verified_robot_layer_files(tmp_path, "robot")


def test_missing_declared_layer_rejected(tmp_path):
    manifest(tmp_path, {"missing.usd": "0" * 64})
    with pytest.raises(FileNotFoundError):
        verified_robot_layer_files(tmp_path, "robot")


def test_discovery_stays_metadata_only(tmp_path):
    from datafarm.entry.scene_files import robot_layer_files
    members = {"missing.usd": "0" * 64}
    manifest(tmp_path, members)
    assert robot_layer_files(tmp_path, "robot") == members
