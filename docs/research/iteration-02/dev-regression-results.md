# Dev regression — Iteration02

**Task Execution: NOT PASSED. A 0/3; B 0/3. Six new evaluable recorded Episodes; no Holdout.**

Simulation synthetic data, not real-ready. Independent HDF5 QC is separate from physical task success.

## Paired experiment design

Same AIRBOT G2 package, 47mm block, checked scene/runtime/physics; public debug18109, validation14970, verification17795. These labels use the same deterministic initialization: paired control, not randomized robustness. A executes the first-round repository-generated frozen CaP byte-for-byte (SHA256 `66122bf36a89260409f27b4bec3a80b528aaea03eab30701a5c5253ef02fa1be`); B executes the new repository SearchRunner/provider-generated program (SHA256 `0914dc864147c13d0b2d8f7627e7dc579486f7120d28ca70016ad2f12f01fedf`). No independently hand-written successful policy is substituted.

|Group / attempt|Action / state|Raw termination|New Judge sidecar|Episode SHA256|
|---|---:|---|---|---|
|A / a-0001-s18109|500 / 501|error : CONTROL_POSITION_UNACHIEVABLE|ERROR|`2caf8fb4e25c70615d44c8981365ed5860d24ce6be259cd332afeb295bfe8d31`|
|A / a-0002-s14970|500 / 501|error : CONTROL_POSITION_UNACHIEVABLE|ERROR|`3563ad42d33351e73a19b128b9bf1a4954a78cac936f2d2ed842bc9afa0cf1a2`|
|A / a-0001-s17795|500 / 501|error : CONTROL_POSITION_UNACHIEVABLE|ERROR|`399786193835a7fee4b75f6d00d540d6dd30efdbcade344ae620c1d809a7d71b`|
|B / a-0001-s18109|772 / 773|failed : SPEED_LIMIT|ERROR|`52f45d4cf9729c8807716cde24eeb75e6b79d1b7cfd15590b9a9de23b3b3c2fd`|
|B / a-0002-s14970|772 / 773|failed : SPEED_LIMIT|ERROR|`947144493b5c0a97eac67114649aedd117820c5c85c0d2e08c03a64ff26c715e`|
|B / a-0003-s17795|772 / 773|failed : SPEED_LIMIT|ERROR|`d11e3cd306a7a76a396c0b0e9acde9c7422bf4b89258db5d7ac9a72d970884aa`|

## Actual execution and negative evidence

A first pose approach requests 0.07 m/s, 0.7 rad/s and rotates toward [1,0,0,0]. It stops at step500 with CONTROL_POSITION_UNACHIEVABLE: the local bounded controller cannot find a safe command to satisfy both pose tolerances. This is not global infeasibility proof or evidence of an invalid CaP command. All three retain 500 raw actions and 501 states. A strict independent joint-bound audit finds 8.11e-8 rad below joint6 lower limit at three sampled states; the host allows existing 1e-7 measured-position slop. Limits/slop were NOT enlarged; strict compliance is therefore NOT PASSED.

B position-only approach/descend and attempted lift motion reach TCP targets, but the block remains on the table. Recovery opening at step772 measures gripper-width velocity 0.024963403269464557 m/s > requested0.012 m/s. Its master joint predictor saw 0.007923608389563404 m/s and accepted the command; it did not constrain the two-finger measured width difference. Host postcheck rejects SPEED_LIMIT. New classifier reports HOST_CONTROLLER_EXECUTION_ERROR:SPEED_LIMIT, not unexplained null or automatically CaP constraint FAIL. Evidence: `dev-control-failure-evidence-01.json`, source-bound control_attempt input/result and measured_speed_limit. TCP displacement is not block lift.

## Search and infrastructure outcomes preserved

A main run PRUN-20261210-0951-p3iter02-dev-a01 stopped after host sim_failure; unmodified XH does not give an infrastructure failure a fake self-check score. Its resumed parent round closed after two infra outcomes. Unexecuted third public Dev17795 ran only once in child PRUN-20261210-1010-p3iter02-dev-a03. Child worker1 rejected the still-prepared round before allocating an attempt; worker2 entered running with a distinct recovery request and completed. Rejected request/log kept.

B PRUN-20261210-0952-p3iter02-dev-b01 made one real model call, generated code/check and passed static admission into bwrap+native execution. Search next repair request was refused LOCALLY by the bounded Responses context guard, before SDK/HTTP/schema: 326750 characters >256000. No second provider response exists. Remaining Dev labels were executed from that exact generated program via the same XH/Broker without model rerun or fake score. Full adaptive Search completion is NOT PASSED. `cap-context-size-diagnosis-01.md/json` shows repeated full debug states, not new diagnostics, cause the overflow; lossless prompt projection is a future repair, not silently applied here.

A export parent initially planned two Episode items. After source-verified skip of existing A1/A2, A3 files were rendered/exported successfully, then ledger rejected an out-of-denominator registration. PRUN-20261210-1026-p3iter02-export-a03 registers/verifies the ALREADY-WRITTEN files, no reexport. Worker exits, parent gaps and failed logs remain.

## Real API and source identity

Gateway http://127.0.0.1:18743/v1, requested fyp-gpt-6.1-sol, actual gpt-6.1-sol, reasoning low, timeout600s, B output budget12000. B response `resp_5a1ab4de2fdcaafecf4998a0`, latency61.746s, input4109/output2389/total6498 tokens, SDK retries0. Prompt SHA `425efb9a43220cf78a7df6f3a67ec67f86bf5157e035a0383c01e7ba873514f7`. New Judge four separate author/reviewer responses and every raw response/receipt retained. Total5 completed API calls; USD cost unknown, not0. `api-call-metrics-01.json`.

Runtime source pinned at 3a0dce0b2230d907790674057f156631f85cfc0b. Later fixture/document changes do not rewrite runtime or new freeze dependency source. Checked SceneGraph `a3ed8a6031fb96c51b32b92c2afa1d4cdb6622b6b18984f0439f9b93a83c6d33`; new freeze `b979e788abfb092af70db782c4ce4ee2b817859445ac34f9062a673b4971d504`.

## Files and rerun boundary

Six deliveries under `../hdf5/experiment-a/` and `../hdf5/experiment-b/`; complete source Episode references in `dev-export-inventory-02.json`. New raw episodes stored content-addressed in `../runs/integration-scene-01/store`; each rollout has episode-ref.json, primitive trace and harness logs. A3 uses `verification-a-0001-s17795` export prefix because round-local attempt IDs are not globally unique. Do not deduplicate by attempt_id/episode_id alone: use group, run path and SHA.

Read/review only: `commands-and-reading.md`. Existing run IDs must be queried/resumed, not recreated. No new Holdout or successful-task claim.
