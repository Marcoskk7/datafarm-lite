# Independent bounded PRoot IPC evidence review 01

## Decision: ACCEPT — finite claims only

Accept the **recorded real PRoot-backed module/class IPC**, the eight specifically qualified probe04 outcomes, truthful correction of probe01/02 false FAIL diagnostics, matching transfer/payload/configuration hashes, and the **scoped existing server regression: 31 passed, 0 skipped, exit 0**. Reject any promotion to bwrap-equivalent security, physics/Isaac/RTX pass, real-ready data, complete original-goal achievement, or comprehensive immutable source/dependency attestation.

This is a separate reviewer reasoning execution, not producer self-certification and not an independent runtime replay. The latest human explicitly selected PRoot with `security_boundary=false`. No SSH/network/install/test/runtime/payload execution occurred here; no production code changed. Only this new report and review.json are written. Two local read/hash command constructions had PowerShell parsing errors before execution; corrected commands performed read-only parsing/hashing. No probe was executed.

## Scope and evidence chain

Read the four IPC scripts, results01/03/04, Python312 runtime configuration, ssh061..079 receipts and the three named repository implementation files. Latest user addition expanded this to ssh080..085, regression03 JUnit/log, regression02 failure log and the existing test source for qualification. The Python312 manifest itself and all hidden evaluation/secret material were not opened. Directory metadata discovery did not authorize or cause other artifact-content reads.

- ssh061 records source HEAD `47c0843ed8f4a5893e6cb5de70f5a4404d364d78`, root host identity, nobody65534 and setpriv. GPU metadata is not a simulator result.
- ssh062 records missing libtalloc and the original Python/ancestor directories at mode0700. ssh063/064 record a private dependency/wrapper setup and successful explicit setpriv nonroot version/ptrace canary. The diagnostic `-r /` canary is **not** the production guest root.
- Runtime wrapper hash: `236106c4dc9f166613602f93a6487207de1f471ad3e72357b572964da3fde193`; ssh064 separately records proot.bin `9f6fc9a29f9338aee2df61d16f84fb498d0c1c541c4e52bd648843108790853b` and libtalloc `1b1abb0ebd8699ae55fac430a7242f3e997fac1198b2bd004f3534affc415674`.
- ssh065/068/070/073 upload scripts01..04 with matching local SHA256/byte lengths. ssh066/069 retain exit1 for early false FAILs; ssh071/074 retain exit0 for03/04. All are recorded `timed_out=false`.
- ssh067's full log summary and separately printed saved01 result both parse equal to downloaded01 JSON; source status after `SOURCE CLEAN` is empty. ssh071/074 each retain six raw rows, all exactly equal to corresponding downloaded result rows. ssh074 uses `head -6`: the final two04 cases are not individually stdout-corroborated; they are supported by the transferred aggregate result and script's exit-status computation.
- ssh075..078 and083..085 match the eleven authorized transfer artifacts byte-for-byte by SHA256 and length. ssh079 is only a manifest transfer receipt; its artifact was not independently read/hashed.
- Six04 source hashes independently recompute from exact UTF8 literals. Configuration hashes independently recompute using compact sorted-key JSON:01/03 `2ac2c6a67477327105bdf3100e106436dace9b7827ad8bfa5d436621b88ae9a3`;04 `6044dbaeceff4d813a646a815cf7dba36b4294175de482fa14454cde03ed0bb3`. Runtime JSON equals04's runtime object. Local proot_exec.py hash matches reported launcher hash.

## Probe04 — eight finite outcomes

| Case | Verdict | Finite claim |
|---|---|---|
| `module-IPC` | ACCEPT | Real subprocess/PRoot IPC into trusted host Actions stub; exact ordered observe, move_tcp x=0.25, move_gripper width_m=0.1. No physical movement. |
| `class-IPC` | ACCEPT | Same real IPC with class_name=Expert. No physical movement. |
| `import-rejected` | ACCEPT | Host precheck rejects import os before worker launch; ExpertAuditRejected and zero calls, not a runtime security escape test. |
| `call-budget` | ACCEPT | max_calls=1 admits exactly one observe, rejects second request with RuntimeError SCENE_EXPERT_REQUEST_REJECTED. |
| `timeout` | ACCEPT | Infinite-loop worker with timeout_s=2 yields TimeoutError SCENE_EXPERT_TIMEOUT at 2.08710896037519 seconds; zero actions; elapsed includes setup/cleanup. |
| `worker-exception` | ACCEPT | Worker ValueError is returned over protocol as ExpertRaised: exception: ValueError; zero actions. |
| `snapshot-tamper` | ACCEPT | Host directly modifies yielded temporary expert snapshot; context exit reports SCENE_PROOT_SNAPSHOT_CHANGED. Does not run the yielded expert argv or prove guest write prevention. |
| `expected-source-mismatch` | ACCEPT | Host compares file bytes against b different and raises ValueError before audit/launch; no PRoot execution for this case. |

