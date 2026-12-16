# Isaac Lab online qualification runner

**Full Phase 3 qualification: INCOMPLETE.**
Environment qualification, startup/graphics diagnostics and CPU contracts are not full qualification. No
training, real-ready data or general physical-task success is claimed.

## Final-gap verification status (2026-12-16)

New Q2/Q3 qualify the native-instance mapping/filtering implementation, not
historical captures. Missing mapping remains unknown, not zero-pixel occlusion.
Original failures and historical sections remain preserved. This status uses
verified execution records and the current handoff; it does not add acceptance
criteria or claim a new remote verification by the documentation editor.

**Current user scope: Q4 code review only; real-Q4 demonstration excluded from
the closeout gate.** Independent review confirmed the per-invisible-run recovery fix in70c3b1d; Q4 code-review is
**PASS**, within code-review scope; the review is complete. Freeze readiness is
conditional on final validation and delivery audit. Archive688 receipt/cleanup
is confirmed below; archive verification does not itself complete the final audit. Historical real Q4 remains not demonstrated, not an overall FAIL solely
for that reason under this revised scope. No real recapture/shutter plan is
required. Do not call the stage complete or freeze/merge/tag/launch Phase4 now.

| Final gap | Observed result | Scope / remaining work |
| --- | --- | --- |
| C6 wrist extrinsics | Independent parent-Link + URDF reconstruction:28 matrices, max error1.2911e-6 within existing1e-5 tolerance | Independently measured parent poses, not candidate camera matrices as truth. Scoped PASS. |
| C1 single camera |49 states /48 actions;13 periodic plus one independent terminal RGB/seg sample;14 pixel-exact HDF5 samples, clocks/extrinsics/tail[44,48] checked | Scoped capture/readback PASS; overall CLI exit2/CAPTURED_UNQUALIFIED retained, not task evaluation PASS. |
| Q2 full occlusion |642/645:target native ID known in all14 samples, zero pixels; Quality rejects and export refuses | New filtering PASS only; historical unmapped runs remain unqualified. |
| Q3 view selection |644/646:both views reliably mapped;overhead visible, side invisible;only overhead exported,14 RGB samples independently read back | New selection/readback PASS; original LOCAL_IK_NONCONVERGENCE retained. |
| Historical real Q4 —678 |678:669 states /668 actions, release477;Quality PASS but occlusion_tolerated=false;169 pixel-exact HDF5 samples including terminal and actions0..668 | Completed capture/export/readback;historical real Q4 not demonstrated, excluded as a current gate;original IK failure and terminal exit2/CAPTURED_UNQUALIFIED retained. |
| Historical real Q4 —686 |Terminal exit2;662 states /661 actions, release479;501 raw RGB samples,167 per each of3 views including terminal;native IDs reliable throughout;2 views always visible,1 always zero;Quality event[455,503] PASS but occlusion_tolerated=false | Quality-selected2-view export PASS;independent READ_BACK PASS for334 pixel-exact samples (167 per selected view including terminal). Historical real Q4 not demonstrated, excluded as a current gate. Raw501 and exported334 are distinct counts. |
| Q4 current code review |Independent review found and confirmed the per-invisible-run visible recovery fix in70c3b1d | Code review PASS;4 edge regressions and30 selected tests PASS. 396 affected-suite tests PASS; final CI, environment retest and audit remain, not another real-Q4 experiment. |
| Independent restoration |679:actual clean-directory restore/verify PASS for1159 files /276,179,517 bytes;107 pixel-exact HDF5 samples from restored store, full actions0..420 | Scoped PASS; existing isolated interpreters reused, not fresh Isaac installation or strong sandbox. |

Earlier660 measured release303 (421 states /420 actions), with107 pixel-exact
head-only HDF5 samples and tail[416,420]. Quality PASS but no tolerated transient
occlusion. Offline RTX state replays667/671/672/674/681 remain diagnostics, not
new physics or online capture. All-visible, all-invisible or disappearance without
recovery does not establish bracketed transient occlusion. Do not relabel these
or678/686 as real-Q4 PASS. They remain historical evidence, not a current
real-demonstration gate; main owns closeout and the separate code-review result.

### Current source and validation checkpoint

