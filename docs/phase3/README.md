# Phase 3 — entry points and evidence scope

This branch develops Iteration 04 from the accepted Phase 3 source baseline
`2408e609d743da3731986206266a1d1ca2d9b129`. It is not the separate main-integration
PR, and is not merged/frozen into main. See the [I04 acceptance report](iteration-04/07-acceptance-report.md).
Every dataset discussed here is **simulation-synthetic**.

## Portable minimal Native reproduction

Run from a complete Linux/WSL Git checkout, not a Windows worktree's `.git` pointer.
Use the qualified Python environment and a restored resource closure verified by
`tools/reproduction.py`. Set paths for your host; assets are **not bundled**. This
command does not discover new assets or run CaP/holdout. The retained smoke is the
historical short fixed-scene infrastructure probe, not the full 47mm grasp benchmark.

```bash
export PYTHON=/absolute/path/to/qualified/native/bin/python
export RESTORED=/absolute/path/to/restored-native-resource-closure
export OUT=/absolute/path/to/new-run-directory
"${PYTHON:?}" tools/reproduction.py preflight --profile native-mujoco --level 3 \
  --restored "${RESTORED:?}" --output "${OUT:?}.preflight.json"
# Inspect status: PASS before starting. Preserve failed outputs; choose a new run ID.
"$PYTHON" tools/reproduction.py native --restored "$RESTORED" --output "$OUT"
# Separate read-only verification execution; a producer return is not certification.
"$PYTHON" tools/reproduction.py verify --run "$OUT" --output "$OUT.verify.json"
```

The `native` smoke includes fresh scene check, retained independent Judge build/freeze,
explicitly selected expert execution (bwrap by default), recorded Episode, offline state playback and HDF5. It does not
capture online RGB, perform action-driven replay, or certify a task/visibility benchmark.
Preserve Robot limits, original source pins and all failures. For full pipeline runs,
register and launch with [the run ledger](../reference/run-ledger.md).

### Explicit PRoot selection

For a deployment that selects PRoot, pass its runtime JSON to **both** preflight and
native. Do not substitute a mode after a failed run, or resume a bwrap run as PRoot.
The existing runtime schema requires `mode: "proot"`,
`acknowledge_weak_isolation: true`, absolute `executable`, `python`, `stdlib` paths,
and a real non-root `run_as` uid/gid when the trusted host is root. Provision these
on the target host; this CLI does not install them. See
[the actual server IPC evidence](../../evidence/phase3-iteration-04/proot-runtime-20261211/README.md).

```bash
export EXPERT_RUNTIME=/absolute/path/to/proot-runtime.json
"${PYTHON:?}" tools/reproduction.py preflight --profile native-mujoco --level 3 \
  --restored "${RESTORED:?}" --expert-runtime "${EXPERT_RUNTIME:?}" \
  --output "${OUT:?}.preflight.json"
# Only continue after inspecting a PASS. Choose a fresh output for every failed attempt.
"$PYTHON" tools/reproduction.py native --restored "$RESTORED" \
  --expert-runtime "$EXPERT_RUNTIME" --output "$OUT"
"$PYTHON" tools/reproduction.py verify --run "$OUT" --output "$OUT.verify.json"
```

The selected runtime configuration and component hashes are part of run/resume
identity and are checked against Episode and Broker metadata at independent readback.
PRoot reports `isolation=weak`, `security_boundary=false`: no readonly/network/PID
isolation or hidden-Judge secrecy is certified. Default bwrap remains unchanged for
legacy runs. Task, robot limits, scene, controller, frozen Judge and restored assets
are not changed by this selection. This remains the short historical Native smoke,
**not Isaac Lab, online RGB, complete grasp acceptance or Holdout**. New CLI software
coverage does not upgrade the previous failed server smoke.

## Three different replay/capture modes

| Mode | Source of motion/images | Check and boundary |
|---|---|---|
| Action-driven replay | Reapply recorded **applied** actuator inputs and step physics | `datafarm.entry.episode_replay` / [action replay](../reference/action-replay.md); compare all measured states; not merely video playback |
| Offline state playback | Set recorded state, render the declared views | `tools/render_episode.py spec` then `render`; no physics replay or grasp proof |
| Online RGB | Capture the actual advancing simulator state in the recorder callback | `NativeOnlineCapture` or qualified Isaac capture; initial/poststep/terminal source binding and independent readback required |

These passes are not interchangeable. Fixed Scene/seed successful records stay limited
to their original controllers, backend, assets, limits and Judge. An old manually authored
policy is not CaP-generated, and a successful development seed is not a Holdout result.
No historical Episode/Judge is retroactively upgraded by the I04 audit.

## Export and cameras

- Archival state/actions and offline images: `PYTHONPATH=src python -m datafarm.entry.episode_export`
  with `--store`, `--episode-ref`, `--output`, optional `--render-manifest`, repeated
  `--variant`, `--verdict`, `--manifest`. Current CLI has **no `--camera-id`**.
