"""Small CPU same-source fixtures; never RTX/physical/end-to-end qualification."""
from copy import deepcopy
from io import BytesIO
import json

import numpy as np
from PIL import Image
import pytest

from b_contract_fixtures import SETUP, state
from datafarm.adapters.render.isaac.journal_recovery import recover_observation_capture
from datafarm.adapters.render.isaac.online_capture import entity_prim_paths
from datafarm.kernel.artifacts import ArtifactDocument, ArtifactRef, IRKind
from datafarm.kernel.io import sha256_file, sha256_json
from datafarm.kernel.store import ArtifactStore
from datafarm.render.terminal_capture import terminal_event
from datafarm.task.observation_quality import evaluate_observation_quality
from test_observation_quality import fixture as quality_fixture


def fixture(tmp_path, *, views=1, mounted=False, terminal=5):
    store = ArtifactStore(tmp_path / "store")
    journal = tmp_path / "original"
    journal.mkdir()
    k = {"width": 4, "height": 4, "fx": 3., "fy": 3., "cx": 2., "cy": 2.}
    transform = {"frame_id": "world", "position_m": [0., 0., 1.], "quaternion_xyzw": [0., 0., 0., 1.]}
    graph = {"nodes": [{"node_id": node, "semantic_tag": "task_object"} for node in SETUP["node_ids"]],
             "frames": [], "cameras": []}
    view_rows = []
    for vi in range(views):
        if mounted:
            graph["cameras"].append({"camera_id": f"camera.{vi}", "kind": "physical", "mount": "robot",
                "link": None, "fps": 30, "intrinsics": k, "offset": transform,
                "optical_frame": {"convention": "opencv"}})
            view_rows.append({"view_id": f"view.{vi}", "kind": "physical", "camera_id": f"camera.{vi}", "fps": 30})
        else:
            view_rows.append({"view_id": f"view.{vi}", "kind": "virtual", "pose": transform, "intrinsics": k, "fps": 30})
    sr = store.put_json("ir.scene-graph", graph).to_dict()
    setup = deepcopy(SETUP)
    setup.update(scene_ref=sr, control_dt_s=1 / 120,
                 task_ref=store.put_json("task-ir", {"task_id": "task.a"}).to_dict())
    states = [state(i) for i in range(terminal + 1)]
    for i, s in enumerate(states):
        s["time_s"] = i / 120
        s["robot"]["q"] = [i * .1]
        s["robot"]["dq"] = [12. if i else 0.]
        s["entities"]["robot"]["joints"] = [{"name": "joint", "type": "revolute", "unit": "rad",
                                               "q": i * .1, "dq": 12. if i else 0.}]
    ep = {"profile": "measured-scene-episode/1", "setup": setup, "state_trace": states,
          "actions": [{"control_step": i, "application": "actuator_readback", "requested_joint_targets": {"joint": .1},
                       "applied_joint_targets": {"joint": .1}} for i in range(terminal)],
          "events": [], "contacts": [s["contacts"] for s in states], "frame_map": [],
          "replay": {"state_playback": "unverified", "action_replay": "unverified"}, "judgement": "unverified",
          "termination": {"trace_complete": True, "status": "failed", "reason_code": "SYNTHETIC_FAILURE"}}
    ep["termination"]["event"] = terminal_event(ep)
    er = store.put_document(ArtifactDocument(kind=IRKind.EPISODE, artifact_id="episode.a",
        created_at="2026-12-10T00:00:00Z", producer="synthetic-fixture", predecessors=(), evidence=(), payload=ep)).to_dict()
    spec = {"schema": "datafarm.render-spec/1", "engine": "isaac_rtx", "episode": er, "scene_graph": sr,
            "views": view_rows, "materials": [], "lights": [{"light_id": "light.raw", "type": "dome",
                "intensity": 1000., "color_temperature": 6500.}],
            "variants": [{"variant_id": f"raw.{vi}", "view": v["view_id"], "material_set": [],
                          "light_set": ["light.raw"]} for vi, v in enumerate(view_rows)],
            "output": {"format": "mp4", "codec": "h264", "crf": 18}}
    buf = BytesIO()
    Image.new("RGB", (4, 4), (120, 60, 20)).save(buf, format="PNG")
    rgb = store.put_bytes("render.rgb", buf.getvalue(), media_type="image/png").to_dict()
    labels = np.zeros((4, 4), dtype=np.uint32)
    labels[0, :2], labels[1, :2] = 1, 2
    buf = BytesIO()
    np.save(buf, labels, allow_pickle=False)
    seg = store.put_bytes("render.instance-labels", buf.getvalue(), media_type="application/x-npy").to_dict()
    paths = entity_prim_paths(graph)
    info = {"idToLabels": {"0": "BACKGROUND", "1": paths["robot"], "2": paths["object.a"]}}
    info_ref = store.put_bytes("render.native-segmentation-info", json.dumps(info).encode(),
        media_type="application/vnd.datafarm.native-renderer-info+json").to_dict()
    mapping = {"labels": [{"object_id": 1, "entity_id": "robot"}, {"object_id": 2, "entity_id": "object.a"}],
               "background_ids": [0], "reliable": True, "reason_codes": []}
    steps = list(range(0, terminal + 1, 4))
    for vi in range(views):
        for index, step in enumerate(steps + [terminal]):
            row = {"frame_index": index, "control_step": step, "time_s": states[step]["time_s"],
                   "state_sha256": sha256_json(states[step]), "rgb_ref": rgb, "T_world_camera": transform,
                   "native_info": info_ref, "native_mapping": mapping, "segmentation": {"ref": seg}}
            is_terminal = index == len(steps)
            row["event_kind"] = "terminal" if is_terminal else "periodic"
            suffix = "-terminal" if is_terminal else ""
            (journal / f"frame-{vi}-{step}{suffix}.json").write_text(json.dumps(row), encoding="utf-8")
    provenance = {"episode_ref": er, "scene_ref": sr, "render_spec_sha256": sha256_json(spec),
                  "source_sha256": setup["source_sha256"], "journal_sha256": {},
                  "cameras": [{"camera_id": f"camera.{vi}" if mounted else f"virtual:view.{vi}",
                               "view_id": f"view.{vi}", "variant_id": f"raw.{vi}"} for vi in range(views)]}
    # Use the renderer's defined virtual namespace, not a fixture assumption.
    from datafarm.render.plan import stream_camera_id
    for binding in provenance["cameras"]:
        binding["camera_id"] = stream_camera_id(spec, binding["view_id"])
    args = dict(store=store, episode_ref=er, graph=graph, scene_ref=sr, spec=spec,
                journal_dir=journal, output_dir=tmp_path / "recovered", original_run="original.rtx.c6",
                source_provenance=provenance)
    if mounted:
        args["descriptor"] = {"joints": []}
        provenance["descriptor_sha256"] = sha256_json(args["descriptor"])
    pin(args)
    return args