Module and class cases each produced precisely `observe`, `move_tcp({x:0.25})`, `move_gripper({width_m:0.1})`; trusted host Actions returns completed **stubs**. Real refers to process/PRoot/IPC execution, not robot motion. Import rejection and expected-source mismatch occur before guest launch. Snapshot tamper directly edits the host temporary expert file inside the yielded context; no yielded expert argv is run by that case. Persistent modification is detected, not prevented.

## Truthful diagnostic correction

01 expects uppercase labels `EXPERT_AUDIT_REJECTED`/`EXPERT_EXCEPTION` in the exception message. Actual results are `ExpertAuditRejected` with the readable allowlist reason, and `ExpertRaised: exception: ValueError`. Both intended negative effects occurred with zero actions, but the probe assertions falsely FAIL.02 corrects expected type names but still searches only message, so ssh069 again records two false FAILs and exit1.03 changes **only** the output ID and matching expression to type+colon+message; same six expert payloads produce PASS/exit0. The original failures are retained, not relabeled or overwritten.

04 additionally changes worker runtime from system3.10 to a copied private3.12 and adds two host-integrity checks; therefore do not call the whole01→04 change diagnostic-only.03→04 does not require a production-code edit. Early failures and final success are separate attempts with separate IDs.

## Added existing server regression

- ssh080: missing explicit source path, collection error `ModuleNotFoundError: datafarm`, exit2, reported0.35s. No passing suite claim.
- ssh081 / retained regression02 log: source paths present but original interpreter resolves under root-only0700 directories. Four real preflight-dependent failures (`SCENE_PROOT_PREFLIGHT_UNAVAILABLE`),27passes,2.40s,exit1. These are actual setup failures, **not** probe01/02 diagnostic false FAILs.
- ssh072 records private copied Python3.12.3/stdlib runtime,917files/128663481bytes and successful explicit nonroot interpreter/import check. No global installation change is established.
- ssh082: explicit copied private Python3.12 with `-I -B`; source/test/private CPU-venv pytest site-packages explicitly inserted in **trusted host test bootstrap**. Output31passed in9.25s,exit0,receipt12.563s.
- ssh083/084: transferred JUnit/log hashes match. JUnit has31actual testcase entries,0failures,0errors,0skips, suite time9.095s. Retain JUnit9.095s and pytest9.25s as different reported durations, not normalize them.

Existing test source selects actual PRoot from PATH and `sys.executable`/stdlib with run_as65534 on root. Real stream module/class tests explicitly make bwrap probe unavailable and assert exact host-stub calls. Suite also includes configuration checks, broad exception assertions, syntax validation and mocked contract/broker paths; **31passes does not mean31real PRoot launches**. Its literals referring to `/trusted/judge` are fixture data, not access to an actual hidden judge. Remote test-file hash is not supplied. Worker launch source uses `-I -S -B`, scoped interpreter/stdlib/exact shared-library binds, and does not insert the host private pytest path.

## Trusted host / nonroot worker implementation and limits

`scene_execution.py:42-78` preserves host authority: source snapshot equality and audit precede explicit runtime launch; no automatic bwrap fallback. Lines106-144 validate JSON object/fields/methods and enforce call count before invoking host Actions; finite JSON responses capped per message. Lines145-173 use deadline-aware nonblocking replies and process-group kill/cleanup.

`scene_proot.py:22-49` requires explicit PRoot/weak acknowledgement, absolute accessible runtime paths, Linux and real nonroot uid/gid; root host must explicitly choose run_as. Lines79-108 copy expert/worker/shim, scope system/runtime binds and route setpriv. Lines109-139 prepare shared package runner on trusted host under worker identity, then run copied stdlib-only exec shim. No host scene/judge directory is deliberately added to the guest bind list; **PRoot cannot make that a secrecy guarantee**. `proot_exec.py:14-46` refuses uid0, qualifies real PRoot then validates plan/environment and execve's the recorded command.

Limits that constrain acceptance:

