# Commands and dataset reading — Iteration02

All outputs are simulation-synthetic, not real-ready. Existing runs must be checked/resumed under their existing ID; do not run launch-iteration02-stage.py again on an existing run. No Holdout commands are provided or authorized.

## Exact deployment paths (PowerShell)
```powershell
$S='/mnt/c/Users/31557/.codex/worktrees/phase3-control-and-capture-fix/datafarm-reproduction-infrastructure'
$PY='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/environments/native/bin/python'
$R='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-02-control-capture'
$GD='/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-lite/.git/worktrees/datafarm-reproduction-infrastructure2'
# Minimal read-only completed-run audit (PowerShell; parses already-saved metadata only).
$RW='E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-02-control-capture'
Get-Content -LiteralPath "$RW/manifests/run-finalization-02.json" -Raw | ConvertFrom-Json | Select-Object -ExpandProperty runs | Select-Object run_id,after,original_gaps
Get-Content -LiteralPath "$RW/runs/ledger/PRUN-20261210-1006-p3iter02-export-b01/workers.json" -Raw | ConvertFrom-Json
# datafarm_runs.py check is a ledger-WRITING liveness check; completed runs normally return NOT RUNNING/exit1, not a failed data audit.
# Windows .git worktree absolute pointers are not valid Linux paths: bind Git explicitly only for this checkout's test/audit command.
wsl -d Ubuntu-24.04 --cd $S -- env PYTHONPATH=src:tests PYTHONDONTWRITEBYTECODE=1 MUJOCO_GL=egl PYOPENGL_PLATFORM=egl GIT_DIR=$GD GIT_WORK_TREE=$S $PY -m pytest -q -p no:cacheprovider tests/test_native_control_governor.py tests/test_control_attempt_receipts.py tests/test_cap_speed_mode.py tests/test_native_mujoco_migration.py tests/test_b_action_replay.py tests/test_native_action_replay.py tests/test_reproduction_backend_contract.py tests/test_task_cost_budget.py --tb=short
# Observed:205 passed+7subtests, logs/integration-fixture-native-tests-02.log.
wsl -d Ubuntu-24.04 --cd $S -- env PYTHONPATH=src:tests PYTHONDONTWRITEBYTECODE=1 $PY -m pytest -q -p no:cacheprovider tests/test_terminal_capture.py tests/test_b_image_hdf5.py tests/test_native_mujoco_replay.py
# Observed earlier:98passed4skip, logs/capture-independent-host-tests-01.log.
wsl -d Ubuntu-24.04 --cd $S -- env PYTHONPATH=src:tests PYTHONDONTWRITEBYTECODE=1 $PY -m pytest -q -p no:cacheprovider tests/test_judge_execution_classification_v1.py --tb=short
# Historical exact selection:55passed, logs/judge-independent-host-tests-05.log. Source/env provenance limits: reports/test-command-provenance-01.md/json; a new run is not guaranteed the same count.
wsl -d Ubuntu-24.04 --cd $S -- env PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 GIT_DIR=$GD GIT_WORK_TREE=$S $PY tools/audit_instruction_layers.py
wsl -d Ubuntu-24.04 --cd $S -- env PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 $PY tools/lint_standing_rules.py
```

## Actual production entry sequence
Commands actually executed are preserved in `runs/ledger/*/workers.json` and launch logs. Script versions/hashes in final manifests, including retained failed-prepared script.

- `check-scene-01.py`: source prepare + plan/check of same-backend native scene (see integration-scene-check-01.json for subprocess argv).
- `launch-iteration02-stage.py judge`, `launch-iteration02-stage.py A`, `launch-iteration02-stage.py B`: initial ledger-mediated stage launches only; existing IDs must not be recreated.
- `resume-dev-remaining.py A/B`: unmodified Broker/XH existing request and result IDs; parent A closes after2infra failures; B all3 raw outcomes retained, no new API call.
- `run-a-verification-child.py A`: original first execution refused prepared round; saved failed script. Recovery sets only the unallocated round to running, preserves rejected request, distinct recovery note; no rerun of Dev18109/14970.
- `export-dev-cohort.py a/b`: real recorded-state renderer plus two HDF5 modes; already-delivered Episodes are source-ref checked and skipped. A3 written first, parent ledger denominator registration failed afterward. All files remain.
- `register-a3-export-recovery.py worker`: child only verifies existing A3 source/HDF5, never re-renders or re-exports. Fast worker exited0 before launch settle; launch's not-persistent warning preserved, later check confirms idle_awaiting_finalize.

`inspect-closeout-evidence.py` / `compile-api-metrics.py` are read-only evidence aggregation (write only new reports); none call physics or API. No context size cap was raised, no raw history/feedback removed.

## Independent HDF5 reading
One inspectable sample:
```powershell
wsl -d Ubuntu-24.04 -- env PYTHONDONTWRITEBYTECODE=1 $PY -c "import h5py; f=h5py.File('$R/hdf5/experiment-b/a-0001-s18109/image-state-action.h5','r'); f.visit(print); f.close()"
```

`reports/dev-export-inventory-02.json` maps every A/B source Episode reference to HDF5, render manifest and Judge sidecar. Use group+round path+Episode SHA, not round-local attempt/episode ID alone. State N+1/action N; `/frames/<camera_id>/<variant_id>/rgb` holds periodic RGB; `/frames/<camera_id>/<variant_id>/terminal/rgb` holds the separately captured terminal RGB; `/frames/<camera_id>/<variant_id>/observation_intervals` binds image samples to full tail action intervals. Same SI/world/XYZW clock and camera binding as source. `/meta` keeps raw termination; a complete image dataset may contain task-error Episode. All twelve HDF5 are independent integrity-qualified negative recordings, not successful-task dataset admission.

## Re-export without new physics (fresh directory only)
```powershell
wsl -d Ubuntu-24.04 --cd $S -- env PYTHONPATH=src $PY -m datafarm.entry.episode_export --store "$R/runs/integration-scene-01/store" --episode-ref "$R/runs/experiment-b/round/rollouts/a-0001-s18109/native-parent/native/episode-ref.json" --output "$R/hdf5/reexport-b1-fresh.h5" --manifest "$R/hdf5/reexport-b1-fresh.h5.json"
```
This last command is a documented future rerun, not executed in this delivery. Existing outputs must not be overwritten. Rendering again uses tools/render_native_mujoco.py with a fresh output directory, exact checked scene and Episode, explicit new ledger run; it is OFFLINE recorded-state replay, not a new successful manipulation.

## Remaining negative evidence
- Original clean-source fullsuite:23fail2083pass8skip51error; raw log retained. WSL Git pointer, temporary interpreter shebang and terminal seal fixture failures separated; no unqualified fullsuitePASS claim.
- B adaptive repair context refused locally326750>256000chars; one actual actor response only. Do not retry HTTP under a fake old ID or treat it as500.
- A0/3,B0/3, no lift/transfer GroundTruth. Original Holdout0/5 preserved; do not start any new Holdout at closeout.
Historical Judge/Capture exact argv were recovered from actual host execution records in `reports/test-command-provenance-01.md/json`. Historical result logs alone do not bind a full dependency/environment or tested source hash; no claim of re-executing those historical runs at final HEAD.
