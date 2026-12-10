# Repeatable installation and recovery

## New Linux / WSL target

Prerequisites: complete pinned checkout; Python >=3.11 (native reference uses Python 3.12);
Linux system packages `ffmpeg`, `bubblewrap`, working EGL/driver for Native rendering.
Install system packages via the host's authorized administrator. Never upgrade the global Python
or GPU driver to make a profile pass.

```bash
# New targets only; no activation or existing environment needed.
python3 tools/reproduction_environment.py install --profile core \
  --base-python /usr/bin/python3 --target /data/environments/core \
  --output /data/evidence/core-install.json
python3 tools/reproduction_environment.py install --profile native-mujoco \
  --base-python /usr/bin/python3 --target /data/environments/native \
  --output /data/evidence/native-install.json
/data/environments/core/bin/python tools/reproduction_environment.py probe --profile core --level 2
/data/environments/native/bin/python tools/reproduction_environment.py probe --profile native-mujoco --level 2
```

The stdlib-host tool invokes `python -m venv --without-pip` and bootstraps pip 25.3 from its
fixed SHA-256 verified wheel (declared in the installer). This supports minimal Linux Python
installations lacking `pip` / `ensurepip`, without modifying system site-packages.
Dependencies and editable source installation reuse the repository's `pyproject.toml` extras.
It does not read credentials or add Codex as a dependency.

## Explicit offline transport and exact pins

```bash
python3 tools/reproduction_environment.py install --profile native-mujoco \
  --base-python /usr/bin/python3 --target /data/environments/native-locked \
  --wheelhouse /data/wheelhouse \
  --lock configs/reproduction/locks/native-linux-cp312.txt \
  --output /data/evidence/native-locked-install.json
```

A wheelhouse is an **explicit** deployment input, not silent fallback. It must contain the verified
pip bootstrap and all wheels needed by the selected profile/platform. Every wheel's filename and
SHA-256 contributes to the installer input fingerprint. The lock permits only exact `distribution==version`
pins; options, unpinned ranges and URLs are rejected. After installing, exact distribution equality and
`pip check` are required. Build tools remain in the owned venv, never system Python.
Locks are distribution pins for one interpreter/platform, not a universal lock or artifact authenticity
certificate; authenticated source acquisition remains the operator's responsibility.

## Safety and recovery

* Explicit target required. Reject unknown existing directories, root/home/active environments and
  symlink targets/ancestors. There is no `--force`, delete or clear mode.
* Ownership marker `.datafarm-environment.json` binds profile, pyproject, installer, base interpreter,
  source path, optional exact lock and wheelhouse hashes. Unknown or mismatched marker refuses mutation.
* Per-target sibling `<target>.datafarm-install/installer.lock` prevents concurrent installers.
* Each attempt gets a unique directory with command argv, return codes, sanitized logs, and failure JSON.
  Pip URLs and common credential-bearing error strings are redacted. No whole environment dump is saved.
* `installing` / `failed` is never complete; explicit `--resume` with identical inputs is required.
  It reuses the owned partial venv and verified cached pip wheel and preserves earlier attempt logs.
* Completed install can be invoked again unchanged; it verifies complete distribution equality and
  `pip check`, reports `reused: true`, and performs no pip write. Drift is refused, not silently repaired.
* Changed installer/profile/pyproject/wheelhouse/lock requires a new target; never manually edit the marker.
* Evidence `--output` must be new. The tool will not overwrite prior reports.

Fixture failure injection tests cover failed-install resume, completion reuse, mismatch rejection,
unknown-target/symlink refusal, exact-pin syntax, drift detection, no PRoot fallback and doctor compatibility.
Those unit tests do not substitute for real clean installations or production smoke.

## Local Phase 2 scope

Verification uses independent venvs on the mounted E drive in Ubuntu 24.04 WSL, not a fresh server or
fresh WSL OS image. Previous venvs remain unchanged. Exact paths and results are recorded below once
installation has completed. Online WSL TLS/index failures are retained; the successful fixed-wheel
Windows-to-E transport, when used, is explicit. Native runtime status and complete Production acceptance
are separate; this subtask does not self-certify Broker/Judge/HDF5 production evidence.


### Actual local results (2026-12-09)

Evidence root: `E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction/environment-evidence/`.

* `core-offline-install.json`: clean new CPython 3.12.3 venv installation PASS; pip check PASS.
* `core-inventory.json`: exact 44 installed distributions, including
  NumPy 2.5.5, Pydantic 2.14.4, Pillow 12.3.0 (<13), h5py 3.16.0, OpenCV 4.14.0.94.
