# Native MuJoCo production-interface capture and replay

The trusted deployment factory is `src/datafarm/entry/native_scene_rollout.py` (`create_resources`, delegating to `factory`).
Use it with the existing `datafarm.entry.scene_job` CLI and `bind_scene_adapter`;
pin the factory file hash, configuration hash, private Task IR and live frozen Judge contract.
The trusted scene host runs outside guest isolation so it can read the private freeze and
persist the ArtifactStore. `run_expert` still runs the guest in strong bwrap; the trusted-host
route accepts only exact scene_job argv/pins, never arbitrary marked commands. Explicit PRoot
remains acknowledged weak isolation and is not a bwrap fallback.
For CLI launch use `--factory`, `--factory-sha256`, `--config`, `--config-sha256`,
`--expert-isolation bwrap`, `--expert`, `--seed`, `--attempt-id` and a fresh `--output`.
Install the checkout in that interpreter, or set absolute `PYTHONPATH` before the broker
changes working directory; relative `PYTHONPATH=src` is not a deployable configuration.
Configuration explicitly supplies `work`, `layout`, `native_config`,
`scene_check_by_seed` (string seed → successful native check.json), `task_ref`,
`task_contract_ref`, `family`, `expert_budget` and the selected `expert_runtime`.
The factory receives the per-attempt `expert_snapshot` from scene_job.
Unknown seeds fail closed: no implicit randomized task registry or trusted-expert shortcut.
Every changed control profile requires a fresh same-backend scene check;
new runtime profiles bind `control_profile` in addition to solver and initial state.

Native rendering uses `tools/render_episode.py spec` with engine `mujoco_native`,
then the same tool's `render` subcommand. Use one unchanged asset material/light
set. Physical camera selection and world-fixed virtual cameras are generic. Asset appearance
is preserved; material/light overrides are rejected by the native adapter.
`tools/render_native_mujoco.py` also accepts a sealed Episode directly.
Only source states drive playback, no physics steps; view/variant/camera IDs and
source control steps are preserved. Projection shares the existing measured
geometry algorithm and does not evaluate occlusion.

Qualification status:
- Source/protocol tests exercise scene_job native dispatch, repeated live-freeze checks,
  unknown-seed rejection, trusted-callable rejection and recorder sealing. The positive
  recorder test uses a fixture host and mocked authority: it is NOT production evidence.
- Actual MuJoCo 3.12.0 EGL replay of the historical wrist-e2e block Episode produced
  11966 states, 11965 actions and two 2992-frame RGB streams. HDF5 readback verified
  contiguous frame IDs, source timestamps, every-four-control-step sampling and action
  interval mapping. This proves that recorded-state replay/export path, not fresh capture.
- Midpoint wrist RGB is obstructed by camera housing. Alignment passes do not confer
  task-relevant visibility acceptance; source physics/calibration were not altered.
- Generic `render_episode.py spec/render` executed with head, left-wrist and world-fixed
  third-person views: 2992 frames each. Native HDF5 exports all three streams; independent
  readback checked each stream's state timestamps. Arbitrary per-view sampling remains explicit.
- Actual EGL asymmetric pixel calibration and actual bwrap/native motion passed in regression
  tests. This does not prove camera visibility or an independent task Judge.
- A fresh native same-backend scene check and real resource factory probe passed on reused
  source-bound assets: 5/5 IK targets, 0.0010064183 m maximum drift, 0.000003 m penetration,
  no forbidden contacts. This is not a new online acquisition.
- Independent model Judge author generation at 8000 output tokens ended upstream
  `response.incomplete / max_output_tokens` (HTTP 200). The failed identity is retained;
  a separate 12000/high diagnostic ended `response.failed / other`. A subsequent
  12000/low call completed with 8783 output tokens (7147 reasoning); the separate low
  Reviewer completed with 7539 output tokens. The original request was unchanged, and
  completed source-bound receipts were reused only after exact request equality checks.
  Repository JudgeCompiler froze the actual model candidate after five deterministic cases
  (four Reviewer cases); `ready_for_cap=true`, not fixture relabeling.
- Actual local broker -> pinned native factory -> strong bwrap Expert -> sealed Episode ->
  independently frozen Judge -> EGL replay -> HDF5 completed on a measured TCP-displacement
  smoke. The successful position-only Expert produced 25 actions/26 states, seven frames
  per head/wrist/third-person stream, and an independently readback-aligned HDF5. This
  host-authored diagnostic Expert is NOT CaP generated; this is NOT plate placement,
  a hidden-seed benchmark, action replay or a task-quality certificate. Wrist housing
  remains obstructive; visibility is not accepted.
- Earlier broker attempts are preserved: relative PYTHONPATH failed initialization;
  pose-motion budget 240 ended LOCAL_IK_NONCONVERGENCE, increased budget 1200 ended
  JOINT_LIMIT. No physics, thresholds or raw failures were altered.
- Fixed-source related suite: 258 passed plus 16 subtests, no skipped tests. Full unrelated
  suite previously failed; Git-fixed long rerun retained 2 failed/95 passed/2 errors,
  with concurrent source snapshots and a phase-cap timing assertion, not a full-suite pass.
CPU tests and measured camera readback are not physical or visual task acceptance.
Outputs are simulation synthetic, not real-ready.


## Evidence (local integration, 2026-12-09)

Root: `E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261208/native-production-smoke-20261209`.
Source at execution: `8649c679ebb51d286ba23c59a8e59ae6d46e5c62` (includes main `f15ef50`).
- `scene/check.json`: checked graph `906e5f378649db9121194c7f45db437aac2cc6ea5b31b739ed58784d579f0412`.
- `judge-build-final-result.json`: external freeze `9ab749cc4fffee5cfbb583dce7ac847e5d0bd8d93f6a250dff5afba9b4dd1ab8`.
- `broker-attempt-101-position/harness-job.json`, `verdict.json`, `native-parent/native/episode-ref.json`:
  successful measured-displacement Episode `bd56eac2effa2960e29b1c3331aa41b282fe39adef742104267bbeb5bbc3657c`.
- `production-alignment.json`, `production-episode.h5`: HDF5 SHA-256
  `1c272cf5153e6bd3dbbdadd1f8a7dfebdce98e89f47b9421bbc76a333add20a9`.
- `integrated-regression.log`, all provider failures, raw bridge requests/receipts and broker logs retained.
- Final-source historical full-state replay: `replay-1fps-alignment.json`, 100 frames per view;
  complete source states still validated, not replaced/truncated by the 1fps video sampling.

These host-local evidence files are not bundled with Git and must be retained for reproduction.
Absolute paths are examples of this deployment, not general defaults or granted access.
