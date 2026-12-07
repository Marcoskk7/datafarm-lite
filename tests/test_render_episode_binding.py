"""The render entry takes B's recording `episode-ref.json` as-is, locks the scene to the Episode's
`setup.scene_ref`, and refuses a working directory whose scene or assets differ from the recording."""
from argparse import Namespace
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from datafarm.instructions import repository_root
from datafarm.ir import render_spec
from datafarm.ir.common import IRError
from datafarm.kernel.artifacts import ArtifactDocument, ArtifactRef, IRKind
from datafarm.kernel.store import ArtifactStore
from datafarm.render import episode_binding, plan
from tests.test_scene_load import build_work

INTRINSICS = {"fx": 600.0, "fy": 600.0, "cx": 320.0, "cy": 240.0, "width": 640, "height": 480}
RENDER = {"engine": "isaac_rtx", "views": ["head", "left_wrist"], "materials": 1, "lights": 1}
VARIANTS = repository_root() / "examples/render/plate-drawer-airbot.v1.json"


def _tool():
    path = repository_root() / "tools" / "render_episode.py"
    spec = importlib.util.spec_from_file_location("render_episode_tool", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _cameras(graph: dict) -> list[dict]:
    robot = next(n["node_id"] for n in graph["nodes"] if n["semantic_tag"] == "robot")
    head = {"camera_id": "camera.head", "kind": "physical", "mount": robot,
            "offset": {"frame_id": robot, "position_m": [0.0, 0.0, 0.5], "quaternion_xyzw": [0.0, 0.0, 0.0, 1.0]},
            "intrinsics": INTRINSICS, "optical_frame": {"convention": "opencv"},
            "distortion": {"model": "none", "coefficients": []}, "fps": 10}
    wrist = {**head, "camera_id": "camera.left_wrist", "link": "end_link",
             "offset": {**head["offset"], "frame_id": "end_link", "position_m": [0.0, 0.0, 0.0]}}
    return [head, wrist]


class BoundWork:
    """A prepared work dir with a two-camera scene and a sealed Episode recorded against it."""

    def __init__(self, root: Path, *, steps: int = 13):
        self.work, self.store, self.prepared, ref = build_work(root)
        graph = self.store.load(ArtifactRef.from_dict(ref))
        graph["cameras"] = _cameras(graph)
        self.graph = graph
        self.graph_ref = self.store.put_json("ir.scene-graph", graph).to_dict()
        (self.work / "check.json").write_text(json.dumps({"scene_graph": self.graph_ref}))
        self.payload = {
            "setup": {"scene_ref": self.graph_ref, "asset_refs": [dict(a["record"]) for a in graph["assets"]],
                      "node_ids": [n["node_id"] for n in graph["nodes"]], "control_dt_s": 1 / 120},
            "actions": [{"interval_steps": [k, k + 1]} for k in range(steps - 1)],
            "state_trace": [{"control_step": k} for k in range(steps)],
            "contacts": {}, "events": [], "frame_map": [], "replay": {}}
        self.episode_ref = self.seal(self.payload)

    def seal(self, payload: dict) -> dict:
        document = ArtifactDocument(kind=IRKind.EPISODE, artifact_id="episode.test_0000",
                                    created_at="2026-12-01T00:00:00Z", producer="b.test", predecessors=(),
                                    evidence=(), payload=payload)
        return self.store.put_document(document).to_dict()

    def ref_file(self, content: dict) -> Path:
        path = self.work / "episode-ref.json"
        path.write_text(json.dumps(content))
        return path


class EpisodeRefFileTest(unittest.TestCase):
    REF = {"kind": "episode-ir", "sha256": "a" * 64, "media_type": "application/json"}

    def test_b_recording_key_is_read_and_preferred_over_the_legacy_key(self):
        self.assertEqual(episode_binding.episode_ref({"episode_ref": self.REF, "execution_status": "ok"}), self.REF)
        self.assertEqual(episode_binding.episode_ref({"episode": self.REF}), self.REF)
        other = {**self.REF, "sha256": "b" * 64}
        self.assertEqual(episode_binding.episode_ref({"episode_ref": self.REF, "episode": other}), self.REF)

    def test_null_reference_reports_the_recording_failure(self):
        with self.assertRaisesRegex(IRError, "episode_ref=null.*INITIALIZATION_OR_STATE_ERROR"):
            episode_binding.episode_ref({"episode_ref": None, "reason_code": "INITIALIZATION_OR_STATE_ERROR"})

    def test_missing_or_malformed_reference_is_rejected(self):
        with self.assertRaisesRegex(IRError, "neither 'episode_ref' nor 'episode'"):
            episode_binding.episode_ref({"render_manifest": self.REF})
        with self.assertRaisesRegex(IRError, "episode-ir"):
            episode_binding.episode_ref({"episode_ref": {**self.REF, "kind": "ir.scene-graph"}})
        with self.assertRaises(IRError):
            episode_binding.episode_ref({"episode_ref": {"kind": "episode-ir", "sha256": "short"}})


class SceneBindingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bound = BoundWork(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def load(self, payload=None, prepared=None, claimed=None):
        return _tool().load_bound_scene(self.bound.store, payload or self.bound.payload,
                                        prepared or self.bound.prepared, claimed=claimed,
                                        claimed_by="scene graph reference")

    def test_scene_is_loaded_from_setup_scene_ref(self):
        resolved = self.load(claimed=self.bound.graph_ref)
        self.assertEqual(resolved["scene_ref"], self.bound.graph_ref)
        self.assertEqual([c["camera_id"] for c in resolved["graph"]["cameras"]], ["camera.head", "camera.left_wrist"])

    def test_a_different_working_scene_is_rejected_before_loading(self):
        other = deepcopy(self.bound.graph)
        other["scene_id"] = "scene.other"
        other_ref = self.bound.store.put_json("ir.scene-graph", other).to_dict()
        with self.assertRaisesRegex(IRError, "differs from the episode's setup.scene_ref"):
            self.load(claimed=other_ref)

    def test_recorded_assets_that_prepared_does_not_resolve_are_rejected(self):
        payload = deepcopy(self.bound.payload)
        payload["setup"]["asset_refs"][0] = {**payload["setup"]["asset_refs"][0], "sha256": "f" * 64}
        with self.assertRaisesRegex(IRError, "differ from the episode's setup.asset_refs"):
            self.load(payload=payload)

    def test_recorded_node_table_must_match(self):
        payload = deepcopy(self.bound.payload)
        payload["setup"]["node_ids"] = payload["setup"]["node_ids"][1:]
        with self.assertRaisesRegex(IRError, "setup.node_ids"):
            self.load(payload=payload)

    def test_prepared_from_another_scene_is_rejected(self):
        prepared = deepcopy(self.bound.prepared)
        prepared["bundle_files"] = prepared["bundle_files"][1:]
        with self.assertRaisesRegex(ValueError, "prepared bundle differs"):
            self.load(prepared=prepared)

    def test_episode_without_scene_ref_is_rejected(self):
        payload = deepcopy(self.bound.payload)
        del payload["setup"]["scene_ref"]
        with self.assertRaisesRegex(IRError, "setup.scene_ref"):
            self.load(payload=payload)


class SpecEntryTest(unittest.TestCase):
    """`render_episode.py spec` on B's episode-ref.json: CPU only, no Isaac."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bound = BoundWork(Path(self.tmp.name))
        self.tool = _tool()

    def tearDown(self):
        self.tmp.cleanup()

    def run_spec(self, ref_file: Path, **overrides) -> dict:
        out = self.bound.work / "spec.json"
        args = Namespace(work=self.bound.work, episode=ref_file, render=json.dumps(RENDER), variants=VARIANTS,
                         out=out, fps=30)
        vars(args).update(overrides)
        self.assertEqual(self.tool.spec(args), 0)
        return self.bound.store.load(ArtifactRef.from_dict(json.loads(out.read_text())["render_spec"]))

    def test_spec_binds_episode_and_scene_and_renders_both_cameras_at_30fps(self):
        ref_file = self.bound.ref_file({"episode_ref": self.bound.episode_ref, "execution_status": "ok"})
        document = self.run_spec(ref_file)
        self.assertEqual(document["episode"], self.bound.episode_ref)
        self.assertEqual(document["scene_graph"], self.bound.graph_ref)
        self.assertEqual({v["view_id"]: (v["camera_id"], v["fps"]) for v in document["views"]},
                         {"head": ("camera.head", 30), "left_wrist": ("camera.left_wrist", 30)})
        self.assertEqual([v["variant_id"] for v in document["variants"]], ["head.m0.l0", "left_wrist.m0.l0"])

    def test_without_fps_each_camera_keeps_its_own_rate(self):
        document = self.run_spec(self.bound.ref_file({"episode": self.bound.episode_ref}), fps=None)
        self.assertEqual({v["fps"] for v in document["views"]}, {10})

    def test_spec_refuses_a_work_dir_whose_check_json_names_another_scene(self):
        other = deepcopy(self.bound.graph)
        other["scene_id"] = "scene.other"
        other_ref = self.bound.store.put_json("ir.scene-graph", other).to_dict()
        (self.bound.work / "check.json").write_text(json.dumps({"scene_graph": other_ref}))
        with self.assertRaisesRegex(IRError, "check.json scene_graph .* differs"):
            self.run_spec(self.bound.ref_file({"episode_ref": self.bound.episode_ref}))

    def test_spec_works_without_check_json(self):
        (self.bound.work / "check.json").unlink()
        document = self.run_spec(self.bound.ref_file({"episode_ref": self.bound.episode_ref}))
        self.assertEqual(document["scene_graph"], self.bound.graph_ref)

    def test_spec_refuses_a_null_recording(self):
        ref_file = self.bound.ref_file({"episode_ref": None, "reason_code": "INITIALIZATION_OR_STATE_ERROR"})
        with self.assertRaisesRegex(IRError, "null"):
            self.run_spec(ref_file)


class ThirtyFpsManifestTest(unittest.TestCase):
    """At 120 Hz / 30 fps both streams cover control steps 0, 4, 8, ... up to the last step."""

    def test_frame_steps_and_manifest_for_two_cameras(self):
        graph = {"cameras": _cameras({"nodes": [{"node_id": "robot.r", "semantic_tag": "robot"}]}),
                 "nodes": [{"node_id": "robot.r", "semantic_tag": "robot"}]}
        ref = {"kind": "x", "sha256": "a" * 64, "media_type": "application/json"}
        config = json.loads(VARIANTS.read_text())
        document = plan.build_spec(render=RENDER, scene_graph=graph, scene_graph_ref=ref, episode_ref=ref,
                                   config=config, fps=30)
        steps = render_spec.frame_steps(list(range(14)), 30)
        self.assertEqual(steps, [0, 4, 8, 12])
        streams, frames = [], {}
        for variant in document["variants"]:
            streams.append({"variant_id": variant["variant_id"], "view_id": variant["view"],
                            "camera_id": plan.stream_camera_id(document, variant["view"]),
                            "video": {**ref, "media_type": "video/mp4"}, "intrinsics": ref, "extrinsics": ref,
                            "frame_count": len(steps)})
            frames[variant["variant_id"]] = [{"frame_index": i, "control_step": s, "status": "ok", "reason": ""}
                                             for i, s in enumerate(steps)]
        frames["left_wrist.m0.l0"][2].update(status="error", reason="camera placed 0.0100 m / 0.0000 rad")
        manifest = plan.manifest(spec_ref=ref, spec=document, engine={"isaac_sim": "6.2.0", "isaac_lab": "3.0.0"},
                                 streams=streams, frames=frames,
                                 playback={"status": "verified", "max_position_error_m": 0.0, "max_joint_error": 0.0,
                                           "tolerance_m": 0.01, "notes": ""})
        by_camera = {}
        for entry in manifest["frame_map"]:
            by_camera.setdefault(entry["camera_id"], []).append(entry)
        self.assertEqual({c: [e["control_step"] for e in rows] for c, rows in by_camera.items()},
                         {"camera.head": steps, "camera.left_wrist": steps})
        bad = by_camera["camera.left_wrist"][2]
        self.assertEqual((bad["frame_index"], bad["status"]), (2, "error"))
        self.assertIn("camera placed", bad["reason"])

    def test_fps_must_divide_control_rate(self):
        graph = {"cameras": _cameras({"nodes": [{"node_id": "robot.r", "semantic_tag": "robot"}]}),
                 "nodes": [{"node_id": "robot.r", "semantic_tag": "robot"}]}
        ref = {"kind": "x", "sha256": "a" * 64, "media_type": "application/json"}
        with self.assertRaisesRegex(IRError, "dividing 120"):
            plan.build_spec(render=RENDER, scene_graph=graph, scene_graph_ref=ref, episode_ref=ref,
                            config=json.loads(VARIANTS.read_text()), fps=7)


class RotationReadbackTest(unittest.TestCase):
    def test_quaternion_angle_treats_q_and_minus_q_as_the_same_rotation(self):
        q = [0.0, 0.0, 0.3826834, 0.9238795]  # 45 deg about z
        self.assertAlmostEqual(plan.quat_angle(q, [-v for v in q]), 0.0, places=6)
        self.assertAlmostEqual(plan.quat_angle(q, [0.0, 0.0, 0.0, 1.0]), 0.7853982, places=5)


if __name__ == "__main__":
    unittest.main()


def test_render_failure_exits_through_the_kit_context():
    # launch_simulation 只把块内 SystemExit 的状态交给 launcher.close；块内 return 1 会让进程以 0 退出
    import contextlib
    import inspect
    tool = _tool()
    closed = []

    @contextlib.contextmanager
    def launch_simulation():  # 与 Isaac Lab 相同：只认块内的 SystemExit
        code = 0
        try:
            yield
        except SystemExit as exc:
            code = exc.code
            raise
        finally:
            closed.append(code)

    for finish, expected in ((0, 0), (1, 1)):
        try:
            with launch_simulation():
                result = tool._exit_inside_kit(finish)
        except SystemExit as exc:
            result = exc.code
        assert result == expected and closed[-1] == expected
    block = inspect.getsource(tool.render)
    assert "return _exit_inside_kit(_finish(" in block[block.index("with launch_simulation("):]
