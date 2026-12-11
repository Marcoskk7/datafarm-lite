"""Judge /1 projection, source-bound freeze and review fail-closed tests.

Author/reviewer are scripted fixtures, not model independence evidence.
"""

import json
from pathlib import Path
from copy import deepcopy
import pytest
from datafarm.judge.protocol import normalize_task, validate_candidate
from datafarm.judge.episode_input import project_episode, evidence_path, validate_input
from datafarm.judge.execution import run_source
import b_contract_fixtures as f
from b_contract_fixtures import planning_fixture


def data():
    r = f.recorder()
    r.input({"joint": 0.1}, {"joint": 0.1}, {})
    r.measured(f.state(1))
    return r.finish("completed", "done")


def seal_fixture(p):
    """Seal only a newly constructed synthetic fixture; never repair raw runs."""
    from datafarm.render.terminal_capture import terminal_event
    p["termination"]["event"] = terminal_event(p)
    return p


def contract(p):
    from datafarm.judge.contract_binding import observation_spec

    setup = p["setup"]
    binding = {
        k: setup[k]
        for k in (
            "node_ids",
            "task_id",
            "task_revision",
            "task_ref",
            "scene_ref",
            "request_ref",
            "original_request_ref",
        )
    }
    public = {
        "profile": "datafarm.cap.public-task/1",
        "task_id": setup["task_id"],
        "task_revision": setup["task_revision"],
        "request_id": "request.a",
        "request_sha256": setup["request_ref"]["sha256"],
        "scene_id": "scene.a",
        "name": "Task",
        "instruction": "Reach then return",
        "roles": [{"role": "object", "node_id": "object.a", "frame_id": "world"}],
        "goals": [{"id": "goal", "text": "Reach then return"}],
        "constraints": [],
        "forbidden_shortcuts": [],
        "parameters": [],
        "api": {"move": "measured movement"},
        "program_contract": {
            "entry_point": "run",
            "signature": "run(actions)",
            "return": "None",
            "allowed_imports": ["math"],
            "action_semantics": "bounded measured motion",
            "observation_mode": "privileged_state",
        },
        "observations": [
            {
                "id": "pose",
                "availability": "available",
                "unit": "m",
                "frame_id": "world",
            }
        ],
        "control_budgets": {"max_actions": 20, "max_steps": 200, "max_wall_s": 30},
        "frame_ids": ["world"],
        "joint_facts": [],
    }
    obs = observation_spec(p, public, binding)
    return {
        "schema_version": "task-contract/1",
        "source_binding": binding,
        "observations": obs,
        "conditions": [
            {
                "id": "goal",
                "evidence_fields": [
                    evidence_path(["state_trace", "entities", "object.a", "position_m"])
                ],
            }
        ],
        "thresholds": {},
    }


def test_worker_current_one():
    p = data()
    c = contract(p)
    v = run_source(
        "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': all(s['entities']['object.a']['position_m'][0] == 0 for s in episode['state_trace'])}, {}, 'measured')",
        project_episode(p),
        c,
        {},
    )
    assert v["outcome"] == "success", v


def test_worker_input_limit_is_configurable_and_enforced(monkeypatch):
    p = data()
    c = contract(p)
    source = "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'measured')"
    episode = project_episode(p)
    # A long trace well past the old fixed 32 MiB input passes under the default limit.
    padding = {"pad": "x" * (40 * 1024 * 1024)}
    big = {**episode, "events": [*episode["events"], padding]}
    assert run_source(source, big, c, {})["outcome"] == "success"
    monkeypatch.setenv("DATAFARM_JUDGE_MAX_INPUT_MIB", "16")
    monkeypatch.setenv("DATAFARM_JUDGE_MEMORY_MIB", "256")
    refused = run_source(source, big, c, {})
    assert refused["outcome"] == "error" and "16 MiB worker input limit" in refused["reason_code"]
    monkeypatch.setenv("DATAFARM_JUDGE_MAX_INPUT_MIB", "4096")  # out of range is refused, not applied
    assert "Invalid judge worker input limit" in run_source(source, episode, c, {})["reason_code"]


