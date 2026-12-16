# Phase 3 — stage summary and maintained entry points

**Stage incomplete: no final freeze/tag, no Phase 4 launch.** All datasets are
**simulation-synthetic**, not real-ready or evidence of VLA/generalization performance.
This index replaces task books, daily updates and repeated acceptance logs; original
results remain recoverable from the fixed Git snapshot below.

## Final-gap closeout status — 2026-12-16

C6 independent wrist extrinsics, C1 current-format capture/readback, new Q2/Q3
native mapping/filtering, and clean-directory restoration have scoped PASS records.
The current user instruction excludes real-Q4 demonstration as a closeout gate
and requests **Q4 code review only**. Independent review confirmed the per-invisible-run recovery fix in70c3b1d;
**Q4 code-review PASS**, limited to the repaired code. Historical real Q4 remains not demonstrated,
but is not an overall FAIL/blocker under this revised scope. Freeze readiness is
conditional on final validation and delivery audit completion; Q4 code review is complete. Do not call all complete
or freeze/merge/tag/launch Phase4 now. No real recapture or shutter plan is required.

- Run678 completed: 669 states / 668 actions, measured release477; original
  `LOCAL_IK_NONCONVERGENCE` and terminal exit2 retained. Quality PASS with
  `occlusion_tolerated=false`; independent HDF5 readback PASS for169 pixel-exact
  samples including terminal and the complete0..668 action range. Historical real
  Q4 not demonstrated; this is not a pending real-experiment gate.
- Run686 completed, terminal exit2: 662 states / 661 actions, release479;501 raw
  RGB samples across three views (167 per view including terminal), reliable native
  IDs throughout. Two views are always visible and one always zero. Quality
  event[455,503] PASS with `occlusion_tolerated=false`. Quality-selected two-view
  export PASS; independent READ_BACK PASS for334 pixel-exact samples (167 per
  selected view including terminal). Historical real Q4 not demonstrated; current
  Q4 code-review acceptance is PASS; final validation/audit remains, not another physical capture.
- Run679 restored and verified1159 files from archive668 in a clean directory;
  independent readback from the restored store passed107 pixel-exact samples.
  This is resource/data restoration, not a fresh Isaac installation or physics run.
- Archive684 `q4-full-closure684.tar.gz` is verified:1734 files /466,909,526 payload
  bytes,167,468,043 compressed bytes; jump verification PASS including169 HDF5
  pixels. Archive668 and diagnostics676 also remain verified. Temporary684
  extraction was deleted; retain the archives and verification receipts.
- Archive688 `q4-full-closure688.tar.gz`:source production manifest/pack and
  jump outer/inner hash plus HDF5/report readback verification PASS within that
  scope;2217 manifest resources /486,471,313 payload bytes,63,963,125
  compressed bytes;no rerender.
  Inner member is `q4-closure688/resources.tar`;HDF5 matches686 and report
  READ_BACK334. Jump verification receipt is written and temporary cleanup
  confirmed (`VERIFIED688CLEANED=True`);no688 clean-restore or Q4 code-review
  acceptance claim.

### Current source and validation checkpoint

