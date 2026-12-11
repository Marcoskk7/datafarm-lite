# Phase 3 daily status — 2026-12-11 (Asia/Shanghai)

## Current phase / workstream

Phase 3 Iteration 04: close the source-bound Isaac online HDF5 readback gap and
restore server qualification access. Phase 4 is conditional and **NOT EXECUTED**.
All experiment/test datasets and training are to run on the specified server;
local CPU fixtures and GitHub CI are software regression evidence only.

## Accepted current-request boundary

The user requests an automatic Phase 3 → Phase 4 handoff **only when Phase 3
G1–G5 all PASS with real evidence**. Until then do not tag/freeze Phase 3, create
Phase 4 baseline/datasets/training, or merge into main. No large data in Git.
Original I04 request and historical failures are preserved; this is an append-only
current-status document, not a replacement for earlier reports.

## Completed during this precheck

- Read AGENTS and current instruction/role/stage documents. Expanded current
  orchestrator context using the existing WSL Python; receipt retained outside Git.
- Checked local/remote I04 HEAD `ceefb73fcbf83f7f9c8c7d5a4ac5f5fb5bd5d25b` and clean
  checkout before the new repair. Remote main is
  `a2c7b1ccd9ca310315cdd077415a38c11e1b0853`; accepted Phase 3 base
  `2408e609d743da3731986206266a1d1ca2d9b129` is I04's ancestor, main is not.
  No merge/rebase/Phase 4 branch was performed.
- Independently retrieved PR #60: OPEN, Draft, MERGEABLE; no merge.
- Retrieved completed current-head push CI `48704277432` and PR merge-preview CI
  `48704285480`: SUCCESS. Actual logs record 2797 passed /35 skipped and
  2831 passed /36 skipped respectively, each with161 subtests. Different trees;
  counts are not added. These results precede the new patch, not its verification.
- Re-read all7 checkpoint-referenced log/receipt hashes: exact match, including
  completed historical manual9406/9406 file recheck. No repeated dataset capture.
- Windows and WSL SSH returned255/connection timed out. Final bounded Windows
  retry03 has new raw stdout/stderr/actual UTC times. No remote command executed.
- Windows route to10.1.3.0/24 selects VirtualNet via172.17.220.1; WSL selectseth3
  via the same hop. Route configuration does not prove reachable endpoint/VPN.
- Separate reviewer found an online training-sample `readback()` coverage gap:
  camera extrinsics, full source selection/endpoints and last action interval
  were not independently checked. Scoped repair/tests are in progress.

## Commands actually executed

```powershell
git status --short --branch
git rev-parse HEAD
git ls-remote origin refs/heads/main refs/heads/feat/phase3-i04-camera-quality-gate refs/heads/feat/phase4-controlled-data-research
git merge-base --is-ancestor 2408e609d743da3731986206266a1d1ca2d9b129 HEAD
git merge-base --is-ancestor a2c7b1ccd9ca310315cdd077415a38c11e1b0853 HEAD
ssh -p 25513 -o BatchMode=yes -o ConnectTimeout=12 -o ConnectionAttempts=1 root@10.1.3.100 'printf DATAFARM_SERVER_OK; uname -a; nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv,noheader'
Find-NetRoute -RemoteIPAddress 10.1.3.100
wsl -d Ubuntu-24.04 -- bash -lc 'ip route get 10.1.3.100'
```

WSL repeated the same readonly SSH probe; also ran current
`python tools/pipeline_agent.py context --role orchestrator --output <fresh>/context-wsl`
with the qualified existing Python. Native Windows context loading exited1
(`fcntl` unavailable); WSL context loading exited0. This is a POSIX CLI/platform
boundary, not a simulator error; no workaround was patched into source.

## Gate status before the new repair

| Gate | Status | Evidence boundary |
|---|---|---|
| G1 Environment Isolation | BLOCKED | Server access timeout; old pip/graphics/strong-isolation failures require fresh revalidation. |
| G2 Camera Decoupling | NOT EXECUTED (complete acceptance) | Software/limited Native evidence exists; full Isaac C1/C2/C6 absent. |
| G3 Observation Quality Gate | NOT EXECUTED (complete acceptance) | Software/limited Native IDs exist; full Isaac Q1–Q8 absent. |
| G4 Isaac Lab E2E | NOT EXECUTED | No accepted complete server Episode/RGB/quality/HDF5/readback. |
| G5 Regression & Documentation | PASS (previous-source software); final closure NOT EXECUTED | Historical Native and CI succeeded; final report still lacks Isaac results. |

