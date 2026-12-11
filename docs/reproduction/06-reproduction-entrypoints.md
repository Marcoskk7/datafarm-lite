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
That **Phase 2 local Native05** is distinct from the later **Phase 3 server Native05**
on `d100b239`; see the current-source readback section below.

Production, `verify` and Level 4 must share the same qualified host loader environment.
The host supplies `HOST_NATIVE_TOOL_PATH` (directories containing the selected
Git/PRoot/media tools) and `HOST_NATIVE_LIBRARY_PATH` (the **complete** qualified
media/NVIDIA library search path, including required transitive and existing loader
paths). Keep the qualified host EGL vendor configuration, including
`__EGL_VENDOR_LIBRARY_FILENAMES` when used. These are measured deployment inputs,
not fixed paths copied from another server. Merely finding `ffprobe` on PATH does
not prove that its dynamic dependencies load.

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
export PATH="${HOST_NATIVE_TOOL_PATH:?supply qualified host tool directories}:$PATH"
export LD_LIBRARY_PATH="${HOST_NATIVE_LIBRARY_PATH:?supply complete qualified host library path}"
export MUJOCO_GL=egl PYOPENGL_PLATFORM=egl
# Independently check the media tool's exit; do not pipe it through head/tail.
test ! -e "$EVIDENCE/ffprobe-version.log"
test ! -e "$EVIDENCE/ffprobe-version.exit"
test ! -e "$EVIDENCE/ffmpeg-version.log"
if ffprobe -version >"$EVIDENCE/ffprobe-version.log" 2>&1; then
  printf '0\n' >"$EVIDENCE/ffprobe-version.exit"
else
  rc=$?; printf '%s\n' "$rc" >"$EVIDENCE/ffprobe-version.exit"; exit "$rc"
fi
ffmpeg -version >"$EVIDENCE/ffmpeg-version.log" 2>&1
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
"$NATIVE_ENV/bin/python" tools/reproduction.py \
  preflight --root "$REPO" --profile native-mujoco --level 3 --restored "$RESTORED" \
  --output-root "$DEPLOY/runs" --output "$EVIDENCE/native-preflight.json"

# 5. Fresh Native smoke; use the deployment ledger for formal background work.
"$NATIVE_ENV/bin/python" tools/reproduction.py \
  native --restored "$RESTORED" --output "$RUN"
# 6. Independent process; inherit the SAME qualified media/NVIDIA environment.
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

Historical execution results are summarized in [the phase summary](README.md),
with immutable reports and recovery commands. Do not promote a historical source pin
or prior installation to current-source acceptance. Source/config line endings and
interpreter identity must match their actual bound hashes. Private/protected Judge
and UNKNOWN asset licenses remain outside public distribution.

## Current-source Phase 3 Native readback

Historical Native05 evidence (the original heading/anchor is retained for links):
Historical Native05 evidence (the original heading/anchor is retained for links):
Historical Native05 evidence (the original heading/anchor is retained for links):
On source `d100b2393889a6f4ce91bcf736f2d9ad4f06cceb` (including main `b1be2eb`),
server Native05 production returned exit0. Independent verify05 returned **exit2**:
`production.integrity` failed because `ffprobe` could not load `libavdevice.so.58`.
The main process restored the **producer's full explicit media/EGL
environment**, including its qualified private LD_LIBRARY_PATH and wrote a new verify06 receipt against the unchanged Native05:
**exit0, 20 checks PASS**. This is not a strict single-variable experiment. No source, HDF5, Episode or criteria were changed, and
production was not repeated. Original exit2/log/FAIL remain in the archive; a later
exit0 cannot replace their result.

