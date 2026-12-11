# Observation Quality Gate — Workstream B contract

Status: evaluator and CLI implemented; 40 CPU synthetic tests passed. No GPU/API/server run by this workstream.

## Simulator integration contract (v1, additive sidecars)

Inputs are existing ArtifactStore content-addressed references `{kind, sha256, media_type}`:

1. `episode_ref`: sealed `episode-ir`, measured-scene-episode/1 (N actions, N+1 states).
2. `quality_spec_ref`: JSON kind `task-quality-spec`, schema `datafarm.task-quality-spec/1`.
3. `capture_ref`: JSON kind `observation-capture`, schema `datafarm.observation-capture/1`.

Entrypoint: `python tools/observation_quality.py --store STORE --episode-ref REF.json
--quality-spec-ref SPEC_REF.json --capture-ref CAPTURE_REF.json --output FRESH.json`.

Quality spec:

```json
{
  "schema": "datafarm.task-quality-spec/1",
  "task_id": "task.a", "task_ref": "<ArtifactRef>",
  "critical_roles": [{"role":"interaction", "entity_id":"object.a", "views":["view.top"]}],
  "cameras": [{"camera_id":"camera.overhead", "view_id":"view.top", "variant_id":"raw", "sample_stride_steps":1}],
  "visibility": {
    "min_pixels":"<threshold>", "min_visible_samples":"<threshold>",
    "max_invisible_steps":"<threshold>"
  },
  "event_windows": [{
    "id":"grasp-context", "event_kind":"grasp", "required":true,
    "before_steps":1, "after_steps":1, "roles":["interaction"], "views":["view.top"],
    "min_visible_samples":"<threshold>", "allow_occlusion_steps":"<threshold>"
  }],
  "motion": {
    "joints":[{"name":"joint", "entity_id":"robot", "unit":"rad", "range":[-1,1],
      "min_delta_normalized":0.01, "min_velocity_normalized":0.01, "source":"<source>"}],
    "position_delta_m":"<threshold>", "rotation_delta_rad":"<threshold>",
    "progress_events":["grasp"], "require_task_progress":true,
    "max_static_steps":"<threshold>", "min_useful_actions":"<threshold>"
  },
  "segment_policy": {"allow_partial":true, "min_actions":"<threshold>",
    "context_before_steps":"<threshold>", "context_after_steps":"<threshold>"}
}
```

Every `<threshold>` is `{value: number, source: <source>}`. Every `<source>` is
`{ref: <ArtifactRef>, basis: "measured/task requirement rationale", scope: "task.a"}`.
The gate loads and hash-checks these source artifacts. Values are task-specific; fixture values
are not hardware facts. Joint source covers unit, range and both normalized noise floors.
The optional `motion.gripper` has `range_m`, `min_delta_normalized`, `source`.
The optional `visibility.min_visible_ratio` is a sourced threshold, only usable with reliable
source-bound unobstructed area evidence; no geometric projected-area substitution.

Capture:

```json
{
  "schema":"datafarm.observation-capture/1", "task_id":"task.a",
  "episode_ref":"<ArtifactRef>", "scene_ref":"<ArtifactRef>",
  "cameras":[{
    "camera_id":"camera.overhead", "view_id":"view.top", "variant_id":"raw",
    "intrinsics_ref":"<ArtifactRef>", "extrinsics_ref":"<ArtifactRef>",
    "frames":[{
      "frame_index":0, "control_step":0, "time_s":0.0,
      "state_sha256":"<sha256_json of corresponding source state>", "rgb_ref":"<PNG/JPEG ArtifactRef>",
      "segmentation":{"ref":"<ArtifactRef>", "mapping_ref":"<ArtifactRef>"}
    }]
  }]
}
```

Frames must follow declared stride from step 0, plus the exact terminal step N (even when N
is not a stride multiple). Intrinsics include width/height; extrinsics contain `frames` with
`frame_index/control_step/time_s/T_world_camera` per capture frame. Preserve actual native
intrinsics/extrinsics; no inferred camera IDs. Native labels are a 2D nonnegative integer grid:
JSON schema `datafarm.instance-labels/1` with `width/height/labels`, or integer NPY, or integer PNG.
An empty/missing segmentation field means RGB abstention, never projective acceptance.

