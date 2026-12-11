# Phase3 Iteration02 — Control and Data Reliability

Source baseline: `eb1daff4cc80088748fb6aeec04bf921baebee0a`. Original branch has been pushed without rewriting history. New isolated worktree/branch: `feat/phase3-control-and-capture-fix`.

## Fixed scope and acceptance

Only control reliability, Judge execution-result semantics and terminal image capture are changed. AIRBOT G2,47mm block, asset models, task relations, solver parameters and robot limits stay fixed. Only public Dev seeds debug18109,validation14970,verification17795 are used. The original five Holdout attempts and0/5 result are preserved; no new Holdout, wrist-occlusion fix, contact replay study, Isaac/PRoot redesign or sim2real work is authorized by this iteration.

## Ordered execution

1. Pin original source/report/data hashes and remote backup; create separate worktree and output workspace.
2. Trace frozen CaP inputs through RobotAPI, reference generator, joint targets, measured MuJoCo response and speed-result handling. Check units/dt and classify command overspeed versus execution overshoot versus missing evidence.
3. Implement the root-cause control correction without changing limits/physics/safety; test low/near/equal/over-limit boundaries and diagnostics.
4. Implement compatible PASS/FAIL/ERROR/INVALID Judge semantics with independent eight-case fixtures, source-bound evidence and a separately frozen version; preserve Judge04.
5. Add terminal-event-driven true camera capture, wait/flush protocol, monotonic source timestamps and HDF5 bindings; test normal/early/error/adjacent-terminal/delay/pending-write cases.
6. Run experimentA with unchanged first-round CaP, then separately experimentB with real Gateway-generated CaP. Different run IDs; all failures retained; no unvalidated large physics sweep.
7. Independent HDF5/raw source QC and ground-truth task review; report task execution NOT PASSED if no complete grasp/lift/transfer evidence.
8. Deliver eight reports, full diff/tests/API/Run/Episode/H5/QC artifacts and first-to-second-round comparison; commit and push this branch. Do not create a PR or merge main.

## Evidence and checkpoints

Large artifacts remain under the E-drive runtime `phase3-native-research/iteration-02-control-capture/{runs,episodes,hdf5,reports,manifests,logs}`. Credentials/venvs/cache/large artifacts never enter Git. Each pass needs executed evidence. Capture/physical/Judge/software gates are independent. New source pins require affected scene checks. Original capture sources and data never change.

## Initial observed evidence

Frozen CaP requests angular0.7rad/s and linear0.07m/s, within profile1.5rad/s/.15m/s. The measured cycle118 angular speed0.771733rad/s violates the requested envelope, while measured linear0.041855m/s does not. This is not evidence that the input exceeded host limits. Source uses a moving Cartesian reference and independently rate-limited position-actuator targets, then tests achieved displacement; their dynamic coupling must be measured before assigning blame.