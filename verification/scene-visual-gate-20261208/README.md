# Scene visual gate, real-machine check (lab30, 2026-12-08)

Host: lab30 (RTX 5090, Isaac Sim 6.2 / Isaac Lab 3.0). Model calls go through the lab30 fyp_api gateway
(`127.0.0.1:8899/v1`, gpt-6.1-sol). Source: this branch synced to
`/opt/data/private/isaaclab/e2e-block-stack-20261202/repo-visual`.

## 1. Snapshot tool on an existing checked scene

`tools/scene_snapshot.py --work <prepared> --out-dir <views> --headless` on the block-stack scene that had
already passed `check` (`scene-bench-1208/b1/prepared`).

| Run | Result |
|---|---|
| First run (cold Kit / shader cache) | rc 0, 435 s |
| Second run | rc 0, 35 s |

The first view set (`top`, `behind_robot`, `side`) was rejected by eye: in `top` the gripper hung over the
cubes, and in `side` the arm covered them (`rejected-v1-top.png`). The views were changed to `overhead`,
`front` and `behind_robot`, all looking from directions where the robot does not block the objects.

## 2. Review: positive and negative

| Scene | gpt-6.1-sol | claude-opus-5-5 |
|---|---|---|
| Checked scene, unchanged | `ok: true` | `ok: true` |
| Same scene, `object.cube` lifted 0.15 m in the SceneGraph (`negative-floating-front.png`) | `ok: false`: "object.cube is suspended above the floor; lower it onto the floor" | `ok: false`: "object.cube sits about 15 cm above the floor ... lower it onto the floor" |

## 3. Full loop: one sentence's request → accepted scene

`tools/scene_author.py` on `run-1207b/request.yaml` (stack one NVIDIA cube on another, on the floor). Codex agent
(gpt-6.1-sol), no sandbox, `--max-rounds 5`.

- Accepted in round 1: conformance ok, plan ok, Isaac check ok, visual ok.
- Timings: agent 112 s, then prepare + plan + check + snapshot + review 180 s; about 5 minutes in total.
- Visual calls: the first returned `http_599` from the gateway after 98 s; the built-in retry returned `ok: true`
  in 11 s. Both calls are in `agent-calls.jsonl` (component `scene-author/visual`).
- Report: `accepted_layout.views = attempts/001/views`, and the snapshots were copied to `workspace/host/views/`.
- Accepted snapshots: `accepted-overhead.png`, `accepted-front.png`, `accepted-behind_robot.png`.

Not covered: a real round in which a visual rejection fed back to the agent and it fixed the layout (that path
is only covered by unit tests). One request only, no parallel runs.
