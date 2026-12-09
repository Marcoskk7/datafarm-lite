# Current Phase1/2 integration status

## Immutable source identities

- Rechecked remote main / PR57 merge: `67a2753cb7760c5e216d1bbb5e5a10342c012557`.
- Phase2 frozen execution source: `b7e5d3d37467ee36a551a5c3282157df18548d21` (819 source members).
- Original Phase2 docs tip: `1d8773034ba1f44518160be34ccd3f466c703509` (828 members; two docs-only commits after execution source).
- Phase1 original audit checkout: `d8564f7c025480bd22abe5abe8cf3a3eead91752`.
- Integration preserves the 12 original commits from main to Phase2 docs tip. Added implementation delta after that tip is **none**; additions are this public Phase1 snapshot and scoped documentation reconciliation only.

## Historical status is not rewritten

PR [#57](https://github.com/Marcoskk7/datafarm-lite/pull/57) is MERGED (2026-12-09T01:12:12Z), non-draft. Main [Actions run 48202774369](https://github.com/Marcoskk7/datafarm-lite/actions/runs/48202774369) failed: **1 failed / 1570 passed / 47 skipped / 161 subtests passed**; strong native broker protocol failure. These live reads supersede Phase1's open/draft status **for current navigation only**. Its historical failure log, review scope, timestamps and original hashes are retained, not relabelled as passing.

G12's historical **inventory subcheck** was PASS, while final G12 is **BLOCKED / Historical NOT READY**. Isaac G17 remains PARTIAL with physics/control failures. Native local smoke and software results do not establish full-task, Action Replay, cross-server, RTX, visual or real-ready acceptance.

## Public derivative contract

[public-provenance.json](public-provenance.json) records original_sha256 to sanitized_sha256 for exactly 22 supplied Phase1 files. Historical audit-manifest.json contains **original-private-byte hashes**, not hashes of these redacted copies. Deployment locators use logical roots; they are not executable local paths. Public copies are new derivatives; original files are not changed.

The separately supplied phase2 task book was **not** listed in the original audit manifest. Its original bytes are hashed separately here with provenance 'operator supplied intake'; this does not backfill original audit coverage. The Unified Harness proposal remains design-only.

## Validation and publication boundary

The worker will validate the **actual committed candidate SHA** in a separate WSL ext4 source copy; results/logs remain in operator-private E-drive evidence, not in this commit and not in original worktrees. A final SHA cannot be written into its own commit. No HostB unfinished result is imported or anticipated. Any later HostB report addition changes the candidate SHA and must receive its own appropriate validation.

No push or PR is performed in this worker scope. Independent deterministic source checks, independent test execution and independent model review are separate evidence classes; none is inferred from another agent's prose.
