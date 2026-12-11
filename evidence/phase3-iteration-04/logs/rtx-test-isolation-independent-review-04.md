# RTX test isolation — independent review 04

## Verdict

**ACCEPT_WITH_NONBLOCKING_NOTES. No P1/P2 defect requiring a fix found in the requested wrapper/test isolation scope.** Independent reviewer source/log/XML inspection and bounded CPU probes; not a separate-host isolation certification or Isaac/GPU result.

Commit: `b4bc4627e04a6ce8aa36f97040af51d074a0a949`.
Test SHA256: `f6807c2a15e29331daa3579136e24ace1b2b0223311be67baeaaaf5cd5657a9c`.
Unchanged production runner SHA256: `2fb5beea61f5c3ecfb5c9697b08f15caa7a534a707fe1f5b7315c2961c44c265`.
Commit diff changes only the named test. Main-agent dirty evidence files were untouched.

## Checks

- **No recursion / body execution:** lines613–617 install a child Config-local token bound to PID/exact node. Lines657–661 validate and call the original closed-over function. Wraps and explicit signature retain fixture/parametrization names. Six traced CPU calls each entered the original function once; a child no-spawn sentinel never fired. Wrong PID/node and contaminated child rejected.
- **Actual fresh child:** one real positive contract ran through the parent wrapper. Child JUnit1test/0failure/0error/0skip,0.633s; stdout1passed0.63s. Parent pxr sentinel object identity, USD state, environment and sys.path stayed unchanged. Existing ordered-pair JUnit has four collision-mass cases executing first, zero skipped; those original bodies import real pxr.
- **JUnit fail-closed:** lines641–645 require one suite/test/case, zero failures/errors/skips and exact parameterized name after exit0. Synthetic skipped/zero-test/wrong-name/failure receipts rejected; these probes are not real run evidence.
- **Negative still effective:** original foreign-pxr/library tests pass; replacing reject_foreign_usd with a no-op only in reviewer process memory causes both to fail DID NOT RAISE RuntimeError. No source or guard file was edited. Missing/ambiguous paths, wrong backend/kernel, wrong actual Tf/Usd sources, binding/readiness mismatch, no-respawn/no-retry and600s production timeout assertions remain. Foreign-pxr error matching was strengthened, not relaxed.
- **Parent unchanged:** lines662–667 compare libusd maps/module identities. Freshness is achieved by a real subprocess, never unloading/reloading native USD, spoofing a clean map or modifying the production guard. Existing importer/maps/launcher spies remain explicitly CPU fixtures.

## Independently read worker results

| Run | Tests | Failures | Errors | Skips | JUnit seconds |
|---|---:|---:|---:|---:|---:|
| Before ordered pair |105|17|0|0|9.745|
| Final ordered pair |105|0|0|0|57.791|
| Final contract |101|0|0|0|54.723|

**Do not add overlapping counts.** Static expansion and final-contract JUnit show **10 decorated functions /27 cases**, not the worker narrative28. Total101/105 remains correct. Initial retained-child read found27 underlying unique receipts under /tmp/pytest-of-ubuntu/pytest-28, all1/0/0/0, timestamps09:16:54–09:17:51+08. The glob also listed10 current symlink aliases, not additional cases. A later read found0 because these are ephemeral pytest artifacts; this report does not claim ongoing retention. Durable outer XML and earlier actual tool read support the observation.

## Nonblocking notes

1. **P3 narrative count:** correct future aggregation to27, retaining historical worker report.
2. **P3 receipt hardening:** optionally check classname and absence of testcase skipped/failure/error nodes as well as real-pytest totals/name. No current bypass reproduced.
3. **P3 wrapper timeout diagnostics:**120s timeout fails without retry, but partial stdout/stderr is not persisted because log writes follow subprocess return. This is not a weakened production600s durable-timeout test.

## Boundaries and review method

Two bounded CPU probe tool calls completed in9.1433s and6.3924s. Disposable Linux temp directories were cleaned normally. No native USD/GPU/simulator/API/SSH/packages/full suite was launched by this reviewer. In-memory negative mutations and synthetic receipts were clearly separate acceptance probes, not forged real-run evidence. Python-I and disabled child pytest autoload do not certify OS/credential isolation; inherited dynamic-loader paths or explicit pytest plugins are not completely scrubbed and native-USD contamination fails the child precheck. Module identity checks do not certify arbitrary attribute immutability.

The current full-suite03 session20348 is user-reported live: no polling or PASS claim. Original17 failures remain original failures. No physics/RGB/Episode/HDF5 quality claim. Only persisted reviewer files are this Markdown and its JSON companion, with exact inspected source/log/report hashes and actual probe outcomes. Source/tests/docs/evidence were not changed.
