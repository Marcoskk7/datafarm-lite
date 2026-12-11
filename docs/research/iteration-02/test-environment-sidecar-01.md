# Scoped test environment sidecar — closeout

## Status

**Fixture PASS: actual 24 passed in 16.19s, exit0. Five-module aggregate INCOMPLETE / UNKNOWN (not a completed rerun).** No further runs. Only `tests/test_scene_authoring.py` modified; no runtime/other tests/API/physics/Holdout/commit.

## Baseline and environmental evidence

- Original fullsuite retained:23fail/2083pass/8skip/51error/161subtests. Not rerun.
- Actual WSL default `git ls-files`:exit128; Windows `E:/...` worktree pointer is interpreted relative to current checkout.
- Actual explicit Linux GIT_DIR/GIT_WORK_TREE:exit0; first probe834tracked files. `.git` unchanged.
- First scoped attempt had `PYTHONPATH=src`, missing `tests`, so `render_policy_fixtures` collection failed. Log retained, corrected environment is **`PYTHONPATH=src:tests`**.
- Actual scene baseline with corrected Git/import environment: **5failed/19passed,17.77s**. `fake-check` shebang uses `sys.executable` with spaces and execution yields Errno8 Exec format error. Therefore fixture fix is confirmed, not guessed.

## Minimal fix and actual regression

`check_runner` writes temporary `fake check tools/scene_assemble.py`, then calls existing `check_with_tool(python=sys.executable, tools=tools, ...)`. The selected interpreter and script are argv elements; no shebang/chmod reliance. Script asserts `check` argv, still checks Native backend/config and writes original fake check document/exit code. Existing acceptance/diagnostic assertions not removed.

Actual fixed module: **24passed16.19s**, `logs/scoped-scene-fixture-fixed-01.log` (saved before user stop). No additional rerun of the main's scene-fixture-fixed-host-02.

## Five-module limitation, not hidden waiting

Corrected five-module command did execute, with `PYTHONPATH=src:tests` and explicit Git environment, but is **not completed**. At~12min actual pytest PID305/prepare children remained alive in `p9_client_rpc` cross-mount snapshot I/O; source snapshot is copied repeatedly by fixtures. Reviewer sent SIGINT to verified own pytest; log contains15progress dots, KeyboardInterrupt and pytest teardown KeyError, exit1. These dots are not an independently verified completed pass count. Earlier E-basetemp attempt was stopped after verified slow I/O; no count. No reviewer pytest remains.

Do not equate explicit Git probe success with all five modules passing. Global GIT_DIR may affect temporary repos; no forced pass or untested wrapper. Future source-specific wrapper/environment routing can be considered separately. Windows extra collection lacks pydantic, not a fixture success proof.

## Evidence / handoff

- `logs/scoped-test-env-probe-02.log`: default/explicit Git and original Python.
- `logs/scoped-scene-fixture-baseline-01.log`:5fail19pass.
- `logs/scoped-scene-fixture-fixed-01.log`:24pass.
- `logs/scoped-test-env-baseline-01.log`:first import gap.
- `logs/scoped-test-env-final-01.log`:interrupted five-module attempt.
- JSON includes SHA256, exact diff and environment.

No physical/data success claim. Sidecar closed with gaps; returning write scope to main. No more tests or source changes.
