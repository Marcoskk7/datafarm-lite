# Iteration 04 — Environment isolation and exact Isaac compatibility

## Scope and evidence boundary

This workstream produces a **read-only audit tool, CPU tests, official metadata snapshots,
and preparation instructions**, not an installed or GPU-qualified simulator. It does not
connect to the server, install packages, change NVIDIA drivers/CUDA/system libraries, or
modify global Python. Main execution owns server access, installation and dynamic tests.

`tools/isaac_environment_audit.py` requires only Python 3.10+ and the standard library.
Its `audit` mode records inventory; **INVENTORY RECORDED is not a compatibility PASS**.
`verify` checks an explicit independent venv, package origins, exact versions, pip conflicts
and, only with `--probe-torch`, actual tiny CUDA tensor kernels. Even a verification PASS
has **standalone Isaac startup, Isaac GPU qualification, RTX rendering and episode E2E
NOT EXECUTED**. These must have separate process logs and actual output evidence.

## Official exact version findings (retrieved 2026-12-10 UTC)

The repository's actual default is Isaac Lab **3.0.0**, Isaac Sim **6.2**, and
`newton_mjwarp` (`docs/ir/scene-graph.md`, `docs/ir/episode.md`,
`docs/reproduction/08-backend-compatibility.md`; not an inferred global torch version).