def test_keyframe_case_expands_to_a_valid_source_bound_episode():
    # The reviewer writes keyframes; the host fills the format from the recorded first state.
    from datafarm.judge.keyframes import expand_case
    from datafarm.judge.protocol import JudgeError
    p = data()
    template = project_episode(p)
    node = template["node_ids"][-1]
    first = template["state_trace"][0]["entities"][node]
    lifted = [first["position_m"][0], first["position_m"][1], first["position_m"][2] + 0.5]
    spec = {"steps": 6, "keyframes": [{"control_step": 0},
                                      {"control_step": 3, "entities": {node: {"position_m": lifted}}}]}
    episode = expand_case(json.dumps(spec), template)
    validate_input(episode, contract(p))
    states = episode["state_trace"]
    assert len(states) == 7 and len(episode["actions"]) == 6
    assert [s["entities"][node]["position_m"] for s in states[2:5]] == [first["position_m"], lifted, lifted]
    for name, link in first["links"].items():
        moved = states[6]["entities"][node]["links"][name]["position_m"]
        assert [round(b - a, 9) for a, b in zip(link["position_m"], moved)] == [0, 0, 0.5]
    for bad in ({"steps": 2, "keyframes": [{"control_step": 3}]},
                {"steps": 2, "keyframes": [{"control_step": 0, "entities": {"object.ghost": {}}}]},
                {"steps": 2, "keyframes": [{"control_step": 1}, {"control_step": 1}]}):
        with pytest.raises(JudgeError):
            expand_case(json.dumps(bad), template)


def test_missing_sensor_error():
    p = data()
    c = contract(p)
    c["conditions"][0]["evidence_fields"] = [evidence_path(["contacts", "rows"])]
    v = run_source(
        "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'measured')",
        project_episode(p),
        c,
        {},
    )
    assert v["outcome"] == "error" and v["success"] is None


def test_cross_scene():
    p = data()
    c = contract(p)
    c["source_binding"]["scene_ref"] = {}
    with pytest.raises(ValueError):
        validate_input(project_episode(p), c)


def test_aborted():
    p = data()
    p["termination"]["status"] = "aborted"
    seal_fixture(p)
    v = run_source(
        "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'measured')",
        project_episode(p),
        contract(p),
        {},
    )
    assert v["outcome"] == "aborted" and v["success"] is None


def test_request_task_normalization():
    import tempfile
    from datafarm.task.planning import compile_table
    from datafarm.kernel.artifacts import ArtifactRef

    with tempfile.TemporaryDirectory() as d:
        store, _, scene, _, context, proposal = planning_fixture(Path(d))
        table, _ = compile_table(
            store, context, proposal, created_at="2026-11-17T00:00:00Z"
        )
        entry = table["tasks"][0]
        task = store.load(ArtifactRef.from_dict(entry["task_ref"]))
        normal = normalize_task(task)
        assert (
            normal["task_id"] == task["payload"]["task_id"]
            and normal["task_version"] == task["payload"]["task_revision"]
        )
        assert set(r["id"] for r in normal["requirements"]) == set(
            task["payload"]["requirement_ids"]
        )


