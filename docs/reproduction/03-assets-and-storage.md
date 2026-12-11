# Assets and storage: private deployment sidecar

Use [resource manifests](04-resource-manifests.md), [backup/restore](05-backup-restore.md)
and the [deployment sequence](06-reproduction-entrypoints.md).

A pinned complete checkout, a verified private resource archive and platform-compatible
wheels are distinct inputs. A copied venv, editable install, old absolute path or source
hash does not carry the asset/ArtifactStore closure. Store archives, root maps, bindings,
protected Judge, raw Episode/media/HDF5 and receipts outside Git; exclude credentials
and signed URLs. Record license and redistribution status per asset; UNKNOWN is not
permission to publish, and MIT source licensing does not license those payloads.

`tools/reproduction_resources.py` is a stdlib-host wrapper, so restore can precede
Core/Native installation. It verifies manifest members, sizes/hashes and recursive
ArtifactRefs, stages bytes and publishes without replacing a destination. It preserves
frozen bytes, not historical absolute paths. Only a same-input interrupted restore
uses `--resume`; unrelated directories are never adopted.

## Explicit root and locator bindings

`RESTORED/manifest.json` contains logical roots; `RESTORED/payload/<root>` contains
restored files. Generate a JSON map of those names to verified absolute directories
as shown in the deployment sequence. `--roots` takes a **file**, not a directory.

```bash
python3 -I tools/reproduction_resources.py bindings   --manifest "$RESTORED/manifest.json" --roots "$ROOTS_JSON"   --output "$DEPLOYMENT_BINDINGS"
```

The report includes manifest SHA256, resource/hash/path records, store roots and
locator mappings, with `frozen_bytes_rewritten: false`. Do not export this structured
report as `DATAFARM_BINDINGS`, which expects a different path-string object. The
Native runner takes `--restored`, not `--roots` or `--bindings`, and creates its own
non-frozen deployment locator index. Emitting a binding report alone does not prove
that a runner consumed it or that all historical loaders are portable.

## Evidence and preservation

The [phase summary](README.md) retains the verified 340-file Native closure identity.
It does not repair missing run-1206 inputs or the missing SceneGraph of another long
historical Episode. Before decommissioning a host, copy the verified private archive,
source snapshots, ledger and failure receipts to authorized independent persistent
storage, then rehash. Same-host restoration is not offsite redundancy. The
[fixed-commit reports](README.md#retrieve-archived-reports-without-changing-the-source-checkout)
retain the installation/migration attempts without duplicating them in the live guides.
