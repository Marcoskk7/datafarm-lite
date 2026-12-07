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

## Continuation 2026-12-03 (2): pose correction, mimic limits, grasp progress

The earlier attempts used `down_quat(0)` (tool y along world +x). The G2 closes
along the TCP z axis, not the TCP y axis: in the URDF the left/right finger
joints slide on ±x of the gripper base, and the gripper base frame is the TCP
frame with x and z swapped (`left_end_link` rpy `1.5708 -1.5708 0`, identity
from link6 to the gripper base). With the robot base yawed −90° in this scene,
the e2e `expert_stack.py` wrist configuration is `down_quat(-pi/2)`, which also
aligns the closing axis with the +x pick→base transfer (form closure). The
earlier H=0 attempts were a 90° wrist roll away from the proven configuration.

The current recorder (B side) checks every measured joint position against its
effective limit, with `measured_joint_position_slop` capped at 1e-6 m. The G2
passive mimic fingers are only softly coupled: they see-saw up to ~5 mm while
the arm settles, and the fully closed left finger sits ~0.4 mm past its lower
stop. The profile keeps the 1 µm numerical slop (it cannot absorb the physical
stop travel); instead the expert keeps the grip at mid-travel while the arm
moves fast, opens fully only when stationary above the cube, and approaches at
0.02 m/s.

| Attempt | Change | Result |
| --- | --- | --- |
| `out1` (`dev-cube-v2/out`) | first `down_quat(-pi/2)` settle move at home | `LOCAL_IK_NONCONVERGENCE` (no pure-rotation solution at the home pose) |
| `out2` | 5 cm descent + rotation at 1.0 rad/s, gripper open | measured right finger 0.03669 > 0.0366 stop during the wrist acceleration |
| `out3` | rotation at 0.3 rad/s | `LOCAL_IK_NONCONVERGENCE` along the slow rotation |
| `out4` | closed-gripper fast descent (0.5 mm slop) | master joint −5.6e-7 at rest rejected; slop cap is 1e-6 |
| `out5` | 0.5 mm slop | profile rejected by the 1e-6 cap |
| `out6` | closed-gripper fast descent, 1 µm slop | left finger −0.38 mm at the lower stop on the first arm move |
| `out7` | pre-open 10 mm | fast descent passed; right finger −0.43 mm at the lower stop when the arm settled before the next 1 cm step |
| `out8` | mid-travel grip (36 mm) through fast motion, open at 10 cm, 0.02 m/s approach, close 0.040, carry to 0.20 | grasp and lift succeeded (cube rose with the TCP to z 0.109 at TCP 0.169); the cube slipped near the top of the 0.08 m/s carry lift and fell to the floor; the transfer then used the stale offset and timed out (`LOCAL_IK_NONCONVERGENCE`, 600 steps) |

out8 is the first attempt that grasped the NVIDIA cube and lifted it clear of
the floor; the remaining issues are grip strength during the carry and the
transfer move budget. No raw action, state or metric was edited in any attempt.

## Continuation 2026-12-03 (3): grasp achieved, transfer grip is the hard blocker

| Attempt | Change | Result |
| --- | --- | --- |
| `out9` (`dev-cube-v2/out9`) | close target 0.030 | close reported `GRIPPER_NONCONVERGENCE` (not accepted at the time) |
| `out10` | close 0.040, split transfer, timeout accepted | held the 4 cm verification lift; slipped during the carry; the transfer timed out |
| `out11` | 5 cm verification lift, 3 cm carry steps | grasped; slipped during the carry (final cube on the floor) |
| `out12` | grasp at the cube's middle (dz 0.030) | held the full vertical carry to 0.16 m; slipped during the first lateral transfer move |
| `out13` | close 0.005 (maximum squeeze) | contact penetration 3.3 mm; cube ejected +13 mm x / +26 mm y during the carry |
| `out14` | open 0.070 (2.3 mm/side approach clearance) | same ejection: cube at (0.230, -0.069, 0) after the carry; transfer timed out |