- Arbitrary explicit `camera_ids` selection is the Python `write_episode_hdf5` API;
  follow [camera contract](iteration-04/02-camera-contract.md). The source audit accepts
  the same explicit selectors, never infers a missing stream to be an authorized subset.
- Online Native images: `datafarm.adapters.export.hdf5_native_online.write_native_online_hdf5`;
  its source validator is distinct from the offline `/2` terminal subgroup audit.
- Qualified training samples: `tools/observation_quality.py` and
  `PYTHONPATH=src python tools/export_quality_sample.py`; use sealed Episode/spec/capture refs and separate
  reviewer evidence. Archival export alone is not training admission.
- Physical cameras bind `SceneGraph.cameras`; virtual views use explicit pose/K in
  `RenderSpec.views`. `camera_id` is a component identity, `view_id` a viewpoint,
  `variant_id` an appearance selection. Do not infer role from head/wrist strings.
- Declare `sync_group` explicitly. Only members of the same group need identical
  sampling clocks; independent views can have different resolutions and frame counts.
  No interpolation, hidden frame duplication or default model crop/resize.
- New offline complete files require a separate final image/state/time/pose and a
  complete final action interval. Original PNG pixels are exact; legacy decoded MP4
  remains explicitly lossy. Legacy missing terminal evidence is `UNKNOWN LEGACY`, not
  full-tail PASS. Source RenderManifest authentication rejects stripped-new downgrade.

## Current boundaries

Projection qualification detects out-of-frame geometry only; it does **not** prove
visibility or absence of occlusion. Automatic VLA crop selection is not implemented.
I04 implements an opt-in native Object-ID/segmentation Quality Gate, independently of
Render Verifier and ordinary archival export. It is not an implicit automatic occlusion
filter on all existing captures. Missing reliable segmentation means RGB `abstain`, not
pass. State/action, RGB, per-camera and contiguous-segment eligibility stay separate.
H3 layout and PI0.5 three-view/224 padding remain consumer-specific; no model training here.

Isaac full-task GPU → Episode → RGB/IDs → Quality Gate → HDF5 → readback, including
C1/C2/C6, remains **NOT EXECUTED** until the required server environment passes readiness.
Native smoke and CPU matrices cannot substitute for it. No Phase 3 freeze is authorized.

## Current software-only scope

The user has deferred Isaac Lab runtime/GPU and server-dependent tests while the
server is unavailable. Continue software fixes and CPU/CI regression only; no
SSH retries, simulator datasets or training during this pass. Deferred stages are
**NOT EXECUTED**, not PASS. Phase 3 remains incomplete and untagged; conditional
Phase 4 experiments have not begun. See [daily status](DAILY-STATUS.md).

The online quality-sample readback is now separately source-bound to explicit
Episode, capture and quality receipt refs, with complete frame/endpoints,
extrinsics and last action-interval verification. This is not the offline `/2`
terminal subgroup format. Valid software fixture results demonstrate the auditor
and export contract, not actual Isaac capture or VLA training value.

## Latest scope — server25262 recovery

The later user-supplied25262 SSH endpoint supersedes the historical software-only
scope above. Real recovery audit and private CPU regressions completed; full Isaac
production remains BLOCKED. See [environment](iteration-04/01-environment-isolation.md),
[gate matrix](iteration-04/07-acceptance-report.md) and
[new raw receipts](../../evidence/phase3-iteration-04/server-resume-25262-20261211/README.md).
Do not reuse the old25513 endpoint or assume `/root/datafarm-i04` exists. Use the
portable production commands only after required preflight PASS. No Phase3 freeze,
Phase4 launch or merge.


## Latest execution choice — explicit PRoot

Current user selection is PRoot for scene-expert execution, not a bwrap-only repair
requirement. Actual server IPC and scoped regression passed with weak isolation;
full Isaac readiness remains blocked by graphics/ICD and raw dependencies.
[Runtime evidence and exact rerun](../../evidence/phase3-iteration-04/proot-runtime-20261211/README.md).
Earlier failures remain historical; no security equivalence, full acceptance or freeze.


## Latest private graphics evidence

Explicit private EGL ICD Vulkan enumeration and standalone NVIDIA pbuffer pixels
passed; not Isaac RTX or fullG1/G4. Strict dependency policy remains unresolved.
[Commands, failures, hashes and independent review](../../evidence/phase3-iteration-04/graphics-egl-recovery-20261211/README.md).
Earlier graphicsabsence statements are scoped historical searches, not globalabsence.


## Actual Native PRoot smoke (not Isaac qualification)

[Native03 receipt, retained failures, precise scope and rerun](../../evidence/phase3-iteration-04/native-proot-reproduction-20261211/README.md).
Current main integration preserves PROOT_COMPAT and stronger dependency/source checks.
PRoot is selected; bwrap remains historical compatibility only, never an implicit fallback.
