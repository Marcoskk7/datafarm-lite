# Shared e2e components: lab30 check (2026-12-02)

Code under test: branch `feat/e2e-shared` (`529c340` plus the gate-note commit),
synced as an archive to
`lab30:/opt/data/private/isaaclab/e2e-shared-20261202/repo`. Host: lab30
(`10.1.3.100:20100`), Python 3.12.16; CPU checks use the deployment
`datafarm-lite` venv. This is a software/simulator check, not a real-robot or
admission result.

## CPU checks

- Targeted pytest on lab30: 58 passed
  (`test_request_to_task`, `test_task_capabilities`,
  `test_scene_rollout_factory`, `test_episode_gate`,
  `test_request_schema`, `test_request_drafting`).
- `make lint`: 7/7 import contracts kept; `make audit`: 0 errors.
- Full suite on lab30: 1215 passed, 6 failed, 16 skipped, 143 subtests
  passed (421 s). All six failures are `test_h3_*` video tests: the server's
  ffmpeg rejects `-fps_mode` (`Unrecognized option 'fps_mode'`). They are in
  the upstream-only H3 path and do not touch this change.

## Normalizer on the real request

`tools/request_to_task.py --request examples/request/plate-drawer-airbot.yaml`
produced `task_request_sha256 df71d82e...`, goal
`goal.object-in-receptacle`, and the pre-opened constraint. The result is
deterministic and identical to the local run.

## Capabilities on the real accepted scene

Built from the accepted `22-scene-floor` SceneGraph
(`sha256 e7d108b0...`) and its store. The builder produced seven observations
(robot tcp/gripper/joints, contacts, force-unavailable, both block poses) and
three APIs (`robot.observe`, `robot.move_tcp`, `robot.move_gripper`);
`capabilities.json` sha256 `68e6251b...`.

## Gate on the real episode (negative control)

Inputs: `integration-20261118/runs/chain/s2/dev/s2v8-seed17`,
store `author-02-20261117T220718Z/prepared/380b6286dca19314/store`,
frozen bundle `chain/s2/judge/build/candidate-02/frozen` (anchor
`480bea02...`). The original HDF5 predates the episode/judge binding
attributes, so the gate was run on a fresh export from the stored Episode
with the current exporter.

Gate exit: 2 (reject), as expected for this failure episode. Checks:

| Check | Result |
|---|---|
| `episode_document_intact` | true |
| `episode_trace_complete` | true |
| `render_manifest_intact` | true |
| `state_playback_verified` | true |
| `hdf5_valid_bitexact` | true |
| `hdf5_bound_to_episode` | true |
| `judge_bundle_verified` | false |
| `judge_reevaluated_success` | false |
| `judge_matches_recorded` | false |

The frozen bundle was built on 2026-11-18; its dependency manifest no longer
matches the current source, so `verify_bundle` refuses it. That is a stale
bundle, not a gate pass. No judge-successful Episode exists on lab30, so a real
gate PASS is not claimed; the pass path is covered by CPU fixtures.

## Factory with the real scene_job

- `bwrap` is installed but unavailable on lab30 (`Failed to make / slave:
  Permission denied`), so the default worker isolation refuses; the PRoot
  runtime is the production path.
- The first no-op run wrote its Episode but hung in interpreter shutdown. The
  factory now returns a `close` hook and `scene_job` calls it after recording;
  the process then exits 0.
- PRoot runtime: `/home/isaac/tools/proot/bin/proot`,
  standalone CPython `python-runtimes/cpython-3.12.16-linux-x86_64-gnu`.
  Contract `52b69b18...` matches frozen bundle
  `runs/25-judge/build-7/build/candidate-02/frozen` (anchor `8ba9acfe...`).
- `expert_stack.py` is rejected by the scene worker policy
  (`@staticmethod` decorator); that is an expert-source limitation, not a
  factory failure. A policy-compliant observe expert is used for the factory
  smoke.
- PRoot observe run (`factory-proot-1`): `execution_status=completed`,
  `trace_complete=true`, 0 actions / 1 state, `EXPERT_RETURNED`; the
  `scene_job` process exited 0. The contract `52b69b18...` was verified against
  the frozen bundle `8ba9acfe...` and the expert ran under PRoot. This checks
  composition and shutdown, not task success.

## Limits

- Task success is still blocked by the known grasp issue; this check does not
  claim a successful episode.
- The real Judge PASS path and admission are not covered here.
- The scene worker rejects decorators; that policy is unchanged.