@pytest.mark.parametrize("fault,reason", [
    (None, None),
    ("missing_units", "Invalid independent case independent.good"),
    ("bad_json", "episode_json is not JSON"),
    ("aborted", "Physical control cannot be aborted"),
    ("wrong_label", "independent.good expected=success actual=failure"),
])
def test_one_freeze_binding_and_evaluation(tmp_path, monkeypatch, fault, reason, scene_mutation_phase=0, runtime_config=None):
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.task.planning import compile_table
    from datafarm.cap.public_task import project_public_task
    from datafarm.judge.contract_binding import (
        source_binding,
        observation_spec,
        bind_contract,
        evaluate_episode,
    )
    from datafarm.judge.protocol import build_input, sha
    from datafarm.judge.compiler import JudgeCompiler
    from datafarm.expert.episode import EpisodeRecorder
    from datafarm.kernel.io import sha256_json

    store, _, scene, cap, context, proposal = planning_fixture(tmp_path)
    graph = store.load(ArtifactRef.from_dict(scene))
    if runtime_config is not None:
        from datafarm.ir.scene_graph import NATIVE_MUJOCO_BACKEND
        graph["backend"] = deepcopy(NATIVE_MUJOCO_BACKEND)
    graph["runtime_profile"] = store.put_json(
        "sim.runtime-profile", {"physics_dt_s": 0.1} if runtime_config is None else runtime_config
    ).to_dict()
    scene = store.put_json("ir.scene-graph", graph).to_dict()
    cap["scene_ref"] = scene
    from datafarm.task.planning import load_scene_group, build_context

    context = build_context(
        context["request"],
        context["request_ref"],
        context["scene_group_id"],
        load_scene_group(store, [scene], [cap]),
    )
    table, _ = compile_table(
        store, context, proposal, created_at="2026-11-17T00:00:00Z"
    )
    entry = table["tasks"][0]
    task = store.load(ArtifactRef.from_dict(entry["task_ref"]))
    binding = source_binding(store, entry["task_ref"], scene)
    public = project_public_task(
        task["payload"],
        entry,
        context["request"],
        context["request_ref"],
        context["members"][0],
    )
    p = data()
    p["setup"].update(binding)
    p["setup"]["runtime_ref"] = store.load(ArtifactRef.from_dict(scene))[
        "runtime_profile"
    ]
    runtime = store.load(ArtifactRef.from_dict(p["setup"]["runtime_ref"]))
    p["setup"]["control_dt_s"] = runtime.get("control_dt_s", runtime["physics_dt_s"])
    if runtime_config is not None:
        p["setup"]["control_profile"] = deepcopy(runtime["control_profile"])
    p["setup"]["expert_ref"] = store.put_bytes(
        "expert", b"def run(actions): pass", media_type="text/x-python"
    ).to_dict()
    # Exemplar covers all actual A scene nodes; node identities are never renamed.
    nodes = binding["node_ids"]
    p["setup"]["node_ids"] = nodes
    for i, state in enumerate(p["state_trace"]):
        state["time_s"] = i * p["setup"]["control_dt_s"]
        state["entities"] = {n: deepcopy(f.reading()) for n in nodes}
    seal_fixture(p)  # final setup/clock/entity construction precedes sealing
    goal_node = nodes[-1]
    obs = observation_spec(p, public, binding)
    field = evidence_path(["state_trace", "entities", goal_node, "position_m"])
    assert field in obs["available_fields"]
    dev_case = {"id": "dev.recorded", "expected_outcome": "success", "violates": [],
                "episode": project_episode(p)}
    inputs = build_input(task, store.load(ArtifactRef.from_dict(scene)), obs, [dev_case])
    ids = [r["id"] for r in inputs["task"]["requirements"]]
    if scene_mutation_phase:
        from datafarm.judge.protocol import file_sha
        case_scene_path = tmp_path / 'case-scene.json'
        case_scene_path.write_text(json.dumps(inputs['scene']), encoding='utf-8')
        case_scene_reference = {'path': case_scene_path.name, 'sha256': file_sha(case_scene_path)}
    candidate = {
        "source": "def evaluate(episode, task_contract, scene_metadata):\n    return result({r['id']: episode['state_trace'][-1]['entities'][episode['node_ids'][-1]]['position_m'][0] == 0 for r in task_contract['conditions']}, {}, 'measured')",
        "conditions": [
            {
                "id": r,
                "requirement_ids": [r],
                "description": r,
                "measurement": "measured pose",
                "unit": "m",
                "threshold_ids": [],
                "evidence_fields": [field],
            }
            for r in ids
        ],
        "thresholds": [
            {
                "id": k,
                "value": v["value"],
                "unit": v["unit"],
                "origin": "provided",
                "basis": v["basis"],
                "requirement_ids": v["requirement_ids"],
            }
            for k, v in inputs["task"]["provided_thresholds"].items()
        ],
        "required_capabilities": [],
        "missing_inputs": [],
    }
    positive = project_episode(p)
    moved = list(positive["state_trace"][0]["entities"][goal_node]["position_m"])
    moved[0] = 1
    negative = deepcopy(positive)
    negative.pop("source_termination_event", None)  # newly constructed synthetic counterexample
    negative["state_trace"][-1]["entities"][goal_node]["position_m"][0] = 1
    bad = {"steps": 1, "keyframes": [{"control_step": 0},
                                     {"control_step": 1, "entities": {goal_node: {"position_m": moved}}}]}

    if scene_mutation_phase:
        inputs['development_cases'] = [{'id':'host.scene', 'episode':positive,
            'expected_outcome':'success', 'violates':[], 'scene_metadata_ref':case_scene_reference}]
        import datafarm.judge.compiler as compiler_module
        actual_test_cases = compiler_module.test_cases
        phases = []
        def mutation_test_cases(*args, **kwargs):
            result = actual_test_cases(*args, **kwargs)
            phases.append(len(phases)+1)
            if len(phases) == scene_mutation_phase:
                case_scene_path.write_text(json.dumps({'changed':True}), encoding='utf-8')
            return result
        monkeypatch.setattr(compiler_module, 'test_cases', mutation_test_cases)
    review_positive = deepcopy(negative if fault == "wrong_label" else positive)
    if fault == "missing_units":
        del review_positive["units"]
    if fault == "aborted":
        review_positive["termination"]["status"] = "aborted"
        review_positive.pop("source_termination_event", None)  # intentional synthetic abort
    review_json = "{" if fault == "bad_json" else json.dumps(review_positive)
    incomplete = deepcopy(positive)
    del incomplete["units"]

    class Provider:
        fingerprint = "local-current-one-fixture"
        same_session = False
        blocking_issue = False

        def complete(self, role, payload):
            if role == "judge_author":
                value = deepcopy(candidate)
            else:
                value = {
                    "verdict": "pass",
                    "condition_checks": [
                        {
                            "condition_id": i,
                            "faithful": True,
                            "thresholds_supported": True,
                            "observables_sufficient": True,
                            "reason": "local scripted check",
                        }
                        for i in ids
                    ],
                    "independent_cases": [
                        {
                            "id": "independent.good",
                            "episode_json": review_json,
                            "expected_outcome": "success",
                            "violates": [],
                        },
                        {
                            "id": "independent.error",
                            "episode_json": json.dumps(incomplete),
                            "expected_outcome": "error",
                            "violates": [],
                        },
                        {
                            "id": "independent.bad",
                            "keyframes_json": __import__("json").dumps(bad),
                            "expected_outcome": "failure",
                            "violates": ids,
                        },
                    ],
                    "issues": [],
                }
            # Explicit scripted fixture; never relabeled production model independence.
            if role == "judge_reviewer" and self.blocking_issue:
                value["issues"] = ["blocking defect"]
            receipt = {
                "sessions": [
                    (
                        "local.author"
                        if role == "judge_author" or self.same_session
                        else "local.reviewer"
                    )
                ],
                "status": "complete",
                "decision_sha256": sha256_json(value),
            }
            return value, {
                "kind": "scripted_fixture",
                "role": role,
                "receipt": receipt,
                "response_sha256": sha256_json(value),
                "events_sha256": "a" * 64,
            }

    from datafarm.entry import judge_cli

    monkeypatch.setattr(judge_cli, "build_provider", lambda config: Provider())
    work = tmp_path / "judge-work"
    args = ["build", "--work", str(work), "--max-candidates", "1"]
    for name, value in {"task": task, "scene": store.load(ArtifactRef.from_dict(scene)),
                        "observations": obs, "cases": inputs["development_cases"], "provider-config": {}}.items():
        path = tmp_path / (name + ".json")
        path.write_text(json.dumps(value), encoding="utf-8")
        args.extend(["--" + name, str(path)])
    if scene_mutation_phase:
        args.extend(['--case-scene-root', str(tmp_path)])
    code = judge_cli.main(args)
    result = json.loads((work / "build.json").read_text(encoding="utf-8"))
    if scene_mutation_phase > 0:
        assert code == 2 and result['status'] == 'validation_failed', result
        assert 'Dependency differs from original pin' in result['attempts'][0]['reason']
        assert not (work/'candidate-01/frozen/freeze.json').exists()
        assert len(phases) == 2
        return
    if reason:
        assert code == 2 and result["status"] == "validation_failed", result
        assert reason in result["attempts"][0]["reason"]
        assert (work / "candidate-01" / "all-tests.json").exists() == (fault == "wrong_label")
        return
    assert code == 0, result
    assert result["status"] == "frozen", result
    bundle = Path(result["bundle"])
    anchor = result["freeze_ref"]["sha256"]
    ref = bind_contract(
        store, entry["task_ref"], scene, bundle, anchor, allow_fixture=True
    )
    p["setup"]["task_contract_ref"] = ref.to_dict()
    rec = EpisodeRecorder(p["setup"], max_steps=3, max_bytes=2000000)
    rec.initial(p["state_trace"][0])
    rec.input({"joint": 0.1}, {"joint": 0.1}, {})
    rec.measured(p["state_trace"][1])
    payload = rec.finish("completed", "done")
    ep = store.put_document(rec.document(payload, created_at="2026-11-17T00:00:00Z"))
    if runtime_config is not None:
        return store, ep.to_dict(), ref.to_dict(), bundle, anchor
    with pytest.raises(ValueError):
        bind_contract(store, entry["task_ref"], scene, bundle, anchor)
    receipt, _ = evaluate_episode(
        store, ep.to_dict(), ref.to_dict(), bundle, anchor, allow_fixture=True
    )
    assert receipt["result"]["outcome"] == "success", receipt
    if scene_mutation_phase == -1:
        from datafarm.judge.compiler import verify_bundle
        verify_bundle(bundle, anchor, allow_fixture=True)
        copied = bundle / 'dependencies' / ('case-scene-' + case_scene_reference['sha256'])
        assert copied.read_bytes() == case_scene_path.read_bytes()
        return
    # A changed runtime implementation must never reuse this frozen source version.
    from datafarm.judge.compiler import verify_bundle

    with pytest.raises((ValueError, RuntimeError)):
        evaluate_episode(
            store, ep.to_dict(), {**ref.to_dict(), "sha256": "0" * 64}, bundle, anchor
        )
    from datafarm.judge.contract_binding import verify_contract

    original_authority = store.load(ref)
    changed = deepcopy(original_authority)
    changed["conditions"][0]["description"] = "altered"
    altered = store.put_json("judge-episode-contract", changed)
    with pytest.raises(ValueError, match="portable authority"):
        verify_contract(store, altered.to_dict(), allow_fixture=True)
    changed = deepcopy(original_authority)
    key = next(iter(changed["thresholds"]))
    changed["thresholds"][key]["value"] += 1
    altered = store.put_json("judge-episode-contract", changed)
    with pytest.raises(ValueError, match="portable authority"):
        verify_contract(store, altered.to_dict(), allow_fixture=True)
    for key in ("value", "unit", "basis", "requirement_ids"):
        changed = deepcopy(candidate)
        changed["thresholds"][0][key] = {
            "value": 999,
            "unit": "different",
            "basis": "different",
            "requirement_ids": [ids[-1]],
        }[key]
        assert changed["thresholds"][0][key] != candidate["thresholds"][0][key]
        with pytest.raises(ValueError):
            validate_candidate(changed, inputs)
    changed = deepcopy(task)
    changed["payload"]["demand"] = "changed request semantics"
    with pytest.raises(ValueError):
        build_input(changed, store.load(ArtifactRef.from_dict(scene)), obs, [])
    for flag in ("same_session", "blocking_issue"):
        provider = Provider()
        setattr(provider, flag, True)
        rejected = JudgeCompiler(provider, max_candidates=1).build(
            inputs, tmp_path / flag
        )
        assert rejected["status"] != "frozen", rejected
        assert not (
            tmp_path / flag / "candidate-01" / "frozen" / "freeze.json"
        ).exists()
    # Runtime/dependency updates produce a new identity, never overwrite an old work.
    dependency = tmp_path / "dependency.txt"
    dependency.write_text("first")
    first = JudgeCompiler(Provider(), max_candidates=1).build(
        inputs, tmp_path / "with-dep", {"sensor": dependency}
    )
    dependency.write_text("second")
    with pytest.raises(ValueError, match="changed"):
        JudgeCompiler(Provider(), max_candidates=1).build(
            inputs, tmp_path / "with-dep", {"sensor": dependency}
        )
    second = JudgeCompiler(Provider(), max_candidates=1).build(
        inputs, tmp_path / "with-new-dep", {"sensor": dependency}
    )
    assert (
        first["identity"] != second["identity"]
        and first["freeze_ref"] != second["freeze_ref"]
    )
    with pytest.raises(ValueError, match="dependency changed"):
        verify_bundle(
            first["bundle"], first["freeze_ref"]["sha256"], allow_fixture=True
        )


