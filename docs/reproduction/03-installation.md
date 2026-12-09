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
