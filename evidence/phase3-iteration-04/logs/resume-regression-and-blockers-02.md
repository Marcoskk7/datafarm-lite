# Iteration04 resume: fixed-source regression and infrastructure revalidation

## Scope

The source checkout began clean at `1e83fde575b6340b0ca60577dcf883ff12a4971d`, with code commit `ad84e22dbf2217f89990b559992643ba62c5be20` and approved parent `2408e609d743da3731986206266a1d1ca2d9b129`. The full original goal was re-read. No change to the Phase3 baseline/main, original Episodes/HDF5, simulator parameters, evaluation criteria or robot controller was made.

## Completed old job

Session10139 is terminal, exit1. Its original 99-case execution: **93 passed, 1 failed, 5 errors / 6907.90s**. `test_unknown_task_and_input_mutation` reports `source changed while creating snapshot`. Five `test_pipeline_phases` cases fail setup when `pipeline_agent prepare` exits2; the JUnit does not expose all their stderr, so they cannot all be assigned the same exact cause from this log alone. Original logs/XML are preserved. Its recorded running checkpoint has now been corrected to completed-with-failures.

## Fresh Linux fixed-source checks

A first Windows `git archive` converted some text to CRLF because of global `core.autocrlf=true`. The six old failing/error cases passed6/6 in6.87s; the same four files passed99/99 in50.99s. These are **new environment runs, not byte-exact Git blob verification**. `make lint/audit` failed127 because WSL lacks make. That failure is preserved, not claimed PASS.

A fresh archive was produced with an explicit per-command setting:

```powershell
git -c core.autocrlf=false archive --format=tar --output="<R>/runtime/regression-source-1e83fde-exact.tar" 1e83fde575b6340b0ca60577dcf883ff12a4971d
```

SHA256: `0ebef8714a26cc9b5bb95a182e87f228e70a2cdad632e2a1bc2c0ca6afc90eb4`.

All988 archived files were checked against actual Git blob bytes and executable modes; Linux extracted files were independently read back and all988 hashes/modes matched. The test-only Linux Git repository preserves the complete archived files, including force-added ignored raw logs. Source root `/home/ubuntu/datafarm-i04-regression-1e83fde-exact` is on the existing WSL ext4 distribution (VHD at D:/WSL/Ubuntu-24.04), not a newly installed C: environment. Tests, tools and PYTHONPATH all point to that source; no global GIT_DIR or WIP Git shim is used. This is a new Linux execution environment; Windows mounted st_mode is not asserted equivalent. No snapshot checker, fixture, failing test or skip was patched.

**Byte-exact four-file result: 99 passed /45.28s**, zero failures/errors/skips. `i04-byte-exact-wide-regression-06.{log,xml}`. This supports that the six prior failures do not reproduce under immutable Linux-native source. It does not prove every old setup error has an identical cause, nor erase the old result.

Because make is unavailable, its exact Makefile recipes were directly executed: standing rules11/0 violations; import contracts7 kept/0 broken (6 declared ignored imports); instruction audit889 files/54 embedded prompts/8 roles/errors[]. These are direct recipe PASS, not `make` installed or `make test lint audit` success.

The complete unfiltered `tests` regression is running as a new attempt: `i04-byte-exact-full-regression-02`. Until its final JUnit and exit are collected, it is NOT COMPLETED and no full-suite PASS is claimed. It uses the same immutable source and existing Python3.12.3 / NumPy2.5.5 / h5py3.16.0 / MuJoCo3.12.0 / pytest9.2.0 environment; CPU and small real Native EGL tests are not Isaac qualification.

## Raw-evidence packaging

79 original evidence files on disk were verified exactly equal to the corresponding Git blobs. A scoped `.gitattributes` entry marks only `evidence/phase3-iteration-04/logs/** -diff` so byte-preserved CRLF/terminal logs are binary evidence rather than whitespace-normalized source. Raw payload bytes were not stripped or modified. Earlier pre-attribute whitespace warnings remain historical failures. The current baseline-to-checkout `git diff --check` exits0 under the declared scoped attributes; this does not retroactively pass the previous check.

## Server access and remaining blockers

Three bounded Windows native SSH attempts to the same authorized endpoint timed out with exit255. No remote command executed, no environment state was inferred from the connection error, and no duplicate GPU job was launched. GitHub `ls-remote` succeeded: main remains `a2c7b1ccd9ca310315cdd077415a38c11e1b0853`, approved Phase3 branch `2408e609d743da3731986206266a1d1ca2d9b129`; the Iteration04 branch was not yet remote.

Previously measured blockers remain **not revalidated remotely**:
1. strict original pip check: isaacsim-core6.2.0.0 fsspec==2026.2.0 versus installed2026.6.0; kernel urllib3==2.7.0 versus installed2.8.0. Official resolver overrides do not change original wheel metadata. No floor downgrade, METADATA edit or gate waiver.
2. bwrap namespace/mount EPERM; no implicit PRoot downgrade.
3. Vulkan driver/ICD not available inside the container; adding generic libGL fixed one load error but RTX RGB/RGBA/IDs remain allzero. No fake ICD, software GPU or driver replacement.

After server connectivity returns, administrator must expose real NVIDIA graphics libraries/ICD via the container runtime (`NVIDIA_DRIVER_CAPABILITIES=compute,utility,graphics` at container creation, preserving authorized GPU identity/image/volumes), and enable the required namespace/mount policy. In-process environment-variable changes cannot perform those host mounts. Use an independently verified official supported dependency repair, or a separately authorized requirement change; current strict gate cannot be silently waived.

Minimal host checks after connectivity is restored:

```bash
/root/datafarm-i04/venv/bin/python -I -B -m pip check
/root/datafarm-i04/bootstrap/tools-02/bin/bwrap --ro-bind / / --proc /proc --dev /dev --unshare-user --unshare-pid /bin/true
env LD_LIBRARY_PATH=/root/datafarm-i04/bootstrap/graphics-01/root/usr/lib/x86_64-linux-gnu XDG_RUNTIME_DIR=/root/datafarm-i04/bootstrap/graphics-01/xdg /root/datafarm-i04/bootstrap/graphics-01/root/usr/bin/vulkaninfo --summary
```

No complete Isaac Episode, qualified RGB/ID capture, Isaac QualityReceipt or admitted Isaac HDF5 exists. C1-C6/Q1-Q8 actual Isaac matrix remains NOT EXECUTED. Phase3 remains INCOMPLETE and is not frozen. All output is simulation-synthetic / not real-ready.
## Independent review

The resumed independent reviewer re-read original logs/manifests and the immutable Linux mirror: snapshot/prepare implementation is unchanged relative to the approved baseline; original failures have no retained per-file manifest delta. The first snapshot failure precedes both commits, so commits themselves are not a demonstrated sole cause. Five setup stderr streams are not fully exposed in original JUnit. Byte-exact988-file/mode/index comparison and99-case rerun were independently confirmed. Original trigger remains bounded/uncertain, and no production patch is justified merely by the old snapshot failure.
