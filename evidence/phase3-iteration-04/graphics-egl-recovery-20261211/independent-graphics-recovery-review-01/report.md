# Independent graphics recovery review 01

## Decision: ACCEPT — finite graphics evidence only

**ACCEPT** recorded exact-version private driver discovery, explicit EGL-ICD NVIDIA Vulkan enumeration/repeat, and standalone NVIDIA OpenGL pbuffer red-pixel readback. **REJECT parent narrative as written until GRAPHICS-01/02 are corrected.** These are documentation findings; no blocking discrepancy in the finite raw graphics evidence. **REJECT** fullIsaac/RTX/raytracing/physics/runtimeclosure/security/G1/G4/Phase4 acceptance.

UTC: 2026-12-11T13:24:40.191Z. Review is a separate reasoning execution, disjoint from parent state/PR preparation. No SSH/network/install/runtime/tests/probes, GPU work, hidden judge/secrets access, source edits or Git writes. Only this new external report.md and review.json are written.

## Scope and independent checks

Read ssh091..112, graphics-recovery-closeout-01 payloads/index and targeted newly supplied parentreport, both nvidia-egl-pixel-canary scripts and96ee524CI summary. Two referenced CIlogs are hash-only. Read the authorized7542-byte archive only to hash/compare its ten members in memory; no extraction or execution. No broader driver/runtime/history research.

- All10 indexed payloadSHA256/lengths match. All10archive member hashes match extracted files. ArchiveSHA256 `a1027cb525094cb637636161f8a54dd390cae4bec0b2a892484985a2f1a76d43` matches index and111transfer/110capture.
- Script01SHA `9f9d88ca43e8ed53d01a82cb871b9b42dc6d78948f5a312ac52f5c93b5c10f6c` matches104upload. Script02SHA `5c396d440afdb8f2031b46a55ec1cea179b3a50b937aea850a9ba4a3b2f96eba` matches108upload and109/result.
- IndependentPNGdecode:32×32,8-bitRGBA,1024pixels all `[255,0,0,255]`,4096decoded bytes. RawSHA `4ab589b8423c13f8f33994356d5b696d9b3b56d968e1939f2088c53b5149e6cf`; PNGSHA `ce75997479da8e0c9f1239e8e04ff1e4758a1af985d2540f78585ed848132cde`. Both equal saved result. This is local readback, not independentGPU rerun.
-109stdout JSON equals saved result; success.log and result.json exact identical bytes.098ICD/manifest/vulkan-log hashes match saved payloads.36manifest files sum585251464bytes; selectedGLX/EGL hashes corroborate093.

## Actionable findings

### GRAPHICS-01 — MEDIUM: Incorrect raw pixel hash in narrative

Report writes 4ab589b8423c13f8f33994356d5b696d9b3b56d968e1939f2088c53b51449e6cf (65 characters). Result/ssh109 and independent decoded bytes give 4ab589b8423c13f8f33994356d5b696d9b3b56d968e1939f2088c53b5149e6cf (64 characters).

**Action:** Replace only the narrative hash with the independently matched64-character value. Preserve raw evidence.

### GRAPHICS-02 — MEDIUM: Scoped metadata is not a complete runtime-closure audit

Report says old environment lacks required current closure (torch/Newton metadata not found). ssh099/101/102 are bounded location/metadata scans;102 timed out and torch/Newton ls output is incomplete/suppressed. They do not establish comprehensive package absence or closure failure. ssh100 readlink failure and101 link target do support an unresolved/broken old interpreter path.

**Action:** Use: old environment is historical, interpreter resolution failed, and current fullIsaac runtime closure is NOT QUALIFIED by these scoped scans; torch/Newton not observed in scanned locations. Do not conclude allclosure absence.

### GRAPHICS-03 — LOW: Qualify single-variable wording

096→097 uses same full driver/sysroot LD path, vulkaninfo binary and30s bound; ICD library entry changes GLX→EGL.097 also sets VK_LOADER_DEBUG=error,warn and uses fresh output.105→107 adds graphics/lib;107→109 preserves that environment and changes script13/17 ctypes signature/conversion plus output/log names and line endings.

**Action:** Say only functional driver-selection variable changed for096→097, with diagnostic verbosity/fresh evidence also different. Do not call105→109 a single-variable experiment.

## Finite claim assessment

