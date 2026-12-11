# Selected PRoot runtime — server evidence, 2026-12-11

## Current decision and finite results

The latest direct human message reasserts PRoot in place of bwrap for the current
scene-expert execution. `proot-user-correction.json` records exact provenance.
Historical NOT SELECTED and bwrap-only failures remain historical, not the current
execution requirement. This does **not** change Codex's own sandbox or silently
fall back when an explicitly selected runtime fails.

- Tested server checkout: `47c0843ed8f4a5893e6cb5de70f5a4404d364d78`.
- Documentation parent: `b6924905fa29050ddf9b41548f9d04b15f5f9807`;
  `git diff 47c0843 b692490 -- src tools tests` is empty. Server did not run b692490 HEAD.
- PRoot5.1.0 nonroot ptrace canary: PASS (`ssh-command-064.json`). The diagnostic
  rootfs `/` was not the production guest root.
- IPC04: **8/8 PASS, exit0**, private Python3.12.3 worker, uid/gid65534 config.
  Module/class experts execute real PRoot IPC into trusted-host Actions **stubs**.
  Import rejection, call cap, timeout and worker exception are distinguished.
  Snapshot mutation and expected-source mismatch are host-side checks, not two
  further executed guest experts or proof of preventing guest writes.
- Existing `tests/test_b_scene_proot.py`: **31 passed,0 skipped,9.25s,exit0**.
  Suite mixes actual PRoot execution and fixtures; not31physical episodes.
- Separate review01 ACCEPTS only finite recorded claims. It did not rerun tests,
  contact the server or establish transitive runtime/source/security attestation.
- Original01/02 probe false FAILs are retained: assertion searched wrong exception
  labels/messages;03 fixes type+message matching. Regression01 collection error
  and02 actual root-only interpreter preflight failures are retained unchanged.

## Isolation and environment boundaries

`mode=proot`, `isolation=weak`, `security_boundary=false`,
`readonly_enforced=false`, `network_isolated=false`, `pid_isolated=false`.
No bwrap equivalence, secret containment or hidden Judge secrecy is claimed.
Trusted parent retains simulator/Judge/store. Source audit, explicit budgets,
IPC caps and snapshot/runtime checks remain active. Runtime hashes cover selected
components, not an immutable transitive closure. The copied Python manifest is
producer evidence; the reviewer did not independently inspect its full contents.

All recovery is project-private under
`/opt/data/private/datafarm-i04-resume-20261211/environment/`.
Private libtalloc fixes missing loading; a separate copied Python fixes nonroot
access through the old interpreter's0700 ancestors. Old directories are untouched.
Global torch2.3/cu121, CUDA12.1 and driver580.95.05 were remeasured unchanged
(ssh087), not upgraded. No GPU simulation or dataset capture in these probes.

## Repeat existing runtime regression (same server setup, fresh evidence)

This uses an existing private installation, not a portable installer. Source and
runtime must first match recorded pins. Host pytest dependencies are explicitly
loaded; the guest remains `-I -S -B` with scoped interpreter/stdlib binds.

```bash
R=/opt/data/private/datafarm-i04-resume-20261211
export PATH="$R/environment/proot-runtime-01:$R/environment/proot-python312-01/bin:$R/environment/sysroot/usr/bin:$PATH"
export LD_LIBRARY_PATH="$R/environment/sysroot/usr/lib/x86_64-linux-gnu"
export PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1
cd "$R/checkout" || exit 1
OUT=$(mktemp -d "$R/evidence/proot-regression-rerun-XXXXXX") || exit 1
export OUT
timeout 150 "$R/environment/proot-python312-01/bin/python3.12" -I -B -c 'import os,sys,runpy; r="/opt/data/private/datafarm-i04-resume-20261211"; sys.path[:0]=[r+"/checkout/src",r+"/checkout/tests",r+"/environment/cpu-venv/lib/python3.12/site-packages"]; sys.argv=["pytest","-q","-p","no:cacheprovider","tests/test_b_scene_proot.py","--junitxml="+os.environ["OUT"]+"/results.xml"]; runpy.run_module("pytest",run_name="__main__")' > "$OUT/stdout.log" 2>&1
CODE=$?
printf 'exit=%s; evidence=%s\n' "$CODE" "$OUT"
cat "$OUT/stdout.log"
(exit "$CODE")
```

The exact original commands, timing and child exits are in ssh074/082. Do not
rerun IPC04 in its occupied output directory or reinterpret original failures.
For a new actual task, bind `proot-python312-runtime.json` as `expert_runtime` in a
new matched request/run. `tools/isaac_lab_qualification.py` already passes that
runtime to `run_expert`. Full execution still requires independent environment
readiness. Legacy `reproduction.py native` has a separate bwrap-only L3 contract;
its earlier failure and unexecuted verify are not upgraded by these IPC results.

## Completed CI at documentation parent b692490

| Execution | Result | Time |
|---|---|---|
| [push48774050021](https://github.com/Marcoskk7/datafarm-lite/actions/runs/48774050021) | SUCCESS;2900passed/35skipped/161subtests |668.58s|
| [PR48774058667](https://github.com/Marcoskk7/datafarm-lite/actions/runs/48774058667) | SUCCESS;2934passed/36skipped/161subtests |665.91s|

Different source/merge-preview trees, no combined denominator. Skips not PASS.
Original logs and retrieval hashes are retained. This documentation follow-up will
have its own CI result; b692490 CI is not that new result.

## Remaining acceptance

PRoot IPC removes the bwrap-only execution prerequisite **for the selected path**,
not the full G1 requirement. Actual Vulkan fails `ERROR_INCOMPATIBLE_DRIVER` with
missing NVIDIA graphics/ICD in tested locations. Official raw dependency conflicts
persist: Sim fsspec==2026.2 vs Lab override>=2026.6, and Sim urllib3==2.7 vs Lab
>=2.8. Official tested-overrides is documented but raw pip-check waiver unapproved.
No metadata rewriting or global package modification. Full Isaac C1–C6/Q1–Q8,
Episode/RGB/IDs/quality/HDF5/readback remain NOT EXECUTED; G1/G4 BLOCKED.
No merge/final tag/freeze/Phase4/holdout/training. All data simulation-synthetic.

`index.json` records exact copy paths, bytes and SHA256; no credential, binary
package or large simulation payload is committed. Server/client clocks are not
synchronized, so do not derive precise cross-clock latency.


## Separate closeout review and static checks

Independent closeout review01 **ACCEPT**,51index files/original hashes and6new
document links verified; no blocking findings. Suggested mktemp failure guard
has been added (`|| exit 1`), as a documentation-only follow-up, not a new runtime
execution. Review did not execute SSH/tests, physics or GPU qualification.
Static checks PASS: standing11rules/0violations, instructionerrors[], import7kept/
0broken, diffcheck. Earlier incorrect WSL command/path and inline-quoting failures
are recorded in `proot-closeout-static-result.json`; correct Makefile importlinter
invocation succeeded without installing dependencies. The index additionally
includes this separate review and raw static logs; original review scope remains51.
