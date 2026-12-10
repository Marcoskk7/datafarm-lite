# Iteration 03 — bounded CI fixture repair sidecar

## Result and scope

**SCOPED MODULE PASS; remote CI remains the saved failed run (not rerun).**
Only `tests/test_reproduction_runner.py` was authored in the shared checkout. No commit,
API call, physics experiment, Holdout, full suite, production gate/control/export change,
or rewrite of earlier run data was performed. This is software fixture evidence, not
physical task success or online terminal-render evidence.

## Original failure

Saved GitHub Actions run **48461573773**, job **148862976769** ended with:
`2070 passed, 81 skipped, 17 errors, 161 subtests passed in 320.95s`.
All 17 errors occurred in `image_source` setup, before the intended tamper tests ran:
`native image export requires terminal capture; no full tail export`.

The fixture reuses newly generated synthetic Episode/MP4 objects and switches its render
spec to `mujoco_native`, but fails to supply the mandatory terminal capture. The check in
`src/datafarm/adapters/export/hdf5_frames.py:44` is correct; it must not be relaxed.
The same module locally reproduced **23 passed, 17 setup errors, exit 1, 12.39s**.

## Repair

- Read the sealed terminal event with `terminal_capture.source_event` (no legacy opt-in).
- Create **new explicitly synthetic** 16×16 RGB arrays per camera and pass synchronous
  callbacks into project `terminal_capture.capture_view`, which writes lossless PNG
  artifacts to the fixture's new temporary store. No periodic image is copied; no
  MuJoCo/RTX online rendering is asserted.
- Construct `terminal_capture.receipt` with matched Episode, SceneGraph, RenderSpec,
  camera/calibration references and completed writes; MP4 encoding already ended in the
  reused temporary fixture before this point.
- Export only after the new manifest contains that receipt.
- Add a positive test checking step **9**, time, source state hash, exact synthetic
  pixels, unchanged periodic grid **[0,4,8]**, and the terminal tail interval endpoint.
- Add four negative cases: missing capture, incomplete write, tampered state hash and
  tampered time. Each must still fail without publishing an HDF5 file or partial file.

AST comparison against the original checkout source confirms every existing test
function and `deployment_source` is unchanged. All original image/state/action,
calibration/source-reference and same-valued external-link tamper cases executed.

## Actual bounded runs

| Run | Passed | Setup errors | Skipped | Exit | Duration |
|---|---:|---:|---:|---:|---:|
| Before repair | 23 | 17 | 0 | 1 | 12.39s |
| Corrected | 45 | 0 | 0 | 0 | 17.30s |
| Final file verification | 45 | 0 | 0 | 0 | 15.99s |

`git diff --check -- tests/test_reproduction_runner.py` also passed.
WSL Ubuntu-24.04: Python 3.12.3, pytest 9.2.0, numpy 2.5.5, h5py 3.16.0,
ffmpeg/ffprobe present in `/usr/bin`. Each run was bounded by `timeout 180s`.

## Exact rerun command (PowerShell)

```powershell
wsl -d Ubuntu-24.04 --cd '/mnt/c/Users/31557/.codex/worktrees/phase3-grasp-physical-reliability/datafarm-reproduction-infrastructure' -- env PYTHONPATH=src:tests PYTHONDONTWRITEBYTECODE=1 timeout 180s '/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/environments/native/bin/python' -m pytest tests/test_reproduction_runner.py -q --tb=short -p no:cacheprovider
```

## Evidence paths

All paths below are relative to this new Iteration03 directory:

- Original CI: `logs/iteration02-ci-job-148862976769.log` (unchanged).
- Local original failure: `logs/ci-fixture-original-module-01.log`.
- Corrected run: `logs/ci-fixture-corrected-module-01.log`.
- Final verification: `logs/ci-fixture-corrected-module-final-02.log`.
- Original test-source snapshot: `logs/ci-fixture-original-source-01.py`.
- AST preservation check: `logs/ci-fixture-tamper-preservation-01.json`.
- Exact test-only diff: `logs/ci-fixture-repair-01.patch`.
- Structured hashes, source pin and results: `reports/ci-failure-triage.json`.
- Expanded repository instructions: `manifests/context-ci-sidecar-01/`.

These results repair the observed CI fixture regression; they neither certify the
entire CI workflow nor the main Grasp → Lift → Transfer → Release → Retreat task.