## Resources / blockers / next step

No new simulation, training, API model calls, GPU allocation or paid resources.
This precheck used bounded read-only shell/network probes and source review only;
review-agent usage/cost is unknown, not assumed zero. New CPU regression fixtures
must be separately reported when collected.

Current long blockers: server access; earlier raw Sim6.2fsspec/urllib3 pins versus
required floors; container graphics ICD; strong bwrap namespace/mount permission.
The latter three are historical/current-publication evidence, **not freshly tested
server state**. See the existing environment reports. Do not downgrade metadata,
weaken gates or silently substitute Native/PRoot.

Next: finish scoped online readback regression; independently review and run CI;
restore server access and actual isolated readiness; then genuine full-task C/Q
matrix and independent data verification. Only allPASS permits finaltag/freeze
and automatic independent Phase4 branch/research. Test-data and training remain
server-only; every delivered dataset is simulation-synthetic, never real-ready.

## Evidence location

Fresh precheck and raw commands:
`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality/phase4-handoff-precheck-20261211-113935/`.
See `precheck.json`, `prior-receipt-hash-check.json`, `server-retry-03.receipt.json`,
`HANDOFF-STATUS.md`, `server-next-commands.md`, `context-wsl/receipt.json`.
Historical checkpoint `resume-20261211-02/final-checkpoint-09.json` remains unchanged.

## User scope update — server work deferred

The user explicitly instructed: “服务器现在不可用，只做软件修改，关于issac lab的测试和需要服务器的部分先跳过”.

This supersedes the earlier next-step instruction to retry server access during
this software pass. **No more SSH, Isaac runtime/GPU tests, remote installation,
simulator dataset generation, training or server-dependent experiments.**
CPU contract/HDF5 fixtures and existing software CI remain software regression,
not Isaac Lab runtime tests or scientific experiment datasets.

- G1 server isolation and G4 genuine Isaac runtime: **NOT EXECUTED — user-deferred**.
- G2/G3 runtime camera/quality matrix: **NOT EXECUTED — user-deferred**; software
  regression can be validated without promoting runtime acceptance.
- Historical failures stay recorded. Deferral does not change FAIL/BLOCKED to PASS.
- Phase 3 is not fully accepted/frozen; no final tag or Phase 4 experiments.
- Immediate plan: complete online HDF5 source-bound verification repair, regression,
  independent review and documentation; push only the separate I04 branch and keep
  PR #60 Draft with unexecuted runtime items explicitly stated. No merge into main.

## Latest completed software result

The final narrow regression is **175 passed /117.20s, exit0**, no skipped tests;
source hashes, raw before/after/final logs and JUnit are retained in
`evidence/phase3-iteration-04/software-only-20261211/`. An earlier167pass result is
not added. Independent review discovered two P2 cases (timestamp tolerance and
extra HDF5 links); both were repaired with explicit positive/negative regressions.
Historical failures remain recorded. Source-bound HDF5 readback now rejects
missing terminal/tail/extrinsics and source tampering while accepting complete
real-exporter CPU fixtures. AST/diffcheck and standing/instruction audits pass.

Full CI for the upcoming source commit is PENDING and will be reported separately
in PR #60 and the external current checkpoint. No previous CI is attributed to
this patch. Runtime/Isaac/server work remains NOT EXECUTED — user-deferred.

Final separate review accepted the patch and verified the two P2 fixes:
8passed/152deselected/2.92s,exit0. These8cases overlap the175-case author suite and
are not added. Source hashes stayed unchanged; author evidence file hashes match.
Review01/02 retained with their original output-retention limits.


## Software synchronization follow-up — 2026-12-11

Independent G2/G3 review reproduced P1 `G2G3-SYNC-01`: the online gate and
training exporter accepted incompatible clocks in the same explicit group and
dropped group metadata. This is distinct from the earlier terminal/tail readback
repair; previous records and failures are retained unchanged.

