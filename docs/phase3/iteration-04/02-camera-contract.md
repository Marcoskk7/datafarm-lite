# Iteration 04 — Camera and HDF5 contract

## Scope and authority

This is bounded Workstream A: `hdf5_frames.py`, `hdf5_episode.py`, the existing
`ir/render_spec.py`, and focused camera tests. It adds no parallel Camera IR.
SceneGraph, RenderSpec, RenderManifest and the sealed Episode remain the source
of camera identity, calibration, frames and control time. The checkout baseline
is `2408e609d743da3731986206266a1d1ca2d9b129`, branch
`feat/phase3-i04-camera-quality-gate`. No commit, push, PR, server, API or GPU run
is part of this workstream.

These are **synthetic simulation data**. CPU export fixtures do not establish
physical correctness, simulator capture fidelity, photographic realism,
Observation Quality Gate acceptance or real-ready data.

## Identity and selection

- A physical `RenderSpec.views[]` entry references a physical camera in
  `SceneGraph.cameras` through `camera_id`. Pose and intrinsics come from that
  SceneGraph, not from a second camera declaration.
- A virtual view uses the existing `kind: virtual`, world-frame `pose` and
  `intrinsics` fields. Its exported camera identity is exactly `view.<view_id>`.
- `view_id` identifies a rendering viewpoint; `variant_id` selects that view
  plus its material/light appearance. A camera ID does not imply head, wrist,
  role, FOV transform or any fixed layout. One, two or more views are legal.
- Stream IDs must be legal stable identifiers. Physical and virtual identities
  are checked against the bound view, including for unselected streams.
- Existing `variants=()` is preserved. `load_streams` and `write_episode_hdf5`
  add keyword-only `camera_ids=()`. These are explicit sequences, not bare strings.
- Empty selectors include all available manifest streams, with **exactly one
  chosen variant per camera identity**. Multiple available variants for the same
  camera are ambiguous and require an explicit variant choice; the exporter never
  silently picks the first.
- `camera_ids` alone selects those identities and still rejects variant ambiguity.
  `variants` alone selects the listed streams. When both are supplied, variants
  must cover exactly the selected camera IDs. Unknown, duplicate, illegal or
  conflicting selections fail before publication.
- Manifest streams must still cover exactly the RenderSpec variants. Selecting
  fewer exports does not make a structurally incomplete manifest valid.
- The existing identical material/light-set requirement for chosen streams is
  retained; this work does not change appearance consistency policy.
- The trusted CLI's existing repeated `--variant` path is unchanged. The new
  camera-ID selector is a Python export API, not a new CLI flag in this write set.

```python
write_episode_hdf5(
    sealed_payload, output_path,
    episode_ref=episode_ref, store=store,
    render_manifest_ref=manifest_ref,
    camera_ids=("camera.overhead", "view.side"),
    variants=("overhead.v0", "side.v0"),
)
```

## Explicit synchronization schema (integration handoff)

Add **optional `sync_group` to the existing RenderSpec view**, not a new IR:

```json
[
  {"view_id": "overhead", "kind": "physical", "camera_id": "camera.overhead",
   "fps": 30, "sync_group": "rig.main"},
  {"view_id": "side", "kind": "physical", "camera_id": "camera.side",
   "fps": 30, "sync_group": "rig.main"},
  {"view_id": "detail", "kind": "physical", "camera_id": "camera.detail",
   "fps": 60}
]
```

`sync_group` is a nonempty stable identifier. Omission means independent;
`null`, empty strings and inferred name-based groups are invalid. RenderSpec
requires identical FPS within each declared group. RenderManifest validation
requires identical periodic control-step arrays and FPS within that group,
including complete coverage for all of its declared streams. Group membership
comes from the source-bound spec. A manifest stream may echo `sync_group`, but
if present it must exactly match its view; omission is compatible with existing
renderers. Export propagates the authoritative spec group to HDF5 and rechecks
strict synchronization before writing frames.

Different groups and ungrouped views can have different frame counts, FPS and
resolutions. There is no global head/wrist or all-camera synchronization check.
Resolution need not match even inside a synchronization group.

The unchanged periodic sampling contract uses a 120 Hz Episode control clock:
FPS must be a positive integer dividing 120; frames cover steps
`0, 120/fps, 2*120/fps, ...` through the actual recorded final state. No dropped,
duplicated, noninteger, shifted or missing periodic step is repaired. Every view
retains its own `frame_index`, `control_step`, `time_s`, poses and action intervals.
`time_s` is copied from `Episode.state_trace[control_step]`, not generated from
video timing. **No padding, interpolation, resampling or silent frame copying.**