* `core-l2.json`: actual imports + ArtifactStore/HDF5 runtime probe PASS.
* `core-environment-tests.log`: 16 passed, no skipped tests on WSL.
* Core interpreter: `/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction/environments/core-offline-clean/bin/python`.
* `core-install.json` and `core-install-resume-01.json`: preceding WSL TLS/PyPI timeouts retained as FAIL.
  The original partial `core-clean` and its attempt logs were not overwritten or falsely completed.
* `windows-linux-wheel-download.log` / `wheelhouse-manifest.json`: explicit Linux wheel download on Windows,
  then SHA-bound offline installation into the new WSL environments; no old venv packages copied.
* `system-dpkg-install.log`, `system-deb-download.json`, `system-deb-refresh.json`: apt transport
  failed on the WSL proxy route; exact apt-selected debs fetched via Windows, stale versions
  refreshed from official noble-updates metadata and checked against its SHA-256. The stale fetch
  failures are preserved. `dpkg --audit` empty, `/usr/bin/ffmpeg` and `/usr/bin/ffprobe` both
  6.1.1-3ubuntu5; bwrap remains 0.9.0. No global Python or driver changes.

The tools/tests in this subtask were run against uncommitted scoped changes based on merge
`67a2753cb7760c5e216d1bbb5e5a10342c012557`; installer SHA is bound in each marker.
Complete Phase 2 acceptance belongs to the independent production/recovery report, not this installation subtask.


### Native installation and runtime results

* `native-offline-install.json`: new isolated CPython 3.12.3 venv PASS, 54 installed distributions,
  MuJoCo 3.12.0, `pip check` exit 0.
* `native-inventory.json`: exact versions/toolchain and Python prefix, with no env values/credentials.
* `native-l2.json`: PASS (actual Native import, step, EGL RGB `(32,32,3)` with nonzero variation,
  ArtifactStore/HDF5 readback and PID/IPC/network namespaces through bwrap, no fallback).
* Native interpreter: `/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction/environments/native-offline-clean/bin/python`.
* `configs/reproduction/locks/native-linux-cp312.txt`: exact distribution pins; SHA-256
  `e06132b2cab26e2a4b187c2bb9584a3f527a62ec62f471f6a8d56253d2c916e3`.
* `core-repeat-install.json` and `native-repeat-install.json`: identical-input repeated installs
  returned `complete`, `reused: true`, package equality and `pip check` PASS, no pip writes.
* All runtime environments and downloaded resources were placed on the mounted E drive.
  Initial pip unpack took roughly 12–18 minutes due to WSL Plan9/NTFS I/O; progress was observed
  at the existing process instead of launching another installer. This was not a solver or model stall.
* `scoped-integration-tests.log`: the first combined test invocation missed `PYTHONPATH=src:tests`
  and failed import of repository test fixtures. Its log is preserved; corrected command below is
  the repository's supported import-path convention, not a skipped test or test-source modification.

```bash
PYTHONPATH=src:tests /data/environments/native/bin/python -m pytest -q \
  tests/test_reproduction_environment.py tests/test_reproduction_resources.py \
  tests/test_reproduction_backend_contract.py tests/test_reproduction_runner.py
```

The bounded bwrap probe verifies namespace availability only. Production broker isolation, authorized
seeds, Frozen Judge, source-bound Episode capture and replay/export require the separate restored-resource
production smoke. No Isaac physics/RTX capability is inferred from Native EGL success.

Corrected combined Native/WSL software regression: `native-scoped-integration-tests.log` — **93 passed, 0 skipped** (6.92 s). This covers environment/resources/backend-contract/runner unit tests, not the full Production smoke.


## Post-repair actual exact-lock installation and safety recheck

The preceding local results are **historical pre-repair receipts**, not permission to
reuse their environment markers under a changed installer. The installation/cache
repair is now included in main commit
`b7e5d3d37467ee36a551a5c3282157df18548d21`. At documentation readback, its installer
SHA-256 is `0c1e43757c638cdd1402e863ab179893b811b0254e96deef9da92c2a991608e5`
and installer-test SHA-256 is
`d8507d3967e319364af86651c69a690a2e91fab41b1300e3874706586ae30bde`.
No code was changed for this documentation update.

### Actual Linux cp312 exact installs (non-mock)

Evidence under the same `environment-evidence/` root:

* `installer-safety-recheck-bootstrap-real-exact-install.json` / `.log`: actual
  `/usr/bin/python3`-based Core and Native installs into new WSL ext4 targets
  `/tmp/installer-bootstrap-recheck-2l13504f/real-exact-core` and
  `/tmp/installer-bootstrap-recheck-2l13504f/real-exact-native-mujoco`.
  Both used the explicit local Linux wheelhouse and respectively
  `configs/reproduction/locks/core-linux-cp312.txt` and `native-linux-cp312.txt`.
  Both completed, enforced exact distribution equality, and returned `pip check=0`.
