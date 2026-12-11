# Isaac Lab online qualification runner — Iteration 04

**Execution status: NOT EXECUTED on Isaac/GPU.** This workstream writes infrastructure
and runs CPU synthetic contract tests only. Server installation, startup, resource
scheduling and independent acceptance belong to the main workstream. No training,
real-ready data, photographic realism or physical-task success is claimed.

## Main integration handoff

- `src/datafarm/adapters/render/isaac/online_capture.py`: `create_cameras(sim, spec,
  graph)` before reset; `IsaacOnlineCapture(...).on_state(actual_state)` after
  recorder.initial/measured, and `.finish(episode_ref=..., episode=..., engine=...)`.
- `tools/isaac_lab_qualification.py`: explicit JSON config, no frozen task registry.
  `--validate FILE --output FRESH_DIR` is CPU contract validation, not execution.
  `--execute FILE --server-ready ENVIRONMENT_VERIFICATION --output FRESH_DIR` is
  reserved for the initialized, pinned real server. Do not run until ready.
- Return: `{episode_ref, render_spec, render_manifest, capture_ref,
  dataset_admission: "unverified"}`. All are content-addressed ArtifactStore refs.
- The runner invokes the deterministic Quality evaluator in a separate Python
  process. That does not self-certify expert/judge/visual-review independence.
- With `export: true`, the runner calls `tools/export_quality_sample.py`, which
  re-evaluates the saved quality receipt and enforces State-Action/RGB admission.
  It never changes `state_playback` to bypass the archival exporter.

## Explicit request contract

Schema: `datafarm.isaac-lab-qualification-request/1`. Paths are host paths in the
runner request only, not portable IR. Copy the source-bound store, prepared asset
index, robot package/wrappers and expert to the server; resolve paths there. Do not
reuse another task's IDs, permission, scene or old evidence as authorization.

| Field | Meaning |
|---|---|
| `store` | Existing ArtifactStore directory with all dependency bytes |
| `prepared` | Existing directory containing `prepared.json`, source roots/wrappers/robot package |
| `scene_ref`, `task_ref`, `quality_spec_ref` | Exact existing ArtifactRef objects |
| `expert` | Explicit existing manual-strategy Python file, audited and executed via existing OS-isolated expert port |
| `expert_class` | Optional safe public Python identifier, e.g. `TaskExpert`; omitted means module-level `run(actions)`, never guessed |
| `strategy_provenance` | `{source_ref: ArtifactRef, basis: nonempty rationale}`; expert bytes must exactly equal source ref |
| `control_profile` | Existing versioned ControlProfile, exactly 120 Hz |
| `expert_budget` | `{timeout_s: positive finite <=3600, max_calls: positive integer <=100000}` |
| `settle_steps`, `max_bytes` | Explicit initialization settle count and Episode recording cap |
| `render_spec` | File with existing RenderSpec schema/views/variants; source scene must match |
| `capture_budget` | `{max_frames, max_bytes, passes}`; bounded positive integers |
| `attempt_id`, `seed` | Fresh explicit logical attempt ID and nonnegative integer seed |
| `interaction_entity_id` | Task-role node with dynamic rigid AssetRecord bbox `[0.047,0.047,0.047]` metres |
| `camera_case`, `quality_case` | One explicit `C1..C6` and `Q1..Q8` case per configuration |
| `task_contract_ref` | Optional source-bound independent task contract |
| `expert_runtime` | Optional existing explicitly acknowledged PRoot config, no implicit isolation downgrade |
| `launcher_args` | Optional exact launcher flags, default headless; actual device must be CUDA |
| `measurement_capture` | Optional boolean, default true; existing Newton solver evidence capture |
| `derived_negative` | Only `missing_segmentation` (Q7) or `time_corruption` (Q8) |
| `export` | Explicit bool, default false; invoke quality-gated training-sample export |
| `export_segment` | Optional `[start_step,end_step]`, one explicit contiguous interval which must exactly match the independent receipt |

RenderSpec is a template before the Episode is sealed: its Episode reference is
rebound only to the actual newly recorded Episode after capture. Physical cameras
use their declared camera IDs; virtual cameras use existing `view.<view_id>` identity.
One baseline variant per view is required. Appearance variants require matched
recapture, not rendering altered pixels or replaying states under an online claim.
The offline `capture`/terminal replay policy is rejected, not silently re-labelled.

