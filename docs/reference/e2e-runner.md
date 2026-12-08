# End-to-end runner: sentence to gated HDF5

Status: design note (2026-12-02). The four shared components and their CPU tests are
implemented in the same change. The runner entry is implemented as a generic stage
engine (`src/datafarm/entry/e2e.py`, `tools/e2e.py`); the example task and the green
lab30 acceptance run are PR 3 and are not claimed here. The lab30 check for the
shared components is recorded in
[verification/e2e-shared-20261202](../../verification/e2e-shared-20261202/README.md).

## Scope

The runner takes one sentence or an existing `datafarm.request/1` file and executes
the existing A/B stages through a recorded episode, a live-frozen Judge, rendering and
HDF5 export, then a separate evidence gate. It is a thin orchestrator: every stage
keeps its own entry, environment and output contract.

The runner is not a task registry, not a training launcher and not an admission
authority. It does not modify raw actions, images or metrics to pass a gate, and it
does not claim real-ready data.

## What changes

No existing B-line algorithm or contract implementation changes. The runner reuses:

| Stage owner | Existing entry |
|---|---|
| Request drafting | `tools/request_draft.py` |
| Scene authoring and physics gate | `tools/scene_author.py` (prepare/plan/check inside) |
| Task planning | `python -m datafarm.entry.task_plan` |
| Episode recording | `python -m datafarm.entry.scene_job` |
| Judge build/freeze/evaluate | `python -m datafarm.entry.judge_cli` |
| Rendering | `tools/render_episode.py spec` / `render` |
| HDF5 export | `python -m datafarm.entry.episode_export` |

Four shared components are new:

1. `datafarm.task.to_task` — strict `datafarm.request/1` to
   `datafarm.task-request/1` normalizer.
2. `datafarm.task.capabilities` — task-capability builder from the robot profile,
   SceneGraph and task roles.
3. `datafarm.entry.scene_rollout_factory` — generic trusted factory for
   `scene_job`, extracted from the run-local rollout driver.
4. `datafarm.entry.episode_gate` — independent episode/HDF5 re-derivation promoted
   from the run-local admission script.

Two optional profile relaxations support the same components without changing
existing documents:

- `datafarm.request/1` gains an optional `scene.goal` `{relation, subject, object}`
  with `relation` in `in` or `on`; omitted goals are inferred only when the
  `task_object`/`receptacle` roles are unambiguous.
- The SceneGraph robot `gripper` may be `null` for a robot without a drivable tool
  gripper; the capability builder then omits `state.robot.gripper` and
  `robot.move_gripper`.

## Execution model

- **Thin subprocess orchestration.** Each stage is a command with a declared
  interpreter/environment. CPU stages and Isaac stages may use different Pythons.
  The runner reads only declared outputs; it does not import stage logic.
- **Content-addressed stages.** A stage identity is the SHA-256 of what the stage
  consumes: its declared inputs, its stage configuration, and the content of the
  script/config files named in its command. The source pin is recorded in the
  manifest but is not part of any identity, so an unrelated source change reruns
  nothing. A stage is skipped when its output exists and the identity matches;
  before a stage reruns, its previous outputs move to `stages/<id>/previous-<n>/`.
  `--force` reruns it.
- **Stop on first failure.** A failed stage keeps its inputs, outputs, logs, exit
  code and diagnostics. The runner does not retry automatically; `--force` or an
  explicit `--retry-stage` starts a new attempt with a new attempt ID. A stage
  timeout sends SIGKILL to the stage's process group and reaps it, so simulator
  workers do not survive the stage and keep the GPU busy.
- **One explicit approval.** Any run with an LLM stage requires `--approve-model`
  once. Each model call is recorded in the existing `agent-calls` ledger. Credentials
  are referenced by environment-variable name only; no key goes into argv, config or
  artifacts.
- **No self-certification.** `e2e-run.json` records stage facts and the Judge
  verdict. It is not an admission certificate. The final claim comes only from the
  independent gate receipt.

## Stage table