* Identical-input repeats returned `reused: true`; all environment/control file
  hashes remained unchanged. Changing the installer hash in the disposable source
  snapshot caused explicit input-hash rejection, including with `--resume`; old
  environment/control hashes still matched. No old production environment was adopted,
  repaired, cleared or relabelled.
* Both cached pip wheels matched the actual pinned bootstrap SHA-256
  `9655943313a94722b7774661c21049070f6bbb0a1516bf02f7c8d5d9201514cd`.
  This is a newer **explicit-lock** recheck; the earlier
  `installer-safety-recheck-real-installer.json` run omitted `--lock` and retains
  only its original installation/repeat/refusal scope.

The exact-install recheck used a `d6e96d93e8d1ed788e0f678daa5f100b52d19853` HEAD
archive plus the two installer/test overlays. Those two hashes match the later
`b7e5d3d` code, but the recheck was **not** execution of the entire final commit:
concurrent main verifier/HDF5 changes were not part of that snapshot. It ran on this
machine's existing Ubuntu 24.04 WSL, not a fresh OS or another server.

### R1 / F04-P2-1 cache safety and Windows evidence

`evidence/review-final04.json` identifies the bootstrap-cache defect as **F04-P2-1**
(the installation repair handoff calls it R1). The unsafe original flow followed a
dangling `control/pip-25.3-py3-none-any.whl` symlink and created an outside file.
The repaired implementation reuses no-follow regular-file/ancestor checks for cached
wheel reads and explicit wheelhouse inputs, rejects symlinks/junctions/reparse points,
hardlinks and nonregular files such as FIFOs, and never opens the cache for truncation.
Fresh bytes go to an exclusive anchored partial, are SHA-256 checked, and are published
without replacing an existing destination. Failed partials remain evidence.

* `installer-safety-recheck-bootstrap-summary.json`: actual pinned-wheel negative
  replay, **no hash monkeypatch**, safely rejected the dangling destination symlink;
  the outside target was **not created**. Tests additionally cover existing
  symlink/hardlink/FIFO, unsafe source/ancestor, cache-read and publication swaps,
  exclusive temporary creation, corrupt-cache refusal and safe cache reuse.
* `installer-safety-recheck-bootstrap-pinned-wheel-tests.log`: **69 passed,
  3 skipped** in the WSL ext4 source snapshot. The three skips are Windows-only
  junction creation tests. Safe reuse preserves cache bytes/mtime and needs no network.
* `installer-safety-recheck-bootstrap-scoped-tests.log`: **165 passed, 3 skipped**
  across environment/resources/runner/backend-contract tests. Both accompanying lint
  logs passed: 11 standing rules without violations, 7 import contracts kept.
* `installer-safety-recheck-bootstrap-windows.log` / `.json`: **38 passed,
  34 skipped** with actual Windows `msvcrt` concurrency, junction, hardlink and
  no-replace/cache fixture checks. Symlink creation lacked host privilege and
  POSIX FIFO/socket cases were skipped; they are not claimed as Windows passes.
  Windows uses reparse/type/identity checks around operations rather than POSIX
  directory descriptors; neither platform result proves malicious same-UID isolation.
* Online-transport unit coverage supplies a stream double. It is **not** a successful
  online wheel download or a network/provider connectivity result. Real installation
  above was explicit offline transport; no full test suite was started for this repair.

### Final same-pin entry chain is separate

Main owns the final E-drive `native-final-clean` exact cp312-lock reinstallation and
new Native05 run using unified final source/resource identities. This documentation
update neither launches nor certifies those jobs. Native04 used its separately
recorded earlier Native interpreter; do not combine its result with these ext4 new
installs to claim an already verified repaired same-entry chain.

A changed installer/profile/pyproject/source-root/lock/wheelhouse fingerprint requires
a **new target**. Do not edit an old `.datafarm-environment.json`, manufacture a
`reused` receipt, or treat `--resume` as a mismatch override. Preserve old markers,
attempt logs and raw runs. Private/protected Judge and UNKNOWN asset redistribution
licenses remain unchanged; offsite copy, second-server reproduction, public release,
Native05 same-pin acceptance and full Phase 2 readiness require their separate evidence.

## Main final same-pin actual entry (b7e5d3d)

Both E-drive new targets core-final-clean/native-final-clean completed exact cp312-lock installs and pip check0. Core L2/repeat and Native repeat reused:true passed. Native05 actually used native-final-clean and clean source-b7e5d3d with historical/main paths masked. Independent review-final-native05.json passed after explicitly reconciling Native installer profile/pyproject hashes to exact Git CRLF checkout bytes (no marker changes). This supplements, not rewrites, all earlier overlays/install attempts. See 10-acceptance-report.md and final-acceptance/g01-g17-matrix.json. New-host/offsite/RTX/fulltask not claimed.
