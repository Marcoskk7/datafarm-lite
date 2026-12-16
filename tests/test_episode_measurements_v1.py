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


def test_cooked_geometry_uses_runtime_vertices_not_centres(tmp_path, monkeypatch):
    import numpy as np
    from types import SimpleNamespace as S
    from datafarm.adapters.sim.newton_measurements import cooked_geometry, NewtonMeasurementCapture
    from datafarm.kernel.store import ArtifactStore
    from datafarm.kernel.measurement_geometry_codec import resolve_binary_geometry_world
    c = NewtonMeasurementCapture([], store=ArtifactStore(tmp_path))
    # Software box geometry fixture only; native plane enum lookup is isolated.
    import sys
    monkeypatch.setitem(sys.modules, "mujoco", S(mjtGeom=S(mjGEOM_PLANE=101)))
    model = S(ngeom=1, geom_type=np.array([6]), geom_size=np.array([[1., 2., 3.]]), geom_bodyid=[1])
    solver = S(mj_model=model, mjc_geom_to_newton_shape=[[0]],
               mjw_model=S(geom_pos=[[[0, 0, 0]]], geom_quat=[[[1, 0, 0, 0]]]))
    backend = S(shape_body=[0], body_label=['object'])
    g = cooked_geometry(solver, [], backend_model=backend,
                        output=S(body_q=[[10, 20, 30, 0, 0, 0, 1]]), capture=c)
    shape = g['shapes'][0]
    assert shape['availability'] == 'available'
    assert 'vertices_world_m' not in shape
    transforms = [{'control_step': 0, 'substep_index': 0, 'time_s': .1,
                   'shapes': [{k: shape[k] for k in ('geometry_id', 'body_pose', 'shape_transform', 'source_mapping')}]}]
    value = resolve_binary_geometry_world(c.store, c.geometry_catalog, transforms, shape['geometry_id'],
        control_step=0, substep_index=0, action_count=1, substeps=1, control_dt_s=.1)
    vertices = value['vertices_world_m']
    assert vertices.shape == (8, 3)
    np.testing.assert_array_equal(vertices.min(axis=0), [9, 18, 27])
    np.testing.assert_array_equal(vertices.max(axis=0), [11, 22, 33])
    assert not shape['post_integration_pose_verified']

def test_trace_tamper_rejected_after_projection():
    from datafarm.judge.episode_input import validate_input
    from test_b_judge_episode import contract
    ep = episode(); ep["episode_measurements"] = bind_measurements(ep, capture())
    projected = project_episode(ep); c = contract(ep)
    projected["state_trace"][0]["entities"]["object.a"]["position_m"][0] += .01
    with pytest.raises(ValueError, match="binding"):
        validate_input(projected, c)


def test_backend_reset_and_exception_restore(monkeypatch, tmp_path):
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
    from datafarm.kernel.store import ArtifactStore
    c=NewtonMeasurementCapture(['robot'], store=ArtifactStore(tmp_path)); seen=[]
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

@pytest.mark.parametrize('status', ['failed','timeout','error'])
def test_normal_judge_diagnostic_entry_preserves_failure(status):
    from datafarm.judge.execution import run_source
    from test_b_judge_episode import contract
    ep=episode();ep['termination']['status']=status;ep['termination']['reason_code']='ACTUAL_FAILURE'
    from test_b_judge_episode import seal_fixture
    seal_fixture(ep)
    ep['episode_measurements']=bind_measurements(ep,capture())
    source="def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {'count': len(episode['episode_measurements']['hard_substeps'])}, 'diagnostic')"
    projected=project_episode(ep);c=contract(ep)
    baseline=run_source(source,projected,c,{})
    actual=run_source(source,projected,c,{},diagnose_execution=True)
    assert actual['outcome']=='error' and actual['success'] is None
    assert actual['reason_code']==baseline['reason_code']
    assert actual['metrics']['execution_diagnostics']['metrics']['count']==2
    assert actual['metrics']['execution_diagnostics']['task_acceptance'] is False
    assert baseline['metrics']=={}


