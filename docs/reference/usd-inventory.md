# Local USD asset inventory API

`datafarm.adapters.sim.usd_inventory` discovers source-bound local USD asset
references, including nested USD layers and texture/asset attributes. This is a
reusable API, **not an automatic prepare-stage pinning integration**. Current
scene prepare/spawn callers must explicitly invoke it, persist its report, and
verify the resulting pins before consuming assets. Adding this module alone does
not make a scene or dataset source-closed or accepted.

## Usage

Requires the optional `usd-core` package for discovery (`pxr` is imported lazily).
Ordinary-file hashing uses only the Python standard library.

```python
import json
from pathlib import Path
from datafarm.adapters.sim.usd_inventory import (
    discover_usd_inventory,
    hash_regular_file,
    InventoryError,
)

inventory = discover_usd_inventory(
    [Path("/absolute/assets/scene.usda")],
    module_bindings={
        "OmniPBR.mdl": Path("/absolute/native-mdl-library/OmniPBR.mdl"),
    },
    max_file_bytes=128 * 1024 * 1024,
    max_total_bytes=512 * 1024 * 1024,
    max_files=10_000,
)
Path("usd-inventory.json").write_text(json.dumps(inventory, indent=2))

# Explicit caller-side fresh-byte check at a later consumption boundary.
for path, row in inventory["files"].items():
    if hash_regular_file(path) != row["sha256_after"]:
        raise InventoryError(f"Asset changed before consumption: {path}")
```

Publication durability, report digest registration, invocation at the correct
consumer boundary, runtime-generated localization receipts, and independent
review remain caller responsibilities. A later byte check is not a lock against
concurrent mutation or a claim of adversarial race-proof provenance.

## Evidence and bounds

- `files` contains source paths, sizes, SHA256 before/after, file identity
  observations, and layer/asset classification; `edges` retains authored asset
  references, resolved targets and any explicit native-module binding.
- Each USD is parsed from a private copy of the **retained verified input bytes**;
  the discovery API never composes a `Usd.Stage` or writes original source files.
  Both text USDA and binary USDC are supported. Cycles are visited once.
- Discovery recursively examines asset paths in USD layers, including textures,
  then freshly rehashes all discovered source files at completion. It is not a
  runtime mapping inventory, rendering validation, or simulator acceptance gate.
- Files/bytes have finite budgets. Missing/unresolved references, remote URLs,
  UDIM patterns and packaged USD references fail closed rather than silently
  becoming complete inventory entries.

## Native modules are not fully closed

Explicit bindings are permitted only for unresolved `.mdl` module names. The
bound file itself is pinned. **MDL imports, resources and native loader internal
search paths are not recursively inventoried**; the report therefore always sets
`native_module_dependencies_closed` to `False`. Callers must not interpret a
successful inventory as full native-module closure.

## POSIX safe-file contract

`read_regular_bytes` and `hash_regular_file` reject direct symlinks, devices and
FIFOs before opening. They require POSIX `O_NOFOLLOW` and `O_NONBLOCK`, immediately
verify `fstat` against preopen `lstat`, read only the declared size plus one EOF
probe, and check identities/positions. Unsupported platforms fail closed;
Windows-native use is not currently supported. `O_NONBLOCK` prevents FIFO-open
blocking but is not a wall-clock deadline for regular filesystem I/O.

Trusted aliases may be resolved by a caller before passing a canonical file;
that trust decision and preservation/revalidation of alias provenance belong to
the caller. The API itself does not silently trust symlinks.

## CPU tests

From repository root, with USD available:

```bash
PYTHONPATH=src python -m pytest -q tests/test_usd_inventory.py
# Or the standard-library test runner:
PYTHONPATH=src python tests/test_usd_inventory.py
```

Fixtures cover nested textures, missing references, explicit MDL bindings, binary
USD/cycles, mutation, regular-file budgets, devices/FIFOs, direct symlinks and
regular-file-to-FIFO substitution. These are software tests, not physical or
visual quality evidence.
