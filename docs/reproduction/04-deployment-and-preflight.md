# Deployment and preflight: Linux cp312 sidecar

This document supplements [installation](03-installation.md) and
[runtime profiles](02-runtime-profiles.md). Follow the complete
[entrypoint sequence](06-reproduction-entrypoints.md), not a preflight-only shortcut.

## Deployment contract

Use a pinned complete checkout, native Linux CPython 3.12, a private verified resource
archive and **two new owned venv targets** for Core and Native. The supported sequence
is stdlib-host restore → exact Core/Native installs → resource bindings → preflight
→ Native smoke → separate verify. The cp312 lock files are exact distribution pins
for the recorded Linux interpreter/platform, not universal locks or wheel-hash locks.
The explicit wheelhouse must contain the verified pip-25.3 bootstrap, build tools and
all wheels required by those locks; the installer records its wheel hashes separately.

System dependencies (native git, FFmpeg/ffprobe, bubblewrap and working EGL/driver)
are deployment prerequisites. Install them only through the host's authorized system
package route. WSL Windows `.exe` media tools do not satisfy Native requirements.
Neither this sidecar nor Core success authorizes a driver/global-Python change,
PRoot fallback, Isaac provisioning or paid model/provider request.

## Post-repair installer markers are not reusable by assertion

`.datafarm-environment.json` binds the installer source hash, profile/pyproject,
source root, base interpreter, optional lock and wheelhouse identities. The repaired
installer refuses a mismatched marker before changing the old environment or its
attempt records. **An old pre-repair venv is not a post-repair `reused: true` install.**
Do not edit/delete its marker, relabel an old install receipt, or use `--resume` to
waive changed inputs. Choose a new target when installer/profile/source-path/lock or
wheelhouse input identity changes. A matching completed target is inventoried and
`pip check`ed on repeat; only an incomplete same-input target uses explicit `--resume`.

Control/lock/marker symlinks, junctions/reparse points, invalid types and unsafe
ancestors are refused. Linux locks use no-follow/exclusive opening and anchored
operations; Windows retains byte-range locking with reparse/type/identity checks.
This is fail-closed local deployment glue, not hostile same-UID isolation.

## Levels and what they establish

| Level | Actual checks | Not established |
|---|---|---|
| L0 | Python/checkout/Git SHA, required system tools; explicit writable output parent if supplied | imports, physics, resource portability |
| L1 | selected profile subprocess imports and `pip check` | production Episode |
| L2 | restored closure; Core ArtifactStore/HDF5; Native MuJoCo step/EGL RGB and bwrap namespaces | full Worker IPC or task success |
| L3 Native | real repository strong-bwrap Worker IPC canary; optional provider check is SKIP | paid model connectivity, full task/visibility acceptance |
| L4 | `--run-proof` verified through source-bound Native raw readback | cross-server deployment, Action Replay, real-ready data |

Required FAIL/BLOCKED checks stop the corresponding run; optional SKIP is not PASS.
Isaac Lab/RTX require externally provisioned profiles and their own hardware canaries.
Use the new Native interpreter for Native preflight, and a new output file per report.
A separately invoked `verify --run ... --output ...` produces a readback report; it does
not turn a historical marker or `run.json` producer status into an independent signature.

## Evidence and exact limits

`environment-evidence/installer-safety-recheck-real-installer.json` records actual
non-mock Core and Native installs in WSL ext4 `/tmp/installer-safety-recheck-yvj48cno/`:
new targets completed, repeat returned `reused: true`, `pip check` returned 0, a changed
installer hash was rejected, and old environment/control file hashes stayed unchanged
both after rejection and after installation into a different new target.

**That installer recheck did not pass `--lock`.** It proves the repaired install/repeat/
refusal behavior and actual recorded inventories, not execution of the exact-lock
sequence documented here. Its source was d5e6d08 HEAD archive plus the explicit two-file
installer/test overlay, not exact d5e6d08 and not the complete later main source.
The earlier cp312 lock/inventory receipts remain their original, pre-repair evidence.

`native-smoke-04/run.json` records main source
`775b86cfa785d1c7f3cf7b590624599be7de6f9e`, restored resource identity and the existing
`environments/native-offline-clean/bin/python`. `native-smoke-04-alignment.json` reports
PASS for source-bound array/trace/all-decoded-RGB readback with visibility NOT ACCEPTED.
**Native04 did not use the new post-repair installer-recheck venv**; do not conflate
those two executions into an already tested clean exact-lock end-to-end deployment.
Its producer status was `awaiting_independent_verify` at this documentation readback.

The separate overlay full suite finished naturally: 1 failed, 1745 passed, 8 skipped,
161 subtests passed (~414 s); it excludes main's added verifier/tests. The one failure
is an unmodified sandbox test expecting redundant `/usr` in `spec.ro` when it is already
covered by `system_ro`; this sidecar changes neither the test nor Harness/mounts.
Installer-only/scoped tests and lint pass, but this is not whole-source CI PASS.

All of these are this machine's existing Ubuntu 24.04 WSL/new-directory checks, not
a fresh OS image or second-server/offsite-copy test. Private Judge, UNKNOWN resource
licenses, offsite copy, public redistribution, camera visibility and complete Phase 2
acceptance remain separate boundaries. No phase completion is claimed here.

## Final main execution supersedes the earlier pending status, not its evidence

The earlier installer-only/Native04 results above remain unchanged. Final source
`b7e5d3d37467ee36a551a5c3282157df18548d21` now has actual two-new-target E-drive
Core/Native cp312 exact-lock installs, pip-check and identical-input repeat PASS.
Native05 uses the new Native interpreter, restored v4 340-file closure and clean
source. Core L2, Native L3/L4, the production chain and independent raw readback PASS;
Native05 L4 repeat preserves all 169 original file hashes.

Evidence: `environment-evidence/{core,native}-final-clean-install.json`,
`final-acceptance/core-final-preflight.json`, `final-acceptance/native05-l4.json`,
`final-acceptance/native05-repeat-integrity.json`, `evidence/review-final-native05.json`.
The exact b7 full suite naturally finished 1828 passed / 8 skipped / 161 subtests,
0 failures/errors; lint/audit exit0. It is not the earlier overlay suite or hosted3.11 CI.
See [acceptance](10-acceptance-report.md) for readiness and explicit CRLF/LF source
reconciliation. No cross-server, fresh OS, offsite backup or Isaac READY claim is made.