Mapping JSON schema `datafarm.segmentation-mapping/1` repeats `episode_ref/scene_ref`,
`camera_id/view_id/variant_id/frame_index/control_step/time_s/state_sha256`, and contains
`method` (`native_object_id` or `instance_segmentation`), `reliable` (bool),
`labels:[{object_id:integer,entity_id:string|null}]`, `background_ids:[integer]`.
Map every task-critical entity explicitly, including its ID when its actual pixel count is zero.
Multiple geom IDs may map to the same entity. `entity_id:null` is explicitly background/world geometry; a null ID may also appear in `background_ids`. A non-null entity ID cannot also be background. Floor/hardware/world IDs must be declared background or bound to an existing scene owner. No duplicate IDs, ambiguous entity assignment, unknown observed label IDs or entity-name guessing.

Receipt schema `datafarm.observation-quality-receipt/1`: original Episode ref/hash and task,
spec/capture/source-code hashes; statuses `pass/fail/abstain/not_applicable`; modality-independent
`state_action_eligibility`, `rgb_eligibility`, per-camera and segment eligibility; reasons,
source-bound intervals, motion and event-window statistics. `abstain` is not auto-pass.
Action segments are half-open `[start_step,end_step)`; observations include BOTH endpoints.
Context is a contiguous source span. OriginalEpisode remains immutable, no noncontiguous stitching.
Segmentation remains INTERNAL quality evidence, never VLA input; no depth modality.

## Public evaluator and invocation

```python
from datafarm.kernel.store import ArtifactStore
from datafarm.task.observation_quality import evaluate_observation_quality
receipt = evaluate_observation_quality(store, episode_ref, quality_spec_ref, capture_ref)
```

`store` is ArtifactStore; reference arguments accept ArtifactRef objects or strict standard ref
objects. The public evaluator independently loads content-addressed inputs and returns a NEW
receipt dictionary. The CLI writes exclusively to a fresh path. Exit 0 means pass, 2 means
fail/abstain/not_applicable, 1 means usage or output failure. Existing receipts cannot be
replaced. Re-evaluation changes receipt time/hash, never the source Episode hash or bytes.
`receipt_sha256` is SHA256 of canonical JSON of the receipt **excluding receipt_sha256**.

State/action validation and quality are independent of RGB availability. A capture binding,
frame-clock or RGB integrity failure does not destroy a measured useful state/action result.
An invalid spec or malformed/unclosed source Episode fails closed. A bad camera cannot silently
contribute to pooled evidence, but a good declared alternative camera can remain eligible.

## Evaluation semantics

- Load all threshold source refs and task/scene refs; reject absent hashes, wrong task scope,
  undeclared roles, cameras, joints, units, ranges, or missing measured actuator readback.
- Decode every RGB image and internal label map. Count the UNION of native IDs assigned to
  each critical entity. A valid mapping must include its IDs even at zero pixels. Unknown
  observed IDs, missing segmentation, color-coded rather than integer labels, and unreliable
  native mapping abstain. Hash or source binding corruption fails.
- Per-camera receipts keep camera/view/variant identity, frame/step/time/state/RGB/segmentation
  refs, per-role pixel counts, optional ratios, first/last visible samples, ALL invisible
  intervals, untolerated intervals, tolerated steps, unknown steps and event-window coverage.
  Invisible spans use control-step distance even for sparse samples: sampled evidence does
  not prove hidden intermediate states were visible.
- Normalized motion is computed individually per declared joint: `abs(q_next-q)/range_width`
  and `max(abs(dq),abs(dq_next))/range_width`. Both sourced noise floors must be met for joint
  activity. This is NOT a speed optimization or universal vector-norm gate. Requested target,
  applied target, requested/applied error, applied/state error and full range occupancy flags
  remain in statistics; requested changes never substitute for actual motion.
- Critical entity position displacement is measured in m, quaternion sign-invariant angular
  displacement in rad. Optional gripper width is measured using its explicit range, matching
  `verified` or `explicit_profile` readback metadata. These metadata strings alone are not
  physical calibration proof. Complete contact-change evidence is recorded but a contact or
  unrelated joint alone does not automatically establish task progress.
- Progress is a declared entity change or declared actual source event, not a terminal Judge
  success label. `require_task_progress` is explicit. Long static intervals, empty action
  captures, missing applied inputs and motion without requested task progress are excluded.
- Event windows are anchored to actual sealed events and constrained to their declared views.
  A short occlusion is allowed only when the configured window has sufficient visible samples
  AND actual pre/post visible context. Absent required events fail whole RGB admission;
  absent optional events are not_applicable. Full coverage of the key operation cannot be
  replaced by unrelated visibility in another part of the Episode.
- Whole-Episode and segment results are different. A rejected whole sample may retain useful
  contiguous spans. Segment boundaries partition source transitions; they are never remapped,
  joined across a rejected interval, clipped to fabricate context, or stitched. Initial/end
  RGB observations and configured context must exist in a usable selected view. Missing RGB
  endpoints reject the RGB segment, not its valid measured state/action span.
