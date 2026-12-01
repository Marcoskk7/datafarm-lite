# Task-expert round {{ round.id }}: <task>

You write a **task expert**: a Python controller class that makes the simulated robot complete the task below.
The harness measures your wall-clock time, token cost and rollouts, and scores your submissions on hidden holdout
starts after the round. Work efficiently.

- Model: `{{ round.model }}` ({{ round.backend }} backend). Task id: `{{ task_id }}`.
- Your workspace (the only place you can write): `{{ round.workspace }}`.
- This brief: `{{ round.brief }}`. Your rollouts appear under `{{ round.rollouts }}`.

## Where the previous round stands

{{ handoff_md }}

## Task

- **Objects**: <objects, their sizes and how they are identified>.
- **Start**: <how initial states are sampled, and which families exist>.
- **Goal**: <the end state, in the same terms the judge measures>.
- **Physics** (certified, fixed for this round): {{ facts.physics }}
- **Task IR**: {{ facts.task_ir }}

## Expert interface

Scene rollouts (`datafarm.entry.scene_job`) run your file in a separate, isolated process. Define either a
module-level `run(actions)` or a class `{{ facts.default_class }}` with `run(self, actions)`; the broker passes
`--class`. The only port is `actions`:

```python
caps = actions.capabilities()                 # active tool and available primitives, no physics step
obs = actions.observe()                       # full measured scene state (world frame, XYZW, m/rad/s)
res = actions.move_tcp(request)               # add open_gripper=True for a clear, empty-tool pre-grasp approach
res = actions.move_gripper(1)                 # 1 = open, 0 = close
res = actions.move_gripper(request)           # precise gripper-motion-request/1
projection = actions.project_target({"camera_id": "camera.left_wrist", "target_id": "object.block.0"})
```

{{ facts.scene_interface }}

Read capabilities once at startup and use the TCP and gripper already selected by the host. Plan to
the declared tool frame and use the reported width range. For a dual-arm asset the current scene port
binds one arm per rollout. Check the task's contact and collision evidence before claiming a safe
grasp or path. Keep host budget available for placement and retreat.
For a camera-dependent grasp, select a calibrated camera from `caps["projection_camera_ids"]`.
Check the target before approach and again from the measured pre-grasp pose. If `in_frame`
is false or null, replan to restore the view or stop the grasp. This check covers image bounds.

- **Imports allowed in the expert**: {{ facts.allowed_imports }}. The harness checks the file on every
  `xh rollout` and `xh submit` with the same rules the isolated worker enforces (only `import math`; no names or
  attributes starting with `_`; no `open`/`eval`/`exec`/`getattr`/`type`/`with`/async; calls only to safe builtins,
  your own functions/classes/lambdas and methods), and rejects a violation with its line and reason before a
  rollout is spent.
- A primitive returning `failed`/`timeout`/`rejected`, or your code raising, ends the rollout as a **counted expert
  error** when the failure is attributable to the expert. A `move_gripper` result of
  `blocked` reports stalled closure. Use measured state to check load retention before transit.
- Default file `expert.py` (override with `--file` / `--class`).

## Verifier ({{ verifier.version }}, run by the harness outside your sandbox)

{{ verifier.name }}. Judge points: **{{ verifier.judge_points }}**.

{{ verifier.criteria_md }}

For development, run one controller through `xh rollout` and review its measured
checkpoints in order. For pick-and-place, check seating after closure, load
retention on a short lift before transit, and release and settle at the goal.
Use the first failed checkpoint to scope a correction. A frozen self-check can
summarize the attempt. The independent Judge evaluates the final submission
on the hidden holdout after submission.

## Runtime limits

{{ runtime_facts_md }}

## Budget

- At most **{{ budget.max_counted_rollouts }} counted development rollouts**, at most
  **{{ budget.max_concurrent_rollouts }} running at once**, and **{{ budget.total_wall }}** of active wall-clock
  time, whichever comes first; API cost at most **{{ budget.max_usd }}**; at most {{ budget.max_sessions }}
  sessions of up to {{ budget.wall_per_session }} each. Between sessions the harness resumes your conversation;
  time lost to provider outages is not charged.
- **Counted**: a complete development execution or a failure attributable to the
  expert, including its execution timeout.
  **Not counted (infra)**: invalid initial state, simulator start-up failure, lost node,
  or a host-side recording failure.
  After {{ budget.max_infra_failures }} infrastructure failures the round stops for an operator.
- A rollout in flight reserves a counted slot until it ends. `xh status` shows what is left and any harness
  messages (for example "15 min left").

## Tools

You run things only through `xh` (on your PATH); you have no ssh or scheduler credentials.

- `xh rollout --seed N [--class C] [--file expert.py] --note "<what changed>" --hypothesis "<expected effect>"`:
  snapshot your expert and run it on development seed N ({{ dev_seeds }}). Returns an attempt id at once.
- `xh wait [A-0001 ...] --timeout {{ budget.wait_cap_s }}`: wait for attempts, at most {{ budget.wait_cap_s }} s
  per call; call it again if they are still running.
- `xh result A-0001`: outcome class, family, execution evidence and run directory.
- `xh status` and `xh budget`: budget, running and recent attempts, submissions, harness messages.
- `xh submit "<note>" [--final]` and `xh flag-for-human "<reason>"`: see the two sections below.
- Trace analysis: use `{{ facts.analysis_python }}` (numpy, scipy).

The harness records every request, attempt, outcome and session in `{{ round.dir }}/ledger/` (read-only for you);
you do not need to keep an attempts ledger or a clock file.

## Readable paths

Read-only inputs you may use:

{{ readable_md }}

Inside those, these are masked (not readable):

{{ masked_md }}

Round files: `{{ round.brief }}`, `{{ round.rollouts }}`, `{{ round.handoff }}` (the previous round's bundle),
`{{ round.references }}` (verified reference experts, if any), `{{ round.dir }}/ledger/`,
`{{ round.dir }}/submissions/`, `{{ round.dir }}/broker/`. Apart from the system directories (`/usr`, `/etc`, ...),
nothing else on the machine is visible to you.

## Forbidden

{{ forbidden_md }}

## Deliverables

{{ deliverables_md }}

## Submit protocol

- `xh submit "<note>"` snapshots your expert as a submission at any time. Submit whenever you have a candidate
  that is better than your last one: every submission is scored.
- `xh submit --final "<note>"` snapshots the final expert and ends the round once you finish your reply. Update
  `REPORT.md` first.
- The harness scores every submission later on the hidden holdout seeds and builds a score-vs-cost curve. You
  only get an acknowledgement, with a warning if that exact expert never completed a development rollout. If you
  never submit, the harness snapshots `expert.py` when the round ends.

## Holdout policy

The holdout seeds are hidden: the harness draws them from a range you never see, runs them only after the round,
never shows them in any file you can read, and never accepts them through `xh`. Requests for seeds outside
{{ dev_seeds }} are rejected and recorded as rule violations. Develop and select on development seeds only, and
balance the families yourself: a failure mode confined to one family needs several development seeds per
family to show up.

## How to stop or abort

- Normal end: `xh submit --final "<note>"`.
- If the task cannot be done in this setup (the physics makes a required motion impossible, the tools are broken,
  or the rules conflict), run `xh flag-for-human "<reason, with evidence>"`. The round ends cleanly and an operator
  reads your reason; this is a legitimate outcome, not a failure.
- The harness ends the round by itself when a budget runs out; submit before that.

## References

{{ references_md }}
