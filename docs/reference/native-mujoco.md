# Native MuJoCo feasibility path

Use Linux with Python 3.12 and install `.[mujoco]`. The active Isaac workflow requires no changes to its commands. The native tools use CPU MuJoCo 3.12.0.

## Prepare and migrate

```sh
python tools/scene_assemble.py prepare --spec <layout.json> --cache <local-cache> \
  --robot-package <robot-package> --work <work> --migrate-mujoco
python tools/migrate_mujoco_assets.py --work <work> --recipes <recipes.json>
```

Pass `--mujoco-recipes` to `prepare` to apply the same recipes during scene preparation. Standalone migration reads `prepared.json` and its indexed source package. It verifies source digests and continues after per-asset failures. The result is `<work>/mujoco/migration.json`. Each `ready_for_probes` asset has a compiled, stepped and hash-checked package containing `model.xml`, any local meshes and `manifest.json`. Test the completed package in a staging directory before using it in a task. Original sources, recipe entries, tool code and runtime versions are part of the cache key. Keep the original source archive for future rebuilds.

Recipes are keyed by AssetRecord ID. Every nonempty recipe binds `source_sha256` to the AssetRecord reference digest. Robot recipes can set `tcp_bodies`, per-joint `actuators` (`kp`, `kv`), `mimic_solver` (`solref`, `solimp`), `link_sliding_friction`, explicit `exclude_body_pairs`, and `visual_only_links`. Position drives remain bounded by URDF effort and position limits. A zero-volume visual mesh can trigger a collision-geometry-only fallback, logged in qualification. Scene-level clearance must still be checked.

USD assets are checked for direct decoder support. The portable route uses the existing convex collision wrapper, retains body and joint layout, and writes a self-contained MJCF model. Dynamic masses, centers and inertial frames are checked against compiled values. Recipes can supply source-bound `inertials` in SI units and per-prim `sliding_friction` candidates. `derive_inertia: true` allows uniform-density integration for a single closed collider with a known positive mass, provided the computed center agrees with any authored center. Conversion reports original contact material attributes and the effective MuJoCo sliding coefficient. An articulated USD asset is blocked when any of the 21 samples along a joint's full range exceeds 3 mm penetration, with the other joints at their defaults. The resulting package is retained for diagnosis. Static/dynamic friction equivalence, rebound and rendered material fidelity each require separate validation.

## Run a trusted local task probe

```sh
python tools/run_native_mujoco.py --work <work> --layout <layout.json> \
  --task-ref <task-ref.json> --config <native-config.json> \
  --trusted-expert <expert.py> --output <fresh-directory> --attempt <id>
```

The task-reference file contains `{"task_ref": <ArtifactRef>}`. Its task and request predecessors must be in the work store. Supply `control_profile` (`tcp-control-profile/1`), `robot_profile`, `initial_joint_positions`, `settle_steps`, `max_bytes` and `expert_wall_s` in the config. Optional `solver` settings are `impratio` and a `contact` object with `solref`, `solimp` and `condim`. The expert is a trusted local function `run(actions)`. Generated experts require the production broker and isolation path.

The runner checks initial drift and penetration, reuses the position-only B control service, and writes a measured Episode and state HDF5. A returned expert can still have failed task objectives. Use a separate frozen judge for task acceptance. The probe does not provide image replay, camera projection or production backend admission.