def pin(args):
    """Fixture-only original evidence construction; NOT a production re-pin recipe."""
    args["source_provenance"]["journal_sha256"] = {
        p.name: sha256_file(p) for p in args["journal_dir"].glob("frame-*.json")}


def change(args, mutate, *, name="frame-0-4.json", repin=True):
    p = args["journal_dir"] / name
    row = json.loads(p.read_text())
    mutate(row)
    p.write_text(json.dumps(row), encoding="utf-8")
    if repin:
        pin(args)


def load(args, ref):
    return args["store"].load(ArtifactRef.from_dict(ref))


def test_raw_recovery_preserves_sources_and_standard_quality(tmp_path):
    args = fixture(tmp_path, views=2)
    before = {p.name: p.read_bytes() for p in args["journal_dir"].iterdir()}
    original_episode = args["store"].load_bytes(ArtifactRef.from_dict(args["episode_ref"]))
    for view in args["spec"]["views"]:
        view["sync_group"] = "original.sync"
    args["source_provenance"]["render_spec_sha256"] = sha256_json(args["spec"])
    original_spec = deepcopy(args["spec"])
    result = recover_observation_capture(**args)
    capture = load(args, result["capture_ref"])
    assert capture["schema"] == "datafarm.observation-capture/1"
    assert capture["capture_code_sha256"] is None
    assert capture["renderer_settings"] is capture["renderer_config_readback"] is None
    assert capture["recovery"]["original_capture_code"]["status"] == "unknown"
    assert result["dataset_admission"] == "unverified"
    assert not any(k in result for k in ("render_manifest", "video", "render_spec"))
    assert args["spec"] == original_spec
    assert args["store"].load_bytes(ArtifactRef.from_dict(args["episode_ref"])) == original_episode
    assert {p.name: p.read_bytes() for p in args["journal_dir"].iterdir()} == before
    assert list(p.name for p in args["output_dir"].iterdir()) == ["capture-refs.json"]
    for camera in capture["cameras"]:
        assert camera["sync_group"] == "original.sync"
        assert [f["control_step"] for f in camera["frames"]] == [0, 4]
        ext = load(args, camera["extrinsics_ref"])
        assert len(ext["frames"]) == 2
        assert camera["terminal_frame"]["control_step"] == 5
        for row, extrinsic in zip(camera["frames"], ext["frames"], strict=True):
            original = json.loads(before[f"frame-{capture['cameras'].index(camera)}-{row['control_step']}.json"])
            assert row["rgb_ref"] == original["rgb_ref"]
            assert row["segmentation"]["ref"] == original["segmentation"]["ref"]
            assert extrinsic["T_world_camera"] == original["T_world_camera"]
            mapping = load(args, row["segmentation"]["mapping_ref"])
            assert mapping["episode_ref"] == args["episode_ref"]
            assert mapping["native_info"] == original["native_info"]
    # Standard quality executed separately, with unchanged quality thresholds.
    fixture_store, _, quality, _ = quality_fixture(tmp_path / "quality", cameras=2, stride=4)
    for path in fixture_store.root.rglob("*.json"):
        target = args["store"].root / path.relative_to(fixture_store.root)
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(path.read_bytes())
    quality["task_ref"] = load(args, args["episode_ref"])["payload"]["setup"]["task_ref"]
    for declared, camera in zip(quality["cameras"], capture["cameras"], strict=True):
        declared.update({k: camera[k] for k in ("camera_id", "view_id", "variant_id", "sync_group")})
    sr = args["store"].put_json("task-quality-spec", quality).to_dict()
    receipt = evaluate_observation_quality(args["store"], args["episode_ref"], sr, result["capture_ref"])
    assert all(c["alignment"]["status"] == "pass" for c in receipt["camera_statistics"])
    assert all(c["status"] == "pass" for c in receipt["per_camera_eligibility"])
    # Recovery does not waive missing progress/motion in this intentionally static task fixture.
    assert receipt["rgb_eligibility"]["status"] == "fail"
    assert "NO_TASK_PROGRESS" in receipt["reason_codes"]


