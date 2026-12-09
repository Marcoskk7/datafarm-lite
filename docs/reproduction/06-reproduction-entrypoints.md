# Standard deployment sequence

Use a supported **Linux/WSL** host, a complete pinned checkout and native CPython 3.12
for the checked-in Linux cp312 exact distribution locks. Native additionally needs
native git/bubblewrap/FFmpeg/ffprobe/EGL, sufficient RAM/storage and a private authorized
resource backup. Do not install Isaac into Native. Do not silently replace strong isolation with PRoot;
an explicitly authorized compatibility profile is documented separately below.
See [assets/storage](03-assets-and-storage.md) and
[deployment/preflight](04-deployment-and-preflight.md) for the evidence boundaries.

## New-directory Linux cp312 sequence

These absolute paths are **operator-supplied deployment inputs**, not literal paths
from a tested second server. Choose a new private `DEPLOY` outside Git; `REPO` must be
a complete pinned checkout and `RESOURCE_ARCHIVE`/`WHEELHOUSE` must already be authorized
and available. This documents real CLI syntax. The final local Native05 evidence combines the repaired
installer, explicit exact locks, new Core/Native environments and restored resources.
It does not claim that this generic new-server sequence was executed on a second host.

```bash
set -euo pipefail
REPO=/absolute/pinned/datafarm-lite
RESOURCE_ARCHIVE=/persistent/private/native-resources.backup.tar
WHEELHOUSE=/persistent/private/linux-cp312-wheels
DEPLOY=/persistent/private/deployment-new
HOST_PYTHON=/usr/bin/python3
RESTORED="$DEPLOY/restored-native"
CORE_ENV="$DEPLOY/environments/core"
NATIVE_ENV="$DEPLOY/environments/native"
EVIDENCE="$DEPLOY/evidence"
ROOTS_JSON="$EVIDENCE/restored-roots.json"
DEPLOYMENT_BINDINGS="$EVIDENCE/deployment-bindings.json"
RUN="$DEPLOY/runs/native-smoke-001"
mkdir -p "$EVIDENCE" "$DEPLOY/environments" "$DEPLOY/runs"
cd "$REPO"
"$HOST_PYTHON" -I -c 'import sys; assert sys.platform == "linux" and sys.version_info[:2] == (3, 12), "select native Linux CPython 3.12"'
git rev-parse HEAD

# 1. Stdlib host restore: no installed target venv is needed.
"$HOST_PYTHON" -I tools/reproduction_resources.py restore \
  --archive "$RESOURCE_ARCHIVE" --destination "$RESTORED"
# An interrupted owned restore ONLY: repeat the same command with --resume.

# 2. Exact distribution installs into two NEW targets, never global Python.
"$HOST_PYTHON" -I tools/reproduction_environment.py install --root "$REPO" \
  --profile core --base-python "$HOST_PYTHON" --target "$CORE_ENV" \
  --lock "$REPO/configs/reproduction/locks/core-linux-cp312.txt" \
  --wheelhouse "$WHEELHOUSE" --output "$EVIDENCE/core-install.json"
"$HOST_PYTHON" -I tools/reproduction_environment.py install --root "$REPO" \
  --profile native-mujoco --base-python "$HOST_PYTHON" --target "$NATIVE_ENV" \
  --lock "$REPO/configs/reproduction/locks/native-linux-cp312.txt" \
  --wheelhouse "$WHEELHOUSE" --output "$EVIDENCE/native-install.json"

# 3. Build an explicit roots JSON FILE from this restored manifest.
"$HOST_PYTHON" -I - "$RESTORED" "$ROOTS_JSON" <<'PY'
import json, sys
from pathlib import Path
restored = Path(sys.argv[1]).resolve(strict=True)
manifest = json.loads((restored / "manifest.json").read_text())
names = {row["root"] for row in manifest["resources"]}
names.update(row["root"] for row in manifest["artifact_stores"])
roots = {name: str((restored / "payload" / name).resolve(strict=True)) for name in sorted(names)}
with Path(sys.argv[2]).open("x", encoding="utf-8") as handle:
    json.dump(roots, handle, indent=2)
    handle.write("\n")
PY
"$HOST_PYTHON" -I tools/reproduction_resources.py bindings \
  --manifest "$RESTORED/manifest.json" --roots "$ROOTS_JSON" \
  --output "$DEPLOYMENT_BINDINGS"

# 4. Check Core and Native under their own actual interpreters.
"$CORE_ENV/bin/python" tools/reproduction.py preflight --root "$REPO" \
  --profile core --level 2 --restored "$RESTORED" \
  --output-root "$DEPLOY/runs" --output "$EVIDENCE/core-preflight.json"
MUJOCO_GL=egl PYOPENGL_PLATFORM=egl "$NATIVE_ENV/bin/python" tools/reproduction.py \
  preflight --root "$REPO" --profile native-mujoco --level 3 --restored "$RESTORED" \
  --output-root "$DEPLOY/runs" --output "$EVIDENCE/native-preflight.json"

# 5. Fresh Native smoke; use the deployment ledger for formal background work.
MUJOCO_GL=egl PYOPENGL_PLATFORM=egl "$NATIVE_ENV/bin/python" tools/reproduction.py \
  native --restored "$RESTORED" --output "$RUN"
# 6. Separate invocation reads bound source, freeze, trace, arrays and decoded RGB.
"$NATIVE_ENV/bin/python" tools/reproduction.py verify --run "$RUN" \
  --output "$EVIDENCE/verify-001.json"
"$NATIVE_ENV/bin/python" tools/reproduction.py preflight --root "$REPO" \
  --profile native-mujoco --level 4 --restored "$RESTORED" --run-proof "$RUN" \
  --output "$EVIDENCE/l4-001.json"
```