def test_obsolete_judge_two_and_old_one_rejected():
    from datafarm.judge.protocol import build_input, JudgeError

    with pytest.raises(ValueError):
        normalize_task({"task_id": "legacy", "instruction": "move"})
    p = data()
    c = contract(p)
    ep = project_episode(p)
    for version in ("judge-episode/2", "old"):
        with pytest.raises(ValueError):
            validate_input({**ep, "schema_version": version}, c)
    with pytest.raises(ValueError):
        validate_input(ep, {**c, "schema_version": "task-contract/2"})


def test_nonfinite_and_missing_full_measurement():
    p = data()
    c = contract(p)
    ep = project_episode(p)
    ep["state_trace"][1]["entities"]["object.a"]["position_m"][0] = float("nan")
    with pytest.raises(ValueError):
        validate_input(ep, c)


def test_reasoning_and_source_contract_prompt_kept():
    from datafarm.judge.provider import REVIEWER, RUNTIME_CONTRACT

    assert "For verdict=pass, issues MUST be []" in REVIEWER
    assert "Your sole output is the structured REVIEW object" in REVIEWER
    assert "judge-episode/2" not in RUNTIME_CONTRACT


def test_error_not_task_failure():
    p = data()
    p["termination"]["status"] = "error"
    seal_fixture(p)
    v = run_source(
        "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'measured')",
        project_episode(p),
        contract(p),
        {},
    )
    assert v["outcome"] == "error" and v["success"] is None


