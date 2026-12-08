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
