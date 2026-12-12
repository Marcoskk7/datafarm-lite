---
name: scene-author-known-failures
description: >-
  Append-only record of scene-author failures measured on lab30 (asset choice, articulation, fetch, reach).
  Load when writing scene-layout.json for any request. Each entry has the symptom as the host reports it,
  the cause and what to do instead. Not a list of preferred assets for any particular task.
---

# Scene author: known failures

Each entry comes from a real run (date, run directory). Read the symptom column first: if a host diagnostic
in your prompt matches it, apply the fix instead of retrying the same layout. Append new entries at the end;
never rewrite old ones.

## SA-1 Articulated SimReady assets break `check` (2026-12-08, batch-1208 s06, s08)

- **Symptom**: `check could not run: tools/scene_assemble.py check exit 1 without check.json` with
  `Found N joint(s) not belonging to any articulation ... Orphan joints: [.../Joints/...]` (body `rigid` or
  `kinematic`) or `Not all regular expressions are matched ... .*: []` (body `articulation`).
- **Cause**: the asset carries joints in its USD (for example `misc_cube_3in_a01` has `joint_part_01_joint_00`;
  `tray_sterilization_instrument_c02/c03` have lock joints) but no usable articulation root. Neither
  `rigid`/`kinematic` nor `articulation` loads it. Switching `body` between rounds does not help: 4 rounds
  were spent on this in s08.
- **Do instead**: run `tools/simready.py probe <asset>` before choosing. If it lists any joint and the request
  does not need a moving part, pick another asset without joints. For blocks and cubes use the `primitives_*`
  assets (`primitives_block_a01`, `primitives_block_red_a01`, `primitives_block_blue_a01`,
  `primitives_cube_nvidia_a01`).

## SA-2 A jointless tray or bowl cannot be a `receptacle` (2026-12-08, batch-1208 s06 round 1)

- **Symptom**: `host prepare failed ... IRError: <asset>: a receptacle needs a prismatic or revolute joint;
  jointless cabinets are background`.
- **Cause**: the AssetRecord validator requires a joint for role `receptacle`. A plastic tray, plate or bowl
  has none.
- **Do instead**: keep the role the request gives. If the request says `receptacle` for a container that has
  no moving part, the request itself is inconsistent; do not swap in an articulated asset to satisfy the
  role (that leads to SA-1). Report it in your final message.

## SA-3 Fetch failures from the mirror (2026-12-08, batch-1208 s08, s09)

- **Symptom**: `host prepare failed ... simready fetch exit 2` with `404 for https://hf-mirror.com/...`
  (asset not mirrored, e.g. `table_dark_wood_metal_frame`) or `HTTP Error 429: Too Many Requests`
  (many parallel runs resolving `revision/main` at once).
- **Do instead**: on a 404, choose another asset. On a 429, keep the same layout; the next round usually
  fetches. Prefer assets already in the host cache: they appear in `host/asset-records.json` after any
  earlier round and need no fetch.

## SA-4 Reach targets a few centimetres out of reach (2026-12-08, batch-1208 s02, s03, s06, s07, s10)

- **Symptom**: `plan: reach target <name> unreachable: position error 0.008-0.12 m`.
- **Cause**: objects placed near the edge of the arm's workspace, or grasp targets placed high above small
  objects. This was the most common round-1 failure (5 of 8 runs).
- **Do instead**: move the object toward the robot base by roughly the reported error plus 3 cm, or lower the
  target height. In the six accepted scenes of this batch, every object that carried a reach target sat
  0.25-0.49 m from the robot base in the plane, in front of it. With five objects on a table, two staggered
  rows (as in s01 and s02) fit inside that band where a single wide row does not.
