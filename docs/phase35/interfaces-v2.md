# Phase35 v2: source, routes and responsibility contracts

Behavior reference: PyRUA-Lean DataFarm `d788388632848576cc33f0de3775df2cefa76b80`.
Construction baseline B: `b4c760cf2fe25a6ab3e6eb70d7eea35da8c9318f`.
Imported H: `1b75a2761da098095d6db6f0b55ac4839ad93f15`.
Retained implementation before v2: `f17b1b2c3798e04e53a65f93b1b3b40001d21b61`.
No reset/upstream wholesale merge/Phase4 dependency; old evidence remains immutable.

## Current executable routing

`python -m datafarm.entry.phase35 run --purpose develop --config <host-stage-config> --request <request.yaml> --work <new-task-run> --approve-model`

`python -m datafarm.entry.phase35 run --purpose collect --config <frozen-stage-config> --work <collection-run>`

The thin wrapper delegates the retained `entry.e2e` stage process, locks and hash resume.
It does NOT yet generate host-stage configs autonomously: that and the two pending
Actor entry point below remain implementation work, not delivered autonomy.
Existing CLI/tool modules stay authoritative; no second production stack.
A dry plan verifies routing only and never counts as physics/model/admission evidence.
Collection contains no request/planner/scene/Judge-build/Expert-development calls.
Every imported Python product file is an explicit stage dependency (conservative invalidation).
Individual stage modules retain Judge freeze, original Expert AST/isolation and quality checks.
No fixture/fake/direct-host Expert/diagnostic evaluation can substitute in this wrapper.

| stage | retained module / planned entry | produced / consumed |
|---|---|---|
| request | entry.request_cli | sentence to request.yaml and original-source record |
| scene | entry.scene_author_cli | request/robot/assets to validated scene; MuJoCo visual gate currently unsupported |
| task-plan | entry.task_plan | YAML + real scene refs/capabilities to Task IR/public brief |
| grounding | entry.phase35_grounding | robot/scenario checks and capabilities; simulation implementation stays G-owned |
| judge | entry.judge_cli build | source-bound observation/geometry and independent cases to reviewed freeze |
| expert | entry.phase35_actor (pending) | current public inputs/workspace to actual FYP tools and original xh broker |
| holdout | entry.expert_cli eval-holdout | frozen submission to original secret evaluation |
| collect | entry.scene_job | compatible frozen resources/Expert/fresh reset to Episode |
| evaluate | entry.judge_cli evaluate-recorded | Episode and original frozen contract to formal result |
| quality | entry.observation_quality_cli | original state/cameras to independent quality evidence |
| export | entry.episode_export | archival HDF5 (does not itself grant training admission) |

## Shared field and boundary mapping

Use existing `task-request/1`, `request-task/1`, `datafarm.cap.public-task/1`,
`judge-build-input/1`, `task-contract/1`, `Episode IR`, ArtifactRef and original broker identity.
No parallel Task/Scene schema. `requirement_owners(request, assignments)` preserves exact
source IDs/text and explicitly checks task/environment/quality/batch/host responsibility.
It reports unverified until the assigned original consumer supplies actual evidence.
I0/compiled outer task owns assignment; J owns task-only observation projection and complete
parent routing, not deletion of camera/layout/host obligations. Do not fit default thresholds.
A receives only public capabilities, original task and its own development evidence; never
Judge implementation/reviewer truth/holdout. J/Reviewer receive enough original task and
geometry/time/evidence independently; neither signs on behalf of another execution.

## Fixed R01–R12 implementation/evidence matrix (initial checkpoint)

