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


@pytest.mark.parametrize("diagnose_resources", [False, True])
def test_bound_diagnostic_preserves_timeout_and_original_receipt(tmp_path, monkeypatch, diagnose_resources):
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
                                    allow_fixture=True, diagnose_execution=True,
                                    diagnose_resources=diagnose_resources)
    expected = {"diagnose_execution": True}
    if diagnose_resources:
        expected["diagnose_resources"] = True
    assert seen == [{}, expected]
    assert baseline["result"]["metrics"] == {}
    assert diagnosed["diagnose_execution"] is True
    assert baseline.get("diagnose_resources") is None
    assert ("diagnose_resources" in diagnosed) is diagnose_resources
    if diagnose_resources:
        assert diagnosed["diagnose_resources"] is True
        assert diagnosed["result"]["metrics"]["resource_diagnostics"]["input_encoding_cpu_time"] >= 0
        resources = diagnosed["result"]["metrics"]["execution_diagnostics"]["resource_diagnostics"]
        assert resources["ingest_cpu_time"] >= 0
        assert resources["judge_cpu_time"] >= 0
        assert resources["peak_rss"] > 0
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


@pytest.mark.parametrize("value", [1, 0, "true", None, [], {}])
def test_bound_api_rejects_nonboolean_resources_before_store_access(value):
    with pytest.raises(ValueError, match="boolean resource diagnostic mode"):
        evaluate_episode(None, None, None, None, None, diagnose_resources=value)


@pytest.mark.parametrize("resource_options", [{}, {"diagnose_resources": False}, {"diagnose_resources": True}])
@pytest.mark.parametrize("classification", [False, True])
def test_bound_resource_diagnostics_forwarding_and_receipt(monkeypatch, resource_options, classification):
    from types import SimpleNamespace
    import datafarm.judge.contract_binding as glue
    import datafarm.judge.execution_classification as classifier
    from datafarm.judge.protocol import error_result

    def ref(kind, char):
        return ArtifactRef(kind=kind, sha256=char * 64).to_dict()

    episode_ref = ref("episode-ir", "e")
    contract_ref = ref("judge-episode-contract", "c")
    setup = {"task_ref": ref("task-ir", "a"), "scene_ref": ref("ir.scene-graph", "b"),
             "request_ref": ref("task-request", "d"), "original_request_ref": ref("request", "f"),
             "expert_ref": ref("expert", "1"), "runtime_ref": ref("sim.runtime-profile", "2"),
             "task_contract_ref": contract_ref, "node_ids": ["object.a"],
             "task_id": "task.a", "task_revision": "revision.a"}
    payload = {"setup": setup, "termination": {"status": "timeout", "reason_code": "LOCAL_IK_NONCONVERGENCE"}}
    document = SimpleNamespace(payload=payload, evidence=[ArtifactRef.from_dict(setup[k]) for k in
        ("task_contract_ref", "task_ref", "scene_ref", "request_ref", "original_request_ref", "expert_ref", "runtime_ref")])
    runtime = {"control_profile": {"dt_s": 0.1}}
    saved = []

    class Store:
        def document(self, reference):
            assert reference.to_dict() == episode_ref
            return document

        def load(self, reference):
            if reference.to_dict() == setup["scene_ref"]:
                return {"runtime_profile": setup["runtime_ref"]}
            assert reference.to_dict() == setup["runtime_ref"]
            return runtime

        def load_bytes(self, reference):
            assert reference.to_dict() == setup["expert_ref"]
            return b"def run(actions): pass"

        def put_json(self, kind, value):
            saved.append((kind, deepcopy(value)))
            return ArtifactRef(kind=kind, sha256="3" * 64)

    binding = {k: setup[k] for k in ("node_ids", "task_id", "task_revision", "task_ref", "scene_ref", "request_ref", "original_request_ref")}
    monkeypatch.setattr(glue, "verify_contract", lambda *args, **kwargs: binding)
    monkeypatch.setattr(glue, "_verify_runtime_clock", lambda *args: None)
    projected = {"projected": True}

    def project(value, *, detach):
        assert value is payload and detach is False
        return projected

    monkeypatch.setattr(glue, "project_episode", project)
    seen = []
    sink = lambda value: None
    raw = error_result("EXECUTION_TIMEOUT:LOCAL_IK_NONCONVERGENCE")
    enabled = resource_options.get("diagnose_resources", False)
    if enabled:
        raw["metrics"]["resource_diagnostics"] = {"ingest_cpu_time": 1.0, "judge_cpu_time": 0.01, "peak_rss": 1024}

    def evaluate(bundle, episode, anchor, **kwargs):
        assert (bundle, anchor) == ("bundle", "anchor") and episode is projected
        seen.append(kwargs)
        return raw

    monkeypatch.setattr(glue, "evaluate_bundle", evaluate)
    monkeypatch.setattr(glue, "_verify_classification_dependencies", lambda *args: None)
    monkeypatch.setattr(glue, "_classification_capture_verified", lambda *args: False)
    monkeypatch.setattr(glue, "verify_bundle", lambda *args, **kwargs: {})

    def classify(episode, runtime_value, contract, result_value, sources, **kwargs):
        assert episode is payload and runtime_value is runtime and result_value is raw
        return {"raw_result": deepcopy(result_value)}

    monkeypatch.setattr(classifier, "classify_episode", classify)
    receipt, receipt_ref = evaluate_episode(Store(), episode_ref, contract_ref, "bundle", "anchor",
        classification=classification, resource_diagnostics_sink=sink, **resource_options)
    expected = {"allow_fixture": False, "resource_diagnostics_sink": sink}
    if enabled:
        expected["diagnose_resources"] = True
    assert seen == [expected]
    assert ("diagnose_resources" in receipt) is enabled
    if enabled:
        assert receipt["diagnose_resources"] is True
    assert receipt["result"] is raw
    assert receipt["execution_status"] == "timeout"
    assert receipt["result"]["reason_code"] == "EXECUTION_TIMEOUT:LOCAL_IK_NONCONVERGENCE"
    assert receipt["result"]["outcome"] == "error" and receipt["result"]["success"] is None
    assert ("resource_diagnostics" in receipt["result"]["metrics"]) is enabled
    assert receipt_ref.kind == "judge-episode-receipt"
    assert saved[-1] == ("judge-episode-receipt", receipt)
    if classification:
        sidecar = next(value for kind, value in saved if kind == "judge-execution-classification")
        assert sidecar["raw_result"] == raw
