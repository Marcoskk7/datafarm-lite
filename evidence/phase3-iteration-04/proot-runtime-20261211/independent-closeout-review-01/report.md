# Independent PRoot documentation closeout review 01

## Decision: ACCEPT — finite documentation closeout only

**No blocking finding in the final reviewed snapshot.** Accept the NEW documentation as a bounded record of explicitly selected weak-isolation PRoot, recorded host-stub IPC/regression evidence, exact-copy provenance, and separate CI results. **REJECT** security/physics/readiness promotion, G1/G4/Phase4 acceptance or original-goal completion. One LOW nonblocking hardening item follows.

Timestamp UTC: 2026-12-11T12:35:49.995Z. Repository HEAD: `b6924905fa29050ddf9b41548f9d04b15f5f9807`.

Separate reviewer reasoning execution, disjoint from parent static checks/commit preparation and earlier IPC review. No SSH/network/install/test/probe/runtime execution, GPU work, source/doc edits or hidden judge/secrets access. Only this report and review.json are written externally; nothing is copied into Git.

## Scope and final snapshot

Read AGENTS.md first, then repository authority/mode/role/manifest and directly routed orchestration/run-launch skills. Current read-only limits override generic pipeline/context/test instructions. Read current working/staged Git diff **docs/ and .gitattributes only**; staged scoped diff empty. Semantically read the named evidence README/index, IPC04 result, Python312 runtime config, regression03 JUnit, ssh064/074/082/087, b692490 CI summary and earlier independent IPC report. Other indexed files were read solely for SHA256 and length, not interpreted. No unrelated history was semantically inspected.

Final README includes literal printf backslash-n, `cd "$R/checkout" || exit 1`, and `(exit "$CODE")`. Parent/human-reported Windows importlinter7kept/0broken, standing11/0, instructionerrors[], diffcheckPASS and retained external WSL failures are acknowledged, **not independent reviewer test results**. Latest planned PR-body cleanup is parent-owned, not inspected or certified here.

- Final docs/.gitattributes diff SHA256 (UTF-8 Git output): `aba82ccff0dfbf1f4c3c76e3eff838695374119ddac228e89bafe6208f000fe8`.
- Final evidence README bytes SHA256: `a8e683d217275a89b50ce82450b0c37230558144e6e248149cc821c137008699`.
- Index bytes SHA256: `bd3efe27cf03e3cc4711b87ede029512acb77fd32e291fb3a88159b45252bdae`.

## Actionable finding

### CLOSEOUT-01 — LOW, nonblocking: guard fresh output allocation

Evidence README line58 uses fresh mktemp output, but does not explicitly stop on allocation failure. In a non-errexit shell OUT can be empty and subsequent redirections target /stdout.log and /results.xml. **Before operational reuse add `|| exit 1` to the OUT assignment**, preserving final `(exit "$CODE")`. This is failure-path hardening, not a failure of the recorded successful regression. Existing-installation prerequisites and static-only scope make it nonblocking for documentation closeout. Recipe assumes ordinary non-errexit shell behavior to capture CODE, as did ssh082; no portable installer or independently executed reproduction is accepted.

## Finite claim checks

| Subject | Conclusion / basis | Limit |
|---|---|---|
| Explicit selected PRoot is current; bwrap-only prerequisite historical. | ACCEPT: Current human instruction, final README/new docs, prior review. | Earlier correction artifact hash-only; no Codex sandbox change or implicit fallback. |
| Recorded PRoot5.1.0 nonroot ptrace canary PASS. | ACCEPT: ssh064: setpriv65534, version, PTRACE_CANARY_EXIT=0,exit0; wrapper/binary/libtalloc hashes. | rootfs=/ diagnostic only, not production guest/security/physics. |
| IPC04 eight qualified PASS results,exit0. | ACCEPT: 8PASS entries; first6 exactly match ssh074 stdout; runtime object/config digest match independently. | Host Actions stubs; import host precheck; two host-integrity outcomes not additional guest launches. Final2 supported by aggregate, not individual ssh074 stdout. |
| Regression03 records31passed/0skipped/exit0. | ACCEPT: 31JUnit testcase elements,0errors/failures/skipped; ssh082 summary/exit0. | JUnit9.095s, pytest9.25s,receipt12.563s distinct; real launches and fixtures mixed,not physical episodes. |
| 51 indexed copies exact,711942bytes,0mismatches. | ACCEPT: Independent SHA256/length checks against recorded index and external originals. | Content identity only, not semantic truth or remote runtime attestation. |
| Server47c0843 not documentationb692490; src/tools/tests identical. | ACCEPT: IPC/index/README pins, local Git HEAD and empty scoped comparison; equal subtree object IDs. | No broader tree or next-commit execution equivalence. |
| b692490 CI results separate; next docs commit requires own CI. | ACCEPT: Summary push48774050021 completed/success2900/35/161/668.58s; PR48774058667 completed/success2934/36/161/665.91s; raw hashes match. | No sums/skips-as-PASS or actual merge-preview tree attestation. |
| Weak isolation and retained failures/no G1/G4/Phase4 acceptance truthful. | ACCEPT: Final scoped additions, README, prior finite review and exact-copy catalog. | Failure classifications attributed to prior review; graphics/rawmetadata not re-probed. |

