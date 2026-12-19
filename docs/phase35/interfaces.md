# Phase 3.5 integration contracts
B=b4c760cf2fe25a6ab3e6eb70d7eea35da8c9318f. H/S0=1b75a2761da098095d6db6f0b55ac4839ad93f15. All execution remote; evidence outside Git. No Isaac, training, main/Phase4 edits or subsequent push.

## Exclusive paths
```json
{"G":["src/datafarm/grounding/**","src/datafarm/adapters/sim/**","tests/test_phase35_grounding*.py"],"A":["src/datafarm/cap/**","tests/test_phase35_actor*.py"],"J":["src/datafarm/judge/**","tests/test_phase35_judge*.py"],"Q":["src/datafarm/render/native_online_capture.py","src/datafarm/adapters/export/hdf5_native_online.py","tests/test_phase35_quality*.py"],"I0":["src/datafarm/entry/**","tests/test_phase35_entry.py","docs/phase35/interfaces.md"]}
```
Shared-file requests go I0. Independent worktrees branch S0; I0 reviews commits and evidence, V read-only S1. No recursive agents. Actor excludes Judge/holdout; Reviewer excludes Actor hidden material.

## Existing formal path
CaP CLI -> explicit provider -> CodexProvider -> SearchRunner/SkillLibrary -> XHEngine public broker -> expert harness -> scene_job.execute_job -> native_scene_rollout.factory/record_native_episode -> isolated Expert IPC -> source-bound Judge -> native capture/HDF5. Historical custom scripts not evidence of active formal path.
Judge CLI retains Codex default, explicit --provider-factory datafarm.entry.research_provider:build_judge_provider selects existing Responses transport. Unknown factory rejected; no fallback. Reversible layout compression; preview not full verdict. Judge independent of Expert self-check.

## Invariants
Probes consume bounded model/broker budgets; debug only, never scored. Skill snapshot/injection recorded. Unknown contact not zero. Grounding cache binds assets/model/controller/clock/collision/check. Fresh reset+actual module/SHA every run. PRoot weak security_boundary=false, never bwrap PASS or strict training admission.

## Measured V0
H: PYTHONPATH=src:tests python -m pytest -q -rs $(cat "$PKG/reference/cloud/tests.txt") ->286passed1skip(bwrap unavailable)19subtests rc0.
B: same list existing files ->273passed19subtests rc0. Entry/provider regression initially failed missing jsonschema, failure retained. Dependencies installed task-local outside Git; no shared environment edits. Full regression/model/physical results pending.

### Explicit Judge Responses host trust
The formal Judge CLI `build` accepts `--responses-host-trust PATH` only with
`--provider-factory datafarm.entry.research_provider:build_judge_provider`.
The existing host-trust schema and official source/callable pins are validated
before any provider call. Absence remains fixture-only; live transport, a model
name or the operator's own success claim never supplies independent host review.
This transport review is distinct from the independent task Judge Reviewer and
from Expert/PRoot security or strict training admission.
Remote contract test: `python -m pytest -q tests/test_phase35_judge_host_trust_cli.py tests/test_phase35_entry.py tests/test_judge_responses_provenance.py tests/test_phase35_judge_current_materials.py`:
53 passed, 1 skipped (bwrap unavailable), exit 0. No model/physics claim.

### Judge output allowance
Operator config `output_tokens` can raise both Judge roles up to the existing
Responses limit 16000. Legacy role floors (Author8000/Reviewer12000) remain:
a shorter generic CaP budget never reduces them. The same helper validates
actual API body and receipt allowance; config/source hashes invalidate old builds.
Invalid/noninteger/out-of-range values fail. Increasing allowance is not a task,
threshold, truth, schema, independent Reviewer or retry-count amendment.
