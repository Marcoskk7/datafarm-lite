# Iteration 04 — Regression and independent historical Native readback

## Scope and evidence separation

This report covers a new, independently executed, **read-only** check of two
existing Iteration 03 Native HDF5 files. They are real historical artifacts, not
CPU test fixtures. This is **not a new simulator capture**, not an Isaac GPU run,
not an HDF5 re-export and not proof of physical task quality or training admission.
The original backend/source hashes remain historical; they are never replaced by
Iteration 04 module hashes. Current reader/validator hashes are recorded separately.

Run workspace (`R_i04`):
`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality`.

Original incomplete receipt (preserved without overwriting):
`R_i04/reports/native-historical-readback-01.json`.

New recovery receipt:
`R_i04/reports/native-historical-readback-02.json`.

Exact executed script/log:
`R_i04/logs/native-historical-readback-01.py`,
`R_i04/logs/native-historical-readback-01.sh`,
`R_i04/logs/native-historical-readback-01.log`.
Recovery execution uses separate `native-historical-readback-02.py/.sh/.log`.
Native Windows cap continuation uses `native-historical-readback-02-windows.py`
and `native-historical-readback-02-windows.log`, exit 0.
01 lost its initial validator process and then its recovery process; it remains
`running` as an incomplete snapshot, not a completed pass. Its preserved JSON
SHA-256 at recovery is `aaf80d5616c3d8386de265e725dca092a70811781f3a45d00b67fb50e12ce645`.

## Historical inputs

Historical workspace (`R_i03`):
`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-03-grasp-physical`.

| Historical receipt | Original HDF5 | Expected SHA-256 | Frames |
|---|---|---|---:|
| `manifests/manual-online-hdf5-12.json` | `hdf5/manual-online-canary-12.h5` | `a76940ebf1102573089b088b87b3c509b4928afb9cd335cb261fa3380f58fc39` | 3134 |
| `manifests/cap-online-hdf5-16.json` | `hdf5/cap-dev18109-online-16.h5` | `b046a5a51604ea6c887e905451f9dd0887ed433294b9cf0f7bc1000ef9cdebb9` | 2464 |

Both historical SceneGraphs record `{name: mujoco, physics: mujoco_native,
version: 3.12.0}`. Their runtime records also specify `mujoco_native`, version
`3.12.0`, control dt `1/120` s and physics dt `1/960` s. These are **historical
backend declarations**, not a statement that this readback started that simulator.
Original Episode/store records reside in `R_i03/runs/integration-scene-10/store`.

The historic files retain `dataset_admission: unverified`,
`calibration_pixel_verification: unverified`, judgement `unverified`, and state
playback/action replay `unverified`. Reading them again cannot upgrade those gates.

## Method

- Execute the supplied existing WSL Native Python environment, with
  `PYTHONPATH=src:tests`, `PYTHONDONTWRITEBYTECODE=1`, `CUDA_VISIBLE_DEVICES=''`.
  `GIT_DIR`, `GIT_WORK_TREE` and `MUJOCO_GL` are unset. No GPU is required.
- Open each **original** HDF5 exclusively with `h5py.File(path, 'r')`.
- Rehash original HDF5 and capture manifest against the historical receipts;
  retain file size/mtime and repeat hashes after inspection.
- The initial full **current** `hdf5_native_online._validate` attempt was
  interrupted without a final receipt; it is **NOT COMPLETED**, never pass.
  Bounded recovery 02 uses current `episode_arrays`, authenticated ArtifactStore
  sources and direct HDF5/PNG checks. No call to write/export is made.
- Compare every current `episode_arrays` state/action/contact/event dataset and
  metadata with the original HDF5. Numeric comparison is exact (NaN-equal);
  recorded UTF-8 JSON is compared verbatim.
- Check all camera frame metadata, full periodic plus fresh-terminal control
  steps, state/action indices, time/model offset and observation intervals.
  Check intrinsics/extrinsics, original image refs and source hashes.