@pytest.mark.parametrize("status", ["aborted", "failed", "error", "timeout"])
def test_partial_execution_is_unscored(status):
    p = data()
    c = contract(p)
    p["termination"].update(status=status, trace_complete=False)
    p["state_trace"] = p["state_trace"][:1]
    p["contacts"] = p["contacts"][:1]
    seal_fixture(p)
    ep = project_episode(p)
    source = "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'not executed')"
    result = run_source(source, ep, c, {})
    assert (
        result["outcome"] == ("aborted" if status == "aborted" else "error")
        and result["success"] is None
    )


@pytest.mark.parametrize("status", ["aborted", "failed", "error", "timeout"])
def test_invalid_source_not_masked_by_interruption(status):
    p = data()
    c = contract(p)
    ep = project_episode(p)
    ep["termination"].update(status=status, reason_code=status)
    ep["scene_ref"]["sha256"] = "0" * 64
    source = "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'not executed')"
    result = run_source(source, ep, c, {})
    assert result["outcome"] == "error" and result["success"] is None


@pytest.mark.parametrize("field", ["trace_complete", "reason"])
def test_execution_metadata_cannot_fake_completion(field):
    p = data()
    c = contract(p)
    ep = project_episode(p)
    ep["termination"][field] = "true" if field == "trace_complete" else "aborted"
    with pytest.raises(ValueError):
        validate_input(ep, c)