- An absent later required event does not eliminate an earlier useful failed-attempt segment.
  Existing events touching a segment still require full declared context. No event or missing
  context is invented. Whole-Episode quality is not upgraded by a retained segment.
- Segmentation stays internal to this gate; no depth or extra VLA training input is generated.

## Receipt shape for integration

Each eligibility is `{status, eligible, reason_codes, ...statistics}`. Only `pass` has
`eligible:true`; never treat abstain as permissive. Top-level status is the AND of the two
applicable modalities. `per_camera_eligibility` is a LIST preserving camera/view/variant IDs,
not a hardcoded head/wrist map. `segment_eligibility` is a LIST of `{start_step,end_step,
context_start_step,context_end_step,action_interval:"half_open",observation_interval:"inclusive",
state_action_eligibility,rgb_eligibility,per_camera_eligibility,status,eligible,reason_codes}`.
`invalid_intervals` reports excluded combined spans; consumers use the per-modality fields
instead of treating every combined rejection as a state/action rejection.

Also retained: `episode_ref/episode_sha256`, `quality_spec_ref/spec_sha256`, `capture_ref/capture_sha256`,
`task_id/episode_id`, `critical_roles`, complete sourced `thresholds`, `threshold_sources`,
`source_code_hashes`, `termination`, `motion_statistics`, `camera_statistics`, creation time and
receipt hash. An evaluator receipt is a deterministic review result, NOT an assertion that
its producer was isolated. The host must run/attest a separate review execution. The CLI
subprocess test proves separate software execution only, not hostile-process isolation.

## Executed CPU tests and limits

Executed with WSL native Python:
`/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/environments/native/bin/python`,
`PYTHONPATH=src:tests`, `-m pytest -q tests/test_observation_quality.py`.

| Case | Fixture result |
|---|---|
| Q1 visible positive, failed terminal | state/action and RGB pass; source unchanged |
| Q2 all views occluded | state/action pass; RGB fail with pixel evidence |
| Q3 only one view visible | pooled RGB pass; each camera judged separately |
| Q4 short grasp occlusion | pass with sufficient pre/post context |
| Q5 empty or static | state/action and RGB fail |
| Q6 partial useful spans | rejected middle preserved; separate contiguous eligible spans |
| Q7 missing segmentation | RGB abstain, no projective pass |
| Q8 time mismatch | RGB fail; useful state/action preserved |

Additional controls: mapping/state/hash tamper, unknown/background IDs, absent cameras, duplicate
streams, task scope/source errors, event-specific view restrictions, optional reliable ratio
area, mixed rad/m range-normalized joints, requested-but-static motion, sparse endpoints,
state-only RGB not_applicable, gripper actual readback, integer JSON/PNG/NPY label decoding,
RGB missing, noncontiguous stitching refusal, fresh subprocess receipt and immutable store.

40 tests passed before final documentation/receipt reason-code tightening. Final rerun log
and JUnit are in E runtime `iteration-04-camera-quality/logs/observation-quality-final.*`.
Earlier exact test executions preserved in `observation-quality-q1-q8-01.log` through `-04.log`
(9, 24, 31 and 40 tests respectively).

**NOT EXECUTED here:** Isaac Lab full-cycle GPU Q1–Q8, server qualification, real physics
quality acceptance, VLA training, hardware calibration or Sim2Real experiments. Integration
and backend capture evidence remain the main workstream's responsibility. CPU fixture pass
never claims dynamic GPU success or real-ready data. No existing IR/export/render/config
files were edited by this workstream; the deliverable is the five requested source files.

Final post-review rerun: **41 passed in 6.44s**, including missing capture artifact preserving
measured state/action eligibility. Exact final evidence: `observation-quality-final-02.log`
and `observation-quality-final-02.xml`. Earlier logs remain unchanged.

## Exact exported-camera selection (P1/P2 repair API)

```python
from datafarm.task.observation_quality import evaluate_camera_selection
selected = evaluate_camera_selection(
    verified_receipt, original_episode_payload, ["camera.overhead", "camera.side"],
    start_step=context_start, end_step=context_end,
    require_endpoints=True, segment=is_segment,
)
# Check state/action and core-segment eligibility SEPARATELY.
# Only selected["rgb_eligibility"]["status"] == "pass" admits this RGB combination.
```

This helper has no ArtifactStore. Its precondition is that the caller has already
independently verified/re-evaluated the saved receipt against its sealed inputs
(as `quality_hdf5.verified_receipt` does). It validates receipt self-digest,
original task identity, unique stream selection and source-state hashes; it is not
a replacement for ArtifactStore hash authentication or separate reviewer execution.

