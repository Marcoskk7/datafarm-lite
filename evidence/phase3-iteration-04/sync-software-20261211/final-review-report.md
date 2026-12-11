# Independent bounded review — G2/G3 synchronization patch

## Verdict: ACCEPT (software patch scope only)

Reviewed against base commit `19c2794191488414c83e5b26e7aa004a40afd098`. Eight modified files: six Python source/test files and two synchronization-contract docs. Exact SHA-256 bindings are in source-snapshot.json and review-receipt.json. No source changed during this review. No production/test/doc/Git/PR edits by reviewer.

Original P1 G2G3-SYNC-01 is closed within the examined online gate/export/qualification scope. No new reproducible blocking P1 or P2 found in this bounded review. This is not a claim of exhaustive adversarial coverage or Phase 3/GPU acceptance.

## Findings and evidence

1. `_sync_groups` validates explicit identifier syntax and capture echo against authoritative quality declarations before pooling/selection. Omitted echo remains allowed. A member's alignment failure, mismatched strides, incomplete group clock or time spread >1e-9 invalidates every declared member. Full-group checks precede smaller selections; source-bound receipt re-evaluation prevents saved decisions bypassing these checks.
2. Independent positive/negative controls show a broken group cannot contribute through one remaining camera or one apparently valid member. Other declared groups remain usable when critical-role/event coverage permits. State/action stays independent from RGB failure.
3. Group source clocks are compared using full max-minus-min spread, not pairwise drift that could hide a >1e-9 three-camera spread. Individual capture->Episode tolerance remains 1e-9. Independently tested spread 8e-10 is accepted, while changing exported HDF5 time to a rounded Episode value is refused: HDF5->capture comparison is exact.
4. Export writes authoritative `frames/<camera>/<variant>.sync_group` and exact-selected `meta.camera_sync_groups`, including empty string for independent streams. Qualification readback compares both with sealed external declarations and re-evaluated receipt; missing/tampered grouped attributes and fabricated independent metadata are rejected.
5. Legacy ungrouped sources may omit the new group/map attributes; present claims still authenticate. Compatibility retains the existing rule that receipts from changed evaluator code require independent re-evaluation; this patch does not waive old source hashes or rewrite past receipts.
6. `validate_quality_camera_contract` adds RenderSpec identity/stride/group binding in resolve_inputs before simulator startup. Independent probes reject omitted/changed group and boolean stride. This helper relies on preceding RenderSpec validation; it is not a parallel Camera IR.
7. The two doc additions accurately scope this as a software-only synchronization closure and leave Isaac/server/GPU qualification NOT EXECUTED. No required expansion into multi-view per physical camera or simultaneous multi-variant exports is inferred; existing documented selection policy is unchanged.

## Executed scope

- Targeted pytest: 24 passed, zero skipped/failures/errors, 9.58s, process exit 0. Cases: invalid group syntax; stride/echo/missing/clock group-wide failure with other group preserved; three-camera full spread; legal grouped and independent clocks; exporter subset bypass refusal; HDF5 group/map tamper or omission; ungrouped legacy attrs; invented independent sync.
- Six independent probe scenarios, process exit 0: omitted grouped echo roundtrip; 8e-10 spread plus exact-time tamper refusal; forged echo whole-group invalidation/subset refusal/other-group readback; missing group member remaining-subset refusal; legacy omission plus invented map refusal; actual RenderSpec group binding precheck.
- Six Python files AST parsed without execution/import, PASS.
- Author's 106passed and parent's three-file full integration are NOT counted as independent results here. No full CI repeated. No SSH, simulator, GPU, physical/task rollout, training or test dataset generation.

Raw stdout and JUnit: targeted-stdout.log, targeted-junit.xml. Independent probe code/stdout/results are preserved. CPU fixture HDF5 files are synthetic software test artifacts, not acceptance/training data.

## Residual boundaries

Server and real Isaac G1/G4 plus dynamic camera/quality matrices remain user-deferred. Existing per-camera unique selected stream/variant policy is unchanged. Only the captured hashes define this acceptance; later source edits require a new review. No merge recommendation for the overall unfinished Phase 3 goal.
