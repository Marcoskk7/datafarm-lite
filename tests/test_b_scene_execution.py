"""Real worker subprocess IPC with mocked OS wrapper, not containment."""

import json
import time
from pathlib import Path
from copy import deepcopy
from types import SimpleNamespace
import pytest
from datafarm.adapters.agent_harness import scene_execution, scene_worker
from datafarm.entry import scene_job
from datafarm.entry.scene_rollout import SceneActions


class Actions:
    def __init__(self):
        self.calls = []

    def observe(self):
        self.calls.append("observe")
        return {"robot": {"q": [0.25]}}

    def capabilities(self):
        self.calls.append("capabilities")
        return {"move_tcp": True, "move_gripper": False}

    def move_tcp(self, arg):
        self.calls.append(("tcp", arg))
        return {"status": "completed"}

    def move_gripper(self, arg):
        self.calls.append(("gripper", arg))
        return {"status": "completed"}

    def project_target(self, arg):
        self.calls.append(("project_target", arg))
        return {"in_frame": True}


@pytest.fixture
def fixture_wrapper(monkeypatch):
    # Exercise real worker IPC with an explicitly mocked OS wrapper. Not containment.
    monkeypatch.setattr(
        scene_execution, "probe_available", lambda name: (True, "software fixture")
    )
    monkeypatch.setattr(scene_execution, "wrap", lambda spec, cmd: cmd)


@pytest.mark.parametrize("class_name", [None, "Expert"])
def test_actual_worker_ipc(tmp_path, fixture_wrapper, class_name):
    file = tmp_path / "expert.py"
    source = (
        "def run(actions):\n"
        "    if not actions.capabilities()['move_tcp']:\n"
        "        raise ValueError('unexpected capability')\n"
        "    observation=actions.observe()\n"
        "    actions.move_tcp({'x':observation['robot']['q'][0]})\n"
        "    actions.move_gripper({'width_m':0.1})\n"
        "    actions.move_gripper(1)\n"
        "    if not actions.project_target({'camera_id':'camera.wrist','target_id':'object.a'})['in_frame']:\n"
        "        raise ValueError('target out of frame')\n"
    )
    if class_name:
        source = "class Expert:\n    " + source.replace("\n", "\n    ").replace(
            "def run(actions)", "def run(self,actions)"
        )
    file.write_text(source)
    actions = Actions()
    scene_execution.run_expert(
        file, actions, timeout_s=5, max_calls=6, class_name=class_name
    )
    assert actions.calls == [
        "capabilities",
        "observe",
        ("tcp", {"x": 0.25}),
        ("gripper", {"width_m": 0.1}),
        ("gripper", 1),
        ("project_target", {"camera_id": "camera.wrist", "target_id": "object.a"}),
    ]


def test_public_capabilities_are_read_only_and_reflect_host_health():
    api = SimpleNamespace(
        capabilities=lambda: dict(move_tcp=True, set_gripper=True, tcp_control={"remaining_control_steps": 50}),
        binding={"semantics": {"tcp": {"model_frame": "left_end_link"}, "gripper": {"width_range_m": [0, .08]}}},
    )
    host = SimpleNamespace(healthy=True, step_outcome_unknown=False, dt_s=1 / 120)
    actions = SceneActions(api, None, host)
    caps = actions.capabilities()
    assert caps["move_tcp"] and caps["move_gripper"]
    assert caps["tcp_model_frame"] == "left_end_link"
    caps["gripper_width_range_m"][1] = 0
    assert actions.capabilities()["gripper_width_range_m"] == [0, .08]
    host.step_outcome_unknown = True
    assert not actions.capabilities()["move_tcp"]
    assert not actions.capabilities()["move_gripper"]
    assert actions.trace([]) == []


def test_budget_observation_uses_broker_clock(tmp_path, fixture_wrapper):
    path = tmp_path / "expert.py"
    path.write_text(
        "def run(actions):\n"
        "    first=actions.observe_with_budget()\n"
        "    old=actions.observe()\n"
        "    last=actions.observe_with_budget()\n"
        "    if first['state'] != old or last['state'] != old:\n"
        "        raise ValueError('unexpected state')\n"
        "    if not 0 < last['remaining_wall_s'] < first['remaining_wall_s'] < 4:\n"
        "        raise ValueError('unexpected wall budget')\n"
    )
    actions = Actions()
    scene_execution.run_expert(
        path, actions, timeout_s=5, max_calls=3, execution_deadline=time.monotonic()+4
    )
    assert actions.calls == ["observe", "observe", "observe"]


