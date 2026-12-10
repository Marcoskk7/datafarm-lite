# Full CPU18 timeout evidence

**INCOMPLETE_TIMEOUT, notPASS.**

{
  "schema": "phase3.full-cpu-interruption/1",
  "run_id": "PRUN-20261210-1750-p3iter03-fullcpu18",
  "status": "incomplete_timeout",
  "configured_timeout_s": 1800,
  "elapsed_s": 1800.165639257,
  "collected": 2329,
  "collection_skip": 1,
  "completed_pass_nodes": 1385,
  "recorded_assertion_failure_nodes": [],
  "last_completed": "tests/test_pipeline_phases.py::test_a_response_past_the_cap_is_marked PASSED [ 59%]",
  "last_started": "tests/test_pipeline_phases.py::test_phase_cap_kills_the_session_and_keeps_the_record",
  "source_commit": "627288a2163b81647f5776f4d648e7fc504499f1",
  "log": "/mnt/e/Zdragon/CodeLLM-Driven animation/datafarm-runtime-20261209/phase3-native-research/iteration-03-grasp-physical/runs/full-cpu-18/pytest.log",
  "log_sha256": "372a4376abcad34ad4ce8c7956538c37e7363241e65a060c81e4c600d75dd01a",
  "junit_complete": false,
  "infrastructure_evidence": "Observed helper child D/p9_client_rpc during source-snapshot setup on /mnt/c Windows worktree; full suite timed out, no attribution to simulator or LLM",
  "no_automatic_retry": true,
  "later_source_edits": "reports and CIdependency only, no src/tests changes"
}

OriginalCPU06failures and11SIGTERMretained. No indefinite rerun or assertion/gate weakening. CurrentremoteCI48522582840after pinnedMuJoCo dependency repair pending; separate from localWSL3.12.3 withMuJoCo3.12.0. No newAPI/physics/realHoldout.