The cube never slips during the arm's approach or the vertical verification
lift; it escapes in the lateral/carry phase in every configuration. The robot
runtime configures the finger joints as `passive_mimic` with `stiffness=0,
damping=0` (`robot_profiles.py` in the validated robot package): the fingers
are driven only by Newton's soft mimic constraint. The master stalls at
~0.0175 m under the cube's reaction (width 0.057-0.060 m; finger contacts
penetrate 1.2-3.3 mm), so the 10 N master effort reaches the cube through a
soft constraint and the pad contact ejects the cube rather than holding it.

The e2e reference shows the same behaviour with a lighter 30 g, 47 mm block:
no episode in `runs/26-expert` ends with the block on the base (the block
falls during the lateral move; the best final positions are dy >= 0.048 m
from the base, z 0.0235 m on the floor). This is the robot runtime/asset
limit, not the arm path: the scene plan solves 3/3 reach targets and the
Cartesian ladder passes the joint limits. A fix would be in the robot
runtime/asset (drive the passive finger joints, strengthen the mimic/contact
constraint, or correct the pad collision geometry); the robot assets are the
validated release from PR #35, so that change is the asset owner's decision
and outside this task's allowed changes.

## Continuation 2026-12-03 (4): manual runner through task-plan on the server FYP gateway

`tools/e2e.py run --config examples/task/block-stack/e2e.manual.json --work
/opt/data/private/isaaclab/e2e-block-stack-20261202/run-manual --stop-after
task-plan --approve-model` on lab30:

- `request` skipped on rerun (already written); the first run failed at `scene`
  with a `REPO` path off-by-one (`parents[2]` resolved to `examples/`); fixed to
  `parents[3]` and reran.
- `scene` ok: `manual_scene_stage.py` prepare/plan/check accepted the manual
  NVIDIA layout (`source: manual-layout`); scene graph `8e6dbf38...` (the same
  accepted fallback scene); settle drift 1.017 mm; penetration 1.7e-5 m;
  `probes_ok` true.
- `refs`, `task-request` (sha `16247628...` from the pinned NVIDIA request),
  `capabilities` ok.
- `task-plan` ok: one structured call through the server FYP gateway (receipt
  `upstream_requests: 1`, `actual_model: gpt-6.1-sol`, server-managed
  `additional_tools` input filtered); table `task-table-29cd...`,
  task `task-7750ddc4...`, status `planned`, 1 episode, no missing
  capabilities.
- `dev-rollout`..`gate` stopped by `--stop-after`; the dev expert is blocked by
  the mimic-grip limit above.

## Robot-runtime diagnostic (2026-12-03)

A scratch copy of the robot package
(`/opt/data/private/isaaclab/a-scene/runtime/robot_assets_mimicdrive_test_20261203`,
48 MB; the validated release is untouched) was prepared with the passive finger
joints given a drive (`passive_mimic` stiffness/damping instead of 0/0). The
scene re-check passed with the copy (scene graph `cd6f833b...`; settle,
penetration and probes ok). Two dev attempts:

| Finger drive | Result |
| --- | --- |
| 6000/35 | pre-open `JOINT_LIMIT`: the left finger dips 8e-6 below its 0 stop at step 4 (1e-6 slop) |
| 300/20 | pre-open `GRIPPER_BLOCKED` at step 0: the active drive's initial lag trips the B gripper stall detection |

The scratch-scene task plan also exposed an FYP gateway transport issue: two
plan attempts returned the complete proposal (`answer.json`) but the gateway
transport record was `incomplete` (`CLI completion lacks completed upstream
transport evidence`). The plan was recovered locally from the saved proposal
through the documented recovery path, preserving the failed operations
(`run-mimic/task/plan.failed-1`, `plan.failed-2`).

Conclusion: driving the passive fingers is the right direction for the grip,
but it interacts with the B gripper control (stall detection and the 1 um
measured-limit slop), so the fix needs a joint B/robot-asset decision rather
than a one-line asset change. The validated-release acceptance remains blocked
by the mimic-grip limit.

### B-side plan sweep (2026-12-03)

Per the B-side proposal, the scratch package drives were swept with the master
at 6000/35, the close target at 0.040 (not 0.005/0.030), the `down_quat(-pi/2)`
pose and the slow approach:

| Finger drive | pre-open result |
| --- | --- |
| 500/10 | `GRIPPER_BLOCKED` at step 104 (width 9.7 mm of the 36 mm request) |
| 1000/20 | `GRIPPER_BLOCKED` at step 105 |
| 2000/30 | `GRIPPER_BLOCKED` at step 103 |

No measured-limit events. The recorded applied targets show why: the gripper
controller stages only the master joint, and the mimic joints' targets remain
0.0 every step, so an active finger drive holds the fingers closed against the
Newton mimic and the stall detector fires.

Minimal scratch B change (not committed; pending B review): in
`datafarm/simulation/isaac_robot.py`, `_stage_joint_targets` expands each mimic
joint's staged target from the master (`multiplier * master + offset`, clamped
to the joint's effective limits) and stages the combined set sorted by joint
index. The original file is kept as `isaac_robot.py.orig` next to it.

With that patch, the drive targets follow the master (verified in the applied
targets) and the pre-open completes. Carry results:

| Configuration | Close | Contact penetration | Carry result |
| --- | --- | --- | --- |
| drive 1000/20 + B patch | 0.040 | ~5.8 mm, ~6 N/pad | cube still slips; max z 0.027 m; lands at (0.220, -0.070) |
| drive 1000/20 + B patch + `contact_properties` for `airbot_single` | 0.040 | ~5.8 mm (unchanged; the cfg did not change the observed contact) | cube still slips |
| drive 1000/20 + B patch (shallow) | 0.056 | ~1.5 mm, ~2 N/pad, close reports `GRIPPER_BLOCKED` | cube still slips; max z 0.029 m; lands at (0.207, -0.088) |

So the finger-drive patch is necessary (without it any drive open-blocks) but
not sufficient: the pad contact cannot sustain the lateral carry at either a
deep or a shallow squeeze. The remaining fix is in the gripper contact model
itself (flat pad collision faces / friction material / a contact stiffness that
takes effect), which is the robot-asset owner's decision. The validated release
is untouched; the scratch package is
`/opt/data/private/isaaclab/a-scene/runtime/robot_assets_mimicdrive_test_20261203`
and the scratch B patch is uncommitted in the lab30 repo copy.

B review of the staging change: PR #42.

### Contact-model sweep (2026-12-03, continued)

