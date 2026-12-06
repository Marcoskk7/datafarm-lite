# Block-stack with the NVIDIA cube (PR 3)

This is the first task example for the cross-A/B e2e runner. The task is
"stack the cube on the other cube"; the cube is the NVIDIA SimReady asset
`primitives_cube_nvidia_a01`.

## Files

| File | Purpose |
| --- | --- |
| `request.yaml` | `datafarm.request/1` with `scene.goal: on`; two cube objects. |
| `request.nvidia-cube.yaml` | Pinned variant: `category: nvidia_cube` and the NVIDIA task sentence. |
| `scene-layout.json` | Fallback accepted layout (a fallback, not the scene-author output). |
| `expert.py`, `expert_side.py` | Hand-written block-stack experts (`TaskExpert.run(self, robot)`; no decorators), adapted from the e2e `expert_stack.py`; not Codex or CaP output. |
| `control-profile.json` | TCP/gripper profile for this expert (200 calls, speed policy `report`, 1 µm numerical measured-joint slop). |
| `facts.json` | Host-measured cube parameters and the operator-approved (2026-12-06) `stack.*` acceptance thresholds for the task request. |
| `motion.json`, `budgets.json` | Capability builder inputs. |
| `appearance.v1.json` | Isaac RTX material/light variants; the `cube` slot. |
| `labels.json` | Record of operator labels keyed by Episode IR sha256 (earlier runs). |
| `auto_label.py` | `dev-label` stage (MVP shortcut, operator-approved 2026-12-06): labels the dev episode from the `stack.*` thresholds and writes `WORK/dev/labels.json`, which judge-build reads. The Judge implements the same thresholds, so the dev case is not independent evidence; the review model, its own cases and the operator's review of the acceptance render remain. Real deliveries go back to operator labels. |
| `plan_task_stage.py`, `dev_rollout_stage.py`, `stage_pipeline.py`, `request_stage.py` | Task-output glue for the runner stages. |
| `manual_scene_stage.py` | Fallback scene stage: runs `scene_assemble.py prepare/plan/check` on the hand-authored NVIDIA layout and writes the report `refs` reads, with `source: manual-layout`. |
| `e2e.json` | Runner config with the full stage table (deployment-local lab30 paths). |
| `e2e.manual.json` | Acceptance table for the manual NVIDIA layout: pinned NVIDIA request, `manual_scene_stage.py`, then the same stage functions as `e2e.json`. |

## NVIDIA cube facts

- Cache: `/opt/data/private/isaaclab/simready-cache/primitives_cube_nvidia_a01`
  (repaired to the pinned commit `99bb6c7c...`; all 30 BOM hashes verified).
- Visual bbox 0.064663 m cube, root origin at the bottom centre; mass
  0.056423 kg; license CC-BY-4.0.
- CoACD collision hull top at 0.058743 m; the G2 0.072 m opening fits the cube
  with 7.3 mm total clearance.

## Status (2026-12-03)

The fallback NVIDIA-cube scene is accepted (prepare/plan/check; 3/3 reach;
stable settle; penetration 1.7e-5 m; `cube_on_cube` probe passes with
`--probe-s 6`). The task request/capabilities/task plan are generated
(`task-7750...`, planned). The expert now grasps the cube: the grasp heading is
`down_quat(-pi/2)` because the G2 closes along the TCP z axis, and this heading
also aligns the closing axis with the +x transfer. Dev attempts `out8`-`out14`
grasped and lifted the cube; the cube then escapes the pinch during the carry or
the lateral transfer in every tried configuration (open 0.066/0.070, close
0.005-0.040, speeds 0.02-0.25 m/s). The robot runtime configures the finger
joints as `passive_mimic` with `stiffness=0, damping=0`, so the 10 N master
effort reaches the cube only through a soft mimic constraint; the e2e reference
with the lighter 30 g, 47 mm block shows the same lateral escape and none of
its episodes ends with the block stacked. This is the current hard blocker (the
robot runtime/asset owner's decision); see
`verification/e2e-block-stack-20261202/README.md` (continuation 3). The generic
scene-author run (`work-author`) completed and was accepted by the host, but the
agent chose `primitives_block_a01` / `primitives_block_red_a01`, not the NVIDIA
cube; it is not used. The pinned `request.nvidia-cube.yaml` run
(`work-author-nvidia`) correctly selected `primitives_cube_nvidia_a01` in both
rounds, but its layouts used `xyz_m`/`quat_zwyz` for `robot.base_pose` instead
of the schema's `position_m`/`quaternion_xyzw`, so the host plan failed and no
accepted scene-author report exists. The manual NVIDIA layout path
(`e2e.manual.json` + `manual_scene_stage.py`) is the acceptance route while that
is unresolved. No Judge, acceptance, render, HDF5 or gate result exists.

## Running on lab30

The runner configs are deployment-local. The model-backed stages (task-plan,
judge-build) use the server Codex through the repository's FYP gateway:

- `with_env.sh` sources `/home/isaac/fyp-bridge/FYP-marcus20220122.env` and the
  server Tailscale proxy env
  (`/opt/data/private/isaaclab/tailscale/proxy.env`), prepends
  `/home/isaac/node/bin`, and defaults `FYP_PROXY_URL=http://127.0.0.1:1055`.
- `WORK/codex-provider.json` (`executable`, `model`, `gateway`) is
  deployment-local; no credential value is committed. Each model stage
  (task-plan, judge-build) copies it with its own `work_root`
  (`WORK/provider/<stage>`): the gateway budget, including its one-hour
  deadline, is per stage, so an operator review between the two stages cannot
  expire judge-build's window. The file's own `work_root` is not used.
- The Codex CLI needs no `codex login`: `bind_gateway`/`FypGateway` injects an
  ephemeral key for the structured call.

```bash
python tools/e2e.py run --config examples/task/block-stack/e2e.manual.json \
  --work /opt/data/private/isaaclab/e2e-block-stack-20261202/run-manual --approve-model
```

The Mac relay (8899/8897, lab30 4001) is not used for new model calls.

## Expert provenance

`expert.py` and `expert_side.py` are hand-written task outputs by the coding
agent (Claude), adapted from the e2e `expert_stack.py`. They are not Codex or
CaP output. The Codex login/relay blocker affects only the request-draft,
task-plan and Judge model calls; it does not affect writing or running the
expert.
