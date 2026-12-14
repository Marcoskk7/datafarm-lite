"""Explicit diagnostic entry wiring; fixture predicates are not task success."""
from copy import deepcopy
from dataclasses import replace
import json

import pytest

from datafarm.kernel.artifacts import ArtifactRef
from datafarm.judge.contract_binding import evaluate_episode
from datafarm.judge.protocol import result


@pytest.mark.parametrize("enabled", [False, True])
@pytest.mark.parametrize("classification", [False, True])
def test_recorded_cli_explicit_diagnostic_option(tmp_path, monkeypatch, enabled, classification):
    from datafarm.entry.judge_cli import main
    import datafarm.judge.contract_binding as glue
    episode = {"kind": "episode-ir", "sha256": "e" * 64, "media_type": "application/json"}
    authority = {"kind": "judge-episode-contract", "sha256": "c" * 64, "media_type": "application/json"}
    seen = []

    def evaluate(*args, **kwargs):
        seen.append(kwargs)
        receipt = {"result": {"outcome": "error", "success": None}}
        if classification:
            receipt["classification_ref"] = {"kind": "judge-execution-classification", "sha256": "b" * 64, "media_type": "application/json"}
        return receipt, ArtifactRef(
            kind="judge-episode-receipt", sha256="a" * 64)

    monkeypatch.setattr(glue, "evaluate_episode", evaluate)
    ep = tmp_path / "episode.json"
    contract = tmp_path / "contract.json"
    ep.write_text(json.dumps(episode))
    contract.write_text(json.dumps(authority))
    args = ["evaluate-recorded", "--store", str(tmp_path / "store"), "--bundle", str(tmp_path / "bundle"),
            "--freeze-sha256", "f" * 64, "--episode-ref", str(ep), "--contract-ref", str(contract),
            "--output", str(tmp_path / "verdict.json")]
    if enabled:
        args.append("--diagnose-execution")
    if classification:
        args.append("--classify-execution")
    assert main(args) == 0
    expected = {"diagnose_execution": True} if enabled else {}
    if classification:
        expected["classification"] = True
    assert seen == [expected]


def test_bound_diagnostic_preserves_timeout_and_original_receipt(tmp_path, monkeypatch):
    from test_b_judge_episode import test_one_freeze_binding_and_evaluation as build_fixture, seal_fixture
    from datafarm.judge import compiler
    runtime = {"backend": "mujoco_native", "version": "3.12.0", "physics_dt_s": 1/960,
               "substeps": 8, "control_dt_s": 1/120, "control_profile": {"dt_s": 1/120}, "solver": {}}
    store, episode, authority, bundle, anchor = build_fixture(
        tmp_path, monkeypatch, None, None, runtime_config=runtime)
    document = store.document(ArtifactRef.from_dict(episode))
    payload = deepcopy(document.payload)
    payload["termination"].update(status="timeout", reason_code="LOCAL_IK_NONCONVERGENCE")
    seal_fixture(payload)
    reference = store.put_document(replace(document, payload=payload)).to_dict()
    original = store.load_bytes(ArtifactRef.from_dict(reference))
    seen = []
    real = compiler.run_source

    def run(*args, **kwargs):
        seen.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(compiler, "run_source", run)
    baseline, baseline_ref = evaluate_episode(store, reference, authority, bundle, anchor, allow_fixture=True)
    baseline_bytes = store.load_bytes(baseline_ref)
    diagnosed, _ = evaluate_episode(store, reference, authority, bundle, anchor,
                                    allow_fixture=True, diagnose_execution=True)
    assert seen == [{}, {"diagnose_execution": True}]
    assert baseline["result"]["metrics"] == {}
    assert diagnosed["diagnose_execution"] is True
    assert diagnosed["result"]["reason_code"] == "EXECUTION_TIMEOUT:LOCAL_IK_NONCONVERGENCE"
    assert diagnosed["result"]["outcome"] == "error"
    assert diagnosed["result"]["success"] is None
    diagnostic = diagnosed["result"]["metrics"]["execution_diagnostics"]
    assert diagnostic["task_acceptance"] is False
    assert "predicate_results" in diagnostic, diagnostic
    assert store.load_bytes(baseline_ref) == baseline_bytes
    assert store.load_bytes(ArtifactRef.from_dict(reference)) == original


@pytest.mark.parametrize("value", [1, "true", None])
def test_bound_api_rejects_nonboolean_before_store_access(value):
    with pytest.raises(ValueError, match="diagnostic mode"):
        evaluate_episode(None, None, None, None, None, diagnose_execution=value)


@pytest.mark.parametrize("value", [1, "true", None])
def test_compiler_api_rejects_nonboolean(tmp_path, monkeypatch, value):
    from datafarm.judge import compiler
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    (bundle / "scene.json").write_text("{}")
    monkeypatch.setattr(compiler, "verify_bundle", lambda *args, **kwargs: {})
    with pytest.raises(ValueError, match="boolean diagnostic"):
        compiler.evaluate_bundle(bundle, {}, diagnose_execution=value)
