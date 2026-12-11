# Regression checks and interpreter-loader diagnosis

Run from the complete source checkout under its selected installed interpreter:

```bash
PYTHONPATH=src:tests "$NATIVE_ENV/bin/python" -m pytest -q tests
make PYTHON="$NATIVE_ENV/bin/python" lint audit
"$NATIVE_ENV/bin/python" tools/reproduction_backend_contract.py static --root "$REPO"
```

Use default external pytest temporary storage; a basetemp inside an unexcluded source
directory can invalidate evolution-store safety tests. Preserve each command's exit
code; the final successful command cannot mask an earlier failure. Skips are NOT
EXECUTED, not passes. These software tests do not prove physical/visual task quality.

## Targeted diagnosis

The [official CPython loader diagnosis](../ci-native-broker-compatibility.md) remains
maintained. The historical Actions CPython 3.11 interpreter exited 127 before IPC
because its exact libpython library was absent from the strong-bwrap guest; merely
adding a loader path did not mount that file. The narrow repair binds library
basenames/targets read-only and uses a sanitized loader path. It does not inherit
LD_PRELOAD, mount the whole prefix or remove `-I -S -B` or strong isolation.

Keep runtime prerequisites, Worker IPC, task execution and independent verification
separate. A local relocated-interpreter test is not a hosted CI rerun. PRoot follows
its own explicitly selected [preflight contract](04-deployment-and-preflight.md).

## Regression scope

- `test_reproduction_environment.py`: installer ownership, exact lock, drift,
  safe wheel cache, same-input resume and no automatic fallback.
- `test_reproduction_resources.py`: resource closure, corruption, links/types,
  private/protected scope, interrupted restore and no-replace publication.
- `test_reproduction_runner.py` and `test_reproduction_proot.py`: source/runtime
  identity, process exit/IPC, selected-runtime canaries and completed-run reuse.
- `test_reproduction_backend_contract.py`: state/action/HDF5 field readback.

The verifier must compare actual q/applied actions, metadata references, camera
transforms and every selected decoded RGB frame, not just shape or producer status.
Terminal-frame and tail-interval coverage must be evaluated against the exporter
format actually produced; do not inherit future PR #60 behavior into main claims.
Current source must receive its own validation. Historical counts, skip details,
failures and independent-review receipts remain in
[the immutable reports](README.md#retrieve-archived-reports-without-changing-the-source-checkout).
