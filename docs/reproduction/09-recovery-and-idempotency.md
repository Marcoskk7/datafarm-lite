# Recovery, idempotency and failure preservation

| Layer | Tested behavior | Evidence class |
|---|---|---|
| Installer | marker/input-hash ownership, refusal of unknown target or changed inputs, explicit failed-attempt resume, exact installed-package drift check | Software fixtures plus actual clean WSL installs/repeated probes |
| Resource manifests | recursive actual ArtifactRef closure, explicit standalone frozen references, hash/size/metadata, missing dependencies fail closed | Actual 340-file Native closure plus software safety tests |
| Backup | same-identity archive reuse, different identity refusal, incomplete staging never completed; unknown-license/private/protected publication refused | Actual private backup and software tests |
| Restore | fail-after-5 injection leaves final destination absent; same archive/destination --resume publishes only after complete verification | **Actual recovery drill**, original files unchanged |
| Runner | fresh directory, source/input fingerprint, hash-verified completed-stage reuse, incomplete/failed stage refuses automatic replay | Software process tests; actual smoke logs |
| Preflight | explicit bounded checks; missing dependencies BLOCKED; no paid model submission | Actual repeated L0-L3; native L4 requires verified completed run |
| Retained Judge | exact historical request equality; no implicit paid provider retry; new compiler source ID/anchor only | Actual source-bound freeze if accepted, failures retained otherwise |

No generic task-level recovery or Harness/CaP/Judge redesign is introduced. An interrupted real
Broker stage with no definitive result must be inspected for live processes and outputs first; this
runner refuses to blindly relaunch it. Use a new explicit run for a failed/incomplete stage, preserving
all original attempts. A failed pipeline is never called complete because its process exited 0.

`tests/test_reproduction_runner.py` covers process return codes, hash drift, no-overwrite and stale
RUNNING stages. `tests/test_reproduction_resources.py` covers traversal, links, malformed manifests,
private scope, corrupt/missing archives, injection and concurrent no-replace publication.
`tests/test_reproduction_environment.py` covers scoped installer failure/resume, drift and no fallback.
Fixtures remain software evidence, not simulator/physical acceptance.

The local restore drill is on Windows/WSL persistent E-drive storage, not a second server or offsite
backup. To survive loss of this computer, securely copy the verified private archive to an independently
managed persistent backup location. Credentials use a separate secure mechanism and are excluded
from these resource archives. File mode 0600 alone on a Windows mount is not proof of NTFS ACL secrecy.

## Actual completed-run resume

On source d5e6d08, Native03 was rerun with the identical explicit --resume inputs. It returned
0 after 107.08 seconds and all 168 existing immutable files had unchanged SHA-256. Evidence:
phase2-reproduction/actual-native-resume.json and actual-native-resume.log. No model/provider request
was sent. run.json is lifecycle metadata, not a rewritten Episode/Judge/HDF5. A later runner source
change requires a new run; it is not permission to resume with mismatched input fingerprints.

## Final repair and Native05 repeat

Source b7e5d3d: independent review-final-b7e5d3d.json closes the three P2 plus schema P3 with 2 positive full-wrapper PASS and 20 expected-negative FAIL. Final Core/Native exact-lock new installs repeated with reused:true. Native05 L4 repeated with exit0 and all169 existing file SHA256 unchanged (native05-repeat-integrity.json). Independent Native05 receipt verifies raw data and environment marker unchanged. No paid provider call or unknown in-flight automatic resume is claimed.
