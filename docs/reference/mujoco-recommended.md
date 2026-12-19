# Recommended MuJoCo settings: AIRBOT engineering validation

## Scope
Use this explicit profile for new captures in this task window. Preserve existing runs, main and frozen Phase4. MuJoCo and Isaac Lab remain equal optional physics backends; rendering remains independent. This is a measured AIRBOT starting point, not a universal robot/task guarantee.

Merge configs/sim/mujoco-recommended.json into the existing native config. Set control_profile.dt_s to 0.02 as well. Changing only model timestep is invalid.

| Field | Recommended / compiled value |
|---|---|
| physics_dt_s | 0.002 s (500 Hz) |
| control_dt_s | 0.02 s (50 Hz) |
| substeps | 10 explicit physics integration steps per control command |
| integrator | implicitfast, existing native builder |
| cone | elliptic, existing native builder |
| impratio | 10 |
| noslip_iterations | 0, reference default; retain historical NoSlip=5 controls |
| solver | Newton, MuJoCo 3.12 default; verify after compile |
| iterations / ls_iterations | 100 / 50, verify after compile |
| tolerance / noslip_tolerance | 1e-8 / 1e-6, verify after compile |
| gravity | [0,0,-9.81] m/s^2 |

Substeps means explicit outer mj_step calls per control update, NOT a solver-internal subdivision option. Observation and rendering clocks must be recorded separately. Video frame rate is not physics frequency.

Recompute budgets and settling counts in seconds: 180 s Episode = 9000 controls; 30 s gripper = 1500 controls; 120 s motion wall; 900 s Episode wall. End immediately when convergence is achieved. New task configurations use reference_speed_fraction=1.0 rather than a fixed reduction. Artificial speed checks are record-only. Keep original model position, drive-force, collision and numerical protections, physical convergence and task criteria. Do not alter mass, friction or thresholds for success.

## Source and measured evidence
Reference: https://github.com/Marcoskk7/robotics-antigravity-plugin at eea9e74dd931da78ca5736e274e8647d8a196aff.
Paths: assets/airbot_play_g2 and plugins/foundry/skills/airbot-play-g2. Apache-2.0; retain upstream LICENSE, NOTICE and file hashes when copying assets. Robot MJCF raw SHA256: e320b8e663ce2bb844ebae56f304a5feb559d4c38344cd928e3991f53e149975. All 80 transferred files / 34 meshes verified against the pinned Git tree, with text CRLF/LF normalization separately recorded.

Remote current50mm100g-20261218T161252Z:
- Native scheduled control: 1030 controls, 10300 physics steps, 20.6 s simulation, 9.96196 s wall.
- Current 50 mm / 0.1 kg object; original mass/friction preserved.
- Independently checked every physical step: retained bottom clearance 30.095 mm at 8.566 s; main 25 mm transport progress only at 10.338 s.
- Maximum retention drift 1.70933 mm; penetration 0.89110 mm.
- Independent engineering physical-chain PASS for grasp, lift-before-transport, retained carry, release and supported stable tail.

foundry-same-scene-lite-control-v1:
- Identical scene bytes; minimal run-local mapping reused Lite NativeScene/TCPMotionService.
- 2012 controls, 20120 physics steps, 40.24 s simulation, 67.28133 s wall.
- Independent engineering physical-chain PASS; center retention 3.33333 mm, root retention 3.36195 mm.
- Native quintic IK scheduling differs from Lite synchronous convergence scheduling. These are not a single-variable performance comparison.

Evidence root: /opt/data/private/phase3-autonomous-20261218-2000/reference-airbot-eea9e74-v1/ . Retain native-validation, lite-validation and independent-review. Host-local paths are evidence locations, not portable installation requirements.

## Explicit remaining boundaries
- Model, collision geometry, actuation, mimic, TCP and reset all differ from historical Lite. Improvement cannot be attributed to timestep alone.
- Original single-arm model enables only three G2 collision geometries. Arm-body collisions are disabled; full-arm collision safety is UNKNOWN.
- No numeric runtime penetration acceptance threshold was recovered. Preserve raw depths; full safety acceptance remains UNKNOWN, without trajectory-fitted thresholds.
- Gripper actuator control range [0,0.072] and each finger joint range [0,0.0366] do not equal actual aperture. Measure net clearance using collision mesh geometry.
- Set consistent qpos/qvel/ctrl only at fresh reset. During formal execution apply ctrl, never directly write object/joint states.
- Engineering review is not original FYP autonomous generation success, formal Judge freeze or strict training admission.
- Keep every failed initialization, physical failure, script snapshot and repair diff.

## Publication and reproduction
Publish only this bounded change on a separate branch based on actual remote main b0ea04ca1ab87514cecf2dac58b0e6669a71a072. Do not include historical Phase3 rollback or frozen Phase4 changes. New runtime configurations require fresh same-backend scene checks; old runtime signatures are not acceptance evidence for new settings. Use existing scene assembly/check and native rollout or scene_job entries, binding code, config, assets, initial state, strategy, raw trace and actual command hashes.

## Server software regression and four new layouts

Publication candidate based on remote main, with only this recommended-clock patch.
Server command: PYTHONPATH=<publish-worktree>/src taskset -c 4 /opt/data/private/datafarm-lite/venv/bin/python -m pytest -q tests/test_native_runtime_physics.py tests/test_native_control_governor.py tests/test_native_gripper_width_governor.py
Actual result: 64 passed in 2.59 s. This is a targeted suite, not full regression or physical task certification.
Initial publication run: 63 passed, 1 failed (test imported a helper absent from actual remote main). Fixed by self-contained recorder fixture; original failure preserved.
Test log SHA256: 0bcd46b25f96ddedbd8fa1d552df0800460727b6326da6ca287194fea7cd2b97

The four pre-registered new layouts change object XY only, with one fresh-reset attempt per layout, fixed 50 mm / 0.1 kg object, identical strategy/source and physics profile.
| Layout | Initial XY (m) | Simulation s | Wall s | Independent physical chain | Full safety | Video |
|---|---|---:|---:|---|---|---|
| east | [0.125, -0.07] | 20.6 | 10.33 | PASS | UNKNOWN | 619 frames, 80 mm near clip, decode PASS |
| west | [0.075, -0.07] | 20.6 | 10.512 | PASS | UNKNOWN | 619 frames, 80 mm near clip, decode PASS |
| north | [0.1, -0.045] | 20.6 | 10.778 | PASS | UNKNOWN | 619 frames, 80 mm near clip, decode PASS |
| south | [0.1, -0.095] | 20.6 | 10.116 | PASS | UNKNOWN | 619 frames, 80 mm near clip, decode PASS |

These four engineering demonstrations are distinct actual trajectories, not old failed re-renders. Video playback uses nearest actual 50 Hz state at 30 fps, without interpolation or physics stepping. Formal Judge freeze and strict training admission remain ungranted.