def test_diagnostic_entry_rejects_bad_measurement_source():
    from datafarm.judge.execution import run_source
    from test_b_judge_episode import contract
    ep=episode();ep['termination']['status']='timeout'
    from test_b_judge_episode import seal_fixture
    seal_fixture(ep)
    ep['episode_measurements']=bind_measurements(ep,capture())
    value=project_episode(ep);value['state_trace'][0]['entities']['object.a']['position_m'][0]=1
    source="def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'diagnostic')"
    reply=run_source(source,value,contract(ep),{},diagnose_execution=True)
    assert reply['success'] is None and 'binding' in reply['reason_code']
    assert reply['metrics']=={}

def test_source_mesh_world_mapping_is_not_root_centre(tmp_path):
    import numpy as np
    from types import SimpleNamespace as S
    from datafarm.adapters.sim.newton_measurements import NewtonMeasurementCapture
    from datafarm.kernel.store import ArtifactStore
    from datafarm.kernel.measurement_geometry_codec import resolve_binary_geometry_world
    capture = NewtonMeasurementCapture(['object'], store=ArtifactStore(tmp_path))
    points = np.array([[0., 0., 0.], [1., 2., 3.]], dtype=np.float32)
    entry = capture._publish(('source_geometry', 0), {'body_index': 0, 'node_id': 'object',
        'prim_ref': 'usd:mesh'}, 'usd_mesh', points, np.eye(4))
    capture._source_bindings = [0]
    capture.source_geometry = {'meshes': [{'geometry_id': entry['geometry_id']}]}
    actual = capture.source_world_geometry(None, S(body_q=[[5, 6, 7, 0, 0, 0, 1]]))
    shape = actual['shapes'][0]
    assert 'vertices_world_m' not in shape
    transforms = [{'control_step': 0, 'substep_index': 0, 'time_s': .1,
                   'shapes': [{k: shape[k] for k in ('geometry_id', 'body_pose', 'shape_transform', 'source_mapping')}]}]
    value = resolve_binary_geometry_world(capture.store, capture.geometry_catalog, transforms, entry['geometry_id'],
        control_step=0, substep_index=0, action_count=1, substeps=1, control_dt_s=.1)
    np.testing.assert_array_equal(value['vertices_world_m'], [[5, 6, 7], [6, 8, 10]])
    np.testing.assert_array_equal(value['vertices_world_m'].max(axis=0), [6, 8, 10])
    assert actual['coverage'] == 'complete'
    assert shape['source_mapping'] == entry['source_identity']

def test_backend_source_geometry_keeps_robot_boundary_and_source_identity(tmp_path, monkeypatch):
    import numpy as np
    from types import SimpleNamespace as S
    from datafarm.adapters.sim.newton_measurements import backend_source_geometry, NewtonMeasurementCapture
    from datafarm.kernel.store import ArtifactStore
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.kernel.measurement_geometry_codec import resolve_binary_geometry_world
    # Pure mesh representation test: isolate only the native enum lookup.
    # A non-mesh sentinel prevents this fixture from depending on GPU Newton;
    # it does not replace geometry capture, transforms or ArtifactStore reads.
    import sys
    monkeypatch.setitem(sys.modules, "newton", S(GeoType=S(PLANE=103)))
    model = S(body_label=['/World/envs/env_0/RobotAirbot/link'],
        shape_label=['/World/envs/env_0/RobotAirbot/link/mesh'], shape_body=[0], shape_type=[8],
        shape_scale=[[2, 1, 1]], shape_transform=[[0, 0, 0, 0, 0, 0, 1]],
        shape_source=[S(vertices=np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]], dtype=np.float32),
                        indices=np.array([0, 1, 2], dtype=np.int32))])
    c = NewtonMeasurementCapture(['robot.airbot'], store=ArtifactStore(tmp_path))
    value = backend_source_geometry(model, S(body_q=[[3, 4, 5, 0, 0, 0, 1]]), ['robot.airbot'], capture=c)
    shape = value['shapes'][0]
    entry = c.geometry_catalog['entries'][shape['geometry_id']]
    assert value['coverage'] == 'complete'
    assert shape['source_mapping']['node_id'] == 'robot.airbot'
    assert shape['source_mapping']['shape_ref'].startswith('usd:')
    assert entry['geometry_source'] == 'backend_source_geometry'
    transforms = [{'control_step': 0, 'substep_index': 0, 'time_s': .1,
                   'shapes': [{k: shape[k] for k in ('geometry_id', 'body_pose', 'shape_transform', 'source_mapping')}]}]
    world = resolve_binary_geometry_world(c.store, c.geometry_catalog, transforms, shape['geometry_id'],
        control_step=0, substep_index=0, action_count=1, substeps=1, control_dt_s=.1)
    np.testing.assert_array_equal(world['vertices_world_m'], [[3, 4, 5], [5, 4, 5], [3, 5, 5]])
    for name, expected in [('vertices_local', model.shape_source[0].vertices),
                           ('triangle_indices', model.shape_source[0].indices)]:
        with c.store.open_verified_file(ArtifactRef.from_dict(entry['arrays'][name]['ref'])) as handle:
            array = np.load(handle, allow_pickle=False)
        assert array.dtype == expected.dtype
        assert array.tobytes() == expected.tobytes()
    assert 'vertices_world_m' not in shape

