# Iteration 04 — goal and scope

Status: IN PROGRESS. Source checkout is the deliverable; all data is simulation-synthetic,
not real-ready. No training, Holdout, speed/throughput optimization or new controller work.

- Repository: Marcoskk7/datafarm-lite.
- Approved Iteration 03 base: `2408e609d743da3731986206266a1d1ca2d9b129`.
- Branch: `feat/phase3-i04-camera-quality-gate`; main remains unchanged.
- Exact user objective is retained in the run workspace `manifests/goal-objective-original.md`.
- Goal SHA-256: `2b02d22272efef3065675a0b10a35a626eb9edcae7acf45baf948edc01621383`.
- Run workspace: `E:\Zdragon\CodeLLM-Driven animation\datafarm-runtime-20261209\phase3-native-research\iteration-04-camera-quality`.
- Server: `root@10.1.3.100:25513`; credentials only via interactive authentication.

## Required gates (none may be silently reduced)

| Gate | Required evidence | Current qualification |
|---|---|---|
| G1 isolation | audit, independent Python/torch, dependency lock, real Isaac startup/GPU | audit done; install in progress |
| G2 camera | arbitrary IDs/counts/resolutions, physical/virtual, raw pixels, old/PI0.5 compatibility | implementation and CPU regression ongoing |
| G3 quality | real IDs, event windows, measured normalized motion, contiguous segments, modality separation | CPU Q1–Q8 implemented; real capture integration ongoing |
| G4 Isaac E2E | complete actual actions/Episode/RGB/Manifest/gate/HDF5/readback | NOT EXECUTED |
| G5 regression/docs | Native and historical readback, tests, reports | ongoing |

Historical logs and original Episodes are never overwritten. Previous task output is only
explicit reference evidence, not a new universal policy or a new qualification result.
CPU fixtures, Native EGL and Isaac actual GPU execution have separate denominators.

## Export boundary

`episode_export` produces an immutable archival view, not training admission. The new
`export_quality_sample` requires a saved Observation Quality Receipt and re-evaluates
its hashes and decisions from sealed source bytes. It does not trust a producer's
pass flag. Full samples and one exact contiguous segment are supported. Actions keep
source `[start_step,end_step)` and observations keep both endpoints. Context stays
contiguous; an action mask identifies the evaluated core. No concatenation, interpolation,
image copying, default crop/resize, or segmentation model input is permitted.

Separate deterministic review execution must precede training export. Receipt presence
or a string naming a reviewer is not evidence of host isolation. The production runner
must preserve the actual review command, process, source refs and outputs.

## Current endpoint and qualification — recovery2026-12-11

Later endpoint `root@10.1.3.100:25262` replaces25513 for new execution; authentication
remains interactive-only. Tested clean source: `47c0843`. Persistent project root:
`/opt/data/private/datafarm-i04-resume-20261211`. The progress rows above are
historical, not current readiness PASS. Full I04 remains INCOMPLETE: G1/G4 BLOCKED,
full Isaac G2/G3 NOT EXECUTED; scoped software passes and docs are available.
See07's latest matrix. No final freeze, tag, Phase4 branch or merge.