The G2 finger colliders are convex hulls of the whole finger mesh with no physics
material (Newton default friction; the cube's material is 0.4). The trace of the
previous slip run (`run-mimic/dev.bpatch-1000`) shows a single contact point per
pad: the cube rocks about the pad axis (~1 rad/s) and walks 30 mm along tool x
before it falls. `padfix/summarize.py` reads an episode and reports lift, hold
drift and the final cube pose.

Scratch `robot_profiles.py` changes (original kept as `robot_profiles.py.pre-multiccd`),
all with finger drive 1000/20, the B staging change, close 0.056:

| Run | Solver change | Max cube z | Held steps | Outcome |
| --- | --- | --- | --- | --- |
| `dev.bpatch-1000` (baseline) | none | 0.027 m | 362 | slips during the vertical lift; `RUNTIME_ERROR` |
| `dev.multiccd` | `enable_multiccd=True` | 0.102 m | 1587 | 4 contacts/pad, ~0.6 mm penetration, cube steady through the full 0.16 m lift; slips on the lateral transfer (cube leaves the pads at step 4170, 1.2 cm into the move); expert returns, cube on the floor 7.3 cm from the base |
| `dev.elliptic` | + `cone="elliptic"`, `impratio=10` | 0.129 m | 3085 | held through the full lift and transfer (relative drift 5.8 mm); the single 6 cm loaded release descent timed out (`LOCAL_IK_NONCONVERGENCE`) 8 cm above the base |
| `dev.elliptic2` | same, expert descends to the release in 2 cm steps | 0.129 m | 3775 | **stacked**: `EXPERT_RETURNED`; cube rests on the base (xy error 1.6 mm, z 0.0639 m on a base at -0.0005 m, tilt < 0.1 deg, speed < 8 mm/s), no finger contact after the retreat |

Multi-contact convex collision fixes the lift; the elliptic cone with
`impratio=10` fixes the lateral slip. Both are MuJoCo-Warp solver options in
`robot_profiles.py`, not mesh changes.

`validate_robot.py --asset airbot_single` on the scratch package (in a `results/`
directory the release omits):

- finger drive 1000/20 + solver options: fails at `reset_0`; the script stages only
  the master, so a driven finger fights the mimic (the same issue PR #42 fixes in B);
- validated profile + solver options only (master 6000/35, passive fingers):
  passes all phases (arm error 3.2e-3 rad, FK error < 1e-7 m).

## Release robot-assets-20261203 and run-1203 (2026-12-04)

`robot-assets-20261203` is the 20261113 package with only `robot_profiles.py`
changed (AIRBOT assets on Newton/MJWarp: `enable_multiccd=True`, elliptic cone,
`impratio=10`), plus the matching `profile_sha256` and `MIGRATION_CHANGES.md`
row. Archive sha256 `6e1817f8c209246116701da954946c620410b71325d77b34eb29b5d6ea6ba4ae`,
19,299,793 bytes, 126 files. `validate_robot.py` passes for `airbot_single` (10
phases), `airbot_dual` (16) and `dualxarm` (14). A local rebuild from the
20261113 archive plus the three changed files is byte-identical to the lab30
package, and the archive downloaded from the release matches.

Runner config `e2e.run-1203.json` (from `e2e.manual.json`): source `85fe7fa`
(`repo-85fe7fa`, `git archive`), robot package `robot_assets_isaaclab3_validated_20261203`,
work `run-1203`.

| Stage | Result |
| --- | --- |
| request, scene, refs, task-request, capabilities | ok; scene re-prepared and checked on the 1203 package |
| task-plan | attempt 1: `spawn_error` (`with_env.sh` not executable in git; fixed in `ee72596`). Attempts 2-3: local 503 before any upstream call; the copied `codex-provider.json` pointed `work_root` at `run-manual/provider`, whose gateway budget belongs to another call identity. Kept as `task/plan.failed-1`, `task/plan.failed-2`. Attempt 4 with `run-1203/provider`: complete, 1 upstream request, `gpt-6.1-sol` |
| dev-rollout | ok: `EXPERT_RETURNED`; episode `d08aa609a65bfa49a11ac8f9b6aa678f407a27c7467263641b4fbfdd7aca3e2e`; cube on the base (0.0645 m above it, 3.0 mm xy, tilt 0.05 deg, 4 mm/s), no finger contact at the end |

Operator labels are now keyed by Episode IR sha256 (`labels.json`
`datafarm.block-stack-labels/2`); judge-build refuses a dev episode without an
entry. A one-variant review render of the dev episode (head and third-person,
`run-1203/dev-review/`, state playback verified) shows the grasp, lift, transfer
and the stacked cubes in the head view; the third-person camera is too far for
the cubes to be legible.

## run-1203b and the label input change (2026-12-04 to 2026-12-06)

Labels written into the repository changed the source pin, so the run that
recorded the labelled episode could not be resumed. `run-1203b` (source
`9912ba1`) reran from scratch: request through dev-rollout ok (task-plan: 1
upstream request, `gpt-6.1-sol`); dev episode
`f5e8cba3615b8905209ec72e3d50f0bbd793567d00fd6a99e4c6947dc86b2249` stacks
(`EXPERT_RETURNED`, cube 0.0641 m above the base, 1.8 mm xy). Its review render
(`run-1203b/dev-review/`, head and the reframed third-person view) was reviewed
by the operator and labelled success.

`8bbe922` makes operator labels a run input: judge-build reads the file named by
the config's `labels` variable (`--labels`), the runner hashes it into the
judge-build stage identity, and `labels.json` is the record.

The lab30 instance ended before `run-1203c` (source `8bbe922`) started; the
upload of the source delta failed with the connection closed. Persistent
evidence (`run-1203`, `run-1203b`, the 20261203 robot package, Tailscale state)
lives on the private volume `/opt/data/private/isaaclab`. Judge freeze,
acceptance, Judge evaluation, render, HDF5 export and gate have not run.

## Floor mount without clamp hardware, and carry sway (2026-12-06)

Operator review of `run-1203c` dev episode `bb1a5351` confirmed the stack but
flagged two problems: the cube sways during the carry, and the robot still shows
its C-clamp mounting hardware. Neither episode `bb1a5351` nor `f5e8cba3` is used
for acceptance.

- Clamp: hardware removal (`d118150`) only applies with `"mount_style":
  "tabletop"`; the layout used an explicit `base_pose` at z 0.28 m with no
  support. The layout now places the robot on the floor (`on: floor`,
  `mount_style: tabletop`, `xy_m [0.3, 0.13]`, `yaw_deg -90`). `robot_base_pose`
  raised `KeyError: 'floor'` for a floor-mounted robot; it now uses z = 0 like
  floor nodes. Scene check on lab30 (`padfix/floor-scene`): base z 0.001 m,
  `mount_plate_link`, `mount_plate_link_black` and `mount_plate_link_screw_black`
  deactivated, 3/3 reach targets (errors below 0.5 mm).
- Sway: the cube rotated about the pad axis (shallow grip, `condim=3`, no
  torsional friction). The expert now closes to 0.050 (was 0.056), carries in
  2 cm moves at 1 cm/s with a settle hold after each, and lowers in 2 cm steps
  with a hold after each. The approach ladder stops at `APPROACH_Z` above the
  floor instead of a fixed 0.30 m drop from the home pose (the floor mount lowered
  the home pose; the first floor trial drove the TCP to the floor:
  `LOCAL_IK_NONCONVERGENCE`).

`padfix/sway.py` measures the held cube's rotation relative to the TCP from
grasp to release:

| Episode | Scene | Max in-hand rotation | Cube angular speed p95 / max | Final xy error |
| --- | --- | --- | --- | --- |
| `bb1a5351` (run-1203c) | base_pose z 0.28, clamp shown | 31.4 deg | 1.44 / 6.05 rad/s | 4.6 mm |
| `1c66f06c` (`padfix/dev-floor2`) | floor, clamp removed | 2.0 deg | 0.19 / 1.51 rad/s | 1.7 mm |

The asset-level torsional-friction change (`condim=4`) is not needed for this
task and was not released.

## Judge freeze and first full chain to gate: run-1206 (2026-12-06)

`run-1203d` reached the Judge and stopped there five times. Each stop was a separate
defect, fixed in this order and kept as `judge.failed-*` / `provider/judge-build.failed-*`
in that run:

| Stop | Cause | Fix |
| --- | --- | --- |
| Judge model calls recorded `incomplete` | the Codex CLI closes its socket after `response.completed` while upstream still streams; the gateway hit `BrokenPipeError` (Judge answers ~138 KB, task-plan 27 KB never did) | `c399d7e`: on early client close, keep reading and checking upstream; completion is judged upstream |
| `needs_input`: episode exceeds 32 MiB worker input | a 7.7k-step trace projects to ~131 MiB and parses into ~1.1 GiB | `fb3eb24`: worker defaults 256 MiB input / 3072 MiB memory, bounded env overrides |
| independent cases rejected: source binding differs | the reviewer never saw the episode's top-level layout and guessed one; two authors read null contact ends as possibly the cube | `197c65f`: reviewer input carries the real layout; null ends defined |
| independent cases rejected: empty `robot.joint_names` | a full case (rest window needs 61+ steps of ~8 KB) cannot fit a 12k-token reviewer output | `48d7cfa`: reviewer writes keyframes; `judge/keyframes.py` expands them on the recorded first state and the host validates the result like a recorded episode |
| accept rollout refused to start | accept-config wrote `judge_freeze` as `{bundle, sha256}`; `scene_job` requires `{directory, sha256}` | `be550e3` |

Hot-patching the source tree of `run-1203d` mixed source versions, so the chain was run
again from a clean tree: `repo-be550e3` (a `git archive` of `be550e3`), work
`run-1206`, config `e2e.run-1206.json` (same stages as `run-1203d`; only run id, work and
repo paths differ). The first launch stopped at task-plan because `WORK/codex-provider.json`
had not been copied into the new work directory (README requirement, no model call made);
after copying it with `work_root` moved to `run-1206`, the run completed:

| Stage | Result | Wall time |
| --- | --- | --- |
| request, scene, refs, task-request, capabilities | ok (first launch) | 1.5 min |
| task-plan | ok, FYP gateway | 27 s |
| dev-rollout | ok, episode `ee1bbcf9` | 15.7 min |
| dev-label | `success` (auto, `stack.*` thresholds from facts.json) | 2 s |
| judge-build | frozen on candidate 1, freeze `8c4fe6ff` | 7.7 min |
| accept-config | ok | 1 s |
| accept-rollout | ok, episode `2b1e991b`, 7718 states, `EXPERT_RETURNED` | 16.4 min |
| judge-eval | `success`, `STACK_SATISFIED` | 2 min |
| render-spec, render | ok, 8 videos (head / third_person × 2 materials × 2 lights), 64.3 s, 1930 frames | 9 min |
| export | `accept/episode.h5`, sha256 `675c6593`, 76 MB | 44 s |
| gate | `pass` | 2.6 min |

Judge build: author 3100 and reviewer 1494 output tokens, both receipts `complete`. Review
verdict `pass` with two keyframe cases (60 steps each): `released_resting_stack`
(success) and `inverted_moving_cube_at_robot_without_base_contact` (failure, violates all
seven conditions). All three cases (dev + 2 independent) scored as labelled, deterministic
on repeat.

Accept verdict metrics: relative root z 0.06442 m (target 0.0645, error 0.08 mm), xy
offset 1.2 mm, tilt 0.0015 rad, 4 cube-base contacts with deepest -0.30 mm, 0 robot-cube
contacts, rest max speed 0.0097 m/s over the full 0.5 s window.

Gate checks, all true: `episode_document_intact`, `episode_trace_complete`,
`judge_bundle_verified`, `judge_reevaluated_success`, `judge_matches_recorded`,
`render_manifest_intact`, `state_playback_verified`, `hdf5_valid_bitexact`,
`hdf5_bound_to_episode`.

Visual check of `third_person.m0.l0.mp4` at 5/15/25/35/45/64 s: the cube is picked from
beside the base, carried, set on it and released; the gripper lifts clear and the stack
stands at the end.

Not established by this run: action replay (`action_replay: unverified` in the
episode ref), any rate across seeds (one accept seed), and the dev label is the
operator-approved MVP auto label, not an operator review. Output is synthetic simulation
data, not real-ready data. The branch head `69b1d34` adds a merge of `origin/main` after
`be550e3`; `run-1206` ran `be550e3`.

## One-sentence pose and clamp-free mount fix: CPU verified, lab30 pending (2026-12-07)

Branch `fix/scene-author-pose`. The code fix below is CPU verified; the lab30
one-sentence run is pending and will be recorded in its own section.

### Generic code fix

- The round prompt and scene-layout contract explicitly require `robot.base_pose`
  with exactly `frame_id: world`, `position_m` (three finite numbers in metres)
  and `quaternion_xyzw` (a unit quaternion in `[x, y, z, w]` order).
  The host rejects unknown/missing or invalid fields with the offending field
  and the complete expected contract. It never renames aliases. A two-round CPU
  regression verifies that the plan error reaches the next prompt and that the
  failed layout is kept unchanged for the agent to repair.
- The generic prompt explains that `mount_style: tabletop` means a clamp-free
  surface mount, including `on: floor`, not necessarily a table. Floor/tabletop
  mounts must have a prepared `collision.base_mount.kind: surface`, even with an
  explicit pose; otherwise the host asks for `mount_style: tabletop` and a new
  prepare. Changing the style now invalidates the prepare key, so a corrected
  round cannot reuse a clamped record. Existing keys for layouts without a style
  and reuse after position-only edits are preserved.
- Optional CLI `--guidance` supplies task-scoped text to every round, saved in
  each prompt. The example scene stage sources `with_env.sh` and declares the
  guidance file as an input. There are no block-stack asset IDs or coordinates
  in generic code. A surface record is a CPU contract check, not visual proof
  that every clamp prim is absent; simulator and render inspection remain pending.

### Hinting scope

The sentence is now:

> Stack one NVIDIA cube on top of another NVIDIA cube on the floor with the AIRBOT single-arm G2 robot.

Compared with the original “stack the cube on the other cube”, it supplies the
cube family, robot variant and floor context. This is a **lightly guided** test,
not an unhinted/zero-shot asset-selection test. `scene-author.md` adds only that
the robot must be floor-mounted with no C-clamp visible, and that both cubes
start on the floor within reach. Neither input supplies object IDs, asset IDs,
robot xy/yaw, cube coordinates or a manual layout. Asset discovery and placement
remain the agent's job; correct NVIDIA selection, reachability, stability and
visual compliance are not established by the CPU results or the manual baseline.

### Local evidence

| Check | Observed result |
| --- | --- |
| Test-first baseline (`01ba381` layout/authoring modules loaded in memory, without changing the worktree) | 22 failed, 3 passed, 3 deselected in the pose/mount regressions |
| Final CPU suite | 163 passed, 1 skipped, 19 subtests passed (13.67 s); skip: no local PRoot executable |
| `make lint audit` | Exit 0; 11 standing rules, zero violations; 7 import contracts kept, 0 broken; instruction audit `errors: []` |
| lab30 one-sentence path / independent acceptance | Pending; no new GPU, render, HDF5 or gate evidence from this session |

CPU tests used the repository venv with `CUDA_VISIBLE_DEVICES=` and
`PYTHONPATH=src:tests`, covering `test_scene_author_pose.py`,
`test_scene_authoring.py`, `test_scene_layout.py`, `test_scene_conformance.py`,
`test_scene_authoring_sandbox.py`, `test_scene_files.py`, `test_scene_load.py`,
`test_scene_rollout_factory.py`, `test_request_drafting.py`,
`test_request_schema.py` and `test_request_to_task.py`.
The protected e2e runner source, tests and reference doc were not edited.
These are software/fixture results, not physical or visual acceptance.

### Orchestrator handoff: exact configuration surface

Copy `examples/task/block-stack/e2e.json` into a fresh deployment config. Set a
fresh top-level `run_id` and `work`, and bind `source_pin` to the actual landed
source (`branch: fix/scene-author-pose`, `repo_commit: <actual commit>`), not the
example's old branch or the manual baseline. Preserve prior run roots and IDs.
The complete `variables` list is:

| Variable | Required binding |
| --- | --- |
| `repo` | Fresh lab30 checkout/archive of that source |
| `cpu_python` | Server CPU venv with this checkout's DataFarm dependencies |
| `isaac_python` | Qualified Isaac Lab interpreter (prepare and physics/render) |
| `env_script` | Server Isaac environment script |
| `cache` | Server SimReady cache/index usable for agent discovery and prepare |
| `robot_package` | Qualified server robot package |
| `scene_agent_config` | Fresh run's `scene-author.json` |
| `sentence` | The natural-language sentence quoted above, without added hints |
| `hf_endpoint` | Server-reachable Hugging Face endpoint |
| `codex_provider_config` | Fresh `WORK/codex-provider.json` |
| `request_llm_config` | Fresh run's `request-llm.json` |

Private configs needed: `request-llm.json` (model, current server endpoint,
credential variable name; `configs/llm.template.json` shape),
`scene-author.json` (`configs/scene-author.template.json` shape: backend/model/CLI,
price table, sandbox runtime, credential passthrough names, physics check settings,
wall/cost limits), and `codex-provider.json` (server executable/model/current
gateway and fresh provider budgets). Task-plan and judge-build read the last file
specifically at `WORK/codex-provider.json`, regardless of a variable pointing
elsewhere; their generated per-stage provider roots are below the fresh work root.

Retain repository inputs `scene-author.md`, `facts.json`, `motion.json`,
`budgets.json`, `control-profile.json` and `appearance.v1.json` unchanged in that
source. Use the deployment's `with_env.sh` inputs (`ISAAC_ENV`, `FYP_ENV`,
`TAILSCALE_ENV`, `FYP_PROXY_URL`, plus the configs' credential variable names),
server-local executables/current gateway and existing model authorization; do not
revive the obsolete Mac relays. The full model-backed runner needs
`--approve-model` under that authorization. Do not replace request/scene stages
with the manual baseline or reuse its accepted report.

The hand-written expert and MVP `auto_label.py` remain validation shortcuts.
Keep every failure and require an actual independent acceptance verdict and
visual clamp/reach/stability inspection on lab30. Any resulting data is synthetic
simulation data, not real-ready data or formal dataset delivery.
