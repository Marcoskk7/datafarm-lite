# Native action replay (Phase3)

`src/datafarm/entry/native_action_replay.py` is an **action-driven** replay
entry. It does not call or replace `tools/render_native_mujoco.py` state
playback, render images, run an expert, or confer Judge/task acceptance.

## Entry and evidence

```python
from datafarm.entry.native_action_replay import replay_native_episode

report, report_ref = replay_native_episode(
    native_scene_rollout_config, episode_ref, explicit_unit_tolerances,
    seed=scene_seed, verifier_id="reviewer.native-replay",
)
```

The config is the existing `native_scene_rollout.factory` config, including its
seed-bound independent scene check, prepared work/store, layout, native runtime
config, task/contract refs and expert snapshot. This entry does not invent a
scene or silently select another seed. `episode_ref` must reference immutable
Episode IR. Tolerances must contain every key required by
`datafarm.expert.replay.validate_tolerances`; none are inferred or widened.

The entry loads fresh resources using that factory, then checks Episode setup
against loaded scene/node/asset order, runtime/control/initialization profile,
migrated asset manifests and assembly evidence, robot URDF/binding, public
contract and task/request lineage. The recording source fingerprint inventory
must exactly match the current native recorder inventory. Arbitrary Episode
module names are not imported. Deployment input hashes and the actual compiled
MuJoCo model fingerprint are checked again before owned replay and after it.
Package bytes are rechecked through the existing factory. Loading failures before the trusted Episode/store is available raise before physics. After the Episode/store is loaded, host-initialization failures also produce an immutable error report. Verifier/preflight/runtime errors retain their reasons in `native_diagnostics.failures`.

The resulting `action-replay-report` is a new immutable content-addressed
artifact in the same store, binding `episode_ref` and verifier source hashes.
The source Episode is not edited. `verify_native_action_replay` delegates all
sampled-state comparison to **`expert.replay.verify_action_replay`**, including
full joint/link/root/velocity/TCP/gripper coverage and explicit tolerances.

## Independent physics host

`NativeActionReplayHost` owns a fresh NativeScene data/clock and holds its lock
for the entire replay, including restoration. It is one-shot and thread-owned.
It refuses used, unhealthy or busy hosts; no automatic retry follows an unknown
write, step or measurement outcome. Independent resources/ownership are software
boundaries, **not an independent reviewer execution or security sandbox**.

Only the initial measured state is restored:

- `mj_resetData` once; scalar robot and passive articulation q/qvel copied once;
- world-level free root position/quaternion and velocity restored once;
- world angular velocity transformed to MuJoCo's body-local free angular qvel;
- fixed roots are not moved; initial pose mismatch fails state comparison;
- unrepresented free/ball/internal joints fail closed;
- control clock zero corresponds to the configured post-settle absolute time;
- initial actuator targets come from the source-bound configured reset targets.

Every action must contain **all actual native position-drive inputs**, including
held drives. Requested goals are ignored. The existing NativeScene binding and
`set_targets` enforce authored/mimic limits and reject passive joints. Nothing
clips targets, expands limits or converts mimic followers into drives. Exact
ctrl readback must equal recorded `applied_joint_targets` before stepping.
The host calls the existing `_advance` (eight MuJoCo substeps plus forward and
health check), verifies the actual data clock, and independently measures each
state. It never writes the source state on subsequent frames. Mutating a recorded
applied target is tested to produce divergence, not state playback.

## Contacts and unknowns

`contact_diagnostics` preserves original and replay cycle-end contact samples,
different sample steps, and sampled first-contact timing deltas for each body
pair. Available-empty and unavailable/truncated evidence remain distinct. These
are diagnostics, not a contact gate: `contact_replay` stays **unverified**. Within
cycle timing, forces/normals, solver warmstart/hidden state, bitwise replay,
rendering and real-world readiness are not established. In particular Episode
states do not contain full MuJoCo integration/activation/plugin state, and
`hidden_solver_restore` is explicitly **unknown**. Restore does not recapture a
settling trajectory or claim complete solver restoration.

## Tests and limits

`tests/test_native_action_replay.py` has SDK-independent port fixtures plus real
MuJoCo 3.12.0 minimal-model tests. The latter compile and step an actuated robot
with mimic follower, a passive drawer, a rotated moving free body and a contact
case. They cover initial-only restore, all-state comparison, changed-action
negative control, unknown step failure/no retry, source/runtime/model mismatch,
thread/clock ownership, complete inputs, exact readback and immutable report
persistence. The minimal models use fixture task/assembly schema ports and are
reported as **software_fixture**, never source-bound task physical acceptance.

Run without installing into the existing environment:

```bash
export PYTHONPATH="$NEW_WORKTREE/src:$NEW_WORKTREE/tests"
export PYTHONDONTWRITEBYTECODE=1
"/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase2-reproduction/environments/native-final-clean/bin/python" \
  -m pytest -q -p no:cacheprovider tests/test_native_action_replay.py
```

No real production Episode was available to this branch task. The factory's
full source-bound runtime path still needs a separate real Episode run and
independent review execution. No Gateway, Phase2, public export or CLI routing
was changed. No commit is made by this task.