Production fix: `70c3b1d`. Pushed documentation checkpoint: `1e894f9`.
The latter's CI workflows [49760192343](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49760192343)
and [49760202125](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49760202125)
have both completed **SUCCESS**, as reported in the latest user/main-agent
handoff. This validates the pushed1e894f9 checkpoint, not these uncommitted
documentation edits or the next commit. Earlier documentation commit
`a973d2e` passed both full CI workflows:4775 passed /37 skipped /161 subtests.
The new production source passed396 affected tests in104.97s; Q4 independent
code review is PASS. The next documentation commit's CI, terminal environment retest and delivery
audit remain open.
See [source-bound final validation](#source-bound-final-validation) for the current
HDF5, archive and retained server failure records. The documentation editor has
not independently rerun these tests; the current checkpoint is supplied by the
main agent/user handoff.

### Historical software checkpoint —643 /0af71ea

Production/test source `5fc58c6cb7630478bb4840508b1ffbf99a516de9` passed full
software643:4779 passed,29 skipped,161 subtests,3 warnings. Docs HEAD at this
status checkpoint is `0af71eaa25a8773559ebed4a1d8fbc0aea021595`; workflows
[49745347826](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49745347826)
and [49745354299](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49745354299)
completed SUCCESS. Earlier94185c5 CI is historical. These results do not qualify
subsequent uncommitted docs, skipped paths, universal multithreaded fork safety,
physical-task success or the subsequent Q4 repair. Q4 code-review PASS is supported
by the new-source evidence above, not this historical checkpoint. Final validation
and delivery audit remain: **no Phase4, merge or tag**.

Earlier scoped validation (not the current nine-file retest):9 server fixture tests PASS with explicitly configured
`MUJOCO_GL=osmesa`,11.53s,without installing dependencies;selected Windows
regression30 PASS,18.26s. Lint/audit PASS;21 documentation links checked,0 missing.
Original unset-`MUJOCO_GL` setup failures remain in the external reports, not as
current missing-dependency claims. These scoped retests do not rewrite those
results, replace643 or establish all-regression/Phase3 PASS. Q4 code review is
PASS; final CI, environment retest and delivery audit remain pending.

### Current G1–G5 coverage versus historical matrices

| Gate | Current supported scope | Boundary |
| --- | --- | --- |
| G1 | PASS with approved named dependency-metadata exceptions | Raw Isaac pip FAIL retained; PRoot is weak path isolation, security_boundary=false. |
| G2 | C1/C2/C6 scoped PASS | Not every C3/C4/C5 or arbitrary camera configuration; historical initial matrix is not a current verdict. No extra experiments required by this final-five-gap scope. |
| G3 | New Q2/Q3 and other recorded scoped checks PASS;Q4 code-review PASS | Real-Q4 demonstration excluded by current user instruction;historical absence of transient occlusion is preserved, not an overall FAIL solely on that basis. |
| G4 |596 same-source recording, capture, Quality, formal evaluation entry, export and independent readback:engineering-scope PASS | EXECUTION_TIMEOUT:LOCAL_IK_NONCONVERGENCE, success=null and uncomputed task predicates retained; no fresh CaP strategy or new provider-call claim. |
| G5 |396 current-source affected tests PASS; a973d2e full CI PASS; verified archives and clean-dir restoration | Both1e894f9 CI workflows SUCCESS; next documentation commit CI and terminal server environment retest pending; final delivery audit incomplete. Historical643 does not cover70c3b1d; no whole-stage PASS or merge recommendation yet. |

### Verified private archives

Jump-host archive root (not a local path on every machine):
`D:/FYP/Result/datafarm-phase3-runtime23/resource-reliability543`.

| Archive / evidence | Bytes / scope | SHA256 |
| --- | --- | --- |
| q4-full-closure684.tar.gz |167,468,043 compressed;1734 files /466,909,526 payload bytes;complete678 closure |56138baed22e5831ce6ffe5299cb5f537f30984a3967ed626215610700d84f36 |
| Inner q4-closure684/resources.tar |Actual resource archive inside684 |80ecf1044b93a487c62f79bb36ea6de170481463773fe6011427311a2b431ae8 |
| q4-full-closure668.tar.gz |41,869,222 compressed;1159 files /276,179,517 payload bytes |807a33a1f1519d01eed5041035f8405a36713c75b2754b5bd6da73546e0fe19d |
| Inner package668 |Actual resource archive inside668 |29130e903c09c58de20ea34e4799291152b8a664d74b85c69b470926f1d08dad |
| q4-offline-diagnostics676.tar.gz |32,691,338 compressed;offline diagnostics, not resource restore input |a4c0802a0e063ab1a98a710e7bd03135d58da2dd1c4816dfd9c33b6fa9fb03e8 |
| q4-restore-evidence680.tar.gz |111,338 compressed;679 restore/verify and107-pixel readback evidence |7d59946c00a2c89d542c936798157fd751daad531b1f3284394be1de35acf035 |
|678 HDF5 |169 pixel-exact independent readback including terminal, actions0..668 |5198c7f38e87cecbbf8b27e8f353bfce51da32a93628653d8df8722e77b18980 |
|686 HDF5 |Quality-selected2 views;334 pixel-exact independent READ_BACK samples,167 each including terminal |365788157d387fbffcad1b6b3d1ded2b1e6da180d944415bc4d79035112ff23f |
|686 independent readback report |Completed READ_BACK;not Q4 acceptance or proof of a new archive |d1ac5de34e693df9fda5d5f30132ca88b438558f90d8a9c9d9c273e9bfdbf1bc |

`q4-full-closure684-jump-verification.json` records PASS including169-pixel
HDF5 verification with the hash above. Source/jump hash checks and readback are
complete; temporary extraction was deleted. This is archive verification, not
an independent clean restore of684 or Q4 acceptance. Retain668's
`q4-full-closure668-jump-verification.json` as well. Main verified the actual
jump directory: C1 archive is `phase3-final-c1-610.tar.gz` (344,961 bytes), and
shared robot/assets archive is `phase3-restoration-assets632.tar.gz`
(52,464,426 bytes), both under the jump-host root above. This resolves the610
filename uncertainty; main owns the external reports and archive handoff.

Closure688 production manifest/pack PASS, without rerendering:2217 manifest
resources /486,471,313 payload bytes;63,963,125 compressed bytes. Source outer SHA256:
`ed62ca73ed77b618462c1eb70f4875a07b8f72dce05d373210610d028b7e7196`;
inner SHA256:
`454b840a55c14e23f1c22eea8e78eb5fb74403a0d9231b9bed9605883c5d6390`.
Archive filename is `q4-full-closure688.tar.gz`;inner member is
`q4-closure688/resources.tar`, under the jump-host archive root above.
Jump outer/inner SHA256 verification and HDF5/report readback are now **PASS
within that archive-verification scope**:HDF5 matches686 SHA256
`365788157d387fbffcad1b6b3d1ded2b1e6da180d944415bc4d79035112ff23f`,
and the report records READ_BACK334. Jump verification receipt is written and
temporary extraction cleanup confirmed (`VERIFIED688CLEANED=True`). No clean
restoration of688 or completed Q4 code review is inferred.686 terminal334-pixel
READ_BACK remains complete;688 archive verification does not change Q4's
`occlusion_tolerated=false`.

## Restoring the current evidence closure

Use a verified copy of the private archive on the restoration host, a pinned
checkout and its existing isolated Core environment. The commands below are a
portable POSIX-shell recipe, **not commands executed by this documentation edit**.
Set CORE_PYTHON to that environment's absolute interpreter path and OUTER to the
actual copied archive path; do not substitute jump-host Windows paths on Linux.
WORK must be a fresh absolute owned directory outside Git, on a filesystem that
supports the tool's atomic publication (historical NFS EINVAL is not waived).

For684 use the following exact selection. For668 replace OUTER and the three
hash/member assignments with the668 filename, outer hash, member `package668`
and inner hash in the table. For688 use `q4-full-closure688.tar.gz`, its verified
outer hash above, member `q4-closure688/resources.tar` and its inner hash above.
This is a restore recipe, not evidence that688 has actually been restored.
Neither outer diagnostic bundle nor diagnostics676 is directly a resource tar.

```bash
set -eu
: "${CORE_PYTHON:?Set the existing isolated Core interpreter}"
: "${OUTER:?Set the copied q4-full-closure684.tar.gz absolute path}"
: "${WORK:?Set a fresh absolute owned directory outside Git}"
OUTER_SHA=56138baed22e5831ce6ffe5299cb5f537f30984a3967ed626215610700d84f36
MEMBER=q4-closure684/resources.tar
INNER_SHA=80ecf1044b93a487c62f79bb36ea6de170481463773fe6011427311a2b431ae8
mkdir -- "$WORK"                    # Refuses an existing WORK.
INNER="$WORK/resources.tar"
DEST="$WORK/restored"               # Must not already exist.
ROOTS_JSON="$WORK/roots.json"
VERIFY_JSON="$WORK/verify.json"
BINDINGS_JSON="$WORK/bindings.json"

# Check outer bytes; select exactly one regular-file member.
# Stream only its bytes, without extracting paths/links from the outer archive.
"$CORE_PYTHON" -I - "$OUTER" "$OUTER_SHA" "$MEMBER" "$INNER" "$INNER_SHA" <<'PY'
import hashlib, shutil, sys, tarfile
from pathlib import Path
outer, expected_outer, member, inner, expected_inner = sys.argv[1:]
def digest(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()
if digest(outer) != expected_outer:
    raise SystemExit('Outer archive SHA256 mismatch')
with tarfile.open(outer, 'r:gz') as archive:
    matches = [m for m in archive.getmembers() if m.name == member]
    if len(matches) != 1 or not matches[0].isfile() or matches[0].size <= 0:
        raise SystemExit('Expected one nonempty regular resource-archive member')
    with archive.extractfile(matches[0]) as src, Path(inner).open('xb') as dst:
        shutil.copyfileobj(src, dst, length=1 << 20)
if digest(inner) != expected_inner:
    raise SystemExit('Inner resource archive SHA256 mismatch; retain failed copy')
PY

"$CORE_PYTHON" -I tools/reproduction_resources.py restore \
  --archive "$INNER" --destination "$DEST"

# Derive exact root names from the restored manifest; do not guess or reuse
# original run directories. Each root maps to DEST/payload/<root>.
"$CORE_PYTHON" -I - "$DEST" "$ROOTS_JSON" <<'PY'
import json, sys
from pathlib import Path
base = Path(sys.argv[1]).resolve(strict=True)
manifest = json.loads((base / 'manifest.json').read_text(encoding='utf-8'))
names = {r['root'] for r in manifest['resources']} | {r['root'] for r in manifest['artifact_stores']}
roots = {name: str(base / 'payload' / name) for name in sorted(names)}
with Path(sys.argv[2]).open('x', encoding='utf-8') as f:
    json.dump(roots, f, indent=2)
PY
"$CORE_PYTHON" -I tools/reproduction_resources.py verify \
  --manifest "$DEST/manifest.json" --roots "$ROOTS_JSON" --output "$VERIFY_JSON"
"$CORE_PYTHON" -I tools/reproduction_resources.py bindings \
  --manifest "$DEST/manifest.json" --roots "$ROOTS_JSON" --output "$BINDINGS_JSON"
```

Require PASS and the expected file/byte counts; inspect `bindings.json` for
restored ArtifactStore paths and frozen locator mappings. Creating bindings is
not proof that a consumer used them. Never rewrite the sealed Episode/Judge or
point readback at the original store to manufacture independent restoration.

Run679 actually restored668 into clean `/tmp/datafarm-q4-restore679`, then
separately verified1159 files /276,179,517 bytes, exit0; manifest SHA256
`9d23e7df5ae578c58e6007d3a3334cc8f9ca5c8abf3f7ecec0c720ace9e999cbf`.
The actual quality-training HDF5 readback from the restored store passed107
pixel-exact head samples including terminal and full actions0..420. This is
`datafarm.training-sample-hdf5/1`, not offline `episode-hdf5/2` and not a new
physics run. The existing `tools/isaac_lab_qualification.py::readback(path, None,
store=..., episode_ref=..., receipt_ref=..., capture_ref=...)` requires the actual
restored store and sealed external refs, and re-evaluates Quality before source
readback. Use the run's recorded arguments/refs; no guessed filenames or ref IDs.
An offline state-replay diagnostic or mismatched camera_convention audit cannot
replace this check.686 subsequently completed terminal exit2 with Quality-selected
two-view export PASS and independent334-pixel READ_BACK PASS; this does not
change its `occlusion_tolerated=false` result or establish Q4 acceptance.

These closures are not a fresh environment installer. The earlier environment
handoff separately indexes source closure650 and shared robot/assets632. Reuse
the isolated runtime profiles; never install Isaac dependencies into Core/MuJoCo.
See [backup/restore](../../reproduction/05-backup-restore.md) and
[portable reproduction entry points](../../reproduction/06-reproduction-entrypoints.md).

## Entry points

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

## Judge CLI measurement transport policy

In an installed DataFarm environment, run the module from the checkout (or use
`PYTHONPATH=src` for a source-only CLI invocation). The optional
`--measurement-transport-policy PATH` belongs **after the subcommand**. It is
supported by `build`, `verify`, `evaluate`, `attach`, `bind-episode-contract` and
`evaluate-recorded`. Resolve paths in the executing environment; no machine-specific
paths or credentials are required by this interface.

The following POSIX-shell example uses caller-supplied paths. `NEW` is a fresh run
directory containing the exact source-bound build inputs; `STORE` contains their
artifact closure. `POLICY` is an existing policy file, and `BUNDLE`/`ANCHOR` must be
read from this build's actual frozen result before the binding/evaluation commands.
`episode-ref.json` must come from the subsequent **new** Isaac recording, not from
an older unbound Episode.

```bash
python -m datafarm.entry.judge_cli build \
  --task "$NEW/task.json" --scene "$NEW/scene.json" \
  --observations "$NEW/observations.json" --cases "$NEW/cases.json" \
  --provider-config "$NEW/provider-config.json" --work "$NEW/judge-build" \
  --measurement-transport-policy "$POLICY"

# Continue only after checking status=frozen, ready_for_cap=true and the freeze anchor.
python -m datafarm.entry.judge_cli bind-episode-contract \
  --store "$STORE" --bundle "$BUNDLE" --freeze-sha256 "$ANCHOR" \
  --task-ref "$NEW/task-ref.json" --scene-ref "$NEW/scene-ref.json" \
  --output "$NEW/contract-ref.json" --measurement-transport-policy "$POLICY"

# Put the complete contract ArtifactRef into the new qualification request's
# task_contract_ref BEFORE recording. Then evaluate its sealed Episode independently.
python -m datafarm.entry.judge_cli evaluate-recorded \
  --store "$STORE" --bundle "$BUNDLE" --freeze-sha256 "$ANCHOR" \
  --episode-ref "$NEW/episode-ref.json" --contract-ref "$NEW/contract-ref.json" \
  --output "$NEW/judge-verdict.json" --measurement-transport-policy "$POLICY"
```

Use the same explicit policy for recording and Judge consumption of policy-bound
measurements. Its format is `measurement-transport-limits/1` with a `limits` object
containing all five positive integer fields: `max_input_bytes`,
`max_expanded_bytes`, `max_nodes`, `max_depth`, and `max_catalog_entries`.
The existing [policy loader](../../../src/datafarm/kernel/measurement_transport.py)
and [codec validator](../../../src/datafarm/kernel/measurement_geometry_codec.py)
remain authoritative for bounds. Invalid/unreadable policy files fail before
command dispatch. The policy scope covers the invocation's input validation,
construction/binding/evaluation and output writing, and restores the enclosing
scope on exit. Omitting the flag explicitly uses the strict default `None` scope;
an ambient caller policy is not silently inherited, and Episode metadata cannot
authorize wider budgets.

These are **measurement transport/geometry resource bounds**, not relaxed task or
quality criteria. They do not change Judge worker IPC byte caps, worker memory or
time limits, expert budgets, physics, sampling, or observations. Complete source
observations, geometry, clock and coverage checks remain required; do not truncate
measurements to fit a cap. A larger measurement policy may still be rejected by an
independent worker limit. CLI exit zero is not necessarily a successful JudgeResult:
inspect the saved outcome, reason and source-bound receipt. CPU scope-wiring tests
are not real Judge generation, independent review, Isaac simulation or RGB/Instance
Segmentation acceptance. Old Episodes without a recorded contract remain unbound;
never backfill their setup or evidence to claim this workflow passed.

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
One baseline variant per view is required. Online RTX views must declare the
same nonempty baseline light set: it is spawned once before reset/capture and
retained in the sealed RenderSpec. Per-view light changes and material overrides
require separate matched recapture, not rendering altered pixels or replaying
states under an online claim. Newton Warp retains its existing empty light-set
and asset-appearance contract. CPU contract tests do not qualify RTX pixels.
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

| Case | Real collection required | Initial matrix status (historical) |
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

The table above preserves the initial plan, not current execution status. Existing
actual C1/C2/C6 readbacks support scoped reuse. Retained C6 mount audit479 passed
(241 states,61 frames/view), supporting scoped C4; the earlier synchronization,
old-format/consumer compatibility and coverage gaps are historical scope notes,
not additional requirements for the current final-five-gap closeout. Full G2 is
not claimed. C1/C2/C6
require actual Isaac capture/readback; C3/C4/C5 require supported-scope verification.
Check retained coverage first; an unexecuted supported case is not a backend limitation.
Online `datafarm.training-sample-hdf5/1` readback does not certify archival
`datafarm.episode-hdf5/2` or verified state playback.

Current execution and acceptance status is maintained in the
[final-gap verification status](#final-gap-verification-status-2026-12-16) and
[source-bound final validation](#source-bound-final-validation).

### Historical initial qualification checkpoint —2026-12-15

The following failures and CI records describe the earlier source only. The old
large-Judge work is excluded from current acceptance; these are not current
blockers or an uncommitted-patch status. Judge466 failed
its input cap before predicates;473 is external2.08GiB sizing, not Judge PASS.
Q6-467 exhausted the capture byte budget;470 ended with SIGKILL and measured cgroup
pressure, with exact-worker OOM unknown. Audit478 confirms Q2/Q3 policy binding,
but the actual failing inspection's effective limit/count remain unknown.
Diagnostic commit530ab93 passed150 independent CPU tests. At the latest read,
[PR preview49501299177](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49501299177)
and [push49501291960](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49501291960)
both were SUCCESS. Previous full CI atbe88882 passed; see the closeout update.
At that historical checkpoint the Judge patch was uncommitted; those CI results
do not validate the current source.
The seven-file Windows camera regression retained621 passes,3 skips and one symlink
`WinError 1314` failure. The identical Linux test on `final-source429` passed1 test
in1.28s, exit0; original logs are retained under
`evidence/quality-preseal-diagnosis478/linux-symlink-regression.*`.
This is not a production-failure finding or a production-code change.
Actual captures/readbacks do not establish complete C/Q matrix acceptance.

The historical real Q2/Q3/Q4 experiment plan required physical scene/interaction
evidence, never image erasure, synthetic
zero masks or pixels changed to fool a gate. Real experiment claims require separately prepared,
source-bound scene revisions and matched recapture. Current Q4 acceptance is code
review only; no new real-Q4 recapture is required. Q7/Q8 keep original capture and
Episode refs intact; derived negatives are explicitly labelled
`not_simulator_evidence:true`. Quality event windows/thresholds are task-specific
and sourced; no universal motion/grasp threshold is invented by this runner.

## Readback memory boundary

The quality-admitted online HDF5 can be much smaller than its complete source
Episode: the latter retains full measurement evidence. File size therefore is
not a bound on the memory required to parse and verify that Episode.

After successful export, the pipeline uses reference-only readback. It first
independently re-evaluates the saved quality receipt against sealed sources, then
loads the complete source for HDF5 comparison. These phases do not intentionally
retain separate complete Episode trees at the same time. The existing
`readback(path, episode, ...)` interface still checks any supplied caller payload
against the independently loaded source; passing `None` does not bypass quality,
source binding, terminal/tail, pixel, clock, extrinsics or storage checks.

This is a lifecycle/peak-memory mitigation, not a bounded-memory parser or a
simulator acceptance result. JSON parsing still materializes one complete object
tree and transient decoded text. Preserve actual runtime resource failures and
use independent readback evidence before claiming an export is fully verified.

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



## Runtime boundaries

RTX executes in one fresh child, after strict source-bound environment readiness.
The runner binds the installed Kit USD library/pxr origins before runtime imports. On first load, the official `pxr` namespace is selected only from the authenticated Kit extension, so ambient namespace portions cannot join it. Already-loaded foreign modules are rejected, never deleted or reloaded; both Tf and Usd source paths/hashes are verified.
foreign/mismatched origins fail. Control-binding failures are retained in private host diagnostic files without changing portable Episode reason codes. The child defaults to a 600-second wall cap (explicit finite overrides are described below) for startup,
execution, capture and export; timeout is failure, not retry or CPU fallback.
Newton Warp uses its separate runtime path; Native MuJoCo evidence cannot qualify it.

Online `readback()` requires sealed external Episode, receipt and capture refs.
It checks exact numeric data, selected raw PNG pixels, complete frame clocks,
intrinsics/extrinsics, both endpoints and the final action interval. Sample attributes
cannot select their own shortened or different source. Readback rejects virtual
datasets and external raw storage before value reads: the HDF5 digest must cover
the sample's own bytes, not a mutable/missing donor or its fill values. Explicit
State-Action-only readback retains source-receipt verification but does not require
RGB capture identity/eligibility; RGB readback keeps those checks mandatory.
HDF5 readback is integrity verification, not task success or proof of independent
review isolation.

See [environment readiness](01-environment-isolation.md),
[quality contract](04-observation-quality-gate.md), and the [stage summary](../README.md).

## Lab 3 merged-wheel IK identity

The official Lab 3.0.0 distribution includes the `isaaclab_newton` Python
namespace; it need not expose a standalone distribution with that name.
The IK binder resolves the actual module owner and version from installed
metadata, verifies both controller source files against its distribution
inventory, and records their SHA256 identities. Older split wheels remain
supported. Missing, ambiguous or foreign owners, missing inventory, and real
import failures are rejected; installed metadata is never rewritten.
CPU regression tests are not GPU qualification. A server diagnostic passed
the binder and recorded one applied action, but terminated with JOINT_LIMIT
and lacked reliable RGB/Instance-ID visibility. This is not G4 acceptance.

## Explicit RTX scene partitioning

Qualification requests may declare `renderer_settings` with exactly one boolean:

```json
{"renderer_settings": {"enable_scene_partitioning": false}}
```

This is an explicit official `IsaacRtxRendererCfg` option applied before camera
initialization, not a fallback or a camera-name rule. Omission preserves the
installed renderer default. It is rejected for Newton Warp and cannot override
semantic filtering, physics, motion or quality thresholds. The request hash and
capture metadata preserve the declaration. Each camera configuration is read back
from `Camera.cfg.renderer_cfg` at construction and sealing; explicit overrides
with missing or mismatched readback are rejected. Configuration changes during
capture are rejected before sealing. `renderer_config_readback` distinguishes
known settings from unavailable legacy/default readback. This is configuration
object evidence, not proof of GPU rendering effects.

A single-variable server diagnostic disabled partitioning and obtained native
IDs mapped to the actual block, robot and table prim paths; raw PNG and HDF5
source readback passed for two frames. The same diagnostic still ended with
`JOINT_LIMIT` after one action. This is evidence for the partition interaction,
not final C1/C2/C6 or G4 acceptance. The actual image contains pronounced noise
and dark areas; visual usefulness is not established by the integrity check.
Independent current-source recapture and the full camera matrix remain required.


## Explicit robot initialization integrity

For Isaac, an optional `robot.joint_state` in the scene layout is validated against exact
moving-joint names and authored position limits, then retained in the checked
SceneGraph. The Isaac check applies it after reset and records actual joint
readback separately from declared intent. Episode initialization uses the same
source-bound URDF descriptor and restores the complete downstream mimic chain,
including passive followers. Conflicting explicit followers and illegal derived
values are rejected, not clipped; undeclared joints retain their existing state.
Native MuJoCo retains its existing `initial_joint_positions` configuration; a
non-empty layout-level robot joint declaration is explicitly unsupported and
rejected rather than certified against a different initial state.
An absent declaration preserves the robot package defaults. This initialization
contract does not relax measured joint limits or certify grasp following.

The clean-source short online diagnostic still failed at the first physics step
with master and left mimic lower-limit excursions; it had no explicit robot
initial-state declaration. The initialization fixes therefore do not establish
that they caused or resolved that failure. A legal interior initial-state
comparison requires a new scene check and matching Episode source; historical
checked scenes and failed episodes remain unchanged.

## Task revision preflight

Before simulator startup, qualification checks the task IR schema, its artifact
ID against the payload revision, and exact membership of the requested checked
SceneGraph reference in task evidence. This mirrors the recorder guard; it does
not rebind or repair inputs implicitly. A scene change requires a new immutable
task revision and corresponding quality-spec reference, plus an explicitly
updated RenderSpec scene reference. Original tasks and failed attempts remain
preserved. CPU preflight tests do not establish physical or RGB qualification.

## Measurement sealing cost

The v1 measurement schema and source-bound rejection rules remain unchanged.
Binding validates one complete portable envelope without creating a discarded
second copy; the public `validate_measurements()` still returns a detached copy,
and public clock validation still checks portable JSON. Capture inputs and raw
geometry are never borrowed, trimmed or omitted to reduce sealing time.

A real server diagnostic recorded 136 solver substeps and measured export alone
at 107 seconds before a 600-second outer timeout; no sealed Episode or HDF5 was
produced. This identifies substantial evidence-processing cost, not a proven
unique root cause or simulator acceptance. A fixed CPU geometry fixture verifies
byte/hash identity across the optimization and measures copy/validation costs;
CPU timing is not a prediction of GPU throughput. Real recapture, full camera
matrix and independent HDF5 readback remain required.

### FFmpeg 7 software regression repair

The private server software run on `70a6493` finished with 3456 passed,
2 failed, 21 skipped and 161 subtests (1150 s). Standing rules, instruction
audit, import contracts and diff checks each returned zero. The two failures
were real media-clock regressions: planned cloned frames after `tpad` shared
PTS and were dropped by CFR; the passthrough carrier MP4 retained 220 packets
but only 219 decoded frames. Independent FFmpeg 7 reproduction confirmed both.

The repair assigns an index-based clock after the already-planned padding and
uses explicit CFR for the assembled carrier. It adds no compensating frames,
changes no source range, and retains exact-count assertions. A separate patched
server run with FFmpeg 7.0.2 / existing ffprobe 4.4.2 passed all 81 focused tests
in 311.21 s, including decoded terminal-frame checks and the former failures.
This is software/media evidence, not Isaac physical or RGB acceptance. The
original failed full run is preserved; full validation on the final commit is
still required. Raw logs and dependency hashes remain in the external run
archive (`software-validation100`, `software-validation105`).

### Validation without a discarded measurement copy

`assert_measurements_valid(value, episode)` runs the same source/trace binding,
clock, coverage, geometry-codec integrity, cap and portable-JSON checks as
`validate_measurements()`, returns no value and does not mutate its inputs.
`validate_episode()` uses it where the detached measurement return was previously
discarded. Public `validate_measurements()` and `validate_episode()` still return
detached data; callers must not treat the assertion as a cached certificate.
Regression tests cover malformed compact references/seals, source binding,
clock/coverage/portability and bidirectional mutation isolation. This removes an
unused copy, not a validation step, and does not establish Isaac runtime success.

### Private qualification phase timings

Qualification saves best-effort `diagnostic/progress-timing-<unique-id>.jsonl`
records around recording, recorder finish/document, measurement export/binding,
artifact storage, capture finalization and Quality/export/readback stages.
Each START is flushed before the operation; END/ERROR includes monotonic elapsed
time. Files are exclusive and private (0600 on POSIX). They contain no payloads
or exception messages and logging errors do not replace execution results.
These diagnostics are not portable Episode fields or acceptance certificates.
A missing END after a killed process identifies an unfinished interval, not its
root cause. Flush is not a power-loss durability guarantee. Scoped wrappers rely
on the existing single-process/single-world runner and do not support concurrent
recordings in one process. No observation, action, budget or physics is changed.


### Bounded RTX worker diagnostics

`tools/isaac_lab_qualification.py --execute ... --rtx-child-timeout-s 3600`
explicitly sets the isolated RTX child wall budget. Default is still600 seconds;
accepted values are integer1–21600 seconds (explicit six-hour operational ceiling;
default600 seconds remains unchanged). The selected budget is passed to the
child, checked against its process binding and retained in the process receipt.
It does not change expert budgets, control steps, physics or acceptance checks.
An outer shell timeout alone does not override this internal child budget.
Episode `max_bytes`, image `capture_budget.max_bytes`, measurement sample limits,
and geometry codec safety caps are independent. Increasing Episode output alone
does not increase codec input/expanded limits (currently1 GiB each) or its node
limit. Record each budget; a transport-cap rejection is not physical or task
failure. Never truncate measurements or strip codec metadata to evade a cap.
Allow bounded parent startup/teardown overhead when setting the outer timeout;
record both limits and use a fresh run with parent lineage. Increasing a diagnostic
budget does not reclassify previous timeouts or establish formal acceptance.

## Historical closeout evidence on fa052bd (2026-12-13)

On commit `fa052bde485c5a70824410e76b4f5d96095654b7`, server
`software-validation166` completed 3718 tests with 21 skips and 161 passing
subtests. Pytest, standing rules, instruction audit, import contracts and diff
checks each exited zero. This is software evidence only; skips remain unexecuted.

Independent Native170 production and verification exited zero for the retained
historical checked scene, short TCP movement and offline state playback. It does
not establish fresh grasp success, online RGB or Isaac qualification.

C1-168 increased only the Episode byte budget from 350,000,000 to 700,000,000
bytes after C1-165 retained a complete 374,921,376-byte failure payload. It sealed
an Episode with 35 actions/36 states, captured raw RGB/native IDs, evaluated
quality and exported HDF5. A separate read-only process compared all 10 RGB
frames pixel-exactly, including terminal step35 and final action interval [32,35].
The expert retained WALL_TIME_LIMIT termination and the worker returned2:
**this is not a full C1 or Phase3 PASS**. Near-white RGB remains unresolved;
visibility/identity checks do not certify image appearance.

C1 source Episode: `fdbdd78d34f2c084bd63a3c8a6e250fe348901c98ccb5d05e2b9555e28e96866`.
HDF5: `28dec1e0e77e057941d0baf60ec1c08160206aa255027a60d6c281bb564ea131`.
Independent readback: `a4306698a3aacea173b61e71d167975a386df67204ba5622f751e821f79a1263`.
Evidence is under the server's persistent experiment root
`/opt/data/private/datafarm-i04-resume-20261211/evidence/`, in
`isaac-c1-run168`, `software-validation166`, `native-reproduction170` and
`c1-168-readback172.json`. Jump-host archival is not yet verified; these host
paths are retrieval locators, not portable dependencies.

Separate derived Q7/Q8 sidecars retain the original source: missing segmentation
returns RGB abstain; timestamp corruption returns RGB fail. These are deliberate
negative inputs, not simulator faults or complete Q1-Q8 qualification.

C2-167 prepare/plan/physical scene check exited zero. C2-169 then failed on a
generated extra TaskIR predecessor; the failed run is retained. A repaired input
uses one normalized task-request predecessor and stores prior TaskIR lineage in
evidence. CPU preflight now checks normalized request identity and original bytes
before expert/Isaac startup, matching scene_rollout; no schema or acceptance rule
is weakened. Actual C2/C6 completion and final independent review remain required.

Wall-clock efficiency is recorded only for this authorized closeout. Runtime
budgets remain explicit finite operational guards, not data-quality thresholds.
Changing an outer timeout does not change expert/profile/per-action limits.
Output budgets preserve complete observations; no truncation or legacy downgrade
is permitted. Every changed budget or input uses a fresh run with parent lineage.
## Same-source light diagnosis (offline only)

`tools/isaac_light_diagnostic.py` loads an existing complete sealed Episode and its
stored RenderSpec, checked SceneGraph and prepared assets. It runs separate
baseline/candidate Kit children with identical states/cameras/materials and one
explicit dome intensity change, 1200 to120. It retains raw PNG/native-ID buffers,
source step/time/hash, optical readback and effective USD light/camera attributes.
It calls state playback, not the expert or physics stepping, and never signs an
online capture or training-admission certificate. A successful diagnostic means
matched replay evidence exists, not that lighting quality or Phase3 passed.

```bash
"$ISAAC_PYTHON" -I -B tools/isaac_light_diagnostic.py \
  --work "$SOURCE_WORK" --episode "$EPISODE_REF_JSON" \
  --spec "$ORIGINAL_SPEC_REF_JSON" --server-ready "$READINESS_JSON" \
  --renderer-settings "$ORIGINAL_RENDERER_SETTINGS_JSON" \
  --output "$FRESH_OUTPUT" --child-timeout-s 1800 --validate
# After validation, use --execute instead, with another fresh output directory.
# Only an explicitly authorized named policy may be passed as
# --dependency-exception-policy "$APPROVED_POLICY_JSON".
```

SOURCE_WORK contains prepared.json and the complete store; the Episode and
RenderSpec files contain their source-bound ArtifactRefs. Output must be outside
SOURCE_WORK. Renderer settings come from the original run, not guessed defaults.
Each child executes once; errors/timeouts retain logs and do not trigger retries.
Null runtime tone settings remain unknown. Hardware optical calibration is not
inferred from a URDF mount or from successful simulated camera pose readback.

## Latest finite-budget recovery boundary

See the [historical stage checkpoint](../README.md#historical-closeout-checkpoint--2026-12-15) for the software/Native results and C1-205/C6-215 failures recorded at that time; current closeout is documented above.
C1-205 used the explicit trusted8GiB/500M-node transport policy; it ended with SIGKILL before sealing, not a child timeout. C6-215 exhausted100 combined-view frame slots during terminal capture. Budget all requested views and a terminal frame per view; never reduce density or omit the terminal image to fit the budget.
Audit the actual container memory quota, not only host free RAM, before large encodings or concurrent runs. Record exact kill evidence separately from suspected memory pressure. Codec limits, Episode byte caps, total capture frames/bytes and Judge IPC budgets are independent. Wider limits alone are not qualification.

### Bounded validation encoding, not an OOM certificate

Measurement clock validation now consumes canonical JSON encoder tokens instead
of allocating and discarding one complete JSON string plus UTF-8 byte array.
Portable/schema, source/clock and geometry seals/caps remain checked. Public
canonical byte APIs, ArtifactStore bytes and hashes are unchanged. CPU regressions
compare token bytes with the public format and reject invalid floats, surrogates,
keys, nonportable values and incorrect clocks/source binding.

This removes only the discarded validation allocation. A single string token can
still be large; ArtifactStore serialization and other full-envelope copies retain
their own memory costs. Streaming may trade throughput for lower peak allocation.
It does not establish that C1's SIGKILL is resolved; fresh source-bound runtime
capture and independent readback are still required. Historical failures remain.
The post-measurement seal-size check likewise counts the exact canonical UTF-8
stream instead of allocating a complete encoded Episode only to measure its length.
It retains the same `max_bytes + 65536` reserve and original source-bound failure
artifact branch. Encoding consumes the full input so an invalid tail cannot be
misclassified as an ordinary budget overflow. This is software allocation reduction,
not an OOM or Isaac completion certificate; recorder snapshot copies and storage
serialization remain separate costs.
### Large JSON ArtifactStore publication

JSON publication uses an8MiB bounded probe. Small artifacts retain the public
canonical byte API; larger artifacts stream the same encoder tokens to a private
same-filesystem temporary file, incrementally hash, flush/fsync, then atomically
publish. Both paths share a persistent per-digest publication lock. Existing
content is compared byte-for-byte in chunks, including length; a mismatch is
rejected without replacing the target. No canonical format, source hash, schema,
measurement density or transport budget changes. Temporary files are removed on
ordinary failures; persistent lock files must not be deleted while writers may wait.

The lock coordinates cooperating ArtifactStore JSON writers, not arbitrary external
modifications or every shared-filesystem locking implementation. Binary `put_bytes`
and load/readback remain separate paths. Individual string tokens, recorder snapshots
and loaded JSON trees still consume memory. CPU atomicity/collision/fault regressions
are not power-loss durability, malicious-writer security or full-runtime OOM evidence.
Episode validation also consumes canonical tokens rather than discarding a complete encoded payload. Public validate_episode still returns a detached deep copy, and recorder document retains snapshot isolation. Source, clock, measurement and termination checks remain before encoding. This reduces another validation allocation only; it does not remove snapshot copies, final recorder budget encoding, full JSON loading or individual large string tokens. New runtime evidence remains required.


### Independent source digest allocation

The online HDF5 verifier compares the complete external sealed Episode and the
caller-provided Episode using exact canonical JSON streaming SHA256 rather than
allocating two complete JSON strings and UTF-8 buffers. JSON sorting, separators,
Unicode, finite-value errors and source-mismatch rejection remain unchanged.
The verifier still reloads external artifacts, independently re-evaluates the
quality receipt and checks every selected pixel, timestamp, extrinsic and final
action interval. This is not HDF5 self-certification or a weaker source check.
Large string tokens, complete loaded trees and snapshot copies remain; CPU digest
regressions are not proof that runtime memory pressure or end-to-end capture is
resolved. A running verifier keeps its pinned source; new code needs a separate
source-bound verification run.


### Complete Episode lifetime across independent consumers

After source-bound capture completion and measured summary, the producer releases
its local full Episode before starting the separate quality process. The exporter
still executes in its original independent process; the producer loads a full
Episode for readback only after export succeeds, not during export or after a
rejected export. All source checks, receipt re-evaluation and complete readback
remain. Failure logs and sealed artifacts are preserved.

This avoids two unnecessary cross-process overlaps, not the entire runtime memory
footprint. Measurement collectors, Kit/GPU/native buffers and Python allocators
can retain memory. CPU reference-lifetime/order tests are not a guarantee that a
48GiB container can finish every Episode. The original C1-221 kept its source and subsequently terminated with -9
SIGKILL before HDF5. Its sealed Episode and separate quality PASS are preserved;
independent readback223 was NOT EXECUTED. Original-data export240 subsequently
completed with exit0 and separate full readback240 returned `READ_BACK`; see the
retained source-bound evidence in the Phase3 index. This does not certify the lifecycle repair on an actual
new-runtime capture, or prove that the original SIGKILL was OOM.

After successful recording, capture/source binding and measured summary, the
producer also drops only its `resources["measurement_capture"]` owner reference.
The recorder's detached sealed measurements and raw captures are unchanged;
remaining simulator resources are retained. Capture/summary failure paths retain
the owner and original error. CPU weak-reference regressions cover ordering,
unchanged row values and both failure paths. This removes a known full-substep-tree
lifetime overlap, not allocator/native-buffer retention or an OOM guarantee.
Actual new-runtime validation remains required; running checkouts are not patched.


### Owned RTX worker descendant cleanup

On qualified Linux, the RTX parent launches one worker in a dedicated session/
process group. It observes the leader with `waitid(..., WNOWAIT)` and keeps that
leader unreaped until bounded TERM, then KILL and leader wait complete, preventing
PID/group reuse during cleanup. Cleanup runs after normal exit, nonzero exit,
SIGKILL or timeout; original worker return codes, captured logs and failure receipts
remain. It signals only the group it created, never searches globally by name and
never retries the invocation. Unsupported platforms fail closed before launching
rather than pretending POSIX cleanup works on Windows.

Cleanup receipts report signals sent and leader reaped, not proof that all possible
descendants vanished. Children deliberately escaping the owned session, death of
the parent itself, OS permissions and native allocator retention remain outside
this mechanism. CPU tests use real Linux child/grandchild processes with TERM
resistance plus an unrelated process; these tests do not qualify Isaac/GPU data.


C6-230 retained its original6600-second child guard and timed out after publishing
the Episode but before capture finishing, HDF5 and independent readback. Readback231
reported96 / NOT EXECUTED. This is incomplete qualification, not proof of bad physics
or RGB. The original failure remains; later recovery must have fresh IDs and source
bindings. User-approved relaxed timing permits an explicit21600-second ceiling for
future runs; it does not change default600, source matching, observations, hardware
limits or quality predicates. Tests check propagation into the child binding and
failure receipt, rejection above the ceiling, and no implicit retry. Shell and
consumer guards must separately cover their actual stages.


### Immutable journal recovery and large-source loading

`datafarm.adapters.render.isaac.journal_recovery.recover_observation_capture`
recovers only a standard observation-capture from original durable RGB/native-ID
journals and an independently source-pinned sealed Episode. It checks the complete
periodic/terminal coverage, clocks, state hashes, measured mount extrinsics and
raw artifact bytes/native mappings. Historical RenderSpec Episode placeholders
require an explicit original predecessor pin; a separately labelled recovery spec
is published without changing the original. Caller-supplied pins must be grounded
in the original run evidence, not generated from replacement journals. Hash
consistency alone does not authenticate provenance.

The output is NOT a video, RenderManifest, recapture, task verdict or original
runtime PASS. Original capture-code, renderer metadata and unknown capture errors
stay unknown. Independent standard Quality Gate, export and full HDF5 readback
remain required. A fresh recovery directory never overwrites the original data.
Large recovery budgets must be explicit; the default1GiB is not enough for the
2.234GB C6 Episode. Full public Episode validation still returns a detached copy.

ArtifactStore JSON loads above8MiB use a private disk-backed snapshot: complete
source SHA256 is checked before parsing, and the exact snapshot bytes are parsed.
Raw reads are64KiB; ordinary source identity/size/timestamp changes are rejected.
Small loads and `load_bytes` retain their old behavior and validation. Temporary
disk space approximately equal to source size is required. This is bounded raw-byte
allocation, NOT streaming JSON parsing: the stdlib parser still holds complete
decoded text with the parsed tree, and joining decoded chunks briefly copies text.
Neither mechanism establishes total memory safety, protection from arbitrary
same-identity writers or success of an actual multi-GB recovery. Preserve original
failures and run source-bound recovery in its own serial validation process.

### Assertion-only export validation

`assert_state_valid` and `assert_episode_valid` execute the same complete checks
without producing a detached copy. Public `validate_state` / `validate_episode`
still return detached deep copies. HDF5 array extraction uses the assertion path
and copies its small output vectors, rather than cloning the complete measurement
package. Source hashes, measurement/geometry validation, clocks, coverage and
terminal checks are unchanged. Regression tests cover invalid tail data and both
directions of returned-vector mutation. The Quality evaluator file is unchanged;
independent receipt re-evaluation is still mandatory.

This removes an unused full-Episode copy, not repeated source loads or stdlib JSON
parsing. No measured speedup or total memory-safety claim is made. Existing running
jobs retain their pinned code; actual new-source export/readback and full regression
remain necessary before qualifying this change for the complete Isaac pipeline.


## Resource reliability repair — current implementation, qualification pending

New measurements use `episode-measurements/3` and the
`binary-geometry-catalog/2` descriptor contract. See
[measurement transport](../../reference/episode-measurements-v1.md) for geometry
sources and limitations. The historical filename is an index location, not an
old-format compatibility promise. Historical Episodes and failed experiments
remain immutable; this implementation does not migrate or fall back to them.

### Process and resource boundaries

Judge ingestion is separate from evaluation. On Linux the validated tree is
shared with a dedicated fork/COW Judge process; it is not sent through pickle.
Input spool, JSON parsing and validation remain bounded and measured. Parsing
still builds a complete Python tree and is **not** a streaming JSON parser.
`DATAFARM_JUDGE_MAX_INGEST_CPU_S` and `DATAFARM_JUDGE_MAX_INGEST_WALL_S`
default to120 and180 seconds; Judge execution retains its explicit call budget.
`DATAFARM_JUDGE_MAX_INPUT_MIB` and `DATAFARM_JUDGE_MEMORY_MIB` remain separate,
finite host settings, not permissions supplied by an Episode. The default input
cap stays256MiB. Merely raising it is not the acceptance criterion.

`run_source(..., diagnose_resources=True)` records read/parse/validation and
Judge CPU/wall times, process peak RSS, termination signal and scoped cgroup
observations. Full private cgroup locators are available only through the
explicit `resource_diagnostics_sink`; portable receipts redact them. An exit-9
without matching kernel/cgroup/PID/time evidence remains UNKNOWN.

The caller may supply `geometry_store` and explicit `geometry_requests` for
hash-bound numeric evidence through the bounded `geometry(...)` Judge helper.
Descriptors alone cannot satisfy a rule requiring actual world vertices. Static
binary data is verified and requested geometry resolved by identity and clock;
this is not a claim of measured support, force stability or universal containment.

### Independent ingest stage budgets

The trusted Worker separately configures CPU/wall caps for `input_read`,
`json_parse` and `validation` using `DATAFARM_JUDGE_MAX_<STAGE>_CPU_S` and
`DATAFARM_JUDGE_MAX_<STAGE>_WALL_S` (stage names uppercase). All six values are
validated before stdin is read. Omission inherits the effective overall ingest
caps; independent configuration does not raise or reset the overall budget.
Metrics record effective caps and elapsed CPU/wall for each stage.

POSIX REAL/PROF timers protect interruptible reads and Python work; cumulative
`RLIMIT_CPU` remains the overall backstop and Judge runs in its separate COW
process. Timers are disabled during failure unwinding and handlers restored.
Python signal handling can be delayed by a C call holding the GIL, including
JSON parsing: this is not a hard real-time deadline for arbitrary C operations.
Platforms without POSIX timers use cooperative/end checks plus existing host
protection. No extra ingest subprocess or full-Episode serialization is added.

### Policies across CLI boundaries

`--binary-geometry-policy PATH` supplies `binary-geometry-policy/1`, with a
complete `limits` object. It is a trusted host argument. Use the same file for
recording, quality review, export and Judge commands; the Judge flag goes after
the subcommand. The qualification runner writes the effective policy into its
fresh output directory and forwards it to both the review and export child.
Omission uses defaults; receipt metadata cannot silently enlarge the policy.

```bash
# Paths identify new request/build products and a verified artifact closure.
PYTHONPATH=src python tools/isaac_lab_qualification.py \
  --execute "$REQUEST" --server-ready "$READY" \
  --binary-geometry-policy "$GEOMETRY_POLICY" --output "$FRESH_OUTPUT"
PYTHONPATH=src python tools/export_quality_sample.py \
  --store "$STORE" --episode-ref "$EPISODE_REF" \
  --quality-receipt-ref "$QUALITY_REF" --binary-geometry-policy "$GEOMETRY_POLICY" \
  --output "$FRESH_HDF5"
```

These are entry descriptions, **not permission to repeat completed captures**.
For retained evidence, verify file hashes and use independent readback first.

### Capture and independent terminal evidence

`max_frames`, `max_artifact_bytes` and `max_working_set_bytes` are different
limits. The working-set estimate covers incremental CPU readback/encoding,
not the whole Kit/GPU/cgroup residency. Both process measurements and actual
container headroom must be checked before a large job. Terminal images are
reserved before readback, not silently dropped when the budget is exhausted.
Cameras/modalities are encoded sequentially to file-backed artifacts. A partial
receipt preserves previously written refs and explicitly lists missing evidence;
it is not an admissible complete capture.

Periodic video frames and the independently acquired terminal frame are distinct,
even at the same control step. `cameras[].frames` remains the periodic series;
`cameras[].terminal_frame` is the independent terminal sidecar. Recovery, quality
consumption, HDF5 and readback check terminal pixels, clock, pose/source bindings
and the last action interval without replacing periodic pixels.

### Bound resource diagnostics and numeric consumption follow-up

`evaluate_episode(..., diagnose_resources=True)` forwards the explicit mode to
`evaluate_bundle` and records it in the receipt. Default calls do not add the
mode; non-boolean values are rejected before store access. This reuses existing
Worker resource instrumentation, not a new Judge implementation.

Actual production frozen Native evaluation552 consumed853,335 input bytes:
ingest CPU0.1765s, Judge CPU0.0202s, peak RSS26,841,088bytes, normal exit0.
The existing exactly source-bound Episode retained `TCP_DISPLACEMENT_MET`.
Separately, current540 diagnostic554 resolved nine numeric geometry requests
across three sources and first/middle/last samples into the isolated Worker;
its diagnostic predicate passed without changing the original timeout reason or
Episode. That diagnostic uses a fixture contract, not formal task authority.
Server bound-entry regressions551:90passed in42.46s. The subsequently completed
fullsoftware553 result covers the earlier bound-diagnostics implementation only;
it does not qualify later ingest-stage timer changes.

### Current-scheme verification and historical evidence (2026-12-16)

Old 2.23GB Judge execution is explicitly outside the current acceptance scope.
Historical failures remain preserved; they are not inputs to a compatibility or
migration layer. No Phase 4 work is authorized by this resource-fix verification.

| Area | Verified current evidence | Boundary |
| --- | --- | --- |
| Judge resource isolation | A real 24,874,173-byte current-scheme diagnostic input completed: ingest CPU 12.616s, isolated Judge CPU 0.01176s, peak RSS 304,955,392bytes, normal exit0 | Fixture diagnostic contract only. New checkpoint540 has no `setup.task_contract_ref`; formal frozen task/source-bound evaluation is NOT EXECUTED. Never attach an unrelated freeze. |
| Geometry representation | Checkpoint534/546:236 static arrays and468,848 values byte-exact;288 samples,31,680 pairs;15,937,056 reconstructed world vertices with zero residual;9 production resolver checks across three sources | Representation/source separation, not universal native asset fidelity or grasp success. Historical Q2/Q3 are not retroactively passed. |
| New Q6 checkpoint540 |73states/72actions;two cameras, each19 periodic frames plus one independent terminal;40 RGB/native Instance Segmentation pairs;independent HDF5 pixel, clock, geometry and tail-action readback PASS | Segmentation is a hash-bound sidecar, not an HDF5 segmentation dataset. Original `LOCAL_IK_NONCONVERGENCE` remains task failure. |
| Capture resources |12,942,891 artifact bytes within268,435,456;terminal reserve6,146,678bytes;whole capture-process peak RSS7,189,069,824bytes |16MiB is incremental readback/encoding estimation, not a whole-Isaac hard memory cap. Historical SIGKILL causes remain UNKNOWN. |
| Historical software |Source `cafa2c1`:4655passed,29skipped,161subtests;both GitHub test workflows PASS. Current-scheme targeted recheck548:374passed in42.61s |These results do not cover later timer fixes. Skipped backends/tests are not qualified. |
| Stage-budget software |Source snapshot `5d6c680`:4725passed,29skipped,161subtests,3warnings in1385.64s;fullsoftware561. Latest timer-cause regressions566:124passed in4.02s |Final production/test source `e2ca15b` passed fullsoftware567:4736passed,29skipped,161subtests,3warnings in1380.45s. Docs-only HEAD `49756ed` passed both GitHub workflows:4728passed,37skipped,161subtests in744.76s. Skips remain unqualified. |
| Latest production Judge readback |Source `e2ca15b`:saved Native Episode evaluated through production `evaluate_episode`;ingest CPU0.22922s,Judge CPU0.01975s,peak RSS26,714,112bytes,normal exit0;formal-bound-resources568 |Original `TCP_DISPLACEMENT_MET` preserved;no physics/render recapture. Formal task Judge for540 is NOT EXECUTED and is not a resource-repair acceptance gate. Current540 numeric consumption569 separately passed9requests across3sources/first-middle-last:ingest CPU14.50559s,Judge CPU0.012117s,peak RSS155,353,088bytes;original timeout unchanged. |

The new Q6 run is `PRUN-20261216-0150-q6-current540`. Receipts are
`q6-current-checkpoint540/independent-readback.json`, `camera-audit542.json`,
`rebind534/static-world546.json` and `static-world546-resolver.json` in the
experiment archive. Archive543 contains518 hash-verified files; closure546-547
contains the later geometry checks and explicit Judge-binding gap. These are
simulation synthetic data. Reuse verified current captures rather than repeating
physics/rendering just to update a report.

Retained evidence is under the experiment archive's
`resource-reliability-audit493/retained-assets.json` and original run directories.
Verified unique RGB/seg assets: Q2current37685refs/8,006,136bytes,
Q3current358190refs/21,908,482bytes, Q2diag48585refs/8,006,138bytes,
Q6bytebudget470540refs/59,212,917bytes; no bad refs found. These counts exclude
videos and do not establish full geometry or independent terminal completeness.
The retained-assets manifest SHA256 is
`49542420a53136f096c19e685125307742a930e6d15bc5369e8f6d26f6254462`.
Machine paths and private raw diagnostics stay in experiment checkpoints, not
portable commands. Retrieve the original artifact closure before large-input
verification; never synthesize missing geometry or call a transformed old input
an unchanged2.23GB regression. Recorded `LOCAL_IK_NONCONVERGENCE` remains failure.

Historical software validation at source `3862f61` completed: 4498 passed, 28 skipped, and 161 subtests passed (1302.92s). Both GitHub workflows at `0488eb8` passed. Those historical results do not cover later review repairs; current results and remaining limits are listed above. No Phase3
freeze or Phase4 work follows from these software changes alone.


Retained Q6 encoding/file-publication audit494 processed all360 existing journals
(RGB plus segmentation) without rerendering:360passed,0failures,114,838,833
encoded bytes,34.59s, process peak RSS41,504,768bytes. Pixel/ID byte hashes matched
after independent file readback. The16MiB limit tested the incremental estimate,
**not** a total-process RSS cap; the measured process includes Python/NumPy/PIL.
This verifies current codec/file-store use on retained pixels only. There is no
GPU readback or complete-capture PASS, and no retained independent terminal to
qualify. The experiment receipt is `q6-retained-codec494.json`; its hash and
archive location are recorded in the private checkpoint.


Independent review follow-up: verified file snapshots reject oversized backing
files before copying; Newton checks aggregate catalog/artifact budgets before
publication and commits static fingerprints only after successful publication.
Partial geometry coverage learns identities chronologically, preserves whole-source
read failures as unknown, and still rejects unexplained known-shape loss.
Current local Judge/binary/Newton/codec integration:204passed,5skipped.
These are software regressions, not retained Q2/Q3 full-geometry acceptance.


Final resource-repair validation (2026-12-16): fullsoftware567 SHA256
`35dc38a5f64beb2f9cd5a2b30ca0406fa74ffa418c9ee41cd3c64be486a1b157`.
The server tested the latest production/test content, not merely an earlier
passing snapshot. CI on49756ed also passed both workflows
[push](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49632008261) and
[PR preview](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49632019818).
The different skip counts reflect different environments; neither result
qualifies skipped runtime tests. The three server warnings concern fork from a
multithreaded process; no failure/deadlock occurred in these tests, but this is
not proof of safety for every caller. Independent resource-scope review found
no new substantive production-code gap. Two cooked-geometry tests unavailable
on Windows passed on the qualified Linux environment (cooked-linux570).

Final evidence is retained in final-software571 with its source hashes and
original failures. This closes the tested current-scheme resource repair only:
it does not retroactively pass historical Q2/Q3, establish grasp success,
freeze all Phase3 gates, or authorize Phase4. No legacy migration or new
compatibility layer was added.


## Source-bound final validation
Production fix `70c3b1d` passed396 affected tests in104.97s, including4 new boundary cases; all4 fail against the old implementation. Independent code review confirmed the repair. Docs commit `a973d2e` passed both full CI workflows [49756910376](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49756910376) and [49756921108](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49756921108):4775 passed,37 skipped,161 subtests in642.08s. New source/receipt re-evaluation of the unchanged686 Episode passed; a fresh, separately named HDF5 was exported and independently read back334 pixel-exact samples, source interval0..661, SHA256 `d9a057303466940ee3cdc126b81c3c655a184b49fef5d17ede647eda487dabea`. Original HDF5 and receipts remain unchanged. Old-receipt/new-code and new-receipt/old-HDF5 attempts were correctly rejected by source bindings; they are not successful replays.

Server full691 is a retained environment FAIL (126 failed,4549 passed,29 skipped,108 errors,161 subtests,841.24s). All234 failed/error nodes report the same FFmpeg loader failure: scoped dynamic sysroot ffmpeg preceded the existing static binary and could not resolve libpulsecommon-15.99.so. The initial nine-file retest with static FFmpeg first still ended FAIL (88 failed /71 errors), with dynamic ffprobe library loading failures. The scoped ffprobe binding now includes the three existing sysroot library directories for pulseaudio, blas and lapack; ffprobe actually started successfully, without installing dependencies. The final nine-file retest (396 tests) has reached approximately86% with no FAIL reported at this handoff, but has not finished and is not yet PASS. This is not a new production-defect finding. Both1e894f9 CI workflows are now SUCCESS; the main agent must fill terminal retest results and the next documentation commit's CI status before the final audit. No global dependencies or historical failures are changed. Skipped paths, real transient occlusion and task-success performance remain outside the supported claims.


The691 results archive `final-software691-results.tar.gz` has been transferred to
the jump-host archive root `D:\FYP\Result\datafarm-phase3-runtime23\resource-reliability543`.
Source and destination SHA256 match:
`48060d7bd98ea18a07ecf1023a1a7276dee17f68dc4e4f3818d66c3fb152fdac`.
The jump-host report was actually read and confirms READ_BACK334. The destination HDF5 was independently streamed from the archive through PowerShell SHA256; the hash matches `d9a057303466940ee3cdc126b81c3c655a184b49fef5d17ede647eda487dabea` (tar exit0). The report readback and nested-file hash are distinct checks. The archive retains the new-code
HDF5/readback and original failure records. Matching archive hashes prove transfer
integrity, not a fresh clean-directory restore or completed server retest. Keep the original686 HDF5 distinct from the new-code HDF5 with
SHA256 `d9a057303466940ee3cdc126b81c3c655a184b49fef5d17ede647eda487dabea`.
