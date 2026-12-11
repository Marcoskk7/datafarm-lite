# Runtime profiles (Phase 2)

The four profiles are **logical capabilities**, not a replacement Harness or Robot API.
Use `tools/reproduction_environment.py` or the opt-in reproduction extension to `datafarm doctor`.
The legacy `datafarm doctor --profile core` remains unchanged; `--level` explicitly enables the new checks.

| Profile | Installation / runtime | Required capability | Agent CLI |
|---|---|---|---|
| core | new venv, editable `.[dev,workflow]` | kernel/IR/config/Judge CPU code, HDF5 | optional |
| native-mujoco | separate new venv, editable `.[dev,workflow,mujoco]`; MuJoCo 3.12.0 | native scene/execution, EGL, strong bwrap, native FFmpeg/ffprobe | optional |
| isaac-lab | explicitly provisioned external Isaac environment | Isaac Lab, torch, Warp, Newton; supported NVIDIA GPU | optional |
| isaac-rtx | explicitly provisioned external Isaac/Kit environment | Isaac Sim and Replicator, supported RTX hardware | optional |

Definitions: `configs/reproduction/profiles/*.json`. Isaac profiles can share an **explicitly qualified**
external environment, but no sharing or compatibility is assumed. The installer refuses automatic Isaac
provisioning: use the vendor installation matching the intended release, then inventory/probe that actual
interpreter. Importing Isaac alone never establishes physics or RTX readiness.

## Levels and API

```bash
python tools/reproduction_environment.py probe --profile core --level 2 --output /data/evidence/core-probe.json
datafarm doctor --profile native-mujoco --level 2
python tools/reproduction_environment.py inventory --profile native-mujoco --output /data/evidence/native-inventory.json
```

* L0: Python, checkout presence, platform, required executable presence. Linux FFmpeg is required;
  a Windows `.exe` (or C-drive executable) on WSL fails the media-tool check. No backend import or model call.
* L1: actual subprocess imports under **this interpreter** plus `pip check`.
* L2 Core: disposable ArtifactStore readback and HDF5 round trip.
* L2 Native: Core check, MuJoCo step plus nonempty EGL RGB render, bwrap PID/IPC/network namespace probe.
  The bounded scene is a runtime canary, **not** a Production episode/Scene Check or full broker sandbox test.
* L2 Isaac: explicitly BLOCKED pending independent hardware-specific L3 runtime canaries.

`probe_environment(root: Path, profile: str, level: int=1)` returns `datafarm.environment-probe/1`:
`profile`, `level`, `status`, `passed`, `checks[]` (`name`, `level`, `status`, `required`, `detail`, `remedy`),
`fingerprint`, and `scope`. Status is FAIL if required checks fail, otherwise BLOCKED if any required
check is blocked, otherwise PASS. Optional missing Agent CLI / PRoot checks are SKIP, not mandatory failures.
L0–L2 do not own resources, Judge generation, Broker, or L3–L4 pipeline acceptance.

`inventory()` returns `datafarm.environment-inventory/1`: actual Python version/path/prefix, platform,
CPU count, RAM, disk, complete installed distributions, selected package versions, tool paths/versions,
GPU/driver/VRAM query when available. Missing package/tool versions remain null. Required environment
variables are listed by **name, presence and purpose only**; no values, keys, login state or model calls
are collected. CUDA Toolkit (`nvcc`), driver and Python torch are distinct observations. External services
are UNKNOWN unless independently checked. No `pip freeze` output containing private direct URLs is used.

## Evidence scope

Exact requirements in `configs/reproduction/locks/` apply only to the recorded CPython/Linux platform.
They are not global all-platform locks or proofs of physical/visual task quality. Source hashes and
wheel hashes are separately retained in installation evidence. The generated datasets remain
**simulation-synthetic, not real-ready**.

See [installation](03-installation.md) for repeat-safe installation and [the phase
summary](README.md) for historical evidence and known limits. Explicit PROOT_COMPAT
selection uses `reproduction.py preflight --expert-runtime` as documented in
[deployment/preflight](04-deployment-and-preflight.md); it is never automatic fallback
or a strong-isolation claim. L2 default bwrap failure is not the selected PRoot
qualification verdict; keep both evidence scopes separate.
