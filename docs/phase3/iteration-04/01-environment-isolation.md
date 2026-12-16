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
readiness requires a completed, conflict-free pip check by default. Only an explicit,
source-bound named policy can select the opt-in exception path described below;
resolver overrides alone do not authorize it. Raw pip check remains FAIL in that
path. Do not edit dist-info or treat resolver overrides as an automatic PASS.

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

By default the qualification runner requires `verify`, PASS, the exact
release/commit pin and all required checks PASS, with unique check names and the
audit's schema. With an explicitly authorized named policy, it instead requires
`PASS_WITH_APPROVED_DEPENDENCY_EXCEPTIONS`, raw `pip_check` FAIL and its original
exit 1, plus passing exception assessment and actual dependency imports. All
other checks must still PASS. Both paths retain the raw `pip-check-00` and
`pip-freeze-00` outputs, hashes, sizes and exact audited interpreter argv;
freeze must have exit 0 and strict-mode pip check must have exit 0;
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
## Historical strict-path inventory

This inventory records the earlier checkpoint, not current readiness.
Historical Native05/PRoot production and separate verify06 pass on `d100b239`;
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
Current G1 is a limited PASS with approved named metadata exceptions; raw pip-check
FAIL remains retained. Strict zero-conflict qualification is not established. G4
remains incomplete; no Phase3 freeze or Phase4 launch. See the
[latest closeout update](../README.md#latest-verified-closeout-update-2026-12-14).

Current execution selection is explicit PRoot via the existing `expert_runtime`
contract: weak isolation, no readonly/network/PID or hidden-Judge secrecy guarantee.
See [PRoot deployment](../../reference/proot-runtime.md) and
[the stage summary and recoverable historical evidence](../README.md).


## Official override installation: resolution is not qualification

NVIDIA's [Lab 3.0 installation guide](https://docs.nvidia.com/isaaclab/3.0/isaac-lab/installation)
explicitly acknowledges Sim 6.2 dependency conflicts and recommends the
[tagged override file](https://github.com/isaac-sim/IsaacLab/blob/v3.0.0/tools/wheel_builder/uv-overrides.txt).
Use a **new** isolated environment, never the Native MuJoCo environment:

```bash
export ISAAC_VENV=/absolute/path/to/new-isaaclab3-venv
export OVERRIDES=/absolute/path/to/downloaded-official-uv-overrides.txt
uv venv --python 3.12 --seed "$ISAAC_VENV"
# Runtime metadata/plan audit first; --seed above installs pip only.
# This dry-run does not install the Isaac runtime; small sdist metadata may be needed.
uv pip install --python "$ISAAC_VENV/bin/python" --dry-run \
  'isaaclab[isaacsim]==3.0.0' --overrides "$OVERRIDES" \
  --extra-index-url https://pypi.nvidia.com --torch-backend cu130 \
  --index-strategy unsafe-best-match
# After explicit approval of large downloads, repeat without --dry-run.
```

The published aggregate `isaaclab==3.0.0` and the fixed source checkout's
component distribution `isaaclab==28.0.0` are different packaging routes. Record
which was installed; an aggregate wheel does not by itself prove the fixed
source commit required by the Phase 3 qualification runner. Do not mix the two
in one environment or synthesize metadata to satisfy the checker.

`--overrides` changes resolver requirements, **not** original wheel
`Requires-Dist`. The official core still declares `fsspec==2026.2.0`, and kernel
still declares `urllib3==2.7.0`. Selecting Lab's newer versions can resolve with
uv while original `python -I -B -m pip check` reports conflicts. Run and retain
both results. Official installation guidance alone is not a waiver of the strict default
zero-conflict qualification requirement. An explicit named policy is described below. Torch's original fsspec requirement is
`>=0.8.5`; do not mistake the Lab workspace comment/override for Torch metadata.

Environment verification additionally requires unique canonical distribution
identities for the exact kernel version and for `fsspec>=2026.6.0` and
`urllib3>=2.8.0`. Missing, duplicate or invalid versions fail closed. These checks
cannot by themselves override a nonzero original pip check. Existing reports missing these
checks need a fresh audit; never backfill historical PASS reports.

Before removing `--dry-run`, inventory package sizes, cache/unpacked capacity,
GPU and driver on the actual deployment host and obtain the required download
approval. Then verify, separately: resolver result, original pip check, actual
imports and native library origins, Sim startup, physical state changes, RGB,
Instance Segmentation, and source-bound DataFarm export/readback. If dependency
qualification fails, retain diagnostics but do not declare the environment or
Phase 3 passed. MuJoCo and Isaac workers use separate explicit interpreters;
shared Robot API, Episode/ArtifactStore schemas and export interfaces cross the
process boundary without importing both physics stacks into the orchestrator.


## Explicit named official dependency exceptions (opt-in)

Strict remains the default. After an explicit user decision, supply a separate,
new policy JSON to **both** `isaac_environment_audit.py verify` and
`isaac_lab_qualification.py --execute` using `--dependency-exception-policy`.
Do not rewrite historical evidence or package metadata. The policy records
`schema: datafarm.isaac-dependency-exception-policy/1`, `authorization` with
bounded nonempty `source`, exact user `quote`, and `scope`, plus 1–5 `exceptions`.
Each entry requires exact `owner`, `owner_version`, `requirement`, and
`installed_version`. User provenance must be reviewed by the authorized host;
a JSON quotation is not authentication or an independent reviewer certificate.

The only permitted owner/version/requirement identities are:

| Owner | Version | Original requirement |
|---|---|---|
| isaacsim-kernel | 6.2.0.0 | numpy==2.3.1 |
| isaacsim-kernel | 6.2.0.0 | urllib3==2.7.0 |
| isaacsim-core | 6.2.0.0 | fsspec==2026.2.0 |
| isaacsim-core | 6.2.0.0 | newton-usd-schemas==0.5.0 |
| isaacsim-core | 6.2.0.0 | packaging<=26.0,>=23.2 |

Select only the observed authorized conflicts and bind each actual installed
version. There is no blanket waiver, wildcard, version range for owners, or
nonofficial exception. Example structure (illustrative, not authorization):

```json
{
  "schema": "datafarm.isaac-dependency-exception-policy/1",
  "authorization": {
    "source": "reference to the actual user decision",
    "quote": "exact user words",
    "scope": "named official metadata conflicts in this environment/run"
  },
  "exceptions": [{
    "owner": "isaacsim-kernel", "owner_version": "6.2.0.0",
    "requirement": "urllib3==2.7.0", "installed_version": "2.8.0"
  }]
}
```

Run a **fresh** audit with the existing interpreter/source options plus this
policy. Raw `pip_check` stays **FAIL**, including original stdout/stderr and
exit 1. Separate `approved_dependency_exceptions` assessment can PASS only if
all raw lines match the selected list and audited original Requires-Dist and
installed metadata. Qualification re-reads hashes/sizes, recomputes assessment,
and verifies the original interpreter JSON; changed policy, missing dependencies,
unlisted/new failures, malformed output or duplicates are rejected.

A separate bounded child imports numpy, numba, urllib3, fsspec and packaging.
Import failures/timeouts are never waived. Every other isolation, source-pin,
version-floor and CUDA gate must still PASS. Overall admission is explicitly
`PASS_WITH_APPROVED_DEPENDENCY_EXCEPTIONS`, **not** raw dependency PASS. The
qualification parent passes the same policy to the RTX worker, which rechecks it.
Neither admission nor imports authorize license acceptance or prove Sim startup,
physics, RGB, Instance Segmentation, HDF5 alignment or research utility. Those
remain separate actual-runtime gates; no EULA or startup bypass is provided.