@pytest.mark.parametrize("case,reason", [
    ("missing_terminal", "coverage"), ("gap", "coverage"), ("duplicate_clock", "duplicate clock"),
    ("index", "frame index"), ("pixel_hash", "artifact hash"), ("time", "time/state"),
    ("state_hash", "time/state"), ("extrinsic", "extrinsic differs"), ("binding", "foreign journal binding"),
    ("native_mapping", "native mapping integrity"), ("changed_journal", "journal hash"),
    ("foreign", "foreign journal"), ("tail", "terminal/tail"), ("rgb_shape", "RGB raw shape"),
    ("seg_ids", "native mapping integrity"), ("native_info", "native mapping integrity"),
])
def test_reject_before_publication(tmp_path, case, reason):
    args = fixture(tmp_path)
    if case in ("missing_terminal", "gap"):
        (args["journal_dir"] / ("frame-0-5-terminal.json" if case == "missing_terminal" else "frame-0-4.json")).unlink()
    elif case == "foreign":
        (args["journal_dir"] / "frame-1-0.json").write_text("{}")
    elif case == "tail":
        (args["journal_dir"] / "frame-0-6.json").write_text("{}")
    elif case == "pixel_hash":
        row = json.loads((args["journal_dir"] / "frame-0-4.json").read_text())
        ref = row["rgb_ref"]
        p = args["store"].root / "sha256" / ref["sha256"][:2] / (ref["sha256"] + ".blob")
        p.write_bytes(b"changed ORIGINAL pixel bytes")
    elif case == "rgb_shape":
        buf = BytesIO(); Image.new("RGB", (3, 4)).save(buf, format="PNG")
        ref = args["store"].put_bytes("render.rgb", buf.getvalue(), media_type="image/png").to_dict()
        change(args, lambda r: r.update(rgb_ref=ref))
    elif case == "seg_ids":
        buf = BytesIO(); np.save(buf, np.full((4, 4), 99, dtype=np.uint32), allow_pickle=False)
        ref = args["store"].put_bytes("render.instance-labels", buf.getvalue(), media_type="application/x-npy").to_dict()
        change(args, lambda r: r["segmentation"].update(ref=ref))
    elif case == "native_info":
        ref = args["store"].put_bytes("render.native-segmentation-info", b'{"idToLabels":{"0":"BACKGROUND"}}',
            media_type="application/vnd.datafarm.native-renderer-info+json").to_dict()
        change(args, lambda r: r.update(native_info=ref))
    else:
        mutations = {
            "duplicate_clock": lambda r: r.update(control_step=0), "index": lambda r: r.update(frame_index=0),
            "time": lambda r: r.update(time_s=.2), "state_hash": lambda r: r.update(state_sha256="f" * 64),
            "extrinsic": lambda r: r["T_world_camera"]["position_m"].__setitem__(0, .1),
            "binding": lambda r: r.update(view_id="foreign"),
            "native_mapping": lambda r: r["native_mapping"]["labels"][0].update(entity_id="object.a"),
            "changed_journal": lambda r: r.update(time_s=.3)}
        change(args, mutations[case], repin=case != "changed_journal")
    with pytest.raises(ValueError, match=reason):
        recover_observation_capture(**args)
    assert not args["output_dir"].exists()
    assert not list(args["store"].root.rglob("capture-refs.json"))