## Original RGB and legacy video

Optional `RenderManifest.streams[].rgb_frames` is an ordered list of original
RGB PNG ArtifactRefs. Entry `i` binds to frame index `i` of that stream's existing
`frame_map`, and therefore to its corresponding periodic control step. It does
not contain terminal observations; these remain in `terminal_capture`.

```json
{
  "variant_id": "overhead.v0", "view_id": "overhead",
  "camera_id": "camera.overhead", "frame_count": 2,
  "video": {"kind": "render.video", "sha256": "<digest>", "media_type": "video/mp4"},
  "intrinsics": {"kind": "camera.intrinsics", "sha256": "<digest>", "media_type": "application/json"},
  "extrinsics": {"kind": "camera.extrinsics", "sha256": "<digest>", "media_type": "application/json"},
  "rgb_frames": [
    {"kind": "render.rgb", "sha256": "<digest>", "media_type": "image/png"},
    {"kind": "render.rgb", "sha256": "<digest>", "media_type": "image/png"}
  ]
}
```

The illustrative digest placeholders must be replaced by genuine store refs.
`rgb_frames` must have exactly `frame_count` entries, each an `image/png` ref.
ArtifactStore digest verification authenticates every selected PNG; decoding
requires actual RGB PNG bytes and exact per-view calibrated width/height.
RGBA, grayscale, palette images, corrupt bytes, wrong dimensions and incomplete
lists fail; there is no conversion or fallback to video when a supplied PNG fails.
Repeated content hashes are legal: a genuinely static scene can have identical
pixels. Reusing a frame to conceal missing capture is forbidden at the producer;
a hash alone cannot prove separate simulator capture invocations.

When PNGs are present, `/frames/<camera_id>/<variant_id>/rgb` contains their
**exact uint8 RGB pixels**, with lossless HDF5 compression. The same stream's
video remains required, authenticated and checked using the unchanged H.264,
resolution, frame-rate, actual presentation timestamp and decoded frame-count
gates. Video is not substituted for original PNG pixels. The exporter does not
claim that PNG pixels equal lossy video pixels or prove their physical origin;
producer capture provenance and independent qualification remain necessary.

Legacy streams without PNGs decode their MP4 as before, with explicit
`rgb_source: legacy_decoded_mp4` and `rgb_fidelity: lossy_video_decode`. They are
not claimed to preserve original simulator RGB. New raw streams have
`rgb_source: raw_png`, `rgb_fidelity: exact_source_pixels` and an ordered UTF-8
JSON `rgb_frame_refs` dataset. Mixed raw/legacy streams are supported per camera.

## HDF5 layout and geometry

The existing `datafarm.episode-hdf5/2` shape is preserved:

```text
/meta                         # Episode refs, render_variants, source metadata
/state/...                    # authoritative measured states, unchanged
/action/...                   # authoritative action intervals, unchanged
/frames/<camera_id>/<variant_id>/
  rgb                         # [frame_count, height, width, 3], uint8
  rgb_frame_refs              # optional, ordered original PNG refs
  frame_index                 # 0..frame_count-1
  control_step                # per-view periodic source steps
  time_s                      # exact Episode state timestamps
  action_interval_steps       # adjacent periodic-frame boundaries, [N-1,2]
  T_world_camera              # one source-bound OpenCV pose per frame
  intrinsics                  # original calibrated fx/fy/cx/cy/width/height
  terminal/...                # unchanged separate terminal event capture
  observation_intervals/...   # unchanged full action closure with terminal
```

Per-stream attributes add `view_id`, `camera_kind`, `sync_group` (empty when
independent), `time_source: episode.state_trace`, `rgb_source` and `rgb_fidelity`.
`/meta` adds JSON `camera_sync_groups` and `camera_rgb_sources`. Original video,
intrinsics and extrinsics refs, and the sealed Episode/manifest refs, remain.
Selected native streams still require complete terminal capture; legacy Isaac
streams without terminal receipts remain `unknown_legacy`, never full-tail pass.
Per-camera terminal RGB/depth and source event checks are unchanged. This work
adds no depth collection or training modality.