@pytest.mark.parametrize('phase', [1, 2])
def test_case_scene_mutation_real_build_phases(tmp_path, monkeypatch, phase):
    test_one_freeze_binding_and_evaluation(tmp_path, monkeypatch, None, None, scene_mutation_phase=phase)


def test_explicit_case_scene_real_fixture_freeze(tmp_path, monkeypatch):
    test_one_freeze_binding_and_evaluation(tmp_path, monkeypatch, None, None, scene_mutation_phase=-1)

@pytest.mark.parametrize("channel", ["roles", "joint_facts"])
def test_observation_public_nodes_must_belong_to_source_scene(channel):
    from datafarm.judge.episode_input import validate_observation_spec
    c = contract(data())
    obs = c["observations"]
    if channel == "roles":
        obs["public_task"]["roles"][0]["node_id"] = "object.unrelated"
    else:
        obs["public_task"]["joint_facts"] = [{
            "node_id": "object.unrelated", "name": "hinge", "type": "revolute",
            "unit": "rad", "limits": {"lower": -1, "upper": 1},
        }]
    with pytest.raises(ValueError, match="source scene nodes"):
        validate_observation_spec(obs)


@pytest.fixture(scope="module")
def native_clock_episode(tmp_path_factory):
    """Real source-bound fixture freeze; no production author/reviewer claim."""
    runtime = {
        "backend": "mujoco_native", "version": "3.12.0", "substeps": 8,
        "physics_dt_s": 1 / 960, "control_dt_s": 1 / 120,
        "control_profile": {"dt_s": 1 / 120}, "solver": {"impratio": 2.0},
    }
    with pytest.MonkeyPatch.context() as monkeypatch:
        return test_one_freeze_binding_and_evaluation(
            tmp_path_factory.mktemp("native-judge-clock"), monkeypatch, None, None,
            runtime_config=runtime
        )


