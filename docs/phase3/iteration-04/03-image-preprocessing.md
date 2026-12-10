# Image capture and preprocessing — Iteration 04, Workstream A

## Boundaries

1. **Simulator capture:** retain original RGB, native dimensions, intrinsics/extrinsics
   and source frame/control-step association for each configured camera. Camera IDs
   are exact opaque identifiers, not instructions about head/wrist roles.
2. **HDF5 export:** no default crop, padding, model-specific resize or three-view
   composition. The export/quality workstreams own their integration; this bounded
   change does not modify them or introduce a parallel Camera IR.
3. **View extraction:** use the declared physical camera or virtual view and explicit
   geometry. `camera_id` identifies the source camera; `view_id` identifies a declared
   observation view. Multiple views may refer to one source camera.
4. **Model preprocessing:** belongs to the model adapter. PI0.5 `dataset.py` remains
   untouched: triple-view input and `resize_with_pad(224, 224)` are model requirements,
   not generic capture requirements.
5. **Derived image transforms:** opt-in, source-bound, spatial-only transformations.
   Raw pixels and state/action labels are never overwritten or reindexed.

This fork produces synthetic simulation data, not real-ready data. CPU fixtures do
not prove physical correctness, appearance quality, GPU capture or dataset admission.

## SAPIEN legacy replay: explicit per-camera optical changes

The existing `datafarm.white-replay/1` schema accepts:

```json
{
  "schema": "datafarm.white-replay/1",
  "camera_overrides": {
    "camera.inspection": {"fov_scale": 0.65},
    "camera.overhead": {"fov_scale": 1.0}
  }
}
```

`fov_scale` is a finite positive **focal-length multiplier**, not a multiplier of
angular FOV: `fx_used = f * fx_original`, `fy_used = f * fy_original`. Principal point,
skew, pose and dimensions are not changed. Factors below one widen the view; factors
above one narrow it. Exact IDs are matched against the SAPIEN camera component's
nonempty name, with entity name as an explicit runtime-ID fallback. No substring,
fnmatch, inferred camera role, implicit head/wrist set or arbitrary-name heuristic is
used. An unselected camera is not patched, even if its name contains `wrist`.

Each runtime camera record preserves `camera_id`, `K_original`, `K_effective`, the
backwards-compatible `K_used`, width/height, `fov_scale`, `selection_source`,
`transform_version = datafarm.camera-focal-scale/1` and application count. Repeated
renders do not compound the scale. A reset to the baseline is reapplied; targeted
recalibration/dimension changes or duplicate/empty runtime IDs fail. Requested but
unobserved IDs fail the replay check. Full matrix comparison catches changes to
principal point/skew, not only focal lengths. This optical replay is a new render
input, not an untouched raw capture or an image-space crop.

### Intentional compatibility change

A non-unit scalar-only `wrist_fov_factor` is **rejected**: there is no safe implicit
selection when arbitrary IDs must remain opaque. Existing configs must add either:

```json
{"wrist_fov_factor": 0.65, "legacy_camera_ids": ["camera.inspection"]}
```

or explicitly opt into the historical H3 adapter preset:

```json
{"wrist_fov_factor": 0.65, "legacy_camera_preset": "h3-legacy-t-layout-v1"}
```

That preset selects exactly `cam_left_wrist` and `cam_right_wrist`, not all names
containing a token. Different IDs must use the explicit list or per-camera mapping.
The legacy scalar range remains [0.3, 1.0]; unit scalar/no-op remains valid. Overlapping
legacy/per-camera targets and conflicting selectors fail validation. Deprecated
`install_wrist_fov` accepts explicit `camera_ids` or `preset`; its check wrapper also
requires IDs. Old historical receipts are not rewritten or retroactively certified.

## General spatial transform helper

`src/datafarm/render/image_transforms.py` provides:

- `transform_image(Pillow_RGB, ...) -> (new_image, receipt)` for in-memory pixels.
- `derive_image_file(source, new_png_path, ...) -> receipt` for lossless file output.
- `transform_intrinsics(K, width=..., height=..., ...) -> K_effective` for geometry.

Example (the frame mapping must come from the actual capture/manifest, not a guess):

