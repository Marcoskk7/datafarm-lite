# Independent software review 01 — historical record

Decision: **ACCEPT + two nonblocking P2** at the old source hashes below. Both were reproduced with real CPU fixture mutations.

```json
{
  "tools/isaac_lab_qualification.py": "d9503a2b70d02b8c3a91d2f9aa1229cee747de56c608c1046b3bc0ea5d5375d7",
  "tests/test_isaac_qualification_contract.py": "288c99033a98747988770ec1cb6a4f64fde64f780f4c989a42239be026eb2f08"
}
```

## Execution and evidence retention
The initial command omitted tests from PYTHONPATH and failed collection (exit 1). Corrected targeted run: **51 passed, 101 deselected / 15.56s / exit 0**, readback contracts only. Separate pipeline test: **1 passed, 151 deselected / 3.37s / exit 0**, real software review/export subprocesses over CPU fixtures only. These are distinct scopes, not a full-suite total.

Original commands and outputs were returned in Codex tool receipts, **not saved as standalone log files at execution time**. JSON now transcribes those records with tool chunk IDs. The 51-run exact pre-import hashes were not atomically captured during concurrent author edits. Old hashes above bind the completed static review, not a fabricated execution pin.

## Actual P2 probes
1. Old lines 801–804: capture terminal timestamp +5e-10, extrinsics and segmentation mapping consistently updated; re-evaluated receipt pass and actual exporter succeeds, readback rejects `HDF5 capture source clock/state mismatch`.
2. Old lines 737–742: add `zz_internal_segmentation` hardlink to verified RGB; readback incorrectly returns `READ_BACK`.

See JSON for commands/output details. No GPU/Isaac/server/simulation/training/full CI; no source/docs edit or Git write. Historical results preserved, not upgraded by later repairs.