A scenario request must provide a genuinely source-bound dynamic 47 mm block and
an existing manual approach/contact/carry/release strategy as appropriate. No new
control algorithm, model call, three-step hold, fixture or action-state teleport
is substituted. The existing `scene_runtime.load_scene` validates AssetRecords,
asset bundle bytes, wrappers and robot descriptor; `record_scene_episode` verifies
TaskIR/request/runtime/URDF source binding and uses `initialize`, `SceneMeasurements`,
`IsaacControlHost` and `EpisodeRecorder`. Initial state writes occur only inside
existing reset/initialization. Online capture never writes joints/root/body state.

## Native object-ID capture

Official source is pinned to IsaacLab v3.0.0 commit
`e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4`:

- [Camera implementation](https://github.com/isaac-sim/IsaacLab/blob/e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4/source/isaaclab/isaaclab/sensors/camera/camera.py)
- [Newton renderer config](https://github.com/isaac-sim/IsaacLab/blob/e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4/source/isaaclab_newton/isaaclab_newton/renderers/newton_warp_renderer_cfg.py)
- [Newton segmentation mapping](https://github.com/isaac-sim/IsaacLab/blob/e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4/source/isaaclab_newton/isaaclab_newton/renderers/segmentation.py)
- [RTX renderer](https://github.com/isaac-sim/IsaacLab/blob/e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4/source/isaaclab_physx/isaaclab_physx/renderers/isaac_rtx_renderer.py)

The source explicitly rejects `instance_segmentation_fast`: the public Camera key
is `instance_segmentation`. RTX translates that name to its fast annotator internally.
Newton declares the same public output and publishes
`camera.data.info["instance_segmentation"]["idToLabels"]`. This is inspected API
source, NOT a successful server run. Renderer config sets
`colorize_instance_segmentation=False`; raw `(1,H,W,1)` integer buffers are saved
as HxW integer NPY without pixel modification. RGB is uint8 HxWx3 lossless PNG.
RGBA/colorized/negative/float label maps are not interpreted as object IDs.

Source scene spawner configs add only `("datafarm_entity", node_id)` semantic tags.
Newton groups shapes by their nearest labelled ancestor; renderer filter is
`datafarm_entity:*`. This is metadata, not an occlusion/geometry/physics change.
ID-to-entity mapping resolves native prim paths using exactly the existing loader's
`/World/envs/env_0/<prim_name(node_id)>` identities and descendant boundaries.
All declared entity IDs must be present, including zero-visible-pixel entities;
no unseen ID is invented. Native `BACKGROUND` is explicit background. Native
`UNLABELLED`/ground can carry `entity_id:null` as explicit unknown ownership, not
be guessed as the target. Unknown paths, missing mappings or unsupported output
remain unreliable/unavailable; the quality gate must abstain rather than accept
3D projections as visibility proof. No depth training modality is introduced.

## Timing, cameras and sealed sidecars

Recorder hooks receive every genuine measured control step. Sampling follows each
view's declared fps/120 stride, starts at step zero, and always captures terminal
step N even when off-stride. Camera poses are computed from this measured state's
entity/link transforms and declared offsets; virtual poses remain explicit. Both
native intrinsic and optical pose readbacks are checked. Capture calls only render
and Camera update; it never advances physics or writes state for replay.

`capture_ref` is `datafarm.observation-capture/1` as in [04](04-observation-quality-gate.md):
`episode_ref`, `scene_ref`, `task_id`, cameras with `camera_id/view_id/variant_id`,
`intrinsics_ref/extrinsics_ref`, and frames with `frame_index/control_step/time_s/
state_sha256/rgb_ref/segmentation{ref,mapping_ref}`. Mapping is
`datafarm.segmentation-mapping/1` with identical bindings, `method:
instance_segmentation`, `reliable`, `labels[{object_id,entity_id}]`, `background_ids`
and reason codes. Original native metadata bytes are separately stored with an
opaque ArtifactRef (USD prim paths must not masquerade as filesystem paths in IR).
Missing segmentation remains empty, not a zero-ID fabricated frame.

**Two extrinsics refs:** Quality sidecar contains periodic + exact terminal samples;
RenderManifest gets separately saved periodic-only extrinsics matching CFR frame
count/index. Off-stride terminal is never appended to CFR video with a made-up
nominal time. Manifest carries raw `rgb_frames` and common Encoder/plan.manifest
contracts. `state_playback` remains `unverified` because no replay was performed.

## Matrix and negative controls

Each C/Q case has explicit source scene/config refs. Case labels are an experiment
plan, NOT a pass verdict. Use fresh attempt directories; do not overwrite previous
failures, raw Episode, PNG, labels or quality receipts.

| Case | Real collection required | Status here |
|---|---|---|
| C1 | One overhead, arbitrary camera identity | NOT EXECUTED |
| C2 | Overhead plus side | NOT EXECUTED |
| C3 | Different raw resolutions/intrinsics | NOT EXECUTED |
| C4 | Physical mounted camera, measured mount pose | NOT EXECUTED |
| C5 | Explicit virtual RenderSpec view | NOT EXECUTED |
| C6 | Legacy Head/Wrist identifiers | NOT EXECUTED |
| Q1 | Visible target, effective genuine motion | NOT EXECUTED |
| Q2 | Physical source-bound occluder obscures target throughout | NOT EXECUTED |
| Q3 | Only one physical camera sees target | NOT EXECUTED |
| Q4 | Genuine transient grasp occlusion with event context | NOT EXECUTED |
| Q5 | Existing expert produces meaningless static/empty actions | NOT EXECUTED |
| Q6 | Existing expert includes bounded static interval | NOT EXECUTED |
| Q7 | Separate derived sidecar removes segmentation only | CPU contract derivation; GPU source NOT EXECUTED |
| Q8 | Separate derived sidecar corrupts timestamps only | CPU contract derivation; GPU source NOT EXECUTED |

Q2/Q3/Q4 are physical scene/interaction experiments, never image erasure, synthetic
zero masks or pixels changed to fool a gate. They require separately prepared,
source-bound scene revisions and matched recapture. Q7/Q8 keep original capture and
Episode refs intact; derived negatives are explicitly labelled
`not_simulator_evidence:true`. Quality event windows/thresholds are task-specific
and sourced; no universal motion/grasp threshold is invented by this runner.

## Evidence, export and readback

Outputs: `isaac-lab-e2e.json`, reference handoff, `quality-input.json`, independent
`quality/quality-receipt.json` + `quality-ref.json`; optional quality-gated
`episode.h5`, exporter stdout/stderr, and `hdf5_readback` in the report. Failures
preserve `capture-partial.json` and already content-addressed raw frames. Evidence
records source config/code/expert hashes, source scene/model refs, seed, actual
GPU compute probe/device, package versions, Torch/CUDA/driver, requested/applied
actuator records and actual q/entity/contact measurements. Component package versions
are recorded separately from source `VERSION` (which can be 3.0.0 while the isaaclab
component metadata is 28.0.0); source version is not inferred from package metadata.

Readback compares every exported numeric State-Action array with original source
values (NaNs included as missing measurements), RGB timestamps/state hashes and
every RGB pixel against its original raw PNG ref. Segmentation must not appear
as a training dataset. An export rejection is BLOCKED, not an automatic downgrade
to unqualified training output. Raw Episode archival is separate from training
sample admission.

## CPU evidence / pending review

Dedicated tests exercise integer-label preservation, invisible explicit ID mapping,
missing/unknown mapping abstention, measured camera mounts, arbitrary virtual views,
raw source hashes, periodic/terminal clocks and separate extrinsics, fresh negative
sidecars and the execute readiness barrier. Fake camera/encoder values are clearly
marked CPU fixtures; fake video is not a real MP4 or GPU evidence.

Local command: `PYTHONPATH=src:tests python -m pytest -q
 tests/test_isaac_qualification_contract.py` (PowerShell uses `src;tests`). Initial
import attempts without those repository paths failed; no installation was performed.
Current dedicated result: **32 passed** in 1.62 s (CPU contracts only). Expanded regression:
**242 passed, 2 skipped, 1 failed** in 62.73 s; the sole failure is the separately
owned camera-transform test's Windows symlink creation (`WinError 1314`, missing
host privilege), not a runner failure. No unrelated test was changed or waived.
Seven-file focused run before final API-fixture additions: **178 passed, 2 skipped** in 59.61 s. Earlier five-file focused run: **139 passed, 2 skipped**. Import linter: **7 kept,
0 broken**. Standing-rule lint: **0 new/known/waived violations**. Instruction-layer
audit: **no errors**. Compilation passed for both new Python modules.
Full GPU matrix, physical interaction/contact/carry/release, server compatibility,
actual video encoding/Quality/HDF5, and independent final acceptance: **NOT EXECUTED**.

## Persistence / source pins

Each raw captured frame writes a separate durable journal under `raw-video/`
BEFORE video encoding. Journals bind frame/control/time/state hash, raw PNG,
native buffer and metadata refs. Final refs are journaled separately. Encoder
failure/abort stops only the runner-owned unfinished encoder processes and keeps
partial video and all raw artifacts. A nonempty capture directory is rejected;
no overwrite or deletion of previous attempts. Sealed Episode setup also records
runner/capture code hashes and qualification config hash/seed/case labels. The
clockless existing `expert_execution_end` event is explicitly assigned to the
latest measured state by the scoped recorder subclass; no grasp/contact/progress
event is invented. All existing timed control events retain their original clocks.


## Final runtime/API review (2026-12-11)

- Dedicated CPU tests re-run: **32 passed**, including mocked official v3 Camera
  configuration for supported/unsupported instance segmentation, explicit missing
  evidence, raw PNG pixel-corruption rejection, and scoped recorder restoration.
- Camera reset requires initialized sensor; cameras are created before the first
  `sim.reset()`. `set_world_poses` takes XYZW in ROS optical convention; captured
  `quat_w_ros`/`pos_w` are read back, not inferred from requested pose alone.
- Instance segmentation metadata is `Camera.data.info["instance_segmentation"]`
  for both inspected Newton and RTX sources. Public fast-name is not used.
- Existing measurement-capture code refreshes source hashes before initialization;
  the scoped recorder rebinds its additive runner/capture hashes after that refresh.
- The source pin check accepts the audit's verified official-codeload tree pin or
  exact git source pin through the same `lab_source_pin` fields; source/package
  version distinction remains explicit. It does not install or change the audit.
- Historical shared-checkout integration briefly imported `evaluate_camera_selection`
  before the Quality module supplied it. That interface is now present; it is **not
  a current blocker**. Separate read-only export review 02 reran the two-file suite
  (**72 passed in 11.94 s**) and reproduced P1/P2 full/segment/CLI rejection and
  complementary-camera export with pixel-exact PNG readback. Report:
  `iteration-04-camera-quality/reports/quality-export-independent-review-02.md`.
  Exporter/evaluator source was not changed by this reviewer. The runner continues
  using the main strict export tool, never bypassing a rejection. CPU readback
  fixtures are not exported/admitted GPU evidence.
- Kit/Newton/RTX startup, effective rendering/device use, complete manual strategy
  interaction, sensor initialization, renderer segmentation reliability and real
  HDF5/quality export all remain **NOT EXECUTED**, pending main server execution.
  Source inspection and mock configuration tests do not establish these outcomes.


## Pinned runtime API / version-boundary recheck (2026-12-11)

Read-only HTTPS inspection used the exact official commit above, not a floating
branch. `SimulationCfg.physics` accepts a physics config; the selected
`NewtonCfg.load_visual_shapes: bool | None` is an official field
(`source/isaaclab_newton/isaaclab_newton/physics/newton_manager_cfg.py:254`).
The existing `cfg.physics.load_visual_shapes=True` is correct for this runner's
Newton MJWarp physics, including when its camera renderer is RTX. It is not a
field asserted on generic SimulationCfg or an arbitrary PhysX config.

`CameraCfg.renderer_cfg` is official. `PinholeCameraCfg.from_intrinsic_matrix`
accepts the flattened matrix, width, height and clipping_range used here.
`PinholeCameraCfg.distortion` accepts `OpenCvPinholeDistortionCfg`; its inherited
`fx/fy/cx/cy/image_size=(width,height)/apply_lens_distortion` are official fields.
With `apply_lens_distortion=False`, coefficients are zeroed while calibrated
OpenCV intrinsics remain in use. This intentionally produces undistorted raw RGB;
no fake image-space lens effect or `instance_segmentation_fast` API is used.

A real semantic provenance defect was found and minimally repaired in the runner:
previously `RenderManifest.engine.isaac_lab` came from installed distribution
metadata (`28.0.0`), although scene/backend release is `3.0.0`. The existing IR
validator accepts **either** nonempty string; there was no reproduced validator
rejection and no IR change was necessary. Now `manifest_engine_versions` sets
`isaac_lab=3.0.0` from the audited source release/pin, separately records
`isaac_lab_component_version=28.0.0`, and retains actual Newton/Sim package version.
Full installed distribution metadata stays unchanged under report provenance.
Missing required package metadata or wrong source pin fails rather than inventing
versions. CPU tests call the actual common `plan.manifest`/IR validator for both
Newton and RTX engine records, including the old 28 string acceptance control.

No official runtime modules, Kit/GPU startup or server physics were executed in
this API recheck. Official source plus mocked camera and actual IR CPU contracts
are not native renderer/sensor qualification.

Final post-version-repair dedicated CPU run:
`PYTHONPATH=src:tests python -m pytest -q -p no:cacheprovider tests/test_isaac_qualification_contract.py`
(**PowerShell:** `src;tests`): **39 passed in 1.63 s**. The seven additional
executions cover both actual RenderManifest validators and fail-closed version
provenance inputs. These supersede the dedicated 32-test count above; earlier
regression evidence remains historical and is not relabelled as a new run.

Camera fixture assertions were then strengthened to compare the exact official
renderer_cfg and all OpenCV intrinsic/image-size/distortion arguments. Latest
dedicated rerun after that assertion change: **39 passed in 2.43 s** (CPU only).


## Explicit expert entrypoint repair (2026-12-11)

Actual config compilation revealed a runtime-blocking entrypoint mismatch: the
unchanged reused manual source defines `class TaskExpert` / `run(self, robot)`,
while an omitted class name requires module-level `run(actions)`. The existing
policy correctly rejects that mismatch; prior CPU tests had not covered this
source entrypoint. The earlier commit-readiness review was therefore incomplete.

Set `"expert_class": "TaskExpert"` explicitly in configs using that original
strategy. `resolve_inputs` now passes the same class name to `precheck_expert`
that `record_online` passes to isolated `run_expert`. Omission keeps the existing
module-level API. Unsafe/empty/null/keyword/attribute-path names fail before source
reads. No automatic class discovery, wrapper generation, strategy edits, audit
weakening or isolation fallback was introduced; source_ref byte equality and
expected_source remain enforced. Config generators must add the explicit field;
this workstream did not modify the separately owned runtime config compiler.

CPU regression embeds the exact existing run-local manual bytes with SHA256
`4027ed63be3ec40f7c0d79478c41145ee282a162841026936e264de612ccbda6` and proves the default audit rejection
and explicit TaskExpert audit acceptance. Additional spies exercise the actual
resolve_inputs audit boundary and scoped recorder executor class/source/budget
binding; no manual motion or simulator execution occurs in those tests.

Post-entrypoint-repair dedicated run: **54 passed in 1.64 s** (CPU only).
Previous 39-test/commit-readiness evidence predates the actual class-entrypoint
regression. Source entrypoint now supports the explicit original TaskExpert;
main must emit `expert_class` in corresponding configs. G4 remains NOT EXECUTED.


## Real startup parser failure / repair (2026-12-11)

User-reported actual startup02 failed in both modes at zero physics steps because
the pinned current `add_launcher_args` no longer declares CLI `--headless`.
Previous mocked Camera/CPU tests and source-only review did not cover this entry
parser. This invalidates the earlier assumption that default launcher flags were
runtime-safe; neither failure is evidence of a GPU/solver failure after stepping.

The runner now uses strict `parse_launcher_args`: if the official parser declares
`--headless`, it parses it unchanged; otherwise only the exact legacy flag before
`--` is removed from argv and explicitly sets `launcher.headless=True`. Other
unknown flags, abbreviations, `--headless=true`, and tokens after `--` remain
errors. `--viz none`, device and Kit arguments are preserved, not silently dropped.
Omitting `launcher_args` keeps the default explicit headless request; supplying an
empty list uses official defaults. No HEADLESS environment or server source is
changed. The native launcher decides its internal headless state; this shim only
bridges the removed legacy CLI flag into its existing namespace input.

Runtime sidecar is separately versioned as `R/runtime/startup-diagnostic02.py`.
Prior startup01 source, logs and zero-step failures remain untouched. Repaired
parsing is CPU contract evidence only; rerunning actual server startup/32 GPU
steps is pending. G1 remains FAIL and G4/full qualification NOT EXECUTED.

Post-launcher-repair dedicated CPU result: **67 passed in 1.63 s**.
Runtime revision02 CPU sidecar contracts: **20 passed in 0.33 s**. These are parser/
source/fixture checks, not successful native startup. Earlier startup01 real
zero-step failures remain unchanged. Revised source must be copied and rerun by
the server workstream; G1 FAIL / G4 NOT EXECUTED are not relaxed.


## RTX process-bound USD import repair (2026-12-11)

Actual independent library-order03 evidence was read from the run workspace:
`environment/library-order03/library-order-diagnostic.json`, worker.json and
process-library-environment.json. Official-preimports control exits127; explicitly
bound Kit USD child exits0 and completes3 SimulationApp updates, **0 physics steps**.
Tf/Usd originate from the installed isaacsim-kernel Kit extension. This is evidence
for the loader-order repair, not a full Episode or successful visual qualification.

The qualification CLI now selects a **single fresh RTX child** only after the
unchanged strict `readiness` check passes. The parent still resolves source-bound
scene/task/expert/RenderSpec contracts. `isaacsim` and `isaacsim-kernel` metadata
must both be6.2.0.0 (local build suffixes are retained). Selection uses exact
`distribution('isaacsim-kernel').locate_file('isaacsim')`; it requires exactly one
`omni.usd.libs-*/bin/libusd_tf.so` and one `omni.usd.libs-*/pxr/Tf/__init__.py` from
one extension plus installed `kit/kernel/plugins`. No newest-version guessing,
package changes, source changes, downgrade, global loader change or CPU fallback.

`rtx-process-binding.json` records paths/library+Tf hashes, audited release3.0.0/
e3f7 pin, actual package versions, config/runner hashes, readiness receipt,
parent PID and original/child LD_LIBRARY_PATH. Parent prepends the two verified
paths to a **copy** of its env, retaining the original nonempty loader string
exactly, before launching the same CLI with `-I -B` and an internal binding path.
Parent env is not modified. stdout/stderr and exact exit status are durable files;
nonzero exit is a failure, not a retry or alternate execution path.

Worker rechecks strict readiness and source contracts, validates exact binding
against its selected installation/config/source/readiness and parent PID, and
requires the expected startup env. It inserts the verified extension root in
sys.path and loads Kit `pxr.Usd/Tf` **before** runtime Torch and official imports
that can reach Camera. Actual Tf file/hash and Usd origin must match. Already
loaded foreign pxr or `/proc/self/maps` libusd entries fail; no module deletion,
reload or mid-process LD_LIBRARY_PATH switch is attempted. Provenance retains the
binding and actual loaded sources in `isaac-lab-e2e.json`. Parent checks that exact
binding again on successful child report readback.

The internal worker path never launches another child, preventing loops. It is
rejected for validate/review/non-RTX modes or wrong output/binding path. Direct
RTX `live_run` without fresh-process preload is rejected before runtime imports.
Newton Warp keeps its original in-process path and does not select/preload Kit;
Native paths, online_capture, export/evaluator, official source/physics and server
metadata were not changed. Audit FAIL is still rejected in parent and worker;
startup diagnostics do not grant qualification readiness.

Dedicated CPU run after this repair: **100 passed in2.64s** with
`PYTHONPATH=src:tests python -m pytest -q -p no:cacheprovider
 tests/test_isaac_qualification_contract.py` (PowerShell uses `src;tests`). New
checks are filesystem/metadata/import-order/process spies only: no installed
Isaac/USD/native Camera/physics execution is used. Negative checks cover missing,
ambiguous/mismatched artifacts; missing/wrong package versions; loaded foreign
pxr/libusd; loaded wrong Tf/Usd; worker binding/PID/config/source/readiness/env
mismatch; nonzero child exit without retry; strict FAIL/wrong-pin barriers; direct
RTX bypass rejection; and unchanged Newton routing. A Windows path-spy assertion
initially failed to recognize `/proc/self/maps`; `as_posix()` fixed that CPU test,
then the suite passed. Ruff check could not run: local interpreter has no ruff
module; no dependency was installed. AST and CLI help checks are separate software
checks, not GPU readiness.

Actual startup04 (immutable diagnostic03 SHA aecdd59...) was separately read:
both modes completed32 steps and exited0, native cube floating=true/fixed=false.
The cube ends at z=-0.109700m with vz=-2.616m/s; missing explicit cube collision
means ground-contact quality is **not established**. Kit RTX RGB/RGBA/IDs are all
zero. Main reports Vulkan ERROR_INCOMPATIBLE_DRIVER and missing libGL.so.1 / GPU
foundation failure: no pose-only cause or visual PASS is asserted. Diagnostic04
is a separate collision-only candidate; orientation is unchanged and no orientation
candidate is authorized here. Graphics recovery and startup05 are main-owned.
Neither startup result is a complete task Episode/Quality/HDF5 qualification.

**Production RTX repair: native execution NOT EXECUTED. G1 remains FAIL; G4 full
qualification NOT EXECUTED.** Strict readiness must first pass independently;
then main must run the current source and verify actual Episode/raw capture and
export. The earlier 67-test count remains historical, not new runtime evidence.


### RTX child wall cap and final software check

The one RTX child has an explicit fixed **600s** wall cap covering startup,
expert, capture/render and export together; a larger expert budget does not
extend this cap. Timeout is a failure, never a retry/CPU fallback. Python
`subprocess.run(timeout=600)` kills and waits for **only the child it launched**,
not unrelated processes. The helper does not enumerate or kill other jobs.
`rtx-worker-process.json` records timeout/error/command/binding hash while existing
worker progress, capture report and raw artifacts remain unchanged. This is not
an environment/graphics/qualification PASS; startup05 RTX RGB is still allzero
per main's report and graphics recovery is separately owned.

Expanded four-file run:179 passed,2 skipped,5 failed in18.62s. All five failures
are the separately owned native visibility tests importing unavailable local
mujoco. No dependency was installed, test skipped, failure waived or foreign file
changed. The dedicated runner suite is the submission test; main reruns its
8-file integration suite in the configured environment.


Final post-wall-cap dedicated suite: **101 passed in2.72s**; AST checks passed.
Submission source is frozen for main integration testing (no native execution):

- tools/isaac_lab_qualification.py SHA256:
  `2fb5beea61f5c3ecfb5c9697b08f15caa7a534a707fe1f5b7315c2961c44c265`
- tests/test_isaac_qualification_contract.py SHA256:
  `4a71be0a5a0d8af7ca97c0c0e7341db0263fbb5901ca82b97f3fb193096edab8`

Only these two files and this additive docs05 section changed for the production
repair. online_capture, export/evaluator, Native paths and official/server files
were not modified. Actual RTX Episode/Quality/HDF5 execution remains NOT EXECUTED;
G1 FAIL is still a blocking readiness barrier. No commit/push/PR was performed.

## Software-only continuation: source-bound online HDF5 audit

Current user instruction defers actual Isaac Lab/GPU tests and every
server-dependent stage. Software regression is not runtime qualification. Do not
retry SSH, install remote environments or generate experiments during this pass.
Full G1/G4 and the genuine C/Q capture matrix remain **NOT EXECUTED — user-deferred**;
previous failed attempts are retained, not reclassified as PASS.

The online quality-export auditor previously compared numeric State-Action data,
RGB pixels, time and state hashes, but did not independently verify camera poses,
complete selected-frame coverage or the final observation/action interval. This
is separate from the offline `episode-hdf5/2` terminal-subgroup repair.

The revised `readback()` requires caller-supplied sealed `episode_ref`,
`receipt_ref` and `capture_ref`. The Episode argument must equal the sealed source;
the receipt is authenticated and re-evaluated, and the capture must match the
same Episode, task and scene. A sample's own HDF5 attributes are not an authority
for selecting a different source, shorter interval or fewer cameras.

It checks the exact quality training-sample schema, full dataset paths and
source metadata, state/action/contact/event content and training action mask.
Per selected stream it checks source identity, original intrinsics/extrinsics,
frame indexes, control steps, timestamps, state hashes, raw PNG refs/pixels and
all adjacent action intervals. The first and final context observations are
required, including an off-stride terminal sample and the last action tail.
Independent cameras retain their own sampling clocks; only an explicitly shared
sync group requires matching clocks. Explicit subsets and contiguous admitted
segments retain their source indexes/context. State-Action-only exports remain
separate and do not acquire RGB admission by implication.

`finish_pipeline()` passes the actual just-produced Episode/capture and separate
quality receipt to the auditor. The reader's `READ_BACK` result means only
source-bound training-sample integrity. It does not certify successful grasp,
real Isaac startup/GPU, reviewer isolation or research utility. CPU tests use the
real quality exporter and tiny deterministic HDF5/PNG fixtures, not simulator
outputs. Exact collected test/CI results will be recorded in
[the daily status](../DAILY-STATUS.md); old CI passes do not certify a newer patch.

The online auditor follows the existing≤1e-9 Quality Gate tolerance only for
capture-vs-Episode time; exported HDF5-vs-capture values remain exact. Link-level
inspection rejects undeclared/aliased hardlinks and never follows soft/external
links. Both are software contract fixes, not changes to physics or task criteria.

## Resume on server25262 — readiness still blocked

The later endpoint supersedes unavailable-server deferral, not acceptance criteria.
Actual new-server Native production exits2 at its L3 prerequisite, before run.json.
The full Isaac runner, C1–C6/Q1–Q8, sealed Episode, online RGB and admitted HDF5
readback remain NOT EXECUTED. Do not retry production until independent readiness
PASS. Separate CPU-suite283/341 passes are reported in06. See01 for sandbox,
NVIDIA graphics and raw-metadata blockers, and07 for the current gate matrix.


## Current PRoot selection and verified runtime — 2026-12-11

The latest direct human correction selects **PRoot instead of bwrap for the current
scene-expert execution**. Earlier NOT SELECTED/bwrap-only blockers are historical;
no longer require bwrap repair as the only route. No implicit fallback or Codex
sandbox change. Existing explicit `expert_runtime` routing is used; no Harness rewrite.

Server47c0843: private PRoot5.1.0/Python3.12.3/nonroot65534 runtime;
actual IPC04 **8/8 PASS,exit0** (module/class host-stub IPC plus qualified negative
and host-integrity checks); existing PRoot regression **31passed,0skipped,9.25s,exit0**.
Independent review01 ACCEPTS those finite claims, without independent runtime replay.
Original false-FAIL probes and actual early setup failures remain retained.

Runtime is **weak isolation**: security_boundary/readonly_enforced/network_isolated/
pid_isolated=false. Host retains simulator/Judge/store; no secret containment or
bwrap-equivalence claim. Snapshot mutation is detected, not prevented. Private
libtalloc and copied Python resolve loading/nonroot access, without modifying old
0700 directories or global Python/torch/CUDA/driver. Tests are not physical episodes.

Current remaining blockers: NVIDIA graphics/ICD/Vulkan failure and unwaived raw
Isaac Lab/Sim dependency conflicts. Full G1/G4 remain BLOCKED, real Isaac C/Q,
Episode/RGB/IDs/quality/HDF5/readback NOT EXECUTED. The existing qualification runner
already forwards explicit `expert_runtime`; independent readiness is still required.
Old `reproduction.py native` bwrap-only L3 failure is separate and remains FAIL;
verify NOT EXECUTED. No merge/tag/freeze/Phase4/training.

[Raw runtime evidence, hashes, independent review and minimal rerun](../../../evidence/phase3-iteration-04/proot-runtime-20261211/README.md).
Tested server HEAD47c0843, not documentation HEADb692490; src/tools/tests are identical.


## Private graphics recovery and current CI — 2026-12-11

New actual server evidence supersedes the earlier limited graphics-absence claim:
exact580.95.05 files exist under persistent private storage. ExplicitGLXICD fails;
with the same full driver/library path, functional driver-selection change to EGL
ICD makes Vulkan enumerate RTX5090,exit0 (diagnostic verbosity/output also differ).
Saved private config repeat PASS. StandaloneNVIDIAEGL1.5/GL4.6pbuffer renders/reads
exact32×32RGBAred pixels,exit0; separate review decodes every pixel and hashes.
**This is not IsaacRTX, Vulkan-rendered pixels, raytracing or physical execution.**
Original loader/type failures and report-before-corrections retained. Scoped old
runtime metadata/interpreter checks mean currentIsaacclosure NOT QUALIFIED, not
comprehensivepackageabsence. Optionalsymbolmessages are not provedrootcause.

Tested server47c0843; local96ee524src/tools/tests identical. Both96ee524 fullCI
SUCCESS: push48784274678=2900passed/35skipped/161subtests/662.61s;
PR48784282266=2934passed/36skipped/161subtests/709.63s. Different trees, skips notPASS,
no added denominator. This documentation commit has separate pendingCI.

PRootremains selectedweakruntime, not bwrap-only. CurrentVulkan/EGLprivatepathPASS;
fullG1/G4stillBLOCKED by unwaivedstrictRawDependencyConflict and unqualifiedcurrent
Isaacruntime. C1–C6/Q1–Q8/Episode/RGB/IDs/quality/HDF5NOTEXECUTED. No globalpackages,
newGPUallocation/physicalcapture/API/training. No liveownedcanary, SSHclosed.
No merge/tag/freeze/Phase4. [New raw evidence/review/rerun](../../../evidence/phase3-iteration-04/graphics-egl-recovery-20261211/README.md).