@pytest.mark.parametrize("case", ["spec", "scene", "source", "camera", "journal_pin"])
def test_original_source_bindings_required(tmp_path, case):
    args = fixture(tmp_path)
    p = args["source_provenance"]
    if case == "spec":
        args["spec"]["output"]["crf"] = 20
    elif case == "scene":
        args["graph"]["nodes"][0]["semantic_tag"] = "changed"
    elif case == "source":
        p["source_sha256"]["host"] = "f" * 64
    elif case == "camera":
        p["cameras"][0]["variant_id"] = "replacement"
    else:
        p.pop("journal_sha256")
    with pytest.raises(ValueError):
        recover_observation_capture(**args)
    assert not args["output_dir"].exists()


def test_mounted_descriptor_is_required_and_pinned(tmp_path):
    args = fixture(tmp_path, mounted=True)
    descriptor = args.pop("descriptor")
    with pytest.raises(ValueError, match="require original descriptor"):
        recover_observation_capture(**args)
    args["descriptor"] = {"joints": [{"changed": True}]}
    with pytest.raises(ValueError, match="descriptor binding"):
        recover_observation_capture(**args)
    args["descriptor"] = descriptor
    assert recover_observation_capture(**args)["dataset_admission"] == "unverified"


@pytest.mark.parametrize("limit,value", [("max_frames", 2), ("max_steps", 2), ("max_bytes", 100),
                                         ("max_journal_bytes", 20), ("max_frames", True)])
def test_explicit_bounds(tmp_path, limit, value):
    args = fixture(tmp_path)
    with pytest.raises(ValueError, match="budget|limits"):
        recover_observation_capture(**args, **{limit: value})
    assert not args["output_dir"].exists()


def test_fresh_output_and_no_journal_writes(tmp_path):
    args = fixture(tmp_path)
    args["output_dir"].mkdir()
    with pytest.raises(FileExistsError):
        recover_observation_capture(**args)
    args["output_dir"] = args["journal_dir"] / "recovered"
    with pytest.raises(ValueError, match="separate"):
        recover_observation_capture(**args)


