# Phase 2 — Reproduction Infrastructure

Status: **Phase 2 core acceptance complete in the tested local Linux/WSL scope**. Source baseline is PR #57 merge
`67a2753cb7760c5e216d1bbb5e5a10342c012557`. Dedicated branch: `feat/reproduction-infrastructure`.
Isaac physics and Historical Reproduction are NOT READY; RTX is CONDITIONAL/BLOCKED here. Do not enter Phase 3 automatically. Outputs are **simulation synthetic, not real-ready**.

This layer supplies explicit environment profiles, exact platform-specific dependency pins,
byte-preserving resource closure/backup/restore and deployment orchestration around the existing
Scene Check, Broker, strong bwrap Expert, Frozen Judge, state playback and HDF5 export.
It does not replace the Agent Harness, CaP, Judge or Robot API.

## Documentation

1. [Baseline and source separation](01-baseline-and-version.md)
2. [Runtime profiles](02-runtime-profiles.md)
3. [Actual installation and transport failures](03-installation.md)
4. [Resource manifests and locator identities](04-resource-manifests.md)
5. [Byte-preserving backup/restore](05-backup-restore.md)
6. [Executable deployment path](06-reproduction-entrypoints.md)
7. [Historical and Isaac limits](07-historical-and-isaac.md)
8. [Dual-backend contract comparison](08-backend-compatibility.md)
9. [Recovery and repeat protection](09-recovery-and-idempotency.md)
10. [Acceptance matrix and independent readiness](10-acceptance-report.md)
11. [CI regression and diagnosis](05-ci-regression.md)
12. [Actual assets and storage scope](03-assets-and-storage.md)
13. [Deployment and preflight levels](04-deployment-and-preflight.md)
14. [Phase1 historical audit and integration status](../project-audit/README.md)

Machine-local evidence is deliberately outside Git. Private Judge bundles and unknown-license robot
assets are never published with the source checkout. Copying source alone does not back up experiments.
The successful local validation scope is a new WSL virtual environment and restored E-drive directory,
not a clean OS installation or a second physical server.

## Host B follow-up (separate scope)

[Independent Host B recovery and real Gateway/Agent dataflow](host-b-20261209/README.md):
Core/install/340-file closure/scene/tiny EGL pass; strong bwrap and new Native05 production remain BLOCKED.
Live API module roundtrip passes with an explicit tool envelope. Historical local PASS is not Host B PASS.

## Authorized Host B PRoot follow-up (2026-12-10)

The original [Host B strong-isolation BLOCKED report](host-b-20261209/README.md)
is retained unchanged. A later explicit user decision authorizes a separate
**PROOT_COMPAT** qualification; it is never an automatic fallback or a strong
security boundary. The [new cross-server report](host-b-proot-20261210/README.md)
records new Native capture, independent raw readback and a subsequent real API
Agent experiment. Do not read the older BLOCKED snapshot as the current PRoot
result, or promote PRoot to bwrap/RTX/CaP/full plate-task acceptance.