- For each camera, compare **first**, **middle periodic**, and **terminal** HDF5
  RGB arrays to the actual original PNG pixels, recording PNG/pixel SHA-256,
  shape, frame/control indices and mismatch counts. No crop/resize/MP4 conversion.
- The full historical inventory authentication attempt was also interrupted;
  it is **NOT COMPLETED**. Recovery rehashes both original HDF5/manifest/receipt
  and sampled PNG sources. Do not overwrite HDF5, manifests, Episodes, PNGs or
  historical reports.

## Actual current readback results — completed with explicit limitations

`native-historical-readback-02.json` is **pass_with_limitations**, execution exit
**0**. Manual was completed by the existing WSL Native environment. After another
WSL interruption, cap was resumed with native Windows Python 3.12 (h5py 3.16.0,
NumPy 2.5.5). The Windows execution retained manual's completed results; it did
not rerun/export it. Original WSL source path strings remain in the artifacts;
only local read paths were translated from `/mnt/e/` to `E:/`.

| Existing Episode | States | Actions | Frames, both cameras | Terminal step/time | Current numeric/JSON + all frame mappings | PNG exact comparison |
|---|---:|---:|---:|---|---|---|
| manual-online-canary-12 | 6263 | 6262 | 3134 | 6262 / 52.18333333333333 s | PASS | 6/6, zero pixel differences |
| cap-dev18109-online-16 | 4924 | 4923 | 2464 | 4923 / 41.025 s | PASS | 6/6, zero pixel differences |

- Every Episode has **24 current `episode_arrays` datasets** compared to its
  historical HDF5, including full states, requested/applied actions, contacts,
  events and metadata. Numeric tolerance is zero (NaN-equal).
- Head RGB shapes are `[1567,360,640,3]` and `[1232,360,640,3]`;
  wrist shapes are `[1567,480,640,3]` and `[1232,480,640,3]`, all uint8.
- Manual per-camera sampled control steps: **0, 3128, 6262**, frame indices
  **0, 782, 1566**. Cap: **0, 2460, 4923**, frame indices **0, 615, 1231**.
  Sample labels are first, middle periodic and fresh terminal.
- All **5598** frame metadata records match original capture manifests: measured
  state time, model offset, sequence/control/action indices, event/callback IDs,
  source hashes, calibration, poses and observation interval arrays.
- All **12** sample PNG SHA-256/size/format checks pass, and whole image arrays
  exactly match their HDF5 hyperslabs. Pixel hashes are recorded individually.
- Both original HDF5 SHA-256 values match the historical receipts before and
  after readback. Capture manifest/receipt hashes and original HDF5/manifest/
  sample PNG size+mtime checks also pass. **No original bytes were overwritten.**
- 01 remains an incomplete `running` snapshot. Its digest is unchanged from the
  recovery pin above. 02 supersedes it without fabricating completion of 01.

**NOT COMPLETED**: full `hdf5_native_online._validate` and the full historical
verified-file inventory rehash. WSL processes disappeared during those attempts;
no final validator receipt or pass is inferred. 02 independently verifies the
requested HDF5/hash/time/PNG readback but does not upgrade that broader source
validation gap. Full HDF5 RGB-vs-PNG pixel comparison is a **12-frame spotcheck**,
not a claim that every historical HDF5 RGB frame was compared to its PNG.

**No new simulation, GPU call, capture, export, fixture substitution or training
admission** was performed. Historical backend/source pins and unverified gates
remain unchanged. Current reader-module and execution hashes live separately in
02's `current_readback` / `recovery_executions`.

## Software regression evidence (separate denominator)

Earlier Workstream A CPU fixture/integration tests: **172 passed + 16 subtests**,
exit 0. Expanded Native/scene/readback tests: **431 passed, 7 skipped + 16
subtests**. Seven skips require explicit EGL pixel qualification. These tests
are not substituted for the historical artifact readback above. Logs and JUnit
are under the separate external
`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/iteration-04-camera-quality/logs`.

