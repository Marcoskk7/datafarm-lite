# Isaac environment isolation and readiness

Use an independent project venv, not global/Conda base packages. Do not uninstall
system CUDA/torch or change NVIDIA drivers to conceal a failed audit. Preserve
native library paths process-locally; blindly clearing LD_LIBRARY_PATH can break
NVIDIA/Kit. Inventory, dependency verification, GPU tensors, startup, RTX pixels
and full Episode qualification are distinct checks.

## Pinned compatibility

The supported source is Isaac Lab 3.0.0, commit
`e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4`, with Isaac Sim 6.2.0.0 and
Newton/MJWarp. Use the [official v3.0.0 workspace](https://github.com/isaac-sim/IsaacLab/tree/e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4)
root pyproject and uv.lock, not a component-only editable install.

| Item | Pinned declaration / boundary |
|---|---|
| Python | >=3.12,<3.13; Sim wheel requires Python 3.12 and GLIBC >=2.35 |
| Torch stack | torch 2.11.0 / torchvision 0.26.0, Lab root cu130 index |
| Physics | newton[sim] 1.6.1, warp-lang 1.17.0; root MuJoCo/MJWarp ~=3.12.0 |
| Kit/RTX | isaacsim[all,extscache] 6.2.0.0; kitless execution is not RTX qualification |
| USD | usd-exchange 3.0.1; do not combine conflicting complete pxr providers |
| Component metadata | isaaclab distribution 28.0.0 is not source release 28; report both |
| Driver | Lab/CUDA13 Linux floor 580.65.06; Sim lists tested 595.58.03, not a universal older-driver failure |
| GPU | RTX with RT cores; tensor availability alone does not qualify camera rendering |

See [backend compatibility](../../reproduction/08-backend-compatibility.md) and
[official Sim installation](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/install_python.html).
Official Lab overrides may differ from raw Sim dependency pins. Current strict
readiness requires a completed, conflict-free pip check; no approved waiver exists.
Do not edit dist-info or treat resolver overrides as an automatic PASS.

## Portable read-only audit

Run on the intended host from a complete source checkout. Choose fresh outputs;
set all paths for that deployment, not a historical server layout.

```bash
export PYTHON=/absolute/path/to/project-venv/bin/python
export VENV=/absolute/path/to/project-venv
export LAB_SOURCE=/absolute/path/to/pinned-IsaacLab
export METADATA_MANIFEST=/absolute/path/to/official-metadata-manifest.json
export EVIDENCE=/absolute/path/to/new-environment-attempt
"${PYTHON:?}" tools/isaac_environment_audit.py audit \
  --output "${EVIDENCE:?}/inventory" --python "$PYTHON" \
  --python /usr/bin/python3 --disk-path "$VENV" --timeout 30
env -u PYTHONPATH -u PYTHONHOME -u PYTHONUSERBASE \
  -u PIP_USER -u PIP_TARGET -u PIP_PREFIX -u CONDA_PREFIX -u CONDA_DEFAULT_ENV \
  PYTHONNOUSERSITE=1 VIRTUAL_ENV="$VENV" \
  "$PYTHON" tools/isaac_environment_audit.py verify \
  --python "$PYTHON" --expected-venv "$VENV" --probe-torch \
  --base-python /usr/bin/python3 --allow-source-root "$LAB_SOURCE" \
  --lab-source "$LAB_SOURCE" --metadata-manifest "$METADATA_MANIFEST" \
  --output "$EVIDENCE/verification" --timeout 60
```

`audit` is inventory, not compatibility PASS. `verify` checks package/source origins,
exact versions, independent environment and optional actual CUDA tensor kernels.
Even PASS does not establish startup, physical contact, RTX or full-task execution.
`environment-lock.txt` is an observed pip-freeze snapshot, not a wheel/source digest lock.

A clean pinned Git source is accepted. For an official exact-commit archive add
`--lab-archive /absolute/path/to/archive.tar.gz` and
`--lab-archive-receipt /absolute/path/to/download-receipt.json`. The verifier rehashes
and compares every extracted official file/type/link and POSIX permissions, within
finite time/size/entry caps. It does not extract/download or synthesize `.git`.
Only observed generated directories can be explicitly listed with repeated
`--lab-generated-root relative/path`; no blanket source waiver is allowed.

## Readiness and current status

The qualification runner requires `verify`, PASS, the exact release/commit pin and
all required checks PASS, with unique check names and the audit's schema. The
handoff must retain the raw `pip-check-00` and `pip-freeze-00` outputs and their
hashes, sizes, zero exit codes and exact audited interpreter argv;
`environment-lock.txt` must match the raw freeze output. A pin-only PASS JSON is
rejected. Retain the complete raw evidence on the audited execution host: the live
runner checks that host, lexical interpreter path and venv prefix before importing
Torch (RTX Kit USD preload is separately checked earlier). Changing host or
environment, or losing original evidence, requires a new audit, not edited
identity fields. Moving the report within the same host is allowed only while
its raw output paths and matching adjacent lock remain available. This is integrity checking, **not authentication** of a same-UID
report author or a fresh revalidation of packages after the audit. Independent
host execution/review remains mandatory. A source allowance never waives torch
origin or pip conflicts.
Current-source Native05/PRoot production and separate verify06 pass on `d100b239`;
verify05's media-loader failure remains preserved (see the stage summary). Fresh
server inventory distinguishes the actual environments:

- CPU venv: CPython 3.12.3, isolated, raw `pip check` exit0; no full Isaac stack.
- Old Isaac venv: dangling interpreter, Python/pip **UNAVAILABLE**, not a newly
  executed dependency-conflict result.
- Other functional private venv: CPython 3.12.16, no pip/Isaac/Torch; raw pip exit1
  (`No module named pip`), with an old editable source path.
- System Python 3.10: pygobject/pycairo conflict, left untouched; its system check
  is not the private CPU/Isaac environment's qualification.

The server enumerated RTX 5090 / 32,607 MiB and driver 580.95.05. This is inventory,
not a Torch GPU kernel, Isaac physics or RGB/Instance Segmentation result. A complete
current Isaac environment and its raw pip qualification remain **NOT EXECUTED**.
The inspected official pins are disjoint: Sim core `fsspec==2026.2.0` versus Lab
workspace override `fsspec>=2026.6.0`, and Sim kernel `urllib3==2.7.0` versus Lab's
security floor `urllib3>=2.8.0`. No original version satisfies each corresponding
pair. Lab override guidance does not waive the mandatory raw pip check.

Do not repeat a many-GB install of the same incompatible metadata, edit dist-info,
lower the security floor or silently switch versions/backends. The shortest strict
recovery is a supported corrected package set in a **new** isolated environment,
then the audit/verify sequence above. Adopting official overrides while retaining
raw pip FAIL, or changing source/backend pins, requires explicit user approval and
fresh matching qualification. Private Vulkan/EGL probes are not Isaac RGB.
**G1/G4 remain BLOCKED; no Phase 3 freeze or Phase 4 launch.**

Current execution selection is explicit PRoot via the existing `expert_runtime`
contract: weak isolation, no readonly/network/PID or hidden-Judge secrecy guarantee.
See [PRoot deployment](../../reference/proot-runtime.md) and
[the stage summary and recoverable historical evidence](../README.md).