| Claim | Evidence / verdict | Limit |
|---|---|---|
| Exact private580.95.05 graphics binaries are recorded available despite earlier limited searches. | ACCEPT: 091/092 discovery,093 hashes,094 packageICD,096 kernel580.95.05; manifest36files585251464bytes. | Recorded availability and selected-file hashes, not independent remote rehash, complete closure or proof all default paths work. |
| GLX explicitICD failed; full driver path still failed; EGL ICD yielded NVIDIA5090 enumeration. | ACCEPT: 093/095/096exit1 with vkCreateInstance ERROR_INCOMPATIBLE_DRIVER;097exit0 NVIDIA5090/device10de2b85/driver580.95.05; same full LD path and binary. | Functionally discriminating ICD change; optional debug symbol messages do not establish fatal root cause. No fake symbol repair or ray tracing test. |
| Saved explicitEGL ICD repeated successful enumeration. | ACCEPT: 098set-eu,successful command,exit0; savedICD/manifest/vulkan log hashes independently match; logNVIDIA5090/580.95.05. | 098adds privateXDG directory. DISPLAY surface info skipped. Not fullVulkan feature/surface/RTX qualification. |
| Third pixel attempt passed after two distinct failures. | ACCEPT: 105importNoneType fail;106libEGL.so.1 not loadable selected path;107with graphics/lib reaches device1 then EGLDisplayTypeError;109same environment/script02exit0. | Script02 semantic changes limited to lines13/17;01LF versus02CRLF preserved. Not diagnostic-only relabeling of old results. |
| Standalone NVIDIA EGL1.5/OpenGL4.6 pbuffer exact red32x32RGBA readback. | ACCEPT: 109JSONequals transferred result; source02 hash equals108upload/result; renderer NVIDIA GeForce RTX5090/PCIe/SSE2; local PNG independently decoded every pixel255,0,0,255;raw andPNG hashes match. | One GLclear/readback, not Vulkan-rendered pixels, Isaac, ray tracing, physics, Episode or real-ready data. |
| du timeout was terminally observed without repeating du. | ACCEPT: 102timed_out=true/exitnull/45.047s,stops at size heading;103ps no exactdu/find match;110only original wrapper self-match;112filteredps empty. | Accept process absence at snapshots, not original exit code or continuous monitoring. Remaining102commands not shown must not count executed; no duplicate du in091..112. |
| 96ee524CI summary and two rawlog hashes retained. | ACCEPT: push48784274678success2900/35/161/662.61s; PR48784282266success2934/36/161/709.63s,head96ee524; both rawSHA match. | Logs hash-only; no liveGitHub/full-log review; distinct executions/no summed denominators/skipsnotPASS. ActualPRmerge tree independently unattested; not graphics qualification. |

## Repair lineage and causality

The wider persistent-project search found pre-existing exact580.95.05 binaries, includingGLX/EGL paths and hashes. Thus earlier absence claims must remain limited to locations/default bindings searched, not universal driver absence.093GLX failed;096full driverpath also failed.097keeps full driverpath/package/sysroot/vulkaninfo/30sbound and selects actualEGL driverentry; NVIDIA5090/580.95.05enumerates exit0. DiagnosticVK_LOADER_DEBUG also changes; saved098repeats with privateXDG config. This establishes finite functional recovery, not everyVulkan capability or raytracing.

Pixel105failed at import before structuredresult;106explains missinggenericlibEGL.so.1 loader on that path.107adds existing graphics/lib, so import/device discovery progresses but ctypes returns wrongtype.109uses same107environment and script02; normalized scriptdiff consists only of getdisplayCFUNCTYPE return `ctypes.c_void_p`→`EGL.EGLDisplay` and removal of redundantEGLDisplay conversion.02also has CRLF versus01LF; rawsourceSHA retained. Failed105/107 remain separate attempts.

The successful code creates32×32EGLpbuffer/OpenGLcontext, checksNVIDIAvendor/5090renderer, glClearred/glFinish/glReadPixels, exactnumpyRGBA equality andGL_NO_ERROR, then savesimage/hash. It invokes noIsaac, raytracing, physics orEpisode machinery. NVIDIAhardware reported renderer is not evidence of RTX raytracing usage.

## Timeout, stale metadata and environment limits