1. No namespace/read-only/network/pid/security boundary; PRoot is path translation. Worker UID/caps/argv are not individually attested in each probe row. Source guards, configured identity, canary and successful actual IPC support nonroot routing, not hostile-runtime containment.
2. Only proot_exec.py is directly matched between recorded runtime source hashes and reviewed local bytes. Source HEAD/clean status are producer receipts. scene_execution.py, scene_proot.py and test-file hashes are not in runtime_record. Other launcher hashes are retained as reported, not independently reopened.
3. Runtime hashes cover wrapper and Python binary, not transitive proot.bin/libtalloc/stdlib/sibling shared libraries; wrapper dependencies are separately recorded in064, not a complete immutable runtime closure.
4. Snapshot postchecks detect persistent edits, not mutate-and-restore races or enforced readonly mounts.04 negative assertions are substring checks; reviewed actual types/messages/calls support only the stated outcomes.
5. Max source64000bytes; max_calls1..100000; per-line/response max_bytes1..1048576; broker accepts timeout up to3600s but PRoot helper caps1800s. Queue size2 is not an aggregate output/resource limit. No hard memory/CPU/fork/network cap established here.
6. Deadline starts before launch; preparation has separate min(10,timeout) communicate budget and output length check after capture. Synchronous host Actions can block beyond deadline; cleanup waits add time. Do not claim universal strict end-to-end hard budget or bounded preparation-memory usage.
7. Probe03/04 saved created_at is approximately17.7/17.5s later than client receipt start+duration. Clock synchronization is not established; exact cross-clock ordering/latency remains unreconciled.
8. No physics/Isaac/RTX/render admission, hidden evaluation or original goal was executed by this review. Parent's other server work remains independent and outside this finite acceptance.

## Reviewed byte hashes

Full file bytes hashed locally; receipt/runtime embedded hashes explicitly distinguished above. review.json retains all40reviewed file records, receipt metadata, individual cases, accepted/rejected claims and limits.

