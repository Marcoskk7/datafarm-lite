# Host B independent recovery and Live API integration — 2026-12-09

**Cross-server frozen Native05 reproduction: BLOCKED.** No new Host B production Episode, Judge result, playback or HDF5 was produced. Do not import Host A PASS into Host B. All episode artifacts are **simulation synthetic, not real-ready**. This report is a bounded recovery outcome, not Phase 3 work.

## Source and provenance

- Frozen executed source: `b7e5d3d37467ee36a551a5c3282157df18548d21`, clean detached checkout, independent `.git`, fsck passed.
- Latest remote main: `67a2753cb7760c5e216d1bbb5e5a10342c012557` (PR #57 merge). Integration preserves the twelve Phase 2 commits through `1d8773034ba1f44518160be34ccd3f466c703509`; Phase 1 public audit added in `deb35e7f074752668f1b26cff37fbae1795e670c`.
- The local full software suite was bound to **deb35e7f074752668f1b26cff37fbae1795e670c**: 1824 passed, 12 skipped, 161 subtests passed, 468.84s; make test/lint/audit exit0; 11 rules no violations, 7 import contracts kept, instruction audit errors[]. This later Host B report changes docs only. New GitHub CI remains unverified; merged PR #57 had red historical CI.
- Exact archived metadata and raw-file SHA256 are in [evidence-index.json](evidence-index.json). Raw evidence, resources, private Judge, model messages and media are deliberately outside Git. Snapshot archive is 69,823 bytes, SHA256 `dd7c325167848a3e2edc6e3bf807f5367dedb9d598c884229f65631a4ed30500`.

## Hardware and environment

| Item | Actual result | Qualification |
|---|---|---|
| OS/kernel | Ubuntu22.04.3, Linux5.4.0-100 x86_64 | Docker/Kubernetes container, not fresh bare metal |
| CPU | dual Xeon Gold6530, 128 visible threads | cgroup quota **31.8CPU**, not 128 dedicated cores |
| RAM |503GiB visible, about480GiB available | container memory limit **59.94GiB**; no swap |
| GPU/driver | RTX5090,32607MiB,580.95.05 | GPU enumerates normally; original driver unchanged |
| CUDA | nvcc12.1.105; nvidia-smi max driver API13.0 | Toolkit and driver maximum are different |
| Original PyTorch | CondaPython3.10.14, torch2.3.0/CUDA12.1 | cuda available but sm_120 incompatibility warning; unchanged, NOT qualified for5090 tensor workloads |
| New environments | Python3.12.3 Core44packages /Native54packages; MuJoCo3.12.0 | exact new installs +pipcheck0; repeat reused:true |
| Storage | rootoverlay879GiB/460GiBfree; privateNFS116TiB/93TiBfree shared totals | quota and lifecycle not proven; visible14.6TiB block device not mounted in container |
| Tools | git2.34.1, ffmpeg/ffprobe4.4.2, bwrap0.6.1, Mesa EGL/OpenGL | ordinary installs completed; initial timed-out install preserved |

Python/NumPy/Pillow/h5py/OpenCV/PyArrow/Pydantic versions are in private `evidence/native-inventory.json`. NFS `projectcommon` and `/opt/startup` are read-only; private NFS is writable. `/root`, `/workspace`, `/tmp` use ephemeral overlay. `/opt/data` itself is overlay: only its mounted children provide NFS. Do not assume instance destruction or reboot preserves any path. GitHub/PyPI DNS and HTTPS200 were actually tested; no HTTP(S) proxy configured.

## Recovery and production matrix

| Stage | Result | Actual evidence and limit |
|---|---|---|
| Source recovery | PASS | complete independent Git recovery; frozen b7 clean |
| Core/Native install | PASS | first online attempts timeout900 retained; new exact-lock wheelhouse install completed; repeat from base interpreter reused:true |
| Resource closure | PASS |340files/73,090,835bytes, manifest `bb10870458c382cc23c71b87dc9aa1144af9b9feca7c3b39ef86af130c7be64b` |
| Restore on private NFS | FAIL |atomic no-replace directory publish Errno22; destination absent, staging retained; fail-closed correct |
| Restore on overlay | PASS |new destination; no frozen IR changes |
| Fresh prepare/migration | PARTIAL / FAIL |actual new prepare created3AssetRecords; block/table migrationready; robot migration refuses unchanged frozen recipe `source_sha256` binding after newAssetRecord identity; exit1, originals intact |
| Scene plan/check | PASS |actual same-backend plan0.766s/check1.430s; Graph `906e5f378649db9121194c7f45db437aac2cc6ea5b31b739ed58784d579f0412` matches frozen; drift1.006mm, max penetration3e-6m, forbidden0 |
| Minimal EGL | VERIFIED tiny RGB |MuJoCo3.12.0, one tiny step and32x32x3 rendering exit0; vendor/device separately qualified, not RTX or full replay |
| Strong bwrap | BLOCKED |namespace probe EPERM; user/mount namespace propagation test also fails `Failed to make / slave: Permission denied` |
| Frozen production | BLOCKED |ledger `PRUN-20261209-2200-hostb-frozen`, worker3658/child3659 exits2: NativeL3 prerequisite failed |
| New Episode/Judge/playback/HDF5 | BLOCKED |0newEpisode; restored historical HDF5 is not a new capture |
| Live API/Agent module | PASS, bounded |two real GPT requests; function call -> exact repository draft_request/validator -> actual request_to_task CLI -> actual result returned to model |

The scene-only diagnostic relocated **deployment locators**, then ran repository plan/check. It is not Broker/expert execution and does not bypass or satisfy the frozen production gate. The production ledger is explicitly declared BLOCKED and retains launcher, sentinel, raw error and both persistence observations.

## Live model dataflow and failures

See [live-api-report.json](live-api-report.json). Existing Windows Gateway was reused via temporary **loopback-only SSH reverse18743**; WebUI18744 was not exposed. Tunnel was closed after each run. No new gateway, no copied credential file; credential passed in memory, never argv/log/Git.

- Run01 Claude required-tool: HTTP400, upstream rejects `tool`/`any` choice.
- Run02 Claude auto: HTTP200/completed but `{}{...}` malformed function arguments and stringified scene; rejected unchanged.
- Run03 GPT direct function schema: HTTP200/completed, `count:null` is rejected by original integer schema. Strict-tool optional/null conversion is not identical to an omission-based request schema.
- Run04 GPT **explicit JSON-string tool envelope**, exact request schema in instructions: PASS. No trimming malformed prefixes, filling null counts, weakening validator or editing returned fields. The small run adapter is an experiment output outside Git; repository semantics remain unchanged.
- First valid response `resp_076ac81055cb79e5016b196304b3c887d1acdd26cb9860f6ec`,9.434s,3030input/386output tokens. Tool-result roundtrip `resp_05bbbf398ec8bf5c016b19630e581087d1979cd529986297da`,7.552s,3375input/347output. All eight intent/hash checks pass, normalizer exit0.
- Error probe400 and bounded models-GET timeout were recorded. The 1microsecond timeout is only a client error-path test, **not** a certification of the600s model timeout. Client retries0; **Gateway retry count UNKNOWN** because shared logs and the original X-Request-ID cannot certify exact X-FYP correlation. Do not infer zero cost from failed attempts.
- PASS means actual model-mediated module execution. **No newly generated Expert Python was executed**, no CaP/physics/new Episode/scene-author success is claimed. Model final text is not the acceptance verdict; saved host validator/normalizer outputs are the evidence.

## Historical HDF5 recovery and actual EGL vendor (independent readback)

[Historical readback metadata](historical-readback.json): a separate checker actually executed on Host B using the new Native Python. **112/112 checks passed**:26states/25actions,40 reachable refs,3 native packages/36files, all21 RGB frames decoded from source-bound MP4 byte-exact. The restored historical HDF5 hash is `1c272cf5153e6bd3dbbdadd1f8a7dfebdce98e89f47b9421bbc76a333add20a9`; this is a **different historical Episode** from the HostA Native05 HDF5 cited elsewhere, not new HostB capture. No historical replay or re-export was executed.

Head7frames360x640, wrist7frames480x640, third-person7frames480x640.30fps samples controlsteps0,4,8,12,16,20,24 at120Hz. Last state25 and action[24,25] exist in HDF5/IR but lack a following video sample; **terminal visual coverage is partial**, do not pad or change raw frames to claim full coverage. Task visibility/Judge/physical task success remain unverified.

Additional actual library inventory found **only50_mesa.json GLVND vendor**, Mesa EGL/GLX, and no NVIDIA EGL library in ldconfig; NVIDIA graphics-capability environment values were absent. GPU compute/NVML injection does not establish graphics injection. Hardware EGL requires a platform-provisioned matching NVIDIA graphics-runtime mount; this is a deployment suggestion, not an executed driver replacement.

Tiny EGL RGB32x32 actually worked with **Mesa llvmpipe (LLVM15.0.7,256bits), OpenGL4.5 Mesa23.2.1**. This is **software EGL VERIFIED**, not NVIDIA EGL hardware/RTX qualification. It does not need the original incompatible PyTorch build. The standalone checker retained an0836f14 expected-source metadata constant; this is not proof of executing that Git commit, and HostB repository remained pinned b7. Actual source-file hashes are recorded privately.

## Persistent blockers and remedy

1. Strong isolation: `docker-default (enforce)`, seccomp0; root and unprivileged bwrap fail mount propagation. User namespace creation alone works. Evidence is consistent with container mount/AppArmor policy; no kernel audit denial was available, so exact denying rule is not proven. No Docker/containerd control socket or kubectl in container. **Platform administrator must provision a host/container policy that permits the existing strong bwrap namespace/mount operations.** Do not replace bwrap with PRoot/unisolated/trusted expert, remove probes or set a blanket privileged container merely to pass.
2. NFS atomic directory publish unavailable: use a verified local filesystem for extraction/publication/execution, retain immutable backup and evidence on private durable storage. Do not weaken no-overwrite/no-replace guarantees. Private storage quota/retention requires platform confirmation.
3. Original torch sm_120 incompatible: irrelevant to CPU NativeMuJoCo/this tiny EGL, but blocking future PyTorch5090 compute. Any isolated new Blackwell-compatible torch environment is a separately approved deployment choice; no original driver/CUDA/torch upgrade was performed.
4. Fresh prepare qualification is distinct from relocated plan/check: regenerated robot AssetRecord identity differs from the frozen recipe binding, and migration correctly refuses it. Full fresh preparation was attempted, **not passed**. No frozen recipe/hash/Task/Judge was rewritten. A newly reviewed source-bound recipe and matched recapture would be a new batch, not the original frozen Native05.
5. Gateway direct structured-output incompatibilities remain explicit. Envelope path qualifies this module only; a general adapter change needs scoped code tests. No unrequested Gateway changes are included in this PR.

## Minimal replay commands

On Host B, set `D` to the private recovery deployment and `L` to the overlay runtime from the operator's private record:

```bash
cd "$D/source"
P="$D/environments/native-offline/bin/python"
# Immediate blocker check; no assets or model download:
bwrap --unshare-all --ro-bind / / --proc /proc --dev /dev /bin/true
# After platform isolation is corrected, retain the original run and choose new evidence/output paths:
PYTHONDONTWRITEBYTECODE=1 MUJOCO_GL=egl PYOPENGL_PLATFORM=egl "$P" tools/reproduction.py preflight --profile native-mujoco --level 3 \
  --restored "$L/restored-native" --output "$D/evidence/native-l3-next.json"
PYTHONDONTWRITEBYTECODE=1 MUJOCO_GL=egl PYOPENGL_PLATFORM=egl "$P" tools/reproduction.py native   --restored "$L/restored-native" --output "$L/native-smoke-hostb-02"
# Then independently verify the newly captured run; never use a historical HDF5 as new production.
```

Actual original commands and argv are retained under the private evidence package (install/restore, scene plan/check, ledger worker and live tool CLI). Public docs intentionally omit SSH addresses, usernames, credentials, hidden seeds and private bundle contents. Full production must use the ledger registration/launch workflow, not just the foreground illustration above.

## Stop boundary

Host B full frozen reproduction remains BLOCKED; bounded Live API integration PASS and software integration regression PASS are separate. Draft PR [#58](https://github.com/Marcoskk7/datafarm-lite/pull/58) targets unchanged remote main; no main push or merge. Final source SHA and hosted CI status are recorded in the PR and private delivery receipt, not asserted by this document itself. No Phase3 research. The twelve original Phase2 commits and all failed HostB runs remain intact. See [G01–G17 scope matrix](g01-g17.json); HostA historical statuses are not rewritten.