def test_native_judge_accepts_source_bound_substep_clock(native_clock_episode):
    from datafarm.judge.contract_binding import evaluate_episode

    store, episode, authority, bundle, anchor = native_clock_episode
    receipt, reference = evaluate_episode(
        store, episode, authority, bundle, anchor, allow_fixture=True
    )
    assert receipt["result"]["outcome"] == "success"
    assert receipt["qualification"] == "software_fixture"
    assert store.load(reference) == receipt


@pytest.mark.parametrize("field,value", [
    ("physics_dt_s", 1 / 1000), ("physics_dt_s", 0), ("physics_dt_s", -1),
    ("physics_dt_s", float("nan")), ("physics_dt_s", float("inf")),
    ("physics_dt_s", True), ("physics_dt_s", "0.001"),
    ("control_dt_s", 1 / 60), ("control_dt_s", float("nan")),
    ("substeps", 7), ("substeps", 0), ("substeps", -8),
    ("substeps", 8.0), ("substeps", True), ("substeps", None),
    pytest.param("substeps", 10 ** 400, id="overflowing-substeps"),
    ("backend", "newton_mjwarp"), ("version", "3.11.0"), ("solver", None),
    ("control_profile", {"dt_s": 1 / 960}),
    ("control_profile", {"dt_s": True}),
])
def test_native_judge_rejects_invalid_bound_runtime(field, value):
    from datafarm.judge.contract_binding import _verify_runtime_clock
    from datafarm.ir.scene_graph import NATIVE_MUJOCO_BACKEND

    runtime = {
        "backend": "mujoco_native", "version": "3.12.0", "substeps": 8,
        "physics_dt_s": 1 / 960, "control_dt_s": 1 / 120,
        "control_profile": {"dt_s": 1 / 120}, "solver": {},
    }
    setup = {"control_dt_s": 1 / 120, "control_profile": deepcopy(runtime["control_profile"]),
             "runtime_ref": f.REF("sim.runtime-profile")}
    graph = {"backend": NATIVE_MUJOCO_BACKEND, "runtime_profile": setup["runtime_ref"]}
    runtime[field] = value
    with pytest.raises(ValueError, match="native"):
        _verify_runtime_clock(graph, runtime, setup)


@pytest.mark.parametrize("field,value", [
    ("solver", {"impratio": 3.0}), ("substeps", 4), ("backend", "newton_mjwarp"),
])
def test_native_judge_rejects_runtime_drift(native_clock_episode, field, value):
    from datafarm.judge.contract_binding import evaluate_episode
    from dataclasses import replace
    from datafarm.kernel.artifacts import ArtifactRef

    store, episode, authority, bundle, anchor = native_clock_episode
    document = store.document(ArtifactRef.from_dict(episode))
    payload = deepcopy(document.payload)
    old_ref = payload["setup"]["runtime_ref"]
    changed = store.load(ArtifactRef.from_dict(old_ref))
    changed[field] = value
    new_ref = store.put_json("sim.runtime-profile", changed)
    payload["setup"]["runtime_ref"] = new_ref.to_dict()
    # Supply exact Episode evidence too: provenance must still reject the drift.
    altered = replace(
        document,
        evidence=tuple(new_ref if ref.to_dict() == old_ref else ref for ref in document.evidence),
        payload=payload,
    )
    with pytest.raises(ValueError, match="clock/runtime differs"):
        evaluate_episode(store, store.put_document(altered).to_dict(), authority,
                         bundle, anchor, allow_fixture=True)