Simulator capture stores original RGB. HDF5 export performs **no default crop,
resize, padding, model-specific scaling or intrinsic modification**. H3 layout
presets and PI0.5 three-view/224-pixel preprocessing remain model/renderer adapter
concerns, outside the core camera contract and this write set. Any future derived
transform must preserve originals and record input hash, camera/view, original
size, crop, resize/padding/interpolation, output size, transform version and
state/action/frame indices; geometric transforms must update derived intrinsics.

## Integrity and qualification boundaries

Source Episode, SceneGraph and RenderSpec references must match. Export checks
that its supplied payload equals the authenticated source Episode. Verified
state playback, complete recorded state trace, original calibration equality,
per-frame OpenCV pose/index/step checks, frame statuses, immutable artifacts,
terminal event/source/flush checks and fresh atomic publication are retained.
A failure publishes neither an HDF5 success nor a repaired frame sequence.

The focused test suite uses real local PNG/H.264/ArtifactStore/HDF5 artifacts
without GPU or a mocked-success renderer. It covers arbitrary physical/virtual
identities, one/multiple cameras, heterogeneous sizes/FPS, selection ambiguity,
explicit group synchronization, exact RGB readback and negative tamper/coverage
controls. Existing image-HDF5, terminal, planning, scene/readback and tamper tests
must remain unchanged. Actual Isaac Lab capture and GPU E2E are **NOT EXECUTED**
by this workstream. Observation Quality Gate implementation and acceptance,
server isolation, H3, per-camera simulator FOV and other workers' files are not
claimed as completed here.

## CPU execution evidence

Test commands, exit status and counts are recorded in the external runtime logs:
`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/iteration-04-camera-quality/logs`.
See the Workstream A focused/regression logs and JUnit XML. They are software
contract evidence only; this document does not self-certify pipeline acceptance.

### Actual completed checks (2026-12-10)

- `workstream-a-final-tests.sh`: WSL existing Native environment,
  `PYTHONPATH=src:tests`, `CUDA_VISIBLE_DEVICES=''`, no `GIT_DIR`/`GIT_WORK_TREE`.
  `pytest -p no:cacheprovider -q` on `test_camera_decoupling.py`,
  `test_b_image_hdf5.py`, `test_terminal_capture.py`, `test_render_isaac_plan.py`,
  `test_isaac_qualification_contract.py` and `test_quality_hdf5.py`:
  **172 passed, 16 subtests passed, 104.69 s; PYTEST_EXIT=0**.
  This includes software integration with the other workers' current Isaac
  capture-contract and quality-HDF5 tests, not Isaac GPU execution.
- Expanded Native/scene/readback regression (`workstream-a-regression-02.xml`):
  **431 passed, 7 skipped, 16 subtests passed, 317.57 s**. JUnit has zero errors
  and failures. The seven skips require explicitly configured EGL pixel
  qualification, which was not executed. The outer piped WSL script returned 1
  only after pytest finished, due to a CRLF-corrupted `exit 0` line; the final
  saved LF-only script above confirms a clean command exit for the focused suite.
- Standing rules: 11 rules, zero violations/stale entries. Import layers:
  **7 contracts kept, 0 broken** (`workstream-a-lint-audit.log`).
- WSL instruction inventory initially failed on the Windows worktree `.git`
  absolute path; no global Git wrapper was installed. Native Windows
  `python -X utf8 tools/audit_instruction_layers.py` succeeded: **861 files,
  54 embedded prompts, 8 roles, errors=[]**, exit 0
  (`workstream-a-audit-windows.log`).
- Scoped `git diff --check` and Python AST parsing passed.

**NOT EXECUTED**: Isaac/RTX GPU capture, EGL pixel qualification, server
installation/isolation and physical end-to-end acceptance. No fixture results
substitute for those gates. This workstream is archival export infrastructure;
training admission remains the separate independently evaluated quality flow.


### Online quality-sample synchronization closure

The software-only follow-up applies the same explicit grouping rule to online
Observation Quality Gate and `training-sample-hdf5/1`, not just archival `/2`.
See [quality contract](04-observation-quality-gate.md#software-only-sync-contract-repair-2026-12-11).
The quality spec is source-bound to RenderSpec membership/stride; grouped source
clocks and exported group attributes are verified. Independent ungrouped legacy
files remain supported. This closes a demonstrated software admission omission;
it does not establish actual Isaac capture, physical success or Phase3 completion.
