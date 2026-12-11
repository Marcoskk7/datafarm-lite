# Phase3 I04 — server25262 resume, 2026-12-11

This is a new instance audit, not an Isaac acceptance report. Software source pin:
`47c0843ed8f4a5893e6cb5de70f5a4404d364d78`.

## Actual results

- SSH authentication and read-only commands: PASS. Credentials only in interactive authentication.
- Ubuntu22.04.3 /GLIBC2.35 /kernel5.4.0-100 /RTX5090 32607MiB /driver580.95.05.
- Old `/root/datafarm-i04` absent; persistent `/opt/data/private` available.
- Fresh persistent project root `/opt/data/private/datafarm-i04-resume-20261211`.
- Canonical Git bundle cloned to `checkout`, exact HEAD/ancestry/bundle validated, clean.
- Official Lab3.0.0 full extracted source pin PASS:5424 entries, exact archive SHA and tree.
- Restored historical resource closure PASS:340files/73090835bytes. Not online retrieval, not task success.
- Independent CPU venv Python3.12.3; no system-site/user-site/global torch inherited.
- CPU `pip check` PASS; not full Isaac dependency qualification.
- Three source-bound quality/HDF5 suites:283passed/0fail/0skip/99.68s on server.
- Four native/camera suites first attempt:158passed/183skipped/52.10s; skips explicitly due ffmpeg/ffprobe. Not full regression PASS.
- CPU OSMesa tiny native render:64x64x3,uint8,max98; only CPU software render, not RTX.
- Native L3 actual preflight FAIL, actual `reproduction.py native` exit2 before run.json; `verify` NOT EXECUTED.
- Strong isolation FAIL:real bwrap `Failed to make / slave: Permission denied`; namespace mount EPERM. No PRoot downgrade.
- Actual NVIDIA graphics/Vulkan library probes FAIL. libcuda loads; compute driver presence does not establish RTX.
- Current official raw metadata still incompatible with pinned Lab requirements (independent side review). Official tested overrides documented; raw pip-check remains distinct and unwaived.
- Full Isaac/RTX C/Q matrix, full Episode/onlineRGB/HDF5 NOT EXECUTED; Phase4 NOT EXECUTED.
- Runtime/server source unchanged; global Python,torch,CUDA,driver,dpkg installations unchanged. Private sysroot only.

## Reproduction commands

Existing fresh instance project:

```bash
R=/opt/data/private/datafarm-i04-resume-20261211
P="$R/environment/cpu-venv/bin/python"
cd "$R/checkout"
export PYTHONNOUSERSITE=1 PYTHONDONTWRITEBYTECODE=1
export PATH="$R/environment/sysroot/usr/bin:/opt/data/private/fyp-agent-validation-20261116/bwrap-package/usr/bin:$PATH"
export LD_LIBRARY_PATH="$R/environment/sysroot/usr/lib/x86_64-linux-gnu:$R/environment/sysroot/usr/lib/x86_64-linux-gnu/pulseaudio:$R/environment/sysroot/usr/lib/x86_64-linux-gnu/blas:$R/environment/sysroot/usr/lib/x86_64-linux-gnu/lapack${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
"$P" -m pip check
PYTHONPATH="$R/checkout/src:$R/checkout/tests" "$P" -B -m pytest -q -p no:cacheprovider tests/test_observation_quality.py tests/test_quality_hdf5.py tests/test_isaac_qualification_contract.py
# Minimal strong-isolation repro, currently FAIL:
/opt/data/private/fyp-agent-validation-20261116/bwrap-package/usr/bin/bwrap --die-with-parent --unshare-all --ro-bind / / --proc /proc --dev /dev /bin/true
```

Do not repeat native production while L3 fails. After external environment repair,
use NEW output paths for preflight/native; verify only an actual completed run.
No current full-Isaac runner command is runnable until readiness is independently PASS.

## External changes required

1. Container/runtime administration: supply actual NVIDIA graphics+utility+compute driver mounts/ICD appropriate for580.95.05; test Vulkan GPU enumeration/nonempty RTX. Project-local Mesa is not NVIDIA graphics.
2. Deployment sandbox: permit required namespaces/mount propagation under deployment security policy; run actual bwrap IPC. Do not bypass by false isolation strings or silently use PRoot.
3. Dependency policy: obtain corrected official publication, or explicit approval for a separately recorded official tested-overrides policy. Preserve raw pip-check errors; do not edit dist-info or report PASS when it fails.

No full Phase3 acceptance, final tag, Phase4 branch or merge is authorized by these partial results.
Simulation output is synthetic, not real-ready data.
## Final supplemental results (separate attempts)

- `native-cpu-regression-03`: **341passed/0failed/0skipped/345.71s** after private ffmpeg/ffprobe dependency closure. The first158/183skip result and loader failures remain. Three-file283 and four-file341 results are separate, not added.
- SSH wait for03 timed out at180s, but did NOT terminate remotePID4888. Original process was recovered, log grew, finalJUnit verified341/0/0 and original PID exited. No duplicate test run.
- Source `checkout` is clean47c0843; archive `source` has Windows newline variants (content-equivalent, not byte-exactHEAD). Canonical Git blob digests in `canonical-source-pin.json`.
- Instruction audit explicit-PATH retry PASS:936files/54embeddedprompts/8roles/errors[]. Earlier ssh039 child failure remains, overall exit0 did not certify it.
- Independent evidence review **ACCEPT limited scope**: source/transfer/CPU/blocker consistency. Remote340payload closure is producer-executed; reviewer did not independently rehash serverpayload and labels it UNVERIFIED.
- Private Vulkan loader/tools installed by extraction only; `vulkaninfo --summary` actualexit1 `ERROR_INCOMPATIBLE_DRIVER`, no NVIDIAICD found. `Seccomp:0`, `docker-default (enforce)`, noCAP_SYS_ADMIN. AppArmor/runtime mount policy is a diagnostic direction, not established unique cause.
- No new Isaac full environment/install/RTX run; no fullNative run/verify; no tag/freeze/Phase4/merge. No server test still alive at finalcheck.

Latest fullCI at47c0843 remains SUCCESS(push48716823156,PR48716829313); this fresh server work changes no repository source. PR60 remains OPEN/Draft/MERGEABLE, not ready for end-to-end acceptance.
