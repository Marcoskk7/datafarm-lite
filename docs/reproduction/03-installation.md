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

## Validation scope

Use the current source and new owned targets when any installer, profile, pyproject,
lock, wheelhouse or source-path identity changes. A historical `pip check` or install
receipt does not qualify the current environment. Native requires separate actual
Worker IPC, scene checks, Episode capture and readback; a bounded EGL canary is not
Isaac/RTX readiness. Retained real install, repeat and failure evidence is summarized
in the [phase summary](README.md) and preserved in its fixed Git archive. Offline
transport success is not evidence that online acquisition succeeded.