def test_budget_rejection_is_traced_without_a_physics_step(tmp_path, fixture_wrapper):
    path = tmp_path / "expert.py"
    path.write_text(
        "def run(actions):\n"
        "    actions.report_budget_rejection({'phase': 'transfer', 'reason_code': 'WALL_BUDGET',"
        " 'required': 120, 'available': 110})\n"
    )
    host = SimpleNamespace(control_step=0, step_outcome_unknown=False)
    actions = SceneActions(None, None, host)
    scene_execution.run_expert(path, actions, timeout_s=5, max_calls=1)
    [row] = actions.trace([{"control_step": 0}])
    assert row["api"] == "report_budget_rejection"
    assert row["start_step"] == row["end_step"] == 0
    assert row["result"] == {
        "phase": "transfer", "reason_code": "WALL_BUDGET", "required": 120,
        "available": 110, "status": "rejected", "source": "expert",
    }
    assert actions.results == []


@pytest.mark.parametrize(
    "source",
    [
        "def run(actions):\n    open('private')",
        "def run(actions):\n    actions._host",
        "def run(actions):\n    import os",
        "def run(actions):\n    return getattr(actions, '__dict__')",
    ],
)
def test_worker_forbidden(source, tmp_path, fixture_wrapper):
    p = tmp_path / "expert.py"
    p.write_text(source)
    with pytest.raises((ValueError, RuntimeError)):
        scene_execution.run_expert(p, Actions(), timeout_s=2, max_calls=2)


def test_no_automatic_proot_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(
        scene_execution, "probe_available", lambda name: (False, "unavailable")
    )
    p = tmp_path / "expert.py"
    p.write_text("def run(actions):\n    pass")
    with pytest.raises(RuntimeError, match="ISOLATION_UNAVAILABLE"):
        scene_execution.run_expert(p, Actions(), timeout_s=2, max_calls=2)


@pytest.mark.parametrize("mode", ["timeout", "calls"])
def test_worker_budgets(mode, tmp_path, fixture_wrapper):
    p = tmp_path / "expert.py"
    p.write_text(
        "def run(actions):\n    while True:\n        pass"
        if mode == "timeout"
        else "def run(actions):\n    actions.observe()\n    actions.observe()"
    )
    with pytest.raises((TimeoutError, RuntimeError)):
        scene_execution.run_expert(
            p, Actions(), timeout_s=0.1 if mode == "timeout" else 2, max_calls=1
        )


@pytest.mark.parametrize("timeout", [True, 0, float("nan"), float("inf")])
def test_budget_validation(timeout, tmp_path, fixture_wrapper):
    p = tmp_path / "expert.py"
    p.write_text("def run(actions):\n    pass")
    with pytest.raises(ValueError):
        scene_execution.run_expert(p, Actions(), timeout_s=timeout, max_calls=2)


