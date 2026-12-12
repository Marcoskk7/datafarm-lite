"""Thin request -> scene-layout conformance: example pair passes; each mismatch is reported by name."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

from datafarm.request.schema import load_request
from datafarm.scene.conformance import check_conformance, load_role_rules

ROOT = Path(__file__).resolve().parents[1]
REQUEST = load_request(ROOT / "examples" / "request" / "plate-drawer-airbot.yaml")
LAYOUT = json.loads((ROOT / "examples" / "scene" / "plate-drawer-airbot.json").read_text(encoding="utf-8"))
RULES = load_role_rules(ROOT / "configs" / "scene-roles.json")


def node(layout, node_id):
    return next(entry for entry in layout["nodes"] if entry["node_id"] == node_id)


def asset(layout, asset_id):
    return next(entry for entry in layout["assets"] if entry["asset_id"] == asset_id)


class ConformanceTests(unittest.TestCase):
    def test_example_request_and_layout_match(self):
        report = check_conformance(REQUEST, LAYOUT, RULES)
        self.assertTrue(report.ok, report.problems)
        self.assertEqual(report.problems, [])
        self.assertEqual({n["node_id"] for n in LAYOUT["nodes"]},
                         {obj.object_id for obj in REQUEST.scene.objects})

    def test_semantic_tag_must_match_request_category(self):
        objects = [obj.model_copy(update={"object_id": "object.cube", "category": "nvidia_cube"})
                   if obj.object_id == "object.plate" else obj for obj in REQUEST.scene.objects]
        request = REQUEST.model_copy(update={"scene": REQUEST.scene.model_copy(update={"objects": objects})})
        layout = deepcopy(LAYOUT)
        cube = node(layout, "object.plate")
        cube.update(node_id="object.cube", semantic_tag="cube")
        for target in layout["reach_targets"]:
            if target["node"] == "object.plate":
                target["node"] = "object.cube"
        report = check_conformance(request, layout, RULES)
        self.assertFalse(report.ok)
        self.assertEqual(report.problems, ["node 'object.cube': semantic_tag 'cube' "
                                           "does not match request category 'nvidia_cube'"])

    def test_missing_receptacle_node_is_reported(self):
        layout = deepcopy(LAYOUT)
        layout["nodes"] = [n for n in layout["nodes"] if n["node_id"] != "object.cabinet"]
        report = check_conformance(REQUEST, layout, RULES)
        self.assertFalse(report.ok)
        self.assertTrue(any("missing layout node for request object 'object.cabinet'" in line
                            for line in report.problems), report.problems)

    def test_receptacle_without_reach_targets_is_reported(self):
        layout = deepcopy(LAYOUT)
        layout["reach_targets"] = [t for t in layout["reach_targets"] if t["node"] != "object.cabinet"]
        report = check_conformance(REQUEST, layout, RULES)
        self.assertFalse(report.ok)
        self.assertTrue(any("needs at least 1 reach targets on this node, found 0" in line
                            for line in report.problems), report.problems)

    def test_support_mismatch_is_reported(self):
        layout = deepcopy(LAYOUT)
        node(layout, "object.plate")["on"] = "floor"
        report = check_conformance(REQUEST, layout, RULES)
        self.assertFalse(report.ok)
        self.assertTrue(any("support 'floor' does not match request support 'object.table'" in line
                            for line in report.problems), report.problems)

    def test_extra_node_and_wrong_robot_are_reported(self):
        layout = deepcopy(LAYOUT)
        layout["nodes"].append({**node(layout, "object.plate"), "node_id": "object.extra"})
        layout["robot"] = {**layout["robot"], "package_asset": "other_arm"}
        report = check_conformance(REQUEST, layout, RULES)
        self.assertFalse(report.ok)
        self.assertIn("layout node 'object.extra' is not in the request", report.problems)
        self.assertTrue(any("package_asset 'other_arm' does not match" in line for line in report.problems))

    def test_dropped_rule_keys_are_rejected_by_the_rules_loader(self):
        import tempfile
        rules = json.loads((ROOT / "configs" / "scene-roles.json").read_text(encoding="utf-8"))
        rules["roles"]["task_object"]["require_randomization"] = True
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump(rules, handle)
        with self.assertRaisesRegex(ValueError, "unknown keys"):
            load_role_rules(handle.name)

    def test_wrong_asset_role_is_reported(self):
        layout = deepcopy(LAYOUT)
        asset(layout, "object.plate")["role"] = "background"
        report = check_conformance(REQUEST, layout, RULES)
        self.assertFalse(report.ok)
        self.assertTrue(any("has role 'background', request says 'task_object'" in line
                            for line in report.problems), report.problems)


if __name__ == "__main__":
    unittest.main()
