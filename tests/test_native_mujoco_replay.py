"""Native replay camera/state regressions; optional MuJoCo, no Isaac launch."""
import importlib.util
from pathlib import Path
import pytest
from datafarm.adapters.sim.mujoco_runtime import build_scene
from datafarm.ir import render_spec
from datafarm.render import plan
from test_render_isaac_plan import CONFIG, REF, graph


def test_native_plan_uses_baseline_and_native_manifest_versions():
    spec = plan.build_spec(render={"engine": "mujoco_native", "views": ["head"], "materials": 1, "lights": 1},
                           scene_graph=graph(), scene_graph_ref=REF, episode_ref=REF, config=CONFIG)
    assert spec["engine"] == "mujoco_native"
    assert spec["variants"][0]["light_set"] == []
    with pytest.raises(Exception, match="one asset-material set"):
        plan.build_spec(render={"engine": "mujoco_native", "views": ["head"], "materials": 2, "lights": 1},
                        scene_graph=graph(), scene_graph_ref=REF, episode_ref=REF, config=CONFIG)


def test_native_replay_restores_free_root_joint_and_camera_without_steps(tmp_path):
    mj = pytest.importorskip("mujoco")
    import numpy as np
    module_spec = importlib.util.spec_from_file_location("native_replay", Path(__file__).parents[1] / "tools/render_native_mujoco.py")
    module = importlib.util.module_from_spec(module_spec)
    module_spec.loader.exec_module(module)
    package = tmp_path / "package"
    package.mkdir()
    (package / "model.xml").write_text('<mujoco><worldbody><body name="asset_root"><freejoint/><geom type="sphere" size=".03" mass="1"/></body></worldbody></mujoco>')
    g = {"nodes": [{"node_id": "object", "asset_id": "object", "semantic_tag": "object",
                    "pose": {"frame_id": "world", "position_m": [0, 0, .5], "quaternion_xyzw": [0, 0, 0, 1]}}]}
    c = {"camera_id": "camera.custom", "mount": "object", "link": None,
         "offset": {"position_m": [0, 0, 1], "quaternion_xyzw": [0, 0, 0, 1]},
         "optical_frame": {"convention": "opencv"},
         "intrinsics": {"width": 80, "height": 60, "fx": 70, "fy": 65, "cx": 37, "cy": 28}}
    model = build_scene(g, {"object": package}, replay_cameras=[c])
    player = module.Playback(model, g)
    state = {"time_s": .5, "entities": {"object": {"position_m": [.2, .1, .6],
             "quaternion_xyzw": [0, 0, 0, 1], "joints": []}}}
    player.restore(state)
    pose = player.place_camera(c, state)
    assert pose["position_m"] == pytest.approx([.2, .1, 1.6])
    assert player.data.time == .5
    assert max(player.worst.values()) < 1e-8
    assert model.cam_resolution[model.camera("camera.custom").id].tolist() == [80, 60]
    assert np.isfinite(player.data.cam_xmat).all()
    virtual = {**c, 'mount': 'world', 'virtual_pose': {'position_m': [1, 2, 3],
                                                     'quaternion_xyzw': [0, 0, 0, 1]}}
    assert player.place_camera(virtual, state)['position_m'] == pytest.approx([1, 2, 3])
    assert player.data.time == .5


def test_native_projection_uses_measured_pose_and_preserves_clock():
    from types import SimpleNamespace
    from datafarm.adapters.sim.mujoco_runtime import NativeScene
    from datafarm.simulation.tcp_control import ControlFault
    identity = {"position_m": [0, 0, 0], "quaternion_xyzw": [0, 0, 0, 1]}
    camera = {"camera_id": "camera.arbitrary", "kind": "physical", "mount": "world", "link": None,
              "distortion": {"model": "none"}, "offset": identity,
              "optical_frame": {"convention": "opencv"},
              "intrinsics": {"fx": 50, "fy": 50, "cx": 40, "cy": 30, "width": 80, "height": 60}}
    host = object.__new__(NativeScene)
    host.healthy, host.step_outcome_unknown, host.control_step, host.dt_s = True, False, 4, 1 / 120
    host.graph = {"cameras": [camera], "nodes": [{"node_id": "target", "asset_id": "target"}], "frames": []}
    host.binding = {"descriptor": {}}
    host.records = {"target": {"collision": {"bbox_min_m": [-.1, -.1, -.1], "bbox_max_m": [.1, .1, .1]}}}
    host.snapshot = lambda step, dt: {"entities": {"target": {**identity, "position_m": [0, 0, 1]}}}
    result = host.project_target({"camera_id": "camera.arbitrary", "target_id": "target"}, 4, host.dt_s)
    assert result["in_frame"] is True and result["occlusion_evaluated"] is False
    assert len(result["points"]) == 8 and host.control_step == 4
    assert host.projection_camera_ids() == ["camera.arbitrary"]
    with pytest.raises(ControlFault):
        host.project_target({"camera_id": "camera.arbitrary", "target_id": "target"}, 3, host.dt_s)
    host.snapshot = lambda step, dt: {"entities": {"target": {**identity, "position_m": [0, 0, -1]}}}
    assert host.project_target({"camera_id": "camera.arbitrary", "target_id": "target"}, 4, host.dt_s)["in_frame"] is False


