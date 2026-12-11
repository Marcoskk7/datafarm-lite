# Request-bound Judge Episode contract

Request-task/1 is normalized without guessing IDs from display names. A new
judge-build-input/1 creates task-contract/1 and judge-freeze/1. Author and reviewer
remain independent recorded executions; candidate runtime rules are review data,
reviewer emits review only and pass requires empty issues. Runtime changes require
a new build directory/version, never rewriting an old freeze.

Measured scene Episodes project to judge-episode/1 with complete states and
explicit measurement paths encoded as arrays of key segments. A dotted node ID
remains one key. No final-state-only truncation; unavailable required evidence is
error, not false. Worker size and execution resource limits are unchanged.

Trusted `contract_binding` stores portable task/scene/request/source refs plus an
external freeze anchor. Frozen deployment locators stay in the opaque local
freeze blob, not portable document fields. Evaluation verifies the live bundle
and exact Episode/expert/contract refs and creates a separate immutable receipt.
The recorder does not certify success. Partial, aborted or infrastructure-failed
execution is not a normal judged task failure. No legacy/current Judge version selection is provided. Existing boolean
verdict producers remain a separate harness path. Earlier /1 input layouts are
not silently converted to the current source-bound contract. PRoot does not establish Judge secrecy.

Keeping the /1 label does not preserve old frozen hashes: changed runtime/source
requires fresh generation, independent review and a new build/freeze identity.

The portable authority stores both the original frozen TaskContract and Judge
source by content digest. Conditions, thresholds, bases and requirement bindings
must match those frozen bytes; changing portable JSON does not authorize new
criteria. The live bundle check also revalidates its normalized request/scene
inputs and all protected runtime dependencies.

Interrupted captures can retain an unmatched applied input and a missing tail
state. The host validates their source, clocks and existing readings, then emits
aborted or error with success=null without executing task predicates. Only a
completed, complete trajectory can receive success/failure. Unknown contacts
remain unknown; declaring an observation path does not prove sensor qualification.

Local build fixtures remain ready_for_cap=false. The explicit Python API
allow_fixture switch is for software checks only, is not exposed by the CLI, and
marks receipts software_fixture. It never certifies real model independence,
physical task success or production data acceptance.

## Recording and broker handoff

Evaluation requires exact task, scene, normalized/original request, runtime,
expert and contract refs in Episode evidence. The source SceneGraph is validated
with A's validator; exactly one normalized request predecessor is required.
The runtime payload must equal the source scene runtime and its physics step
must equal the recording clock. Missing expert bytes or changed source evidence
is an error, never an ordinary task failure.

The available-observation list excludes unavailable channels and contact rows
whose coverage is unknown. A contact snapshot is not a complete contact history;
its presence does not authorize force, normal or exhaustive-contact predicates.
Threshold value, unit, basis and requirement bindings remain frozen together.

`evaluate-recorded` accepts an Episode ref or the scene-job result wrapper and
writes the top-level judge-result/1 with separate immutable receipt and Episode
refs. Use a fresh output path. The broker keeps legacy bool producers separately;
current error/abort values retain success=null and do not pass through bool(None).
See [scene expert harness](scene-harness.md) for source-pinned simulator commands
and [FYP gateway](fyp-gateway.md) for optional role transport composition.

## Shared measured state (current /1)

The recorder, CaP feedback and source-bound Judge use
`datafarm.ir.episode_state.validate_state`. State entries have exactly
`control_step`, `time_s`, `units`, `frame_id`, `entities`, `robot`, `contacts`.
Robot observations use `tcp`, not `tcp_pose` (the capability name
`capabilities.tcp_pose` is unchanged). Judge `judge-episode/1` preserves
`state_trace` without renaming its states. CaP `privileged-state/1` carries
validated initial/final states; its version is on the envelope, not each state.

Judge retains task/scene/request authority, full actuator readback actions,
structured evidence paths such as `["state_trace","entities","object.plate","position_m"]`,
contact availability/coverage, and initial-only or interrupted capture handling.
Execution faults are not task predicate failures. Threshold value, unit, basis
and requirement IDs remain immutable. The independent reviewer consumes this
same exact layout, emits review only, and requires `issues=[]` for a pass.