The verified data has 26 states / 25 actions, three streams with seven periodic
frames each and separate terminal frames. Terminal pixels, time, extrinsics and
the last action interval/tail mapping pass. The periodic pixels are
`legacy_decoded_mp4`; this is short fixed-scene **offline state playback**, not
complete 47mm grasp, CaP generation, Holdout, action-driven replay or online RGB.
Visibility is NOT ACCEPTED. [Phase 3 summary](../phase3/README.md#original-evidence-and-recovery)
records the exact HDF5/Episode/receipt hashes and authorized private archive paths;
the current receipts are not in the historical public Git archive.

Current-source push CI `48830734696` and PR merge-preview CI `48830747633` both
completed SUCCESS, each 2990 passed / 36 skipped / 161 subtests passed. The PR
checkout was `744093398e70ac51a3fcad7d6b10c1fbebf5a087`, not the branch HEAD.
These are software/CPU results, not Isaac qualification. A separate trusted
guest diagnostic through the shared launcher and its independent 57-check review
confirm the actual interpreter/UID, sys.path/sysconfig and ten sampled module
paths/hashes; they do not certify all imports or a model Agent tool loop. Core
doctor/context CLI and scoped Native migration checks also pass. The final
documentation-only CI and G5 closeout are tracked in Draft PR #60. G1/G4 remain
BLOCKED and real Isaac G2/G3 capture/readback NOT EXECUTED.

For a verifier-only recovery, first restore the recorded qualified host environment,
check `ffprobe -version` and its exit as above, then use a new output receipt:

```bash
set -euo pipefail
# REPO/NATIVE_ENV and host loader variables are qualified inputs, not new defaults.
EXISTING_RUN=/absolute/path/to/existing-native-run
NEW_VERIFY=/absolute/path/to/new-independent-verify.json
export PATH="${HOST_NATIVE_TOOL_PATH:?}:$PATH"
export LD_LIBRARY_PATH="${HOST_NATIVE_LIBRARY_PATH:?}"
export MUJOCO_GL=egl PYOPENGL_PLATFORM=egl
cd "${REPO:?}"
test ! -e "$NEW_VERIFY"
test ! -e "$NEW_VERIFY.ffprobe.log"
test ! -e "$NEW_VERIFY.ffprobe.exit"
if ffprobe -version >"$NEW_VERIFY.ffprobe.log" 2>&1; then
  printf '0\n' >"$NEW_VERIFY.ffprobe.exit"
else
  rc=$?; printf '%s\n' "$rc" >"$NEW_VERIFY.ffprobe.exit"; exit "$rc"
fi
"${NATIVE_ENV:?}/bin/python" -B tools/reproduction.py verify \
  --run "$EXISTING_RUN" --output "$NEW_VERIFY"
```

Keep the parent run and failed verification unchanged. If the source/runtime/asset
identity changes, this environment-only recovery is not applicable: follow the
[recovery contract](09-recovery-and-idempotency.md) and create a matched new batch.
Every sequence uses `set -e`; examine each failed command/receipt, not just the final
shell exit. Fresh output parent directories must already exist.

## Later current-source Native13 readback

A new clean server checkout at `77d5f607c2475e6ea8ac8ea27d800d7550cc5fdb`
completed Native13 production (six stages, exit0), separate-process verify
(20/20 PASS, exit0), and L4 (25 PASS / 4 optional SKIP, exit0). No successful
production was repeated. Current-source CI runs `48878547245` and `48878557907`
both succeeded: each 3059 passed / 36 skipped / 161 subtests passed.

This remains the same **short fixed two-block TCP diagnostic** scope:
26 states/25 actions, offline state playback, three `legacy_decoded_mp4` streams
with seven periodic frames and a distinct step25 terminal. It is not complete
grasp, new CaP, action replay, online RGB, Isaac, visibility admission or Holdout.
The final ledger is `complete_with_gaps` because dataset admission was skipped.
The earlier Native05 failed verify remains preserved, not replaced.

Exact source/data/archive hashes and authorized private recovery paths are in
[the maintained Phase 3 evidence section](../phase3/README.md#native13-current-source-evidence-locations).
Use the verifier-only recovery above against the existing Native13 output and
its recorded loader environment. Final G1/G4 are still BLOCKED and real Isaac
G2/G3 are NOT EXECUTED; no Phase 3 freeze or Phase 4 start is authorized yet.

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
Unknown seed/source pins are rejected. The default strong runtime and explicitly
acknowledged PROOT_COMPAT runtime are audited separately; neither is an implicit fallback.

Level 0–3 preflight reports prerequisites only; Level 4 requires a completed smoke plus independent
raw readback. A bwrap namespace probe is not Worker IPC; the L3 guest executes the real repository
worker. Optional CLI/model connectivity is SKIP without paid calls, not PASS. Missing required
resources/renderer are BLOCKED and block the corresponding run.

Use the existing `tools/datafarm_runs.py` ledger for supervised/background formal jobs; a terminal
session or sentinel heartbeat is not persistent progress or completion. Preserve current run IDs.
State playback is **not Action Replay**; image/action alignment is **not visual visibility acceptance**.
Action replay reapplies the recorded applied actuator inputs while advancing physics;
offline state playback restores recorded states for rendering with no physics replay;
online RGB records the advancing simulator. Each needs its own source-bound validation,
so an offline HDF5 readback cannot certify action replay or online RGB.
A TCP-displacement smoke is **not plate placement**, **not CaP generation**, **not real-ready**.

## Core and static checks

```bash
set -euo pipefail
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
set -euo pipefail
# REPO/RESTORED/NATIVE_ENV/EVIDENCE and exported qualified media/NVIDIA environment
# are defined above; rerun the ffprobe exit check in a newly opened shell.
RUNTIME=/absolute/new/acknowledged-proot-runtime.json
NEW_RUN=/absolute/new/native-proot-smoke
cd "$REPO"
"$NATIVE_ENV/bin/python" -B tools/reproduction.py \
  preflight --root "$REPO" --profile native-mujoco --level 3 \
  --restored "$RESTORED" --expert-runtime "$RUNTIME" \
  --output "$EVIDENCE/proot-l3-new.json"
# Formal full runs use tools/datafarm_runs.py register/launch and independent finalize.
"$NATIVE_ENV/bin/python" -B tools/reproduction.py \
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
See [the phase summary and fixed Host B reports](README.md) for historical evidence
and limits, and [Phase 3](../phase3/README.md) for the current-source Native05/verify06
record. The generic commands do not claim an additional run on another host.
