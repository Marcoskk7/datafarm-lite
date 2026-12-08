# Native MuJoCo production and replay (in development)

The trusted deployment factory is `src/datafarm/entry/native_scene_rollout.py` (`create_resources`, delegating to `factory`).
Use it with the existing `datafarm.entry.scene_job` CLI and `bind_scene_adapter`;
pin the factory file hash, configuration hash, private Task IR and live frozen Judge contract.
The trusted scene host runs outside guest isolation so it can read the private freeze and
persist the ArtifactStore. `run_expert` still runs the guest in strong bwrap; the trusted-host
route accepts only exact scene_job argv/pins, never arbitrary marked commands. Explicit PRoot
remains acknowledged weak isolation and is not a bwrap fallback.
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
  a separate 12000-token diagnostic uses the unchanged request. Production capture/Judge
  admission is not yet verified and must not borrow a pass from fixture authority.
CPU tests and measured camera readback are not physical or visual task acceptance.
Outputs are simulation synthetic, not real-ready.
