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

The dev rollout is the stage that feeds the Judge author; it is recorded
directly through the trusted factory + `record_scene_episode` because the
Judge contract does not exist yet, and `scene_job`'s PRoot path requires one.

| Attempt | Result | Evidence |
| --- | --- | --- |
| 1 | `open gripper failed SPEED_LIMIT` | `dev-seed-0` (episode ref `8984e00d...`); the G2 passive mimic opening overruns the reference. |
| 2 | `move_tcp failed JOINT_LIMIT` in the home vertical ladder | episode ref `5d53efd3...` (with `measured_speed_policy: report`) |
| 3 | `move_tcp error HOST_REQUALIFICATION_REQUIRED` at the lateral move after the failed lower-height rotation | episode ref `240bb573...` |

All attempts preserve the full Episode and result; no raw action/state was
edited, and no Judge threshold was changed. The blocker is the arm approach:
the top-down grasp orientation drives a wrist joint into its limit from the
home pose, and the single lower-height rotation is not reachable either; the
host then refuses further moves. The e2e `plan_stack.py` joint-space via
approach is the reference for the next expert revision. The cube asset itself
is not the blocker: the 64.663 mm cube fits the 72 mm G2 opening and the 47 mm
block expert's grasp geometry was the starting point.

## LLM path

The lab30 relays were down. The Mac's `fyp_pi_bridge.py` (8899) and
`fyp_codex_proxy.py` (8897) were reverse-forwarded to lab30; the lab30
Anthropic adapter listens on 4001. Chat (`gpt-6.1-sol`), Responses
(`gpt-6.1-sol`) and Anthropic (`claude-opus-5-5`) probes returned PONG.
Credentials stay in the existing bridge environment; none entered argv,
artifacts or logs.

## Runner

`examples/task/block-stack/e2e.json` contains the 15-stage runner table
(request, scene, refs, task-request, capabilities, task-plan, dev-rollout,
judge-build, accept-config, accept-rollout, judge-eval, render-spec, render,
export, gate). The stage glue is in `examples/task/block-stack/`. The stage
engine was exercised in PR #36 with fake stages; this run did not reach a full
green execution because the dev expert is blocked. The scene-author and
request-draft stages were not executed in this check; the fallback scene and
the hand-written request were used.

## Limits

- No completed dev grasp, Judge freeze, acceptance episode, render, HDF5 or
  gate; no judge-successful episode.
- The one-sentence scene-author path and the full runner execution remain
  blocked by the expert/arm approach, not by the NVIDIA cube asset.
- The fallback scene is a debugging input; it is not the scene-author output.