There is **no** `native --bindings` option. The resource bindings report is not the
path-string `DATAFARM_BINDINGS` configuration; do not export one as the other. Native
consumes `--restored` and derives its deployment index/locators without rewriting
frozen resource bytes. Generating the bindings report does not certify its automatic
consumption by arbitrary historical loaders.

The wheelhouse above is an explicit hash-recorded offline transport, never implicit
cache fallback. Exact locks enforce distribution equality plus `pip check`; they are
not universal wheel-hash locks. Another Python ABI/platform needs separately qualified
resolution and inventory, not blind cp312 pin reuse. A changed post-repair installer
hash or source path requires a new target, **not** adoption of an old marker or a
fake repeat receipt; preserve old environments and failed attempts unchanged.

Early Native04 and installer-only rechecks remain distinct historical evidence; they
are not relabeled as the final run. The final source pin is
`b7e5d3d37467ee36a551a5c3282157df18548d21`: Core/Native installed into two new E-drive
WSL targets with explicit cp312 locks and repeated with `reused: true`; Native05 used
that new Native interpreter, restored 340-file resource closure and clean pinned source.
The real Scene Check/Broker/strong-bwrap/Frozen-Judge/State-Playback/HDF5 chain and a
separate source-bound readback passed. Exact receipts are in
`environment-evidence/{core,native}-final-clean-install.json`,
`native-smoke-05/run.json` and `evidence/review-final-native05.json` under the private
Phase2 evidence root. Installation configuration pins use explicit CRLF Git bytes;
execution modules use the LF detached worktree, as independently reconciled.
This is **not** a tested new-server, fresh-OS or offsite-copy deployment. Judge remains
private/protected; resource licenses/redistribution remain UNKNOWN. Phase2 acceptance
and non-READY Isaac/historical limits are stated only in the
[final report](10-acceptance-report.md).

## Scope and records

`run.json` records source SHA, interpreter, resource/runner/factory/environment fingerprints, commands,
stage PID/return code/log/hash receipts. Each run requires a fresh output directory. Full steps:
resource verification → bounded L3 → copied scene and explicit deployment-only prepared locator index
→ plan → same-backend check → exact source/scene identity check → newly source-bound compiler freeze
from unchanged retained independent model receipts → production Broker → strong bwrap Expert
→ sealed Episode → Frozen Judge evaluation → same-state multi-view playback → HDF5 export.
No new model request, no task capability benchmark, no hidden-seed experiment occurs.

The portable prepared index is derived; original index and mapping are retained. Frozen SceneGraph,
Task IR, original Judge, Episode and source asset bytes remain unchanged. Native converted packages
are independently hash-verified. A changed fresh SceneGraph aborts, rather than mutating the Judge.
Unknown seed/source pins/weak runtime are rejected by the existing production entry.

Level 0–3 preflight reports prerequisites only; Level 4 requires a completed smoke plus independent
raw readback. A bwrap namespace probe is not Worker IPC; the L3 guest executes the real repository
worker. Optional CLI/model connectivity is SKIP without paid calls, not PASS. Missing required
resources/renderer are BLOCKED and block the corresponding run.