## Not executed by this check

New Native capture, Isaac GPU capture/E2E, EGL pixel/physical calibration
qualification, Observation Quality Gate/admission, training and new HDF5 export.
Only current software read compatibility and source/pixel/time consistency are
being checked. No export code or other workers' source/tests/documents are edited.

## Resume addendum — immutable Linux source and regression recovery (2026-12-11)

The prior interrupted/failed results above remain historical. The resumed checkout
was clean at docs/evidence commit `1e83fde575b6340b0ca60577dcf883ff12a4971d`
(code `ad84e22dbf2217f89990b559992643ba62c5be20`). Session10139 has now ended:
**93 passed,1 failed,5 errors /6907.90s**, exit1. Its original log/JUnit are preserved.
The explicit failure is `source changed while creating snapshot` during prepare;
five setup child stderr streams are not fully exposed by the JUnit. No attribution
to CaP/LLM or physical simulator is supported by these software failures.

A fresh immutable archive was produced with
`git -c core.autocrlf=false archive` from `1e83fde…`, SHA256
`0ebef8714a26cc9b5bb95a182e87f228e70a2cdad632e2a1bc2c0ca6afc90eb4`.
All **988 files** match Git blob bytes and executable modes; the extracted Linux
ext4 tree and its full Git index were independently read back with zero differences.
The existing WSL VHD is at `D:/WSL/Ubuntu-24.04`; no new C: environment was installed.
No fixture, snapshot validator, source-root API or production controller was patched.
Linux Git executable bits differ from Windows mounted st_mode: this is a **new
environment run**, not retrospective correction of the previous result.

The same four original test modules, without exclusions:
`test_agent_instructions`, `test_task_inputs`, `test_pipeline_phases`,
`test_task_cost_budget` — **99 passed in45.28s**, zero failures/errors/skips.
Logs/JUnit: `R_i04/logs/i04-byte-exact-wide-regression-06.{log,xml}`.
Independent review: `R_i04/reports/independent-regression-review-03.json`.
Snapshot/prepare code is unchanged relative to the approved baseline; source/docs/
evidence changed during the old run, and 9P I/O delay was directly observed. The
first old failure predates both commits, and no failing per-file manifest delta was
retained, so neither commit nor any single filesystem mechanism is proved the sole
cause. The fresh PASS does not erase the six original unsuccessful cases.

The exact archive also passed direct Makefile recipes: **11 standing rules, zero
violations;7 import contracts kept,0 broken;889 instruction-audit files,54 embedded
prompts,8 roles,errors=[]**. WSL has no make: the earlier make invocation exits127
and remains failed. Direct recipe success is not a claim that `make test lint audit`
was successfully invoked. An initial Windows archive had CRLF conversion and is
retained separately; its6-case and99-case passes do not count as byte-exact tests.

A separate complete, unfiltered `tests` run uses the same byte-exact archive:
`R_i04/logs/i04-byte-exact-full-regression-02.{log,xml}`. Until its final receipt is
collected it is **NOT COMPLETED**, not full-suite PASS. Counts are never added to428
or99. Python3.12.3,MuJoCo3.12.0,NumPy2.5.5,h5py3.16.0,pytest9.2.0 are explicitly
recorded in `R_i04/reports/cpu-regression-environment-06.json`; small Native EGL and
CPU tests do not substitute for actual Isaac GPU qualification.

Raw evidence packaging preserves every payload byte. A new scoped `logs/** -diff`
attribute avoids treating terminal/CRLF raw logs as normalized source diffs; the
existing `-text` retains bytes. Disk/Git blob checks verified all79 existing evidence
files. Earlier raw-log whitespace warnings remain historical; the new scoped
baseline-to-checkout diff check exits0 without stripping raw logs.

### Full-suite result collected (supersedes running status only)