```csv
id,reference,lite_actual_entry,status_before_v2,owner,write_scope,positive_negative_evidence
R01,U2 U0,entry/task_plan task/planning,IMPLEMENTED_PARTIAL_NO_AUTO_PRODUCTION_CONFIG,I0,entry and docs,original requirements retention and dropped-ID rejection
R02,U1 U5,entry/mujoco_scene_check simulation/grounding,IMPLEMENTED_PARTIAL_DYNAMIC_TASK_NOT_CLOSED,G,simulation adapters/sim and own tests,staticPASS/dynamicFAIL and dependency invalidation
R03,U3 U4 U6 U7,entry/cap_session expert/round cap/xh,PARTIAL_STRUCTURED_ONLY_PROOT_AUTHOR_GATE,A,cap expert session and own tests,FYPread-write-run-inspect-patch vs path/state-write refusal
R04,U0 U4 U7,cap/search entry/research_provider,PARTIAL_NO_REAL_REPAIR_CHAIN,A,cap and own tests,source diff and real rerun vs unchanged-candidate dedup
R05,U0 Lite,cap/library public_task,IMPLEMENTED_NO_FRESH_FYP_CONSUMPTION,A,cap and own tests,cold/hit/filter with actual sent guidance
R06,U0 U8 G2,judge/protocol compiler entry/judge_cli,PARTIAL_ALL_LAYERS_SENT_TO_TASK_JUDGE,J,judge and own tests,all parents routed vs missing evidence unknown
R07,G0 G1 F1,kernel/episode_measurements judge/public_facts,IMPLEMENTED_PARTIAL_TASK_COMPOSITION,J,judge and own tests,common facts two tasks and release temporal negatives
R08,U0 U8 U3,judge/compiler expert/holdout broker,RETAINED_FORMAL_FREEZE_NOT_OBTAINED,J A V,disjoint judge and expert scopes,dependency invalidation and hidden feedback isolation
R09,U2,scene_job native_scene_rollout,RETAINED_NO_CURRENT_QUALIFIED_REUSE,I0 A Q,entry cap quality disjoint,2fresh layouts sameSHA zero-development vs mismatch refusal
R10,U1 Lite,native_scene_rollout render export,PARTIAL_CAMERA_EGL_ONLY,Q,render export quality and own tests,state-invariant multiview HDF5 vs occluded/misaligned/truncated
R11,project_v2,simulation/robot_binding robot_semantics,UNVERIFIED_MULTIFINGER_BOUNDARY,G,simulation and own tests,two independent channels/contacts vs unsupported capability
R12,U3 U8 Lite,e2e cap request identities,PARTIAL_RESTART_ISSUES_RETAINED,I0 A Q V,entry cap quality disjoint,request reuse/corrupted export rebuild vs double-paid repeat
```

Scopes are mutually exclusive: I0 alone edits entry/shared field mapping; G simulation and
adapters/sim; A cap/Expert development tools; J judge; Q render/export/quality; V read-only.
Any kernel/shared schema change is proposed to I0 first. Test files use role-specific names.
Same-file conflicts are resolved by I0 serial integration, never concurrent shared-tree edits.
All workers start from the same S0; G->J->A integration, then V/Q from S1; S2 after verification.

## Actual tests and limitations

Remote S0 routing tests + retained e2e: `python -m pytest -q -rs tests/test_phase35_v2_routing.py tests/test_e2e_runner.py`: 53 passed, rc0.
These are deterministic software tests, not FYP/physics/complete pipeline evidence.
Pre-v2 combination at f17b1b2c: 253 passed, 1 skipped, 30.66s; not a final full-suite result.
Real Judge attempts remain 3 autonomous calls, no freeze, no independent Reviewer execution.
No retry counter reset on taskbook migration. H publication auth blocker remains separate.
Full exact argv, module files, raw results, failures and machine paths live outside public Git.


### v2 task-planner wire/host contract repair

The retained provider supports explicit `--transport responses`; Codex remains the default.
The model's proposal schema now exposes existing display-name (256-character),
logical-ID and collection bounds. It preserves novel canonical capability names,
unknown evidence, all source requirement IDs, and existing host validation.
This repairs schema/input assembly, not a generated Expert or Judge.
Real first invocation completed at the model but failed host validation; its original
response and failure remain immutable. Retry uses changed source identity, not overwrite.
Remote targeted command: `python -m pytest -q tests/test_phase35_v2_task_plan.py tests/test_phase35_v2_routing.py`.
Actual result: 21 passed in 2.93s, rc0. Earlier malformed test-path invocations ran
no tests (rc4), not software acceptance failures. Real retry remains UNTESTED at commit.


### Native preparation entry and development boundary

`python -m datafarm.entry.phase35_grounding --work <prepared-scene> --layout <layout.json> --check <check.json> --native-config <run-config.json> --probes <public-probes.json> --output <fresh-evidence-directory> --purpose dev-only`

The entry verifies prepared assets/check/runtime bindings before creating a fresh
host. It delegates `grounding.native_preparation -> SceneActions -> NativeScene`,
records samples/source hashes and never authorizes collection. Legal open/close
and micro-motion may establish `dev_capability_ready` for DEV_ONLY tools. They do
not establish `task_qualified` or task success. Manipulation qualification keeps
required grasp/lift/hold/release evidence. Missing a complete policy therefore does
not require I0 to supply a winning policy before restricted development starts.
Existing intent/result is refused for readback, not automatically replayed.