| Fact | Exact official evidence |
|---|---|
| Source release | [v3.0.0 VERSION](https://raw.githubusercontent.com/isaac-sim/IsaacLab/v3.0.0/VERSION) contains `3.0.0` |
| Source commit | [official tag reference](https://api.github.com/repos/isaac-sim/IsaacLab/git/ref/tags/v3.0.0) resolves to commit **`e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4`** |
| Root Python | [root pyproject.toml](https://raw.githubusercontent.com/isaac-sim/IsaacLab/v3.0.0/pyproject.toml): `>=3.12,<3.13` |
| Root torch stack | `torch==2.11.0`, `torchvision==0.26.0`; `[tool.uv.sources]` selects official **cu130** index for both |
| Root physics | `newton[sim]==1.6.1`, `warp-lang==1.17.0`; overrides `mujoco~=3.12.0`, `mujoco-warp~=3.12.0` |
| Full Sim extra | `isaacsim[all,extscache]==6.2.0.0` |
| USD provider | `usd-exchange==3.0.1`; official root overrides older Sim importer pins; do not co-install conflicting complete `pxr` providers |
| Component distribution | [source/isaaclab/pyproject.toml](https://raw.githubusercontent.com/isaac-sim/IsaacLab/v3.0.0/source/isaaclab/pyproject.toml) declares **`isaaclab=28.0.0`**, dependencies empty (root centralizes them). This is not source release 28 and not a reason to change IR version 3.0.0 |
| Newton component | [source/isaaclab_newton/pyproject.toml](https://raw.githubusercontent.com/isaac-sim/IsaacLab/v3.0.0/source/isaaclab_newton/pyproject.toml) declares `9.1.4`; not Newton engine 9.1.4 |
| Exact lock | [v3.0.0 uv.lock](https://raw.githubusercontent.com/isaac-sim/IsaacLab/v3.0.0/uv.lock) is available; preserve it with the root overrides/index configuration |
| Linux ABI | [Sim 6.2 Python installation](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/install_python.html): Python **3.12**, GLIBC **>=2.35** |
| Available Sim package | [NVIDIA package index](https://pypi.nvidia.com/isaacsim/) contains `isaacsim-6.2.0.0-cp312-none-manylinux_2_35_x86_64.whl`; its downloaded `.whl.metadata` has `Requires-Python: ==3.12.*` |
| Sim torch choices | Same Sim installation page lists torch **2.11.0** for cu128 and cu130. Lab v3 root selects **cu130**, so do not substitute cu128 silently |
| Lab CUDA driver | [v3.0.0 installation](https://isaac-sim.github.io/IsaacLab/v3.0.0/source/isaaclab/installation.html): Linux **>=580.65.06**, Windows >=580.88; CUDA 13 default requires compute capability >=7.5 |
| CUDA GA driver | [CUDA 13.0 release notes](https://docs.nvidia.com/cuda/archive/13.0.0/cuda-toolkit-release-notes/index.html): corresponding Linux driver >=580.65.06 |
| Sim tested driver | [Sim 6.2 requirements](https://docs.isaacsim.omniverse.nvidia.com/6.2.0/installation/requirements.html) lists Linux **595.58.03**, Windows 595.97; footnote says these are **tested** versions, not proof that every older version fails |
| Sim x86 workstation | Same requirements page: Ubuntu 22.04/24.04 or Windows 11, minimum 4 cores, **32GB RAM**, **50GB SSD**, RTX GPU with RT cores and **16GB VRAM**. A100/H100 without RT cores are unsupported for this RTX route |

### Installation recommendation, not an installation result

Use the pinned **v3.0.0 root workspace plus its uv.lock**, not a standalone component-only
editable install. Its uv overrides deliberately reconcile newer torch/Newton/USD requirements
with older exact transitive Sim pins (including fsspec, packaging and urllib3). Retain those
upstream declarations and record the actual resolver output. A simplistic hand-written pip
list is not equivalent to the official workspace. `pip check` must still pass after resolution;
if it does not, retain the conflict and report it rather than patching global packages.
Select the full `isaacsim` extra for the required Kit/RTX pipeline. A kitless Newton launch
cannot prove that Sim/RTX, cameras, nonempty RGB or full episodes work.

No speculative upgrade/downgrade is recommended. Main may execute the official workspace
workflow within its authorized independent environment. No command in this workstream
installs or changes packages. Any installer must explicitly target the project venv (not
Conda base/system Python), retain all command logs and record the archive and extracted
source hashes. Do not claim a Git HEAD for a source archive lacking `.git`; bind the archive
to the official commit via independently verified download/content provenance instead.
The audit now supports the strict archive binding below; the Git path still requires a real clean checkout.

### Server applicability: externally reported, not independently audited here

Main/user reported Ubuntu 22.04.3, kernel 5.4, RTX 5090 32GB / sm120,
driver **580.95.05**, 503GiB RAM and 457GB free overlay. Main separately reported
`raw-audit01` completed and an isolated `/root/datafarm-i04/venv` with Python **3.12.12**.
Those are execution handoff facts, not this workstream's server measurements. Their raw
reports must be cited by main for acceptance. SSH authentication was repaired by main;
this workstream neither used the socket nor accessed credentials.

- Python 3.10.12 in the base image does **not** meet the project requirement.
- Reported independent Python 3.12.12 meets the Python version range; origins and isolation
  still require the verification report.
- Driver 580.95.05 exceeds Lab/CUDA13's Linux floor 580.65.06, but is below Sim's listed
  tested 595.58.03: **unqualified driver/RTX risk, not permission to change the driver**.
  Real startup, native GPU execution and nonempty RTX output must decide the measured result.
- RTX 5090 has RT cores and reported VRAM exceeds the workstation minimum; this is not
  a startup PASS. Verify the actual torch wheel/kernel on sm120 and actual camera workload.
- Ubuntu release alone does not measure GLIBC. Record `ldd --version` independently.
- `/opt/conda` exists: audit `/opt/conda/bin/python` separately, without activating or changing
  it. Do not infer its Python/torch version from system Python.
- Keep `/usr/local/cuda-12.1` and native driver libraries. Toolkit version, driver's supported
  CUDA level, torch's compiled CUDA and loaded CUDA runtime are different observations.
  Absence of nvcc does not mean torch CUDA cannot work; nvcc 12.1 does not force torch cu121.

## Snapshot provenance and availability

All official bytes and metadata live under:

`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality/environment/official-metadata/`

`manifest-initial.json`, `manifest-followup.json`, `manifest-tag-powershell.json` and
`manifest-lock-and-wheel.json` record URL, UTC retrieval time, status, local path, byte count
where available and SHA-256. `manifest-combined.json` consolidates and rechecks saved bytes.
HTML text extracts are derivatives, not the authoritative source bytes.

Important hashes (SHA-256 of saved official content):

- root pyproject: `5123089f1bbf3afb916140915e4ae36fa0952665da55b693cdce7242acf35f7c`
- component pyproject: `f1e10edb6bce4ae7ac4f2191ebda8c58783c8dc2053ac119e9362517f955dd03`
- official tag JSON: `66eba78029ec3a02df030bac00b7224bc1bfa078498d51a65dec82c5b495e108`
- Sim requirements HTML: `75f91a96cf6c05db67206bb1ddfc0a240240c9796467301dee3f020c0cddf43b`
- CUDA13 release HTML: `53ebffad0e6943170d93bbcddf688a6bdfd32fea4365f018f4668a907c87f466`

Failed initial requests remain recorded: obsolete setup/extension paths returned 404,
installation RST initially returned 503, and Python HTTPS to GitHub tag/release failed
certificate validation. TLS was not disabled; the tag was subsequently fetched using
PowerShell HTTPS with certificate validation enabled. Current official installation/source
and root metadata succeeded. A page-moved stub is not compatibility evidence.

## Audit commands for the authorized execution host

Run locally **on the intended host**; the tool has no SSH/credential interface. Use a new
attempt output directory, never overwrite a partial or completed report.

```bash
python3 tools/isaac_environment_audit.py audit \
  --output "$EVIDENCE/raw-audit-next" \
  --python /usr/bin/python3 \
  --python /opt/conda/bin/python \
  --conda /opt/conda/bin/conda \
  --nvcc /usr/local/cuda-12.1/bin/nvcc \
  --disk-path /root/datafarm-i04 --timeout 30
```

After main has installed and isolated the project (do not repeat installation):

```bash
env -u PYTHONPATH -u PYTHONHOME -u PYTHONUSERBASE \
    -u PIP_USER -u PIP_TARGET -u PIP_PREFIX -u CONDA_PREFIX -u CONDA_DEFAULT_ENV \
    PYTHONNOUSERSITE=1 VIRTUAL_ENV=/root/datafarm-i04/venv \
    /root/datafarm-i04/venv/bin/python tools/isaac_environment_audit.py verify \
      --python /root/datafarm-i04/venv/bin/python \
      --expected-venv /root/datafarm-i04/venv \
      --output "$EVIDENCE/verification-next" --probe-torch \
      --base-python /usr/bin/python3 --base-python /opt/conda/bin/python \
      --allow-source-root "$PINNED_LAB_SOURCE" \
      --metadata-manifest "$OFFICIAL_METADATA_MANIFEST" --timeout 60
```

For an actual clean pinned Git checkout, use `--lab-source "$PINNED_LAB_SOURCE"`.
For the official downloaded exact-commit archive, provide **all three**:

```bash
--lab-source "$PINNED_LAB_SOURCE" \
--lab-archive /root/datafarm-i04/environment/isaaclab-local-transfer-01.tar.gz \
--lab-archive-receipt /root/datafarm-i04/environment/isaaclab-local-transfer-01.tar.gz.json
```

No source-root allowance ever waives torch origin. Naming a directory e3f7 or setting a
`ready`, `downloaded`, `verified` boolean cannot establish this pin.

### What is recorded and what remains unknown

- OS/kernel/CPU/RAM/disks; targeted NVIDIA name/driver/memory/compute capability queries;
  driver CUDA-level version output; explicit nvcc toolkit; Python/venv/Conda/uv/pip origins.
- Only selected Python/native-library environment variables, **never the full environment**.
  `LD_LIBRARY_PATH`, `LD_PRELOAD` and CUDA locations are preserved process-locally, not blindly
  cleared. These preserved library settings are not automatically certified safe.
- Python site/sys.path, user-site enablement, distribution locations and `.pth` hashes;
  system/Conda distributions only through explicitly provided base interpreters.
- Optional torch.__file__, torch version/compiled CUDA, CUDA availability/architecture list,
  each GPU's memory/capability, a measured CUDA tensor kernel; Linux loaded CUDA libraries
  and cudart API runtime version when available. These are not simulator execution.
- Each command's argv (sanitized), UTC time, duration, finite timeout, status, return code,
  bounded stdout/stderr files and hashes; Python probe and tool source hashes.
  Commands use `shell=False`. Failed, missing and timed-out probes remain distinct.
- Secrets in outputs are redacted at capture; hashes bind the **saved sanitized bytes**, not
  an unsaved secret-bearing original. Output truncation is explicit; never count a truncated
  or failed pip check as an independence proof. This is defense-in-depth, not a guarantee
  that arbitrary malicious package output contains no secret.

`environment-lock.txt` is an observed `pip freeze --all` snapshot, **not** an upstream uv
lock, install log, wheel digest lock or proof of reproducible source origins. Missing/failed
freeze produces no successful lock claim. `environment-verification.json` records exact
failures or incomplete checks; it cannot turn missing startup evidence into success.

## Preparation artifact and acceptance

`environment/prepare-isolated-environment.sh` is a **NOT EXECUTED** preparation/check recipe.
It creates no environment by default and does not install any package; existing project venvs
are preserved. It retains global torch/CUDA/driver/native-library state and clears only
Python contamination process-locally. The authorized execution host must review it before use.

CPU-only tests are `tests/test_isaac_environment_audit.py`. They exercise finite subprocess
bounds, missing tools/errors, hashes, credential redaction, path contamination, exact
version checks and CLI/report semantics. Test work files/cache/logs are directed to the E
runtime environment directory. Their pass is software evidence only. The actual test count,
command and exit code are in `environment/logs/cpu-tests-final.*` and the final workstream receipt.
No Isaac, GPU, server installation or global package modification is performed by these tests.

The prescribed expanded-context CLI cannot run on Windows because its orchestration imports
`fcntl`. This workstream used the repository's actual `datafarm.instructions.write_context`
function directly; `environment/instruction-context/receipt.json` records loaded files/hash.
No Linux runtime or private files were probed to work around that issue.

## Scoped software results

Original CPU suite: **43 passed**, no skips, on the local Windows Python 3.12 interpreter.
This includes real subprocess success/failure/timeout/redaction and isolated Python inventory;
all GPU/Conda/system command paths in report fixtures are stubbed. Earlier test failures
(Windows test-file decoding and platform-specific driver-floor semantics) remain in logs;
the final fixes use explicit UTF-8 and distinct official Linux/Windows driver floors.
No broad repository suite, Isaac GPU, standalone startup, RTX or end-to-end episode test
was executed by this workstream. Main's server audit is separate evidence.

The audit does not pretend archives are Git checkouts; it verifies their separate full-tree provenance and does not
install missing pip, and does not infer unknown hardware/driver status from package versions.
Selected-variable sanitization is not a sandbox against malicious installed `.pth` code;
only run the audit against an authorized trusted interpreter/environment. `-I` blocks
ambient Python user paths, not arbitrary native loader behavior. CUDA cache writes from an
explicit torch probe are confined by the child cache setting to the attempt output directory.

## Added bounded archive/source pin verification (2026-12-11)

**Trusted task provenance:** main supplied the successful official exact-commit codeload
download and the executing workstream independently rehashed its local bytes. No download
was repeated and no server connection was made. The production audit pins:

- URL: `https://codeload.github.com/isaac-sim/IsaacLab/tar.gz/e3f7d9ff1f5d7f8280de3ece9000b7117f66bcf4`
- SHA-256: `3c85f8a2914bd0e8ef75cd7c4a739e5f6546a055f6c8b9e12e19bd4c9811a508`
- compressed size: **28,822,389 bytes**.
- local download JSON: `environment/isaaclab-local-transfer-01.tar.gz.json`; exact URL/hash/size
  and ordered timezone-aware acquisition times must match. Its status/bools are ignored.

The tool streams and rehashes the archive, validates the single exact-commit root, rejects
traversal/drive/backslash aliases, duplicate paths, hardlinks/devices/FIFOs and unsafe symlink
targets. It compares the complete canonical extracted directory against **every official
entry**: files by byte count/SHA-256, directories by type, symbolic links by literal target;
POSIX also checks executable bits. Missing, changed, type-changed and extra entries fail.
VERSION, root pyproject, uv.lock and component metadata must be present. The local actual
archive contains 4,553 files, 847 directories including its container root, and 25 symlinks.
Windows cannot certify POSIX executable permissions; that limit is explicit.

Finite timeout (same command budget, <=300 seconds), 1GiB expanded-byte cap and 20,000-entry
cap bound this operation. The tool never extracts or downloads. It rechecks the archive and
receipt after traversal, and checks file identity/size/mtime during hashing (POSIX also ctime).
This is a bounded snapshot, not a sandbox or guarantee against concurrent hostile source
changes after verification; freeze the source for the actual runner and retain the binding.

### Generated installation artifacts: exact opt-in only

`uv sync` may create `.venv`, component `.egg-info`, and Python `__pycache__` directories.
These are **not ignored by default**. Keep them outside the pinned source tree where possible.
If unavoidable, enumerate each exact relative directory explicitly, for example:

```bash
--lab-generated-root source/isaaclab/isaaclab.egg-info \
--lab-generated-root source/isaaclab/isaaclab/__pycache__
```

Only use paths actually observed for this installation; the examples do not authorize a
blanket exception. Each excluded root must be a real directory, not a file/symlink, with an
official directory parent, and must not overlap/contain any official source entry. Glob
strings do not expand; `source`, an official code file, or an unsafe parent escape fails.
Requested roots and actually observed exclusions are recorded in the binding. Other new
files fail, and an edited official source file still fails despite generated-root allowances.
Do not use exclusions to hide code patches, replace official pyproject/uv.lock, or inherit
global site-packages. Change installation layout or report conflicts instead.

### Readiness compatibility and evidence

Archive verification writes `lab-archive-source-binding.json` and emits **one**
`lab_source_pin` check with `actual_commit`, `actual_release`, archive/tree SHA, method,
compared entry count and hash-bound evidence path. No synthetic `.git` is created.
`tools/isaac_lab_qualification.py` was **read only**: its readiness requires report mode
`verify`, status PASS, exactly one official commit/release pin and all checks PASS.
The CPU test compiles only that actual pure readiness function (no heavyweight module/GPU
imports) and verifies it accepts the produced synthetic passing archive verification report.
The runner was not modified. Direct Boyle messaging could not be completed because chat
listing rejected the host tool schema; this is reported, not claimed as coordination success.

The full software suite after the addition is **70 CPU-only tests**; final actual test
result/invocation/hash is recorded in `environment/logs/cpu-tests-archive-final.*` and
`environment/archive-pin-workstream-receipt.json`. Failures from earlier attempts are
retained. Actual installed server source-tree verification, GPU, standalone startup, RTX
and Episode E2E remain main's responsibility and **NOT EXECUTED by this workstream**.

## Editable namespace hook false-positive repair (2026-12-11)

Main's actual `environment/environment-verification-01.json` recorded four setuptools
PEP660 namespace placeholders as effective_sys_path failures, although source-tree,
distribution origins and actual torch CUDA kernel checks had passed. The repair is **not**
a textual whitelist for `__editable__` strings and does not change any installed package.

The isolated Python probe now records only already-loaded finder modules whose exact
PATH_PLACEHOLDER occurs in sys.path. It binds the module file/spec origin/source SHA,
the actual registered bound namespace hook/code filename, literal MAPPING/NAMESPACES,
and exact hash-bound `.pth` activation. Validation independently reads those files on
the execution host, checks their venv-contained origins and source hashes, parses mapping
literals without importing/execing the finder, verifies the generated namespace hook
selection body, and requires **every mapping path to be an existing directory under an
explicit `--allow-source-root`**. Duplicate, external, missing, malformed or mutated
module/hook/.pth/mapping evidence fails. The new `editable_finder_source_binding` check
makes that provenance inspectable. Old reports without this evidence do not receive a
retroactive PASS. Exact source pin and pip checks remain separate requirements.

CPU positive/negative tests cover the real-venv finder fixture, fake placeholder strings,
external modules/spec origins/hooks, hash changes, malicious `.pth` and hook code, external
package/namespace mappings, absent source roots and duplicate finders. A read-only actual
server inspection using the new probe confirmed all four loaded finder bindings and the
corrected effective_sys_path PASS; it did **not** import torch or launch Isaac.
Evidence: `logs/editable-finder-actual-check-02.stdout.txt` and source-bound test receipt.

### Real pip conflicts are NOT waived

The original verification report remains unchanged and FAIL. Main reported six genuine
conflicts: NumPy 2.5.1 versus numba <2.5, cmeel <2.4 and Sim ==2.3.1; fsspec versus Sim's
2026.2 pin and official >=2026.6 override; urllib3 versus Sim's 2.7 pin and official >=2.8
security floor; missing onnxruntime-gpu 1.26. This audit repair neither changes dependency
versions nor edits package metadata, fabricates pip results or downgrades the official
security floor. Overall verification remains FAIL while real pip check fails, even if
editable source origins and GPU tensors pass. Simulator/RTX readiness is separate.

The prior archived audit SHA `87f4b71b...d459aa9` remains bound to earlier server snapshots;
this explicitly authorized repair creates a new source hash. Do not overwrite historical
verification reports or claim their source hash is unchanged. Main must stage the revised
script and produce a new verification attempt, with exact explicit source roots.

### Resume 2026-12-11 — fresh environment/access check, not a readiness pass

New evidence root: `R/resume-20261211-02` (R is the original I04 runtime directory).
Windows and WSL SSH both timed out to the specified server. A further Windows check
also exited255; no remote command ran. Current server GPU/graphics/sandbox state is
**UNKNOWN / inaccessible**, not revalidated from the earlier startup snapshots.

Local WSL has RTX4060 Laptop/8188MiB, driver617.71, Python3.12.3/Native MuJoCo3.12.0.
That8GiB GPU does not meet the earlier observed Isaac6.2 minimum10GiB, and local
Native results cannot qualify G1/G4. The existing isolated Windows Isaac environment's
metadata probe also returned `No module named pip`; that is not a successful pip check.
No global PyTorch/CUDA/library mutation or new unsupported local RTX run was made.

Fresh official dependency recheck made18 successful TLS-verified requests. Official
NVIDIA/PyPI6.2 publications still expose only6.2.0.0 for the checked packages. Raw
METADATA retains `fsspec==2026.2.0` versus floor>=2026.6.0 and
`urllib3==2.7.0` versus floor>=2.8.0: no satisfiable intersection was found. No
installation, metadata patch, downgrade or server pip check was performed. Receipt
`dependency-recheck-01/receipt.json` SHA256
`bd6d7904386669a8ddd1bd1152689cdfb5a11d86f088498182919f4009e05f0e`.
Earlier graphics-ICD/Vulkan and bwrap EPERM failures remain historical evidence,
not fresh proof of their current state. G1 remains unpassed; G4 NOT EXECUTED.

Minimum access recheck on an authorized network (contains no credential):

```bash
ssh -p 25513 -o ConnectTimeout=10 root@10.1.3.100 'uname -a; nvidia-smi'
```

After access recovery, independently rerun environment/source/pip/GPU/graphics/strong
sandbox readiness before any formal Episode. Do not weaken readiness or silently
substitute Native/PRoot; a corrected official compatible dependency publication or
an explicit revised compatibility decision is needed for the disjoint pinned floors.

## New instance25262 — actual recovery audit, 2026-12-11

The user's later SSH endpoint `root@10.1.3.100:25262` supersedes the earlier
server-unavailable deferral and old endpoint25513 for this recovery. Earlier
measurements remain historical; they do not describe the new instance.

Actual inventory: Ubuntu22.04.3, GLIBC2.35, kernel5.4.0-100, RTX5090
32607MiB, driver580.95.05, 503GiB RAM and about455GiB free overlay. System
Python3.10.12 and Conda Python3.10.14/torch2.3cu121 are unchanged. The old
`/root/datafarm-i04` is absent. New persistent project:
`/opt/data/private/datafarm-i04-resume-20261211`.

`checkout/` was restored from a full Git bundle: clean47c0843 HEAD and baseline
ancestry checked. The earlier `source/` archive contains Windows newline variants;
content-equivalence is not byte-exact HEAD. Official Lab3.0.0 source binding passes
5424 entries at e3f7d9f, archive SHA256
`3c85f8a2914bd0e8ef75cd7c4a739e5f6546a055f6c8b9e12e19bd4c9811a508`.
This is source identity, not simulator startup.

Independent `environment/cpu-venv/` Python3.12.3 has no system/user-site/global torch
inheritance; CPU-only pip check passes. **Full Isaac pip check, torch CUDA/GPU and
Isaac/RTX readiness have not passed.** Git/OSMesa/ffmpeg/Vulkan tools were only
extracted into `environment/sysroot/`, not globally installed ;171 deb files,
131927108 bytes, separately hashed. No base-image torch/CUDA/driver upgrade/uninstall.

Three actual external blockers remain:

1. bwrap0.6.1: `Failed to make / slave: Permission denied`; mount namespace EPERM
   and worker `SCENE_EXPERT_ISOLATION_UNAVAILABLE`. User namespace alone is not the
   required sandbox. Seccomp0, docker-default(enforce), missing CAP_SYS_ADMIN are
   observations; AppArmor/runtime policy is a direction, not a proved sole cause.
   No PRoot substitution or privilege bypass was performed.
2. Project Vulkan loader: `vulkaninfo --summary` child exit1,
   `vkCreateInstance ERROR_INCOMPATIBLE_DRIVER`; no NVIDIA graphics/ICD found in the
   tested locations. libcuda loads and CPU OSMesa64x64 RGB is nonzero, neither proves RTX.
   Host/deployment needs correct NVIDIA graphics+utility+compute mounts/ICD.
3. Fresh official metadata recheck preserves the conflict:
   Sim core fsspec==2026.2.0 versus Lab override>=2026.6.0;
   Sim kernel urllib3==2.7.0 versus Lab direct/override>=2.8.0.
   **Torch raw metadata requires fsspec>=0.8.5**, not>=2026.6.0. The latter floor is
   from the fixed Lab workspace. Official tested-overrides is documented, but resolver
   success is not raw pip check success. No compatibility-policy change is approved,
   no dist-info was edited, and no version downgrade was made.

See [new evidence](../../../evidence/phase3-iteration-04/server-resume-25262-20261211/README.md),
[official independent recheck](../../../evidence/phase3-iteration-04/server-resume-25262-20261211/official-metadata-recheck/report.md).
Recover host graphics/sandbox readiness and corrected publication or explicit policy
before retrying full Isaac. Repeating the same large installation is not a fix.


## Current PRoot selection and verified runtime — 2026-12-11

The latest direct human correction selects **PRoot instead of bwrap for the current
scene-expert execution**. Earlier NOT SELECTED/bwrap-only blockers are historical;
no longer require bwrap repair as the only route. No implicit fallback or Codex
sandbox change. Existing explicit `expert_runtime` routing is used; no Harness rewrite.

Server47c0843: private PRoot5.1.0/Python3.12.3/nonroot65534 runtime;
actual IPC04 **8/8 PASS,exit0** (module/class host-stub IPC plus qualified negative
and host-integrity checks); existing PRoot regression **31passed,0skipped,9.25s,exit0**.
Independent review01 ACCEPTS those finite claims, without independent runtime replay.
Original false-FAIL probes and actual early setup failures remain retained.

Runtime is **weak isolation**: security_boundary/readonly_enforced/network_isolated/
pid_isolated=false. Host retains simulator/Judge/store; no secret containment or
bwrap-equivalence claim. Snapshot mutation is detected, not prevented. Private
libtalloc and copied Python resolve loading/nonroot access, without modifying old
0700 directories or global Python/torch/CUDA/driver. Tests are not physical episodes.

Current remaining blockers: NVIDIA graphics/ICD/Vulkan failure and unwaived raw
Isaac Lab/Sim dependency conflicts. Full G1/G4 remain BLOCKED, real Isaac C/Q,
Episode/RGB/IDs/quality/HDF5/readback NOT EXECUTED. The existing qualification runner
already forwards explicit `expert_runtime`; independent readiness is still required.
Old `reproduction.py native` bwrap-only L3 failure is separate and remains FAIL;
verify NOT EXECUTED. No merge/tag/freeze/Phase4/training.

[Raw runtime evidence, hashes, independent review and minimal rerun](../../../evidence/phase3-iteration-04/proot-runtime-20261211/README.md).
Tested server HEAD47c0843, not documentation HEADb692490; src/tools/tests are identical.


## Private graphics recovery and current CI — 2026-12-11

New actual server evidence supersedes the earlier limited graphics-absence claim:
exact580.95.05 files exist under persistent private storage. ExplicitGLXICD fails;
with the same full driver/library path, functional driver-selection change to EGL
ICD makes Vulkan enumerate RTX5090,exit0 (diagnostic verbosity/output also differ).
Saved private config repeat PASS. StandaloneNVIDIAEGL1.5/GL4.6pbuffer renders/reads
exact32×32RGBAred pixels,exit0; separate review decodes every pixel and hashes.
**This is not IsaacRTX, Vulkan-rendered pixels, raytracing or physical execution.**
Original loader/type failures and report-before-corrections retained. Scoped old
runtime metadata/interpreter checks mean currentIsaacclosure NOT QUALIFIED, not
comprehensivepackageabsence. Optionalsymbolmessages are not provedrootcause.

Tested server47c0843; local96ee524src/tools/tests identical. Both96ee524 fullCI
SUCCESS: push48784274678=2900passed/35skipped/161subtests/662.61s;
PR48784282266=2934passed/36skipped/161subtests/709.63s. Different trees, skips notPASS,
no added denominator. This documentation commit has separate pendingCI.

PRootremains selectedweakruntime, not bwrap-only. CurrentVulkan/EGLprivatepathPASS;
fullG1/G4stillBLOCKED by unwaivedstrictRawDependencyConflict and unqualifiedcurrent
Isaacruntime. C1–C6/Q1–Q8/Episode/RGB/IDs/quality/HDF5NOTEXECUTED. No globalpackages,
newGPUallocation/physicalcapture/API/training. No liveownedcanary, SSHclosed.
No merge/tag/freeze/Phase4. [New raw evidence/review/rerun](../../../evidence/phase3-iteration-04/graphics-egl-recovery-20261211/README.md).


## Explicit PRoot Native CLI repair — 2026-12-11

The current user-selected runtime is PRoot, not bwrap. Previously
`reproduction.py native` still hard-coded bwrap in L2/L3 preflight, deployment and
independent readback, despite the scene expert already supporting explicit PRoot.
This software repair adds `--expert-runtime <JSON>` to preflight/native. No flag
retains the historical bwrap path. Invalid or unavailable selection never falls
back. New runs pin runtime config, executable/Python/source hashes and a scoped
stdlib/libpython manifest; mismatched resume rejects before L3 execution. The
independent audit checks exact command/interpreter, weak Broker metadata, Episode
runtime, dependency manifest and the execution Git source. L4 additionally checks
that its proof belongs to the same runtime/resource closure.

Directory symlinks and special runtime files are rejected; file symlink aliases
and targets are recorded. **All executable bytecode is hashed**, including caches:
`-B` prevents writing but does not prevent loading existing `.pyc`. An external
cache change invalidates identity; provision a dedicated immutable guest stdlib.
This scoped manifest is not an immutable transitive OS-library closure or strong
isolation. Dependency hashes are checked at L3 and recording boundaries, not every
physics/control step; transient restored mutations are not universally detected.

Robot/Task/Scene/controller/limits/frozen Judge/asset data remain unchanged. PRoot
is explicitly weak (`security_boundary=false`), not hidden-Judge secrecy. This
repair does not waive strict Isaac dependencies or substitute Native smoke for
Isaac C/Q/full Episode/RGB/quality/HDF5 qualification. Old failed attempts remain
unchanged. The [portable Native commands](../README.md#explicit-proot-selection)
show the explicit selection for both preflight and native. Runtime test results,
server reproduction and final CI are reported separately once executed; earlier
CI is not evidence for this new source.