`W` is the run workspace. Host paths live only in the runner config, never in IR
artifacts.

| # | Stage | Command (existing unless marked proposed) | Declared output | Environment |
|---|---|---|---|---|
| 0 | `preflight` | runner check | `preflight.json` | CPU |
| 1 | `request` | `tools/request_draft.py <sentence> --config ... --out W/request.yaml` | `request.yaml`, `request.draft.json` | CPU + LLM |
| 2 | `scene` | `tools/scene_author.py --request W/request.yaml --work W/scene ...` | accepted layout, `prepared/`, `check.json`, SceneGraph | CPU + GPU |
| 3a | `task-request` | `tools/request_to_task.py` | `task-request.yaml` | CPU |
| 3b | `capabilities` | `tools/task_capabilities.py` | `capabilities.json` | CPU |
| 3c | `task-plan` | `python -m datafarm.entry.task_plan ... --approve-model` | task table, Task IR, public task | CPU + LLM |
| 4 | `dev-rollout` | `python -m datafarm.entry.scene_job --factory <generic factory> ...` | dev `episode-ref.json`, `primitive.jsonl` | Isaac GPU |
| 5 | `judge-build` | `python -m datafarm.entry.judge_cli build --task ... --scene ... --observations ... --cases ...` | frozen bundle, anchor, task contract | CPU + LLM |
| 6 | `accept-rollout` | `scene_job` with the frozen contract and a separate seed | acceptance `episode-ref.json` | Isaac GPU |
| 7 | `judge-evaluate` | `python -m datafarm.entry.judge_cli evaluate-recorded ...` | `verdict.json` | CPU |
| 8 | `render` | `tools/render_episode.py spec` then `render` | RenderSpec, videos, RenderManifest | CPU then GPU |
| 9 | `export` | `python -m datafarm.entry.episode_export ...` | `episode.h5`, export manifest | CPU |
| 10 | `gate` | `python -m datafarm.entry.episode_gate ...` | independent gate receipt | CPU |
| 11 | `report` | `tools/e2e.py` (runner) | `e2e-run.json` | CPU |

Stage 4 records development evidence only. Stage 6 is the acceptance episode; it is
the only episode eligible for delivery. The Judge bundle and contract are frozen
between the two rollouts.

## Inputs and configuration

```bash
python tools/e2e.py run \
  --sentence "stack the block on the base block" \
  --config e2e.json \
  --work runs/e2e-<run-id> \
  --stop-after export \
  --approve-model
```

- `--sentence` and `--request` are both accepted. `--request` skips stage 1.
- `--scene-layout`, `--task-table`, `--judge-bundle`, `--expert` and
  `--labels` may supply precomputed inputs for debugging. A stage whose input is
  supplied is marked `skipped: supplied`; a green acceptance run must not use them.
- `--stop-after` stops after a named stage and keeps the workspace resumable.
- The config names interpreters, asset cache, robot package, store, LLM/provider
  configs, render variants, seeds and the expert. It contains host paths only.

### Runner config (implemented)

The runner is config-driven; it does not hardcode a stage. A config lists ordered
stages with a command and declared outputs:

```json
{
  "schema": "datafarm.e2e-run/1",
  "run_id": "e2e-20261202",
  "work": "runs/e2e-20261202",
  "source_pin": {"repo_commit": "..."},
  "stages": [
    {"id": "request", "command": ["python", "tools/request_draft.py", "{sentence_file}",
      "--config", "configs/llm.json", "--out", "{work}/request.yaml"],
     "prerequisites": {"files": ["configs/llm.json"], "env": ["OPENAI_API_KEY"]},
     "outputs": ["request.yaml"], "requires_approval": true, "timeout_s": 300},
    {"id": "task-request", "command": ["python", "tools/request_to_task.py",
      "--request", "{work}/request.yaml", "--output", "{work}/task-request.yaml"],
     "inputs": ["request.yaml"], "outputs": ["task-request.yaml"]}
  ]
}
```

