# Verified resource backup, restore and interruption recovery

Use explicit manifests and root mappings described in
[04-resource-manifests.md](04-resource-manifests.md). Store private experiment
resources on an authorized persistent volume outside Git. A Git repository is
not an experiment backup; keep source pins, original failures, opaque protected
Judge artifacts, AssetStore payloads, Episode, media, HDF5 and receipts.

## Pack and restore

```bash
python tools/reproduction_resources.py pack --manifest resources.json --roots roots.json --output native-smoke.tar --include-protected
python tools/reproduction_resources.py restore --archive native-smoke.tar --destination /persistent/restored-smoke
python tools/reproduction_resources.py restore --archive native-smoke.tar --destination /persistent/restored-smoke --resume
```

`--include-protected` is an explicit host authorization for private backup of
protected resources, not permission to expose Judge to an Expert. Default pack
visibility is private. `--visibility public` additionally requires every resource
to have `access:public`, a known license and `redistribution_allowed:true`.
UNKNOWN assets and protected Judge cannot be publicly packed. No upload/network
operation is performed.

An uncompressed tar begins with canonical `manifest.json`; all remaining members
are regular files at `payload/<logical-root>/<relative-path>`. The restore output
contains the same layout plus `restore-receipt.json` and `operations.jsonl`.
The receipt records manifest/archive SHA, file count and bytes. Archive member
permissions are ignored; restore uses owner-only files/directories where the
filesystem supports POSIX modes. Executable sources can be invoked by Python;
the pack does not restore executable bits or trust arbitrary tar modes.

Example restored roots:

```json
{"run":"/persistent/restored-smoke/payload/run","robot":"/persistent/restored-smoke/payload/robot"}
```

Verify again and create deployment bindings before executing any smoke:

```bash
python tools/reproduction_resources.py verify --manifest /persistent/restored-smoke/manifest.json --roots restored-roots.json --output restored-verification.json
python tools/reproduction_resources.py bindings --manifest /persistent/restored-smoke/manifest.json --roots restored-roots.json --output bindings.json
```

## Safety and recovery

- Relative paths reject absolute/drive/ADS/traversal/nonportable names. Source and
  destination symlinks/junctions are refused. Tar links, devices, sparse files,
  duplicates, unlisted members, incorrect size/hash and missing payload fail before
  extraction. The implementation never calls `extract`/`extractall`.
- Archive limits default to 1 TiB/1 million files with a 16 MiB manifest. API callers
  may lower `inspect_archive(max_bytes=..., max_files=...)` limits.
- Pack validates the complete closure before writing and verifies the assembled
  archive before atomic no-replace publication. A lock serializes cooperating
  writers. Existing identical archives are reverified/reused; different archives
  are refused. Failed `.partial` files plus identity/log remain evidence and are
  regenerated only for the same manifest. Unowned partial files are not overwritten.
- Restore preflights every archive member/hash, copies into a sibling
  `.<destination>.restore-<manifest-prefix>` staging directory, verifies the actual
  recursive closure, and atomically publishes with no replace. Linux uses
  `renameat2(RENAME_NOREPLACE)`; Windows rename fails if the target exists. Other
  platforms fail closed rather than claiming atomic no-replace support.
- Failed/interrupted staging is not a completed destination. Resume requires
  explicit `--resume`, the identical manifest and unchanged already-copied files.
  Truncated `.copying` files are regenerated. Unexpected staging files/links and
  altered copied resources are rejected. Existing arbitrary directories are never
  overwritten, including an empty destination created concurrently.
- Reusing a completed restore requires `--resume`, a matching PASS receipt and
  fresh hash/recursive verification. The receipt alone is not sufficient proof.
- Per-file/start/PASS/INCOMPLETE JSONL logs retain failure evidence. A process killed
  before the handler executes may leave STARTED without INCOMPLETE; no destination
  publication or receipt-based verification is inferred from that line.
- CLI returns 0 only for a complete operation; FAIL/BLOCKED return 2 with JSON
  diagnosis. Repeatable outputs use atomic creation or exact identical reuse.

Low-cost explicit fault injection:

```bash
python tools/reproduction_resources.py pack --manifest resources.json --roots roots.json --output injected.tar --include-protected --fail-after 2
# Expected exit 2; original inputs unchanged; no injected.tar publication.
python tools/reproduction_resources.py pack --manifest resources.json --roots roots.json --output injected.tar --include-protected
python tools/reproduction_resources.py restore --archive injected.tar --destination /persistent/injected-restore --fail-after 2
# Expected exit 2; destination absent, staging/log preserved.
python tools/reproduction_resources.py restore --archive injected.tar --destination /persistent/injected-restore --resume
```

`--fail-after` is test-only explicit injection, not a fallback. Tests are in
`tests/test_reproduction_resources.py`; Windows and WSL software regressions
exercise recursive ArtifactRefs, exact bytes, corruption, traversal, protected
scope, interrupted recovery and no-overwrite publication. On Windows without
symlink privileges that specific branch uses a declared test double; WSL uses
actual links. Neither tests nor successful tar restore certify a real Native
Production Smoke, HDF5 semantics, camera visibility, Isaac or cross-server
reproduction. The main Phase 2 report must bind the actual selected-resource
manifest, restore logs and independently run restored-resource production evidence.
All delivered datasets remain simulation-synthetic, not real-ready data.

## Actual Phase 2 drill

The final selected Native closure contains **340 files / 73,090,835 bytes**. Its canonical manifest
SHA-256 is `bb10870458c382cc23c71b87dc9aa1144af9b9feca7c3b39ef86af130c7be64b`.
Private archive `native-resources-v4.backup.tar` has SHA-256
`59637714244817c19f615435ce564fb0f831210376c1d03661d0ff497a40b80c`.
It was actually restored to the new `restored-native-02` E-drive directory and fully hash-checked.
A preceding 339-file archive was also tested with `restore --fail-after 5`: exit2, no completed
final destination; same-input `--resume` then passed. Both original attempts and logs remain.
The corrected 340-file selection includes the successful Expert snapshot omitted by the earlier
selection; the resulting native-smoke-01 failure is preserved, not overwritten.

Native03 executed the full production smoke under an outer host namespace that masked the original
local-debug, IsaacLab asset directory, native-integration and original Native smoke directory.
It passed using restored resources; the inner repository strong-bwrap Expert isolation remained
unchanged. The outer read-only host mount is a migration experiment, not a replacement Expert sandbox.
Independent readback also ran with those historical roots masked. This establishes **local WSL
new-directory migration**, not cross-server reproduction or offsite redundancy.

Selected original asset/IR/Judge files retain their hashes. The original frozen Judge snapshot has
one historical WIP source-file difference versus its nominal Git commit; exact retained bytes are
backed up separately. A missing original SceneGraph in the long historical Episode chain remains
BLOCKED. The short Native TCP-smoke closure is complete; it does not repair that historical chain.

Before decommissioning a machine, securely copy the archive, its manifest, source snapshots, run
ledger and final evidence to independent persistent storage with verified hashes and suitable ACLs.
No such offsite transfer was performed in this Phase 2 validation. Asset licenses marked UNKNOWN
and private Judge material are not approved for public distribution; no private archive goes into Git.