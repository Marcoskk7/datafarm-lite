# Robot assets (Isaac Lab 3.0)

AIRBOT single, AIRBOT dual and dual xArm6 models validated together on Isaac Lab 3.0. The
binary package is a separate release artifact, not part of the source checkout: its meshes
carry their own provenance and licence terms, and the repository's MIT licence does not
cover them. This directory pins the release archive and every extracted file.

## Fetch and verify

```bash
python tools/fetch_robot_assets.py --output external/robot_assets_isaaclab3_validated_20261203
```

The script reads the release URL and archive digest from `package.json`, downloads the
archive, verifies its sha256 and size, extracts it, verifies every file against
`files.sha256`, and only then moves the directory into place. If the output directory
already exists and verifies, the script returns without touching it; if it exists and does
not verify, the script fails instead of overwriting.

Offline, point it at a local archive:

```bash
python tools/fetch_robot_assets.py \
  --archive /path/to/robot_assets_isaaclab3_validated_20261203.tar.gz \
  --output external/robot_assets_isaaclab3_validated_20261203
```

Use the fetched directory as the runtime root:

```bash
python tools/scene_assemble.py prepare ... \
  --robot-package external/robot_assets_isaaclab3_validated_20261203
python tools/check_isaac_robot_binding.py \
  --runtime-root external/robot_assets_isaaclab3_validated_20261203 \
  --asset airbot_single --profile configs/robot-skills/airbot-single.json ...
```

## Contents

| Asset | URDF | USD | Backends |
| --- | --- | --- | --- |
| `airbot_single` | `assets/airbot_g2_left/airbot_g2_left.urdf` | `validated_usd/airbot_single/robot.usda` | newton_mjwarp, ovphysx |
| `airbot_dual` | `assets/airbot_dual_description/urdf/airbot_dual_isaaclab3.urdf` | `validated_usd/airbot_dual/robot.usda` | newton_mjwarp, ovphysx |
| `dualxarm` | `assets/dualxarm_description/urdf/dualxarm_relative_paths.urdf` | `validated_usd/dualxarm/robot.usda` | newton_mjwarp |

`delivery_manifest.json` is the authoritative per-asset delivery record (USD layer hashes,
supported backends, limitations). `assets_manifest.json` records the source models and the
virtual-link adaptations. The package root also contains `robot_profiles.py`, which the
binding and scene tools import from `--runtime-root`.

Release 20261203 differs from 20261113 only in `robot_profiles.py` (and the matching
`profile_sha256` and `MIGRATION_CHANGES.md` row): on Newton/MJWarp the AIRBOT assets enable
multi-contact convex collision (`enable_multiccd`), an elliptic friction cone and
`impratio=10`, so an object held by the G2 survives lifts and lateral carries. Meshes, USD
layers, URDFs, drives and the xArm profile are unchanged.

## Provenance and licence

- AIRBOT Play and G2 meshes were imported through NVIDIA IsaacLab-Arena's
  `nvidia_asset_import` flow; `airbot_single` uses the `airbot_g2_left` import.
  `assets_manifest.json` records the source file sha256 values.
- `dualxarm` was exported from `dualxarm.SLDASM` on 2026-10-21 (table, 260 mm stand, two
  xArm6 XI1300). Kinematics, joint limits, torques and velocities come from UFACTORY
  `xarm_ros2` `xarm_description` (model 1300). The package includes the exporter README,
  scripts and validation data.
- No licence file accompanies the upstream asset pack, so the delivery record keeps
  `license: unknown`. The repository's MIT licence does **not** apply to these meshes. If
  you hold rights to any included model and want it removed, open an issue and the release
  will be withdrawn.
- `delivery_manifest.json` lists the validation limits: OVPhysX is rejected for xArm; no
  grasp, task-success, camera-rendering or large multi-environment acceptance is claimed.

## Rebuilding the release

The archive is deterministic: sorted files, fixed ownership and mtime, gzip mtime 0.

```bash
python tools/fetch_robot_assets.py \
  --create external/robot_assets_isaaclab3_validated_20261203.tar.gz \
  --source /path/to/robot_assets_isaaclab3_validated_20261203 \
  --write-manifest robot-assets/files.sha256
```

Upload the archive as a release asset, then update `url`, `sha256` and `bytes` in
`package.json`. Commit `delivery_manifest.json`, `assets_manifest.json`, `files.sha256`
and `package.json` together.