G integration scope: five files, same S0 ancestry, no main/Phase4 changes.
Actual software command: `python -m pytest -q tests/test_phase35_v2_grounding_entry.py tests/test_phase35_v2_grounding_preparation.py tests/test_phase35_v2_multifinger_channels.py tests/test_phase35_v2_task_plan.py tests/test_phase35_v2_routing.py tests/test_e2e_runner.py`.
Result: 90 passed in 10.54s, rc0; software/CPU-fixture evidence only.
Real planner retry passed wire schema but failed because every requirement was
both covered and unresolved; host validation correctly rejected overlap. Prompt
now distinguishes semantic ambiguity from unavailable execution capability.
No third model call at this checkpoint. Both original failures are preserved.


## Current v2 caller checkpoint (not S2 acceptance)

G/J/A first modules and A DEV_ONLY completion/source-normalization followups are
integrated. `entry.judge_cli build` now accepts exact `--requirement-owners` and
optional `--store --initial-state --runtime-config` together. It delegates existing
`judge.input_assembly`, preserving all parent requirements, deriving only supported
source geometry/clocks, and binding original paths as freeze dependencies. Extra
operator dependencies cannot replace these originals. No model/threshold/physical
success or formal trust is inferred from assembly.

A separate deterministic receipt command uses the SAME composition function:

```bash
python -m datafarm.entry.judge_cli assemble \
  --task <original-task.json> --scene <original-scene.json> \
  --observations <observation-contract.json> --cases <independent-cases.json> \
  --store <artifact-store> --initial-state <actual-initial-state.json> \
  --runtime-config <bound-runtime.json> --requirement-owners <source-owners.json> \
  --output <new-immutable-output-directory>
```

Actual remote CLI assembly passed with current public originals; this reuses the
retained historical public task, NOT the new FYP r3 task. No Judge model, Reviewer,
freeze, physics rerun or collection occurred. The two actual-material regression
tests also pass when `PHASE35_V2_JUDGE_RUN` selects the explicitly supplied source
materials. Their earlier skip was a missing test invocation input, not an accepted
unsupported requirement.

A adds `complete_dev` to end a successful author self-check without another model
call or formal submission. It requires exact current source, all configured debug
seeds and digest-bound execution readback. This is DEV_ONLY and cannot substitute
for independent Judge/host acceptance. CRLF transport normalizes before immutable
candidate-byte hashing. Original Broker, PRoot/formal gates, limits and hidden
partition remain unchanged; real FYP tool execution still awaits caller lifecycle.

Actual targeted invocation:
`python -m pytest -q --tb=short tests/test_phase35_v2_judge_entry.py tests/test_phase35_judge_host_trust_cli.py tests/test_judge_cli_host_scene.py tests/test_judge_cli_measurement_policy.py`
returned **73 passed / 1.34 s / rc0**.

Actual caller combination (explicit public-material environment enabled):
`python -m pytest -q --tb=short -rs tests/test_phase35_v2_judge_entry.py tests/test_phase35_v2_judge_assembly.py tests/test_phase35_v2_judge_ownership.py tests/test_phase35_v2_actor_completion.py tests/test_phase35_v2_actor_tools.py tests/test_phase35_v2_routing.py tests/test_e2e_runner.py`
returned **135 passed / 28.33 s / rc0 / no skips**. Tests use scripted model/Broker
ports except actual source-material assembly; they do not establish real autonomy.

Preserved real results: planner r1/r2 failed host validation; r3 compiled but is
`needs_capability`. Its new task is not silently reclassified. Native preparation
formal entry passed DEV_ONLY (7.881 s wall, 7.38 s physics) at `f4966d9e`, with legal
open/close/micro motion; task qualification and collection authorization are false.
Actual configuration .002 s physics/.02 s control/10 steps, implicitfast/elliptic,
Newton 100/impratio10/noslip0 remains unchanged.

Remaining: automatic requirement ownership and host capability assembly, actual
Actor entry with original ONE Broker lifecycle, native scene visual gate, real
Judge/Reviewer freeze (autonomous3/3 already used; engineering0/2), secret Holdout,
new-task migration, production reuse and independent multiview/HDF5 quality.
These missing items block COMPLETE; old truths/failures and Phase4 are retained.