`i04-byte-exact-full-regression-02`: **17 failed,2714 passed,8 skipped,161 subtests passed /541.86s**, exit1. All17 failures are in RTX contract tests: earlier real USD tests load an external `pxr` into the shared pytest process; the production read-only foreign-USD guard then rejects the filesystem-spy RTX cases before their intended branch. This is a newly discovered test-execution-isolation defect, not an authorized reason to weaken the guard. A bounded worker is repairing test isolation only. The8skips include root-required sandbox tests, Windows-only junction checks and PI0.5 checkpoint-restore collection; skipped is not PASS. No full-suite PASS or Isaac E2E is claimed.

### RTX test process-isolation repair — committed source b4bc462

The full-suite17 failures exposed a real **test execution isolation defect**: real
USD tests legitimately load a foreign `pxr` in the shared pytest interpreter,
whereas the RTX filesystem-spy tests model a fresh worker. The production guard
correctly rejects that environment. Removing modules/reloading native libraries,
changing the guard or skipping17 cases would be an invalid repair.

Commit **b4bc4627e04a6ce8aa36f97040af51d074a0a949** changes only
`tests/test_isaac_qualification_contract.py`:10 functions/28 parameterized cases
execute their original bodies in fresh Python `-I -B` children. A PID/node-bound
pytest Config marker prevents recursion. A successful exit must include exactly
one matching JUnit case, zero failures/errors/skips. Parent USD module identities
and actual library mappings remain unchanged. Existing foreign-pxr/library/source/
timeout/no-retry negatives still exercise the unmodified production functions.
Only the copied child environment drops inherited pytest options and third-party
autoload; stdout/stderr use UTF-8. This is CPU test isolation, not simulation or
host expert isolation certification.

Actual independent worker results (no additive totals):
- Before repair, specified collision-mass→RTX sequence:17failed/88passed in9.75s.
- Final repaired same sequence: **105 passed in57.79s**, zero skips.
- Final repaired RTX file: **101 passed in54.72s**, zero skips.

TestSHA256 `f6807c2a15e29331daa3579136e24ace1b2b0223311be67baeaaaf5cd5657a9c`;
production runnerSHA256 unchanged
`2fb5beea61f5c3ecfb5c9697b08f15caa7a534a707fe1f5b7315c2961c44c265`.
Original fullsuite17failure evidence remains. A **new complete unfiltered run**
uses immutable archive b4bc462, SHA256
`54d812853ef8c50d2f74cbd4551685f1814eb703c8496f6760cb393c952635ab`;
all **1011 files** match Gitblob/executable modes and Linux extracted-source
readback. `R/logs/i04-byte-exact-full-regression-03.{log,xml}` is NOT COMPLETED
until its final result is collected; no current full-suite PASS is claimed.
Direct recipes on this source:11rules0violations,7importcontracts0broken,
895instructionfiles54prompts8roleserrors[]. Source and tests pin are separate from
historical run pins. Independent source review and Native full-validator readback
are separate executions in progress; no Episode/judge/admission is upgraded.
### Independent test review and interrupted full checks — no completion claim

Independent review `R/reports/rtx-test-isolation-independent-review-04.{md,json}`
accepts b4bc462 with nonblocking notes, **no P1/P2**. Actual parent→child and negative
mutation probes verified one original test-body execution, no recursion, correct
JUnit rejection and unchanged parent USD state. The wrapper covers **10functions/
27parameterizedcases**; the earlier worker narrative28 is inaccurate and retained
as historical, while101/105 actual test totals remain correct. Production guard
was not edited. Optional classname/XML and timeout-output hardening is nonblocking.

Fullsuite03 at b4bc462 ended via WSL exit15 with no pytest summary or JUnit. Its
original PID1106 and Native validator PIDs1022/1027 were independently absent.
Fresh status/liveness checks, not a timeout alone, establish those attempts ended.
The subsequent sequential foreground fullsuite04 also ended via WSL exit1 before
a final summary/JUnit; it remains **interrupted_notcompleted**, not test PASS.
The WSL kernel records a Python OOM victimPID4339, anonymousRSS7223052KiB; that PID
is different from the recorded original workers. OOM is observed, but the exact
victim job and sole cause of both process losses are not established. No `FULL_SUITE_EXIT`
record exists for these interrupted attempts. All their partial logs are kept.