Use the existing `tools/datafarm_runs.py` ledger for supervised/background formal jobs; a terminal
session or sentinel heartbeat is not persistent progress or completion. Preserve current run IDs.
State playback is **not Action Replay**; image/action alignment is **not visual visibility acceptance**.
A TCP-displacement smoke is **not plate placement**, **not CaP generation**, **not real-ready**.

## Core and static checks

```bash
"$NATIVE_ENV/bin/python" tools/reproduction_environment.py inventory --profile native-mujoco --output /persistent/evidence/env.json
PYTHONPATH=src:tests "$NATIVE_ENV/bin/python" -m pytest -q tests
make PYTHON="$NATIVE_ENV/bin/python" lint audit
"$NATIVE_ENV/bin/python" tools/reproduction_backend_contract.py static
```

Do not run pytest basetemp inside an unexcluded source directory; this invalidates evolution-store
safety tests. Existing CI command uses its default external `/tmp` tree.
Historical run-1206 cannot run without its original missing config/store. Do not present a reconstructed
current block-stack config as its exact reproduction. Isaac physics and RTX use their own profiles
and separate canaries; Native EGL success grants neither Isaac nor RTX readiness.

## Explicitly authorized PRoot compatibility (Linux only)

Default invocation still requires strong bwrap. Host B's Docker mount policy prevents
that path. Only after explicit authorization, select a **new** acknowledged runtime
file and output directory with `--expert-runtime`; retain the original bwrap failure.
PRoot is **weak compatibility**, not PID/network/readonly isolation, not a boundary
for arbitrary untrusted or newly model-generated code. This scope runs the unchanged
retained, reviewed frozen Expert. It does not authorize loosening Judge, Recipe,
asset identity or robot limits.

Runtime JSON example (paths and UID must be measured on the deployment):

```json
{
  "mode": "proot",
  "acknowledge_weak_isolation": true,
  "executable": "/usr/bin/proot",
  "python": "/usr/bin/python3.10",
  "stdlib": "/usr/lib/python3.10",
  "run_as": {"uid": 65534, "gid": 65534}
}
```

The trusted simulator still uses the independently installed Native CPython3.12
environment. The frozen Expert guest may use the independently qualified system
stdlib interpreter; no target venv or protected Judge mount is copied to that guest.
When the host is root, real nonroot `run_as` is required. Source/helper/runtime paths
must already be readable by that user; preflight does not mutate their permissions.

```bash
# REPO/RESTORED/NATIVE_ENV/EVIDENCE are defined above.
RUNTIME=/absolute/new/acknowledged-proot-runtime.json
NEW_RUN=/absolute/new/native-proot-smoke
cd "$REPO"
MUJOCO_GL=egl PYOPENGL_PLATFORM=egl "$NATIVE_ENV/bin/python" -B tools/reproduction.py \
  preflight --root "$REPO" --profile native-mujoco --level 3 \
  --restored "$RESTORED" --expert-runtime "$RUNTIME" \
  --output "$EVIDENCE/proot-l3-new.json"
# Formal full runs use tools/datafarm_runs.py register/launch and independent finalize.
MUJOCO_GL=egl PYOPENGL_PLATFORM=egl "$NATIVE_ENV/bin/python" -B tools/reproduction.py \
  native --restored "$RESTORED" --expert-runtime "$RUNTIME" --output "$NEW_RUN"
"$NATIVE_ENV/bin/python" -B tools/reproduction.py verify --run "$NEW_RUN" \
  --output "$EVIDENCE/proot-verify-new.json"
"$NATIVE_ENV/bin/python" -B tools/reproduction.py preflight --root "$REPO" \
  --profile native-mujoco --level 4 --restored "$RESTORED" --run-proof "$NEW_RUN" \
  --expert-runtime "$RUNTIME" --output "$EVIDENCE/proot-l4-new.json"
```

PRoot canaries actually exercise nonroot ptrace, rootfs, mapped files, stdin/exit
and deadlines; selected-runtime Worker IPC must also pass. Runtime document,
launcher, binary, interpreter and stdlib hashes bind preflight, Broker and Episode.
A mismatch or unknown prior run fails closed. The bwrap failures stay present as
non-required diagnostics only for this explicitly selected compatibility profile.
Readback never accepts a PRoot Episode as a strong-isolation Episode. Fresh-prepare
identity, NFS atomic publication, hardware EGL and RTX are separate qualifications.
See [actual Host B evidence and limitations](host-b-proot-20261210/README.md).
