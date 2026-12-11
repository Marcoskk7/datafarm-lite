# Independent review — main / I04 PRoot merge and portable Episode fix

## Verdict

**PASS — scoped software review. No remaining reproducible blocker identified in the corrected legacy preflight reader or portable dependency fix.**

This is an independent review execution, not producer self-certification. It does **not** approve PR merge, certify the full Phase 3 goal, or establish merged-source server reproduction/Isaac RTX acceptance. Full CI and an actual server readback remain separate requirements.

- Reviewed at: 2026-12-11T23:49:43.461076+08:00
- Checkout: `C:\Users\31557\.codex\worktrees\phase3-grasp-physical-reliability\datafarm-reproduction-infrastructure`
- HEAD: `939af04610ff5c4a591ec45b755b7484dbac0662`
- origin/main: `a2c7b1ccd9ca310315cdd077415a38c11e1b0853`
- Merge remains in progress; verdict binds to the file hashes below, not an eventual merge commit.
- Reviewer actions: read Git versions/current files and existing evidence; execute isolated readback functions in memory; write only this authorized external review file. No source edits, production simulation, remote job, or duplicate pytest run.

## Subjects and hashes

| Current file | SHA256 |
|---|---|
| `src/datafarm/entry/reproduction.py` | `c4bc0c98a04fb6e514e6510fed6a6b3f31080b3594505735197b58bc143b5490` |
| `src/datafarm/adapters/sandbox/scene_proot.py` | `14a7e4eab24a29f8e81780565f0d472452ceece263970ae06779bf1e62869fed` |
| `src/datafarm/entry/scene_job.py` | `aac2ffa05a949cc4431d8f5f0d7c53684ef7323a051f287022415f6af4bb7d47` |
| `src/datafarm/entry/reproduction_backend_contract.py` | `6f87e556d3900bfd33d493c625525436c7f43736411d504973697a25e890ee58` |
| `tests/test_reproduction_proot.py` | `07c98ae2be55c5141030e1201f1d69785084062386d971e8d99401b28d5040b6` |
| `tests/test_reproduction_runner.py` | `aba52d6cde4271685e7b373cdad634c11d72d74cc20cf678dcf571c707291c66` |
| `tests/test_reproduction_resources.py` | `792435dcc70e700ed636870a7b4ebdc8d5452cf37864b76a1b488e88a411da62` |

## Resolved finding: actual legacy Native03 preflight format

The previous implementation rejected authentic legacy evidence by requiring top-level `expert_runtime`, `expert_runtime_record`, and `expert_runtime_dependencies` in preflight. The historical producer did not emit these fields; runtime metadata was in `checks[worker.ipc].actual.runtime`.

Current `src/datafarm/entry/reproduction.py::audit_expert_execution` (188–245):

- Selects legacy only for dictionary runtime inputs with no `execution_profile`.
- Reads legacy runtime from `worker.ipc.actual.runtime` and checks mode=proot, isolation=weak, security_boundary=false.
- Requires legacy worker IPC, resource closure and native EGL checks to be PASS and required.
- Checks complete input dependencies against current runtime in `runtime_inputs`; checks deployment dependencies against inputs and Episode portable identity against the runtime record/dependency identity.
- Returns `legacy-proot-dictionary`, never upgrades old evidence to PROOT_COMPAT.
- New path/binding execution still requires original-document identity, dependencies, top-level preflight binding and complete real compatibility / IPC-after-timeout evidence.

### Independent, isolated readback

Read the actual retained file:
`../native-proot-cli-software-20261211/server-preflight-01.json`.
Its top-level fields contain no expert runtime binding; the actual legacy worker runtime was used without adding new preflight fields. The audit function was extracted from the reviewed source and executed in memory. Runtime normalization and deployment/Broker file access were controlled bindings to isolate the corrected reader; this is not a full filesystem/server verification.

| Case | Observed result |
|---|---|
| Authentic old preflight layout | ACCEPTED, profile=`legacy-proot-dictionary` |
| Change actual IPC runtime Python hash | REJECTED: legacy preflight runtime/weak IPC identity differs |
| Change deployment dependency hash | REJECTED: deployment expert runtime binding differs |
| Change Episode portable dependency hash | REJECTED: Episode expert execution runtime hash/mode differs |
| Claim PROOT_COMPAT on unchanged old proof | REJECTED: PRoot preflight runtime hash/configuration differs |

The underlying prior Native03 report, `../native-proot-cli-software-20261211/server-verify-03.json`, records PASS, 20 checks, 26 states / 25 actions and HDF5 SHA256 `239d708bda493f514c527e1ebbe6b677a257be234aec8ccca405ecc6c39165f5` under the old source. That report is historical evidence, **not** a complete rerun of the new verifier. The corrected read path no longer has the identified deterministic metadata mismatch; complete current-source Native03 verify on its server filesystem is still NOT EXECUTED by this reviewer.

