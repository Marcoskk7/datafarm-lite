"""CPU fixtures exercise transport, identity and data dependencies, not physics quality."""
from copy import deepcopy
import pytest
from datafarm.kernel.episode_measurements import bind_measurements, validate_measurements
from datafarm.judge.episode_input import project_episode
from b_contract_fixtures import recorder, state


def episode():
    r = recorder(); r.input({}, {}, {}); r.measured(state(1))
    return r.finish("completed", "done")


def capture():
    return {"units": {"length": "m", "angle": "rad", "time": "s"}, "configured_substeps": 2,
            "coverage": "complete", "unavailable_reason": None,
            "hard_substeps": [{"control_step": 0, "substep_index": i, "time_s": (i + 1) * .05,
                               "sampling": "post_solver_step", "joints": {}, "body_com_world_m": [], "cooked_geometry": {}, "contacts": {"coverage": "complete", "rows": []}}
                              for i in range(2)], "geometry_samples": []}


def test_bound_serialized_and_projected():
    import json
    ep = episode(); ep["episode_measurements"] = bind_measurements(ep, capture())
    value = json.loads(json.dumps(ep))
    validate_measurements(value["episode_measurements"], value)
    assert project_episode(value)["episode_measurements"] == ep["episode_measurements"]


@pytest.mark.parametrize("field", ["episode_id", "scene_ref", "asset_refs", "source_sha256"])
def test_wrong_source_rejected(field):
    ep = episode(); m = bind_measurements(ep, capture()); wrong = deepcopy(ep)
    wrong["setup"][field] = "wrong"
    with pytest.raises(ValueError): validate_measurements(m, wrong)


@pytest.mark.parametrize("mutation", ["units", "time", "index", "missing", "sampling"])
def test_clock_and_coverage(mutation):
    ep = episode(); c = capture()
    if mutation == "units": c["units"]["length"] = "mm"
    if mutation == "time": c["hard_substeps"][1]["time_s"] = 1
    if mutation == "index": c["hard_substeps"][1]["substep_index"] = 0
    if mutation == "missing": c["hard_substeps"].pop()
    if mutation == "sampling": c["hard_substeps"][1]["sampling"] = "cycle_end_snapshot"
    with pytest.raises(ValueError): bind_measurements(ep, c)


def test_partial_requires_reason_and_old_episode_stays_missing():
    ep = episode(); c = capture(); c["hard_substeps"].pop(); c["coverage"] = "partial"
    with pytest.raises(ValueError): bind_measurements(ep, c)
    c["unavailable_reason"] = "INTERRUPTED"
    assert bind_measurements(ep, c)["coverage"] == "partial"
    assert "episode_measurements" not in project_episode(ep)


def test_cooked_geometry_uses_runtime_vertices_not_centres():
    import numpy as np
    from types import SimpleNamespace as S
    from datafarm.adapters.sim.newton_measurements import cooked_geometry
    class A:
        def __init__(self, v): self.v = np.array(v)
        def numpy(self): return self.v
    model = S(ngeom=1,geom_type=np.array([6]),geom_size=np.array([[1,2,3]]),geom_bodyid=[1])
    data = S(geom_xpos=A([[[10,20,30]]]),geom_xmat=A([[np.eye(3).flatten()]]))
    g = cooked_geometry(S(mj_model=model,mjw_data=data),[])
    shape = g["shapes"][0]
    assert len(shape["vertices_world_m"]) == 8
    assert shape["bbox_min_m"] == [9,18,27]
    assert shape["bbox_max_m"] == [11,22,33]

def test_trace_tamper_rejected_after_projection():
    from datafarm.judge.episode_input import validate_input
    from test_b_judge_episode import contract
    ep = episode(); ep["episode_measurements"] = bind_measurements(ep, capture())
    projected = project_episode(ep); c = contract(ep)
    projected["state_trace"][0]["entities"]["object.a"]["position_m"][0] += .01
    with pytest.raises(ValueError, match="binding"):
        validate_input(projected, c)


def test_backend_reset_and_exception_restore(monkeypatch):
    import sys
    from types import SimpleNamespace as S, ModuleType
    from datafarm.adapters.sim.newton_measurements import NewtonMeasurementCapture
    class Manager:
        _num_substeps=2; _graph_capture_pending=False; _decimation=1; _solver=object()
        @classmethod
        def _step_solver(cls, a,b,c,d,dt): return None
    class Physics:
        _cfg=S(use_cuda_graph=False)
    for name in ('isaaclab_newton', 'isaaclab_newton.physics', 'isaaclab', 'isaaclab.physics', 'isaaclab.physics.physics_manager'):
        monkeypatch.setitem(sys.modules,name,ModuleType(name))
    sys.modules['isaaclab_newton.physics'].NewtonManager=Manager
    sys.modules['isaaclab.physics.physics_manager'].PhysicsManager=Physics
    c=NewtonMeasurementCapture(['robot']); seen=[]
    def read(manager, output): seen.append(manager._solver); return {'availability':'available'}
    c.read=read; original=Manager.__dict__['_step_solver']
    with c.control_cycle(0,.1):
        Manager._step_solver(None,None,None,None,.05)
        Manager._step_solver(None,None,None,None,.05)
    Manager._solver=object()
    with pytest.raises(RuntimeError):
        with c.control_cycle(1,.1):
            Manager._step_solver(None,None,None,None,.05)
            raise RuntimeError('actual simulation error')
    assert Manager.__dict__['_step_solver'] is original
    assert seen[0] is not seen[-1]
    assert c.reason == 'SOLVER_SUBSTEP_COVERAGE_INCOMPLETE'

def test_partial_evidence_not_available():
    from datafarm.judge.episode_input import path_exists,evidence_path
    ep=episode(); c=capture();c['coverage']='partial';c['unavailable_reason']='GAP';c['hard_substeps'].pop()
    m=bind_measurements(ep,c)
    assert not path_exists({'episode_measurements':m},evidence_path(['episode_measurements','hard_substeps','time_s']))


def test_projected_clock_revalidated_even_if_checksum_recomputed():
    from datafarm.kernel.io import sha256_json
    from datafarm.judge.episode_input import validate_input
    from test_b_judge_episode import contract
    ep=episode();ep['episode_measurements']=bind_measurements(ep,capture());v=project_episode(ep)
    v['episode_measurements']['hard_substeps'][0]['time_s']=99
    v['episode_measurements_sha256']=sha256_json(v['episode_measurements'])
    with pytest.raises(ValueError,match='time'):validate_input(v,contract(ep))
