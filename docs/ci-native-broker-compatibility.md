# Phase 2: native broker CI loader compatibility

## Scope and source

- Branch: `fix/ci-native-broker`, base `67a2753cb7760c5e216d1bbb5e5a10342c012557` (merged PR #57).
- Original hosted failure: [CI run 48202774369](https://github.com/Marcoskk7/datafarm-lite/actions/runs/48202774369).
- Hosted result: **1 failed, 1570 passed, 47 skipped, 161 subtests passed**.
- This is an interpreter/OS launch compatibility fix, not a Harness/CaP/Judge semantic refactor or a task capability experiment. No remote push or PR was performed.

## Reproduced root cause

The hosted runner uses setup-python CPython 3.11.18 under a non-system prefix and sets `LD_LIBRARY_PATH=<prefix>/lib`. Its executable is dynamically linked to `libpython3.11.so.1.0`. `run_expert` previously mounted only the executable and stdlib and replaced the environment with PATH/LANG. The loader fails **before Python starts**, the guest writes no IPC, and the trusted host reports `SCENE_EXPERT_PROTOCOL_ERROR`.

Downloaded and SHA256-verified `actions/python-versions` release `3.11.18-40260280589`, Ubuntu 24.04 x64 archive:

`099ef30fc27f0d7067a67be5a5fb7fd66154cfa1e4186c88f71c3a3070c81abc`

WSL Ubuntu 24.04, bubblewrap 0.9.0, actual Actions Python 3.11.18 (relocated under the E-drive worktree):

| Execution | Exit / IPC | Result |
|---|---|---|
| Original guest mounts + sanitized environment | 127, empty stdout | `libpython3.11.so.1.0: cannot open shared object file` |
| Original guest mounts + loader path only | 127, empty stdout | Same failure: setting the path cannot expose an unmounted file |
| Original source, original real local broker test `[True]` | Test exit 1, broker wrapper 0 / sim 1 | Same `SCENE_EXPERT_PROTOCOL_ERROR` as hosted CI |
| Repaired guest runtime | 0, observe then complete JSON messages | Empty stderr, private marker remains hidden |
| Repaired original broker test | Host sim exit 0 | Strong bwrap, real IPC completed; fixture output remains labelled fixture |

This is a same-distribution/version **local reproduction**, not a newly executed GitHub hosted CI run. It uses existing Python 3.11 test dependencies via an explicit PYTHONPATH; it is not a clean installation claim.

## Minimal repair and preserved boundaries

`src/datafarm/adapters/sandbox/python_runtime.py` resolves only configured `INSTSONAME` / `LDLIBRARY` libpython basenames from the running base prefix, stdlib parent, then configured LIBDIR (which may be a stale build-time path after relocation). Mount only exact library files/symlink targets read-only and construct a fresh loader path. Do not inherit arbitrary host `LD_LIBRARY_PATH` / `LD_PRELOAD`, mount an entire lib directory/prefix, add unrelated private resources or writable bindings. The pre-existing recursive stdlib mount is unchanged; this does not claim that every installed site-package beneath stdlib is hidden.

`scene_execution.py` wires this runtime into the existing **bwrap** launch. `-I -S -B`, network/PID/IPC namespace isolation, capability dropping, source audit, budgets, IPC methods, task source pins, Judge and recorder semantics are unchanged. PRoot routing is unchanged and no fallback was added. Existing bwrap-unavailable rejection and private-marker tests continue to execute. Since `scene_execution.py` changes, downstream source-bound freezes that hash this module require a matching new source snapshot/review; do not relabel or rewrite a historical freeze as covering this repair.

Seven runtime tests cover relocated and configured-prefix libraries, static/system-linked interpreters, basename/path rejection, symlink targets, read-only file mounts and sanitized environment. One real-worker/mock-wrapper integration test verifies launcher wiring. Existing native broker tests are not weakened or skipped.

`/.ci-evidence/` is ignored to keep downloaded interpreters, caches, failed runs and raw local diagnostics out of Git. No evidence is deleted.

## Verification

- Baseline existing WSL system Python 3.12.3: 65 related tests passed.
- Baseline existing standalone Python 3.11.18: 65 related tests passed. Its executable is not dependent on a separately located libpython at startup; this explains why prior local validation missed the hosted failure.
- Repaired Actions Python 3.11.18: **47 passed**, native broker + seven runtime tests + launcher integration (earlier 46-test run also passed).
- Repaired system Python 3.12.3: **73 passed**, native broker + scene execution + runtime tests.
- Standing-rule lint: 11 rules, no violations.
- Instruction-layer audit: no errors.
- Import-linter: seven contracts kept, zero broken.
- Full Python 3.12 software regression was attempted but **not completed**. An in-source basetemp caused intentional evolution-store safety rejections (`store inside source must live in an excluded runtime directory such as .datafarm`), making this invocation unsuitable as a full CI comparison. At least 11 instruction-test failures were separately reproduced with that layout. The auxiliary full run and default-layout instruction recheck were explicitly stopped (logs/commands retained) to finish the delegated minimal repair; neither is reported passing. Integration must run the complete CI command with its default out-of-source pytest temporary directory.

### Remaining conditions / unrelated diagnostic

A clean Actions-Python pip installation was attempted but failed on repeated `pypi.org` read timeouts fetching setuptools. The archive itself was obtained through Windows `gh release download` and hash-verified. No global Python, driver or existing venv was changed.

An expanded Actions-Python run of scene-execution tests found a **separate CaP self-check loader-path defect**: `cap/self_check.py` starts a sanitized subprocess without its runtime loader path. That test fails with worker exit 127; the original native broker test now passes. This is outside the delegated narrow CI fix, and no CaP semantics or code were changed. Existing hosted CI had passed that self-check path (the hosted executable/prefix installation differs from this relocated local package), so a new hosted run is still required after integration.

Production `run_expert` still intentionally discards raw guest stderr. This fix does not introduce unchecked guest log content into trusted diagnostics; the raw loader stderr/exit/IPC are captured by an explicit diagnostic subprocess in `.ci-evidence`. Any general bounded/secret-safe production stderr facility is separate work.

## Inspectable local evidence and shortest reproduction

Worktree: `E:\Zdragon\CodeLLM-Driven animation\datafarm-ci-native-broker`.
All raw evidence is preserved under `.ci-evidence/`:

- `actions-311-baseline-diagnostic.json`: original launch stderr, exit, IPC and argv.
- `actions-311-original-broker.log`, `.exit`: actual baseline broker failure.
- `actions-311-repaired-diagnostic.json`: repaired guest and private-marker probe.
- `actions-311-target.log`: initial 46 passing Actions Python tests; `final-actions-311-target.log`: final 47 passing tests.
- `final-minimal-312.log`: 73 passing Python 3.12 tests.
- `actions-311-install.log`: clean install network failure.
- `actions-311-repaired.log`: expanded run's distinct self-check failure.
- `full-312.log`, `auxiliary-stop.txt`, `instructions-recheck.log`: preserved incomplete/failing auxiliary runs. Final checks: `reviewed-minimal-312.log`, `reviewed-lint-standing.log`, `reviewed-audit.log`, `reviewed-lint-imports.log`.
- `software-test-environment.json`: exact test dependency versions.
- `context/receipt.json`: explicitly loaded instruction hashes.

From WSL, cwd the above worktree:

```bash
bash .ci-evidence/diagnose-repaired-runtime.sh
bash .ci-evidence/final-actions-311-target.sh
bash .ci-evidence/final-minimal-312.sh
bash .ci-evidence/lint.sh
```

Generic target regression (with a compatible installed test interpreter):

```bash
PYTHONPATH=src:tests python -m pytest -q \
  tests/test_native_scene_broker.py \
  tests/test_b_scene_execution.py \
  tests/test_sandbox_python_runtime.py
```

For a relocated Actions interpreter, explicitly set host `LD_LIBRARY_PATH=<actual-prefix>/lib`; the repaired guest constructs its own sanitized loader path. Do not rerun the baseline source-replacement script concurrently with other tests. Use a new basetemp/output directory for any rerun to preserve this evidence.