The independent read-only historical Native full-validator03 is now closed as
**HOST_PROCESS_LOSS / interrupted_notcompleted**. Manual completed5218 authenticated
reads, including1040PNG reads; last observed378.30s. `_validate` did not return;
`files.recheck` and CAP were NOT EXECUTED. The original02 limited-readback hash
remains unchanged; no old Episode/HDF5/judgement/admission was changed or upgraded.
This does **not** close G5's complete historical-validator gap.

After confirming previous handles were actually missing, one detached sequential
fullsuite05 was started against the exact same b4bc462 archive, with900s wall cap,
no heavy Native validator in parallel and an explicit terminal exit file. This is
a new bounded recovery attempt, not a replay of a live job. It remains **NOT COMPLETED**
until final exit+JUnit. No test scope was narrowed, no failures/skips hidden and no
Isaac/GPU test substituted. See `R/runtime/byte-exact-full-regression-05.sh`.

Formal status stays **INCOMPLETE**, strictG1/graphics/strong-isolation blockers plus
SSH access unresolved; full Isaac C/Q and admitted HDF5 are NOT EXECUTED. No freeze.
### Latest local closeout — fullsuite05 interrupted, no further blind repeat

Detached sequential fullsuite05 also ended without its supervisor exit file,
pytest summary or JUnit. Its supervisor401/timeout408/pytest409 were actually absent
on recheck; WSL boot ID remained `b92573b0-3ffa-4f59-a031-ab0ac86786d5` during the
latest observations. Do not equate this to a proven WSL restart or a test failure.
The OOM4339 record remains earlier evidence with unestablished victim identity.
Source/tests were not changed and no heavy validator ran in parallel. This means
foreground-session transport alone is not a proved sole cause. The host cause of
these losses is unresolved; no more unbounded full-suite repeats were started.

The nearby self-check CPU/timeout file was independently run, without skip:
`tests/test_cap_self_check.py` — **10 passed in2.21s**, exit0. It does not reproduce
process loss alone and does not pass the full suite. Logs/JUnit:
`R/logs/i04-host-loss-selfcheck-01.{log,xml}`. Earlier fullsuite02 remains
17failed/2714passed/8skipped, fixed-source99 and RTX101/105 remain independently
scoped passes, and fullsuite03/04/05 remain interrupted, not complete.

No local/remote simulator worker is claimed live. The GPU server's three SSH
attempts timed out; current remote readiness is unknown. Strict dependency,
NVIDIA graphics/ICD and strong expert sandbox gaps still require external changes.
Original Native full-validator03 and CAP remain incomplete. Preserve all original
and interrupted runs; do not downgrade the final acceptance or freeze Phase3.
### Resume 2026-12-11 — HDF5 source/tail repair and CI rendering diagnosis

Commit4290013 adapts the main-integration terminal audit repair to I04's arbitrary
physical/virtual cameras, explicit subsets/sync and raw PNG sources. Only camera/variant
periodic groups use arrays; separate terminal scalars use `[()]`. Complete terminal
metadata, source pixels/pose/time and every observation/action interval including the
last are verified. Lossy MP4 is still fully decoded for integrity/count but cannot
replace authoritative PNG pixels. Old formats remain UNKNOWN LEGACY; stripping all
new evidence cannot pass the source RenderManifest audit.

Worker's frozen seven-file HDF5/camera/terminal regression: **400passed/145.39s**,
exit0/no skips; this is software evidence, not Isaac GPU. Independent code review and
fresh Native smoke are separate executions. Matrix prose now describes the actual
shared arbitrary-camera export contract, with a45-test dedicated contract run passed.