Snapshot tamper directly changes a host temporary expert snapshot and detects persistent mutation on context exit; it does not run yielded guest argv or enforce readonly. Expected-source mismatch is a host comparison before launch. These interpretations come from the earlier separate review and the aggregate result, not newly executed experiments. Module/class ordered observe/move_tcp x0.25/move_gripper width0.1 calls are real process IPC into trusted-host stubs, **not robot motion**.

Runtime labels security_boundary/readonly_enforced/network_isolated/pid_isolated=false are consistent throughout. Host simulator/Judge/store authority is architecture, not hidden judge secrecy or hostile-runtime containment. Copied Python917files/128663481bytes remains producer/prior-review evidence; its manifest was hash-only. Selected-component hashes do not establish immutable transitive closure.

Old probe01/02 false diagnostic FAILs and real regression01 collection/regression02 interpreter-access failures are retained exact. They are not overwritten/relabelled; classifications are attributed to the prior reviewer. Whole01-to04 change is not just assertion repair because worker runtime changed. Old native bwrap-only L3 remains failed and verify not executed.

ssh087 records empty source-status/process-match output plus torch2.3.0/CUDA12.1/driver580.95.05. Accept only that recorded snapshot, not continuous absence or a comprehensive global no-change audit. Server/client clocks are not established synchronized.

## Copy hashes, links, attributes and source pins

**51/51 indexed copies match recorded SHA256/byte lengths AND external originals;711942bytes;0mismatches/missing originals.** All indexed destination paths stay inside the evidence directory. review.json retains all per-file hash records. Hash-only artifacts (including scripts, old logs/results, correction JSON, closure manifest, original CI logs and prior review.json) were not promoted to semantic evidence.

Checked49Markdown link occurrences across six scoped docs and evidence README: 32local targets exist;17remote targets not accessed;0missing. **All6 new PRoot links resolve to the intended evidence README**. CI links match summary run IDs. Local existence is not validation of linked claims; no live network reachability check.

Existing broad evidence -text preserves bytes; new scoped -diff changes presentation only. git check-attr confirms text/diff unset and eol unspecified. This is not attestation and does not replace hashing.

Local Git comparison `git diff47c0843 b692490 -- src tools tests` empty. Both src object IDs `1ee058334a33d3b88a2618eeb91f7ed8da316535`; tools `4e89644815f7343e0f45777a71fd73641b6034e6`; tests `8c00057a806ec0ad2a4f89a3468b395ebb33f94e`. No claim server ran b692490 or a later docs commit.

## Rerun and CI correctness

Final recipe matches the original ssh082 server base/PATH/private LD_LIBRARY_PATH, isolated trusted-host Python bootstrap with explicit src/tests/pytest paths, existing suite and150s timeout. Guest -I -S -B behavior is attributed to the prior implementation review, not inferred from host -I -B. Fresh output protects original evidence; CODE saved immediately, literal newline printed and final subshell preserves timed-test status after cat. **Static recipe ACCEPT with stated existing installation/pins/shell prerequisites; runtime replay NOT VERIFIED.** IPC04 must not be rerun in its occupied directory.

CI summary lists both executions completed/success with headShab692490; referenced raw-log SHA256 values match indexed copies/originals. Push and PR counts/durations remain separate, no summed denominator, skips not PASS. Raw logs were hash-only and no remote status was queried. **Actual PR merge-preview commit/tree is independently unattested** by this bounded review; do not conflate headSha with checkout tree. Detailed lint/instruction success is summary-attributed, not independently full-log audited. Follow-up docs commit needs its own CI.

## Limits and parent handoff

Graphics/ICD and unwaived raw-dependency conflicts remain carried-forward blockers. G1/G4 BLOCKED; full Isaac C/Q, Episode/RGB/IDs/quality/HDF5/readback NOT EXECUTED. No physical, RTX, full-environment or real-ready acceptance.

REJECT every promotion to bwrap-equivalent secrecy/readonly/network/PID security,8physical episodes/8guest launches/31physical episodes, immutable runtime closure, serverb692490 execution, new-commit CI green, merge/tag/freeze/Phase4/holdout/training or complete original goal.

Acceptance binds the observed final diff/README/index and51copies only. Subsequent edits, PR-body update, commit preparation, copying this review into Git and own-commit CI are parent responsibilities. Earlier review ACCEPT and human static-check successes are not unlimited inherited certification.

One local review-report code-construction attempt failed JavaScript parsing before execution; it performed no write or runtime work. Corrected code wrote only the two external deliverables.