def test_native_judge_cannot_use_fixture_freeze_for_production(native_clock_episode):
    from datafarm.judge.contract_binding import evaluate_episode

    store, episode, authority, bundle, anchor = native_clock_episode
    with pytest.raises(ValueError, match="production authority"):
        evaluate_episode(store, episode, authority, bundle, anchor)


@pytest.mark.parametrize("dt,accepted", [(0.1, True), (1 / 960, False)])
def test_isaac_judge_keeps_physics_clock_semantics(dt, accepted):
    from datafarm.judge.contract_binding import _verify_runtime_clock
    from datafarm.ir.scene_graph import BACKEND

    # Newton's internal solver substeps must not reinterpret the Episode clock.
    graph = {"backend": BACKEND}
    runtime = {"physics_dt_s": dt, "control_dt_s": 0.1, "solver": {"num_substeps": 8}}
    setup = {"control_dt_s": 0.1}
    if accepted:
        _verify_runtime_clock(graph, runtime, setup)
    else:
        with pytest.raises(ValueError, match="clock/runtime differs"):
            _verify_runtime_clock(graph, runtime, setup)


@pytest.mark.parametrize("fault", ["control_clock", "control_profile", "runtime_ref", "backend"])
def test_native_judge_rejects_setup_and_backend_mismatch(fault):
    from datafarm.judge.contract_binding import _verify_runtime_clock
    from datafarm.ir.scene_graph import NATIVE_MUJOCO_BACKEND

    runtime = {
        "backend": "mujoco_native", "version": "3.12.0", "substeps": 8,
        "physics_dt_s": 1 / 960, "control_dt_s": 1 / 120,
        "control_profile": {"dt_s": 1 / 120}, "solver": {},
    }
    setup = {"control_dt_s": 1 / 120, "control_profile": deepcopy(runtime["control_profile"]),
             "runtime_ref": f.REF("sim.runtime-profile")}
    graph = {"backend": deepcopy(NATIVE_MUJOCO_BACKEND), "runtime_profile": setup["runtime_ref"]}
    if fault == "control_clock":
        setup["control_dt_s"] = 1 / 960
    elif fault == "control_profile":
        setup["control_profile"] = {"dt_s": 1 / 120, "changed_solver_budget": 1}
    elif fault == "runtime_ref":
        setup["runtime_ref"] = {**setup["runtime_ref"], "kind": "unbound-runtime"}
    else:
        graph["backend"]["version"] = "unknown"
    with pytest.raises(ValueError, match="native"):
        _verify_runtime_clock(graph, runtime, setup)


@pytest.mark.parametrize("substeps", [1, 4, 8])
def test_native_judge_uses_bound_integer_substeps_not_fixed_hardware(substeps):
    from datafarm.judge.contract_binding import _verify_runtime_clock
    from datafarm.ir.scene_graph import NATIVE_MUJOCO_BACKEND

    runtime = {
        "backend": "mujoco_native", "version": "3.12.0", "substeps": substeps,
        "physics_dt_s": (1 / 120) / substeps, "control_dt_s": 1 / 120,
        "control_profile": {"dt_s": 1 / 120}, "solver": {},
    }
    setup = {"control_dt_s": 1 / 120, "control_profile": runtime["control_profile"],
             "runtime_ref": f.REF("sim.runtime-profile")}
    graph = {"backend": NATIVE_MUJOCO_BACKEND, "runtime_profile": setup["runtime_ref"]}
    _verify_runtime_clock(graph, runtime, setup)