def test_job_binds_source_and_output(tmp_path, monkeypatch):
    p = tmp_path / "expert.py"
    p.write_text("def run(actions):\n    actions.observe()")
    ref = {"kind": "expert", "sha256": "a" * 64, "media_type": "text/x-python"}
    seen = []

    def factory(config, seed):
        seen.append(seed)
        return {
            "store": SimpleNamespace(load_bytes=lambda r: p.read_bytes()),
            "expert_ref": ref,
            "expert_budget": {"timeout_s": 2, "max_calls": 2},
        }

    def record(**kw):
        from b_contract_fixtures import state
        from datafarm.entry.scene_rollout import SceneActions

        host = SimpleNamespace(control_step=0, step_outcome_unknown=False, healthy=True, dt_s=0.1)

        def move_gripper(_):
            host.control_step = 1
            return {"status": "blocked", "reason_code": "GRIPPER_BLOCKED", "call_id": "grasp"}

        actions = SceneActions(SimpleNamespace(move_gripper=move_gripper),
                               SimpleNamespace(snapshot=lambda step, dt: state(step)), host)
        kw["expert_executor"](actions, p.read_bytes())
        actions.observe()
        actions.move_gripper({})
        kw["primitive_trace"].extend(actions.trace([state(0), state(1)]))
        return {"episode_ref": {"sha256": "b" * 64}, "execution_status": "completed"}

    monkeypatch.setattr(scene_job, "record_scene_episode", record)
    monkeypatch.setattr(scene_job, "run_expert", lambda *a, **kw: seen.append("expert"))
    output = tmp_path / "rollouts/A-0001/native-parent/native"
    value = scene_job.execute_job({"family": "family.a"}, factory, p, 3, "attempt.a", output)
    assert seen == [3, "expert"] and value["episode_ref"]
    assert json.loads((output / "initial-state.json").read_text()) == {
        "valid": True,
        "family": "family.a",
    }
    with pytest.raises(ValueError):
        scene_job.execute_job(
            {"family": "family.a"}, factory, p, 3, "attempt.a", output
        )


    from datafarm.cap.io import source_digest
    from datafarm.cap.search import SearchConfig, SearchRunner
    from datafarm.cap.xh import XHEngine

    for name in ("requests", "responses", "results"):
        (tmp_path / "broker" / name).mkdir(parents=True)
    engine = XHEngine(tmp_path, "Expert", "primitive.jsonl", observation_mode="privileged_state")
    code = p.read_text()
    def accept_request(kind, args):
        from datafarm.cap.io import digest, write_json
        rid = "cap-" + digest({"kind":kind, "args":args})[:32]
        reply = {"request_id":rid, "status":"accepted", "attempt_id":"A-0001"}
        write_json(tmp_path/"broker/responses"/(rid+".json"), reply)
        return reply
    monkeypatch.setattr(engine, "_request", accept_request)
    monkeypatch.setattr(engine, "_result", lambda _: {
        "attempt_id": "A-0001", "seed": 3, "expert_sha256": source_digest(code),
        "counted": True, "outcome_class": "executed", "run_dir": str(output.parent.parent),
    })
    runner = SearchRunner(None, engine, None, SearchConfig(observation_mode="privileged_state"))
    runner.self_check = (
        "def check(episode):\n"
        "    motion = episode['trace'][1]\n"
        "    return motion['call_id'] == 'grasp' and motion['after']['control_step'] == 1\n"
    )
    assert runner.execute(code, [3], "debug")["success_rate"] == 1
    assert engine.inspect("A-0001", [1])[0]["before"]["control_step"] == 0


@pytest.mark.parametrize("serialized", [False, True])
def test_scene_job_applies_host_speed_policy(tmp_path, monkeypatch, serialized):
    from datafarm.simulation.tcp_control import ControlProfile

    p = tmp_path / "expert.py"
    p.write_text("def run(actions):\n    pass\n")
    ref = {"kind": "expert", "sha256": "a" * 64, "media_type": "text/x-python"}
    profile = ControlProfile(
        dt_s=.1, bandwidth_s_inv=8, damping=.04, max_linear_speed_m_s=.2,
        max_angular_speed_rad_s=1, joint_speed_limits={"arm_joint": .2},
        position_tolerance_m=.001, orientation_tolerance_rad=.03, settle_steps=2,
        max_control_steps=30, max_total_control_steps=50, max_calls=3, max_wall_time_s=5,
    )
    resources = {
        "store": SimpleNamespace(load_bytes=lambda _: p.read_bytes()),
        "expert_ref": ref,
        "expert_budget": {"timeout_s": 2, "max_calls": 2},
        "control_profile": profile.to_dict() if serialized else profile,
    }

    def record(**kw):
        active = kw["control_profile"]
        assert active.measured_speed_policy == "report"
        assert active.joint_speed_limits == profile.joint_speed_limits
        return {"episode_ref": None}

    monkeypatch.setattr(scene_job, "record_scene_episode", record)
    scene_job.execute_job({"family": "family.a", "measured_speed_policy": "report"},
                          lambda *a, **kw: resources, p, 1, "attempt.a", tmp_path / "native")
    assert profile.measured_speed_policy == "reject"