```python
receipt = derive_image_file(
    raw_path, new_derived_path,
    camera_id="camera.inspection", view_id="view.detail",
    intrinsics=[[100, 3, 4], [0, 80, 2], [0, 0, 1]],
    frame_mapping={"frame_index": 7, "control_step": 12,
                   "state_index": 12, "action_index": 12, "timestamp_s": 0.2},
    crop=(2, 1, 8, 5), resize=(12, 4), pad=(1, 2, 3, 4),
    interpolation="nearest",
)
```

Coordinates and ordering:

- Original/resize/output dimensions are `(width, height)`.
- Crop is integer half-open `(x0, y0, x1, y1)`, strictly inside the source bounds.
- Resize gives the exact post-crop dimensions; omitted means no resize.
- Padding is nonnegative `(left, top, right, bottom)`, applied after resize.
- Supported interpolation names are Pillow resampling names in lowercase: nearest,
  box, bilinear, hamming, bicubic, lanczos. Default lanczos affects only an explicitly
  requested resize; it does not introduce a default target size.
- Input must already be RGB. EXIF orientation is not silently applied: a file with
  nontrivial orientation is rejected until explicit normalization/calibration.

### Intrinsics and pixel-center convention

For `sx = resized_width / cropped_width`, `sy = resized_height / cropped_height`,
Pillow's half-pixel sampling convention maps a source pixel center to:

```text
u_out = sx * (u_in - x0 + 0.5) - 0.5 + left
v_out = sy * (v_in - y0 + 0.5) - 0.5 + top
A = [[sx, 0, left - sx*x0 + (sx-1)/2],
     [0, sy, top - sy*y0 + (sy-1)/2], [0, 0, 1]]
K_effective = A @ K_original
```

This preserves asymmetric focal lengths, off-axis principal points and skew. Poses
and distortion models are not changed or invented. The helper validates finite
3x3 pinhole K, positive focal lengths and bottom row [0,0,1]. It is not a lens
undistorter or a replacement for calibration. Different raster conventions must
not reuse this version without matching geometry.

### Provenance and preservation

Receipts record schema/transform version, original SHA256 and hash kind, camera/view
IDs, source width/height, crop coordinates/convention, resize/scales, padding/color,
interpolation, output width/height, pixel affine/convention, original/effective K,
unchanged frame mapping and Pillow implementation version. File derivation also
records source/output paths and output SHA256. The pure helper hashes a documented
`RGB:<width>x<height>:` prefix plus decoded RGB bytes; file derivation hashes actual
encoded source bytes. These are distinct hash kinds, never interchangeable.

`frame_index`, `control_step`, `state_index`, `action_index` are required nonnegative
integers. A terminal observation may set `action_index: null` only with
`action_status: "terminal_observation"`. Optional timestamp must be finite and
nonnegative. Extra finite JSON mapping evidence is retained. The helper cannot
infer missing alignment or prove that supplied indices match source actions;
upstream capture/export checks retain that responsibility. No temporal interpolation,
silent frame fill, segment stitching or quality admission is performed here.

The input Pillow object is not modified. File output must be a **new** `.png` path;
existing files, source aliases, symlinks/hardlinks and source/output equality are
rejected. Exclusive creation protects against a concurrent output appearing after
validation. The caller saves the returned JSON beside the derived artifact. This
helper is deliberately opt-in and is not wired into default raw RGB/HDF5 export.

## H3 compatibility boundary

H3 `layout: "t3"` remains the explicitly documented **h3-legacy-t-layout-v1** preset:
1280x1080 active raster, head panel above two 640x360 panels. The H3 module reports
that preset and its `h3-adapter-only` scope. H3 references explicitly map `real.head`,
`real.left`, `real.right` source videos to layout slots; an optional `layout_preset`
may select the same legacy preset. Omission keeps the historical adapter default;
unknown presets fail. No camera roles are inferred from arbitrary filenames/IDs.