CI48697009149 at cef3325 **FAILED**, exit134. At60% pytest aborted in
`test_native_visibility.py:38` → MuJoCo Renderer construction. New real native ID
tests had no explicit headless GL runtime, aborting the whole interpreter. Original
failed logs are retained; this was not a failing HDF5/LLM/physics judgement.
Commit80e11b1 installs libosmesa6 and selects MUJOCO_GL/PYOPENGL_PLATFORM=osmesa in
CPU CI. Tests still execute actual RGB/IDs; no mocks/skips/assertion weakening. A
module fixture fails with a clear backend prerequisite before unsupported default
GL construction. On the clean80e11b1 source, actual WSL EGL integration ran
**7passed/6.15s**, no skips. Neither software OSMesa nor this EGL small-model run is
Isaac qualification. New-head CI48698458672 remains pending until final receipt.

Local standing lint:11rules0violations; import contracts7kept0broken; instruction
layer audit905files54prompts8roleserrors[]. An initial attempted nonexistent
`tools/lint_imports.py` command failed; the corrected actual Makefile import-linter
entry ran successfully. Failed log retained, not counted as pass.

### Completed new-head CI and independent fixed Native smoke

CI48698458672 on80e11b1868647d84bc555c659f523b0156b714ef completed SUCCESS:
**2797passed,35skipped,161subtests/543.10s**; standing lint and instruction audit
also passed. The35skips are not passes. OSMesa CPU configuration preserves actual
native RGB/ID integration execution; the earlier cef3325 abort remains in the log.
Subsequent source/doc changes require their own CI; this receipt does not cover them.

Separate reviewer/executor ran clean80e11b1 `reproduction.py native → verify` through
ledger PRUN-20261211-1200-i04-native-smoke07. Actual worker persistence was observed
twice with I/O progress; ledger is complete. Native exit0; independent CLI verify
**20/20PASS**,26states/25actions. Head/wrist/third-person each have7periodic
frames `[0,4,8,12,16,20,24]`, fresh terminal step25/time0.20833333333333334 and
last action interval `[24,25)` (periodic index6→terminal index0), exact terminal
source pixels and source-state camera binding. HDF5 SHA256
`aa8636b85b6f3cf20e0ef53bc1da0f4ebdd3fdc2cb6d37487d130e5ad7538b44`.
`R/resume-20261211-02/native-smoke-07{,-verify.json,-terminal-tail.json,-command.json}`.
This is the retained Phase2 fixed infrastructure smoke; periodic images are lossy
legacy MP4 decode. It does not establish online rawRGB, arbitrary-camera fulltask,
CaP grasp, Holdout/generalization or Isaac GPU. Original assets/judgement unchanged.

Independent HDF5 code review05 found **no new blocking finding for I04 RGB/terminal**.
It recorded pre-existing optional-depth audit gaps (periodic pixels/missing datasets
and units/convention); those are not removed functionality or RGB regressions. Five
review diagnostics confirmed the gaps, not five passed integrity gates. No depth
training modality is added. Report and original failed/timed-out reviewer test attempts
are retained in `R/resume-20261211-02/hdf5-independent-review-05.{md,json}`.
Optional-depth source integrity is not certified by this RGB/terminal change.

### Final-head and historical readback receipts (2026-12-11)

Published55b3c79 pushCI48700247230: **2797passed/35skipped/161subtests/461.86s**.
PR60 merge-previewCI48700421694: **2831passed/36skipped/161subtests/450.14s**;
checkout6f574208d75bd71f7fd82345f7a27d17902d9e63 merges55b3c79into maina2c7b1c.
Different trees and denominators; do not add results. Both lint/audit steps passed.
Clean55b3c79 independently verified the unchanged80e11b1Native smoke again:
20/20PASS. Original capture source pin/HDF5 SHA unchanged; no recapture/old-result upgrade.
Local README/docsindex link-target check79references0missing, not fullanchor or semantic QA.
PR60 remains Draft: G1/G4 unresolved; green software CI does not authorize freeze/merge.
This append-only documentation snapshot is a later commit and needs its own CI receipt.

