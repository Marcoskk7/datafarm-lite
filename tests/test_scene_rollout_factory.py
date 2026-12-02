"""Generic scene_job factory config contract; importing it must stay CPU-only."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from datafarm.entry.scene_rollout_factory import validate_config

ROOT = Path(__file__).resolve().parents[1]


def config(tmp_path: Path) -> dict:
    (tmp_path / "store").mkdir(exist_ok=True)
    (tmp_path / "prepared").mkdir(exist_ok=True)
    (tmp_path / "prepared" / "prepared.json").write_text("{}")
    (tmp_path / "expert.py").write_text("class TaskExpert:\n    @staticmethod\n    def run(robot):\n        pass\n")
    return {
        "family": "block-stack",
        "store": str(tmp_path / "store"),
        "prepared": str(tmp_path / "prepared"),
        "scene_ref": {"kind": "ir.scene-graph", "sha256": "a" * 64, "media_type": "application/json"},
        "task_ref": {"kind": "task-ir", "sha256": "b" * 64, "media_type": "application/json"},
        "expert": str(tmp_path / "expert.py"),
        "control_profile": {"schema_version": "control-profile/1", "dt_s": 1 / 120},
        "settle_steps": 10,
        "max_bytes": 100000,
        "expert_budget": {"timeout_s": 60, "max_calls": 1000},
        "launcher_args": ["--headless"],
    }


def test_valid_config_is_accepted(tmp_path):
    value = validate_config(config(tmp_path))
    assert value["family"] == "block-stack"


@pytest.mark.parametrize("key", ["scene_ref", "task_ref", "expert", "control_profile", "expert_budget"])
def test_missing_required_keys_are_rejected(tmp_path, key):
    value = config(tmp_path)
    value.pop(key)
    with pytest.raises(ValueError, match="missing"):
        validate_config(value)


def test_unknown_keys_are_rejected(tmp_path):
    value = config(tmp_path)
    value["mystery"] = 1
    with pytest.raises(ValueError, match="unknown"):
        validate_config(value)


def test_nonexistent_paths_and_bad_budgets_are_rejected(tmp_path):
    value = config(tmp_path)
    value["store"] = str(tmp_path / "missing")
    with pytest.raises(ValueError, match="does not exist"):
        validate_config(value)
    value = config(tmp_path)
    value["expert_budget"] = {"timeout_s": 60}
    with pytest.raises(ValueError, match="expert_budget"):
        validate_config(value)


def test_import_does_not_load_isaac():
    result = subprocess.run(
        [sys.executable, "-c",
         "import sys; import datafarm.entry.scene_rollout_factory; "
         "assert 'isaaclab' not in sys.modules, sorted(k for k in sys.modules if k.startswith('isaaclab'))"],
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")}, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
