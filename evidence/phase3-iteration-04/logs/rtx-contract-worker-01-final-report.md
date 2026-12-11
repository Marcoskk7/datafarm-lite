# RTX qualification contract — bounded worker repair

## Scope and implementation

Only repository write: `tests/test_isaac_qualification_contract.py`. No commit, src/tools/other tests/docs/evidence edits, package installation or GPU launch. Parent/main-agent edits were not changed.

Ten fixture-dependent functions (28 parametrized cases) run their original test bodies in fresh isolated Python interpreters. No deleting/reloading native USD, no production guard changes, no skip or swallowed error. Child entry is PID/node-bound via an explicit pytest plugin; each child must produce exactly one matching JUnit case with zero errors/failures/skips. A 120s timeout fails without retry. Parent USD modules and native library mappings must remain unchanged. Foreign-pxr and loaded-library negative controls, wrong sources, readiness, single-child/no-respawn and timeout behavior remain asserted.

Child-only environment removes PYTEST_ADDOPTS and disables third-party pytest autoload. Explicit UTF-8 decoding/persistence is used. Production `reject_foreign_usd` remains read-only and unchanged.

## Actual results (do not add overlapping counts)

| Execution | Result | Time |
| --- | --- | --- |
| Before, collision_mass_frame + qualification_contract | 17 failed / 88 passed | 9.75s |
| Intermediate repair, same order | 105 passed | 57.84s |
| Final repair, same order | 105 passed / 0 failures / 0 skips | 57.79s |
| Final repair, qualification_contract alone | 101 passed / 0 failures / 0 skips | 54.72s |

Final test SHA-256: `f6807c2a15e29331daa3579136e24ace1b2b0223311be67baeaaaf5cd5657a9c`

Unchanged production runner SHA-256: `2fb5beea61f5c3ecfb5c9697b08f15caa7a534a707fe1f5b7315c2961c44c265`

Test execution copy: `/home/ubuntu/datafarm-i04-rtx-contract-worker-01` (verified ext4). Original mirror preserved: `/home/ubuntu/datafarm-i04-regression-1e83fde-exact`. Its actual Git HEAD was `08a3bc77081b04bb5e9338f907e9a5468bd4bf00`; directory label is not a source-commit assertion. All src/tools and other test-file hashes matched the mirror. Current Windows HEAD: `9665d68d9c339641ec188d1dafaa4bb904ee7384`.

## Reproduction

Use `runtime/rtx-contract-worker-01-final.sh` under this run directory. It copies only the named test into the dedicated worker copy, hashes it and the production runner, and executes the two requested commands with the existing native Python and MUJOCO_GL=egl. Original baseline command is preserved in `runtime/rtx-contract-worker-01-baseline.sh`. Logs/XML: `logs/rtx-contract-worker-01-{before,after-order,final-order,final-contract}.{log,xml}`.

Main agent next: review/commit this single-file patch, then full suite on a new byte-exact committed ext4 snapshot. This worker did not run full suite and does not claim full-suite or Isaac/GPU acceptance. Preserve original 17 failures.