- Placeholders: `{work}`, `{stage}`, `{run_id}`, `{sentence_file}`, `{request_file}`
  and any top-level `variables`. The runner also sets `E2E_WORK`, `E2E_STAGE` and
  `E2E_RUN_ID` in the stage environment.
- Outputs must resolve inside `work`. A stage identity covers the resolved command,
  the content of command arguments that name an existing `.py`/`.sh`/`.json`/`.yaml`/`.toml`
  file, cwd, environment, input hashes, output list and timeout. Code a stage imports
  is not tracked: declare it as an input or use `--retry-stage`. A stage is
  skipped when its `identity.json` matches and every recorded output still hashes
  the same; `--force` reruns, `--retry-stage NAME` reruns that stage and all later
  stages.
- `--dry-run` writes `e2e-plan.json` with `would_skip`/`after_stop` and runs nothing.
  `--stop-after` marks later stages `stopped`. A failed stage marks later stages
  `blocked`; the run never retries automatically.
- `requires_approval` stages require one `--approve-model`; the manifest records it.
  Logs live in `work/stages/<id>/`. `e2e-run.json` records stage facts and the
  result (`completed`, `stopped`, `failed`), never task success or admission.

### Stage prerequisites

Each stage may declare `prerequisites` with `files` and `env` lists of nonempty
strings. The object and either list are optional; omitted lists are empty. Unknown
fields and malformed declarations are configuration errors. Use this for external
files and environment-variable **names** that must already exist, not generated
outputs from earlier stages (`inputs` still tracks those).

Before any stage executes, both `run` and `run --dry-run` check all pending stages
within `--stop-after`. Stages whose recorded identity and output hashes allow resume
are not checked. `--force` and `--retry-stage` make the affected stages pending and
therefore subject to checks again. A failure exits 2 with one error listing every
missing item and its stage, before approval, execution or writing a dry-run plan:

```text
missing stage prerequisites:
- task-plan: file /path/to/run/codex-provider.json
- task-plan: env OPENAI_API_KEY
- judge-build: file /path/to/run/codex-provider.json
- judge-build: env OPENAI_API_KEY
```

File paths use the same placeholders as `inputs`; relative paths resolve from
`work`, not the config directory or the stage's `cwd`. The check only tests that a
file exists: it does not open or parse it, validate `work_root`, test credentials or
contact a provider. Prerequisites are presence gates, not additional identity
inputs, so removing a prerequisite does not invalidate a completed stage.

Environment checks enumerate names in the runner's inherited environment, the
stage's `env` keys and the runner-provided `E2E_*` keys. An empty value still counts
as present. The check never reads or records values. Export required names before
invoking the runner, even if a stage wrapper also sources deployment environment
files; preflight does not execute wrappers or source those files.