def test_geometry_index_must_match_actual_substep():
    from datafarm.kernel.episode_measurements import bind_measurements
    ep=episode();c=capture()
    c['geometry_sample_semantics']='index into immutable hard_substeps; no duplicated geometry payload'
    c['geometry_samples']=[{**{k:r[k] for k in ('control_step','substep_index','time_s')},'hard_substep_row':i} for i,r in enumerate(c['hard_substeps'])]
    bind_measurements(ep,c)
    c['geometry_samples'][0]['hard_substep_row']=1
    with pytest.raises(ValueError,match='index'):bind_measurements(ep,c)

@pytest.mark.parametrize('failure', ['timeout','invalid_result','input_budget'])
def test_diagnostic_failure_keeps_authoritative_execution_reason(monkeypatch,failure):
    import subprocess
    from types import SimpleNamespace
    import datafarm.judge.execution as execution
    from test_b_judge_episode import contract
    ep=episode();ep['termination']['status']='timeout';ep['termination']['reason_code']='GRIPPER_NONCONVERGENCE'
    from test_b_judge_episode import seal_fixture
    seal_fixture(ep)
    ep['episode_measurements']=bind_measurements(ep,capture());value=project_episode(ep)
    source="def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'diagnostic')"
    if failure=='timeout':
        def fail(*args,**kwargs):raise subprocess.TimeoutExpired('worker',1)
        monkeypatch.setattr(execution.subprocess,'run',fail)
    elif failure=='invalid_result':
        monkeypatch.setattr(execution.subprocess,'run',lambda *args,**kwargs:SimpleNamespace(returncode=0,stdout=b'{"ok":true,"result":{}}'))
    else:
        monkeypatch.setattr(execution,'worker_limits',lambda:(10,1024))
    reply=execution.run_source(source,value,contract(ep),{},diagnose_execution=True)
    assert reply['reason_code']=='EXECUTION_TIMEOUT:GRIPPER_NONCONVERGENCE'
    assert reply['success'] is None
    assert reply['metrics']['execution_diagnostics']['availability']=='unavailable'


def test_body_affine_scale_rotation_child_scale_retained():
    import numpy as np
    from datafarm.adapters.sim.newton_measurements import rigid_affine
    rotation=np.array([[0,-1,0],[1,0,0],[0,0,1]])
    body=np.eye(4);body[:3,:3]=rotation @ np.diag([2,3,4]);body[:3,3]=[5,6,7]
    child=np.eye(4);child[:3,:3]=np.diag([.5,2,1]);child[:3,3]=[1,0,0]
    world_mesh=body @ child
    rigid=rigid_affine(body);relative=np.linalg.inv(rigid) @ world_mesh
    point=np.array([1,2,3,1])
    assert np.allclose(rigid @ relative @ point,world_mesh @ point)
    assert np.linalg.det(rigid[:3,:3])==pytest.approx(1)


def test_negative_compiled_mapping_never_selects_last_shape():
    from datafarm.adapters.sim.newton_measurements import mapped_body
    with pytest.raises(ValueError,match='mapping'):mapped_body([-1],[0,1],0,2)
    with pytest.raises(ValueError,match='mapping'):mapped_body([], [0],0,1)
    assert mapped_body([0],[-1],0,1)==-1

@pytest.mark.parametrize('value',[True,float('nan'),float('inf'),None])
def test_invalid_substep_time_rejected(value):
    ep=episode();c=capture();c['hard_substeps'][0]['time_s']=value
    with pytest.raises(ValueError,match='time'):bind_measurements(ep,c)