## Source-bound outer responsibility routing

`entry.phase35 route-requirements --request <YAML> --scene-group <bound-group.json> --proposal <exact-retained-proposal.json> --store <store> --provider-config <host-private-config> --output <new-run> --approve-model` adds one bounded explicit outer compiler decision through the existing Responses port. It does not regenerate the existing task proposal. Exact original requirement IDs/text and every needed API/observation name must be assigned; missing/duplicate/invented IDs or capability names reject. Task/environment/quality/batch/host responsibility stays unverified. Robot callable/strategy observation needs are separated from outer capture/record/reset/batch obligations; unavailable fields stay missing. Original proposal, requirement counts, physics, task truth and strict gates remain unchanged. Cached decisions require original terminal receipt verification; pending/failed requests are not resent. This is NOT yet autonomous all-stage configuration or formal acceptance.

Targeted remote test: `python -m pytest -q --tb=short tests/test_phase35_v2_responsibilities.py tests/test_phase35_v2_routing.py tests/test_phase35_v2_task_plan.py`: **32 passed / 6.07s / rc0**, scripted provider only. Actual FYP route remains UNTESTED at this source checkpoint.

## Routed task materialization and actual FYP result

`entry.phase35 materialize-routed --plan-result <retained-result.json> --proposal <retained-proposal.json> --responsibilities <source-result.json> --store <store> --output <new-run>` consumes the existing immutable Task IR/table, original proposal and exact source-bound responsibility result. It never rewrites the original task/table or requests a new model. All source IDs/text/parameters remain in the public task. Only actual strategy requirements are used for DEV input readiness; outer requirements remain separately missing/unverified, and collection stays false. True missing Actor observations block public task generation. Forged owner rows, completed semantic-review flags, collection authorization, or changed original proposal are rejected. Public DEV readiness is not formal freeze or full request completion.

Actual remote FYP responsibility run at `332cf289`: `PRUN-20261219-1405-v2-responsibility`, actual model `gpt-6.1-sol`, rc0, 22.8549s wall (21.742s provider), 3036 input / 653 output tokens. Exactly five original requirements assigned; two true strategy-side missing geometry descriptors and seven outer recording/camera/layout obligations retained. No Expert, Reviewer, simulator or collection call. Original third task proposal retained byte-for-byte. Subsequent deterministic formal materialization reports `needs_actor_capability`, not planned or successful.

Targeted source/owner/materialization tests: `python -m pytest -q --tb=short tests/test_phase35_v2_responsibility_materialize.py tests/test_phase35_v2_responsibilities.py tests/test_phase35_v2_task_plan.py tests/test_phase35_v2_routing.py`: **38 passed / 7.43s / rc0**. Scripted provider tests do not substitute for the separate real FYP result.

## Original RoundRunner DEV completion boundary

The trusted `AgentBackend.dev_only` and source-bound `result` may terminate a development session as `dev_completed`, never `completed`. A fatal/failed/outage session, tampered manifest, interrupted host, formal submission or unresolved rollout cannot be masked by this result. Formal backends do not read this property. All DEV exits suppress automatic final submission; existing formal submission and admission paths remain unchanged.

Remote command: `python -m pytest -q --tb=short tests/test_phase35_v2_round_dev_completion.py tests/test_expert_harness_round.py tests/test_expert_harness_core.py tests/test_expert_harness_broker.py`. Actual: 74 passed, 42 subtests passed in 27.89s. Software fixtures only; real FYP tool execution, Judge freeze, secret Holdout and data admission remain unverified.

## G/J/A narrow integration verification
Source native capability factory, present-container evidence indexing, ToolSession-to-original-AgentBackend bridge and trusted DEV-result hooks are integrated. Remote command: `PHASE35_V2_JUDGE_RUN=<RUN> python -m pytest -q -rs --tb=short tests/test_phase35_v2_native_capabilities.py tests/test_task_capabilities.py tests/test_phase35_v2_judge_assembly.py tests/test_phase35_v2_actor_backend.py tests/test_phase35_v2_round_dev_completion.py tests/test_expert_harness_round.py tests/test_expert_harness_core.py tests/test_expert_harness_broker.py`. Actual:149passed,42subtests50.03s,no skips. The environment value is the retained public-material RUN root, not its assembly output subdirectory; first incorrect invocation failed2 material reads and is preserved in run evidence. Software/source-input verification is not real autonomous development, independent Judge freeze or admitted collection. Native factory must still be called from the actual preparation entry; same-schema fixtures cannot assert that wiring.