Keeping /1 does not preserve compatibility with earlier /1 layouts or frozen
hashes. Use a new build/review/freeze identity; never rewrite a previous freeze.
Shared-state adaptation is based on Marcos PR13 commit `74bf9ec`; Judge /2 and
its weaker source/path projection are not imported.

A's existing rendering tools and source files are unchanged here. Their older
`setup.joint_names`, state shape and playback calls still need an A-owned
consumer update. State-driven rendering and action-driven physics replay are
separate checks; this branch does not claim GPU/render validation.


## Explicit execution-classification sidecar (/1)

The host may opt into `contract_binding.evaluate_episode(..., classification=True)`.
The default path is unchanged: `receipt.result` is the original `judge-result/1`
with success/failure/error/aborted and bool/null semantics. No raw Episode,
predicate, JudgeResult, old freeze or historical denominator is rewritten.
The new receipt adds `classification_ref`, a content-addressed
`judge-execution-classification` artifact with schema
`datafarm.judge-execution-classification/1`. It is not a new JudgeResult version.

The sidecar has separate `task_classification`, `capture_classification`, reason
codes, overall `classification`, scope and evidence locations. Each references
its exact Episode, raw-result artifact, portable contract, scene/task/expert,
runtime, freeze anchor, classifier source and control-profile digest.

| Class | Required authority / evidence |
| --- | --- |
| PASS | Complete completed Episode and the verified frozen Judge's valid success/true result. |
| FAIL | Valid frozen Judge failure/false, including grasp/transport failure; or a verified host-captured command_limit_violation, recomputed against the unchanged runtime control profile. |
| ERROR | Verified host internal execution failure, measured controller-speed guard, native predictor rejection, or Judge worker failure. Not an assertion of an illegal policy command. |
| INVALID | Missing, malformed, inconsistent or insufficient required evidence; interrupted or unattributed execution with no independently established violation/error. |

An authenticated command violation can establish constraint FAIL even when the
interrupted trace lacks the later task state. This does not invent missing task
predicates or convert raw error/null to failure/false. Source/clock corruption
still yields INVALID. An abort remains aborted/null in the raw result and is
INVALID for task acceptance unless separate valid violation evidence exists.

`SPEED_LIMIT` alone is never FAIL in this new path. The old reason whitelist is
retained only for backward-compatible consumers. Actual velocity/displacement
may exceed a lower per-call envelope without exceeding the frozen host limit;
a host-captured measured-speed event is classified as controller ERROR, not
command-limit FAIL. Native predictor rejection likewise needs its recorded
controller_dynamic_response event at the exact recorded action tail, with a
nonempty list of rejected predictor trials and a matching raw execution reason.
A stale earlier event or a code alone yields INVALID. Command violations require a finite raw
request value greater than the matching frozen host limit, correct units and
control step, and host_request_validation origin. This version does not infer
exhaustive physical hard-constraint safety from sampled contacts or a reason code.

Capture authority is checked at the composition root: recorder/control/native
runtime/job implementation hashes in Episode setup must match the actual files
and new freeze manifest. A hash or an origin string by itself does not authenticate
an event. The store, freeze trust root and evaluation invocation must remain in
the trusted host; neither classify_episode nor capture_verified is an author tool.
Fixture freezes remain software_fixture, never production independence proof.
Binding/freeze failures reject evaluation rather than manufacturing an authority.

### Image scope and consumer

Default sidecar scope is state_action; images are NOT_EVALUATED. Request
`require_images=True` explicitly for image_state_action and supply a host-owned
`image_review_ref`. The independent image reviewer must persist an artifact of
kind judge-image-alignment-review with schema
`datafarm.judge-image-alignment-review/1`, exact episode_ref, verdict
PASS/FAIL/ERROR/INVALID, reason_code, and Boolean checks full_coverage/aligned/
source_bound. Its bytes/digest and Episode binding are checked. PASS requires all
three checks true; FAIL requires at least one false. A review is evidence only
when produced by a separate trusted reviewer; this module does not render, inspect
pixels, or prove reviewer isolation from a string or JSON schema.

