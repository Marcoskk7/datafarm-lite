# Recovery, identity and failure preservation

| Layer | Recovery contract |
|---|---|
| Installer | Owned marker/input hash; changed inputs require new target; incomplete identical-input target alone uses explicit resume; completed targets checked for drift |
| Resource closure | Recursive actual ArtifactRefs and explicit external assets; hash/size/type metadata; missing dependencies fail closed |
| Backup | Same-identity archive reuse only; failed partial never complete; private/protected/UNKNOWN-license payloads not public |
| Restore | Failed staging retained; same archive/destination resume; completed destination published only after exact closure verification, no overwrite |
| Runner | New directory and source/input fingerprint; hash-verified completed-stage reuse; incomplete/failed stage not blindly replayed |
| Preflight | Bounded actual prerequisites and selected-runtime IPC/timeout; L4 requires completed source-bound run proof; no paid model submission |
| Frozen Judge | Exact retained request/source binding; no automatic provider retry or threshold rewrite |

Inspect live process state and actual outputs before resuming an interrupted Broker
stage with unknown outcome. A launcher exit or heartbeat is not completion. Use
[the run ledger](../reference/run-ledger.md) for formal background jobs. Keep original
IDs, attempts, failure evidence and source pins. Changed source/input identity requires
a new explicit batch; do not recertify an old Episode under today's commit.

`verify` is separately invoked against an existing complete run and checks actual
source, freeze, trace, HDF5 arrays and image mapping. Preserve all original raw bytes
when producing a new verification receipt. Matching marker/status alone is insufficient.
PRoot and strong-bwrap proofs remain distinct as described in
[deployment/preflight](04-deployment-and-preflight.md).

A same-host restore does not prove offsite backup. Before retiring a machine, copy
verified private archives/manifests/source snapshots/ledgers and failures to authorized
independent persistent storage, rehash and check ACLs. POSIX mode 0600 on a Windows
mount does not establish NTFS secrecy. Credentials use a separate secure channel.

Historical repeated-run integrity and failure drills remain in
[the fixed report archive](README.md#retrieve-archived-reports-without-changing-the-source-checkout);
they do not prove current-source recovery until repeated under matching inputs.