The repair validates stable group IDs, authoritative spec membership and optional
capture echoes, full source clocks/stride (1e-9-second time tolerance), and excludes
all members of a broken group before pooling/segment/selection. Other valid groups
and State–Action independent admission remain usable. Training export preserves
per-stream groups and the exact selected camera-group map. Qualification precheck
binds quality groups to actual RenderSpec before startup; independent HDF5 readback
rejects missing/changed group metadata while retaining ungrouped legacy files.
No raw images/actions, physics, task criteria or thresholds were modified.

Actual new integration command (Windows Python3.12.10, CPU fixtures only):

```powershell
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONPATH='src;tests'
python -B -m pytest -q -p no:cacheprovider tests/test_observation_quality.py tests/test_quality_hdf5.py tests/test_isaac_qualification_contract.py
```

**283 passed /135.43s, exit0, zero failures/errors/skips**. All six source hashes
were unchanged during execution. Worker106cases and parent11cases overlap this
result; no additive totals. Repair-before18failures and independent-readback
metadata-before5failures are preserved. Standing11rules/0violations, import
layers7kept/0broken, instruction audit errors[] and diff check pass.

Small raw logs, JUnit, execution receipts and initial independent review:
`evidence/phase3-iteration-04/sync-software-20261211/`.
External root: `E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality/sync-contract-software-20261211/`.
New independent final review and new-head CI are pending at this record; prior
19c2794 CI is not attributed to this patch. Final completion will be recorded as
a new result in PR60 and external checkpoint, not by rewriting historical logs.

G1/G4 and genuine Isaac C/Q matrix: **NOT EXECUTED — user-deferred**.
No SSH, server install, simulator datasets, GPU run or training after deferral.
Phase3 stays INCOMPLETE, no tag/freeze/merge; Phase4 not started.


Final independent sync-patch review: **ACCEPT**, P1 `G2G3-SYNC-01` closed, no new
reproducible P1/P2 in its bounded scope. Separate reviewer ran24targeted CPU cases
(0skips,9.58s,exit0) and6independent probes, with six source/test and two document
hashes unchanged. Cases overlap283integration, not an added denominator. Raw
review receipt/stdout/JUnit and probe results are retained in the same evidence
folder. New-head CI is still pending at commit time; PR remains Draft, no merge.

## Server25262 recovery closeout — 2026-12-11

Current phase: Phase3 I04. Workstream: environment recovery and evidence/docs
closeout. The later user-supplied SSH endpoint supersedes the earlier unavailable-
server/software-only scope. Tested source: `47c0843`; this later documentation
commit is separate. No Phase4 experiment has started.

Completed: fresh OS/GPU/Python audit; clean Git-bundle checkout; official Lab source
pin; project-private CPU venv/sysroot; two separate CPU suites (283/0/0 and 341/0/0).
The first 158-pass/183-skip attempt and actual Native L3 failure are retained.
Current-source CI runs48716823156 and48716829313 both SUCCESS. Commands, child
exits, JUnit, hashes and independent review boundaries are in
[new evidence](../../evidence/phase3-iteration-04/server-resume-25262-20261211/README.md).

Resources:171 privately extracted deb files /131927108 bytes; Lab archive28822389
bytes; test durations99.68s and345.71s, separate scopes. No global Python, torch,
CUDA or driver modification; no new GPU allocation, paid resource, experiment
capture, training or LLM API call in this documentation pass. Review-agent usage
and cost remain unknown, not zero.

Long-term blockers: required mount/namespace sandbox permission; NVIDIA graphics
libraries/ICD unavailable to the tested Vulkan loader; fixed official Lab/Sim raw
dependency conflicts. Official tested-overrides is documented but is not an
approved raw-pip-check waiver. Repeating identical installation/probes without an
external change is not a solution. Next: deployment graphics/sandbox repair and
corrected publication or explicit compatibility-policy decision; independently
qualify readiness, then genuine full Isaac C/Q capture and readback.

G1/G4 BLOCKED; full G2/G3 NOT EXECUTED. PR60 stays Draft; no merge, tag, freeze or
Phase4 launch. See [latest acceptance](iteration-04/07-acceptance-report.md).