def test_independent_compiled_pose_checks_copied_qpos_without_advancing(monkeypatch):
    import sys
    import numpy as np
    from types import SimpleNamespace as S
    from datafarm.adapters.sim.newton_measurements import verify_compiled_pose
    class Array:
        def numpy(self): return np.array([[0.25]])
    live = Array()
    model = S(nq=1)
    calls = []
    def data(m):
        return S(qpos=np.zeros(1), geom_xpos=np.zeros((1,3)), geom_xmat=np.zeros((1,9)))
    def kinematics(m,d):
        calls.append(d.qpos.copy())
        d.geom_xpos[0] = [d.qpos[0],0,0]
        d.geom_xmat[0] = np.eye(3).flatten()
    monkeypatch.setitem(sys.modules,'mujoco',S(MjData=data,mj_kinematics=kinematics))
    geometry={'shapes':[{'geom_index':0,'position_m':[.25,0,0],'rotation_matrix':np.eye(3).flatten().tolist()}]}
    result=verify_compiled_pose(S(mj_model=model,mjw_data=S(qpos=live)),geometry)
    assert result['max_position_residual_m']==0
    assert result['max_rotation_matrix_residual']==0
    assert not result['physics_advanced'] and not result['live_solver_mutated']
    assert len(calls)==1 and live.numpy().tolist()==[[.25]]
    geometry['shapes'][0]['position_m'][0]=.5
    assert verify_compiled_pose(S(mj_model=model,mjw_data=S(qpos=live)),geometry)['max_position_residual_m']==.25


def test_independent_compiled_pose_rejects_multiworld(monkeypatch):
    import sys
    import numpy as np
    from types import SimpleNamespace as S
    from datafarm.adapters.sim.newton_measurements import verify_compiled_pose
    monkeypatch.setitem(sys.modules,'mujoco',S())
    array=S(numpy=lambda:np.zeros((2,1)))
    with pytest.raises(ValueError,match='single-world'):
        verify_compiled_pose(S(mj_model=S(nq=1),mjw_data=S(qpos=array)),{'shapes':[]})



def test_bind_measurements_detaches_capture_and_source_binding():
    ep = episode(); c = capture()
    original_ep, original_capture = deepcopy(ep), deepcopy(c)
    m = bind_measurements(ep, c)
    assert ep == original_ep and c == original_capture
    m["hard_substeps"][0]["contacts"]["rows"].append({"force": 1})
    m["units"]["length"] = "mm"
    m["source_binding"]["asset_refs"].clear()
    assert ep == original_ep and c == original_capture
    m = bind_measurements(ep, c)
    original_binding = deepcopy(m["source_binding"])
    c["hard_substeps"][1]["joints"]["joint"] = [1]
    ep["setup"]["asset_refs"].clear()
    assert m["source_binding"] == original_binding
    assert m["hard_substeps"][1]["joints"] == {}
    assert "episode_measurements" not in ep


def test_validate_measurements_returns_detached_public_result():
    ep = episode(); m = bind_measurements(ep, capture())
    original_ep, original_measurements = deepcopy(ep), deepcopy(m)
    result = validate_measurements(m, ep)
    assert result == m and result is not m
    assert ep == original_ep and m == original_measurements
    assert result["source_binding"]["asset_refs"] is not m["source_binding"]["asset_refs"]
    assert result["source_binding"]["asset_refs"] is not ep["setup"]["asset_refs"]
    result["source_binding"]["asset_refs"].clear()
    result["hard_substeps"][0]["contacts"]["rows"].append({"force": 1})
    assert ep == original_ep and m == original_measurements
    m["hard_substeps"][1]["joints"]["joint"] = [1]
    assert result["hard_substeps"][1]["joints"] == {}


def test_bind_measurements_validates_one_canonical_envelope_without_discarded_copy(monkeypatch):
    import datafarm.kernel.episode_measurements as measurements
    ep = episode(); c = capture()
    canonical_calls, copy_calls = [], []
    canonical = measurements._consume_canonical_json
    copy = measurements.deepcopy
    def checked(value):
        canonical_calls.append(value)
        return canonical(value)
    def copied(value):
        copy_calls.append(value)
        return copy(value)
    monkeypatch.setattr(measurements, "_consume_canonical_json", checked)
    monkeypatch.setattr(measurements, "deepcopy", copied)
    m = bind_measurements(ep, c)
    assert len(canonical_calls) == 1 and canonical_calls[0] is m
    assert copy_calls[0] is c
    assert len(copy_calls) == 1 + len(m["source_binding"])
    assert not any(value is m for value in copy_calls)
    canonical_calls.clear(); copy_calls.clear()
    result = validate_measurements(m, ep)
    assert len(canonical_calls) == 1 and canonical_calls[0] is m
    assert len(copy_calls) == 1 and copy_calls[0] is m
    assert result == m and result is not m


