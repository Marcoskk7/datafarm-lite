# Phase 3 — AIRBOT G2 grasp, replay and capture

This is the entry point for Phase 3 / Iteration 03 in this integration. Start with
[the original delivery report](iteration-03-final-delivery.md), then choose the
specific verification path below. All produced data is **simulation-synthetic,
not real-ready**. The source checkout is the software deliverable; private robot
assets, frozen Judge bundles and large experiment outputs are not bundled in Git.

## 1. What the existing result means

The historical AIRBOT G2 47 mm block experiment used one program generated through
repository CaP, one candidate and three public Dev attempts. **3/3 Dev** refers only
to that fixed scene/configuration: all three canonical state traces were identical.
It is not Holdout, a generalization success rate, or a new task benchmark. The
hand-authored manual control is a separate comparison, not CaP-generated evidence.
Speed compliance was deferred; Robot Limits were not changed, and original failures
remain part of the record.

Original physics/capture Episode and HDF5 provenance remains pinned to `ae01e5b`.
Later export-memory and verification changes need their own software/real-run
receipts; they do not retroactively become the producer of those historical files.
Native EGL capture/alignment findings do not establish pixel calibration, task
visibility, wrist occlusion acceptance, Isaac RTX readiness, formal dataset
admission or real-world reliability. See [online capture evidence](online-camera-capture-validation.md)
for exactly which files and pixels were checked.

## 2. Portable minimum: native smoke → separate verification

This is the **existing Phase 2 frozen-artifact infrastructure smoke**, not a rerun
of the Phase 3 grasp policy. `tools/reproduction.py` consumes the qualified native
smoke resource layout (including its selected retained Expert and Judge receipts).
It is not a general request-YAML task compiler and does not accept arbitrary Phase 3
run directories as interchangeable resources. No new CaP/model call is made.

Prerequisites:

- Supported Linux/WSL and a complete pinned checkout. The documented exact native
  dependency locks target Linux CPython 3.12 / MuJoCo 3.12.0; another ABI/platform
  needs separate qualification.
- Native Git, bubblewrap, FFmpeg/ffprobe, working EGL/driver, sufficient RAM/storage
  and a qualified native environment. Isaac is a different environment/backend.
- An authorized, verified restored **native-smoke resource closure** with
  `manifest.json` and `payload/<logical-root>` (including the expected `run`, robot,
  SimReady and ArtifactStore resources). Source alone does not provide this input.
- A new private run directory outside Git. Absolute deployment paths are supplied
  by the operator; no E-drive path or historical server identity is a default.

Use [the full installation/restore sequence](../../reproduction/06-reproduction-entrypoints.md),
[resource manifests](../../reproduction/04-resource-manifests.md) and
[backup/restore](../../reproduction/05-backup-restore.md) if starting on a new host.
Do not copy a venv as a portable installation or publicly redistribute assets with
unknown licenses/protected Judge material.

```bash
set -euo pipefail
: "${REPO:?set absolute checkout path}"
: "${NATIVE_PYTHON:?set absolute native venv Python path}"
: "${RESTORED:?set verified restored native-smoke directory}"
: "${RUN:?set new absolute run directory outside Git}"
cd "$REPO"
export PYTHONPATH="$REPO/src${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONDONTWRITEBYTECODE=1
git rev-parse HEAD
"$NATIVE_PYTHON" -c 'import sys, mujoco; print(sys.executable); print(sys.version); print(mujoco.__version__)'
MUJOCO_GL=egl PYOPENGL_PLATFORM=egl "$NATIVE_PYTHON" -B tools/reproduction.py \
  native --restored "$RESTORED" --output "$RUN"
# Run as a separate readback execution, not a producer self-certification.
"$NATIVE_PYTHON" -B tools/reproduction.py verify --run "$RUN" \
  --output "$RUN/independent-verification.json"
```

`native` performs prerequisite checking, same-backend Scene Check, Broker/Expert,
Frozen Judge evaluation, offline state playback and HDF5 export. Its producer
result still requires independent verification. `verify` reads source-bound run
receipts, Episode/actions/states, render sources and HDF5; run it against the same
checkout/software version and retain the actual report and any failure.
A separate process enables evidence checking, but independent reviewer execution
must also be documented; a filename alone does not prove review independence.

