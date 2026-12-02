# Block-stack / NVIDIA cube: lab30 check (2026-12-03)

Code under test: branch `feat/e2e-block-stack` (based on `feat/e2e-runner`,
with `origin/main` `daa2935` merged, including PR #37 SimReady USD Search and
PR #35 robot assets). Synced as an archive to
`lab30:/opt/data/private/isaaclab/e2e-block-stack-20261202/repo`. This is a
simulation check, not a real-robot or admission result.

## NVIDIA cube asset

`primitives_cube_nvidia_a01` was already in the lab30 cache but incomplete:
`simready_usd/payloads/base.usda`, the physics/materials payloads and several
textures were missing. The new `tools/simready.py fetch` from merged main
reached the pinned commit but hf-mirror returned 503 on the packaging file.
The missing files were then downloaded from the same mirror with `curl -L`,
verified against `com.nvidia.simready.packaging.bom.json` (30/30 sha256
matches), and `simready-fetch.json` was written from the BOM/packaging
(`bom_sha256 efa17ea8...`, revision `99bb6c7c...`).

Measured facts: visual bbox 0.064663 m cube, root origin at the bottom centre;
mass 0.056423 kg; license CC-BY-4.0; CoACD collision top at 0.058743 m.

## Fallback scene

`examples/task/block-stack/scene-layout.json` with two NVIDIA cubes and the
AIRBOT G2. Commands (on lab30):

```bash
python tools/scene_assemble.py prepare --spec examples/task/block-stack/scene-layout.json \
  --cache /opt/data/private/isaaclab/simready-cache \
  --robot-package /opt/data/private/isaaclab/a-scene/runtime/robot_assets_isaaclab3_validated_20261113 \
  --work /opt/data/private/isaaclab/e2e-block-stack-20261202/work-scene
python tools/scene_assemble.py plan --spec ... --work .../work-scene
python tools/scene_assemble.py check --spec ... --work .../work-scene --headless --probe-s 6
```

Results: prepare 3 assets (cube mass 0.056423 kg), plan 3/3 reach, settle
stable (drift 1.0 mm), penetration 1.7e-5 m, `cube_on_cube` probe ok
(released at z 0.07, rest at 0.058743, end speed 0.0042 m/s). The check's
default `--probe-s 2` was too short for the free drop; `--probe-s 6` settles.

## Task plan

The normalizer (with `facts.json`) produced `task-request` sha
`f0574a6b...`; the capability builder produced 7 observations and 3 APIs;
one Codex `gpt-6.1-sol` call (via the Mac Responses relay on 8897) planned
`task-7750ddc4...`, status `planned`, no missing capabilities, episode count 1.

## Dev rollout attempts (blocking)

### Expert provenance

`expert.py` and `expert_side.py` are hand-written task outputs by the coding
agent (Claude), adapted from the e2e `expert_stack.py`. They were not produced
by Codex or the CaP loop. The Codex login/relay blocker below affects only the
request-draft, task-plan and Judge model calls; it does not affect writing or
running the expert.

The dev rollout is the stage that feeds the Judge author; it is recorded
directly through the trusted factory + `record_scene_episode` because the
Judge contract does not exist yet, and `scene_job`'s PRoot path requires one.

| Attempt | Result | Evidence |
| --- | --- | --- |
| 1 | `open gripper failed SPEED_LIMIT` | `dev-seed-0` (episode ref `8984e00d...`); the G2 passive mimic opening overruns the reference. |
| 2 | `move_tcp failed JOINT_LIMIT` in the home vertical ladder | episode ref `5d53efd3...` (with `measured_speed_policy: report`) |
| 3 | `move_tcp error HOST_REQUALIFICATION_REQUIRED` at the lateral move after the failed lower-height rotation | episode ref `240bb573...` |

All attempts preserve the full Episode and result; no raw action/state was
edited, and no Judge threshold was changed. The tried grasp paths were
rejected at specific steps (441, 472, 476, 572) before any cube contact: the
top-down orientation and the lateral/rotation moves hit wrist joint limits.
This is a path/orientation limit of the tried approaches, not a target-point
reachability failure: the scene plan solved **3/3 reach targets**. The e2e
`plan_stack.py` joint-space via approach is the next attempt. The cube asset
itself is not the blocker: the 64.663 mm cube fits the 72 mm G2 opening and
the 47 mm block expert's grasp geometry was the starting point.

## LLM path

The lab30 relays were down. The Mac's `fyp_pi_bridge.py` (8899) and
`fyp_codex_proxy.py` (8897) were reverse-forwarded to lab30; the lab30
Anthropic adapter listens on 4001. Chat (`gpt-6.1-sol`), Responses
(`gpt-6.1-sol`) and Anthropic (`claude-opus-5-5`) probes returned PONG.
Credentials stay in the existing bridge environment; none entered argv,
artifacts or logs.

**Relay policy (2026-12-03):** the Mac relay endpoints are no longer authorized
for model calls: Mac `fyp_pi_bridge.py` on 8899, `fyp_codex_proxy.py` on 8897,
and the lab30 Anthropic adapter on 4001 that forwards through the Mac. The
whole pipeline must run on the server. The successful task-plan call above used
the 8897 Mac relay; the `work-author` and `work-author-nvidia` scene-author runs
use 4001. No new request-draft, scene-author, task-plan or Judge call may use
these endpoints. The `work-author-nvidia` run ended without an accepted
report; no further model round is started. The Mac-relay glue (`gateway.py`,
`relay_gateway.py`) was removed from the example; the relay-backed
request/task-plan stages are disabled until a server-side adapter is provided.
Wait for a server-side endpoint or an explicit stop instruction; do not
silently fall back to the Mac bridge.

## Runner

`examples/task/block-stack/e2e.json` contains the 15-stage runner table
(request, scene, refs, task-request, capabilities, task-plan, dev-rollout,
judge-build, accept-config, accept-rollout, judge-eval, render-spec, render,
export, gate). The stage glue is in `examples/task/block-stack/`. The stage
engine was exercised in PR #36 with fake stages; this run did not reach a full
green execution because the dev expert is blocked. The request-draft stage was
not executed in this check; the scene-author runs are in the continuation
below. The fallback NVIDIA-cube scene and the hand-written request were used
for the dev attempts.

## Limits

- No completed dev grasp, Judge freeze, acceptance episode, render, HDF5 or
  gate; no judge-successful episode.
- The one-sentence scene-author path and the full runner execution remain
  blocked by the tried grasp paths' wrist limits, not by target-point
  reachability (the scene plan solved 3/3) or by the NVIDIA cube asset; the
  joint-space via path from `plan_stack.py` is the next attempt.
- The fallback scene is a debugging input; it is not the scene-author output.
- No authorized server-side LLM endpoint is configured. The Mac relay
  (8899/8897, lab30 4001) is no longer used for new model calls; the
  model-backed stages wait for a server-side endpoint or a stop instruction.
  The running `work-author-nvidia` scene-author job is kept but not used to
  start further relay-backed stages.

## Continuation 2026-12-03: expert and request-stage blockers

After the record above, the same lab30 scene was used for further expert
attempts. All attempts preserve the full Episode and result; no raw data or
Judge threshold was changed.

| Attempt | Expert | Result |
| --- | --- | --- |
| `dev-seed0d` | top-down, `measured_speed_policy: report` | open passed; `JOINT_LIMIT` at the first home-pose orientation move (step 572) |
| `dev-seed0h` | keep home orientation during descent | `JOINT_LIMIT` at the lateral move (step 476) |
| `dev-seed0i` | rotate to top-down at the lower height | `JOINT_LIMIT` at the rotation (step 472) |
| `dev-side0` | side grasp with the home orientation | `JOINT_LIMIT` at the first approach (step 441) |

The G2 open requires `measured_speed_policy: "report"` (passive mimic fingers
overshoot the 20 mm/s reference); the Episode records
`speed_acceptance: unverified`. The tried approach paths were rejected before
any cube contact; the scene's target-point reachability check passed 3/3. The
e2e `plan_stack.py` joint-space via approach remains the next attempt. The disk
cache and the scene gate are complete.

The request stage (`examples/task/block-stack/request_stage.py`) was exercised
against the lab30 loopback relay: a raw `/v1/responses` POST returns 200, but
the Codex CLI at `/home/isaac/node/bin/codex` reports `Not logged in`; the
structured request-draft call exits 1 with `upstream_requests: 0` and no answer
(`/tmp/request-stage-work2/.../receipt.json`). The earlier task-plan call in
this record succeeded through the Mac Responses relay. Under the 2026-12-03
server-only policy that relay is no longer authorized; even a restored Codex
login would not be used for new model calls. The request/task-plan/Judge stages
cannot be re-run or re-frozen until a server-side endpoint is provided.

The real `tools/scene_author.py` run on the generic request (`work-author`,
Claude adapter on 4001) completed and the host accepted it in round 2:
accepted layout sha `2e03d765...`, prepared `b8841bb...`, stable settle
(drift 1.06 mm), penetration 6e-5 m, probes 0. However, the agent chose
`primitives_block_a01` and `primitives_block_red_a01`, **not**
`primitives_cube_nvidia_a01`; the accepted scene therefore does not satisfy the
NVIDIA-cube requirement and is not used. Round 1 failed at plan with
`KeyError: 'quaternion_xyzw'`.

A pinned request `examples/task/block-stack/request.nvidia-cube.yaml`
(category `nvidia_cube`, task "stack the NVIDIA cube on the other NVIDIA cube")
was run as `work-author-nvidia`. The agent selected the NVIDIA cube in both
rounds (`primitives_cube_nvidia_a01`), but its round 1 layout failed the host
plan with `KeyError: 'position_m'`; the round 2 workspace layout uses
`xyz_m`/`quat_zwyz` for `robot.base_pose` instead of the schema's
`position_m`/`quaternion_xyzw`, so the host plan cannot load it. The process
ended without an accepted `scene-authoring-report.json`: the asset choice is
correct, the layout schema is not. Both scene-author runs used the 4001
adapter that forwards through the Mac; under the 2026-12-03 policy no further
scene-author model round is started. A server-side endpoint is needed to
continue. Neither scene-author result changes the grasp/server-endpoint
blockers.

The full one-sentence green acceptance remains **not achieved**: no dev
success, no positive Judge case, no freeze, no acceptance rollout, no verdict,
no render, no HDF5 and no gate. The example, scene gate, capability builder,
stage table and stage glue are in the branch; the blockers are the grasp
approach and the Codex login.

## Table-scene alternative (2026-12-03)

To escape the floor-scene arm limits, a table variant was prepared from the
validated plate-drawer robot/table: `request.table.yaml` and
`scene-layout.table.json` (two NVIDIA cubes on the stainless table, AIRBOT edge
clamp on the +x short edge).

`prepare` and `plan` pass: 3 assets, 3/3 reach (cube grasp z 0.91035, release
z 0.97035, errors < 0.2 mm). `check --probe-s 6` fails: settle stable is false,
penetration is false, and the `cube_on_cube` probe rests at z 0.915015 against
the expected [0.925, 0.945]. The table scene is therefore not accepted and was
not used for a dev rollout. The floor fallback remains the only check-passing
scene; both scenes' tried grasp paths are blocked at wrist limits before a
Judge or acceptance can exist, and the table scene is additionally not
accepted by its check. Target-point reachability in both plans passed 3/3.

## FYP gateway on the server (2026-12-03)

The Mac relay was removed from the request/task-plan/judge stage helpers. The
server Codex (`/home/isaac/node/bin/codex`) now uses the repository's
`bind_gateway`/`FypGateway` with the deployment env
(`/home/isaac/fyp-bridge/FYP-marcus20220122.env`) and the server Tailscale HTTP
proxy (`/opt/data/private/isaaclab/tailscale/proxy.env`, `127.0.0.1:1055`).
Credentials stay in the bridge env; nothing entered argv, artifacts or logs.

Finding: the Codex CLI sends its server-managed tool namespace as an
`additional_tools` input item; the FYP gateway closes the connection on it
(`RemoteDisconnected`/400). `fyp_gateway.normalize_request` now drops that
server-managed input for structured roles (client tools stay in `tools`); a
regression test covers it. A probe through the server proxy returned
`{"answer":"PONG"}`.

- One-sentence request draft: `claude-opus-5-5` through the server pi bridge
  (`8899`) produced `model-run/request.yaml` (table + two cubes + `on` goal).
- The scene-author's accepted run (`work-author`, 2 rounds, check exit 0) used
  the example request and selected `primitives_block_a01` /
  `primitives_block_red_a01`, **not** `primitives_cube_nvidia_a01`. This does
  not satisfy the NVIDIA-cube requirement; the accepted layout is otherwise
  stable (drift 1.06 mm, penetration 6e-5 m, no probes).
- The task-plan/judge stage helpers are switched to `bind_gateway`; the direct
  `plan_task_stage.py` test used the deployment `datafarm-lite` package rather
  than the branch checkout (`ROOT` path), so that test is not the runner path;
  the runner's `stage_pipeline.py` inserts the branch `src`.
- Remaining hard blocker is unchanged: no successful dev grasp. Top-down, side
  and table variants all hit `JOINT_LIMIT` before cube contact; the table scene
  also fails its physics check. The joint-space-via revision was not completed;
  no Judge, acceptance, render, HDF5 or gate result exists.