Supplemental independent review02: ACCEPT for selected test03 JUnit/log/hash,
original PID completion, Vulkan child failure and latest gate matrix only. It
is not full I04/Isaac/RTX/Native approval and did not independently rehash remote
payloads. Original test03 process exit was not captured and remains UNKNOWN;
341 passing results are supported by complete JUnit/log, not a fabricated exit0.
WSL context and detailed old CI counts were outside its final verified scope;
parent-owned original context receipt and CI-log summaries are separately attached.
See the new evidence index; no old review/report was overwritten.


## PRoot correction and runtime closeout — 2026-12-11

Current Phase3 I04; workstream environment/runtime and evidence. Latest user selects
PRoot replacing bwrap. This corrects the old checkpoint interpretation, not the raw
bwrap failure. bwrap is no longer the only execution prerequisite for this run.

Completed on server47c0843: private libtalloc/PRoot5.1.0, copied Python3.12.3 and
actual nonroot65534 ptrace/IPC. IPC04 8/8PASS,exit0; existing PRoot regression
31passed,0skipped,9.25s,exit0. Independent review ACCEPT finite claims, not physics
or security. Original probe01/02 assertion falseFAILs, missing-source-path collection
error and root-only Python preflight failures are preserved. No production source
change required; existing explicit expert_runtime is used. Private Python copy
917files/128663481bytes; stdlib manifest retained as producer evidence. No global
Python/torch/CUDA/driver modifications, GPU capture or API call in this recovery.

Raw exact commands: ssh074 (90s outer IPC cap), ssh082 (150s regression cap), ssh087
(no owned live workers; global package remeasurement). [Evidence/index/rerun](../../evidence/phase3-iteration-04/proot-runtime-20261211/README.md).
Current publication parentb692490, tested server47c0843; src/tools/tests identical.
Push48774050021 and PR48774058667 SUCCESS onb692490 (2900/35/161/668.58s and
2934/36/161/665.91s respectively). Different trees, skips notPASS, no added totals.
This follow-up documentation commit requires its own CI; no prior green reassignment.

Remaining: NVIDIA graphics/ICD and strict official raw-dependency conflicts. PRoot
is weak/security_boundary=false, not bwrap-equivalent secrecy or containment. Full
G1/G4 BLOCKED; genuine Isaac C/Q and complete Episode/RGB/IDs/quality/HDF5 readback
NOT EXECUTED. Next: independently qualify corrected graphics/dependencies, then
new matched task config with explicit tested expert_runtime. Do not forge readiness.
Old bwrap-only Native smoke still failed; no verify or physical dataset promoted.
PR60 remainsDraft; no merge/tag/freeze/Phase4/holdout/training. All artifacts synthetic.


Separate documentation closeout reviewer ACCEPT:51exactcopies/6links, no blocking
findings; mktemp error guard added. Correct Makefile static checks PASS (standing11/0,
import7/0,instructionerrors[],diff). Wrong WSL path/command and inline-quoting errors
retained externally; no source fix or dependency install required. Neither reviewer
nor this documentation pass repeated remote tests or claimed runtime qualification.


## Graphics recovery evidence closeout — 2026-12-11

