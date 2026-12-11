# Historical reproduction and Isaac/RTX boundaries

These are distinct qualification scopes. Native state playback, an available CUDA
GPU, an Isaac import and a successful render process exit are not interchangeable
proofs. The [phase summary](README.md) links immutable historical reports; this guide
does not claim a current full Isaac data-production run.

## Exact historical reproduction

run-1206 source is `be550e33d9aac01de7baed026149c12557f5d2d0`. Its committed
`verification/e2e-block-stack-20261202/README.md` reports a historical single-accept-seed
block-stack run. That report is not a fresh raw-data audit, a CaP-generated policy or
multi-seed capability benchmark. Restore its original configuration, ArtifactStore,
Task/Expert/frozen Judge/review receipts, robot package and environment closure before
using that source's CLI. Templates or current Native smoke data are not substitutes.

```bash
git cat-file -e 'be550e33d9aac01de7baed026149c12557f5d2d0^{commit}'
# Choose a NEW archive path outside the checkout; this restores source only.
git archive --format=tar --output="$NEW_ARCHIVE_PATH"   be550e33d9aac01de7baed026149c12557f5d2d0
```

The Phase 2 audit did not recover run-1206 original config/store or a separate long
Episode's original SceneGraph: exact reproduction remained BLOCKED. This is not
proof that every server copy was destroyed. Source archives cannot recover private
raw inputs never committed. Do not regenerate a Judge or rewrite old refs to turn
missing historical provenance into PASS.

## Isaac physics and image qualification

Provision an independent vendor-compatible environment; do not copy Native parameters
and assert equivalent physical behavior. Record actual Python/module paths, Isaac
Sim/Lab release and component versions, Newton/Warp, torch/CUDA, driver/GPU/VRAM and
`pip check`. Distribution component numbering is not the Lab release number.
Use [runtime profiles](02-runtime-profiles.md) and [deployment](../deployment.md).

Historical Isaac05 at `d5e6d085761497c19ec9929731ff4ed771d82c4f` recorded 2 states /
1 action and a state HDF5 with exact field readback. The actual Scene Check failed
(7.596 mm drift / 6.621 mm penetration), and short control terminated JOINT_LIMIT.
Do not relabel a diagnostic Episode as qualified production or mix its source with
Native05. No complete task, Judge, Action Replay or RGB/RTX acceptance was established.

For independent field readback of an existing source-bound capture:

```bash
python tools/reproduction_backend_contract.py readback   --store "$EXISTING_STORE" --episode-ref "$EPISODE_REF_JSON"   --hdf5 "$EPISODE_H5" --evidence-type current-smoke-readback
```

This reader does not run physics, Judge or rendering. A `current-smoke-readback` label
does not make historical data current; its exact source remains in the Episode.

## Rendering prerequisites and limits

The historical 8 GB laptop did not meet that installed Sim6.2 checker's 10 GB VRAM
requirement; historical DLL-loading failures and empty RGB also remain distinct
failures. Host B's software Mesa/llvmpipe EGL result was not NVIDIA or RTX evidence.
These are historical deployment facts, not universal hardware thresholds or current
server inventory. Check the chosen release and target before bounded retries.

Newton/Warp physics can run without full Kit; that does not establish RGB or Instance
Segmentation. Require actual nonempty pixels, source-bound camera/instance mapping,
frame timing and HDF5 alignment on the selected supported image path. Preserve failed
initialization/readback logs outside Git. If rendering is unavailable, state/action
export can be reported separately, but image and full end-to-end acceptance stay open.
[RenderSpec](../ir/render-spec.md) and [backend interfaces](08-backend-compatibility.md)
remain the contracts. Do not conceal contact geometry or change actions for a nicer view.