The existing H3 raster/selection algorithms are not generalized or rewritten. Its
wide-wrist crop still uses historical fractional ffmpeg crop and lanczos scaling;
it now records layout/version, source clip hashes, interpolation, output dimensions
and identity assembled-frame mapping. **Do not treat that legacy H3 image as a
calibrated raw RGB view.** It does not use the Pillow half-pixel transform receipt.
No H3 names, layout or reference budget constrain core RGB/HDF5. See the H3
`BUNDLE-SCHEMA.md` for the adapter contract.

## Execution evidence (bounded scope)

- Branch/base inspected: `feat/phase3-i04-camera-quality-gate`,
  `2408e609d743da3731986206266a1d1ca2d9b129`; shared checkout changes preserved.
- Interpreter: `/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/environments/native/bin/python`.
- `PYTHONPATH=src:tests`; logs/JUnit under the E-runtime
  `phase3-native-research/iteration-04-camera-quality/logs/workstream-a-*`.
- Initial persisted helper/FOV checks: **53 passed** (`workstream-a-focused.log/xml`).
- Expanded H3 regression results are recorded in `workstream-a-legacy-regression.log/xml`;
  actual result: **120 passed, 2 failed**. Both failures use the unchanged historical
  scalar-only `good_spec()` fixture in `tests/test_h3_carrier_quality.py`; they must
  migrate to an explicit ID list/preset. At that execution it was outside the
  original write scope; the failures/logs are retained as historical evidence.
- Pre-migration focused checks: **65 passed** (`workstream-a-focused-final.log/xml`).
- Pre-migration partial H3 regression (not final acceptance): **124 passed, 2 deselected** (`workstream-a-final.log/xml`);
  only the two already-recorded scalar-only tests were deselected, not silently
  treated as passes. New tests retain both scalar rejection and preset migration.
- **Authorized legacy-test migration (2026-12-11):** the supplied names
  `tests/test_h3_wrist_crop.py` and `tests/test_h3_spatial.py` do not exist in this
  checkout. The two exact failed tests were located and migrated in
  `tests/test_h3_carrier_quality.py`:
  - `test_replay_spec_accepts_every_documented_change_and_rejects_malformed_ones`
  - `test_replay_is_ok_only_when_every_requested_change_was_applied`
  Only those tests and this document were changed for the follow-up. The shared
  `good_spec()` scalar-only fixture remains unchanged, preserving the independent
  rejection/migration test in `test_camera_transform_contract.py`.
- Both migrated tests are parameterized over explicit H3 preset, exact camera ID
  list and per-camera overrides. Positive coverage includes spec load/CLI validation,
  every requested legacy camera and an opaque non-wrist camera ID. Negative coverage
  includes scalar-only rejection, unknown preset, duplicate IDs, zero scale, missing
  target, unapplied scale, principal-point drift and the original trajectory/material/
  shape/stride failure checks. Unit scalar/no-op is still accepted without targets.
- Exact migrated tests: **6 passed**, no skip or deselection
  (`workstream-a-contract-migration-targeted.log/xml`).
- **Final full related suite after migration: 130 passed in 96.75s**, zero failures,
  skips or deselections (`workstream-a-contract-migration-full.log/xml`):
  ```text
  PYTHONPATH=src:tests <native-env>/bin/python -m pytest \
    tests/test_camera_transform_contract.py tests/test_h3_carrier_quality.py \
    tests/test_h3_control_hybrid.py -q \
    --junitxml=<E-runtime-logs>/workstream-a-contract-migration-full.xml
  ```
  No `-k`, skip marker, xfail or deselect was added. The count rises from 126 collected
  tests before migration to 130 because two single tests now each have three cases.
  The earlier **120 passed / 2 failed** and **124 passed / 2 deselected** remain history,
  superseded for the related-suite result by this unfiltered execution, not erased.
- `compileall` on all changed Python files: passed. Actual `lint-imports` executable:
  **7 kept, 0 broken** (`workstream-a-import-lint.log`). `git diff --check`: passed.
  The earlier `python -m importlinter.cli` invocation emitted no checks and is not
  counted as lint evidence. These are implementation/regression checks, not an
  independent acceptance or physical/visual certification.
- SAPIEN/Isaac GPU replay, server/API execution, full pipeline acceptance, model
  training and physical/visual qualification: **NOT EXECUTED by Workstream A**.