def test_measurement_bytes_and_hash_unchanged():
    from datafarm.kernel.io import canonical_json_bytes, sha256_json
    from datafarm.kernel.episode_measurements import PROFILE, episode_digest, trace_digest
    ep = episode(); c = capture()
    expected = {**deepcopy(c), "trace_sha256": trace_digest(ep), "profile": PROFILE,
                "source_episode_sha256": episode_digest(ep),
                "source_binding": {k: deepcopy(ep["setup"][k]) for k in
                                   ("episode_id", "scene_ref", "asset_refs", "runtime_ref", "source_sha256")}}
    m = bind_measurements(ep, c)
    assert canonical_json_bytes(m) == canonical_json_bytes(expected)
    assert m["profile"] == "episode-measurements/3"
    assert sha256_json(m) == "4760b495507ee9a573fb452d69cadfda62b0d1ddc568f93fa828193edc3d7f6d"
    assert canonical_json_bytes(validate_measurements(m, ep)) == canonical_json_bytes(expected)


@pytest.mark.parametrize("entry", ["bind", "validate", "clock"])
@pytest.mark.parametrize("extra, message", [
    ({"extra": float("nan")}, "non-finite float"),
    ({"extra": {"secret": "redacted"}}, "forbidden secret field"),
    ({"extra": "C:/private/data"}, "absolute filesystem path"),
    ({"extra": {1: "non-string"}}, "non-string object key"),
    ({"extra": {"path": "relative"}}, "filesystem locator field"),
    ({"extra": "https://example.com/?mutable=1"}, "credentialed or mutable URL"),
])
def test_portable_rejection_preserved_for_all_public_entries(entry, extra, message):
    from datafarm.kernel.episode_measurements import validate_sample_clock
    from datafarm.kernel.schema import SchemaError
    ep = episode(); c = capture()
    value = c if entry != "validate" else bind_measurements(ep, c)
    value.update(extra)
    original_ep, original_value = deepcopy(ep), deepcopy(value)
    with pytest.raises(SchemaError, match=message):
        if entry == "bind": bind_measurements(ep, value)
        elif entry == "validate": validate_measurements(value, ep)
        else: validate_sample_clock(value, len(ep["actions"]), ep["setup"]["control_dt_s"])
    # NaN is not equal to itself; compare the unchanged serialized inputs instead.
    import json
    assert json.dumps(value) == json.dumps(original_value)
    assert ep == original_ep


@pytest.mark.parametrize("field, message", [
    ("profile", "measurement Episode digest differs"),
    ("source_episode_sha256", "measurement Episode digest differs"),
    ("trace_sha256", "measurement trace digest differs"),
    ("source_binding", "measurement source binding differs"),
])
def test_public_validation_preserves_binding_rejection_order_and_input(field, message):
    ep = episode(); m = bind_measurements(ep, capture())
    m[field] = "wrong"
    m["units"]["length"] = "mm"
    m["extra"] = {"secret": "redacted"}
    original_ep, original_measurements = deepcopy(ep), deepcopy(m)
    with pytest.raises(ValueError, match=message): validate_measurements(m, ep)
    assert ep == original_ep and m == original_measurements


@pytest.mark.parametrize("old_profile", ["episode-measurements/1", "episode-measurements/2"])
def test_current_measurements_reject_previous_profiles(old_profile):
    ep = episode(); m = bind_measurements(ep, capture())
    m["profile"] = old_profile
    original = deepcopy(m)
    with pytest.raises(ValueError, match="measurement Episode digest differs"):
        validate_measurements(m, ep)
    assert m == original


def test_clock_rejection_precedes_portable_validation():
    from datafarm.kernel.episode_measurements import validate_sample_clock
    ep = episode(); m = bind_measurements(ep, capture())
    m["hard_substeps"][1]["time_s"] = 1
    m["extra"] = {"secret": "redacted"}
    original = deepcopy(m)
    for check in (lambda: validate_measurements(m, ep),
                  lambda: validate_sample_clock(m, len(ep["actions"]), ep["setup"]["control_dt_s"])):
        with pytest.raises(ValueError, match="substep time differs"): check()
    with pytest.raises(ValueError, match="substep time differs"): bind_measurements(ep, m)
    assert m == original


