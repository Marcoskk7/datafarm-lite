# Phase 3 — stage summary and maintained entry points

**Stage incomplete: no final freeze/tag, no Phase 4 launch.** All datasets are
**simulation-synthetic**, not real-ready or evidence of VLA/generalization performance.
This index replaces task books, daily updates and repeated acceptance logs; original
results remain recoverable from the fixed Git snapshot below.

## Maintained guides

- [Native minimal reproduction and Phase 2 guides](../reproduction/06-reproduction-entrypoints.md)
- [Environment isolation/readiness](iteration-04/01-environment-isolation.md)
- [Camera/HDF5 contract](iteration-04/02-camera-contract.md)
- [Image capture and preprocessing](iteration-04/03-image-preprocessing.md)
- [Observation Quality Gate](iteration-04/04-observation-quality-gate.md)
- [Isaac online qualification](iteration-04/05-isaac-lab-e2e.md)
- [Action-driven replay](../reference/action-replay.md), [PRoot runtime](../reference/proot-runtime.md)

## Portable minimal Native/PRoot reproduction

Use a complete Linux/WSL checkout, a qualified Native environment and restored
resource closure; assets are not bundled. PRoot is explicitly selected, not a
fallback after failure. Provision an acknowledged runtime JSON on the host.

```bash
export PYTHON=/absolute/path/to/qualified/native/bin/python
export RESTORED=/absolute/path/to/restored-native-resource-closure
export EXPERT_RUNTIME=/absolute/path/to/proot-runtime.json
export OUT=/absolute/path/to/new-run-directory
"${PYTHON:?}" tools/reproduction.py preflight --profile native-mujoco --level 3 \
  --restored "${RESTORED:?}" --expert-runtime "${EXPERT_RUNTIME:?}" \
  --output "${OUT:?}.preflight.json"
# Inspect PASS before proceeding; retain failures and choose a fresh run ID.
"$PYTHON" tools/reproduction.py native --restored "$RESTORED" \
  --expert-runtime "$EXPERT_RUNTIME" --output "$OUT"
"$PYTHON" tools/reproduction.py verify --run "$OUT" --output "$OUT.verify.json"
```

This is the historical short fixed-scene infrastructure probe, not complete 47mm
block grasp, new asset discovery, CaP generation, Holdout or Isaac acceptance.
PRoot reports weak isolation and security_boundary=false; bwrap compatibility is
retained for legacy runs, not certified equivalent to PRoot.

## Export entry points

- Archival: `PYTHONPATH=src python -m datafarm.entry.episode_export` with
  `--store`, `--episode-ref`, `--output`, optional `--render-manifest`, repeated
  `--variant`, `--verdict` and `--manifest`. The CLI has no `--camera-id` flag;
  explicit `camera_ids` selection is the `write_episode_hdf5` Python API.
- Online Native: `datafarm.adapters.export.hdf5_native_online.write_native_online_hdf5`;
  source validation is separate from the archival offline `/2` terminal subgroup.
- Qualified samples: `tools/observation_quality.py` then
  `PYTHONPATH=src python tools/export_quality_sample.py`, with sealed Episode,
  spec/capture refs and separate review. Archival export alone is not training admission.
- Offline views: `tools/render_episode.py spec` then `render`, from recorded state
  and explicit RenderSpec; not action-driven replay or online capture.

## Evidence-backed scope

| Area | Recorded result and limits |
|---|---|
| I03 contact chain | Manual 1/1 and repository CaP development 3/3 initial success in one fixed Native scene. Three CaP trajectories had identical canonical states: not independent generalization or Holdout. Soft mimic qualifications retained; speed compliance deferred, not certified. |
| Latest Native smoke | Source d064f27; server native04 exit0, six stages PASS; separate verify04 exit0, 20 checks PASS. 26 states/25 actions, offline state playback, three streams with seven periodic frames plus independent terminal/tail verification. Legacy decoded MP4 pixels, not original online RGB. |
| Software | Source d064f27 targeted regression 454 passed/3 skipped; both push and PR CI completed SUCCESS. Skips are not passes; these runs do not certify later patches. |
| G1 environment / G4 Isaac | BLOCKED. Private Vulkan/EGL probes pass, not Isaac RGB. Current inspected old Isaac interpreter was unusable; fresh current pip check not executed. Raw dependency-policy conflict not waived. |
| G2 cameras / G3 quality | Software verified; genuine Isaac C1/C2/C6 and Q1–Q8 full capture/readback NOT EXECUTED. |
| G5 closure | Maintained contracts and scoped regression exist; final runtime acceptance remains incomplete. |

Action-driven physics replay reapplies recorded applied actuator inputs; offline
state playback sets recorded states to render without physics replay; online RGB
captures the advancing simulator. Their results cannot substitute for each other.
Archival export is not training admission. Quality Gate is opt-in and source-bound;
missing reliable segmentation abstains. Projection checks only detect out-of-frame
geometry, not occlusion. Automatic VLA crop selection remains unimplemented.
H3/PI0.5 layout and preprocessing remain consumer-specific; no Depth training here.

## Original evidence and recovery

Historical reports, failures, logs and diagnostic scripts were removed from the
current tree, not Git history. Public immutable source:
[d064f27 snapshot](https://github.com/Marcoskk7/datafarm-lite/tree/d064f27d13f6c5746ccbac8c0225d502278a476f).
[Research reports](https://github.com/Marcoskk7/datafarm-lite/tree/d064f27d13f6c5746ccbac8c0225d502278a476f/docs/research)
and [I04 raw evidence](https://github.com/Marcoskk7/datafarm-lite/tree/d064f27d13f6c5746ccbac8c0225d502278a476f/evidence/phase3-iteration-04)
retain their original scope; no result was retroactively upgraded.

```bash
export ARCHIVE_PATH=/absolute/path/outside-checkout/new-phase3-history.tar
git -c core.autocrlf=false archive --format=tar --output="${ARCHIVE_PATH:?}" \
  d064f27d13f6c5746ccbac8c0225d502278a476f \
  docs/research docs/phase3 evidence/phase3-iteration-04
```

The fixed commit recovers only files actually committed; it cannot recover private
raw assets/Episode/HDF5/Judge payloads never committed. `core.autocrlf=false` keeps
archived text byte-identical to Git blobs, including on Windows.

Additional private native04 receipts (not part of that Git snapshot) are preserved
at `/opt/data/private/datafarm-i04-resume-20261211/evidence/native-proot-reproduction-04`
and `native-proot-verify-04.json`; local copies of verify/preflight are under
`E:/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-04-camera-quality/merge-proot-20261211/`.
These private locations require the original host/archive, not public download access.
HDF5 SHA256 `0d0c28bc689baf5d36d96a8f2c097c0871fcbcae78d176362aab8f554e6c97c8`;
Episode SHA256 `c83b6c1f6eaeb615fdd16257cdf8be8ee6bb41a8c4c7239d1eb2c3e7d7f7ebb0`.