Both block-stack configs declare `{work}/codex-provider.json`, `OPENAI_BASE_URL` and
`OPENAI_API_KEY` (the names the lab30 provider config's `gateway` section uses) for `task-plan` and `judge-build`. The model-backed request in `e2e.json`
also declares `{request_llm_config}` and `OPENAI_API_KEY`; its scene stage declares
`{scene_agent_config}`. Match these declarations to the deployment's actual config
paths and environment-variable names. Copy the provider config into the selected
run workspace by hand; `stage_provider_config` still makes each model stage's copy
with its own `work_root`. The runner generates no provider template or credentials.

## Resume and evidence

Each stage writes `W/stages/<id>/` with `identity.json`, `command.json`, `stdout.log`,
`stderr.log`, `exit_code` and the declared outputs. `W/e2e-run.json` lists every stage
with its identity, status (`ok`, `failed`, `skipped`), evidence paths and hashes.
A resumed run verifies the stored identity before reuse; a changed input or config
makes the stage pending again. Failed and partial runs stay on disk.

## Shared components

### Request to task-request normalizer

Deterministic and strict. It supports only relations the request profile can express:
inside/on support, pre-opened or closed articulation, and the corresponding object
roles. Unknown relations fail the stage instead of inventing goals or thresholds.
It carries the source request SHA-256 and never writes a success tolerance that the
request did not state.

### Task-capability builder

Derives observations and the available API from the robot profile, the SceneGraph
and the task roles. Derivation failure is a stage failure, not a silent omission.
Task configuration may override a field only with an explicit basis. Robot-specific
facts, including whether `move_gripper` is available and the calibrated gripper
range, are declared here; no AIRBOT string is hardcoded in the runner.

### Generic scene-job factory

Provides the `record_scene_episode` resources for one accepted scene, task, expert
and seed: store, refs, initialized scene/simulator/RobotAPI, reset callback, control
profile, settle steps, byte budget and contract ref. It keeps `scene_job`'s trusted
factory, source pin and PRoot checks; it does not add a second physics owner. It
also returns a `close` callable that `scene_job` invokes after recording, so the
launched simulator is shut down before process exit instead of hanging in
interpreter shutdown.

### Episode gate

Runs in a separate process and trusts no producer file. It re-reads the store by
digest, re-runs the frozen Judge, checks the render manifest binding and re-derives
the HDF5 arrays bit-exactly. It writes a gate receipt with the subject episode
digest and exits 0 pass / 2 reject / 1 infrastructure error. Admission for this
fork's HDF5 cohorts remains unimplemented and is not claimed by the gate.

## Smoke task: block stack

The first acceptance task is the 47 mm cube stack already developed for the e2e run:
two cubes, G2 opening 0.072 m, approach from above, close on two side faces, lift,
transfer, release. The expert reads block positions from measured state and shifts
the plan by their offset, so it tolerates layout jitter.

Inputs committed under `examples/task/block-stack/`: `request.yaml`, a fallback
accepted `scene-layout.json`, the pinned expert, `labels.json`, control profile and
appearance variants. The green run exercises the full chain including
`scene_author`; the fallback layout is for debugging only.

The run records one dev episode, requires human confirmation of `labels.json`, builds
and freezes the Judge on that evidence, then records one acceptance episode with a
separate seed and evaluates it.

Acceptance requires every stage to complete, the Judge to return success, the render
manifest to bind the episode, the HDF5 export to succeed, and the independent gate
to pass. The same expert is used for dev and acceptance; the run proves the pipeline
and Judge path, not expert generalization.

## Robot extensibility

Adding xArm is a capability change, not a runner change. It adds a request
`robot` value and its camera list, the deployment robot package/profile/mount facts,
the task-capability declaration and, if present, the gripper source. The runner
stays robot-agnostic; its preflight rejects a robot whose facts are incomplete.

## Delivery plan

1. `docs/e2e-runner` — this note.
2. `feat/e2e-shared` — the four shared components and CPU tests.
3. `feat/e2e-runner` — the orchestrator, resume, manifest and approval handling.
4. `test/e2e-block-stack-verification` — example task inputs and the lab30 run record.

## Limits

- The lab30 GPU gate is nondeterministic near its probe thresholds; repeated runs
  are kept, not hidden.
- Live Judge generation depends on the deployment's Codex gateway and its relay.
- `scene_author` may choose different assets between runs; the request constrains
  block size and the example keeps an accepted layout for debugging.
- No training, admission certificate or real-ready claim is part of this runner.

## References

- [Request drafting](request-drafting.md)
- [Scene assembly](scene-assembly.md)
- [Request-derived task planning](request-task-plan.md)
- [Full-scene execution](scene-rollout.md)
- [Recorded Episode contract](recorded-episode.md)
- [Robot API auto-binding](robot-auto-binding.md)
- [B-line robot skills](b-robot-skills.md)
- [Episode HDF5 export](b-control-interfaces.md#8-hdf5-export-conventions)

Pending predecessor outputs propagate through declared `inputs` before preflight
and approval. A completed consumer whose inputs may be rewritten is checked too,
including transitive consumers. Unrelated completed stages and stages after
`--stop-after` remain excluded. This is conservative: if a predecessor writes the
same bytes, execution may still skip the consumer after rechecking its hashes.
Declare dependencies in `inputs`; undeclared imported files are not inferred.
