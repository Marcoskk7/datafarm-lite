# CI regression and environment diagnosis

Phase 2 baseline: PR #57 merge `67a2753cb7760c5e216d1bbb5e5a10342c012557`.
Actual hosted run [48202774369](https://github.com/Marcoskk7/datafarm-lite/actions/runs/48202774369):
**1 failed / 1570 passed / 47 skipped / 161 subtests passed**. The failure is
`test_real_local_broker_job_host_and_strong_guest[True]` / `SCENE_EXPERT_PROTOCOL_ERROR`.

## Reproduced and fixed loader failure

The official Actions CPython 3.11.18 executable requires `libpython3.11.so.1.0` from its
non-system installation. The previous strong-bwrap guest did not mount that exact library;
setting only a loader path still failed. The interpreter exited **127 before IPC started**.
The separate `fix/ci-native-broker` repair (`e372825f6cb60f9f505a611cc4e6a6d776fce4db`),
cherry-picked into this branch, resolves precise library basenames/targets, mounts them
read-only and constructs a sanitized loader path. It does not mount the whole prefix, inherit
LD_PRELOAD, change `-I -S -B`, remove strong isolation or modify task/Robot/Judge semantics.

[Detailed diagnosis and actual commands](../ci-native-broker-compatibility.md).
Actual target regression: **47 passed** on relocated official Actions Python 3.11.18;
**73 passed** on WSL CPython 3.12.3. Those are local tests, not newly hosted CI.
A separate relocated CaP self-check loader defect remains explicitly outside Phase 2 scope;
no CaP change or test exclusion is used to hide it.

## Full CI execution and evidence boundaries

### Latest exact b7e5d3d WSL regression

**PASS (local software CI, with skips)** for exact commit **`b7e5d3d37467ee36a551a5c3282157df18548d21`**. One new Git-archive fullsuite naturally completed;
no source overlay, test/marker/package changes, retry or restart was used. This supersedes the older
d6e96d9 result only as the latest code regression; the old evidence remains unchanged below.

- Source snapshot: `/tmp/datafarm-clean-pin-b7e5d3d-o2v_hl2x/source` (WSL ext4 `/tmp`). Windows docs-dirty checkout content was not copied.
- Archive SHA256: `6aacfff1eebdeb5ebc36974eab959dd060b666d8fe437f146dfe48cf31ef80d2`. All **819 archive entries** matched before/after,
  with separate **819/819 Git blob byte matches**. No CRLF normalization.
- Actual pytest: **1828 passed, 8 skipped, 161 subtests passed in 417.78s (0:06:57)**, exit **0**;
  **0 failures / 0 errors**. Full worker PID **60911**,
  started 2026-12-09T18:52:14.771387+08:00, ended 2026-12-09T18:59:13.724816+08:00.
- Existing interpreter: `/tmp/installer-safety-recheck-yvj48cno/venv/bin/python`; Python **3.12.3** / pytest **9.2.0**. Editable installation
  still points to an old source tree; explicit `PYTHONPATH` selects this new snapshot's `src:tests`,
  and source resolution was checked. Package inventories before/after unchanged. **Not a new clean installation.**

Post-suite checks (no automatic repairs):

| Check | Actual result | Exit |
|---|---|---:|
| Standing-rule lint | `11 rules: 0 new, 0 known, 0 waived violation(s); 0 stale known entr(ies)` | 0 |
| Import-linter | 7 contracts kept / 0 broken (existing 6 ignored imports retained) | 0 |
| Instruction audit | 776 files / 51 embedded prompts / 8 roles; errors `[]` | 0 |

All **8 skipped entries** remain unexecuted, not passing:

| Test | Actual skip reason |
|---|---|
| `::tests.test_pi05_checkpoint_restore` | ('/tmp/datafarm-clean-pin-b7e5d3d-o2v_hl2x/source/tests/test_pi05_checkpoint_restore.py', 9, 'unittest.case.SkipTest: Explicit frozen trainer CPU run required; never allocate GPUs during collection') |
| `tests.test_expert_harness_isolation.RealSandboxTests::test_bwrap_run_as_nobody` | needs root to switch to an unprivileged uid |
| `tests.test_expert_harness_isolation.RealSandboxTests::test_capabilities_would_defeat_masks` | needs root: shows why capabilities are dropped |
| `tests.test_expert_harness_isolation.RealSandboxTests::test_run_as_nobody_reads_a_host_path_under_the_remapped_tmp` | needs root to switch to an unprivileged uid |
| `tests.test_expert_harness_isolation.RealSandboxTests::test_unshare_masks` | unshare -m needs root |
| `tests.test_reproduction_environment::test_windows_junction_rejected[control]` | real junction creation is Windows-only |
| `tests.test_reproduction_environment::test_windows_junction_rejected[ancestor]` | real junction creation is Windows-only |
| `tests.test_reproduction_environment::test_windows_junction_rejected[target]` | real junction creation is Windows-only |

The root-only sandbox cases, Windows junction cases and explicitly gated trainer checkpoint path
are not certified by this WSL run. Full messages are retained in `skip-reasons.json` and pytest `-ra`.

Actual commands, rendered from the recorded argv/environment (cwd is the new snapshot):

```bash
PYTHON=/tmp/installer-safety-recheck-yvj48cno/venv/bin/python
SOURCE=/tmp/datafarm-clean-pin-b7e5d3d-o2v_hl2x/source
EVIDENCE='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction/ci-followup/final-b7e5d3d'
cd "$SOURCE"
export PYTHONPATH="$SOURCE/src:$SOURCE/tests"
export CUDA_VISIBLE_DEVICES='' MUJOCO_GL=egl PYTHONDONTWRITEBYTECODE=1
"$PYTHON" -B -m pytest -q -ra --junitxml "$EVIDENCE/full-pytest.junit.xml" tests
"$PYTHON" -B tools/lint_standing_rules.py
"$PYTHON" -B -c 'from importlinter.cli import lint_imports_command; lint_imports_command()'
"$PYTHON" -B tools/audit_instruction_layers.py
```

Evidence: `phase2-reproduction/ci-followup/final-b7e5d3d/` — `final-report.json`, `summary.json`,
full stdout/JUnit, all command/results receipts, source-before/after and Git-tree-before/after manifests,
and environment inventories. The prior `ci-followup/final-clean-pin/` d6e96d9 result and original
NTFS session9408/PID429 log are preserved; neither is relabelled with b7e5d3d.
The obsolete NTFS process was subsequently interrupted by explicit main-task SIGINT and
verified absent; its 1F + 3E + interruption stdout remains non-PASS (terminal evidence below).

**Hosted Python 3.11 CI was not re-executed for b7e5d3d.** This is local WSL CPython 3.12 software CI,
not a new GitHub Actions result or hosted3.11 compatibility proof. No main Native05 wait/run, new physical
simulation, render, Judge, dataset or overall Phase2 independent acceptance is implied.


### Completed exact clean-pin WSL regression

One independent full core-suite execution used exact commit
**`d6e96d93e8d1ed788e0f678daa5f100b52d19853`**, exported directly with `git archive`
into the WSL ext4 snapshot `/tmp/datafarm-clean-pin-d6e96d9-jptebzgb/source`.
No working-tree/docs changes, installer overlay or test modifications were added to this snapshot.
All **819 archive file/link entries** matched before and after execution; a separate Git blob-identity
check also matched **819/819** entries. No CRLF normalization was applied.
Archive SHA256: `dc8fb30a0e8e972dd670d9e4e7b3ada168d67c13762061a1378af55f32bad50b`.

The full pytest process **PID 37672 naturally completed**, exit **0**, on 2026-12-09 at
18:33:32 +08:00. Actual pytest result:
**1764 passed / 8 skipped / 161 subtests passed / 0 failures / 0 errors**, in **410.41 s**
(411.64 s measured subprocess wall time). This was one new run, not a restart of an older suite.

The interpreter was existing WSL CPython **3.12.3**, pytest **9.2.0**, at
`/tmp/installer-safety-recheck-yvj48cno/venv/bin/python`. Its editable installation still points
at `/tmp/installer-safety-recheck-yvj48cno/source`; it was not reinstalled. Explicit `PYTHONPATH`
selected the new snapshot's `src` and `tests`. Before execution, `datafarm`, the native adapter and
scene-author sandbox were verified to resolve under the new snapshot, not the old editable tree.
The package inventories before/after matched; no environment packages or markers were changed.
This is an exact-source regression in a reused environment, **not a new clean installation**.

Actual commands, all from the new snapshot's cwd:

```bash
PYTHON=/tmp/installer-safety-recheck-yvj48cno/venv/bin/python
SOURCE=/tmp/datafarm-clean-pin-d6e96d9-jptebzgb/source
EVIDENCE='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction/ci-followup/final-clean-pin'
cd "$SOURCE"
export PYTHONPATH="$SOURCE/src:$SOURCE/tests"
export CUDA_VISIBLE_DEVICES='' MUJOCO_GL=egl PYTHONDONTWRITEBYTECODE=1
"$PYTHON" -B -m pytest -q -ra --junitxml "$EVIDENCE/full-pytest.junit.xml" tests
"$PYTHON" -B tools/lint_standing_rules.py
"$PYTHON" -B -c 'from importlinter.cli import lint_imports_command; lint_imports_command()'
"$PYTHON" -B tools/audit_instruction_layers.py
```

These shell variables are a readable rendering of the executed argv/environment; exact invocation
receipts are retained in the evidence directory. Default out-of-source pytest temporary directories
were used. Stdout/stderr were saved together as `full-pytest.stdout.log`, `lint-standing.stdout.log`,
`lint-imports.stdout.log` and `audit-instructions.stdout.log`.

All three post-suite checks exited **0**:

- Standing-rule lint: **11 rules**, zero new/known/waived violations, zero stale known entries.
- Import-linter: **248 files / 682 dependencies**, **7 contracts kept / 0 broken**;
  the pre-existing six ignored imports remain declared, not newly waived.
- Instruction-layer audit: **776 files / 51 embedded prompts / 8 roles**, `errors: []`.

### All eight skip reasons

Skips are retained, not converted into passes or bypassed by changing privileges or markers.
The JUnit output records eight individual skip entries, including one module-level collection skip:

| Test | Actual reason / unverified boundary |
|---|---|
| `test_pi05_checkpoint_restore.py` (collection) | `Explicit frozen trainer CPU run required; never allocate GPUs during collection` — this trainer checkpoint path was not executed. |
| `RealSandboxTests::test_bwrap_run_as_nobody` | `needs root to switch to an unprivileged uid` — root-only uid switching was not executed. |
| `RealSandboxTests::test_capabilities_would_defeat_masks` | `needs root: shows why capabilities are dropped` — the root capability demonstration was not executed. |
| `RealSandboxTests::test_run_as_nobody_reads_a_host_path_under_the_remapped_tmp` | `needs root to switch to an unprivileged uid` — root-only uid switching was not executed. |
| `RealSandboxTests::test_unshare_masks` | `unshare -m needs root` — the root-only mount-namespace case was not executed. |
| `test_windows_junction_rejected[control]` | `real junction creation is Windows-only` — real Windows junction behavior was not executed by this WSL suite. |
| `test_windows_junction_rejected[ancestor]` | `real junction creation is Windows-only` — real Windows junction behavior was not executed by this WSL suite. |
| `test_windows_junction_rejected[target]` | `real junction creation is Windows-only` — real Windows junction behavior was not executed by this WSL suite. |

Full node identities and original messages/details are in `skip-reasons.json`; `-ra` preserves the
same reasons in the full stdout log. `failures-and-errors.json` is empty. The completed
`final-report.json` records exact commit/source/commands, counts, all skips and lint/audit outputs;
`summary.json`, JUnit, `source-before.json`, `source-after.json`,
`git-tree-byte-verification.json` and environment inventories provide the underlying evidence.
All are under `phase2-reproduction/ci-followup/final-clean-pin/` in this deployment's runtime directory.

### Historical runs and hosted-CI boundary

The original NTFS run, **session 9408 / PID 429**, retains
`phase2-reproduction/full-native-ci-93192e7.log`. It started at 93192e7 and source updates occurred
while it ran; its filename, progress or later completion cannot establish a clean single-SHA result.
After the independent b7e5d3d exact suite had naturally completed, the main task explicitly sent
**SIGINT** to the obsolete NTFS process to release I/O. The terminal evidence at **2026-12-09T19:00:04.244242+08:00**
records status **`INTERRUPTED_OBSOLETE_SOURCE_CONFOUNDED_RUN`** and
`process_still_exists: false`. Before interruption its log showed **1 F + 3 E through 61%**;
the retained full stdout also includes the interruption/teardown traceback (KeyboardInterrupt and
pytest tmpdir/stash KeyError). This is an **interrupted, incomplete, source-confounded run**, not a
clean aggregate test result; no PASS or final successful denominator is inferred.

The original log remains intact, with pre-interruption SHA256
`4091c2a59bf2f6bc5d91448b89eb411cc8f7c586c0f67a0273f9b0ea0b16f21f`. The interruption receipt and before/after log tails remain at
`phase2-reproduction/ci-followup/obsolete-ntfs-run-interruption.json`. The exact d6/b7 sidecar
executions did not stop or restart this process; the later SIGINT is the main task's explicitly
recorded action, not a CI retry or an upgrade of the earlier F/E.
**Do not identify session 9408 as either clean-pin regression or backfill their PASS into it.**
Other older snapshot/overlay runs likewise retain their own identities and results; they are not
relabelled as the exact archive execution above.

Preparation fixtures in the NTFS run repeatedly snapshot/hash the mounted E-drive checkout and
were observed progressing between nodes while waiting in `p9_client_rpc`. That is evidence of
cross-filesystem test overhead, not proof of a simulator/model deadlock. The ext4 source snapshot
avoided that source-location overhead without weakening tests, isolation or store safety.
Earlier in-source basetemp attempts are retained but unsuitable for CI comparison: evolution-store
safety correctly rejects unexcluded runtime stores inside source. No safety gate was weakened.

**Hosted Python 3.11 CI was not re-executed for d6e96d93.** The earlier actual hosted run
48202774369 and local official-Actions-Python target regressions remain separate evidence as above.
The successful WSL Python 3.12 full suite must not be reported as a new GitHub Actions result or
proof of Python 3.11 hosted compatibility. Software/fixture PASS is also separate from Native04
production, physical/visual quality and dataset or real-ready acceptance.

### Retained final04 independent review rejection

The earlier independent `phase2-reproduction/evidence/review-final04.json` remains an immutable
**CHANGES_REQUESTED** decision, not a software-CI PASS. It reviewed production source
`775b86cfa785d1c7f3cf7b590624599be7de6f9e` with observed HEAD d6e96d93; its original fields are
**`proven_P1: 0`, `open_P2: 3`, `phase2_ready: false`**, with R1/R2 only partially closed.
Native04 actual data PASS in that review did not override the infrastructure rejection.

| Retained finding | Independent review defect |
|---|---|
| `F04-P2-1` | Offline bootstrap copied through a dangling destination symlink outside the installer control directory. |
| `F04-P2-2` | HDF5 numeric/image audit accepted external dataset dependencies not covered by the exported file hash. |
| `F04-P2-3` | Production integrity did not bind the local executed Expert snapshot and native run configuration. |

The subsequent b7e5d3d fixes and exact **1828-pass / 8-skip / 161-subtest** regression are new
implementation/software evidence; they do **not** rewrite those original review fields or constitute
independent closure of the three findings. This CI sidecar does not grant G14/G16 or overall Phase2
READY/acceptance. Any subsequent independent re-review and final acceptance are recorded separately
by the main task against their actual source and evidence. The final04 rejection, old d6 CI and
interrupted NTFS 1F+3E run remain distinct retained records.

## Verification hardening

Independent disposable negative tests demonstrated that the initial Phase-2 verifier could accept
wrong HDF5 q/applied values, metadata references and RGB pixels. The repair reuses complete
state/action dataset readback, checks live freeze and source-bound receipts, calibration and recorded
camera transforms, and decodes every source video frame for pixel-exact HDF5 comparison.
A separate installer lock symlink issue is repaired and tested independently. Original Native02/03
artifacts and all prior review/failure reports remain immutable. See the acceptance report for the
final repair source, tests and independent re-review; implemented code alone is not acceptance.