Returns `{camera_ids,start_step,end_step,require_endpoints,segment,
rgb_eligibility,per_camera_eligibility}`. Bounds are INCLUSIVE observations of the
actual contiguous source context (core actions remain half-open in export).
It neither rewrites the receipt/spec nor changes the source Episode. It operates
on verified `camera_statistics`, using original sourced thresholds, all critical
roles and their permitted views. Selecting a camera ID that identifies multiple
variants is ambiguous and fails rather than choosing a variant by name.

Missing a role's only permitted selected view fails with
`CRITICAL_ROLE_VIEW_MISSING`. Omitting a relevant required event view fails with
`EVENT_VIEW_MISSING`. A selected camera's own pass cannot waive another role or
window. Full Episode keeps all spec event requirements. `segment=True` only
selects event-window definitions whose actual source events touch the context;
existing touching events still require the complete configured window. Absent
later events do not delete an earlier useful attempt; critical roles are NEVER
filtered away. No endpoint clamping, new observations or stitching is performed.

Complementary reliable selected views may jointly pass even if each individual
full-span camera eligibility fails. Preserve the reliable constituent streams
and their original frames together; do not drop the view that supplied evidence.
Conversely, the pooled receipt for all cameras cannot authorize an arbitrary
smaller exported subset. Segmentation absent/unreliable remains abstain; source
clock mismatch remains failure. State/action quality is still independently
checked by the caller and is not inferred from RGB combination quality.

The main export bridge chooses individual-pass cameras first, reevaluates that
EXACT set, and if it does not pass may try all reliable cameras together. Explicit
user subsets are strictly reevaluated. That bridge is owned by the main agent;
this workstream only adds the helper, its tests and this contract.

Selection regression cases include full+segment complementary views, omitted
required event view, omitted unique role, absent segmentation, bad alignment,
only touching segment event windows, absent later events, strict endpoints,
wrong source state, empty/unknown/duplicate selections, short grasp occlusion,
ambiguous stream identity and invalid control-step bounds. Earlier review report
`reports/quality-export-independent-review-01.md` remains a source-pinned record
of pre-repair P1/P2 defects; do not rewrite it as acceptance of this revision.

Executed repair verification: **72 passed in 10.64s** across
`tests/test_observation_quality.py` and the main agent's current `tests/test_quality_hdf5.py`,
using the authorized WSL native Python with `PYTHONPATH=src:tests` and
`-p no:cacheprovider`. Exact log/JUnit:
`iteration-04-camera-quality/logs/observation-camera-selection-02.log` and
`observation-camera-selection-02.xml`. This is CPU synthetic integration evidence,
NOT Isaac Lab GPU qualification. Only evaluator, its tests and this document
were modified for the selected-set repair; no exporter file was edited here.


## Software-only sync contract repair (2026-12-11)

The online quality capture contract shares the existing RenderSpec synchronization
policy; no parallel Camera IR is introduced. `cameras[].sync_group` in the sealed
quality spec is an optional, nonempty stable identifier with the existing IR ID
syntax. Omission means independent. Null/empty/illegal IDs are invalid, not omission.
The qualification input precheck binds camera identity, stride AND synchronization
membership to the actual RenderSpec before startup. Capture may omit an echo for
legacy compatibility; a present echo must exactly match the authoritative spec.

Group members must use the same declared stride and complete control-step clock,
including the exact final observation. Group time comparisons use the existing
1e-9-second source-clock tolerance, not resampling. Ungrouped or different-group
streams may have independent strides, frame counts and resolutions. A malformed
or misaligned group cannot contribute reliable RGB evidence via pooling, segment
admission or a smaller camera selection. A separate valid camera can still supply
visual evidence when the task's roles/event windows allow it. State/action remains
independently evaluated; synchronization failure is not physical task failure.

Training HDF5 preserves `frames/<camera_id>/<variant_id>` attribute `sync_group`
and `meta.camera_sync_groups`, a JSON mapping of EXACT selected camera IDs to their
source group (empty string for independent). The independent qualification readback
checks both against sealed external sources and original clocks. Missing or changed
metadata on grouped sources is rejected. Legacy ungrouped files may omit these
attributes, but if present they must still match; no invented sync claim is accepted.
No raw pixels, state/action indices, thresholds or historical receipts are rewritten.
Re-evaluate source-bound receipts after evaluator changes as already required.

Regression evidence is recorded separately in the daily status and regression
report. These are CPU software fixtures only. Isaac/GPU and server-dependent
qualification remain NOT EXECUTED — user-deferred.