Missing images/review give capture INVALID, not physical FAIL. Task PASS cannot
be overall PASS without requested image acceptance. A known task FAIL remains
FAIL even if image delivery is INVALID; both component results and reasons remain
visible. An image-only FAIL must not be counted as a physical task failure.

IR consumers explicitly call `classify_bound_classification(sidecar,
expected_sha256=receipt.classification_ref.sha256, expected_binding=...)` with
anchors reconstructed from trusted Episode/runtime/contract/raw-result inputs,
not values copied from untrusted sidecar claims. The returned bool/null concerns
the requested sidecar scope. Physical success statistics use task_classification.
`classify_result`, legacy broker behavior and development self-checks do not
automatically select this path; callers must explicitly load the new receipt.

### Fresh freeze, not migration

Finish control/classifier changes before building a new bundle in a new directory
with fresh build identity, independent author/reviewer execution and positive/
negative cases. Newly frozen dependencies include the entire judge package (and
therefore execution_classification), IR consumer, native recorder/runtime and
control implementation. The opt-in path also requires these hashes in its freeze
manifest: an old bundle cannot silently enable the sidecar.

Run build/review/verify/bind again, create a new adapter and capture matching new
Episodes. Keep Judge04 and all original evidence unchanged. Do not rehash an old
freeze to accept new source. Synthetic eight-case CPU coverage validates software
plumbing only; real Dev/controller and independent model freeze validation remain
separate later operations. No API, physics, training or image-generation execution
is part of the sidecar fixture tests.

Native CONTROL_POSITION_UNACHIEVABLE and CONTROL_PREDICTION_NUMERICAL_ERROR
also require a verified tail predictor event with rejected trials and matching
termination: position requires POSITION_UNSAFE in rejection_causes; numerical
requires NONFINITE_STATE or SIMULATION_WARNING. They classify as ERROR, not FAIL.
Local candidate exhaustion is not a proof of global infeasibility or a CaP
violation. Missing matching evidence yields INVALID, including a code alone.


### Recorded CLI opt-in

```bash
"$PY" -B -m datafarm.entry.judge_cli evaluate-recorded --store "$STORE" \
  --bundle "$NEW_BUNDLE" --freeze-sha256 "$NEW_ANCHOR" \
  --episode-ref "$EPISODE_REF_JSON" --contract-ref "$CONTRACT_REF_JSON" \
  --output "$NEW_VERDICT_JSON" --classify-execution
```

Without --classify-execution the recorded CLI behavior and JSON are unchanged.
With it, the output preserves every raw judge-result/1 key and existing
receipt_ref/episode_ref, and adds only classification_ref pointing to the stored
sidecar. It does not embed the sidecar schema, replace success/null, or change
broker default scoring. Missing or malformed sidecar refs fail closed; existing
outputs cannot be overwritten. The flag is restricted to evaluate-recorded.
Source-pinned freeze validation is unchanged, including entry/judge_cli.py.
The caller must independently load/verify the referenced sidecar and distinguish
task acceptance from image scope. The opt-in CLI here requests state_action only.


### Raw terminal seal and exact Judge projection

Raw measured Episodes are validated first, including capture's terminal event.
Only status/reason_code/trace_complete are projected into Judge termination;
validate_input continues to reject extra termination keys. A verified event is
retained separately as source_termination_event with episode_id. Projected
validation checks that seal against the terminal state and reconstructs raw
termination for the optional measurement trace digest. No raw Episode or
measurement is modified, and deleting/changing the source event cannot repair
an inconsistent measurement digest. This helper is pinned through Judge runtime
dependencies together with render/terminal_capture.py.

Synthetic reviewer keyframes construct a new example, so they cannot inherit the
original recorded terminal seal. Test fixtures must seal their final constructed
state and termination before projection; intentional post-seal tampering remains
a rejection test. Never apply fixture resealing to recorded production data.