def test_duplicate_json_and_noncanonical_filename(tmp_path):
    args = fixture(tmp_path)
    p = args["journal_dir"] / "frame-0-4.json"
    p.write_text(p.read_text().replace('"frame_index": 1', '"frame_index": 1, "frame_index": 1'))
    pin(args)
    with pytest.raises(ValueError, match="duplicate JSON"):
        recover_observation_capture(**args)
    (args["journal_dir"] / "frame-00-4.json").write_bytes(p.read_bytes())
    with pytest.raises(ValueError, match="duplicate journal filename"):
        recover_observation_capture(**args)


def test_full_episode_validation_not_sampled_only(tmp_path):
    args = fixture(tmp_path)
    doc = load(args, args["episode_ref"])
    doc["payload"]["actions"][1]["application"] = "unmeasured"
    er = args["store"].put_json("episode-ir", doc).to_dict()
    args["episode_ref"] = args["spec"]["episode"] = args["source_provenance"]["episode_ref"] = er
    args["source_provenance"]["render_spec_sha256"] = sha256_json(args["spec"])
    with pytest.raises(ValueError, match="unmeasured actuator"):
        recover_observation_capture(**args)


def test_sealed_terminal_event_is_not_repaired(tmp_path):
    args = fixture(tmp_path)
    doc = load(args, args["episode_ref"])
    doc["payload"]["termination"]["event"]["control_step"] = 4
    er = args["store"].put_json("episode-ir", doc).to_dict()
    args["episode_ref"] = args["spec"]["episode"] = args["source_provenance"]["episode_ref"] = er
    args["source_provenance"]["render_spec_sha256"] = sha256_json(args["spec"])
    with pytest.raises(ValueError, match="terminal event differs"):
        recover_observation_capture(**args)


def test_historical_template_requires_explicit_predecessor_and_derives_separate_spec(tmp_path):
    args = fixture(tmp_path)
    original = deepcopy(args["spec"])
    predecessor_document = load(args, args["episode_ref"])
    predecessor_document["artifact_id"] = "episode.predecessor"
    predecessor = args["store"].put_json("episode-ir", predecessor_document).to_dict()
    args["spec"]["episode"] = predecessor
    original = deepcopy(args["spec"])
    args["source_provenance"]["original_render_spec_sha256"] = sha256_json(original)
    args["source_provenance"].pop("render_spec_sha256")
    with pytest.raises(ValueError, match="explicit original episode predecessor"):
        recover_observation_capture(**args)
    args["source_provenance"]["original_spec_episode_ref"] = predecessor
    result = recover_observation_capture(**args)
    derived = load(args, result["recovery_render_spec_ref"])
    assert args["spec"] == original
    assert derived["episode"] == args["episode_ref"]
    assert derived["scene_graph"] == original["scene_graph"]
    assert derived["recovery"]["original_spec_episode_ref"] == predecessor
    assert derived["recovery"]["binding_only_not_capture_finish"] is True
    assert load(args, result["capture_ref"])["capture_code_sha256"] is None


@pytest.mark.parametrize("dependency", ["rgb_ref", "segmentation", "native_info", "scene_ref", "episode_ref"])
def test_original_artifacts_rehashed_after_final_journal_check(tmp_path, monkeypatch, dependency):
    from datafarm.adapters.render.isaac import journal_recovery as recovery
    args = fixture(tmp_path)
    row = json.loads((args["journal_dir"] / "frame-0-0.json").read_text())
    ref = args[dependency] if dependency in ("scene_ref", "episode_ref") else row[dependency]
    if dependency == "segmentation":
        ref = ref["ref"]
    suffix = ".json" if ref["media_type"] == "application/json" else ".blob"
    path = args["store"].root / "sha256" / ref["sha256"][:2] / (ref["sha256"] + suffix)
    original_hash = recovery.sha256_file
    mutated = []

    def mutate_at_final_check(target):
        digest = original_hash(target)
        if Path(target).name.startswith("frame-") and not mutated:
            raw = path.read_bytes()
            path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])  # Same size, changed bytes.
            mutated.append(True)
        return digest

    from pathlib import Path
    monkeypatch.setattr(recovery, "sha256_file", mutate_at_final_check)
    with pytest.raises(ValueError, match="original artifact.*changed"):
        recover_observation_capture(**args)
    assert mutated
    assert not args["output_dir"].exists()


