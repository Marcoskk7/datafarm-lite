# Iteration03 CI dependency failure and minimal repair 19

Original push commit2dcc56f, run48520434770/job149061451059: **27failed/2218passed/85skipped/161subtestspassed in500.73s**, exit1. All27failures in tests/test_native_gripper_width_governor.py are ModuleNotFoundError:mujoco. CI installed .[dev,workflow] but omitted the native dependency required by this new regression suite. Do not weaken production gates or skip these tests. Local WSL native environment already has3.12.0.

Minimal repair c01090ba95470bb58da77d2e11fe3159cf1eb582: CI install explicitly adds mujoco==3.12.0; adds fail-closed exact version import check before all tests. No full extra asset-conversion stack installed and no production/speed/physics/limits/action change. YAML parse, required install/version step and actual WSL mujoco.__version__=3.12.0 checked. gitdiff--check passed. Ordinarypush succeeded, remoteSHA matches. No PR/main/Iteration01/02 changes.

New CI48522582840 at this write is in_progress; **not full CI pass yet**. NativefullCPU18 source627288a stillrunning, 59%, latestcompleted test_pi_phase_is_priced_from_session_files_and_recorded; no assertion failures recorded so far. Later commits are reports and CI only, not src/test modules. WSL cross-disk9P I/O caused long preparing source snapshots; processobserved D/p9_client_rpc, noAPI/physicsorrealHoldout. Original timeout1800s unchanged; don't repeat oldrun. OldglobalOOM and priorSIGTERM remain separatelydocumented.

Actual log: logs/iteration03-ci-job-149061451059.log (captured from gh run view --log after completedremotejob). OriginalCI07fixtures error fixedaca94a5; currentCI failure is a differentmissingdependency, no claimallCIgreen.

All outputs simulation synthetic. Source/currentscope physicalchain3/3 INITIALSUCCESS, speeddeferred, visualunverified. The CI repair is environment/dependency integrity, not new CaP optimization.


## Final follow-up20 (append-only)

NewCI48522582840 completed/success for `c01090ba95470bb58da77d2e11fe3159cf1eb582`:2295passed/35skipped/161subtestspassed;lint/audit passed. CPU18 ended INCOMPLETE_TIMEOUT, not fullPASS. Earlier pending/running text above is historical. See iteration03-ci-final-20.md and full-cpu-timeout-review-18.md.