## Native capability formal entry
`python -m datafarm.entry.phase35 native-capabilities --work <prepared> --layout <layout> --check <check> --native-config <native-config> --budgets <budgets> --output <new-output> [--class-name <class>]` delegates `checked_factory` and `task.capabilities.native_from_host` against exact checked source bytes. It does not reset, step, call a model or grant qualification; initial facts are explicitly compiled/unsettled. Used output is rejected rather than replayed. Current unit/entry tests21pass1.48s. Actual retained AIRBOT source read produced a capability artifact,0control steps/step attempts,collection=false. Diagnostic read budget10actions/100steps/5s was within existing envelope and is not the full Expert run budget. Source-bound geometry/public-file resolution and full program budget mapping are still pending; this result does not change missing obligations or old planner/table.

## User override: PRoot-only execution
The latest user instruction supersedes the package's author PRoot refusal.
I0 owns adapter/round changes; A owns ToolSessionBackend's corresponding proof
validation. Explicit PRoot acknowledgement and real functional path evidence are
required. No bwrap/unshare/none fallback is attempted. Keep all original
AST/workspace/budget/Broker/Judge/hidden-data requirements and truthful weak
isolation. This policy does not change strict training admission.
See `docs/reference/proot-runtime.md`. Author boundary tests and original round
regression:64passed,42subtests22.17s before the final full-adapter acceptance case.
This is software evidence, not actual FYP author execution.


## Toolized author entry and supplemental source capabilities

`python -m datafarm.entry.phase35_actor --config <host-config> --round-dir <prepared-round> [--adapter <generated-adapter> --prepare] --approve-agent-spend` delegates the ORIGINAL RoundRunner, round lock, ManifestGuard, TaskAdapter, XHEngine and ONE Broker. Both author/rollout must explicitly use PRoot. No alternate isolation or fake route is exposed. Provider and tool ledger remain outside the round and covered by original author masks; Python runtime must be in original readable bindings. Every active tool/model uses actual round/manifest/wall/cost checks. Reading/inspection is not refused merely because rollout count is exhausted. Enforced unknown USD refuses before dispatch, not relabelled as null or token cost. Original task-driver lock serializes task-level budget status/dispatch. Original freeze checks stay independent of DEV completion.

Host config fields: provider, public_task (generated path), library (public guidance store outside round), engine (same round/class/privileged_state), tools (existing search/ledger/public_files/mode/tools/wall), task_work (original owner task), store, routed_index; optional python and guest_wait_s. `--prepare` calls original prepare_round; no handwritten Task or modified stored task/table/plan is accepted as a substitute. Native capability/materialization source pins must match current code before dispatch. Original source/table, request digest, public projection and read_public geometry source are rechecked.

`python -m datafarm.entry.phase35 materialize-routed --plan-result ... --responsibilities ... --proposal ... --store ... --output ... --native-inputs <checked-native.json>` adds source-checked native API capabilities and public static geometry WITHOUT regenerating or rewriting original Task/table/proposal/responsibility. Native input fields: work/layout/check/native_config (source paths), budgets (original authorised program envelope), class_name. Compilation/read-only initial snapshot does NOT step/reset/qualify the task.

Public task optional `public_sources` is an exact list of id/file_id/source_ref/selector/unit/frame_id/availability. selector is an ordered list of dictionary keys, not a filesystem path. Geometry aliases resolve through `read_public(scene-geometry)` and are NOT fabricated robot.observe channels; source motion is distinct from support geometry. Current public native APIs and original outer obligations remain separate. Native evidence stays explicit `task_qualified=false`, `collection_authorized=false`; seven outer unmet services do not disappear.

Current tests: author caller+PRoot+source-motion+mixed-joint combination232pass39.93s (software, no autonomous FYP/physics); materialization core27pass4.67s; combined source materialization/entry33pass3.95s. Missing test-path invocations rc4 and original selector-portability failure1fail92pass retained, not marked successful. Latest user removed obsolete PRoot-ban test; original runtime DEV/frozen-Judge gates unchanged. Full FYP tools/repair, Judge freeze, Holdout and data qualification remain NOT_COMPLETE.
