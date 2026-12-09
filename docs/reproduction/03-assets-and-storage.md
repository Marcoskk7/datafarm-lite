# Assets and storage: private deployment sidecar

This sidecar supplements [resource manifests](04-resource-manifests.md) and
[backup/restore](05-backup-restore.md); it does not rename either document.
The end-to-end command order is in [reproduction entrypoints](06-reproduction-entrypoints.md).

## What is actually portable

A complete pinned source checkout, an explicitly selected resource archive, and
Linux/CPython-3.12-compatible dependency wheels are distinct inputs. Do not copy a
venv or assume that an editable install, historical absolute path, or source hash
alone carries the resource closure. Keep archives, manifests, root maps, deployment
bindings, run outputs and protected Judge material outside Git, in an authorized
private directory. Do not include credentials or signed acquisition URLs.

`tools/reproduction_resources.py` is a stdlib-host wrapper. Restore can therefore
precede Core/Native dependency installation using `/usr/bin/python3 -I`; it does not
require the target venv. Restore checks the archive manifest, member types, exact
sizes/hashes and recursive ArtifactRefs, stages the selected bytes, and publishes
a verified destination. It preserves frozen bytes rather than rewriting their
paths. A same-identity interrupted restore uses the same archive/destination plus
`--resume`; an unrelated destination is never adopted.

## Root map and bindings are deployment outputs

After restore, `RESTORED/manifest.json` supplies the logical root names and
`RESTORED/payload/<root>` supplies their new physical directories. Generate an
explicit absolute-directory JSON root map from that manifest; do not substitute
old Windows/server paths. `--roots` takes this JSON **file**, not a directory.

The real resource CLI is:

```bash
/usr/bin/python3 -I tools/reproduction_resources.py bindings \
  --manifest "$RESTORED/manifest.json" --roots "$ROOTS_JSON" \
  --output "$DEPLOYMENT_BINDINGS"
```

All variables are defined in the entrypoint sequence. `bindings` verifies the
complete closure before emitting `manifest_sha256`, resource ID/hash/physical-path
records, ArtifactStore roots, locator mappings and `frozen_bytes_rewritten: false`.
The private binding output must be outside Git and use a new filename.

**Do not export this structured resource report as `DATAFARM_BINDINGS`.** That
configuration interface expects a different object of path strings. The current
`tools/reproduction.py native` CLI has no `--bindings` or `--roots` option: it takes
`--restored`, derives roots from the restored manifest, and creates its own
non-frozen prepared index and `deployment-locators.json`. Emitting resource bindings
is not proof that a runner consumed them or that every historical loader is portable.

## Observed local evidence, not offsite acceptance

Evidence is under
`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction/`
(`/mnt/e/...` in this machine's Ubuntu 24.04 WSL):

* `restore-v4.log`: 340 files / 73,090,835 bytes restored with PASS;
  manifest SHA-256 `bb10870458c382cc23c71b87dc9aa1144af9b9feca7c3b39ef86af130c7be64b`,
  archive SHA-256 `59637714244817c19f615435ce564fb0f831210376c1d03661d0ff497a40b80c`.
* `restored-roots.wsl.json`, `deployment-bindings.json` and its log record the
  explicit local roots and generated deployment mapping. These are private local
  evidence, not files to publish in this checkout.
* `restored-native-02` and `native-smoke-04` are new directories on the same WSL host.
  Hiding selected old roots during a local run/readback is not a cross-server run.

The Frozen Judge and its retained independent author/reviewer receipts remain
**private/protected**. Resource licenses/redistribution permission remain **UNKNOWN**
unless the individual manifest says otherwise; the source repository's MIT license
does not license robot/assets/Judge payloads. Public release, offsite copy and restore
on a second server are **not tested**. No new online asset acquisition is claimed.


## F04-P2-1 bootstrap repair: completed exact-lock recheck boundary

`environment-evidence/installer-safety-recheck-bootstrap-summary.json` and
`installer-safety-recheck-bootstrap-real-exact-install.json` record the newer,
**non-mock explicit cp312-lock** installation recheck. Both Core and Native installed
into new local WSL ext4 targets under `/tmp/installer-bootstrap-recheck-2l13504f/`,
completed, repeated with `reused: true`, and passed `pip check`. Cache bytes matched
the actual pinned pip wheel SHA-256
`9655943313a94722b7774661c21049070f6bbb0a1516bf02f7c8d5d9201514cd`.
Changed-installer-hash rejection preserved the old environment/control file hashes.
These receipts supersede neither old markers nor earlier failure records.

The actual pinned-wheel negative replay used no hash monkeypatch: a dangling cache
destination symlink was rejected and the outside target was not created. Unit tests
also cover existing symlink/hardlink/FIFO and ancestor rejection, read/publication
swaps, exclusive partial creation, corrupt cache refusal and safe cache reuse.
`installer-safety-recheck-bootstrap-pinned-wheel-tests.log`: **69 passed, 3 skipped**;
scoped regression: **165 passed, 3 skipped**; both lint checks passed. The three Linux
skips are Windows junction tests. Windows fixture regression separately records
38 passed / 34 skipped; privilege-dependent symlinks and POSIX-only cases are not
claimed as Windows passes. Online-transport coverage uses a stream double, not an
actual network download.

The source identity was the `d6e96d93e8d1ed788e0f678daa5f100b52d19853` HEAD archive
plus **only the installer and installer-test overlays**, not exact HEAD or main's
concurrent verifier/HDF5 edits. No full suite or Native capture ran in this recheck.
Native04 still proves its separate recorded installation/runtime/readback scope,
not the repaired same-entry deployment chain. Those early receipts are retained.
The subsequent final b7e5d3d main execution completed two new E-drive exact-lock installs
(`core-final-clean`, `native-final-clean`) and Native05 using restored v4 resources.
`evidence/review-final-native05.json` independently passes that source-bound chain;
`evidence/review-final-b7e5d3d.json` closes the installation safety findings.
See the [final acceptance report](10-acceptance-report.md), not the early overlay receipts,
for the final combined scope. Offsite copy, second-server reproduction and public
redistribution remain untested; Judge remains private/protected and licenses UNKNOWN.