def test_job_source_mismatch_no_execution(tmp_path, monkeypatch):
    p = tmp_path / "expert.py"
    p.write_text("def run(actions):\n    pass")
    factory = lambda config, seed: {
        "store": SimpleNamespace(load_bytes=lambda ref: b"different"),
        "expert_ref": {
            "kind": "expert",
            "sha256": "a" * 64,
            "media_type": "text/x-python",
        },
    }
    with pytest.raises(ValueError, match="snapshot"):
        scene_job.execute_job(
            {"family": "family.a"}, factory, p, 3, "attempt.a", tmp_path / "result"
        )
    assert not (tmp_path / "result").exists()


@pytest.mark.parametrize(
    "budget",
    [
        {"timeout_s": "2", "max_calls": 2},
        {"timeout_s": float("nan"), "max_calls": 2},
        {"timeout_s": 2, "max_calls": True},
        {"timeout_s": 2, "max_calls": 0},
    ],
)
def test_job_bad_budget_before_record(tmp_path, monkeypatch, budget):
    p = tmp_path / "expert.py"
    p.write_text("def run(actions): pass")
    ref = {"kind": "expert", "sha256": "a" * 64, "media_type": "text/x-python"}
    factory = lambda config, seed: {
        "store": SimpleNamespace(load_bytes=lambda _: p.read_bytes()),
        "expert_ref": ref,
        "expert_budget": budget,
    }
    monkeypatch.setattr(
        scene_job,
        "record_scene_episode",
        lambda **kw: pytest.fail("invalid budget must not reach recorder"),
    )
    with pytest.raises(ValueError):
        scene_job.execute_job(
            {"family": "family.a"}, factory, p, 3, "attempt.a", tmp_path / "result"
        )
    assert not (tmp_path / "result").exists()


def test_job_closes_resources_when_a_later_check_fails(tmp_path):
    p = tmp_path / "expert.py"
    p.write_text("def run(actions):\n    pass")
    closed = []
    factory = lambda config, seed: {
        "store": SimpleNamespace(load_bytes=lambda _: p.read_bytes()),
        "expert_ref": {"kind": "expert", "sha256": "a" * 64, "media_type": "text/x-python"},
        "expert_budget": {"timeout_s": 60},
        "close": lambda: closed.append(True),
    }
    with pytest.raises(ValueError):
        scene_job.execute_job(
            {"family": "family.a"}, factory, p, 3, "attempt.a", tmp_path / "result"
        )
    assert closed == [True]


def test_slow_host_response_timeout(tmp_path, fixture_wrapper):
    import time

    p = tmp_path / "expert.py"
    p.write_text("def run(actions):\n    actions.observe()")

    class Slow(Actions):
        def observe(self):
            time.sleep(0.15)
            return {}

    with pytest.raises(TimeoutError):
        scene_execution.run_expert(p, Slow(), timeout_s=0.1, max_calls=1)

def test_bwrap_launcher_uses_sanitized_python_runtime(tmp_path, fixture_wrapper, monkeypatch):
    """Real worker IPC, mocked wrapper: runtime env is wired without host inheritance."""
    path = tmp_path / 'expert.py'
    path.write_text('def run(actions):\n    actions.observe()\n')
    real_runtime = scene_execution.python_runtime
    real_popen = scene_execution.subprocess.Popen
    calls = []
    _, expected = real_runtime()

    def runtime():
        binds, _ = real_runtime()
        calls.append('runtime')
        return binds, expected

    def popen(*args, **kwargs):
        assert kwargs['env'] == expected
        assert 'LD_PRELOAD' not in kwargs['env'] and 'PYTHONPATH' not in kwargs['env']
        calls.append('popen')
        return real_popen(*args, **kwargs)

    monkeypatch.setenv('LD_PRELOAD', '/private/plugin.so')
    monkeypatch.setenv('PYTHONPATH', '/private/source')
    monkeypatch.setattr(scene_execution, 'python_runtime', runtime)
    monkeypatch.setattr(scene_execution.subprocess, 'Popen', popen)
    actions = Actions()
    scene_execution.run_expert(path, actions, timeout_s=5, max_calls=1)
    assert calls == ['runtime', 'popen'] and actions.calls == ['observe']
