# Deployment and selected-runtime preflight

Follow [the full deployment sequence](06-reproduction-entrypoints.md): stdlib-host
resource restore → separate exact Core/Native installs → root bindings → selected
runtime preflight → new Native capture → separate verify. Use Linux CPython 3.12 for
checked-in cp312 locks. System git, FFmpeg/ffprobe, EGL/driver and the chosen guest
runtime are explicit prerequisites; install only via the host's authorized route.
Windows `.exe` media tools on WSL do not satisfy Native requirements. Do not modify
global Python/drivers or provision Isaac merely to make Core/Native checks pass.

## Identity and recovery

`.datafarm-environment.json` binds installer, profile/pyproject, source root, base
interpreter, lock and wheelhouse. Changed identity requires a new target, not marker
editing or `--resume` to adopt an old environment. Identical completed targets are
inventoried, checked for exact distribution equality and `pip check`ed on repeat.
An incomplete owned target alone permits explicit same-input resume. Unsafe target,
control, marker, lock, wheel and ancestor types/links are rejected. This local
fail-closed deployment mechanism is not malicious same-UID isolation.

## Qualification levels

| Level | Actual checks | Not established |
|---|---|---|
| L0 | Interpreter, checkout, tools, explicit output parent | Imports, physics, resource portability |
| L1 | Selected profile imports and `pip check` | Production Episode |
| L2 | Restored closure; Core store/HDF5; Native step/EGL; default bwrap canary | Full Worker IPC, task success |
| L3 Native | Real selected-runtime Worker IPC and timeout; explicit PRoot rootfs/mapping/ptrace/exit canaries where selected | Paid model connectivity, full task, visibility |
| L4 | `--run-proof` checked through independent source-bound Native readback and selected runtime identity | Action Replay, all-host deployment or real-ready data |

Required FAIL/BLOCKED stops the corresponding run. Optional SKIP is not PASS.
`reproduction_environment.py probe` is L0–L2; `reproduction.py preflight` owns L0–L4.
Externally provisioned Isaac physics and image rendering require their own tests.

## PRoot is explicit compatibility, not strong isolation

Default Native execution remains strong bwrap. Only after deployment authorization,
select `--expert-runtime /absolute/acknowledged-proot.json` for **PROOT_COMPAT**;
no implicit fallback occurs. Keep original bwrap failures as non-required diagnostics
for that explicit selection. Use a real non-root guest (required via `run_as` if host
is root), separate rootfs, readable mapped helpers, qualified interpreter and actual
IPC/timeout proof. Runtime document, binary, interpreter, stdlib and launcher identities
must agree across preflight, Broker and Episode. See [the PRoot command sequence](06-reproduction-entrypoints.md#explicitly-authorized-proot-compatibility-linux-only)
and [launcher contract](../reference/proot-runtime.md).

PRoot has **weak isolation / security_boundary=false**; it provides no guaranteed
read-only, network, PID isolation or hidden-Judge secrecy. Do not expose credentials,
Judge/hidden seeds or arbitrary untrusted code to it. A PRoot PASS cannot be relabeled
strong-bwrap PASS. Explicit runtime selection does not waive resource, source, robot
limit, freeze or no-overwrite checks.

## Acceptance boundaries

New outputs need new report/run names. `run.json` status, a launcher exit or a previous
marker is not independent acceptance. Separate verify consumes actual bound source,
freeze, trace, camera arrays and decoded images. State playback ≠ Action Replay;
alignment ≠ visibility; GPU compute ≠ RGB. Historical results and preserved failures
are linked from [the phase summary](README.md), not asserted as current runtime checks.