Separate historical Native validation atcef3325 made actual progress (not borrowed from
software fixtures or new smoke):

| Original | Full source validator | Full validator files.recheck | Separate full HDF5 readback |
|---|---|---|---|
| manual | PASS624.35s | original900scap,INCOMPLETE | PASS6263states/6262actions/3134frames |
| CaP fixed publicDev | PASS468.49s | PASS7396files/366.08s | PASS4924states/4923actions/2464frames |

Both original combined attempts ended at their unchanged900s caps. Pure readback did not
repeat `_validate`:68numeric/textdatasetsperfile plus every originalPNGpixel,time,
extrinsics,terminal and interval mapping; original HDF5/PNG/sourcepin hashes preserved.
Manual terminalstep6262,lastobservationinterval[6260,6262); Dev terminalstep4923,
last[4920,4923). Pure manual375.06s/1.27GiBRSS; Dev300.05s/1.02GiBRSS; each exit0.
No simulation rerun, new export, RTX, Quality Gate, Judge/admission upgrade or Holdout.
The full historical HDF5 readback gap is closed. The original manual validator's
complete file-recheck timeout remains INCOMPLETE, not upgraded by pure readback.
Any separate full inventory recovery is a NEW explicitly scoped receipt, not a rewrite.

Evidence: `R/resume-20261211-02/native-historical-review-04/`
`final-g5-native-gap-receipt.json`, `final-g5-native-gap-report.md`,
`readback-only-05/review-result.json`; current-head CI and smoke readback under
`R/resume-20261211-02/current-head-validation-08.json` and raw logs.
Overall I04 remains INCOMPLETE, no Phase3 freeze.

## Source-bound online HDF5 software regression — 2026-12-11

The user explicitly defers real Isaac Lab/GPU and server-dependent work. This
addition is software-only: no server probe, simulator run, experimental data,
training, final tag or Phase 4 launch after that scope change.

A separate code reviewer confirmed the previous online readback gap, distinct
from offline `episode-hdf5/2`: unverified camera extrinsics and incomplete source
frame/action-tail coverage. The revised auditor requires explicit external refs,
re-evaluates receipt sources, and checks all selected observations and intervals.
It preserves admitted subsets, separate sampling clocks, explicit sync groups,
contiguous segment context and state/action-only exports.

Final actual two-file CPU regression: **175 passed /117.20s, exit0**, zero failures,
errors or skips. Final execution UTC04:08:46.769086–04:10:45.144049; source hashes:

- tools/isaac_lab_qualification.py:
  `9249fb164b8b3e2114f40ae9fc45804d60e6a21d88e8ef3649a453153d5ebec2`
- tests/test_isaac_qualification_contract.py:
  `0714d619144edec7a739a3680689a5a9001830f2800c1c1c16d0525c58512414`

Tests use `write_training_sample()` to produce tiny actual CPU fixture HDF5;
complete exports pass, missing first/middle/terminal frames, tail intervals,
changed extrinsics/refs/pixels/schema, shape/dtype and action contents reject.
A full software subprocess evaluator→export→readback is included. There is no
simulation execution or VLA training in these fixtures.

Independent review initially found two P2 issues and both were corrected:
- capture→Episode timestamps now use the existing Quality Gate≤1e-9 tolerance;
  HDF5→capture timestamps remain exact. +5e-10passes and+2e-9rejects.
- link-level inspection rejects extra hardlink aliases/cycles, soft/external links
  and undeclared groups/datasets rather than silently skipping them in visit().

History is retained: first new fixture incorrectly requested a segment without
independent admission (1failed/52passed,99deselected), then corrected without
threshold changes. Original167passed is an earlier scoped result, not additional
coverage. P2before:7failed/1passed; after:2failed/173passed due to old tests matching
later dataset instead of earlier group-coverage errors; final175passed. These
counts are not added. Before/after/final logs, JUnit and execution receipts reside
in [software-only evidence](../../../evidence/phase3-iteration-04/software-only-20261211).

