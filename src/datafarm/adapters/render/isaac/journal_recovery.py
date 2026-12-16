"""Bounded CPU recovery of ORIGINAL online-capture journals, not recapture.

``source_provenance`` is an explicit caller-supplied original-source pin with
``episode_ref``, ``scene_ref``, ``original_render_spec_sha256`` (or legacy
``render_spec_sha256``), ``source_sha256`` (the
Episode setup pin), ``journal_sha256`` (exact filename -> raw file digest), and
``cameras`` (ordered camera_id/view_id/variant_id bindings). Mounted physical
cameras additionally require a descriptor and its ``descriptor_sha256`` pin.
Episode JSON parser policy is owned by ArtifactStore; journals/native info
reject duplicate keys, nonfinite constants and float overflow explicitly. These pins must come from the original run evidence, NOT be manufactured from
replacement journals. Hash consistency cannot authenticate that evidence's
origin: callers/reviewers retain that responsibility. Legacy journals have no
run/view identity of their own, so recovery without these pins is a blocker.

Only capture/calibration/mapping artifacts are published. Original raw refs,
Episode, RenderSpec, schema and source pins remain unchanged. No renderer is
imported or invoked, no pixels are synthesized/re-encoded, no RenderManifest,
video, admission or success certificate is produced. Standard independent
observation quality and export remain downstream and are NOT waived here.
Resource limits bound source bytes/steps/frames, not peak Python memory: the
public full Episode validator currently returns a detached deepcopy.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re

import numpy as np
from PIL import Image

from datafarm.adapters.render.isaac.online_capture import (
    MAPPING_SCHEMA, SCHEMA, entity_prim_paths, measured_camera_world,
    native_labels, native_mapping, validate_capture_spec, registry_mapping_info,
    REGISTRY_KIND, REGISTRY_MEDIA, MAX_METADATA_BYTES,
)
from datafarm.expert.episode import validate_episode
from datafarm.ir.common import pose
from datafarm.kernel.artifacts import ArtifactRef, IRKind
from datafarm.kernel.io import atomic_write_json, sha256_file, sha256_json
from datafarm.kernel.schema import validate_ref
from datafarm.render import plan

RECOVERY_SCHEMA = "datafarm.journal-recovery/1"
_CLOCK_KEYS = ("frame_index", "control_step", "time_s", "state_sha256")
_BINDING_KEYS = ("camera_id", "view_id", "variant_id")


def _need(ok, message):
    if not ok:
        raise ValueError(message)


def _pairs(items):
    result = {}
    for key, value in items:
        _need(key not in result, "duplicate JSON key in original journal/source")
        result[key] = value
    return result


def _json(raw):
    def invalid(value):
        raise ValueError(f"nonfinite JSON constant: {value}")
    def finite_float(token):
        value = float(token)
        _need(math.isfinite(value), "nonfinite JSON numeric overflow")
        return value
    value = json.loads(raw, object_pairs_hook=_pairs, parse_constant=invalid,
                       parse_float=finite_float)
    _need(isinstance(value, dict), "source JSON must be an object")
    return value


def recover_observation_capture(*, store, episode_ref, graph, scene_ref, spec,
                                journal_dir, output_dir, original_run,
                                source_provenance, descriptor=None,
                                max_frames=10000, max_steps=100000,
                                max_bytes=1073741824, max_journal_bytes=1048576):
    """Validate all inputs before publishing; return standard ``capture_ref``.

    ``output_dir`` must not exist (including an empty directory). It must be
    outside the read-only journal tree and artifact store. A failed publication
    may leave immutable derived artifacts/a fresh partial output; never retry
    into that directory or overwrite original evidence. There is no automatic
    retry, cleanup, encoder finishing, source rebinding or terminal invention.
    A historical ``spec.episode`` is accepted only with explicit
    ``source_provenance.original_spec_episode_ref`` equal to that predecessor.
    It is retained in recovery provenance; a separately labelled derived spec
    binds the sealed Episode without mutating the original or claiming finish.
    The predecessor must be a readable, hash-verified task-ir or episode-ir
    artifact, not a fabricated digest. Every consumed artifact and journal is
    stream-rehashed before publication, with size/metadata checks around each
    artifact read. These sequential checks are not an atomic filesystem snapshot:
    external writers can still race after a check or spoof metadata. Original
    evidence must remain immutable through downstream quality/export. The final
    rehash is a separate bounded pass over at most the consumed source bytes;
    max_bytes accounts for the initial reads, not cumulative two-pass I/O.
    """
    for limit in (max_frames, max_steps, max_bytes, max_journal_bytes):
        _need(type(limit) is int and limit > 0, "positive explicit recovery limits required")
    er = episode_ref.to_dict() if isinstance(episode_ref, ArtifactRef) else deepcopy(episode_ref)
    sr = scene_ref.to_dict() if isinstance(scene_ref, ArtifactRef) else deepcopy(scene_ref)
    validate_ref(er, "episode_ref")
    validate_ref(sr, "scene_ref")
    _need(er["kind"] == IRKind.EPISODE.value and sr["kind"] == "ir.scene-graph",
          "sealed Episode and source scene reference kinds required")
    _need(isinstance(original_run, str) and bool(original_run.strip()), "original_run required")
    provenance = deepcopy(source_provenance)
    _need(isinstance(provenance, dict), "original source provenance required")
    original_spec_hash = sha256_json(spec)
    spec_pin = provenance.get("original_render_spec_sha256", provenance.get("render_spec_sha256"))
    _need(provenance.get("episode_ref") == er and provenance.get("scene_ref") == sr
          and spec_pin == original_spec_hash, "original binding mismatch")
    _need("render_spec_sha256" not in provenance or provenance["render_spec_sha256"] == original_spec_hash,
          "conflicting original RenderSpec pins")
    _need(spec.get("scene_graph") == sr, "RenderSpec scene binding mismatch")
    predecessor = spec.get("episode")
    validate_ref(predecessor, "original RenderSpec episode predecessor")
    rebound = predecessor != er
    _need(not rebound or provenance.get("original_spec_episode_ref") == predecessor,
          "historical RenderSpec requires explicit original episode predecessor provenance")
    source = Path(journal_dir).resolve(strict=True)
    output = Path(output_dir).absolute()
    _need(source.is_dir(), "journal_dir must be a directory")
    if output.exists() or output.is_symlink():
        raise FileExistsError("FRESH output_dir required")
    output = output.resolve()
    root = Path(store.root).resolve()
    _need(not output.is_relative_to(source) and not source.is_relative_to(output)
          and not output.is_relative_to(root) and not root.is_relative_to(output),
          "output must be separate from original journals/store")
    used = 0
    consumed_artifacts = {}

    def read_file(path, cap):
        nonlocal used
        _need(not path.is_symlink() and path.is_file(), "source must be a regular non-symlink file")
        size = path.stat().st_size
        _need(size <= cap and used + size <= max_bytes, "recovery byte budget exhausted")
        with path.open("rb") as handle:
            raw = handle.read(min(cap, max_bytes - used) + 1)
        _need(len(raw) == size and used + len(raw) <= max_bytes, "source changed or byte budget exhausted")
        used += len(raw)
        return raw

    def artifact(reference, *, kind=None, media=None, cap=None):
        validate_ref(reference, "original raw reference")
        r = ArtifactRef.from_dict(reference)
        _need((kind is None or r.kind == kind) and (media is None or r.media_type == media),
              "changed raw reference kind/media")
        suffix = ".json" if r.media_type == "application/json" else ".blob"
        path = root / "sha256" / r.sha256[:2] / (r.sha256 + suffix)
        _need(path.resolve().is_relative_to(root), "foreign artifact path")
        raw = read_file(path, min(max_bytes, cap) if cap is not None else max_bytes)
        _need(hashlib.sha256(raw).hexdigest() == r.sha256, "original artifact hash mismatch")
        consumed_artifacts[path] = (r.sha256, len(raw))
        return raw

    # Large Episode decoding belongs to the store's verified parser. Account for
    # bytes before loading; do not retain an additional multi-GB byte buffer here.
    # The store owns digest/envelope verification (including its parser policy).
    def stored_json(reference):
        nonlocal used
        r = ArtifactRef.from_dict(reference)
        _need(r.media_type == "application/json", "stored lineage must be JSON")
        path = root / "sha256" / r.sha256[:2] / (r.sha256 + ".json")
        _need(not path.is_symlink() and path.is_file()
              and path.resolve().is_relative_to(root), "regular source lineage artifact required")
        size = path.stat().st_size
        _need(used + size <= max_bytes, "recovery byte budget exhausted")
        used += size
        document = store.load(r)
        _need(path.stat().st_size == size, "source lineage changed during load")
        consumed_artifacts[path] = (r.sha256, size)
        return document

    document = stored_json(er)
    if rebound:
        _need(predecessor["kind"] in ("task-ir", "episode-ir"),
              "original predecessor must be task-ir or episode-ir")
        stored_json(predecessor)
    _need(document["schema"] == "datafarm.episode-ir", "source is not an Episode")
    episode = document["payload"]
    _need(len(episode["state_trace"]) <= max_steps, "recovery step budget exhausted")
    validate_episode(episode)
    _need(episode["termination"]["trace_complete"] is True, "unsealed or partial Episode")
    _need(episode["setup"]["scene_ref"] == sr, "Episode scene binding mismatch")
    _need(provenance.get("source_sha256") == episode["setup"]["source_sha256"], "original source pin mismatch")
    _need(math.isclose(episode["setup"]["control_dt_s"], 1 / 120, rel_tol=0, abs_tol=1e-12),
          "online capture requires original 120Hz source clock")
    _need(_json(artifact(sr, media="application/json")) == graph, "graph differs from original scene ref")
    _need(set(episode["setup"]["node_ids"]) == {n["node_id"] for n in graph["nodes"]},
          "Episode scene entity binding mismatch")
    validate_capture_spec(spec, graph)
    bindings = [{"camera_id": plan.stream_camera_id(spec, v["view_id"]), "view_id": v["view_id"],
                 "variant_id": next(x["variant_id"] for x in spec["variants"] if x["view"] == v["view_id"])}
                for v in spec["views"]]
    _need(provenance.get("cameras") == bindings, "original camera/view/variant binding mismatch")
    mounted = any(v["kind"] == "physical" and next(c for c in graph["cameras"]
                  if c["camera_id"] == v["camera_id"])["mount"] in episode["setup"]["node_ids"]
                  for v in spec["views"])
    _need(not mounted or descriptor is not None, "mounted cameras require original descriptor")
    if descriptor is not None:
        _need(provenance.get("descriptor_sha256") == sha256_json(descriptor), "original descriptor binding mismatch")
    paths = entity_prim_paths(graph)
    n = len(episode["actions"])
    expected = [list(range(0, n + 1, 120 // v["fps"])) for v in spec["views"]]
    _need(sum(map(len, expected)) + len(bindings) <= max_frames, "recovery frame budget exhausted")
    pins = provenance.get("journal_sha256")
    _need(isinstance(pins, dict) and bool(pins), "original journal hash pins required; legacy identity is not self-authenticating")
    files = {}
    for path in source.iterdir():
        # Encoder MP4s and non-frame diagnostics are ignored, never consumed/certified.
        if not path.name.startswith("frame-"):
            continue
        _need(len(files) < max_frames, "recovery frame budget exhausted")
        match = re.fullmatch(r"frame-(0|[1-9][0-9]*)-(0|[1-9][0-9]*)(-terminal)?\.json", path.name)
        _need(match is not None, "foreign or duplicate journal filename")
        key = (int(match[1]), int(match[2]), bool(match[3]))
        _need(key[0] < len(bindings) and (key[1] == n if key[2] else key[1] in expected[key[0]]), "foreign journal or unexpected terminal/tail step")
        files[path.name] = (path, key)
    names = {f"frame-{vi}-{step}.json" for vi, steps in enumerate(expected) for step in steps}
    names.update(f"frame-{vi}-{n}-terminal.json" for vi in range(len(bindings)))
    _need(set(files) == names == set(pins), "journal coverage mismatch: gap, missing terminal, foreign journal or changed pins")
    rows = [[] for _ in bindings]
    terminals = {}
    journal_hashes = {}
    for name, (path, (vi, step, terminal)) in sorted(files.items(), key=lambda item: item[1][1]):
        raw = read_file(path, max_journal_bytes)
        digest = hashlib.sha256(raw).hexdigest()
        _need(pins[name] == digest, "original journal hash mismatch")
        journal_hashes[name] = digest
        row = _json(raw)
        index = len(expected[vi]) if terminal else len(rows[vi])
        _need(row.get("event_kind") == ("terminal" if terminal else "periodic"),
              "journal event kind/filename mismatch")
        _need(type(row.get("control_step")) is int and row["control_step"] == step
              and type(row.get("frame_index")) is int and row["frame_index"] == index,
              "duplicate clock or frame index/filename mismatch")
        state = episode["state_trace"][step]
        _need(type(row.get("time_s")) in (int, float) and math.isfinite(row["time_s"])
              and row["time_s"] == state["time_s"] and row.get("state_sha256") == sha256_json(state),
              "journal time/state hash mismatch")
        for key, value in {**bindings[vi], "episode_ref": er, "scene_ref": sr}.items():
            _need(key not in row or row[key] == value, "foreign journal binding")
        k = plan.view_intrinsics(spec, graph, bindings[vi]["view_id"])
        rgb = artifact(row["rgb_ref"], kind="render.rgb", media="image/png")
        with Image.open(BytesIO(rgb)) as image:
            _need(image.format == "PNG" and image.mode == "RGB" and image.size == (k["width"], k["height"]),
                  "RGB raw shape/dtype mismatch")
            image.load()
            pixels = np.asarray(image)
            _need(pixels.shape == (k["height"], k["width"], 3) and pixels.dtype == np.uint8,
                  "RGB raw shape/dtype mismatch")
        pose(row["T_world_camera"], "original measured extrinsic")
        _need(row["T_world_camera"]["frame_id"] == "world" and
              math.isclose(math.hypot(*row["T_world_camera"]["quaternion_xyzw"]), 1, abs_tol=1e-6),
              "invalid measured extrinsic")
        target = measured_camera_world(spec["views"][vi], graph, state, descriptor)
        _need(np.allclose(plan.pose_matrix(row["T_world_camera"]), target, rtol=0, atol=1e-3),
              "extrinsic differs from declared measured mount")
        _need(set(row.get("segmentation", {})) == {"ref"} and row.get("native_info") is not None,
              "native segmentation/info required, no synthesized mapping")
        labels = np.load(BytesIO(artifact(row["segmentation"]["ref"], kind="render.instance-labels",
                                         media="application/x-npy")), allow_pickle=False)
        # Journals save already stripped HxW arrays, not camera batches.
        _need(labels.shape == (k["height"], k["width"]), "native ID raw shape mismatch")
        labels = native_labels(labels, k["height"], k["width"])
        info = _json(artifact(row["native_info"], kind="render.native-segmentation-info",
                              media="application/vnd.datafarm.native-renderer-info+json"))
        resolved = registry_mapping_info(info, read_buffer=lambda ref, size: artifact(
            ref, kind=REGISTRY_KIND, media=REGISTRY_MEDIA, cap=min(size, MAX_METADATA_BYTES)))
        mapping, background, reasons = native_mapping(resolved, paths, labels)
        _need(not reasons and row.get("native_mapping") == {"labels": mapping, "background_ids": background,
              "reliable": True, "reason_codes": []}, "native mapping integrity mismatch")
        _need("raw_invalid_segmentation_ref" not in row, "invalid native buffer recorded")
        if terminal:
            terminals[vi] = row
        else:
            rows[vi].append(row)
    # Detect changes during validation, before any output artifact is published.
    _need({p.name for p in source.iterdir() if p.name.startswith("frame-")} == names,
          "original journal set changed during recovery")
    for name, (path, _) in files.items():
        _need(not path.is_symlink() and sha256_file(path) == journal_hashes[name], "original journal changed during recovery")
    recovery = {"schema": RECOVERY_SCHEMA, "original_run": original_run, "source_provenance": provenance,
                "helper_code_sha256": sha256_file(__file__), "mode": "immutable_original_journals_no_render",
                "original_capture_code": {"status": "unknown"}, "original_renderer_metadata": {"status": "unknown"},
                "bytes_validated": used, "frame_count": sum(map(len, rows)) + len(terminals),
                "limits": {"max_bytes": max_bytes, "max_frames": max_frames, "max_steps": max_steps,
                           "max_journal_bytes": max_journal_bytes},
                "qualification": "unverified_independent_quality_and_export_required"}
    # Validate portable provenance before allocating the fresh destination.
    sha256_json(recovery)
    # Rehash ALL original byte dependencies, after the final journal checks.
    # Never infer immutability from a digest checked earlier or size alone.
    def metadata(stat):
        # Reading can update atime. Windows stat/fstat disagree on legacy ctime
        # (creation vs change time), so compare ctime only on POSIX.
        return (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns,
                stat.st_ctime_ns if os.name != "nt" else None, stat.st_mode)

    for path, (digest, size) in consumed_artifacts.items():
        _need(not path.is_symlink() and path.is_file()
              and path.resolve().is_relative_to(root), "original artifact changed during recovery")
        before = path.stat()
        _need(before.st_size == size, "original artifact changed during recovery")
        hasher = hashlib.sha256()
        count = 0
        with path.open("rb") as handle:
            opened = os.fstat(handle.fileno())
            _need(metadata(opened) == metadata(before), "original artifact metadata changed during recovery")
            while True:
                block = handle.read(min(1 << 20, size - count + 1))
                if not block:
                    break
                count += len(block)
                _need(count <= size, "original artifact grew during recovery")
                hasher.update(block)
            after_read = os.fstat(handle.fileno())
        _need(count == size and hasher.hexdigest() == digest
              and metadata(opened) == metadata(after_read) == metadata(path.stat()) and not path.is_symlink(),
              "original artifact hash/metadata changed during recovery")
    output.mkdir(parents=True, exist_ok=False)
    cameras = []
    for vi, (view, binding, frames) in enumerate(zip(spec["views"], bindings, rows, strict=True)):
        vid = binding["view_id"]
        intrinsic = store.put_json("camera.intrinsics", plan.view_intrinsics(spec, graph, vid)).to_dict()
        extrinsic = store.put_json("camera.extrinsics", {"convention": "opencv", "frames": [
            {key: row[key] for key in (*_CLOCK_KEYS[:3], "T_world_camera")} for row in frames]}).to_dict()
        sidecars = []
        for row in frames + [terminals[vi]]:
            metadata = {"schema": MAPPING_SCHEMA, "episode_ref": er, "scene_ref": sr, **binding,
                        **{key: row[key] for key in _CLOCK_KEYS}, "method": "instance_segmentation",
                        **row["native_mapping"], "native_info": row["native_info"],
                        "recovery": {"schema": RECOVERY_SCHEMA, "original_run": original_run,
                                     "source_provenance_sha256": sha256_json(provenance)}}
            mapping_ref = store.put_json("segmentation-mapping", metadata).to_dict()
            bound = {**{key: row[key] for key in (*_CLOCK_KEYS, "rgb_ref")},
                     "segmentation": {**row["segmentation"], "mapping_ref": mapping_ref}}
            if row is terminals[vi]:
                terminal_bound = {**bound, "event_kind": "terminal",
                    "T_world_camera": deepcopy(row["T_world_camera"]),
                    "intrinsics_ref": intrinsic, "episode_ref": er, "scene_ref": sr}
            else:
                sidecars.append(bound)
        cameras.append({**binding, "intrinsics_ref": intrinsic, "extrinsics_ref": extrinsic, "frames": sidecars, "terminal_frame": terminal_bound,
                        **({"sync_group": view["sync_group"]} if "sync_group" in view else {})})
    derived_spec_ref = None
    if rebound:
        derived_spec = deepcopy(spec)
        derived_spec["episode"] = er
        derived_spec["recovery"] = {"schema": RECOVERY_SCHEMA, "original_render_spec_sha256": original_spec_hash,
                                    "original_spec_episode_ref": predecessor, "episode_ref": er,
                                    "binding_only_not_capture_finish": True}
        derived_spec_ref = store.put_json("ir.render-spec", derived_spec).to_dict()
    capture = {"schema": SCHEMA, "task_id": episode["setup"]["task_id"], "episode_ref": er, "scene_ref": sr,
               "cameras": cameras, "mode": recovery["mode"], "recovery": recovery, "capture_code_sha256": None,
               "renderer_settings": None, "renderer_config_readback": None,
               "segmentation_scope": "internal_quality_sidecar_not_training_modality",
               "raw_scope": "unmodified_original_journal_byte_refs", "errors": [],
               "original_capture_errors": {"status": "unknown"}}
    capture_ref = store.put_json("observation-capture", capture).to_dict()
    result = {"episode_ref": er, "capture_ref": capture_ref, "dataset_admission": "unverified"}
    if derived_spec_ref is not None:
        result["recovery_render_spec_ref"] = derived_spec_ref
    atomic_write_json(output / "capture-refs.json", result)
    return result
