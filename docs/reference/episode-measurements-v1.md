# Judge observation transport v1 — diagnostic capability

The optional `episode-measurements/1` envelope is embedded in a newly recorded
`measured-scene-episode/1`; legacy Episodes remain unchanged. Its digest excludes
only that envelope to avoid circular hashing; source refs and the original trace
are bound separately. Judge projection preserves the envelope and validates its
trace digest. Hashes are integrity checks, not independent attestation.

The trusted caller supplies `measurement_capture` to `record_scene_episode`.
`NewtonMeasurementCapture` supports eager Newton/MJWarp with decimation=1 only.
It temporarily wraps the manager solver-step port within the existing exclusive
control cycle, restores it on exceptions, and resolves the active manager/solver
each cycle. CUDA graph mode is explicitly unavailable: a Python callback during
capture is not an online callback during graph replay. Do not disable graphs in
an existing paired experiment; use a new diagnostic execution configuration.

Captured channels include raw solver q/qd with distinct q/qd address maps,
body COM transformed from solver output, actual contact buffer with overflow
coverage, compiled mesh/box vertices and composed USD mesh topology at reset.
Unsupported geometry stays unavailable. Contacts and compiled geometry poses
come from the collision buffer: they are NOT certified post-integration poses.
Source topology currently has no live world transform. Thus this interface does
NOT yet establish full containment, support, signed mesh gaps, or full source
geometry coverage. Never turn these missing capabilities into task success.

A failed/timeout Episode remains rejected by the normal Judge execution-status
entry. A direct diagnostic worker can measure data dependency without certifying
task success; label such bypass explicitly and never issue production admission.
Task-specific thresholds and generated Judge programs remain run products.

CPU tests are software fixtures; real WSL diagnostic and independent review
receipts live under the user-selected E-drive run workspace. This is simulation
synthetic data, not real-ready.

## Continuing implementation (not yet qualified)

`run_source(..., diagnose_execution=True)` now runs the same bounded audited
Judge worker for failed/error/timeout executions. Its nested
`judge-execution-diagnostics/1` metrics retain the original execution error,
`success=null`, and `task_acceptance=false`; defaults are unchanged. Invalid
inputs are still refused before worker execution.

The next capture implementation recomposes compiled geom-local transforms
with actual post-solver Newton body poses and projects composed USD meshes
using body-relative USD transforms. These are separate from collision-buffer
contact timing. Robot USD source mesh coverage is still unavailable in the
observed scene, and ground plane geometry is unsupported. Full support/gap/
containment capability remains incomplete. attempt007 predates a correction
to the USD body-relative mapping and cannot qualify that correction.

## Source geometry and relation work in progress

`backend_source_geometry` records Newton's retained imported mesh/box sources,
including robot mesh boundary, topology, scale and current body transforms.
It is distinct from composed USD source meshes and MJWarp's cooked geometry;
it is not a claim of unmodified original visual assets. Unsupported types keep
explicit unavailable entries. `geometry_samples` uses clock-bound indices into
immutable `hard_substeps` instead of duplicating full geometry arrays.

`judge.geometry_relations` supplies complete-vertex halfspace containment and
signed plane gap/COM support-patch relations, with no task-specific threshold.
Planes must be derived and bound in task products; a cabinet solid AABB is not a
receptacle cavity. Geometric support is not contact-force/stability evidence.
These routines currently have software controls, not full Agent-Judge task
integration. Source/cooked coordinate interpretation still needs qualification.

## Independent review fixes and qualification status

Adverse diagnostic worker failures now preserve the authoritative execution
reason and nest an unavailable diagnostic receipt. Negative compiled mapping
indices fail closed rather than selecting the final Python shape. USD body
scale/shear is retained as the affine residual after a rigid SVD body frame is
removed; equivalence to a physics-rebased importer body frame still requires
numerical qualification. Pose metadata states recomposition, not independent
verification. actual010 includes backend module hashes/version records and
new observations; it does not prove full source authoring fidelity or task
success. Node coverage now means all retained shapes of that node supported,
not merely at least one shape present (new capture needed for changed labels).

## Current capture and integration

Each solver sample now records actual `joint_type_codes` and the installed
Newton enum semantics, in addition to q/qd address maps. The task-owned Judge
may use an exact label/type mapping derived from this source-bound channel;
free/ball/D6 joints must not be treated as scalar hinge limits.

Agent-authored diagnostic Judge run artifacts retain the initial incorrect
clock-field lookup and its corrected replacement. Corrected normal-entry
actual010 reports complete ordered clocks, without changing task failure.
This is generated Judge capability testing, not a production freeze. Full
geometry support/cavity relation integration and independent data-use audit
remain required; generic halfspace fixtures alone are not that evidence.

## Opt-in compiled pose comparison

`NewtonMeasurementCapture(..., verify_geometry_pose=True)` adds an
`independent_pose_comparison` inside each sampled cooked-geometry channel.
It copies single-world post-step MJWarp qpos into a fresh CPU `MjData` and calls
`mj_kinematics`, not `mj_step`. Live solver buffers and physics are unchanged.
The channel records per-geom position/rotation-matrix residuals, qpos hash,
maximum residuals and explicit no-threshold semantics. Multiple worlds or
nonfinite qpos are rejected. This is an independent computational path for
compiled pose diagnostics, not a certificate of original mesh fidelity,
collision safety, force support, or task success. The optional check defaults
to disabled; enabling it is a distinct capture configuration and needs new
Episodes, never backfilled historical samples.
