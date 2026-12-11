# sync_group P1 software repair

Base: `19c2794191488414c83e5b26e7aa004a40afd098`. No commit/push. Only the four authorized files were edited by this worker; parent-owned concurrent changes are excluded from repair.diff.

## Semantics

Quality spec is authoritative; capture echo may be absent for legacy producers, but any supplied echo must match. Explicit null/empty/invalid IDs fail RGB only; use kernel.schema.IDENTIFIER_PATTERN. Same group requires equal sample strides, complete control_step arrays and the full group time spread <=1e-9. Individual source-time/state binding is unchanged. A missing or misaligned member invalidates the entire declared group before RGB pooling, segment evaluation or selection, so selecting one bad-group member cannot evade validation. Other reliable groups and independent streams remain usable. Independent sizes/clocks remain supported.

Receipt camera_statistics and per_camera_eligibility include authoritative sync_group. HDF5 frame groups carry sync_group; meta.camera_sync_groups is JSON of selected camera IDs only, mapping independent cameras to empty strings. State/action-only export maps {} and has no frames. Old no-group source contracts export with independent metadata. Parent handles independent readback and legacy-file compatibility.

## Actual tests

Before repair: 18 failed /79 deselected /8.00s, exit1, confirming defects. After initial repair:18 passed /79 deselected /6.63s, exit0. Additional edge cases then added. Final COMPLETE two test files:106 passed /0 skipped /28.92s, exit0. Counts overlap and must not be added. Full run source hashes unchanged. AST parse PASS; scoped git diff --check PASS (CRLF normalization warnings only). Full JUnit, stdout/stderr, execution timestamps and hashes retained alongside repair.diff and repair-receipt.json. Before failures retained, never erased.

The fixtures are synthetic software data only, not physical/visual qualification. Isaac/server/simulation/training NOT EXECUTED per explicit user deferral. No Git/CI/PR operations by this worker.
