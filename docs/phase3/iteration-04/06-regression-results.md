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
