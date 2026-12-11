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
all required checks PASS. A source allowance never waives torch origin or pip conflicts.
The last private Native/PRoot smoke passed, but the inspected old Isaac interpreter
was unusable; a fresh current pip check was **not executed**. Historical conflicts
included fsspec and urllib3 raw Sim pins versus Lab overrides. Private Vulkan/EGL
probes passed but are not Isaac RTX qualification. G1/G4 remain BLOCKED.

Current execution selection is explicit PRoot via the existing `expert_runtime`
contract: weak isolation, no readonly/network/PID or hidden-Judge secrecy guarantee.
See [PRoot deployment](../../reference/proot-runtime.md) and
[the stage summary and recoverable historical evidence](../README.md).
