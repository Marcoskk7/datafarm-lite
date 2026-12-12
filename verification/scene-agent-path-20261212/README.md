# One-sentence scene path on lab30 (2026-12-12)

Source: `d476dd8` (branch `feat/scene-agent-path`), synced as an archive to
`lab30:/opt/data/private/isaaclab/e2e-block-stack-20261202/repo-d476dd8`.
Model stages: Codex `gpt-6.1-sol` through the lab30 gateway (`127.0.0.1:8899`), no Mac relay.
This is a scene-stage check only; no rollout, Judge or render ran.

## e2e request -> scene -> refs (`run-1212`)

`examples/task/block-stack/e2e.json` with deployment paths substituted, `--stop-after refs`.
Sentence: "Stack one NVIDIA cube on top of another NVIDIA cube on the floor with the AIRBOT single-arm G2 robot."

- request: `category: nvidia_cube` on both cubes (brand kept).
- scene: accepted in round 3 of 5. Rounds 1 and 2 failed only on reach
  (`base_cube_stack_release` 2.5 cm and 2.0 cm short). No pose-field or mount errors.
- Accepted robot: `on: floor`, `xy_m [0, 0]`, `yaw_deg 0`, no `mount_style` / `mount` (clamp-free prepare).
- refs: `refs/scene.json` -> SceneGraph `9f9df723...`.

![floor scene](floor-front.png)

## Tabletop mount (`table-1212`, `tools/scene_batch.py`)

Sentence: "Put the red block on top of the blue block on a table, with the AIRBOT single-arm G2 robot standing on the table."

- request: `red_block`, `blue_block`, `table`.
- scene: accepted in round 1. Robot `on: object.table`, `xy_m [-0.3, 0]`; check and visual gate passed.
  The C-clamp is not visible in the snapshots.

![table scene, front](table-front.png)
![table scene, behind robot](table-behind.png)