Expected inspectable outputs include:

| Path under `RUN` | Meaning |
|---|---|
| `run.json`, `preflight.json`, stage logs | Actual source/interpreter/resource identity, commands and failures |
| `scene/check.json`, `scene/store` | Qualified SceneGraph reference and content-addressed resources |
| `broker/native-parent/native/episode-ref.json` | Actual sealed Episode reference |
| `judge-verdict.json` | Frozen Judge evaluation; not inferred from process exit |
| `render-spec.json`, `render.json` | Offline render specification and manifest reference |
| `episode.h5`, `hdf5.json` | State/action/image export and export manifest |
| `independent-verification.json` | Separate raw readback result; not an online RGB/visibility certificate |

There is **no `native --bindings`**, `--camera`, `--online-capture` or
`--action-replay` option. Resource bindings are deployment reports, not the
path-string `DATAFARM_BINDINGS` config. The smoke derives its locators from
`--restored`, not a copied historical absolute path.
Strong bwrap is the default. Use `--expert-runtime` only for separately authorized,
acknowledged PRoot compatibility as documented in the deployment guide; never
silently fall back or claim strong isolation. For an interrupted owned run, resume
only the identical inputs with `--resume`; a failed/changed experiment requires a
new run and keeps the earlier evidence.

## 3. Three paths, three different claims

| Path | Motion source and operation | Entry / what it does not prove |
|---|---|---|
| **Action replay** | Fresh native physics host restores only the initial measured state, reapplies recorded **applied** actuator controls and compares measured states | `replay_native_episode(...)` in `datafarm.entry.native_action_replay`; Python API, explicit source-bound config/seed/tolerances. Not a renderer, new Expert run or Judge/task acceptance |
| **Offline state playback** | Writes each recorded state and forwards/renders, without stepping task physics | `tools/render_episode.py spec/render` or `tools/render_native_mujoco.py`; image/state alignment, not dynamics equivalence or online capture |
| **Online RGB** | Synchronous state callback renders from the **same advancing MjData** used by native controls | Opt-in `online_capture` in the native scene factory config; separate capture receipts/exporter. Not enabled by `reproduction.py native` |

[Native action replay](../../reference/native-action-replay.md) documents the actual
API and limits: hidden solver state/bitwise/contact replay is not established, and
fixture success is not a source-bound task replay result.

## 4. Export entries and terminal/tail semantics

For an existing sealed Episode and its source-bound ArtifactStore, use the actual
state/action exporter. The following is **an additional export**, not a replacement
for the smoke's output. Supply absolute paths and fresh destinations:

```bash
: "${STORE:?set source ArtifactStore directory}"
: "${EPISODE_REF:?set sealed Episode-ref JSON path}"
: "${EXPORT_H5:?set new HDF5 destination}"
: "${EXPORT_MANIFEST:?set new export manifest destination}"
"$NATIVE_PYTHON" -B -m datafarm.entry.episode_export \
  --store "$STORE" --episode-ref "$EPISODE_REF" \
  --output "$EXPORT_H5" --manifest "$EXPORT_MANIFEST"
```

This writes `datafarm.episode-hdf5/1` without images. Add
`--render-manifest "$RENDER_MANIFEST"` (an actual render-output JSON or bare
RenderManifest reference) for `datafarm.episode-hdf5/2`; its Episode/SceneGraph,
calibration and image artifacts must be readable from the same store. Optional
`--variant` is repeatable; `--verdict` copies an existing `judge-result/1` into
metadata and does not certify success. Keep the `REPO`, `NATIVE_PYTHON` and absolute
`PYTHONPATH` settings above so module invocation uses the current checkout.

Native offline terminal capture can render and export a sealed Episode with this
existing CLI; it uses a prepared native work directory with matching checked scene,
packages/store and fresh output paths:

```bash
: "${WORK:?set prepared native work directory}"
: "${TERMINAL_RENDER:?set new terminal-render directory}"
: "${TERMINAL_H5:?set new terminal HDF5 destination}"
MUJOCO_GL=egl PYOPENGL_PLATFORM=egl "$NATIVE_PYTHON" -B tools/render_native_mujoco.py \
  --work "$WORK" --episode-ref "$EPISODE_REF" \
  --output "$TERMINAL_RENDER" --hdf5 "$TERMINAL_H5"
```