def test_native_production_rejects_callable_and_unmapped_seed():
    from datafarm.entry.native_scene_rollout import factory, record_native_episode
    with pytest.raises(ValueError, match="independently checked scene"):
        factory({"work": ".", "scene_check_by_seed": {}}, seed=7)
    with pytest.raises(ValueError, match="isolated expert"):
        record_native_episode(store=None, task_ref=None, scene_ref=None, runtime_ref=None,
            expert_ref=None, task_contract_ref=None, native_host=None, control_profile=None,
            initial_joint_positions=None, settle_steps=0, max_bytes=1, attempt_id="attempt",
            expert=lambda actions: None)


def test_scene_job_native_dispatch_and_live_freeze(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from datafarm.entry import scene_job, native_scene_rollout
    from datafarm.judge import contract_binding
    file = tmp_path / "expert.py"
    file.write_text("def run(actions):\n    actions.observe()")
    reference = {"kind": "expert", "sha256": "a" * 64, "media_type": "text/x-python"}
    seen = []
    resources = {"store": SimpleNamespace(load_bytes=lambda r: file.read_bytes()),
                 "task_ref": {}, "scene_ref": {}, "expert_ref": reference, "native_host": object(),
                 "task_contract_ref": {}, "expert_budget": {"timeout_s": 2, "max_calls": 2}}
    def record(**kw):
        seen.append("native")
        kw["expert_executor"](None, file.read_bytes())
        return {"episode_ref": reference}
    monkeypatch.setattr(native_scene_rollout, "record_native_episode", record)
    monkeypatch.setattr(scene_job, "run_expert", lambda *args, **kw: seen.append("isolated-executor"))
    monkeypatch.setattr(contract_binding, "verify_contract", lambda *args, **kw: seen.append("freeze"))
    config = {"family": "family.a", "judge_freeze": {"directory": str(tmp_path), "sha256": "b" * 64}}
    result = scene_job.execute_job(config, lambda *a, **kw: dict(resources), file, 7, "attempt.a", tmp_path / "out")
    assert result["episode_ref"] == reference
    assert "native" in seen and "isolated-executor" in seen and seen.count("freeze") >= 3
    with pytest.raises(ValueError, match="live external Judge freeze"):
        scene_job.execute_job({"family": "family.a"}, lambda *a, **kw: dict(resources),
                              file, 7, "attempt.b", tmp_path / "bad")
    assert not (tmp_path / "bad").exists()


def test_native_factory_exposes_scene_job_cli_entry():
    from datafarm.entry.native_scene_rollout import create_resources
    with pytest.raises(ValueError, match="independently checked scene"):
        create_resources({"work": ".", "scene_check_by_seed": {}}, seed=0)


def test_native_recorder_positive_source_bound_protocol(tmp_path, monkeypatch):
    """Fixture host exercises seal/protocol, not physics or real freeze qualification."""
    from copy import deepcopy
    from types import SimpleNamespace
    from datafarm.entry import native_scene_rollout as entry
    from datafarm.ir import scene_graph
    from datafarm.kernel.store import ArtifactStore
    from b_contract_fixtures import state
    store = ArtifactStore(tmp_path / 'store')
    ref = lambda kind: store.put_json(kind, {}).to_dict()
    urdf_ref = store.put_bytes('robot.urdf', b'<robot name="fixture"><link name="base"/></robot>',
                               media_type='application/xml').to_dict()
    record_ref = store.put_json('ir.asset-record', {'files': [{'format': 'urdf', 'artifact': urdf_ref}]}).to_dict()
    contract_ref = ref('task-contract')
    source_ref = store.put_bytes('task-request-source', b'fixture', media_type='text/plain').to_dict()
    request_ref = store.put_json('task-request', {'request_id': 'request.a', 'original_request_ref': source_ref}).to_dict()
    profile = SimpleNamespace(max_total_control_steps=10, to_dict=lambda: {'max_total_control_steps': 10})
    package_ref = store.put_json('sim.mujoco-asset-manifest', {'identity': {'record': record_ref, 'mujoco': 'fixture'}}).to_dict()
    bundle_ref = store.put_json('sim.mujoco-asset-bundle', {'assets': {'asset.a': package_ref}}).to_dict()
    evidence_ref = store.put_json('scene.check-evidence', {'ok': True, 'asset_bundle': bundle_ref}).to_dict()
    runtime = {'version': 'fixture', 'binding_sha256': 'b' * 64, 'control_dt_s': 1/120,
               'control_profile': profile.to_dict(), 'solver': {}, 'physics_dt_s': 1/960,
               'initial_joint_positions': {}, 'settle_steps': 0, 'assembly_evidence': evidence_ref}
    runtime_ref = store.put_json('sim.runtime-profile', runtime).to_dict()
    graph = {'backend': scene_graph.NATIVE_MUJOCO_BACKEND, 'runtime_profile': runtime_ref,
             'asset_bundle': bundle_ref, 'assets': [{'asset_id': 'asset.a', 'record': record_ref}],
             'scene_id': 'scene.a', 'checks': {'settle': {'stable': True}, 'penetration': {'ok': True}, 'reachability': {'ok': True}},
             'nodes': [{'node_id': n} for n in ['robot', 'object.a']]}
    scene_ref = store.put_json('ir.scene-graph', graph).to_dict()
    task_ref = store.put_json('task-ir', {'payload': {'task_id': 'task.a', 'task_revision': 'rev.a',
        'request_id': 'request.a', 'scene_id': 'scene.a', 'demand': 'fixture', 'roles': [],
        'stage_graph': {}, 'predicates': [], 'forbidden_shortcuts': [], 'skill_evidence': []},
        'schema': 'datafarm.task-ir', 'schema_version': '1.0.0', 'artifact_id': 'rev.a',
        'created_at': '2026-12-08T00:00:00Z', 'producer': 'fixture',
        'evidence': [scene_ref], 'predecessors': [request_ref]}).to_dict()
    expert_ref = store.put_bytes('expert', b'def run(actions): pass', media_type='text/x-python').to_dict()
    monkeypatch.setattr(scene_graph, 'validate', lambda g: None)
    monkeypatch.setattr(entry, 'verify_contract', lambda *a, **kw: None)
    monkeypatch.setattr(entry, 'validate_task_payload', lambda p: p)
    monkeypatch.setattr(entry, 'validate_request', lambda r: r)
    monkeypatch.setattr('datafarm.simulation.robot_binding.verify_binding', lambda b: None)
    host = SimpleNamespace(graph=graph, manifest={'version': 'fixture'},
        binding={'binding_sha256': 'b'*64, 'descriptor': {'source_sha256': urdf_ref['sha256']}},
        profile=profile, solver_config={}, model=SimpleNamespace(opt=SimpleNamespace(timestep=1/960)),
        record_refs={'asset.a': record_ref}, nodes={'robot': 'asset.a', 'object.a': 'asset.a'}, robot_node='robot', control_step=0, step_attempts=0,
        healthy=True, step_outcome_unknown=False, dt_s=1/120, reset=lambda *a: None)
    def snapshot(step, dt):
        value=state(step);value['time_s']=step*dt
        return value
    host.snapshot=snapshot
    seen=[]
    result=entry.record_native_episode(store=store, task_ref=task_ref, scene_ref=scene_ref,
        runtime_ref=runtime_ref, expert_ref=expert_ref, task_contract_ref=contract_ref,
        native_host=host, control_profile=profile, initial_joint_positions={}, settle_steps=0,
        max_bytes=100000, attempt_id='attempt.a', expert_executor=lambda actions, source: seen.append(actions.observe()))
    assert result['execution_status']=='completed' and result['task_success'] is None
    assert result['trace_complete'] and len(seen)==1
    assert store.load_bytes(__import__('datafarm.kernel.artifacts', fromlist=['ArtifactRef']).ArtifactRef.from_dict(result['episode_ref']))


def test_native_egl_pixel_projection_matches_calibration(tmp_path):
    """Actual pixels, optional EGL; asymmetric intrinsics expose sign/axis errors."""
    import os
    if os.environ.get('MUJOCO_GL') != 'egl':
        pytest.skip('explicit EGL runtime required for pixel qualification')
    mj = pytest.importorskip('mujoco')
    import numpy as np
    package=tmp_path/'asset'; package.mkdir()
    (package/'model.xml').write_text('<mujoco><worldbody><body name="asset_root"><geom type="sphere" size=".035" rgba="1 0 0 1" mass="1"/></body></worldbody></mujoco>')
    g={'nodes':[{'node_id':'object','asset_id':'asset','semantic_tag':'object',
        'pose':{'frame_id':'world','position_m':[.1,.06,1],'quaternion_xyzw':[0,0,0,1]}}]}
    camera={'camera_id':'view.pixel','intrinsics':{'fx':150,'fy':120,'cx':91,'cy':67,'width':200,'height':140}}
    model=build_scene(g,{'asset':package},replay_cameras=[camera])
    model.cam_quat[model.camera('view.pixel').id]=[0,1,0,0]
    data=mj.MjData(model); mj.mj_forward(model,data)
    with mj.Renderer(model,height=140,width=200) as renderer:
        renderer.update_scene(data,camera='view.pixel')
        rgb=renderer.render()
    mask=(rgb[:,:,0]>rgb[:,:,1]*2+15)&(rgb[:,:,0]>rgb[:,:,2]*2+15)
    y,x=np.nonzero(mask)
    assert len(x)>10
    assert x.mean()==pytest.approx(150*.1+91,abs=2)
    assert y.mean()==pytest.approx(120*.06+67,abs=2)


def test_generic_render_cli_dispatches_native_before_isaac_load(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import sys
    from datafarm.kernel.store import ArtifactStore
    path=Path(__file__).parents[1]/'tools/render_episode.py'
    spec=importlib.util.spec_from_file_location('generic_render', path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    store=ArtifactStore(tmp_path/'store')
    reference=store.put_json('ir.render-spec', {'engine':'mujoco_native', 'episode': REF, 'scene_graph': REF}).to_dict()
    input_path=tmp_path/'spec.json'
    import json
    input_path.write_text(json.dumps({'render_spec':reference}))
    seen=[]
    def render(work, episode, output, *, spec_document):
        seen.append((work, spec_document['engine']))
        return REF, REF
    monkeypatch.setitem(sys.modules, 'render_native_mujoco', SimpleNamespace(render=render))
    args=SimpleNamespace(work=tmp_path,spec=input_path,out=tmp_path/'render.json',launcher=['--headless'])
    assert module.render(args)==0 and seen==[(tmp_path,'mujoco_native')]
    assert json.loads(args.out.read_text())['render_manifest']==REF
    args.launcher=['--device','cuda:0']
    with pytest.raises(ValueError,match='Isaac launcher'):
        module.render(args)


@pytest.mark.parametrize('seed', [True, -1, 1.5, '7'])
def test_native_deployment_rejects_invalid_seed(seed):
    from datafarm.entry.native_scene_rollout import validate_config
    with pytest.raises(ValueError):
        validate_config({}, seed=seed)


def test_native_deployment_missing_paths_and_typed_refs(tmp_path):
    from datafarm.entry.native_scene_rollout import validate_config
    from datafarm.ir.common import IRError
    file=tmp_path/'check.json'; file.write_text('{}')
    value={'work':str(tmp_path), 'layout':str(file), 'native_config':str(file),
           'expert_snapshot':str(file), 'scene_check_by_seed':{'0':str(file)},
           'family':'family.a','expert_budget':{'timeout_s':1,'max_calls':1},
           'task_ref':{**REF,'kind':'task-ir'}, 'task_contract_ref':{**REF,'kind':'judge-episode-contract'}}
    assert validate_config(value,seed=0)==value
    bad={**value,'layout':str(tmp_path/'missing')}
    with pytest.raises(ValueError,match='path unavailable'):
        validate_config(bad,seed=0)
    bad={**value,'task_contract_ref':{**REF,'kind':'expert'}}
    with pytest.raises(ValueError,match='typed task'):
        validate_config(bad,seed=0)


@pytest.mark.parametrize('budget', [{'timeout_s': True, 'max_calls': 1},
    {'timeout_s': float('nan'), 'max_calls': 1}, {'timeout_s': 1, 'max_calls': 0},
    {'timeout_s': 1, 'max_calls': True}, {'timeout_s': 4000, 'max_calls': 1}])
def test_native_config_refuses_bad_budgets(tmp_path, budget):
    from datafarm.entry.native_scene_rollout import validate_config
    file=tmp_path/'file';file.write_text('{}')
    value={'work':str(tmp_path),'layout':str(file),'native_config':str(file),'expert_snapshot':str(file),
           'scene_check_by_seed':{'0':str(file)},'family':'family.a','expert_budget':budget,
           'task_ref':{**REF,'kind':'task-ir'},'task_contract_ref':{**REF,'kind':'judge-episode-contract'}}
    with pytest.raises(ValueError,match='explicit expert budgets'):
        validate_config(value,seed=0)


# Coordinate/replay regressions below use actual MuJoCo when available. They do
# not replace the mocked production-authority tests above with qualification.
def _coordinate_renderer():
    spec = importlib.util.spec_from_file_location('coordinate_renderer',
        Path(__file__).parents[1] / 'tools/render_native_mujoco.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _coordinate_pose(position=(0., 0., 0.), quaternion=(0., 0., 0., 1.)):
    return {'position_m': list(position), 'quaternion_xyzw': list(quaternion)}


def _coordinate_state(player, *, step=0, dt=1/120):
    """Read all entity/link poses from the model, without advancing physics."""
    from datafarm.adapters.sim.mujoco_runtime import xyzw
    entities = {}
    for node, body in player.roots.items():
        pose = _coordinate_pose(player.data.xpos[body.id], xyzw(player.data.xquat[body.id]))
        entities[node] = {**pose, 'joints': [
            {'name': name, 'q': float(player.data.qpos[player.model.jnt_qposadr[index]])}
            for name, index in player.joints[node].items()], 'links': {
                name: _coordinate_pose(player.data.xpos[link.id], xyzw(player.data.xquat[link.id]))
                for name, link in player.links[node].items()}}
    return {'time_s': step*dt, 'entities': entities}


def _coordinate_free_scene(tmp_path, camera, *, frames=()):
    pytest.importorskip('mujoco')
    package = tmp_path / 'coordinate-asset'
    package.mkdir()
    (package / 'model.xml').write_text('<mujoco><worldbody><body name="asset_root"><freejoint/>'
        '<geom type="sphere" size=".035" rgba="1 0 0 1" mass="1"/></body></worldbody></mujoco>')
    g = {'nodes': [{'node_id': 'object', 'asset_id': 'asset', 'semantic_tag': 'object',
                   'pose': {'frame_id': 'world', **_coordinate_pose((0, 0, .5))}}], 'frames': list(frames)}
    module = _coordinate_renderer()
    model = build_scene(g, {'asset': package}, replay_cameras=[camera])
    player = module.Playback(model, g, require_links=True)
    player.mj.mj_forward(model, player.data)
    return player


def test_coordinate_tcp_frame_and_child_use_measured_pose_without_rounding():
    from datafarm.adapters.sim.mujoco_runtime import NativeScene, measured_frame_pose
    from datafarm.simulation.robot_semantics import compose
    import math
    tcp = {'frame_id': 'world', **_coordinate_pose((.500000123456, .2, .4), (0, 0, math.sin(.4), math.cos(.4)))}
    child = _coordinate_pose((.07, .02, -.01))
    g = {'robot': {'tcp': {'frame_id': 'tcp.tool'}}, 'frames': [
        {'frame_id': 'tcp.tool', 'parent_frame_id': 'robot', 'pose': _coordinate_pose((.1, 0, 0))},
        {'frame_id': 'tool.child', 'parent_frame_id': 'tcp.tool', 'pose': child}]}
    state = {'entities': {'robot': _coordinate_pose()}, 'robot': {'tcp': tcp}}
    host = object.__new__(NativeScene)
    host.graph, host.control_step, host.dt_s = g, 4, 1/120
    host.snapshot = lambda step, dt: state
    resolved = host._resolve_frame_from_state('tcp.tool', state)
    assert resolved == tcp and resolved is not tcp
    assert measured_frame_pose(g, 'tool.child', state) == {'frame_id': 'world', **compose(tcp, child)}
    assert host.resolve_pose({'frame_id': 'tcp.tool', **child}) == {'frame_id': 'world', **compose(tcp, child)}
    assert tcp['position_m'][0] == .500000123456 and host.control_step == 4
    with pytest.raises(ValueError, match='measured TCP'):
        measured_frame_pose(g, 'tcp.tool', {**state, 'robot': {}})
    with pytest.raises(ValueError, match='not observable'):
        measured_frame_pose(g, 'missing', state)
    cycle = {'frames': [{'frame_id': n, 'parent_frame_id': parent, 'pose': _coordinate_pose()}
                        for n, parent in [('a', 'b'), ('b', 'a')]]}
    with pytest.raises(ValueError, match='not observable'):
        measured_frame_pose(cycle, 'a', state)


def test_coordinate_projection_of_tcp_mount_uses_current_measurement():
    from datafarm.adapters.sim.mujoco_runtime import NativeScene
    host = object.__new__(NativeScene)
    host.healthy, host.step_outcome_unknown, host.control_step, host.dt_s = True, False, 4, 1/120
    camera = {'camera_id': 'camera.tcp', 'kind': 'physical', 'mount': 'tcp.tool', 'link': None,
              'offset': _coordinate_pose(), 'optical_frame': {'convention': 'opencv'},
              'distortion': {'model': 'none'},
              'intrinsics': {'width': 80, 'height': 60, 'fx': 50, 'fy': 50, 'cx': 40, 'cy': 30}}
    host.graph = {'robot': {'tcp': {'frame_id': 'tcp.tool'}}, 'cameras': [camera],
                  'nodes': [{'node_id': 'target', 'asset_id': 'target'}],
                  'frames': [{'frame_id': 'tcp.tool', 'parent_frame_id': 'robot', 'pose': _coordinate_pose()}]}
    host.binding = {'descriptor': {}}
    host.snapshot = lambda step, dt: {'entities': {'robot': _coordinate_pose(), 'target': _coordinate_pose((1, 0, 1))},
                                      'robot': {'tcp': {'frame_id': 'world', **_coordinate_pose((1, 0, 0))}}}
    result = host.project_target({'camera_id': 'camera.tcp', 'target_id': 'target', 'points_m': [[0, 0, 0]]}, 4, host.dt_s)
    assert result['points'][0]['pixel_px'] == [40, 30] and result['in_frame'] is True
    assert host.control_step == 4 and result['occlusion_evaluated'] is False


@pytest.mark.parametrize('convention', ['opencv', 'opengl', 'ros'])
def test_coordinate_dynamic_named_mount_tracks_recorded_translation_rotation(tmp_path, monkeypatch, convention):
    import math
    import numpy as np
    from datafarm.simulation.robot_semantics import compose
    camera = {'camera_id': 'camera.named', 'mount': 'frame.camera', 'link': None,
              'offset': _coordinate_pose((.03, .04, .05)), 'optical_frame': {'convention': convention},
              'intrinsics': {'width': 80, 'height': 60, 'fx': 70, 'fy': 65, 'cx': 37, 'cy': 28}}
    offset = _coordinate_pose((.1, .02, .3))
    player = _coordinate_free_scene(tmp_path, camera, frames=[
        {'frame_id': 'frame.parent', 'parent_frame_id': 'object', 'pose': offset},
        {'frame_id': 'frame.camera', 'parent_frame_id': 'frame.parent', 'pose': _coordinate_pose((0, 0, .2))}])
    monkeypatch.setattr(player.mj, 'mj_step', lambda *a, **kw: pytest.fail('replay must not step physics'))
    for step, yaw in [(3, .7), (7, -.4)]:
        player.data.qpos[:7] = [1.234567890123, .2, .8, math.cos(yaw/2), 0, 0, math.sin(yaw/2)]
        player.mj.mj_forward(player.model, player.data)
        state = _coordinate_state(player, step=step)
        player.restore(state)
        result = player.place_camera(camera, state)
        mount = compose(compose(state['entities']['object'], offset), _coordinate_pose((0, 0, .2)))
        expected = plan.pose_matrix(mount) @ plan.optical_offset(camera)
        np.testing.assert_allclose(plan.pose_matrix(result), expected, atol=1e-12, rtol=0)
        assert result['position_m'][0] != round(result['position_m'][0], 6)
        assert player.data.time == state['time_s']


@pytest.mark.parametrize('fault', ['position', 'rotation', 'missing', 'extra', 'absent'])
def test_coordinate_full_link_readback_rejects_mismatch_without_camera(tmp_path, fault):
    from copy import deepcopy
    camera = {'camera_id': 'camera.fixed', 'intrinsics': {'width': 80, 'height': 60, 'fx': 70, 'fy': 65, 'cx': 37, 'cy': 28}}
    player = _coordinate_free_scene(tmp_path, camera)
    state = _coordinate_state(player)
    entity = state['entities']['object']
    if fault == 'position':
        entity['links']['asset_root']['position_m'][0] += .01
    elif fault == 'rotation':
        entity['links']['asset_root']['quaternion_xyzw'] = [0, 0, 1, 0]
    elif fault == 'missing':
        entity['links'].clear()
    elif fault == 'extra':
        entity['links']['invented'] = deepcopy(entity['links']['asset_root'])
    else:
        del entity['links']
    with pytest.raises(ValueError, match='readback|link coverage'):
        player.restore(state)


def test_coordinate_robot_root_alias_comes_from_bound_urdf_and_renders(tmp_path, monkeypatch):
    import numpy as np
    mj = pytest.importorskip('mujoco')
    from datafarm.adapters.sim import mujoco_assets
    from datafarm.kernel.store import ArtifactStore
    module = _coordinate_renderer()
    urdf = tmp_path / 'root.urdf'
    inertial = '<inertial><mass value=".1"/><inertia ixx=".01" ixy="0" ixz="0" iyy=".01" iyz="0" izz=".01"/></inertial>'
    source = ('<robot name="root-fixture"><link name="world"/>'
              '<link name="tool">'+inertial+'</link><joint name="slide" type="prismatic">'
              '<parent link="world"/><child link="tool"/><origin xyz="0 0 .1"/><axis xyz="1 0 0"/>'
              '<limit lower="0" upper=".1" effort="10" velocity="1"/></joint></robot>').encode()
    urdf.write_bytes(source)
    package = tmp_path / 'root-package'; package.mkdir()
    mujoco_assets.convert_robot(urdf, tmp_path, package, {'actuators': {'slide': {'kp': 100, 'kv': 2}}})
    store = ArtifactStore(tmp_path / 'store')
    urdf_ref = store.put_bytes('robot.urdf', source, media_type='application/xml').to_dict()
    record = store.put_json('ir.asset-record', {'files': [{'format': 'urdf', 'artifact': urdf_ref}]}).to_dict()
    g = {'nodes': [{'node_id': 'robot', 'asset_id': 'robot.asset', 'semantic_tag': 'robot',
                   'pose': {'frame_id': 'world', **_coordinate_pose((.2, .1, .5))}}],
         'assets': [{'asset_id': 'robot.asset', 'record': record}]}
    camera = {'camera_id': 'camera.root', 'mount': 'robot', 'link': 'world', 'offset': _coordinate_pose((0, 0, .2)),
              'optical_frame': {'convention': 'opencv'},
              'intrinsics': {'width': 80, 'height': 60, 'fx': 70, 'fy': 65, 'cx': 37, 'cy': 28}}
    model = build_scene(g, {'robot.asset': package}, replay_cameras=[camera])
    assert model.body('robot/asset_robot_root').id > 0
    aliases = module.robot_root_aliases(store, g, model)
    assert aliases == {'robot': 'world'}
    player = module.Playback(model, g, root_link_aliases=aliases, require_links=True)
    assert set(player.links['robot']) == {'world', 'tool'}
    player.data.qpos[model.joint('robot/slide').qposadr[0]] = .04
    mj.mj_forward(model, player.data)
    state = _coordinate_state(player, step=5)
    monkeypatch.setattr(mj, 'mj_step', lambda *a, **kw: pytest.fail('replay must not step physics'))
    player.restore(state)
    pose = player.place_camera(camera, state)
    np.testing.assert_allclose(pose['position_m'], [.2, .1, .7], atol=1e-12)
    assert player.data.time == 5/120
    if __import__('os').environ.get('MUJOCO_GL') == 'egl':
        with mj.Renderer(model, height=60, width=80) as renderer:
            renderer.update_scene(player.data, camera='camera.root')
            assert renderer.render().shape == (60, 80, 3)
    bad = {**g, 'assets': [{'asset_id': 'robot.asset', 'record': store.put_json('ir.asset-record', {'files': []}).to_dict()}]}
    with pytest.raises(ValueError, match='bound URDF'):
        module.robot_root_aliases(store, bad, model)


def test_coordinate_egl_dynamic_named_mount_pixels_match_projection(tmp_path):
    import os
    if os.environ.get('MUJOCO_GL') != 'egl':
        pytest.skip('explicit EGL runtime required')
    import numpy as np
    from datafarm.adapters.sim.mujoco_runtime import measured_frame_pose
    camera = {'camera_id': 'camera.pixel', 'mount': 'frame.camera', 'link': None,
              'offset': _coordinate_pose(), 'optical_frame': {'convention': 'opencv'},
              'intrinsics': {'width': 200, 'height': 140, 'fx': 150, 'fy': 120, 'cx': 91, 'cy': 67}}
    player = _coordinate_free_scene(tmp_path, camera, frames=[
        {'frame_id': 'frame.camera', 'parent_frame_id': 'object', 'pose': _coordinate_pose((-.1, -.06, -1))}])
    player.data.qpos[:7] = [.37, -.21, 1.4, 1, 0, 0, 0]
    player.mj.mj_forward(player.model, player.data)
    state = _coordinate_state(player, step=9)
    player.restore(state)
    pose = player.place_camera(camera, state)
    expected_mount = measured_frame_pose(player.graph, 'frame.camera', state)
    np.testing.assert_allclose(pose['position_m'], expected_mount['position_m'], atol=1e-12)
    with player.mj.Renderer(player.model, height=140, width=200) as renderer:
        renderer.update_scene(player.data, camera='camera.pixel')
        rgb = renderer.render().astype(np.int16)
    y, x = np.nonzero((rgb[:, :, 0] > rgb[:, :, 1]*2+15) & (rgb[:, :, 0] > rgb[:, :, 2]*2+15))
    assert len(x) > 10
    assert x.mean() == pytest.approx(150*.1+91, abs=2)
    assert y.mean() == pytest.approx(120*.06+67, abs=2)
    assert player.data.time == state['time_s']


@pytest.mark.parametrize('fault', [None, 'tip_position', 'tip_rotation', 'tcp'])
def test_coordinate_articulated_link_and_tcp_readback(tmp_path, fault):
    mj = pytest.importorskip('mujoco')
    from datafarm.simulation.robot_semantics import compose
    module = _coordinate_renderer()
    package = tmp_path / 'articulated'; package.mkdir()
    (package / 'model.xml').write_text('<mujoco><worldbody><body name="base">'
        '<body name="tip" pos="0 0 .1"><joint name="slide" type="slide" axis="1 0 0"/>'
        '<geom type="sphere" size=".03" mass=".1"/></body></body></worldbody></mujoco>')
    tcp_offset = _coordinate_pose((.02, .03, .04))
    g = {'nodes': [{'node_id': 'robot', 'asset_id': 'robot.asset', 'semantic_tag': 'robot',
                   'pose': {'frame_id': 'world', **_coordinate_pose((.1, .2, .3))}}],
         'robot': {'tcp': {'frame_id': 'tcp.tool', 'link': 'tip', 'T_link_tcp': tcp_offset}}}
    model = build_scene(g, {'robot.asset': package})
    player = module.Playback(model, g, require_links=True)
    player.data.qpos[model.joint('robot/slide').qposadr[0]] = .06
    mj.mj_forward(model, player.data)
    state = _coordinate_state(player, step=6)
    state['robot'] = {'tcp': {'frame_id': 'world', **compose(state['entities']['robot']['links']['tip'], tcp_offset)}}
    if fault == 'tip_position':
        state['entities']['robot']['links']['tip']['position_m'][0] += .01
    elif fault == 'tip_rotation':
        state['entities']['robot']['links']['tip']['quaternion_xyzw'] = [0, 0, 1, 0]
    elif fault == 'tcp':
        state['robot']['tcp']['position_m'][1] += .01
    if fault is not None:
        with pytest.raises(ValueError, match='readback failed'):
            player.restore(state)
    else:
        player.restore(state)
        assert max(player.worst.values()) < 1e-12 and player.data.time == 6/120


def _coordinate_render_source(tmp_path):
    """Sealed five-state synthetic source; no factory, broker, or Judge authority."""
    import json
    mj = pytest.importorskip('mujoco')
    from datafarm.expert.episode import EpisodeRecorder, UNITS
    from datafarm.ir import scene_graph
    from datafarm.kernel.io import sha256_file
    from datafarm.kernel.store import ArtifactStore
    from b_contract_fixtures import SETUP
    module = _coordinate_renderer()
    work = tmp_path / 'render-work'; work.mkdir()
    store = ArtifactStore(work / 'store')
    package = work / 'mujoco' / ('a'*64); package.mkdir(parents=True)
    (package / 'model.xml').write_text('<mujoco><worldbody><body name="base">'
        '<body name="tip" pos=".1 .06 1"><joint name="slide" type="slide" axis="1 0 0"/>'
        '<geom type="sphere" size=".035" rgba="1 0 0 1" mass=".1"/>'
        '</body></body></worldbody></mujoco>')
    record = store.put_json('ir.asset-record', {'files': []}).to_dict()
    manifest = {'schema': 'datafarm.mujoco-asset/1', 'key': 'a'*64,
                'files': {'model.xml': sha256_file(package / 'model.xml')},
                'identity': {'record': record, 'mujoco': mj.__version__}}
    (package / 'manifest.json').write_text(json.dumps(manifest))
    package_ref = store.put_json('sim.mujoco-asset-manifest', manifest).to_dict()
    bundle = store.put_json('sim.mujoco-asset-bundle', {'assets': {'robot.asset': package_ref}}).to_dict()
    runtime = store.put_json('sim.runtime-profile', {'version': mj.__version__, 'solver': {}, 'control_dt_s': 1/120,
                                                   'physics_dt_s': 1/960}).to_dict()
    camera = {'camera_id': 'camera.fixed', 'kind': 'physical', 'mount': 'world', 'link': None,
              'offset': {'frame_id': 'world', **_coordinate_pose()}, 'optical_frame': {'convention': 'opencv'},
              'distortion': {'model': 'none', 'coefficients': []}, 'fps': 30,
              'intrinsics': {'width': 80, 'height': 60, 'fx': 70, 'fy': 65, 'cx': 37, 'cy': 28}}
    reach = {'checked': True, 'ok': True, 'notes': 'synthetic software fixture'}
    g = {'schema': scene_graph.SCHEMA, 'scene_id': 'scene.render', 'units': 'm', 'frame': 'world',
         'backend': scene_graph.NATIVE_MUJOCO_BACKEND, 'assets': [{'asset_id': 'robot.asset', 'record': record}],
         'asset_bundle': bundle, 'runtime_profile': runtime,
         'physics_parameter_ledger': store.put_json('ir.physics-ledger', {}).to_dict(),
         'nodes': [{'node_id': 'robot', 'asset_id': 'robot.asset', 'semantic_tag': 'robot',
                    'pose': {'frame_id': 'world', **_coordinate_pose()}}],
         'frames': [{'frame_id': 'world', 'parent_frame_id': None, 'pose': {'frame_id': 'world', **_coordinate_pose()}}],
         'robot': {'asset_id': 'robot.asset', 'base_pose': {'frame_id': 'world', **_coordinate_pose()},
                   'arms': ['left'], 'gripper': None, 'controlled_joints': ['slide'],
                   'tcp': {'frame_id': 'tcp.tool', 'link': 'tip', 'T_link_tcp': {'frame_id': 'tip', **_coordinate_pose()}},
                   'reachability': reach}, 'cameras': [camera], 'collision_groups': {},
         'checks': {'settle': {'ran': True, 'stable': True, 'steps': 1, 'max_drift_m': 0},
                    'penetration': {'ran': True, 'ok': True, 'max_depth_m': 0}, 'reachability': reach}}
    scene_graph.validate(g)
    scene_ref = store.put_json('ir.scene-graph', g).to_dict()
    setup = {**SETUP, 'node_ids': ['robot'], 'asset_refs': [record], 'scene_ref': scene_ref,
             'runtime_ref': runtime, 'control_dt_s': 1/120}
    recorder = EpisodeRecorder(setup, max_steps=8, max_bytes=100000)
    model = build_scene(g, {'robot.asset': package})
    player = module.Playback(model, g, require_links=True)
    for step in range(5):
        player.data.qpos[model.joint('robot/slide').qposadr[0]] = step*.001
        mj.mj_forward(model, player.data)
        state = _coordinate_state(player, step=step)
        for entity in state['entities'].values():
            entity.update(availability='available', asset_id='robot.asset', linear_velocity_m_s=[0, 0, 0], angular_velocity_rad_s=[0, 0, 0])
            for joint in entity['joints']:
                joint.update(type='prismatic', unit='m', dq=0.)
        state.update(control_step=step, units=UNITS, frame_id='world',
                     robot={'joint_names': ['slide'], 'q': [step*.001], 'dq': [0.],
                            'tcp': {'frame_id': 'world', **state['entities']['robot']['links']['tip']}},
                     contacts={'control_step': step, 'sampling': 'cycle_end_snapshot', 'availability': 'unavailable', 'coverage': 'unknown', 'rows': None})
        if step == 0:
            recorder.initial(state)
        else:
            recorder.input({'slide': step*.001}, {'slide': step*.001}, {})
            recorder.measured(state)
    episode_ref = store.put_document(recorder.document(recorder.finish('completed', 'COORDINATE_FIXTURE'), created_at='2026-12-09T00:00:00Z')).to_dict()
    episode_file = work / 'episode.json'; episode_file.write_text(json.dumps({'episode_ref': episode_ref}))
    spec = {'schema': render_spec.SCHEMA, 'engine': 'mujoco_native', 'episode': episode_ref, 'scene_graph': scene_ref,
            'views': [{'view_id': 'fixed', 'kind': 'physical', 'camera_id': camera['camera_id'], 'fps': 30}],
            'materials': [], 'lights': [],
            'variants': [{'variant_id': 'fixed.baseline', 'view': 'fixed', 'material_set': [], 'light_set': []}],
            'output': {'format': 'mp4', 'codec': 'h264', 'crf': 37}}
    return module, work, store, episode_file, episode_ref, spec


@pytest.mark.parametrize('crf', [0, 37])
def test_coordinate_render_uses_spec_crf_with_actual_egl_frames(tmp_path, monkeypatch, crf):
    import os
    if os.environ.get('MUJOCO_GL') != 'egl':
        pytest.skip('explicit EGL runtime required')
    import numpy as np
    from datafarm.kernel.artifacts import ArtifactRef
    module, work, store, episode_file, episode_ref, spec = _coordinate_render_source(tmp_path)
    spec['output']['crf'] = crf
    seen = []
    class FrameSink:
        def __init__(self, path, **options):
            seen.append(options)
            self.frames = []
        def write(self, frame):
            assert frame.shape == (60, 80, 3) and frame.dtype == np.uint8
            self.frames.append(frame.copy())
        def close(self):
            assert len(self.frames) == 2
            # Encoder fixture bytes are not claimed as an actual MP4/export test.
            return b'coordinate-frame-sink'
    monkeypatch.setattr(module, 'Encoder', FrameSink)
    monkeypatch.setattr(__import__('mujoco'), 'mj_step', lambda *a, **kw: pytest.fail('replay must not step physics'))
    result, manifest_ref = module.render(work, episode_file, work / 'render', spec_document=spec)
    assert result == episode_ref and seen[0]['crf'] == crf
    manifest = store.load(ArtifactRef.from_dict(manifest_ref))
    assert [row['control_step'] for row in manifest['frame_map']] == [0, 4]
    assert manifest['state_playback']['status'] == 'verified'
    saved_spec = store.load(ArtifactRef.from_dict(manifest['render_spec']))
    assert saved_spec['output']['crf'] == crf


def test_coordinate_render_checks_unsampled_source_links_before_output(tmp_path, monkeypatch):
    import json
    from datafarm.kernel.artifacts import ArtifactRef
    module, work, store, episode_file, episode_ref, spec = _coordinate_render_source(tmp_path)
    document = store.document(ArtifactRef.from_dict(episode_ref))
    # Sampled frames are steps 0 and 4; step 1 must still fail admission.
    document.payload['state_trace'][1]['entities']['robot']['links']['tip']['position_m'][0] += .01
    bad_ref = store.put_document(document).to_dict()
    episode_file.write_text(json.dumps({'episode_ref': bad_ref}))
    spec['episode'] = bad_ref
    monkeypatch.setattr(module, 'Encoder', lambda *a, **kw: pytest.fail('bad readback must fail before encoding'))
    with pytest.raises(ValueError, match='readback failed'):
        module.render(work, episode_file, work / 'rejected', spec_document=spec)
    assert not (work / 'rejected' / 'manifest.json').exists()
    diagnostic = json.loads((work / 'rejected' / 'capture-error.json').read_text())
    assert diagnostic['status'] == 'failed' and diagnostic['episode'] == bad_ref