- No commit, push or PR; source checkout is the deliverable. No edits to PI0.5,
  HDF5, RenderSpec, nativeonline or quality modules.

## Native visibility sidecar — real small-model integration (2026-12-11)

This separate sidecar changes only `tests/test_native_visibility.py`, the authorized
`src/datafarm/adapters/render/native_visibility.py` defect fix, and this documentation.
It does not modify `NativeOnlineCapture`, `record_native_episode`, quality evaluator,
exporters or PI0.5. The reported camera-selection/export 72-test result belongs to
another workstream and is not reused as visibility evidence.

### Actual execution

Real MuJoCo XML with two position motors, a moving target sphere and a fixed occluder
runs on one advancing `MjData`. Actual `NativeScene.step`/`snapshot`, `EpisodeRecorder`,
`NativeOnlineCapture`, `VisibilityCapture`, PNG/NPY files, content-addressed
`observation_capture` conversion and `evaluate_observation_quality` are exercised.
The tiny model's motor wiring is fixture-specific; no fake renderer, synthetic mask,
state playback, calibrated image fabrication or evaluator mock is used.

Four positive cases cover both callback orders (RGB then IDs / IDs then RGB) and
terminal steps 4 and 5 with stride 2. They verify initial and post-step callbacks,
a fresh terminal capture both coincident with and outside periodic sampling,
N actions/N+1 measured states, matched RGB/ID transforms/clocks/hashes, independent
160x120 and 128x96 cameras, unchanged physics/model during capture, and terminal
preference without duplicate derived frame indices. Host callback chaining is explicit
in the tests; production entry integration is **not** claimed.

` sensor.blocked ` has zero native target pixels throughout; ` sensor.clear ` has
more than 100. Original target/occluder colors are identical: visibility comes from
actual native geometry IDs, not color masks or 3D projection. The combined gate keeps
state/action and RGB eligible while failing only the blocked camera. Negative gate
controls restrict to the actually blocked camera (RGB fail, state/action pass), or
convert the same raw RGB with absent segmentation (RGB abstain, state/action pass).
Raw PNG and sealed Episode hashes remain unchanged.

### Defect found and repaired

A negative metadata-copy test initially failed because the converter accepted an
incorrect RGB `time_s` and substituted the Episode clock. Dictionary/index selection
also silently collapsed duplicate ID/RGB rows. The converter now validates original
RGB/ID source clocks, step/type/state bindings, duplicate/undeclared identities,
terminal step, complete/write-finished RGB manifest and coincident camera transforms.
It authenticates every original RGB row before terminal preference, and native ID
mapping metadata cannot overwrite fixed Episode/camera/frame binding fields.
The initial failure log is retained, not rewritten. All negative controls mutate only
metadata copies; captured images, masks, states and actions are never altered.

### Results and persistent evidence

- Initial native visibility file: **6 passed in 19.20s**.
- Pre-fix clock-negative test: **1 failed** (preserved failure evidence).
- Post-fix visibility file: **7 passed in 23.03s**.
- Final unfiltered regression of `test_native_visibility.py`,
  `test_observation_quality.py`, `test_native_online_capture.py`: **130 passed in
  35.19s**, zero skipped/failures/errors. `PYTHONPATH=src:tests`, `MUJOCO_GL=egl`,
  specified native-environment Python. `compileall` and scoped `git diff --check` pass.
- Report: `R/reports/native-visibility-integration-01.json`; actual command,
  environment/branch/HEAD/source hashes, JUnit counts, five persistent integration
  cases and gate artifacts are recorded. Logs/JUnit use
  `R/reports/native-visibility-integration-01*.log/xml`; artifacts use
  `R/evidence/native-visibility-integration-01/`.
- `R` is `E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality`.
  The first report wrapper failed on WSL's interpretation of the Windows git worktree
  pointer **after tests passed**; report recovery used the original logs/JUnit and
  Windows-native Git without rerunning or changing the checkout.

**Evidence class: real small Native MuJoCo + EGL rendering, not complete AIRBOT,
Isaac GPU, real hardware, full pipeline/HDF5 acceptance or independent physical/
visual certification.** No server/API/training/commit/push/PR work occurred.