See [the RenderSpec/terminal contract](../../ir/render-spec.md) for `--spec`, optional
`--depth`, bounded encoder timeout and explicit legacy-terminal derivation. Do not
use `--allow-legacy-terminal-replay` as a silent upgrade of old evidence.

Periodic CFR frames remain on the integer source-step grid; an independent lossless
terminal PNG is stored separately under `frames/<camera>/<variant>/terminal`.
Its `control_step` and `time_s` are **scalars**, RGB is `[H,W,3]`, and
`T_world_camera` is a single world/OpenCV pose. They are not periodic-frame arrays.
`observation_intervals` links periodic/terminal endpoints and must cover the final
raw action interval even when the terminal step is off-grid. For example, periodic
steps `0,4,...,116` and terminal `118` must cover actions `[116,118)`. At a grid-aligned
end the terminal endpoint replaces the final periodic endpoint in that index; a
zero-action Episode has a terminal image and no action intervals. Source state
timestamps, not wall-clock encode completion, define semantic time.

For a new terminal-complete offline export, reproduction readback must check the
terminal PNG pixels against its bound source artifact, terminal state step/time,
world/OpenCV extrinsics and the final observation/action interval. Missing terminal
or tail mapping is a verification failure, not an empty/optional image stream.
Legacy files retain their legacy interpretation and unknown completeness; do not
backfill terminal evidence or promote a legacy alignment pass to full-tail capture.
This is the verification requirement, not a claim that the integration's pending
real run or regression tests have already passed.

The separate online exporter is the Python API
`write_native_online_hdf5(...)` in `datafarm.adapters.export.hdf5_native_online`,
not an `episode_export --online` flag. It requires the sealed Episode, source store,
actual online manifest path and digest. It writes `datafarm.native-online-hdf5/1`,
retaining periodic **and** fresh terminal callback rows in `frames/<camera>/online`,
source state/action indices, observation intervals, host timings and completion
receipts. Initial-state action index is `-1`; an image at state `s>0` associates the
preceding action `[s-1,s)`. This row layout is not the offline terminal subgroup.
No raw data is changed to make an export/verification pass.

## 5. Effective camera configuration and current boundary

- [SceneGraph cameras](../../ir/scene-graph.md) declare `camera_id`, mount/frame,
  optional robot link, optical offset/convention, intrinsics and sampling fps.
  Wrist world extrinsics come from **recorded/measured link poses**, not a static
  initial-layout pose. A virtual third-person view is not a real wrist camera.
- Offline RenderSpec selects views/variants. Native supports physical and virtual
  views and one selected variant per camera, with explicit per-view grids; it
  preserves source asset appearance. Isaac's current image exporter requires
  synchronized `camera.head` + `camera.left_wrist`; Native success does not qualify
  Isaac/RTX. Image export uses the 120 Hz Episode clock.
- Native online capture is explicitly configured before rollout via
  `online_capture={schema: "datafarm.native-online-capture-request/1", output,
  cameras, every_n_steps, max_frames, max_bytes}`. `cameras` contains unique
  SceneGraph IDs or explicit calibrated mount/link/offset/intrinsics descriptors.
  Supported calibration is undistorted pinhole; the **effective capture request**
  (including explicit overrides) is exported, not assumed from a default template.
  Frame/byte limits and `every_n_steps` must be positive and bounded. This is a
  configuration/API contract, not a new CLI flag.
- Existing geometry projection only determines whether geometry is **out of frame**.
  **VLA cropping and automatic occlusion filtering are not implemented in this
  integration.** Projection pass does not establish an unobstructed wrist view or
  task-relevant visual observability. Do not remove necessary robot/collision
  geometry or relabel a virtual camera to manufacture a pass.

## 6. Verification status for this integration

These docs specify CLI/configuration contracts, **not a newly completed run**.
The main execution must supply its exact source commit, commands, independent
review result, CI result and native → verify receipts. Until those receipts are
available, current-integration real reproduction and CI are **not established by
this guide**. Preserve failed attempts and report incomplete items separately;
only mark a PR ready after its requested verification is complete, never directly
merge it from a documentation claim. Historical fixed-scene and CI evidence stays
in the original report with its original pins.