### Regression coverage inspected

`tests/test_reproduction_proot.py::test_legacy_dictionary_run_keeps_old_scope` now omits top-level runtime fields and supplies actual worker IPC format. `test_real_legacy_format_still_rejects_identity_drift` covers IPC runtime, input dependencies and Episode tampering. New path tests preserve bytecode/libpython drift rejection and full canary requirements. These test contracts match the minimum repair; their fixtures are not production evidence.

## Portable fix

- `scene_proot.py::dependency_identity` (99–102) returns only schema, dependency digest and file/library counts.
- `scene_job.py::execute_job` (29–39, 110–126) keeps the full manifest in configuration, compares it before recording and after recording, and passes only the compact identity into `execution_runtime` for Episode recording.
- `scene_job.py::verify_authority` compares runtime record without the additive `dependencies` field; full dependency validation remains separate. This avoids treating a portable additive record as a binary-runtime mismatch.
- `reproduction.py::episode_runtime` derives the same identity for verification rather than embedding host paths in Episode metadata.
- Independently executed the actual `dependency_identity` function in memory on a manifest with absolute stdlib/libpython paths. Result contained only schema/hash/counts; no `/private` path appeared.
- Inspected `test_dependency_episode_identity_is_portable`, `test_scene_job_dependency_boundary`, bytecode-loading demonstration and alias/FIFO/directory-link tests in `tests/test_reproduction_runner.py`.

No remaining reproducible portable-schema blocker found. Portable **representation** does not promise path-independent hashes across relocated deployments: the full manifest remains host-bound provenance.

## Main / HEAD contracts retained

1. CLI path binding preserves original JSON bytes; explicit invalid inputs never fall back to bwrap. Old dict API remains explicit compatibility, not the default deployment route.
2. PRoot is weak path translation, not a readonly/network/PID/secrecy boundary. bwrap-only failure is diagnostic on explicit PRoot, but does not waive resource/EGL/IPC checks.
3. Real nonroot ptrace/rootfs/mapping/exit/timeout probes plus IPC followed by timeout remain required for PROOT_COMPAT.
4. `Stages` rejects input/source drift before execution-bearing preflight. Failed preflight is retained and not implicitly rerun on resume.
5. Full stdlib/bytecode/libpython aliases/targets and launcher bytes remain identity inputs; `-B` does not justify excluding existing `.pyc`.
6. `audit_deployment_inputs` retains exact interpreter/module/factory/config/seed/attempt/output argv equality, without duplicate dict(zip) normalization.
7. Terminal HDF5 scalar handling, complete observation/action tail, source terminal pixels and state-derived camera pose checks remain in place; raw PNG and legacy decoded video paths remain distinct.
8. Main resource test changes relative to HEAD were whitespace-only. Closure/hash/path, protected resources, interrupted restore and no-overwrite contracts are unchanged.

## Test evidence and remaining validation

- Read `regression-03.log` / `.exit`: **451 passed, 3 skipped, 132.56 s, exit 0**. This was the earlier fixture iteration; do not label it final acceptance for the corrected current bytes.
- Current parent-owned regression04 status: **NOT COMPLETED at review time; no final result claimed**.

Latest available regression04 log excerpt:
```text
........................................................................ [ 15%]
........................................................................ [ 31%]
...........................
```

Reviewer did not execute full CI or production simulation. The three earlier fixture failures reported by the parent are not listed as production defects; this review instead inspected the actual runtime contracts and authentic historical evidence layout.

Remaining acceptance work: finish corrected regression04, run full CI on committed merged source, and independently run verify against real server resources (plus a fresh merged-source native→verify when required). Isaac Lab/RTX and full task physical/visual acceptance are outside this scoped review.

## Known nonblocking limits

- `stdlib` is declared, bound and hashed; the launcher alone does not prove that CPython's active import paths use exactly that directory. A genuine guest sys.path/sysconfig/module-path readback is needed before claiming active stdlib equality. No evidence here establishes that the server actually used the wrong directory.
- Runtime dependency coverage is scoped, not a complete transitive OS/dynamic-loader closure; checks do not prove absence of transient mutations restored before readback.
- Native smoke remains fixed-scene short TCP displacement with offline state replay, not 47mm grasp/holdout, action replay, online RGB or Isaac RTX. Data remains simulation-synthetic, not real-ready.

## Closure

The reported legacy preflight incompatibility is resolved at the exact reader/API level and corroborated using authentic retained preflight layout. Portable Episode metadata is consistent across producer and verifier. **No remaining reproducible blocker found within the requested repair scope.** No historical evidence was rewritten or promoted, and no PR was merged.