102du query timedout45.047s with exitnull. No size was returned; trailingcache/ldd steps were not evidenced there.103observed no exactolddu/find process; do not retry original query or inventexit0.110ps matched its own bashwrapper, not a livecanary;112filtered check showed no canary/vulkaninfo/du worker. These are finite termination observations, not continuous guarantees.

100set-eu stopped at readlink-f of historicalvenv/bin/python (exit1); scopedmetadata block was not executed in100.101shows symlinktarget under olddatafarm-e2e and reads METADATA without importingoldstack.099/101/102do not certify the oldstack, comprehensivepackageabsence or closure. Treat old interpreter unresolved/broken and current fullruntime **NOT QUALIFIED**. Nooldvenvsymlinkmutation, wholesaleimport or fullIsaaclaunch is evidenced.

Current rawpip conflicts remain fixedLab3.0/Sim6.2 policy blockers: Simfsspec==2026.2 versus Laboverride>=2026.6, Simurllib3==2.7 versus Lab>=2.8.101corroborates Simrequirements; Labconstraints/currentpipcheck are carried-forward, not independently refreshed. Parentpolicy question testedoverrides versus strict rawpipcheck requires explicit applicable policy/authorization; graphicsPASS grants no waiver or metadatarewrite.

## Separate CI and remaining gates

96ee524summary: push48784274678completed/success,2900passed/35skipped/161subtests/662.61s; PR48784282266completed/success,2934passed/36skipped/161subtests/709.63s. Hashes: push `2cf845c78ba51bb9e019efcaefd12d576562e12bc0cc1b2c59471a28fd39b239`; PR `cd96a3cc51450d06ea63f994c82ebc07d957f4322641e797261f0849b85b3632`. No rawlogsemantic/fullCI/liveGitHubaudit; actualPRmerge tree independently unattested. Do not sum totals,countskipsPASS,assignCIto latercommit or callCIgraphics/Isaacacceptance.

G1/G4 remain BLOCKED: no independently qualified current fullLab/Sim/Torch-CUDA/NewtonPythonruntime closure, strictrawdependency policy unresolved and no genuineIsaacRTX execution on recoveredpath. C/Q,Episode,RGB/IDs,QualityGate,HDF5/readback,fullgoal/Phase4/holdout/training/freeze remain NOT ACCEPTED. Preserve successful standalonegraphics as progress without erasing failedGLX/pixel/setupattempts.

## Handoff limits
- Separate independent static reasoning and local byte/decode execution only. No SSH/network/install/runtime/test/probe/GPU or hidden judge/secrets access. No production source/doc edits or Git writes.
- Semantic scope ssh091..112, ten named graphics payloads/index, two canary scripts,CI summary and targeted newly supplied parent report. Archive parsed in memory; no extraction writes. CIlogs read for hashes only.
- No remote driver/transitive libraries/runtime packages independently opened or rehashed. Driver manifest is producer evidence;36selected top-level files are not closure.
- Source47c0843 supported by091 and clean status110; parent claim src/tools/tests identical to96ee524 was not independently Git-compared in this disjoint review.
- Rawpip conflicts are current human/parent carried-forward fixedLab3.0/Sim6.2 policy facts.101confirms Sim fsspec2026.2/urllib3 2.7 requirements, not the Laboverride constraints by itself. No freshpipcheck or officialpolicy/entitlement verification.
- NocurrentfullIsaac runtime closure qualified, no IsaacRTX/physics/raytracing/C-Q/Episode/RGB/IDs/quality/HDF5 readback or G1/G4/Phase4 acceptance. Do not infer exhaustive missingtorch/Newton from scoped metadata.
- Globaltorch2.3.0/CUDA12.1/driver580.95.05 values are110recorded snapshot; no comprehensive mutation/security audit. Existing privategraphics directory reused by explicit paths, not old environment wholesale.
- Single-variable conclusion limited to functionalICD selection096→097 with debugverbosity noted. No causalclaim that __malloc_hook/ErrorF debug messages were fatal.
- Process disappearance103/112 not a knownexit for102. User/parent state and plannedPR policy question are disjoint and not reviewed.
- Parentreport requires two targeted textual corrections; raw evidence remains valid and unchanged. Acceptance does not authorize testedoverrides waiver or strictpipcheck downgrade.

One local hash-review invocation initially lacked persistent JSbindings and failed before file reads/writes; corrected initialization performed the specified local-only checks. No probe was executed.
