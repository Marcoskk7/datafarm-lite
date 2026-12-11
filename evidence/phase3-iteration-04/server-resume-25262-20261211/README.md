# Server25262 resume evidence — 2026-12-11

**Phase3 I04 remains INCOMPLETE.** These are exact small copies of existing raw
server results, not newly generated simulator data. See [index.json](index.json)
for source hashes, execution provenance and separate test denominators. Tested
source: `47c0843ed8f4a5893e6cb5de70f5a4404d364d78`.

- Quality/HDF5 software suite: 283 passed, 0 failed, 0 skipped (99.68s).
- Native/camera software first attempt: 158 passed, 183 skipped (missing media tools).
- After project-private ffmpeg/ffprobe closure: 341 passed, 0 failed, 0 skipped (345.71s).
  These are separate attempts/suites, not additive coverage or complete task runs.
- Actual Native production: prerequisite failure, exit2, no run.json; verify NOT EXECUTED.
- Vulkan enumeration: child exit1, ERROR_INCOMPATIBLE_DRIVER. Composite shell exit0
  is not graphics success. CPU OSMesa RGB does not establish NVIDIA RTX.
- Strong sandbox: real bwrap mount/namespace permission denial remains BLOCKED.
- Official dependency recheck: raw Sim pins conflict with the fixed Lab requirements;
  documented tested-overrides route is not an approved raw-pip-check waiver.

No global Python/torch/CUDA/driver installation was changed. Tools were extracted
into a project-private sysroot. Full assets, package archives and generated test
media remain outside Git. Historical failure logs are preserved, not overwritten.

Original external evidence (including all60SSHreceipts, full environment inventory,
package manifest and official fetched metadata):
`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality/server-resume-25262-20261211/`.
Server originals: `/opt/data/private/datafarm-i04-resume-20261211/evidence/`.

Independent review01 is bounded to ssh001..039 and does not certify later test03,
Vulkan enumeration or remote payload closure. See later supplemental review if present.
Only simulation-synthetic data can be produced; no real-ready claim is made.

## Minimal rerun after deployment repair

Do not repeat actual production while its L3 prerequisite still fails. These
commands operate on the existing new-server checkout; they neither install nor
change global packages. The CPU regression is not a substitute for Isaac acceptance.

```bash
R=/opt/data/private/datafarm-i04-resume-20261211
P="$R/environment/cpu-venv/bin/python"
cd "$R/checkout"
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export PATH="$R/environment/cpu-venv/bin:$R/environment/sysroot/usr/bin:/opt/data/private/fyp-agent-validation-20261116/bwrap-package/usr/bin:$PATH"
export LD_LIBRARY_PATH="$R/environment/sysroot/usr/lib/x86_64-linux-gnu:$R/environment/sysroot/usr/lib/x86_64-linux-gnu/pulseaudio:$R/environment/sysroot/usr/lib/x86_64-linux-gnu/blas:$R/environment/sysroot/usr/lib/x86_64-linux-gnu/lapack${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
# Check each exit separately. Do not infer success from a composite shell exit.
"$P" -m pip check  # CPU-only environment
bwrap --die-with-parent --unshare-all --ro-bind / / --proc /proc --dev /dev /bin/true
vulkaninfo --summary  # Must enumerate the intended NVIDIA GPU, not just a CPU device.
PYTHONPATH="$R/checkout/src:$R/checkout/tests" MUJOCO_GL=osmesa PYOPENGL_PLATFORM=osmesa \
  "$P" -B -m pytest -q -p no:cacheprovider \
  tests/test_camera_decoupling.py tests/test_camera_transform_contract.py \
  tests/test_hdf5_native_online.py tests/test_reproduction_runner.py
```

After actual sandbox/native readiness repair, choose a **new** output directory:

```bash
RESTORED=/opt/data/private/datafarm-hostb-recovery-20261209-2109/.restored-native.restore-bb10870458c382cc
OUT=/absolute/path/to/new-native-run
"$P" tools/reproduction.py preflight --profile native-mujoco --level 3 \
  --restored "$RESTORED" --output "$OUT.preflight.json"
# Inspect explicit PASS first. Preserve the old failed native-reproduction-01.
"$P" tools/reproduction.py native --restored "$RESTORED" --output "$OUT"
# Only verify an actually completed run with run.json:
"$P" tools/reproduction.py verify --run "$OUT" --output "$OUT.verify.json"
```

Native production remains its original fixed infrastructure scope; it does not
prove full AIRBOT grasp or Isaac GPU/RTX/online RGB. For actual Isaac qualification,
first supply an independently passing full environment readiness receipt, then
use the source-bound runner described in docs/phase3/iteration-04/05-isaac-lab-e2e.md.
The CPU venv above is deliberately not advertised as a complete Isaac environment.

## Supplemental independent review02

[Review02](independent-server-evidence-review-02/report.md): ACCEPT for its finite
selected test03/PID/Vulkan/new matrix scope. Original pytest exit is UNKNOWN;
complete341-case JUnit/log, not a made-up exit0, supports the test result. The
reviewer did not independently rehash server payloads or certify full runtime.
It did not verify WSL context or detailed CI counts in the final narrowed scope;
those parent-owned original receipts are attached separately. Review01 remains
unchanged. This package's -text/-diff Git attributes follow existing raw-evidence
folders: preserve hashes and original CRLF/trailing whitespace, not hide a test
failure. JSON/Markdown remain readable with ordinary file tools.