CurrentPhase3I04; workstreamenvironment/graphics/evidence. Completed actualserver
Vulkan/EGLprivateconfig and exactNVIDIApbuffer readback, notIsaacRTX. Commands091–112
and rawfailures are now byte-copied with review/correction/index. Driver36files,
585251464bytes hashedread-only; archive7542bytes. No globalpackagechange/newGPU/
physics/LLMAPI/training. Source47c0843, local96ee524identicalsrc/tools/tests; both
fullCI SUCCESS (2900/35/161/662.61s push;2934/36/161/709.63s PR, separatetrees).
[Evidence](../../evidence/phase3-iteration-04/graphics-egl-recovery-20261211/README.md).
IndependentreviewACCEPTfinitegraphics; narrativehash/scopefixes preservedoriginal.
PRootselected,weakIPC8/8/31regressionunchanged. FullG1/G4BLOCKED, C/QNOTEXECUTED.
Remainingpolicychoice already asked: officialtested-overrides versusstrictRawpip
zero-conflicts; userhasnotapprovedchange. Do notrepeatlargeinstall orforgeREADY.
No merge/tag/freeze/Phase4. NewdocumentationcommitCIreportedseparately.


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
unchanged. The [portable Native commands](README.md#explicit-proot-selection)
show the explicit selection for both preflight and native. Runtime test results,
server reproduction and final CI are reported separately once executed; earlier
CI is not evidence for this new source.


### PRoot CLI software regression completed

Local WSL targeted regression (reproduction runner/environment/backend contract,
scene execution and PRoot): **359 passed / 3 skipped / 111.63s / exit0**. The skips
remain unexecuted host-specific tests; this is not359physical Episodes. Earlier
failed assertions/setup and incremental test attempts are retained externally.
Standing rules11/0, instruction auditerrors[], import contracts7kept/0broken and
diff checkPASS. No Robot limits/task/controller/assets were modified.
Evidence: `E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality/native-proot-cli-software-20261211/`.
Server resource closure recheck:340files/73090835bytesPASS at existing manifest
bb10870458c382cc23c71b87dc9aa1144af9b9feca7c3b39ef86af130c7be64b (ssh115).
Server source still47c0843; actual new Native run and new-source CI pending.
Isaac strict dependency conflicts remain unwaived; Phase3G1/G4 notPASS.


### Actual server Native01 failure and portable dependency fix

At source6e3faca the selected PRoot L3 preflight actually PASSed, including native
EGL, restored340-file closure and real workerIPC. Original Native CLI then exited2:
Broker sim_exit1, weakPRoot, noEpisode. `SchemaError` rejected absolute filesystem
paths in `setup.execution_runtime.dependencies.libpython` at Episode serialization.
This is a software regression, not LLM/grasp/physics failure. The full manifest
belongs to deployment/run evidence, not portable IR. The repair now records only
schema/digest/counts in Episode, while verifying them against the full manifest.
Local WSL follow-up:360passed/3skipped/109.93s/exit0. Native01 is retained; a fresh
Native02 is required. Source6e3faca pushCI48806789713 SUCCESS:2949passed/35skipped/
161subtests/469.43s; this is not CI for the portable follow-up. PR60 has a genuine
main conflict (main stilla2c7b1c, includes earlier explicitPROOT_COMPAT work); no
merge or Phase3freeze. Reconcile rather than discard either branch's behavior.


## PRoot selection reconciliation with main — 2026-12-11

Actual Native03 at939af04 passed original CLI and separate verify20/20 after the
portable dependency repair and private ffmpeg loader recovery. It is historical
short fixed-scene TCP-displacement smoke,26states/25actions, offline state playback;
NOT full47mmgrasp/action replay/online RGB/Isaac/holdout. Native01/02 failures remain.
Full939af04CI48809960151 SUCCESS:2950passed/35skipped/161subtests/678.41s.

Remote main a2c7b1c already contains PROOT_COMPAT. Current merge reconciles its
original JSON path binding, actual nonroot/rootfs/mapping/exit/IPC/timeout canaries
and retained failed-preflight behavior with I04 full stdlib/bytecode/libpython,
portable Episode identities, exact argv, source pins and terminal/tail HDF5 audits.
Historical dictionary API remains explicit and does not silently default to bwrap;
older runs never receive a newer execution-profile claim. PRoot is weak isolation.

Current merge regression/independent review/CI remain pending. No main merge,
Phase3freeze/tag or Phase4. G1/G4 remain incomplete because strict raw Isaac
package constraints are unresolved and full Isaac GPU/RTX capture has not run.
Private NVIDIA EGL recovery does not imply Isaac RTX qualification.


### Main integration review and targeted regression completed

Corrected merge contents passed454tests/3skipped/179.76s/exit0, including both
main PROOT_COMPAT and I04 terminal/dependency/source regression contracts.
Independent review PASS for exact recorded file hashes; authentic old preflight
layout and identity-tamper controls checked without adding nonexistent metadata.
No full server verification implied by the isolated review. Standing rules11/0,
imports7/0, diffcheckPASS. WSL instruction audit failed on the Windows worktree
Git pointer; rerun using native Windows Git passed1096files/54prompts/8roles/errors[].
The aggregate static shell exit0 did not certify the earlier audit; its failure is retained.

[Raw software result](../../evidence/phase3-iteration-04/native-proot-reproduction-20261211/merge-regression.json)
and independent review are separately source-bound. Full merged-source CI and
fresh server native→verify are still pending; the earlier939af04Native03/CI are
not reused as new-source acceptance. Phase3 remains incomplete, no freeze/tag/Phase4.
