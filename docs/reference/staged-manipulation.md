# B-line staged manipulation

Use the standard scene job to execute one task controller in Isaac Lab 3.0.
The developer selects the stage and the candidate. The controller uses measured
state, TCP position targets and gripper opening targets. Keep stage-specific
targets and tolerances with the task specification. The independent Judge runs
on the final submission.

The expert broker exposes `observe_with_budget()` as an alternative to
`observe()`. It returns the same scene state under `state` and the broker's
remaining wall time under `remaining_wall_s`. Both observations count as one
call and share the same recorded state. Use the wall-time reading to reserve
time for recovery. Primitive time limits and host cancellation still apply.

| Checkpoint | Evidence | When the checkpoint fails |
|---|---|---|
| Approach and seat | Commanded vs. measured TCP, support height, jaw closing axis, finger-pad clearance | Re-observe and correct pose before closure |
| After closure | Measured jaw width against the empty-close calibration, contact identity and both fingers | Confirm stable support before opening and repositioning |
| Short lift | Source-support separation over consecutive measured cycles, object rise, object pose relative to TCP and finger contact | Stop before travel. Distinguish failure to lift, recontact and relative drift. Open or reseat only with confirmed support and a checked path |
| Transit | Retention and path clearance at the next checkpoint | Stop travel if retention fails and assess a supported recovery |
| Release and settle | Robot disengagement, intended support and low motion after release | Save the failed window and review physical completion |

The [DeepMind staged iteration guide](https://github.com/google-deepmind/robotics-antigravity-plugin/blob/0f640d8/plugins/robotics/skills/iteration/SKILL.md)
and [pick-and-place guide](https://github.com/google-deepmind/robotics-antigravity-plugin/blob/0f640d8/plugins/robotics/skills/pick-and-place/SKILL.md)
separate closure verification from lift verification. For this simulation, use
finger evidence at closure and measured object motion at lift. A relative pose
change measures motion between the TCP and the object. Contact geometry and
synchronized force evidence help distinguish sliding, rotation and compliance.

## Read one recorded lift window

Select the measured interval from the primitive trace. Supply the logical
target, robot and support IDs and the two exact finger body labels. Accepts a
sealed Episode JSON document or the local diagnostic state JSONL.

```sh
python tools/inspect_grasp_lift.py TRACE --target object.block.0 \
  --support object.table --start 4456 --end 4705 --robot-id robot.airbot \
  --finger-body left_g2_left_link --finger-body left_g2_right_link \
  --min-lift-m 0.003 --max-drift-m 0.006 --min-clear-steps 12
```

Distances are in metres. At 120 Hz, twelve cycles represent a 0.1 s
confirmation window. These are diagnostic parameters for this stack example.
A non-positive signed contact distance means geometric touch in the sampled
cycle. Missing coverage yields unknown. The report also compares object motion in each recorded finger body frame.
It reports sample coverage alongside endpoint and maximum drift. Use
`--max-tilt-deg` with the task's upright criterion to locate when the object's
up axis first exceeds the allowed angle from world +Z.
The report retains the first sustained
separation, first recontact, first relative drift excess and jaw width range.
The evidence has cycle-end sampling and geometric touch alone gives no
constraint force measurement.

The object displacement fields use the recorded entity origin. When the model
provides a center-of-mass offset in the entity frame, pass
`--object-com-local-m X Y Z` to compare center-of-mass rise and TCP-relative
translation alongside origin-based measurements. For a block whose origin lies
on its bottom face, rotation alone changes the origin-to-center vector in world
coordinates. The optional diagnostics retain the existing checkpoint criteria.
Use `--max-vertical-follow-deficit-m` to locate the first control step at which
cumulative TCP rise exceeds object rise by the specified distance. The report
also gives the peak deficit and the observed support and bilateral contact state
at the first crossing. The selected window defines the displacement reference.

## Interpreting the first-lift cases

- 009 confirms geometric separation at step 4477 and shows no recontact
  through step 4705. Final lift is 2.79 mm and maximum relative translation
  is 3.82 mm. It fails the 3 mm lift checkpoint.
- 010 confirms geometric separation at step 4539 and recontacts the table at
  step 4557. Final lift is 0.47 mm and relative translation reaches 6.24 mm.
- Both windows retain bilateral geometric contact. Each finger rises about
  6.55 mm in both windows. The object's displacement along the finger-local X
  axis is about 3.76 mm in 009 and 6.06 mm in 010. This locates the lost motion
  relative to both fingers even while their reported contacts remain active.
- The 010 speed-only change
  worsened the result. Prioritize testing the initial seating geometry. Use
  the same scene and baseline speed and vary one supported grasp-height
  offset after checking pad clearance. Compare recontact, attained lift
  and relative drift at matching checkpoints.
- Force snapshots near these events show varying left/right contributions on
  the block. They are sparse, last-substep readings. Attribution to friction,
  finger-pad geometry or compliance requires more synchronized evidence.