AST parse and diff check passed. Standing rules:11rules/0violations; instruction
audit909files/54prompts/8roles/errors[]. This is not an import-linter or complete
GPU/runtime result. Full CI for the new committed source is **PENDING** at this
record; existing ceefb73CI successes do not certify the new patch.

All genuine Isaac/GPU C/Q matrix, server environment and research stages remain
**NOT EXECUTED — user-deferred**. Phase3 remains incomplete, not frozen. No merge.

Final independent code review: **ACCEPT**, both P2 findings closed. Separate
reviewer reran only new8cases: **8passed/152deselected/2.92s,exit0**, confirmed
final source hashes unchanged and12author evidence file hashes matched. The8tests
are included in the author's175-case scope, not an additional denominator. Review
01/02 reports retained in the small software evidence directory; review01 clearly
states its earlier stdout was tool-only, not a contemporaneously saved raw log.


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

## Actual server25262 software regression — source47c0843

Results are separate from historical local CPU and GitHub CI results:

| Scope / attempt | Actual result | Boundary |
|---|---|---|
| observation_quality, quality_hdf5, isaac_qualification_contract |283 passed /0 failed /0 skipped,99.68s | CPU fixtures, not Isaac |
| camera_decoupling, camera_transform_contract, hdf5_native_online, reproduction_runner, first |158 passed /183 skipped,52.10s | Missing ffmpeg/ffprobe; incomplete regression |
| Same four files after private media-tool closure, attempt03 |341 passed /0 failed /0 skipped,345.71s | CPU OSMesa/software regression, not full task |

SSH wait timed out at180s during03, but did not kill remote PID4888. Its process,
ffmpeg child and log progress were rechecked; original JUnit completed341/0/0 and
original PID exited. No duplicate submission. Keep first skip/loader failures.

Server standing rules:11 rules/0 violations. Explicit-PATH instruction audit:
936 files/54 embedded prompts/8 roles/errors[] PASS; earlier missing-Git PATH
failure retained. Composite exit0 was not treated as child PASS. Local Windows
context CLI fails on POSIX-only fcntl; unchanged checkout context CLI ran in WSL,
exit0 with14 instruction hashes. No production workaround was patched.

Reread current-source CI: push48716823156 SUCCESS
(2900 passed/35 skipped/161 subtests); PR48716829313 SUCCESS
(2934 passed/36 skipped/161 subtests). Merge preview has a different tree. Do not
add denominators; skips are not passes. These runs do not certify a later doc commit.

Actual `reproduction.py native`: exit2, L3 prerequisite failure, no run.json;
verify NOT EXECUTED. Producer historical-resource verification:340 files/73090835
bytes PASS; remote independent payload rehash UNVERIFIED. No new online assets,
full task, Isaac RGB or Holdout success is inferred.

[Exact logs/JUnit/command receipts](../../../evidence/phase3-iteration-04/server-resume-25262-20261211/README.md).

Supplemental independent review02: ACCEPT for selected test03 JUnit/log/hash,
original PID completion, Vulkan child failure and latest gate matrix only. It
is not full I04/Isaac/RTX/Native approval and did not independently rehash remote
payloads. Original test03 process exit was not captured and remains UNKNOWN;
341 passing results are supported by complete JUnit/log, not a fabricated exit0.
WSL context and detailed old CI counts were outside its final verified scope;
parent-owned original context receipt and CI-log summaries are separately attached.
See the new evidence index; no old review/report was overwritten.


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


### b692490 full CI now completed

Push48774050021 SUCCESS:2900passed/35skipped/161subtests/668.58s;
PR48774058667 SUCCESS:2934passed/36skipped/161subtests/665.91s.
Test/lint/instruction checks succeeded; different trees, no summed denominator,
skips not PASS. This supersedes pending statements for **b692490 only**; the new
documentation commit needs its own CI. Original full logs are in the runtime evidence
folder above. Node action deprecation is nonblocking; no unrelated workflow upgrade.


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