Production fix: `70c3b1d`. Pushed documentation checkpoint: `1e894f9`.
The latter's CI workflows [49760192343](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49760192343)
and [49760202125](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49760202125)
have both completed **SUCCESS**, as reported in the latest user/main-agent
handoff. This validates the pushed1e894f9 checkpoint, not these uncommitted
documentation edits or the next commit. Earlier documentation commit
`a973d2e` passed both full CI workflows:4775 passed /37 skipped /161 subtests.
The new production source passed396 affected tests in104.97s; Q4 independent
code review is PASS. The next documentation commit's CI, terminal environment retest and delivery
audit remain open.
See [source-bound final validation](#source-bound-final-validation) for the current
HDF5, archive and retained server failure records. The documentation editor has
not independently rerun these tests; the current checkpoint is supplied by the
main agent/user handoff.

### Historical software checkpoint —643 /0af71ea

Production/test source `5fc58c6cb7630478bb4840508b1ffbf99a516de9` passed full
software643:4779 passed /29 skipped /161 subtests /3 warnings. Docs HEAD at this
status checkpoint is `0af71eaa25a8773559ebed4a1d8fbc0aea021595`; both workflows
[49745347826](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49745347826)
and [49745354299](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49745354299)
completed SUCCESS. These do not validate subsequent uncommitted documentation or
qualify skipped backends, universal fork safety, Q4 or the whole stage.

See the [current evidence and archive/restore commands](iteration-04/05-isaac-lab-e2e.md#final-gap-verification-status-2026-12-16).
The gate tables below are historical, not current blockers. Current coverage is
G1 with approved named exceptions; G2 C1/C2/C6 only; G3 with confirmed Q4 code-review repair;
G4 the596 engineering chain only; G5 scoped software/archive/restore evidence,
with final source validation/materials still to close. G4 retains success=null and
uncomputed task predicates. The revised user scope does not retrospectively pass
real-Q4 evidence or add new acceptance criteria.

Earlier scoped validation (not the current nine-file retest): the nine server fixture tests passed with explicit
`MUJOCO_GL=osmesa` (9 passed,11.53s;no installation); selected Windows tests
passed30 cases in18.26s. Lint/audit PASS;21 documentation links checked,0 missing.
Original Windows/server setup failures remain in the external reports; these
scoped passes do not replace643 or imply all regressions/closeout PASS.
Q4 code review is PASS; final CI, environment retest and delivery audit remain pending.

## Current resource-reliability scope — 2026-12-16

The current-scheme resource repair and verified Q6 checkpoint are described in
[Isaac Lab verification](iteration-04/05-isaac-lab-e2e.md#current-scheme-verification-and-historical-evidence-2026-12-16).
Old 2.23GB Judge execution is excluded from this repair acceptance by explicit
user decision. New Q6 capture/data integrity passed within the documented scope;
`LOCAL_IK_NONCONVERGENCE` remains a task failure. This does not certify every
Phase 3 gate or authorize Phase 4.

## Historical closeout checkpoint — 2026-12-15

The following gate table and uncommitted-patch statements are a preserved
historical snapshot, not the current resource-repair status.

**Phase 3 remains incomplete.** Current diagnostic commit is
`530ab937463841b388642caa2ce340655723fd4c`: independent CPU validation passed
150 tests. At the latest CI read, its
[PR preview CI](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49501299177)
and [push CI](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49501291960)
both were SUCCESS. The preceding `be88882` full
[push CI](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49475517935)
and [PR preview CI](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49475525563)
both succeeded with **4209 tests / 36 skipped / 161 subtests**. Skips remain
NOT EXECUTED. The new Judge patch is uncommitted and is not covered by those runs;
there is no full final-source PASS.

The seven-file camera regression on Windows ended with621 passed,3 skipped and
1 failed: `test_camera_transform_contract::test_file_derivation_preserves_original_and_binds_encoded_hash`
raised `WinError 1314` while creating a symlink. Preserve this Windows failure;
it does not establish a production failure and prompted no production-code change.
The identical Linux test on `final-source429` passed1 test in1.28s, exit0; logs
remain in `evidence/quality-preseal-diagnosis478/linux-symlink-regression.*`.
This scoped Linux result does not erase the Windows failure or qualify the new Judge patch.
Runtime verifier source remains `2cf7c977f16535cc04f9d6cc2a469cd6b70bb190`.
PR #60 stays Draft; no main push or merge is authorized.

| Gate | Status | Verified scope and remaining gap |
| --- | --- | --- |
| G1 Environment Isolation | PASS | Restored-host isolation/source/version/import/Torch audit465 passed the explicitly approved named dependency exceptions; raw pip FAIL retained. Existing PRoot identity/IPC evidence is separately scoped; weak isolation, `security_boundary=false`. |
| G2 Camera Decoupling | NOT EXECUTED | Actual C1/C2/C6 readbacks support scoped reuse; C6 measured-mount audit479 supports scoped C4; remaining synchronization/compatibility and final coverage checks are pending, not G2 PASS. |
| G3 Observation Quality Gate | FAIL | Q5/Q7/Q8 expected negative results preserved; Q2/Q3 fail before a Quality verdict, Q4 remains unexecuted, Q6-467/470 failed without complete receipts. |
| G4 Isaac Lab End-to-End | BLOCKED | Original409 independent HDF5 readback now passed; complete Judge input-use and final-source dynamic qualification remain unverified. |
| G5 Regression & Documentation | NOT EXECUTED | Historical CI and Native431 independent reproduction passed within their documented scope; 530ab93 CI passed; complete final review and full CI for the uncommitted Judge patch remain pending. |

C6 actual measured-mount audit479 passed on retained241 states and61 frames per
view: maximum matrix error head0 / wrist1.357862103e-6, maximum mount motion
0.036263713m, terminal step240 and tail236..240. The source spec declares30fps
without `sync_group` (independent clocks). This supports C4 for the retained C6
physical mounts, not full G2 or other synchronization/compatibility cases.
Server receipt: `evidence/g2-source-audit475/mount-readback479.json`, SHA256
`469890852998163a149d567a9b267abb62d838d378535b2274d2b0a5db4ff000d`.

Original409 independent readback child
`PRUN-20261215-1246-isaac409-readback-resume460` completed exit0 and finalized1/1.
It verified122 pixel-exact original RGB frames (head61, left_wrist61),37 numeric
datasets, source steps0..240, terminal step240, tail interval236..240, clocks,
extrinsics, source bindings and before/after file identity. Receipt SHA256:
`2c6e6a3ebd911c63728e906a0cc1cbe9b6d09a18a1720ea7fea16753eafe1e5e`.
HDF5 SHA256: `75ed949e545cb1cd62b05090c3c4d466237e6c0cbf6130f0c965afd4e9372062`.
Verifier2cf7c97 checks capture10e2c19; this scoped reuse did not recapture or alter
raw images/actions. The recorded task timeout `LOCAL_IK_NONCONVERGENCE` remains;
data integrity is not a claim of grasp success or Judge acceptance.

New-host environment audit465 completed exit0 with
`PASS_WITH_APPROVED_DEPENDENCY_EXCEPTIONS`; receipt SHA256:
`331561ddfead15987309127c39b2180fea2e97328254ec30b85e4587cb83b428`.
Actual official archive/source binding, independent environment origins, imports,
versions and tiny CUDA computation passed. Raw `pip check` still FAIL, not PASS.
This audit does not certify standalone Sim startup, physics, RGB or Instance ID.
No reinstall, global dependency or driver changes were made.

Audit478 confirms Q2/Q3 supplied and bound their measurement policies; both failed
at `compress_geometry -> _summary -> inspect` before sealing. The effective limit
and rejected occurrence count inside the actual failing inspection remain unknown;
the old exception does not prove the configured500M limit was effective. Commit530ab93
adds those values to rejection diagnostics without changing limits or counting.
These failures are not expected negative Quality verdicts; no unchanged retry or
arbitrary limit waiver was performed.

Judge466 returned an error before predicate execution: `Episode exceeds 256 MiB
worker input limit` (outer CLI exit0 is not Judge PASS). External diagnostic473
measured the complete worker envelope at2,234,608,763 bytes (~2.08GiB), above the
supported1GiB maximum; encoding took175.94s with peak RSS19,769,920KiB. Its exit2
and measurement receipt are retained; this is external sizing evidence, not Judge
execution or PASS.

Q6-467 failed with `CAPTURE_BYTE_BUDGET_EXHAUSTED` at terminal capture after313
frame journals under the100,000,000-byte cap. Single-variable recovery470 raised
only that cap to410,000,000 bytes; its RTX worker ended with SIGKILL (-9) after360
frame journals. Cgroup peak64,359,497,728 bytes exceeded the64,357,400,576-byte quota,
with failcnt3,037,663: memory pressure is evidenced, but exact-worker OOM is unknown.
Neither run produced complete Episode/Quality/HDF5 acceptance; original failures
remain unchanged.

Evidence is retained under `/opt/data/private/datafarm-i04-resume-20261211/evidence/`:
`isaac409-readback-resume460/`, `newhost-environment465/`,
`isaac409-judge-resume466/`, `quality-q6-newhost467/`,
`quality-q6-bytebudget470/`, `judge-envelope-measure473/`, and all original failed runs.
The restored private NFS mount was verified; independent jump-host backup is not
yet confirmed. The old-instance December14 stop and Phase4 waiting instructions
are historical. On December15 the user authorized the restored server and automatic
Phase4 **only after every mandatory Phase3 gate PASS**. No Phase3 final freeze/tag
or Phase4 experiment has started. All output remains simulation-synthetic.

## Historical checkpoint — 2026-12-14, 14:49 Asia/Shanghai

Phase3 remains incomplete. Runtime/software commit
`2cf7c977f16535cc04f9d6cc2a469cd6b70bb190` passed both
[push CI](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49220522283)
and [PR preview CI](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49220527780):
**4209 passed / 36 skipped / 161 subtests**. Skips remain NOT EXECUTED.
The prior stale file-stdin test failure is retained; its repaired test is covered
by these runs. Canonical encoding now reuses `kernel.io`; no parallel protocol
or task-admission exception was introduced.

| Gate | Status | Verified scope and remaining gap |
| --- | --- | --- |
| G1 Environment Isolation | PASS | Qualified independent runtime with the explicitly approved named dependency-metadata exceptions; raw pip FAIL retained. PRoot is weak isolation, `security_boundary=false`. |
| G2 Camera Decoupling | NOT EXECUTED | Actual C1/C2/C6 independent readbacks exist, but the complete final-source camera matrix has not been independently qualified. |
| G3 Observation Quality Gate | FAIL | Q5/Q7/Q8 expected negative behavior verified. Q2/Q3 packaging failures, original Q6 missing input, and Q4 not executed prevent complete matrix acceptance. |
| G4 Isaac Lab End-to-End | BLOCKED | Full historical RGB/HDF5 readbacks passed; complete independent Judge input consumption and final-source Isaac production remain unverified. |
| G5 Regression & Documentation | NOT EXECUTED | Exact-runtime-source CI, Native431 production/verification and Native L4 Quick Check passed; final complete stage review and report remain incomplete. |

Native431 used `2cf7c97` for both production and a separate `reproduction.py verify`:
exit0/exit0,20 checks PASS. HDF5 SHA256
`b2b006d6f6f4db7c02c546c1860b2a530222c60578a38b6e97b90cd44ec1720b`;
verify SHA256 `a5b9685e69b8380a1110a67b0dd8d8e69a9f7c3e15714f4bdaf4bbfa43700114a`.
This is fixed short TCP movement and offline measured-state playback using a retained
checked scene, not full grasp, fresh scene qualification or online Isaac RGB.
Latest-source Native L4 preflight441 passed24 required checks with4 optional skips;
receipt SHA256 `cb9c53de27f45c88ac1a75ed3cbfe121accd96f30152e88d98101d87a08d7b54`.
Initial440 failed solely for an absent explicit output parent; it remains preserved.

Separate readback388 of historical Isaac335 completed READ_BACK:122 RGB frames
pixel-exact,37 numeric datasets,source clocks/extrinsics and tail[236,240].
Receipt SHA256 `e38266c7754b5cacb4da3bdd6047f2a8f526e95593a2d291ee5b0a81f897cf7e`.
C2 full readback400 also passed122 pixel-exact frames,61 each for
`camera.overhead` and `camera.side`, including source clocks/extrinsics and tail.
Receipt SHA256 `bd820c3bec33e8ea6c7f8b94c384d54c871d976805684dd1461385f08e64d5a3`.
Both used verifier source `10e2c19`; neither recertifies final-source production.
Original335 independent Judge failed its256MiB input cap. The user deferred
Episode-size investigation; that does not waive Judge input-use requirements.

Actual Q2-376 and Q3-358 failed with `geometry codec node cap exceeded`.
Q6-378 failed before physics because its transport-policy file was absent.
Independent matrix402 returned FAIL for missing Quality Receipts; it did not convert
capture failures into expected negative passes. Q5-379 correctly rejected0 actions/1
state with `EMPTY_ACTION_EPISODE`; quality SHA256
`89865016e571b4a06041082a20ce3f35d3921885128ad3b59d6ae382f4fd6782`.
Separate Q6 input434 repairs the missing file with byte-identical existing C6 policy;
latest-source CPU contract validation passed. Real Q6 recovery436 is only queued,
with a15:30 launch cutoff; no physics, quality thresholds or data budgets changed.

Evidence remains under the authorized server root below, in
`final-native431/`, `native-reproduction431/`, `final-native-preflight440/`,
`final-native-preflight441/`, `isaac335-readback-current388/`,
`c2-full-readback400/`, `quality-matrix-final402/`, `quality-q6-input434/`,
`quality-q6-repaired436/` and the original failed run directories.
The original Isaac409 process is running; independent411 waits for its result.
Three obsolete waiting launchers were stopped after exact process-identity checks;
exit-15 records and all raw evidence remain. Current runs were not restarted.
Server-local checked evidence archives are not confirmed external backups.

The user requires stopping before17:00 today for server imaging; planned stop is16:45.
Preserve interrupted work and mark BLOCKED awaiting server restoration at stop.
Phase4 waits for explicit user start. No final Phase3 freeze/tag or PR merge while
mandatory gates remain incomplete. This checkpoint is not a final acceptance report.

## Historical closeout evidence — superseded checkpoint

The following section preserves earlier results and the pending/gap states recorded
at that checkpoint. It is **historical, not current status**. The current checkpoint
above supersedes its pending statements for readbacks354/388/400 and Native391/431;
all original failures and source scopes remain unchanged.

Software commit `10e2c198479ab465453fd899064e6c229f646a25` passed both
[push CI](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49197008266)
and [PR preview CI](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49197015547):
**4132 passed / 36 skipped / 161 subtests**. Skips remain NOT EXECUTED.
These are software results, not Isaac/GPU or task acceptance. Earlier
`a159b99` CI results remain historical. The executable-Python `source`
clarification and subsequent Episode-lifetime repair do not weaken Judge audits,
source validation or task/quality thresholds.

Under runtime source `edf1d42a1c8236d23255bf026eacbd04d28cf3a2`, C6-283 produced
241 states, 240 actions and 122 original RGB/native-ID frames (61 per camera).
Quality review admitted useful state-action data and both image streams; producer
and separate full readback294 verified HDF5 pixels, state/action source bindings,
clocks, extrinsics and final action intervals. Independent readback SHA256:
`d1f0a9cd6052f6bbf8e5f4ec68d6109e440f636b9c55d7cff7d7e82770ab8969`.
HDF5 SHA256:
`30c1baf6fc5f396202a02d968e31ff0fc73ca02203dadc6f39b477d7fc28d2fb`.
The task execution remains `timeout / LOCAL_IK_NONCONVERGENCE`; outer CLI exit2
is preserved. Valid data flow is **not task success or full Phase3 acceptance**.

Historical Native284 producer and independent verify passed 20/20 checks.
Verify SHA256:
`0f50263a28998c94008bef69b46267f1cd50cabf367c9b777799832b49c981d6`.
This is a fixed-scene short TCP, PRoot and offline state-replay reproduction,
not grasp success, online Isaac RGB or action-replay qualification.

Actual motion324 recorded 241 measured cycle-end states and 240 control attempts:
TCP displacement14.093mm, requested-target error9.948mm versus original4mm
position tolerance. Motion timed out; effective joint-limit violations were zero.
Independent matrix composition verified the wrist mount across this diagnostic's
241 states, **not a replacement for original C6 source-bound mount review**.

Real FYP planning and Judge generation now execute through the original entries.
Judge329 failed independent boundary review; Judge330 returned prose in `source`
and failed Python syntax audit. Both failures remain. After the schema clarification,
Judge332 froze, but its TaskIR lacked the block role required by the Isaac entry.
A new request333 explicitly declared that role; original planning and independent
Judge334 generation/verify/bind passed. Its freeze SHA256 is
`0c399f3b82b5d0c5774ae3462e504f3ebdf743430442609aa955a5d815f057c1`.
Original Isaac335 ran on `a159b99ee2c3367634b49ef9066dfe4799462aa4`, not the
software commit above. RTX child exited0; outer command exited2, retaining
`timeout / LOCAL_IK_NONCONVERGENCE` and complete241-state/240-action trace.
Producer full readback returned `READ_BACK`:122 RGB frames pixel-exact,
37 numeric datasets, source clocks/extrinsics, endpoint240 and interval[236,240].
HDF5 SHA256: `7a70e45908ce5b1c3e377205a4abee6ae382279a76b7c05343137f62482856c6`.
Completion SHA256: `65f19cdefe07ad15ea7cdc8591fceca7068b1f77be7d795bce1c2534c48d23898`.
This is producer readback, not task success, current-source production or separate
independent acceptance. Independent354/current388 remain pending. C2 export340
was active at02:49:13UTC; current Native391 is queued. Original data remain unchanged.

Original black-frame C6-253 and all failed environment/media attempts remain.
Official Sim smoke289 RGB/native Instance Segmentation passed, but that minimum
rendering smoke is not Lab physics or G4. Server full-software331 failed with an
incomplete private FFmpeg loader; its original results are retained. Per-process
loader recovery passed11 image and68 camera tests. Full-software336 subsequently
finished with9 failures,4106 passes,28 skips,7 errors and161 passing subtests.
The failing environment used FFmpeg4.4 without `-fps_mode`, lacked `curl` on PATH,
and did not explicitly configure Native EGL. A new isolated-process recovery341
used existing private FFmpeg7.0.2/curl7.81 and the qualified EGL library closure:
all84 tests in the six affected files passed (301.92s, exit0). No source, assertions,
global environment or original data changed; the full336 failure remains preserved.
Recovery341 stdout SHA256:
`6a9772e1cc64d37863a8dec62d2cea06a9b4d58d16bb7950dbcc77f605e9d33d`.
Full software342 is queued behind actual335/340 terminal records and a memory guard;
it has not yet executed. Targeted recovery is not a full-suite PASS.

Private evidence is under the authorized persistent experiment root
`/opt/data/private/datafarm-i04-resume-20261211/evidence/`:
`isaac-c6-run283/`, `c6-283-readback294.json`, `native-reproduction284/`,
`native-recovery284/verify.json`, `motion-calibration324/`, `judge-flow328/`,
`judge-build330/`, `judge-build332/`, `judge-flow333/`,
`judge-episode335-input/`, `isaac-judge-episode335/`, `full-software336/`,
`software-environment-retest341/`, `full-software342/` and `quality-negative339/`.
These require authorized host/archive access; persistence on the server does not
prove an independent backup. Inspect original process/ledger state before any retry.

G1 is a limited PASS with approved named metadata exceptions; raw pip-check FAIL
remains retained and PRoot is not a strong security boundary. G2–G5 remain
incomplete: camera/quality matrix, recorded Judge verdict, separate independent
readback, current Native reproduction, archive and final audit. **Phase3 is not frozen.
Phase4 is BLOCKED awaiting the user's explicit start**, even if Phase3 later passes;
no automatic Phase4 branch, experiment or training is authorized.
Historical entries below retain their original source-scoped meaning.

> Sections below are historical, source-scoped snapshots. Live/pending wording
> describes its recorded checkpoint, not present status. The latest update
> supersedes status only; original results and failures remain retained.

## Latest verified closeout status (2026-12-13)

### Current source and completed software checks

The clean source `fb97df90fafb302b865272f38f4930d7bcb0e17e` passed the
independent server software259/262 checks: **4063 passed /21 skipped /161 subtests**
in1233.53 seconds, with separate pytest/standing/audit/import/diff exit codes all0.
The skipped checks remain NOT EXECUTED. Software summary SHA256:
`808894337bee1a88126e3029cf288fb4a8d8a8d2f1c1a396dfee47bdf27706d6`.
Both [push CI](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49120937438)
and [PR preview CI](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49120941240)
succeeded on this source. These are software results, not Isaac acceptance.

Native266 on the same source completed producer and separate verify with exit0,
**20/20 checks PASS**. Verify SHA256:
`0bceb6685cf9e4a9073a2d1d2b78a4f4c28ca596be1ef08cdc1c67682756dda7`.
This covers the retained checked scene, short TCP movement, explicit PRoot weak
isolation and offline state playback; it does not certify grasping or online Isaac RGB.

### Isaac closeout evidence remains partial

Original C2-234 published a sealed Episode, RGB/native-ID capture and RenderManifest
before its original6600-second worker timeout. The separate Quality evaluation
completed: State-Action pass with75 useful actions, RGB pass and both overhead/side
pass, with61 frames per view including terminal step240. Quality receipt SHA256:
`3aa5998a82ffa7e6f149cafeb3df887a45ce507f7ab6936912de63ff712403e0`.
The task's `LOCAL_IK_NONCONVERGENCE` failure and worker timeout remain failures;
this quality result does not turn the original runtime into PASS. C2 HDF5 and
independent readback are not yet complete.

Original-data C1 export240 finished with exit0. HDF5 SHA256:
`f83c43a89b71901f9d028e5e66f5717b988f93cbb4c0b6274efc967a6e0aee1b`.
A separate lightweight structural read found241 states,240 actions,61 original
RGB frames, increasing timestamps, terminal step240/time2.0 and the final mapped
frame interval[236,240] covering action[239,240]. This is **not** complete external
source/pixel verification; full independent readback remains pending. The structural
receipt SHA256 is `5926bc31dea576af182317194961a83354effa16c77c09df2dc20e56a6c2491b`.
The subsequent full independent readback240 finished with exit0 / `READ_BACK`
in1973.776 seconds, comparing all61 RGB frames pixel-exactly plus source-bound
state/action data, clocks, extrinsics and final intervals. Readback SHA256:
`c8eb178636245444924e42c103c94ac7960d89ff45e6ca4bea5339dbe0990a0b`.
The original-data integrity recovery ledger is complete; original producer failure
remains unchanged. This supersedes the pending readback note above, not full G4.

On2026-12-14, a fresh environment inspection found the former private graphics
root absent and its ICD/libGL references unresolved. New C6-253 reported Vulkan
`ERROR_INCOMPATIBLE_DRIVER` and GPU Foundation initialization failures. The cause
of the missing directory is unknown; this is not evidence that the installed driver
changed or CUDA computation failed. New RGB runs require restoring and validating
the exact-driver private user-space graphics closure, without changing system
Python, CUDA, driver or MuJoCo. Original C1/C2 pixel evidence remains preserved.
Q5-247 correctly rejected its actual empty-action Episode, but its unreliable
segmentation cannot establish a clean RGB negative or full G3/G4 acceptance.

Q3's new opaque-occluder scene passed actual Newton/MJWarp scene check265, including
settling and penetration (maximum0.000242m). Its actual capture is not yet executed;
nominal ray intersection does not prove visibility. Q2 full occlusion, Q4 transient
occlusion and Q6 partial-static cases, the complete C6 chain and Isaac Judge flow
still require evidence. G2/G3/G4 and final G5 closeout are therefore incomplete.

Private evidence paths below the authorized server evidence root are
`software259-summary.json`, `native266-verify.json`, `c2-234-quality270.json`,
`c1-221-export240/` and `c1-240-structural272.json`. Preserve original runs and
unknown renderer metadata. None of these results authorizes Phase3 freezing or
Phase4 execution. The earlier entries below are historical source-scoped results,
not current pending software checks.


Independent server software249 on `89842901ebca57fe7bf113bc681045790f01bdd0`
completed **3934 passed /21 skipped /161 subtests passed** in1221.93 seconds;
pytest, standing rules, instruction audit, import contracts and diff each exited0.
Its software-only ledger was separately finalized. Summary SHA256:
`85ffb23de75e358fceaab094e404f021831ab1e6d36c8e795296b77fb1b056c5`.
This supersedes pending status for that exact source, not the preserved failures
or later source changes. Documentation-only `fe20ce5` also passed both CI runs
49113746941 and49113754462.

C6-230 subsequently hit its original **6600-second child timeout**. The sealed
Episode was independently stream-hashed as
`87679a56fb8ce38e916ae25068f4cea9f2064f1e7cb0c0b73a4129bc3000f55a`
(2,234,587,332 bytes);122 raw frame journals include both terminal step240 views.
Capture finishing, quality, HDF5 and independent readback were not completed;
readback231 returned96 / NOT EXECUTED. Receipt SHA256:
`f6d3e48bad69b1ae5c5ff40203cac612f98563e09432c1ca9980f16a38b8094b`.
Original timeout and pixels remain untouched. C2-234 started after this terminal
state; neither its live execution nor saved C6 data establishes full G2/G4 PASS.



Test-isolation source `89842901ebca57fe7bf113bc681045790f01bdd0` passed both
[push CI](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49111087178)
and [PR merge-preview CI](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49111090659).
It only runs the parent launch-failure probes through the existing fresh-interpreter
contract; production foreign-USD rejection and original assertions are unchanged.
Independent Windows review verified clean and polluted parents (each3 passed /
4 Linux-only skips) and11 guard-negative tests. This is CPU test-isolation evidence,
not native-library, Linux process-cleanup or actual RTX qualification.

Keep the newer server failures alongside earlier green runs: software244 on
`ff75e263275faa5fdb846607fabcec028a73d2b7` returned3 failed /3931 passed /
21 skipped /161 subtests in1220.40s; software246 on
`e47ccabbdc3a6129291213dce9f98d4093a5784e` returned2 failed /3932 passed /
21 skipped /161 subtests in1225.18s. Each had pytest exit1 and four other check
exits0. The first also contained the stale transport spy repaired in `e67e14e`;
the remaining inherited-USD launch-fixture failures motivated `8984290`.
Original failures are not reclassified as passing. New-source software249 is
running separately; it is not yet a completed full-server validation.
Private summaries beneath the server evidence root are `software244-summary.json`
(SHA256 `d834a1366e897107a4fd41ae26fedfe3366878a65c956b721d556ccacd5b7c9c4`)
and `software246-summary.json`
(SHA256 `0f095144a009114313cf854430433162e7a47049d7fa0d9cc9af78e771975645`).

At13:08 UTC, C6-230's original worker remained alive and its full canonical storage
stream grew from1.929GB to2.123GB. This is observed writing progress, not a sealed
Episode/HDF5/readback certificate. Later memory-lifetime changes were not applied
to its running checkout. The planned Q6 motion/static/motion diagnostic has only
CPU contract validation: its8GiB serialized budget does not establish that full
solver-tree allocation, copying and independent reload fit the47.94GiB cgroup.
It remains unexecuted pending resource qualification, without reducing observations
or weakening the static classifier. Jump-host archival recovery was unavailable
on this check; persistent server source evidence remains protected and separate
backup is unverified.


Software source `f48c5c83856b1258f29e36d08d50f39a0614fca2` passed both
[push CI](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49099615665)
and [PR merge-preview CI](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49099621103).
The clean server `software-validation232` on that source returned **3922 passed /
21 skipped / 161 subtests passed** in 1224.58 seconds; pytest, standing rules,
instruction audit, import contracts and Git diff each exited zero. Skips remain
unexecuted. Earlier test-spy failures retain their original source and results.
Later source edits require their own affected validation. Source `4ef6b9f`
also passed [push CI](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49103128106)
and [PR merge-preview CI](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49103131904).
Its independent server full-suite run241 completed **3925 passed / 21 skipped /
161 subtests passed** in1217.72 seconds, with all five check exits zero. Later
measurement-owner and owned-worker cleanup changes have their own CPU checks;
full validation of those later sources remains separate.

Native233 production and separate-process verification on `f48c5c8` both exited
zero, with **20 readback checks PASS**. HDF5 SHA256:
`c43e50038d244e883ce5c6ff00cd4668478032f149670b9541517519fc3c285a`.
This remains a historical fixed two-block, host-authored short-TCP diagnostic
and offline Native state playback, not CaP generation, grasp success or Isaac RGB.
Its Judge rebuild replays frozen historical author/reviewer responses, with no
new provider requests; this is not current FYP Judge generation.
Private receipts are `evidence/native-reproduction233`, `native233-verify.json`
and `software232-summary.json` beneath the authorized server root
`/opt/data/private/datafarm-i04-resume-20261211/`. These are private retrieval
locators, not public links or portable installation dependencies.

The official independent Lab3 / Sim6.2 environment has source-bound qualification
with **explicitly approved named dependency exceptions**. Raw pip check remains
FAIL; approved-policy qualification is a separate result, not dependency PASS.
PRoot is weak isolation, `security_boundary=false`. The older BLOCKED/unwaived
statements below describe their historical source and audit date only.

Full **G2/G3/G4 remain incomplete**. C1-205 (`ec78de4`) captured 61 raw RGB/native-ID
sidecars, then its child exited **-9 (SIGKILL)** during full measurement canonical
encoding, before sealing/export. Independent readback206 exited96: NOT EXECUTED,
not a readback PASS. The container's observed cgroup-v1 memory limit was
51,472,498,688 bytes (about47.94GiB), with a peak at the limit. Host `free` output
is not the container quota. A same-container OOM record exists; exact PID/time
correlation remains unverified, so SIGKILL alone is not labelled proven OOM.

C6-215 (`5183e09`, freshly checked synthetic wrist optical fit) captured 100
combined-view sidecars, then exited1 with `CAPTURE_FRAME_BUDGET_EXHAUSTED` during
terminal capture. `max_frames` counts **all views**, not frames per camera. No
sealed Episode or HDF5 exists. This is an output-budget failure, not evidence of
bad physics, CaP failure or completed C6. Both failed runs and raw captures remain
in the original server evidence directories. No sampling or acceptance criteria
were reduced. New recovery runs must use fresh IDs and preserve parent lineage.

Recovery C1-221 on `a962c73` sealed an Episode with240 actions/241 states and
61 raw RGB/native-ID captures. Its recorded execution is `timeout` with
`LOCAL_IK_NONCONVERGENCE`, not task success. Separate quality evaluation passed
State-Action (75 useful actions) and RGB/camera.overhead. The runtime child then
terminated with **-9 SIGKILL before HDF5**; readback223 exited96 and was
**NOT EXECUTED**, not an alignment failure or PASS. Exact OOM PID/time correlation
remains unverified. Only the identity-verified orphan exporter belonging to this
run was terminated; original sealed data, captures and failure receipts remain.

C6-230 on `2efc7b5` has started actual GPU execution; its combined frame budget
was raised from100 to1000 without changing capture density, physics or quality
criteria. C2-234 on `f48c5c8` and readback235 remain serially queued behind
C6/readback231. Recovery240 separately exports the unchanged C1-221 sealed data
to a new directory after those runs; it is not recapture and cannot erase the
original terminal failure. No live checkout was switched to apply later fixes.
None of these pending runs is a completed GPU/HDF5/readback certificate.

Separate current-evaluator revalidation236 of the unchanged complete historical
C1-168 capture returned Q1 RGB/State-Action pass, Q7 missing-segmentation RGB
abstain and Q8 corrupted-time RGB fail, as expected. Q7/Q8 are labelled derived
negative inputs, not simulator faults. The original Episode/pixels/IDs remain
unchanged. These three checks do not complete Q1-Q8 or qualify the new C1 run.

Formal real FYP Judge flow243 on `4ef6b9f` used separate gpt-5.4 author and
reviewer calls, froze after7 deterministic positive/negative/error controls,
and passed separate CLI bundle verification. It evaluated the actual Native233
26-state/25-action Episode as short-TCP success (measured displacement0.009959 m).
The host controls are explicitly historical synthetic counterexamples; this is
not grasp success or an Isaac-bound Judge certificate. Parent242 reviewer rejection
over the intentional malformed-IR control interpretation remains preserved;243
clarified that control identity without changing its contents or task thresholds.
The private summary is `evidence/judge-flow243/summary.json`, SHA256
`8d4c9e0286bdcb3b934e3ab550d30799bbb603f4159773c24f25b332a6086b37`.

C2, the full Q1–Q8 matrix, Isaac-bound Judge flow, and final independent
stage review still require completion. CPU/Native success, raw pixel samples and
larger budgets do not certify these gates. There is no final tag or Phase4 start.

## Maintained guides

- [Native minimal reproduction and Phase 2 guides](../reproduction/06-reproduction-entrypoints.md)
- [Environment isolation/readiness](iteration-04/01-environment-isolation.md)
- [Camera/HDF5 contract](iteration-04/02-camera-contract.md)
- [Image capture and preprocessing](iteration-04/03-image-preprocessing.md)
- [Observation Quality Gate](iteration-04/04-observation-quality-gate.md)
- [Isaac online qualification](iteration-04/05-isaac-lab-e2e.md)
- [Action-driven replay](../reference/action-replay.md), [PRoot runtime](../reference/proot-runtime.md)

## Portable minimal Native/PRoot reproduction

Use a complete Linux/WSL checkout, a qualified Native environment and restored
resource closure; assets are not bundled. PRoot is explicitly selected, not a
fallback after failure. Provision an acknowledged runtime JSON on the host.
Production and independent `verify` must inherit the **same qualified private media/NVIDIA loader environment**.
The host supplies `HOST_NATIVE_TOOL_PATH` (tool directories) and
`HOST_NATIVE_LIBRARY_PATH` (the complete qualified library search path, retaining
required existing loader paths). Do not copy another server's literal paths. Keep
any host-qualified `__EGL_VENDOR_LIBRARY_FILENAMES` setting in both invocations.

```bash
set -euo pipefail
export PYTHON=/absolute/path/to/qualified/native/bin/python
export RESTORED=/absolute/path/to/restored-native-resource-closure
export EXPERT_RUNTIME=/absolute/path/to/proot-runtime.json
export OUT=/absolute/path/to/new-run-directory
export PATH="${HOST_NATIVE_TOOL_PATH:?supply qualified host tool directories}:$PATH"
export LD_LIBRARY_PATH="${HOST_NATIVE_LIBRARY_PATH:?supply complete qualified host library path}"
export MUJOCO_GL=egl PYOPENGL_PLATFORM=egl
# OUT and all receipt paths must be new; never overwrite a prior failed attempt.
test ! -e "$OUT"
test ! -e "$OUT.ffprobe.log"
test ! -e "$OUT.ffprobe.exit"
test ! -e "$OUT.ffmpeg.log"
if ffprobe -version >"$OUT.ffprobe.log" 2>&1; then
  printf '0\n' >"$OUT.ffprobe.exit"
else
  rc=$?; printf '%s\n' "$rc" >"$OUT.ffprobe.exit"; exit "$rc"
fi
ffmpeg -version >"$OUT.ffmpeg.log" 2>&1
"${PYTHON:?}" tools/reproduction.py preflight --profile native-mujoco --level 3 \
  --restored "${RESTORED:?}" --expert-runtime "${EXPERT_RUNTIME:?}" \
  --output "${OUT:?}.preflight.json"
# A nonzero exit stops this sequence; inspect each receipt before proceeding.
"$PYTHON" tools/reproduction.py native --restored "$RESTORED" \
  --expert-runtime "$EXPERT_RUNTIME" --output "$OUT"
"$PYTHON" tools/reproduction.py verify --run "$OUT" --output "$OUT.verify.json"
```

For an existing production run, recover its recorded qualified environment and run
only `verify` with a **new receipt path**; do not repeat production to hide a verifier
failure. `ffprobe -version` must itself return zero before continuing. Its log/exit
and every subsequent CLI exit are separate evidence, not the exit of the last
command. The output parent directory must already exist.

This is a short fixed-scene infrastructure probe, not complete 47mm block grasp,
new asset discovery, CaP generation, Holdout or Isaac acceptance.
PRoot reports weak isolation and security_boundary=false; bwrap compatibility is
retained for legacy runs, not certified equivalent to PRoot.

## Retained historical scene compatibility

When the restored archive contains the historical `tabletop` mount layout rejected
by current scene planning, explicitly select `--retained-checked-scene` on the
`native` command above. The default remains a fresh strict plan/check; there is no
automatic fallback. Use a new output directory and the same separate `verify`.

This mode authenticates the original resource closure, layout, plan, check,
SceneGraph, runtime, wrappers and migrated packages, and preserves their bytes
apart from declared host locator rebinding. Its recorded stage is
`retained-scene-validate`, **not** fresh `scene-plan` or `scene-check`. The factory
uses the authenticated frozen geometry; compatibility is limited to the historical
surface-mounted tabletop probe and seed 101. Tampered or incomplete evidence fails
closed. It does not qualify a new scene under current planning, certify physical
quality, or satisfy whole-stage acceptance on its own.

## Export entry points

- Archival: `PYTHONPATH=src python -m datafarm.entry.episode_export` with
  `--store`, `--episode-ref`, `--output`, optional `--render-manifest`, repeated
  `--variant`, `--verdict` and `--manifest`. The CLI has no `--camera-id` flag;
  explicit `camera_ids` selection is the `write_episode_hdf5` Python API.
- Online Native: `datafarm.adapters.export.hdf5_native_online.write_native_online_hdf5`;
  source validation is separate from the archival offline `/2` terminal subgroup.
- Qualified samples: `tools/observation_quality.py` then
  `PYTHONPATH=src python tools/export_quality_sample.py`, with sealed Episode,
  spec/capture refs and separate review. Archival export alone is not training admission.
- Offline views: `tools/render_episode.py spec` then `render`, from recorded state
  and explicit RenderSpec; not action-driven replay or online capture.

## Historical evidence-backed scope

| Area | Recorded result and limits |
|---|---|
| I03 contact chain | Manual 1/1 and repository CaP development 3/3 initial success in one fixed Native scene. Three CaP trajectories had identical canonical states: not independent generalization or Holdout. Soft mimic qualifications retained; speed compliance deferred, not certified. |
| Historical Native05 smoke | Source `d100b239`; server Native05 producer exit0. Independent verify05 exit2 / FAIL: `ffprobe` could not load `libavdevice.so.58`. New verify06, on the **same unchanged Native05** with the producer's qualified private library environment, exit0 / 20 checks PASS. Three streams each contain seven periodic frames plus a distinct terminal frame; terminal pixels/time/extrinsics and the last action interval/tail mapping pass. 26 states/25 actions, short TCP motion, offline state playback. Periodic RGB is legacy decoded MP4, not original online RGB; visibility NOT ACCEPTED. |
| Historical software at `d100b239` | Source-bound push CI [48830734696](https://github.com/Marcoskk7/datafarm-lite/actions/runs/48830734696) and PR CI [48830747633](https://github.com/Marcoskk7/datafarm-lite/actions/runs/48830747633) both SUCCESS: **each** 2990 passed / 36 skipped / 161 subtests passed. Push tested `d100b239`; PR tested merge preview `744093398e70ac51a3fcad7d6b10c1fbebf5a087` into main `b1be2eb`. Historical targeted regression 454 passed/3 skipped retains its original source scope. Skips are not passes; hosted CPU CI does not certify Isaac/GPU. |
| G1 environment / G4 Isaac | BLOCKED. Fresh inventory: CPU venv raw pip PASS, old Isaac interpreter dangling / pip UNAVAILABLE, another private venv has no pip/Isaac/Torch. A complete qualified Isaac environment and its raw pip check are NOT EXECUTED. Private Vulkan/EGL probes are not Isaac RGB; official dependency-policy conflicts remain unresolved and unwaived. |
| G2 cameras / G3 quality | Software verified; genuine Isaac C1/C2/C6 and Q1–Q8 full capture/readback NOT EXECUTED. |
| Historical G5 evidence | Native05 independent readback now passes under the qualified loader environment; the original verify05 failure remains preserved. Independent guest diagnostic review passed 57 consistency checks, including actual UID/interpreter/sys.path/sysconfig and ten sampled module paths/hashes. Server L4 preflight on the original Native05 passes (25 checks PASS (24 required and one optional); four optional skips). Core doctor, context CLI, Native migration and source-bound software checks pass within their stated scope. Final documentation-only follow-up CI and G5 closeout are tracked in [Draft PR #60](https://github.com/Marcoskk7/datafarm-lite/pull/60). This is not all-module execution or a model Agent tool-loop certification. |

## Historical Native13 closeout

On source `77d5f607c2475e6ea8ac8ea27d800d7550cc5fdb`, a **new clean server
checkout** ran Native13 production and a separate-process `verify`: both exit0;
all six production stages and all **20 readback checks PASS**. L4 preflight
returned exit0 with **25 PASS / 4 optional SKIP** (24 required checks pass).
Explicit PRoot canaries include worker IPC and the post-IPC timeout negative.
The unchanged source's push CI [48878547245](https://github.com/Marcoskk7/datafarm-lite/actions/runs/48878547245)
and PR merge-preview CI [48878557907](https://github.com/Marcoskk7/datafarm-lite/actions/runs/48878557907)
both completed SUCCESS: **each** 3059 passed / 36 skipped / 161 subtests passed.
The PR tested preview `ff30582`, not a merge into main. Skips remain skips.

This is one historical fixed **two-block scene**, 26 states / 25 actions over
0.208333 seconds, using the retained host-written TCP diagnostic expert, **not
new CaP generation or complete grasp/lift/carry/release**. Three offline streams
(head, left wrist, third person) each have seven periodic frames at steps
0,4,...,24 plus a distinct terminal frame at step25. Periodic RGB is
`legacy_decoded_mp4`; it is not original online PNG capture. Terminal pixels,
time, extrinsics and the final action interval/tail mapping pass independently
of the periodic-frame array. No Isaac RGB/Instance or visibility admission is
claimed. The ledger closes as **complete_with_gaps**, with admission **skipped**;
`verify` success is not dataset admission or whole Phase 3 completion.
The transferred Native13 receipts do not separately certify actual guest
`sys.path`/`sysconfig`/module origins; earlier guest diagnostics keep their
original source scope. The producer has two persistence observations; the
short-lived verifier completed with exit0 before a second live observation.

The independent audit report and raw receipt archives are retained outside Git
under `closeout-native-current-20261212-13` and its sibling `-review`, beneath
the private evidence root given below. Original Native05 failures are unchanged.
G1 and G4 remain **BLOCKED**; real Isaac G2/G3 are **NOT EXECUTED**. G5 has current
software and scoped Native evidence, not an Isaac-stage certificate. Fixed Lab
3.0.0 remains preferred; the unwaived Sim6.2 urllib3/fsspec dependency conflict
and genuine environment/camera/quality/data tests still prevent final freeze.

Action-driven physics replay reapplies recorded applied actuator inputs; offline
state playback sets recorded states to render without physics replay; online RGB
captures the advancing simulator. Their results cannot substitute for each other.
Archival export is not training admission. Quality Gate is opt-in and source-bound;
missing reliable segmentation abstains. Projection checks only detect out-of-frame
geometry, not occlusion. Automatic VLA crop selection remains unimplemented.
H3/PI0.5 layout and preprocessing remain consumer-specific; no Depth training here.

## Integrated-source retained reproduction

On source `7b549ec5e900859554e117c538d2985e14ca09dc`, a clean server Git checkout
executed `native --retained-checked-scene` and a separate-process `verify`, both
exit0. The HDF5 SHA256 is
`78cae8e3757383f1853652819fa1aefef858f83d5170679c22b5008c1394677a3`;
Episode SHA256 is
`22530aea83571ddccdd112efef61602389f620d7ce6a23a0b128332fce93468a`.
The explicit PRoot runtime and frozen historical scene are authenticated; this is
short TCP execution plus offline state playback, **not fresh scene qualification,
online RGB, visibility admission, complete grasp or whole Phase3 acceptance**.
Original failures are preserved. Raw receipts are in `native-reproduction82/` and
`native82-verify.json` under the private server evidence root described below;
the transferred archive is `native82-closeout.tar.gz`, SHA256
`41770c1714376326b18a302f9f1e8cd963ff69c7171929560cd7e6945c7812b5`.

## Original evidence and recovery

Historical reports, failures, logs and diagnostic scripts were removed from the
current tree, not Git history. Public immutable source:
[d064f27 snapshot](https://github.com/Marcoskk7/datafarm-lite/tree/d064f27d13f6c5746ccbac8c0225d502278a476f).
[Research reports](https://github.com/Marcoskk7/datafarm-lite/tree/d064f27d13f6c5746ccbac8c0225d502278a476f/docs/research)
and [I04 raw evidence](https://github.com/Marcoskk7/datafarm-lite/tree/d064f27d13f6c5746ccbac8c0225d502278a476f/evidence/phase3-iteration-04)
retain their original scope; no result was retroactively upgraded.

```bash
export ARCHIVE_PATH=/absolute/path/outside-checkout/new-phase3-history.tar
git -c core.autocrlf=false archive --format=tar --output="${ARCHIVE_PATH:?}" \
  d064f27d13f6c5746ccbac8c0225d502278a476f \
  docs/research docs/phase3 evidence/phase3-iteration-04
```

The fixed commit recovers only files actually committed; it cannot recover private
raw assets/Episode/HDF5/Judge payloads never committed. `core.autocrlf=false` keeps
archived text byte-identical to Git blobs, including on Windows.

Additional private native04 receipts (not part of that Git snapshot) are preserved
at `/opt/data/private/datafarm-i04-resume-20261211/evidence/native-proot-reproduction-04`
and `native-proot-verify-04.json`; local copies of verify/preflight are under
`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality/merge-proot-20261211/`.
These private locations require the original host/archive, not public download access.
HDF5 SHA256 `0d0c28bc689baf5d36d96a8f2c097c0871fcbcae78d176362aab8f554e6c97c8`;
Episode SHA256 `c83b6c1f6eaeb615fdd16257cdf8be8ee6bb41a8c4c7239d1eb2c3e7d7f7ebb0`.

Current-source Native05 evidence is separate from the historical native04 archive:
server run `/opt/data/private/datafarm-i04-resume-20261211/evidence/native-proot-reproduction-05`,
receipts `native-proot-verify-05.json` (FAIL) and `native-proot-verify-06.json` (PASS)
as siblings under `/opt/data/private/datafarm-i04-resume-20261211/evidence/`,
not inside the production run directory. The local raw receipts and `native05-run.json` are under
`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality/closeout-resume-20261212-02/`.
They require the authorized host or private archive; they are **not** contained in
the fixed historical Git snapshot and are not public download links.

- Source: `d100b2393889a6f4ce91bcf736f2d9ad4f06cceb`; main ancestor:
  `b1be2eb60dba82be6bab3536688ba42fe72381d5`.
- Native05 HDF5 SHA256: `3d78c1d0ae628e2f500b424c9454005f47681c965f16bf201d7aab84d382a80b`.
- Native05 Episode SHA256: `9f586a3d547acab821a1bab36d74d26feae190561b9c0728940e3ee475a15e50`.
- Original verify05 receipt SHA256: `dce83bcc3aa57f5f3c7e8219e998bc2a62201e8433cc4523c4f98725b162a348`.
- New verify06 receipt SHA256: `4da91c538d0ee5393daf166b4c5da28440988713c0dadd1b5982e992f419d224`.

The matching HDF5/Episode hashes bind both verifications to the same data. The
verified recovery restored the producer's full explicit media/EGL environment,
not just one variable. It changed no source, actions, pixels or acceptance criteria;
it neither erases exit2 nor recertifies historical runs. The corresponding historical CI receipts are preserved separately under the sibling
`closeout-resume-20261212-01/` private archive.

The independent guest diagnostic used the repository shared `scene_proot.expert_command`
launcher, with UID/GID 65534 and cwd `/work`. Its ten sampled module paths/hashes
match the recorded stdlib manifest. `os` has a frozen origin: the visible disk
`os.py` hash does not prove that file executed. Existing pyc/ZIP and all future
imports are not exhaustively certified, and the trusted diagnostic is not a model
Agent tool loop. The separate review and its 57 checks are retained as
`native05-guest-independent-review.md` / `.json` in the current private archive.
PRoot remains weak isolation with `security_boundary=false`.

The server L4 readback (`native-proot-l4-05.json`, a sibling of the run) returned
exit0 with 25 checks PASS (24 required and one optional) and four optional SKIP. It reused the original
Native05 as `--run-proof`; it did not repeat production. SHA256:
`b7a4c754d4ea7a99624502079950dc3680e683473aece6688a4d70ac578a50c0`.
This is the selected Native infrastructure Quick Check, not Isaac qualification.

## Native13 historical evidence locations

Authorized server checkout:
`/opt/data/private/datafarm-i04-resume-20261211/native-proot-checkout-13`.
The new run is `evidence/native-proot-reproduction-13`; independent
`native-proot-verify-13.json` and `native-proot-l4-13.json` are siblings under
`/opt/data/private/datafarm-i04-resume-20261211/evidence/`.
The final ledger is `current-native-ledger13/PRUN-20261212-0625-native-current13`.
These private paths require the authorized host/archive, not public access.

Private local evidence root:
`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality/`.
`closeout-native-current-20261212-13/readback/` contains the public-data subset
(no protected Judge), source calibration refs, HDF5 and receipts;
`closeout-native-current-20261212-13/final-ledger-readback/` contains the separately
finalized ledger. Raw assets
and protected Judge remain in the original server run/resource archive.

- Producer source: `77d5f607c2475e6ea8ac8ea27d800d7550cc5fdb`.
- HDF5 SHA256: `c5ad1b6cc1e422554c65ac6ec7682b4fb70622ef94ee7f1257ec06cd0c22c3b6`.
- Episode SHA256: `5639a576b3590d52834e630849feec9ce1c38f3741fe0890b560c34d12b7dc58`.
- Independent verify SHA256: `52ebf89cf222d08aead931ccf392dad62e33a15fc7ea5005c74151a212ba7d31`.
- Public readback archive SHA256: `f7b94dbb72ffb6a93138ca49fa8db4b1e0245356b70ca134bfd66e23fd7c3fec`.
- Calibration/SceneGraph archive SHA256: `7a75d858f8c3619200170037c7e7bc9d3d07109b6fbc72f5862be21272140c83`.
- Final ledger archive SHA256: `3397320eb6094c49a7a93c75b42b5b853bddc15fc1b365055d8939bc371784c2`.

The initial local public subset omitted the actual sealed RenderSpec, so its
first independent source-image audit failed for missing artifact. Receipt24
separately restored the unchanged 1244-byte RenderSpec with SHA256
`7785bfc48d8bf8cbd2a34e226cb5f99844545eaa070887860dffa349ba9fd899`.
A new audit then passed all three streams. Six negative copies (one periodic
and one terminal pixel mutation per stream) were rejected at the actual pixel
comparison; six metadata copies were rejected for terminal/tail/step/time/pose
changes. The original missing-dependency failure remains; it does not count as
a valid pixel-negative test. Source capture and HDF5 were never modified.

Use the verifier-only recovery command above with the existing Native13 run and
its recorded qualified host tool/library environment. Do not rerun production
merely to replace an incomplete or failed verification. This evidence does not
recertify earlier runs or transfer Native physics/RGB qualification to Isaac.


## Source-bound final validation
Production fix `70c3b1d` passed396 affected tests in104.97s, including4 new boundary cases; all4 fail against the old implementation. Independent code review confirmed the repair. Docs commit `a973d2e` passed both full CI workflows [49756910376](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49756910376) and [49756921108](https://github.com/Marcoskk7/datafarm-lite/actions/runs/49756921108):4775 passed,37 skipped,161 subtests in642.08s. New source/receipt re-evaluation of the unchanged686 Episode passed; a fresh, separately named HDF5 was exported and independently read back334 pixel-exact samples, source interval0..661, SHA256 `d9a057303466940ee3cdc126b81c3c655a184b49fef5d17ede647eda487dabea`. Original HDF5 and receipts remain unchanged. Old-receipt/new-code and new-receipt/old-HDF5 attempts were correctly rejected by source bindings; they are not successful replays.

Server full691 is a retained environment FAIL (126 failed,4549 passed,29 skipped,108 errors,161 subtests,841.24s). All234 failed/error nodes report the same FFmpeg loader failure: scoped dynamic sysroot ffmpeg preceded the existing static binary and could not resolve libpulsecommon-15.99.so. The initial nine-file retest with static FFmpeg first still ended FAIL (88 failed /71 errors), with dynamic ffprobe library loading failures. The scoped ffprobe binding now includes the three existing sysroot library directories for pulseaudio, blas and lapack; ffprobe actually started successfully, without installing dependencies. The final nine-file retest (396 tests) has reached approximately86% with no FAIL reported at this handoff, but has not finished and is not yet PASS. This is not a new production-defect finding. Both1e894f9 CI workflows are now SUCCESS; the main agent must fill terminal retest results and the next documentation commit's CI status before the final audit. No global dependencies or historical failures are changed. Skipped paths, real transient occlusion and task-success performance remain outside the supported claims.


The691 results archive `final-software691-results.tar.gz` has been transferred to
the jump-host archive root `D:\FYP\Result\datafarm-phase3-runtime23\resource-reliability543`.
Source and destination SHA256 match:
`48060d7bd98ea18a07ecf1023a1a7276dee17f68dc4e4f3818d66c3fb152fdac`.
The jump-host report was actually read and confirms READ_BACK334. The destination HDF5 was independently streamed from the archive through PowerShell SHA256; the hash matches `d9a057303466940ee3cdc126b81c3c655a184b49fef5d17ede647eda487dabea` (tar exit0). The report readback and nested-file hash are distinct checks. The archive retains the new-code
HDF5/readback and original failure records. Matching archive hashes prove transfer
integrity, not a fresh clean-directory restore or completed server retest. Keep the original686 HDF5 distinct from the new-code HDF5 with
SHA256 `d9a057303466940ee3cdc126b81c3c655a184b49fef5d17ede647eda487dabea`.
