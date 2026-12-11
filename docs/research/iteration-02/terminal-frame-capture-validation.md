# Terminal frame capture validation — production source stable

Production capture source is stable. No further changes to expert.episode, terminal_capture or capture runtime by this worker after this marker. Parent can commit and pin dependencies for a new Judge freeze. Shared control/Judge modifications are not certified here.

- Branch: feat/phase3-control-and-capture-fix
- Current HEAD (uncommitted capture changes): 5290b21461c1ec7b9ea84cf9e579770dfde0b7d2
- Mode: offline_terminal_event_recorded_state_replay; NOT online photography or physical action replay.
- Targeted tests: 121 passed, 16 subtests passed, 29.89s (Windows Python3.12.10).
- import-linter: 7 kept / 0 broken; IR does not import render. expert.episode imports render.terminal_capture downward.
- Production CLI smoke: 3 successful cases (0,4,9 actions); 9 explicit render/encode/artifact failure cases. Real PNG/MP4/HDF5, fake renderer/playback, no physical/API run.
- Six classes: normal; early end; execution failure; adjacent tail; delayed/failed camera; incomplete encode/write/HDF5 flush.
- CFR video untouched, independent terminal PNG, optional explicit metric depth, full endpoint tail intervals, source timestamps and camera identity, immutable Episode event; strict source_event never relaxed.
- Native image HDF5 without terminal capture rejected. Legacy non-native exports explicitly unknown_legacy; state/action export independent.
- Windows fullsuite blocked at collection (25 dependency/platform errors). WSL fullsuite in progress, MuJoCo import/external network disabled. This is NOT a fullsuite PASS.
- Real sim NOT RUN (worker-scope prohibited). Independent physical QC not run by this worker; the main goal authorizes the main executor to run physics and API. Software evidence only, simulation-synthetic data, not real-ready.

## Source pin

- src/datafarm/expert/episode.py: bccb56e50e3349b8730723babeb5cb00d6a8ece372bde15ecde798a396d01e15
- src/datafarm/render/terminal_capture.py: 80b3280bffe5706ff01900021cb559e1c15eaef92f91e44c13637d5d7ed88b4c
- src/datafarm/ir/render_spec.py: 98ecccb261c8863de9ee2433f803a4c2757b162ebea258b4841be3820a398213
- src/datafarm/render/plan.py: 102eb4d85e07ad143d622f4883e53181b896954df0783d7d5d49dcc8207aaf6d
- tools/render_native_mujoco.py: 6869eb446598faaa4a9bb51d069b7ac32a00faec581efbc75d64870018f164f1
- src/datafarm/adapters/export/hdf5_frames.py: 0fdc885c0c8264e09e7848f28d5c4dd2558e104e1ba4755b4baaafe7753020c2
- src/datafarm/adapters/export/hdf5_episode.py: 6fe97b171ec6fb024c625b21a57c668eabeb0d751ef7b5d1ea4f59360b657b86

## Commands

```bash
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:tests python -m pytest -p no:cacheprovider -q tests/test_terminal_capture.py tests/test_render_isaac_plan.py tests/test_render_episode_binding.py tests/test_b_episode_recording.py tests/test_b_image_hdf5.py --tb=short
PYTHONPATH=src lint-imports --no-cache
python tools/render_native_mujoco.py --help
# PRODUCTION renderer (not executed here; parent-authorized new run only):
python tools/render_native_mujoco.py --work RUN --episode-ref RUN/episode-ref.json --output RUN/render-terminal-01 --hdf5 RUN/terminal-01.h5
# Optional --spec RUN/native-spec.json --depth --encode-timeout-s 120
PYTHONPATH=src python -m datafarm.entry.episode_export --store RUN/store --episode-ref RUN/episode-ref.json --render-manifest RUN/render-terminal-01/manifest.json --output RUN/terminal-export-02.h5 --manifest RUN/terminal-export-02.h5.json
```

All destinations must be fresh. Old Episodes require explicit --allow-legacy-terminal-replay, recorded as legacy_derived; no old data overwritten.
## Host confirmation / compatibility boundary

Host independent targeted log was actually read: 98 passed, 4 skipped, 17.22s, logs/capture-independent-host-tests-01.log. All seven production source SHA-256 still match the stable marker (HEAD now 5290b21461c1ec7b9ea84cf9e579770dfde0b7d2).

Native load_streams deliberately rejects a missing terminal capture for NEW image exports. Old RenderManifest IR remains structurally readable without this extension; old image HDF5 remains preserved, and state/action-only export remains supported. A NEW native legacy-image re-export with explicit unknown status is not implemented; do not imply it is. Non-native legacy export retains unknown_legacy. Zero-action successful capture renders genuine terminal pixels and writes zero observation interval rows, not NaN/duplicated frames; missing zero-action terminal is still rejected. Capture complete is NOT task PASS.

WSL fullsuite is still running and has failures/errors visible; NOT PASSED. No production source changes after source stability marker.
## Final worker handoff — no further writes

Parent reports capture commit c790ffd and an active PRUNjudge01 source freeze. Current read-only checkout HEAD is 3a0dce0b2230d907790674057f156631f85cfc0b, git status clean. No production source was changed after the stability notice.

Old WSL fullsuite session 42474 was observed live; its log last reached 89%, with F/E markers already present, but no terminal summary or traceback yet. This is an incomplete failing observation, NOT a completed result, and no failure count or root cause is inferred from progress characters. MuJoCo import and non-loopback network were explicitly blocked in THIS WORKER's test harness only. This does not prohibit the main executor's authorized physical/API experiments. The old suite may span concurrent source edits and must not certify the clean frozen commit. Parent is running a new fullsuite at clean 3a0dce0; its results supersede this old worker run. No additional fullsuite was started after the stop instruction.

Windows old fullsuite actually ended at collection: 2 skipped, 25 errors, exit 2, including missing pydantic and POSIX fcntl/os capabilities. This is separate from the successful capture-targeted software regression and is not evidence of 25 capture defects.

Real sim NOT RUN (worker-scope prohibited). Physical/API work is authorized for the main executor by the goal. No task success or real simulator capture claim is made by this worker.

This worker returns the write scope now. No further source, test, or report edits are planned; no commit, physics, API, or new suite execution by this worker.
## Main executor final production addendum
Main goal-authorized runs (not the worker's earlier no-physics scope) rendered six new A/B native Episodes with periodic CFR30fps plus a separate terminal-event callback. `dev-export-inventory-02.json` lists all six real state/action HDF5 and six image/state/action HDF5. Each failed/error Episode retains actual terminal state and exception reason. Capture is recorded-state OFFLINE MuJoCo replay, not online execution-time camera acquisition; no Isaac/RTX or contact replay claim. Source code separately restores terminal state and invokes renderer rather than copying periodic pixels; image equality alone proves binding, not fresh invocation.

Independent final data audit is `hdf5-independent-qc.md/json`, with decoded periodic/terminal pixels, recomputed camera transforms, last-two-action intervals and terminal state hash. No Depth was enabled by the six source specs, so absence is not a depth PASS. These negative-task recordings are integrity-qualified simulation-synthetic data, not successful-task training/admitted datasets.

Final native/replay/control/budget scoped regression205pass+7subtests in `logs/integration-fixture-native-tests-02.log` covers the resealed synthetic fixed-root fixture; strict source tamper negatives remain. Initial fullsuite23failed2083passed8skipped51errors is retained. WSL Git pointer and fake-interpreter path-space fixture causes are separately rechecked; no all-suite PASS is asserted here.