@pytest.mark.parametrize("token", ["1e999", "-1e999", "NaN", "Infinity"])
def test_native_info_rejects_nested_nonfinite_metadata(tmp_path, token):
    args = fixture(tmp_path)
    row = json.loads((args["journal_dir"] / "frame-0-4.json").read_text())
    raw = args["store"].load_bytes(ArtifactRef.from_dict(row["native_info"]))
    # Hash-valid extra metadata must not escape numeric validation just because
    # native_mapping only uses idToLabels.
    raw = raw[:-1] + b', "extra": {"nested": [' + token.encode() + b']}}'
    ref = args["store"].put_bytes("render.native-segmentation-info", raw,
        media_type="application/vnd.datafarm.native-renderer-info+json").to_dict()
    change(args, lambda r: r.update(native_info=ref))
    with pytest.raises(ValueError, match="nonfinite JSON"):
        recover_observation_capture(**args)
    assert not args["output_dir"].exists()


def test_journal_rejects_float_overflow_extra_metadata(tmp_path):
    args = fixture(tmp_path)
    path = args["journal_dir"] / "frame-0-4.json"
    raw = path.read_bytes()
    path.write_bytes(raw[:-1] + b', "extra": [1e999]}')
    pin(args)
    with pytest.raises(ValueError, match="nonfinite JSON numeric overflow"):
        recover_observation_capture(**args)
    assert not args["output_dir"].exists()


def historical(args, kind):
    if kind == "episode-ir":
        document = load(args, args["episode_ref"])
        document["artifact_id"] = "episode.predecessor"
        predecessor = args["store"].put_json(kind, document).to_dict()
    else:
        predecessor = args["store"].put_document(ArtifactDocument(
            kind=IRKind.TASK, artifact_id="task.predecessor", created_at="2026-12-10T00:00:00Z",
            producer="synthetic-fixture", predecessors=(), evidence=(), payload={
                "demand": "fixture", "roles": [], "stage_graph": [], "predicates": [],
                "forbidden_shortcuts": [], "skill_evidence": []})).to_dict()
    args["spec"]["episode"] = predecessor
    args["source_provenance"].update(original_spec_episode_ref=predecessor,
                                    render_spec_sha256=sha256_json(args["spec"]))
    return predecessor


@pytest.mark.parametrize("kind", ["task-ir", "episode-ir"])
@pytest.mark.parametrize("damage", ["none", "missing", "corrupt"])
def test_predecessor_must_be_real_hash_verified_artifact(tmp_path, kind, damage):
    args = fixture(tmp_path)
    predecessor = historical(args, kind)
    path = args["store"].root / "sha256" / predecessor["sha256"][:2] / (predecessor["sha256"] + ".json")
    if damage == "missing":
        path.unlink()
    elif damage == "corrupt":
        raw = path.read_bytes()
        path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
    if damage == "none":
        result = recover_observation_capture(**args)
        assert load(args, result["recovery_render_spec_ref"])["recovery"]["original_spec_episode_ref"] == predecessor
    else:
        with pytest.raises((ValueError, RuntimeError), match="lineage artifact|digest mismatch"):
            recover_observation_capture(**args)
        assert not args["output_dir"].exists()


def test_predecessor_rehashed_after_final_journal_check(tmp_path, monkeypatch):
    from datafarm.adapters.render.isaac import journal_recovery as recovery
    args = fixture(tmp_path)
    ref = historical(args, "task-ir")
    path = args["store"].root / "sha256" / ref["sha256"][:2] / (ref["sha256"] + ".json")
    original_hash = recovery.sha256_file
    mutated = []

    def mutate(target):
        digest = original_hash(target)
        if str(target).endswith("frame-0-0.json") and not mutated:
            raw = path.read_bytes()
            path.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
            mutated.append(True)
        return digest

    monkeypatch.setattr(recovery, "sha256_file", mutate)
    with pytest.raises(ValueError, match="original artifact.*changed"):
        recover_observation_capture(**args)
    assert mutated and not args["output_dir"].exists()
