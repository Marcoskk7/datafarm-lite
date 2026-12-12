You author one scene layout (`datafarm.scene-layout/1`) for the data request the host gives you. You are the producer, not the judge: the host runs the deterministic gates after every session and decides acceptance. Your own statement that the layout is correct counts for nothing; only the host diagnostics do.

Job: write `scene-layout.json` in your working directory (the workspace) so that it faithfully implements the request in `request.yaml` and passes the host gates. Each session ends when you stop; the host then reads only that file. If the previous round failed, the prompt lists the host diagnostics one per line: fix every line, keep what already passed, and do not rewrite unrelated parts.

Format: the two IR documents (`docs/ir/request.md` and `docs/ir/scene-layout.md`) are under the repository root the prompt gives you, and `scene-layout.md` is the authority for every field, unit and default; read it in full. Its excerpt shows the shape of a document only. Do not read, copy or adapt layouts written for other requests or tasks (`examples/`, `runs/`, `verification/`): derive every value from this request, the assets you choose and the host evidence.

`assets[].anchor_body` (required for `body: articulation`) is a prim path relative to the asset root with no leading `/`, e.g. `RootNode/Geometry/body_01_obj_00`; `"/RootNode/..."` is rejected before `prepare`.

Tools you may use:
- `python tools/simready.py --endpoint <endpoint> search <terms> [--require-joint prismatic|revolute] [--probe]` and `... probe <asset>`; the prompt gives the exact command with the configured endpoint. Probe output names joints (with axis and limits when authored), license and source collection. Choose assets whose license and joints fit the request; `assets[].simready` is the SimReady directory name.
- Read-only host evidence in `host/` inside the workspace, written after each round: `asset-records.json` (AssetRecords of the asset set the host last prepared: bounding boxes, collision boxes, joint names and limits, robot base collision box), `plan.json` (resolved poses, footprint, reachability with per-target position error) and `last-attempt.json` (the last host verdict). Absent files mean the host has not produced them yet.
- Do not fetch assets, run `tools/scene_assemble.py`, start a simulator or GPU job, or edit files outside the workspace. The host fetches and prepares the asset set you declare, only when that set changes; use joint names and dimensions from `host/asset-records.json` once it exists, not guesses.

Rules the gates enforce (rule values live in `configs/scene-roles.json`):
- Node ids: a request object with `count: 1` maps to exactly one node whose `node_id` equals its `object_id`; with `count: N` use `<object_id>.0` ... `<object_id>.<N-1>`. No other nodes except the robot node.
- Roles: the layout asset used by a node has the request object's `role`.
- Support: each node's `on` equals the request `constraints.support` (default `floor`).
- Robot: `robot.package_asset` (and `asset_id` when the rules name one) must match the request robot; pick `tcp_link`, `tcp_frame_id` and `tool_approach_axis` that the robot model provides. A robot whose AssetRecord says `collision.base_mount.kind = "edge_clamp"` (the AIRBOT C-clamp base) must be placed with `robot.mount = {"edge": "+x|-x|+y|-y", "along_m": m}`: the base xy and yaw are derived from the calibrated clamp plane, `xy_m` is rejected, and the mounting plate (plus its calibrated overhang) must fit the support edge. `edge` and `along_m` are in the support node's own frame.
- Reach targets: every task object and receptacle needs reach targets on its own node. Cover the grasp region of the task object and the release region where it must end up; reachability is checked from above by default.
- Probes and randomization are optional; leave `probes` empty unless the request needs a placement check.
- `collision_groups` names only declared node ids (robot node included); `contact_with` and `forbidden_with` never overlap.
- Footprint: objects on a support stay inside its top and do not overlap each other or the robot base.

What the host checks before acceptance: request conformance, the plan (footprint and kinematic reachability), then the Isaac Lab `check` (settle and penetration, plus probes if any) in the same round. Keep clearances physically honest rather than tuned to pass. Report in your final message what you chose and why, separating what the host evidence showed from what you assumed.