@pytest.mark.parametrize("shared", [False, True])
def test_newton_export_static_once_and_complete_dynamic_mapping(shared, tmp_path):
    import numpy as np
    from datafarm.adapters.sim.newton_measurements import NewtonMeasurementCapture
    from datafarm.kernel.store import ArtifactStore
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.kernel.measurement_geometry_codec import validate_binary_geometry_stream, resolve_binary_geometry_stream_world
    c = NewtonMeasurementCapture(['object.a'], store=ArtifactStore(tmp_path))
    c.count = 2
    vertices = np.array([[-0.0, 1., 2.5], [1., 0., 3.]], dtype=np.float64)
    channels = {}
    for source in ('cooked_geometry', 'source_geometry', 'backend_source_geometry'):
        entry = c._publish((source, 0), {'body_index': 0, 'node_id': 'object.a'},
                           'support', vertices, np.eye(4))
        channels[source] = {'shapes': [{**c._transform(entry, np.eye(4), np.eye(4)), 'availability': 'available'}]}
    c.rows = [{'control_step': 0, 'substep_index': i, 'time_s': (i + 1) * .05,
               **{key: value if shared else deepcopy(value) for key, value in channels.items()}}
              for i in range(2)]
    before = deepcopy(c.rows)
    result = c.export(episode())
    assert c.rows == before
    assert result['hard_substeps'] is not c.rows
    for raw, compact in zip(before, result['hard_substeps']):
        for source in channels:
            assert all('body_pose' not in shape and 'shape_transform' not in shape
                       for shape in compact[source]['shapes'])
    assert result['coverage'] == 'complete' and result['geometry_unavailable'] == []
    assert len(result['geometry_catalog']['entries']) == 3
    transforms = result['geometry_transforms']
    assert [(r['control_step'], r['substep_index'], r['time_s']) for r in transforms['samples']] == [(0, 0, .05), (0, 1, .1)]
    assert all(len(r['geometry_indices']) == 3 for r in transforms['samples'])
    receipt = validate_binary_geometry_stream(c.store, result['geometry_catalog'], transforms,
        action_count=1, substeps=2, control_dt_s=.1)
    assert receipt['dynamic_samples'] == 2 and receipt['world_expanded'] is False
    for gid, entry in result['geometry_catalog']['entries'].items():
        assert all(gid in [transforms['geometry_ids'][i] for i in row['geometry_indices']]
                   for row in transforms['samples'])
        with c.store.open_verified_file(ArtifactRef.from_dict(entry['arrays']['vertices_local']['ref'])) as handle:
            array = np.load(handle, allow_pickle=False)
        assert array.dtype == vertices.dtype and array.tobytes() == vertices.tobytes()
        assert np.signbit(array[0, 0])
        for substep in (0, 1):
            world = resolve_binary_geometry_stream_world(c.store, result['geometry_catalog'], transforms, gid,
                control_step=0, substep_index=substep, action_count=1, substeps=2, control_dt_s=.1)
            np.testing.assert_array_equal(world['vertices_world_m'], vertices)
    assert 'vertices_world_m' not in str(result)
    # Export uses source-bound records rather than duplicating every static array.
    assert result['hard_substeps'] is not c.rows
    assert result['geometry_catalog'] is c.geometry_catalog


def test_detached_measurement_clone_non_json_and_cycle_compatibility():
    from collections import OrderedDict
    from datafarm.adapters.sim.newton_measurements import _detached_json_clone
    value = {"tuple": ([1, 2],), "mapping": OrderedDict([("x", [3])])}
    result = _detached_json_clone(value)
    assert result == value and type(result["tuple"]) is tuple
    assert type(result["mapping"]) is OrderedDict
    result["tuple"][0].append(4)
    result["mapping"]["x"].append(5)
    assert value == {"tuple": ([1, 2],), "mapping": OrderedDict([("x", [3])])}
    cycle = []; cycle.append(cycle)
    with pytest.raises(ValueError, match="cyclic plain JSON"):
        _detached_json_clone(cycle)