| Origin | File | Bytes | SHA256 |
|---|---|---:|---|
| evidence | `proot-ipc-01.py` | 3284 | `892def5b81aee6826cae5891a55eaa5b936e85df9e30cf5567019d834fb1425e` |
| evidence | `proot-ipc-02.py` | 3627 | `00aa04a3eaf5a38797190e87b9c6d81bd089ea04909ab2e34497f92831237f5d` |
| evidence | `proot-ipc-03.py` | 3647 | `75769b1919ab1c45d960c02bee041dbd6a0f3e5d940d5ad9980a72beae38f191` |
| evidence | `proot-ipc-04.py` | 4690 | `fb948dd21c1cd3c2a839882d1e10c522b8eedc31eb66dfcc0003d3c980ef5374` |
| evidence | `proot-ipc-01-result.json` | 4250 | `c831e79d04bf627867ea1e8e45e1c4b89a25d6215f2d20ff891a170ae29ffc5c` |
| evidence | `proot-ipc-03-result.json` | 4878 | `fb852fcc524db1be6031a2b4bd39514820ee3ae5d4fb02a3677233bc435d63fb` |
| evidence | `proot-ipc-04-result.json` | 5507 | `b4669bc1c16bf902dc88214af62462e51fce855c31a9e9523846b22b0d533658` |
| evidence | `proot-python312-runtime.json` | 431 | `48e3ff7f540de08ce0a0d97038c737a682e0119055a482282030fffdfc0f77d6` |
| evidence | `proot-regression-03.xml` | 3655 | `eef607b499340d0284df13d941b91703fdc14b087188e71e93a74b8fe1b3bb31` |
| evidence | `proot-regression-03.log` | 99 | `28a1049f722ff01575390c0cad58cc46fc074e1a525cb2e0ea9213c1e3bc5327` |
| evidence | `proot-regression-02.log` | 14474 | `6b93d83fffb73a2c3f75ce545a1e33c15a366144e92cf8cb040b3a1a25513595` |
| evidence | `ssh-command-061.json` | 2231 | `b1fe66184d70d2f540cc914ca7b5ab411e0ceafd7e9d833d216cdf183cf8837b` |
| evidence | `ssh-command-062.json` | 3134 | `fa983b0b20ef3d8cb0dc64f11ada1442f9ee1aea750f9baf748663f5ed8d867b` |
| evidence | `ssh-command-063.json` | 2271 | `6bb7969633bc1b43f2d77998a1bb79c24ebbd690f6173127777e57bc55f5dcd2` |
| evidence | `ssh-command-064.json` | 2494 | `58bbf2d4f3b30335012535e8a09710d8a91dab44f699ad857a3d48cdc86dbdc2` |
| evidence | `ssh-command-065.json` | 469 | `c6efb58835e53f7f4d6b93ddddb97b188ad6eeaaa5667dd0de12e450e21d400e` |
| evidence | `ssh-command-066.json` | 515 | `54426e72812c9496f3ff014e377ab15a8a4d2fa51277bd441b247f0fa3a020f0` |
| evidence | `ssh-command-067.json` | 11574 | `48c4f9965a84f9f5a736afc3a189ee1448182f1c8fe59b4bf89db67a15da21f4` |
| evidence | `ssh-command-068.json` | 469 | `e12a3e5af696e68ada9389dcf58fad4e467993b7726019ba20fd5d43632f3d26` |
| evidence | `ssh-command-069.json` | 2604 | `06d5d9744dcb6154046fb3158a08d613733ac70a71df5a307631859e192268b4` |
| evidence | `ssh-command-070.json` | 469 | `0d3d24e728dbb540e53bb72a6ebb0c790aa8c01c23c1ead3a285061953607f75` |
| evidence | `ssh-command-071.json` | 2603 | `20ed73e1f7afcce83129ba58975ff39b1c02d7c4f0b2cf2d12660c0dd673dc7f` |
| evidence | `ssh-command-072.json` | 2088 | `fd389bf8d03a0ac9f60b1aea43781bd7c3b422cffc103bf4c1fcd962fd6cc5f7` |
| evidence | `ssh-command-073.json` | 469 | `9a7623134b554b960b29214d627e1e920d4ac4ad8052c07f427a370254086546` |
| evidence | `ssh-command-074.json` | 2601 | `9b0eb9b51cc2acb8085dc563168bc104b3627422ce76113075628efa9c6e7110` |
| evidence | `ssh-command-075.json` | 480 | `fa52783f434513d71359b199abc287577e138391411faa4c9d3b46d6ed781dc4` |
| evidence | `ssh-command-076.json` | 481 | `cc16c9b1aef4613f1a6d6d8a5e17a62b8d9211ca28c79338120d5f8a4faef6b9` |
| evidence | `ssh-command-077.json` | 481 | `c6ffc3280abf330066bf6973297326d0671a77f7b6d07438f5aa0849dca9c6c1` |
| evidence | `ssh-command-078.json` | 492 | `3199983b9b414cbabd631a1731ea3a5417d07f9066af36f7276c9f5a23c97808` |
| evidence | `ssh-command-079.json` | 499 | `42921881ad3747e6b1abe5bedf2588e4ee160d27eae3e61c395972d38ab89005` |
| evidence | `ssh-command-080.json` | 1846 | `f7f866571826ef0a8cd6e6afbb4d9ba4f9522c5b90a6b0cb39055022ba8f8a77` |
| evidence | `ssh-command-081.json` | 2608 | `f9d93147e198e05ce4ac260322aa288d6e718519a543efc169242cc87872613e` |
| evidence | `ssh-command-082.json` | 1378 | `0e2177423f8ad9026dd3bd4ead10ef6953fff2991b6c122e68b738e7f91f2080` |
| evidence | `ssh-command-083.json` | 478 | `3adeb9cbcbddef53791a50bb58688e88d3c0adb46902f7504cbd56a4704c91f1` |
| evidence | `ssh-command-084.json` | 476 | `337836d852016a562905becbc20a808ad4f2e31bfdff6c983bbed329b9b312e6` |
| evidence | `ssh-command-085.json` | 480 | `257802758a0ef2ae99a4ed489f0afce84dc3a2297e68ac1502783fb3dc9c1a3e` |
| repository | `src/datafarm/adapters/agent_harness/scene_execution.py` | 8965 | `6a3bec111a2609900ce43d01881437c0cf91c5296a7f99e167ddcb0bea2df4ba` |
| repository | `src/datafarm/adapters/sandbox/scene_proot.py` | 7852 | `efb1f7c7643ee7359d60de6c8212a0bb0ea49e8f7015fb6edfea82f8bf3c9e12` |
| repository | `src/datafarm/adapters/sandbox/proot_exec.py` | 2604 | `5c4090c8a8916e7a15f96747286bfb00e56d15ea6be0d8062f5c566b7ebaa5cd` |
| repository | `tests/test_b_scene_proot.py` | 14266 | `22aca13872e2537ecef033d4d01739db0d35fd0885507aa7eea2fd0ac593d3d1` |
