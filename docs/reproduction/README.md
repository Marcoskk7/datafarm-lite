# Reproduction guide and Phase 2 summary

Start with [the deployment sequence](06-reproduction-entrypoints.md). These guides
maintain executable interfaces, not per-run diaries. All outputs are **simulation
synthetic, not real-ready data**. Task success, data alignment, visual eligibility
and backend qualification are separate results.

## Maintained guides

| Topic | Guide |
|---|---|
| Runtime profiles and probe semantics | [Runtime profiles](02-runtime-profiles.md) |
| Isolated install, exact locks and offline wheels | [Installation](03-installation.md) |
| Private assets, restored roots and locator bindings | [Assets and storage](03-assets-and-storage.md), [resource manifests](04-resource-manifests.md) |
| Byte-preserving pack, restore and interruption handling | [Backup/restore](05-backup-restore.md) |
| Preflight and selected-runtime qualification | [Deployment/preflight](04-deployment-and-preflight.md) |
| Full Native command sequence and explicit PRoot selection | [Reproduction entrypoints](06-reproduction-entrypoints.md) |
| CPU tests and interpreter-loader diagnosis | [Regression](05-ci-regression.md) |
| Historical inputs and Isaac/RTX boundaries | [Historical and Isaac](07-historical-and-isaac.md) |
| State/action/contact/camera/HDF5 interfaces | [Backend compatibility](08-backend-compatibility.md) |
| Source identity, resume and failure preservation | [Recovery](09-recovery-and-idempotency.md) |

## Historical acceptance: bounded evidence, not current certification

These conclusions retain their original execution pins; this documentation cleanup
runs no new simulation, model request, install or GPU test.

| Evidence | Established scope | Not established |
|---|---|---|
| Phase 2 Native05, source `b7e5d3d37467ee36a551a5c3282157df18548d21` | Two new exact-lock Core/Native environments; 340-file / 73,090,835-byte closure; Scene Check, strong-bwrap Broker, frozen Judge, offline state playback, HDF5 and separate readback | Full grasp task, CaP generation, Holdout, Action Replay, visual eligibility or real-ready data |
| Host B 2026-12-09 | Core/closure/scene checks and historical readback; new strong-bwrap production BLOCKED | Historical HDF5 is not a new capture; software EGL is not NVIDIA/RTX evidence |
| Host B PRoot follow-up, implementation `9e58bc85e649a50d6cdc280df20741f99c497c18` | Explicit PROOT_COMPAT frozen TCP smoke and separate readback; Live08 API-to-frozen-Native dataflow reviewed | Strong isolation remained BLOCKED; temporal coverage PARTIAL and visibility NOT_ACCEPTED; not a generated CaP plate policy |
| Historical Isaac05, source `d5e6d085761497c19ec9929731ff4ed771d82c4f` | Minimal real Episode/state-HDF5 field readback | Scene physics and short control FAIL; no full task/Judge/RGB/RTX acceptance. run-1206 exact reproduction BLOCKED on missing original inputs |

The Native resource manifest SHA256 is
`bb10870458c382cc23c71b87dc9aa1144af9b9feca7c3b39ef86af130c7be64b`.
That closure does not contain every historical experiment. Unknown robot/asset
licenses and private Judge payloads are not licensed by this repository's MIT license.

## Retrieve archived reports without changing the source checkout

The removed audit, Host B reports, acceptance matrix and public evidence index are
preserved in fixed main commit
[`a2c7b1ccd9ca310315cdd077415a38c11e1b0853`](https://github.com/Marcoskk7/datafarm-lite/commit/a2c7b1ccd9ca310315cdd077415a38c11e1b0853):

- [Phase 1 project audit and original task book](https://github.com/Marcoskk7/datafarm-lite/tree/a2c7b1ccd9ca310315cdd077415a38c11e1b0853/docs/project-audit)
- [Phase 2 full acceptance report](https://github.com/Marcoskk7/datafarm-lite/blob/a2c7b1ccd9ca310315cdd077415a38c11e1b0853/docs/reproduction/10-acceptance-report.md)
- [Phase 2 public evidence index](https://github.com/Marcoskk7/datafarm-lite/blob/a2c7b1ccd9ca310315cdd077415a38c11e1b0853/docs/reproduction/evidence-index.json)
- [Original Host B strong-isolation report](https://github.com/Marcoskk7/datafarm-lite/tree/a2c7b1ccd9ca310315cdd077415a38c11e1b0853/docs/reproduction/host-b-20261209)
- [Host B PRoot follow-up](https://github.com/Marcoskk7/datafarm-lite/tree/a2c7b1ccd9ca310315cdd077415a38c11e1b0853/docs/reproduction/host-b-proot-20261210)

From the repository root on Linux/WSL, select a **new directory outside any checkout**:

```bash
set -euo pipefail
ARCHIVE_COMMIT=a2c7b1ccd9ca310315cdd077415a38c11e1b0853
ARCHIVE_DIR=/persistent/private/main-docs-archive-new
# If the commit is not local, fetch the repository's main history first.
git cat-file -e "$ARCHIVE_COMMIT^{commit}"
mkdir "$ARCHIVE_DIR"
git show "$ARCHIVE_COMMIT:docs/reproduction/10-acceptance-report.md"   > "$ARCHIVE_DIR/phase2-acceptance.md"
# Restore only the documentation into the external directory, not the index/checkout.
git --work-tree="$ARCHIVE_DIR" restore --source="$ARCHIVE_COMMIT" --worktree --   docs/project-audit docs/reproduction
# Alternative transport: original Git blobs in a tar, no history rewriting.
git -c core.autocrlf=false archive --format=tar --output="$ARCHIVE_DIR/main-docs.tar"   "$ARCHIVE_COMMIT" docs/project-audit docs/reproduction
```

`core.autocrlf=false` keeps the archived text bytes identical to the Git blobs;
normal worktree restore may apply the checkout's line-ending policy.

These Git archives preserve only files that were actually committed (including
sanitized derivatives); they do **not** recover private raw Episode/store/media,
protected Judge, credentials or asset binaries never committed. Those remain the
operator's responsibility in the experiment archive, with manifests and hashes.
Recover them before claiming independent reproduction. CI artifacts may supplement
those archives but expiring CI downloads are not the sole recovery mechanism.

No historical result is upgraded or deleted from Git history by this cleanup.
