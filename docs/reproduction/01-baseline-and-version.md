# Code baseline and Phase 1 increment

## Verified identities

| Role | Full SHA | Evidence |
|---|---|---|
| Phase 2 development base / PR #57 merge | `67a2753cb7760c5e216d1bbb5e5a10342c012557` | GitHub main API, fetched origin/main, clean dedicated worktree |
| Pre-merge main | `f15ef507bf2a23aaaee2fa51dbe546b0a283ff86` | Existing Git object and Phase 1 source inventory |
| Historical Native production execution | `8649c679ebb51d286ba23c59a8e59ae6d46e5c62` | Original Episode module pins; source archive readback |
| PR #57 docs head | `d8564f7c025480bd22abe5abe8cf3a3eead91752` | Preserved native-integration checkout |
| run-1206 historical source | `be550e33d9aac01de7baed026149c12557f5d2d0` | Git object and historical verification README |
| Independent CI repair | `e372825f6cb60f9f505a611cc4e6a6d776fce4db` | fix/ci-native-broker; cherry-picked as `d1d9de1` |

PR #57 is MERGED; its merged-main Actions run `48202774369` failed with 1 failure,
1570 passes, 47 skips and 161 passing subtests. Actual failed node:
`test_real_local_broker_job_host_and_strong_guest[True]`; error
`SCENE_EXPERT_PROTOCOL_ERROR`. [Diagnosis](../ci-native-broker-compatibility.md) includes actual
Actions Python 3.11.18 loader exit 127/empty IPC and the minimally repaired target regression.
No hosted rerun has been claimed from local test results.

## Protected workspaces

The existing native-integration checkout remains at d8564f7 with its untracked Phase 1 audit and
user task book. The E-drive datafarm-lite shared Git database, historical worktrees and backup bundle
are retained. No reset/clean/delete was used to create this new branch.
The current chat's C-drive detached checkout is not the Phase 2 execution baseline.
New worktrees use relative `.git` pointers checked by both Windows and WSL Git; shared database is
not moved or modified to repair a WSL path.

## Freeze/source fidelity

The original frozen Judge's 74 protected files all match the available historical bytes. Its
60 source dependencies include one scene_execution.py WIP byte version differing from the nominal
8649c67 Git archive (59/60 match). The actual 60-file source snapshot is retained separately;
no exact Git-source claim is made for that WIP. All 78 prepared asset source files hash-match.
Current merge source also differs in scene_execution.py. A new deployment freeze must use the
existing compiler and exact retained independent author/reviewer requests/receipts, with a new ID
and anchor; thresholds/conditions/source input are not changed and the historical bundle is not
rewritten. Any request mismatch rejects reuse without submitting another model call.

## Incremental audit

This records the post-merge CI failure and the new source/resource/installation evidence, without
rewriting Phase 1 conclusions. Historical state playback HDF5 remains readable, but recursive
Episode `f7a8e… → task 58fa… → scene f40fd7…` has a missing original SceneGraph. It is BLOCKED
for exact historical dependency reproduction, not repaired by substituting the new TCP smoke scene.
See the acceptance report for actual execution source and current Git status.
