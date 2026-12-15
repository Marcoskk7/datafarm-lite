"""True native segmentation geometry readback; not Isaac qualification."""
import os
from types import SimpleNamespace
from copy import deepcopy
import numpy as np
import pytest

from datafarm.adapters.render.native_visibility import segmentation

@pytest.fixture(scope="module", autouse=True)
def explicit_native_render_backend(request):
    """Fail before native GL startup rather than abort the whole test process.

    CI uses OSMesa software pixels; qualified local runs may select EGL. Neither
    is evidence of Isaac GPU readiness. No renderer/assertion is mocked or skipped.
    """
    if request.node.name == "test_native_visibility.py" and all(
            item.name.startswith("test_conversion_cpu_") for item in request.session.items):
        return  # Pure artifact conversion tests never construct a renderer.
    if os.environ.get("MUJOCO_GL") not in ("egl", "osmesa"):
        pytest.fail("Native visibility integration requires explicit MUJOCO_GL=egl "
                    "or MUJOCO_GL=osmesa with the corresponding GL runtime installed",
                    pytrace=False)


def test_actual_native_occlusion_does_not_use_projection_or_mutate_state():
    mujoco = pytest.importorskip("mujoco")
    model = mujoco.MjModel.from_xml_string('''<mujoco><visual><global offwidth="160" offheight="120"/></visual>
    <worldbody><body name="object/asset_root" pos="0 0 1"><geom type="sphere" size=".12" rgba="1 0 0 1"/></body>
    <body name="occluder/asset_root" pos="0 0 .5"><geom type="box" size=".3 .3 .05" rgba=".5 .5 .5 1"/></body>
    </worldbody></mujoco>''')
    data = mujoco.MjData(model); mujoco.mj_forward(model,data)
    host = SimpleNamespace(model=model,data=data,graph={"nodes":[{"node_id":"object"},{"node_id":"occluder"}],"frames":[]})
    camera={"camera_id":"camera.overhead","mount":"world","offset":{"frame_id":"world","position_m":[0,0,0],"quaternion_xyzw":[0,0,0,1]},"optical_frame":{"convention":"opencv"},"intrinsics":{"width":160,"height":120,"fx":120.,"fy":120.,"cx":79.5,"cy":59.5}}
    state={"entities":{}}
    original={k:deepcopy(getattr(data,k)) for k in ("qpos","qvel","ctrl","time")}
    with mujoco.Renderer(model,height=120,width=160) as renderer:
        ids,mapping,_=segmentation(host,camera,state,renderer)
    obj_ids=[r["object_id"] for r in mapping["labels"] if r["entity_id"]=="object"]
    wall_ids=[r["object_id"] for r in mapping["labels"] if r["entity_id"]=="occluder"]
    assert obj_ids and wall_ids and mapping["reliable"]
    assert not np.isin(ids,obj_ids).any()
    assert np.isin(ids,wall_ids).sum()>100
    for k,v in original.items(): np.testing.assert_array_equal(v,getattr(data,k))


def test_actual_native_visible_ids_not_color_mask():
    mujoco=pytest.importorskip("mujoco")
    model=mujoco.MjModel.from_xml_string('''<mujoco><visual><global offwidth="160" offheight="120"/></visual><worldbody>
    <body name="object/asset_root" pos="0 0 1"><geom type="sphere" size=".12" rgba=".5 .5 .5 1"/></body></worldbody></mujoco>''')
    data=mujoco.MjData(model);mujoco.mj_forward(model,data)
    host=SimpleNamespace(model=model,data=data,graph={"nodes":[{"node_id":"object"}],"frames":[]})
    camera={"camera_id":"arbitrary.sensor","mount":"world","offset":{"frame_id":"world","position_m":[0,0,0],"quaternion_xyzw":[0,0,0,1]},"optical_frame":{"convention":"opencv"},"intrinsics":{"width":160,"height":120,"fx":120.,"fy":120.,"cx":79.5,"cy":59.5}}
    with mujoco.Renderer(model,height=120,width=160) as renderer:
        ids,mapping,_=segmentation(host,camera,{"entities":{}},renderer)
    assert np.isin(ids,[r["object_id"] for r in mapping["labels"]]).sum()>100
# Real small-model integration: no renderer/state/quality mocks or production-entry changes.
def _small_same_data_capture(tmp_path, *, steps, visibility_first=False):
    import json
    import os
    from pathlib import Path
    import tempfile
    import mujoco
    from datafarm.adapters.sim.mujoco_runtime import NativeScene
    from datafarm.adapters.render.native_visibility import VisibilityCapture, observation_capture
    from datafarm.expert.episode import EpisodeRecorder
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.kernel.io import sha256_file, sha256_json, utc_now
    from datafarm.kernel.store import ArtifactStore
    from datafarm.render.native_online_capture import NativeOnlineCapture, REQUEST_SCHEMA, live_state
    from datafarm.render.terminal_capture import terminal_event
    from datafarm.task.observation_quality import evaluate_observation_quality
    from b_contract_fixtures import SETUP

    persistent = os.environ.get('NATIVE_VISIBILITY_INTEGRATION_ROOT')
    if persistent:
        root = Path(persistent)
        root.mkdir(parents=True, exist_ok=True)
        tmp_path = Path(tempfile.mkdtemp(prefix=f'steps-{steps}-visibility-first-{visibility_first}-', dir=root))
    xml = '''<mujoco><option timestep="0.002" gravity="0 0 0"/>
    <visual><global offwidth="160" offheight="120"/></visual><worldbody>
    <light pos="0 0 3"/>
    <body name="robot/asset_root" pos="-.3 .5 1">
      <joint name="robot/joint" type="slide" axis="1 0 0" range="-.2 .2" damping="1"/>
      <geom type="box" size=".04 .04 .04" mass="1" rgba=".4 .4 .4 1"/>
    </body>
    <body name="object.a/asset_root" pos="0 0 1">
      <joint name="object.a/move" type="slide" axis="1 0 0" range="-.2 .2" damping="1"/>
      <geom type="sphere" size=".12" mass="1" rgba=".4 .4 .4 1"/>
    </body>
    <body name="occluder/asset_root" pos="0 0 .5">
      <geom type="box" size=".4 .4 .05" rgba=".4 .4 .4 1"/>
    </body></worldbody><actuator>
      <position joint="robot/joint" kp="100"/>
      <position joint="object.a/move" kp="100"/>
    </actuator></mujoco>'''
    (tmp_path / 'model.xml').write_text(xml)
    model = mujoco.MjModel.from_xml_string(xml)
    data = mujoco.MjData(model)
    mujoco.mj_forward(model, data)
    host = NativeScene.__new__(NativeScene)
    host.mj, host.model, host.data = mujoco, model, data
    host.control_step = host.step_attempts = 0
    host.dt_s, host.healthy, host.step_outcome_unknown = .008, True, False
    host.robot_node, host.robot_prefix = 'robot', 'robot/'
    host.command_pending, host.recorder, host.on_state_call = False, None, None
    host.nodes = {n: 'asset.' + n for n in ('robot', 'object.a', 'occluder')}
    host.roots = {n: model.body(n + '/asset_root') for n in host.nodes}
    host.bodies = {model.body(i).name: model.body(i) for i in range(1, model.nbody)}
    host.joints = {model.joint(i).name: model.joint(i) for i in range(model.njnt)}
    host.drives = {'joint': 0, 'object.move': 1}
    # The fixture adapts only its two explicit motors; NativeScene.step/snapshot are real.
    def set_targets(targets):
        assert set(targets) == set(host.drives)
        assert all(-.2 <= v <= .2 for v in targets.values())
        for name, value in targets.items():
            data.ctrl[host.drives[name]] = value
    def advance():
        for _ in range(4):
            mujoco.mj_step(model, data)
        mujoco.mj_forward(model, data)
    host.set_targets, host._advance = set_targets, advance
    host.observe = lambda: {'joint_names': ['joint'], 'q': [float(data.qpos[0])],
                             'dq': [float(data.qvel[0])]}
    cameras = []
    for cid, size, pos, quat in (
        ('sensor.blocked', (160, 120), [0., 0., 0.], [0., 0., 0., 1.]),
        ('sensor.clear', (128, 96), [0., 0., 2.], [1., 0., 0., 0.]),
    ):
        w, h = size
        cameras.append({'camera_id': cid, 'mount': 'world',
            'offset': {'frame_id': 'world', 'position_m': pos, 'quaternion_xyzw': quat},
            'optical_frame': {'convention': 'opencv'}, 'distortion': {'model': 'none', 'coefficients': []},
            'intrinsics': {'width': w, 'height': h, 'fx': .75*w, 'fy': .75*w,
                           'cx': (w-1)/2, 'cy': (h-1)/2}})
    host.graph = {'nodes': [{'node_id': n} for n in host.nodes], 'frames': [], 'cameras': cameras}
    store = ArtifactStore(tmp_path / 'store')
    setup = deepcopy(SETUP)
    setup['control_dt_s'], setup['node_ids'] = host.dt_s, list(host.nodes)
    for key in ('scene_ref', 'task_ref', 'runtime_ref', 'expert_ref', 'request_ref', 'original_request_ref'):
        setup[key] = store.put_json(key.replace('_ref', ''), host.graph if key == 'scene_ref' else {'small_model': True}).to_dict()
    setup['source_sha256'] = {'small_model.xml': sha256_file(tmp_path / 'model.xml'),
                            'integration_test': sha256_file(__file__)}
    recorder = EpisodeRecorder(setup, max_steps=steps+1, max_bytes=1000000)
    host.recorder = recorder
    recorder.initial(host.snapshot(0, host.dt_s))
    rgb = NativeOnlineCapture(host, {'schema': REQUEST_SCHEMA, 'output': str(tmp_path / 'rgb'),
        'cameras': cameras, 'every_n_steps': 2, 'max_frames': 50}, episode_id=setup['episode_id'],
        scene_ref=setup['scene_ref'], runtime_ref=setup['runtime_ref'], expert_ref=setup['expert_ref'],
        source_sha256=setup['source_sha256'])
    vis = VisibilityCapture(host, cameras, output=tmp_path / 'visibility', every_n_steps=2)
    chains = []
    def callback(state, event):
        assert state == recorder.states[-1] == host.snapshot(host.control_step, host.dt_s)
        before = live_state(host)
        raw_model = (model.geom_rgba.copy(), model.geom_pos.copy(), model.body_pos.copy())
        callbacks = [('visibility', lambda: vis.on_state(state, event)), ('rgb', lambda: rgb.on_state(state, event))]
        if not visibility_first:
            callbacks.reverse()
        for name, call in callbacks:
            call()
            assert host.data is data and rgb.data is data and vis.host.data is data
            assert live_state(host) == before
            for original, measured in zip(raw_model, (model.geom_rgba, model.geom_pos, model.body_pos)):
                np.testing.assert_array_equal(original, measured)
            chains.append({'stage': name, 'control_step': state['control_step'],
                           'state_sha256': sha256_json(state), 'same_data': True})
    host.on_state_call = callback
    callback(recorder.states[0], {'kind': 'native_initial_state'})
    for i in range(steps):
        host.step({'joint': .08, 'object.move': .06}, {'kind': 'translate', 'index': i})
    recorder.event({'kind': 'translate', 'control_step': steps, 'time_s': steps*host.dt_s})
    event = terminal_event({'setup': setup, 'state_trace': recorder.states, 'actions': recorder.actions,
        'termination': {'status': 'completed', 'reason_code': 'SMALL_MODEL_RETURNED', 'trace_complete': True}})
    before_terminal = live_state(host)
    rgb.on_terminal(event, recorder.states[-1])
    vis.on_state(recorder.states[-1], event, terminal=True)
    assert live_state(host) == before_terminal
    episode = recorder.finish('completed', 'SMALL_MODEL_RETURNED')
    er = store.put_document(recorder.document(episode, created_at=utc_now())).to_dict()
    rgb.bind_episode(er, episode['termination']['event'])
    online, visibility = rgb.close(), vis.close()
    assert online['status'] == 'complete', online['errors']
    assert visibility['status'] == 'pass', visibility['errors']
    assert host.step_attempts == steps and host.control_step == steps
    assert len(episode['actions']) == steps and len(episode['state_trace']) == steps+1
    assert episode['state_trace'][-1]['robot']['q'][0] > 0
    assert episode['state_trace'][-1]['entities']['object.a']['position_m'][0] > 0
    for cid in ('sensor.blocked', 'sensor.clear'):
        a = [r for r in online['frames'] if r['camera_id'] == cid]
        b = [r for r in visibility['frames'] if r['camera_id'] == cid]
        expected_steps = list(range(0, steps+1, 2)) + [steps]
        assert [r['control_step'] for r in a] == [r['control_step'] for r in b] == expected_steps
        assert [r['event_kind'] == 'terminal' for r in a] == [r['terminal'] for r in b]
        assert a[-1]['event_kind'] == 'terminal' and b[-1]['terminal']
        for r, v in zip(a, b):
            assert r['state_sha256'] == v['state_sha256'] == sha256_json(episode['state_trace'][r['control_step']])
            assert sha256_file(r['image']['path']) == r['image']['sha256']
            ids = np.load(v['segmentation_path'], allow_pickle=False)
            assert ids.shape == (120, 160) if cid == 'sensor.blocked' else ids.shape == (96, 128)
            target = [x['object_id'] for x in v['mapping']['labels'] if x['entity_id'] == 'object.a']
            count = int(np.isin(ids, target).sum())
            assert target and (count == 0 if cid == 'sensor.blocked' else count > 100)
    views = {'sensor.blocked': 'view.blocked', 'sensor.clear': 'view.clear'}
    capture_ref = observation_capture(store, episode, er, online, visibility, views=views)
    capture = store.load(ArtifactRef.from_dict(capture_ref))
    expected = list(range(0, steps+1, 2))
    for c in capture['cameras']:
        assert [f['control_step'] for f in c['frames']] == expected
        assert [f['frame_index'] for f in c['frames']] == list(range(len(expected)))
        assert all('segmentation' in f for f in c['frames'])
        terminal = c['terminal_frame']
        assert terminal['event_kind'] == 'terminal' and terminal['control_step'] == steps
        assert terminal['frame_index'] == len(expected)
        assert terminal['state_sha256'] == event['state_sha256']
        assert terminal['episode_ref'] == er and terminal['scene_ref'] == setup['scene_ref']
        assert terminal['intrinsics_ref'] == c['intrinsics_ref']
        assert 'segmentation' in terminal
        mapping = store.load(ArtifactRef.from_dict(terminal['segmentation']['mapping_ref']))
        assert mapping['frame_index'] == len(expected) and mapping['control_step'] == steps
        assert mapping['state_sha256'] == event['state_sha256']
        periodic = [r for r in online['frames'] if r['camera_id'] == c['camera_id'] and r['event_kind'] == 'periodic']
        assert [f['rgb_ref']['sha256'] for f in c['frames']] == [r['image']['sha256'] for r in periodic]
        original_terminal = next(r for r in online['frames'] if r['camera_id'] == c['camera_id'] and r['event_kind'] == 'terminal')
        assert terminal['rgb_ref']['sha256'] == original_terminal['image']['sha256']
    source = {'ref': store.put_json('threshold-source', {'scope': 'task.a', 'model_sha256': setup['source_sha256']['small_model.xml']}).to_dict(),
              'scope': 'task.a', 'basis': 'small XML motor range and explicit software thresholds, not AIRBOT facts'}
    t = lambda value: {'value': value, 'source': deepcopy(source)}
    spec = {'schema': 'datafarm.task-quality-spec/1', 'task_id': 'task.a', 'task_ref': setup['task_ref'],
        'critical_roles': [{'role': 'interaction', 'entity_id': 'object.a', 'views': list(views.values())}],
        'cameras': [{'camera_id': cid, 'view_id': vid, 'variant_id': 'raw', 'sample_stride_steps': 2}
                    for cid, vid in views.items()],
        'visibility': {'min_pixels': t(10), 'min_visible_samples': t(2), 'max_invisible_steps': t(0)},
        'event_windows': [{'id': 'translate', 'event_kind': 'translate', 'required': True,
            'before_steps': 2, 'after_steps': 0, 'roles': ['interaction'], 'views': list(views.values()),
            'min_visible_samples': t(2), 'allow_occlusion_steps': t(0)}],
        'motion': {'joints': [{'name': 'joint', 'entity_id': 'robot', 'unit': 'm', 'range': [-.2, .2],
                              'min_delta_normalized': 1e-6, 'min_velocity_normalized': 1e-6, 'source': source}],
                   'position_delta_m': t(1e-6), 'rotation_delta_rad': t(1e-6), 'progress_events': ['translate'],
                   'require_task_progress': True, 'max_static_steps': t(1), 'min_useful_actions': t(1)},
        'segment_policy': {'allow_partial': True, 'min_actions': t(1), 'context_before_steps': t(0),
                           'context_after_steps': t(0)}}
    sr = store.put_json('task-quality-spec', spec).to_dict()
    original_episode = store.load_bytes(ArtifactRef.from_dict(er))
    gate = evaluate_observation_quality(store, er, sr, capture_ref)
    assert gate['state_action_eligibility']['status'] == 'pass', gate
    assert gate['rgb_eligibility']['status'] == 'pass', gate
    per = {r['camera_id']: r for r in gate['per_camera_eligibility']}
    assert per['sensor.blocked']['status'] == 'fail', per
    assert per['sensor.clear']['status'] == 'pass', per
    assert store.load_bytes(ArtifactRef.from_dict(er)) == original_episode
    (tmp_path / 'gate.json').write_text(json.dumps(gate, indent=2))
    summary = {'schema': 'datafarm.native-visibility-integration-case/1', 'status': 'pass',
        'created_at': utc_now(), 'mujoco_version': mujoco.__version__, 'steps': steps,
        'visibility_first': visibility_first, 'callback_order': chains, 'same_MjData': True,
        'online_frames': len(online['frames']), 'visibility_frames': len(visibility['frames']),
        'quality_frames_per_camera': len(expected), 'initial_poststep_terminal': True,
        'source_code_hashes': {name: sha256_file(__import__(name, fromlist=['__file__']).__file__) for name in
            ('datafarm.adapters.render.native_visibility', 'datafarm.render.native_online_capture',
             'datafarm.adapters.sim.mujoco_runtime', 'datafarm.task.observation_quality')},
        'camera_dimensions': {c['camera_id']: c['intrinsics'] for c in cameras},
        'state_action_eligibility': gate['state_action_eligibility'], 'rgb_eligibility': gate['rgb_eligibility'],
        'per_camera_eligibility': gate['per_camera_eligibility'], 'episode_ref': er,
        'capture_ref': capture_ref, 'quality_spec_ref': sr, 'model_sha256': setup['source_sha256']['small_model.xml'],
        'root': str(tmp_path), 'gate_path': str(tmp_path / 'gate.json'),
        'qualification': 'real_small_MuJoCo_not_full_AIRBOT_or_Isaac'}
    (tmp_path / 'integration-case.json').write_text(json.dumps(summary, indent=2))
    return store, episode, er, online, visibility, capture_ref, spec, summary


@pytest.mark.parametrize('steps', [4, 5])
@pytest.mark.parametrize('visibility_first', [False, True])
def test_real_same_mjdata_callback_chain_initial_poststep_terminal_two_views(tmp_path, steps, visibility_first):
    _small_same_data_capture(tmp_path, steps=steps, visibility_first=visibility_first)


def test_real_capture_conversion_rejects_ambiguous_or_wrong_clock_evidence(tmp_path):
    """Negative controls derive metadata copies, never edit the captured PNG/ID/state bytes."""
    import json
    from pathlib import Path
    from datafarm.adapters.render.native_visibility import observation_capture
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.kernel.io import sha256_file
    from datafarm.task.observation_quality import evaluate_observation_quality

    store, episode, er, online, visibility, capture_ref, spec, summary = _small_same_data_capture(tmp_path, steps=4)
    original = store.load_bytes(ArtifactRef.from_dict(er))
    raw_hashes = {r['image']['path']: sha256_file(r['image']['path']) for r in online['frames']}
    rejected = []
    for label, modify in (
        ('rgb-clock', lambda o, v: o['frames'][0].update(time_s=.1)),
        ('id-clock', lambda o, v: v['frames'][0].update(time_s=.1)),
        ('duplicate-id', lambda o, v: v['frames'].append(deepcopy(v['frames'][0]))),
        ('duplicate-rgb', lambda o, v: o['frames'].append(deepcopy(o['frames'][0]))),
        ('rgb-state', lambda o, v: o['frames'][0].update(state_sha256='f'*64)),
        ('id-transform', lambda o, v: v['frames'][0]['T_world_camera'][0].__setitem__(3, .1)),
        ('episode-binding', lambda o, v: o['episode_ref'].update(sha256='f'*64)),
    ):
        o, v = deepcopy(online), deepcopy(visibility)
        modify(o, v)
        with pytest.raises(ValueError, match='native visibility'):
            observation_capture(store, episode, er, o, v,
                                views={'sensor.blocked': 'view.blocked', 'sensor.clear': 'view.clear'})
        rejected.append(label)
    controls = []
    # The all-occluded stream by itself excludes RGB, while keeping useful state/actions.
    capture = store.load(ArtifactRef.from_dict(capture_ref))
    for label, cameras in (
        ('only-occluded', [deepcopy(capture['cameras'][0])]),
        ('segmentation-missing', deepcopy(capture['cameras'])),
    ):
        negative_spec = deepcopy(spec)
        if label == 'only-occluded':
            negative_spec['cameras'] = [negative_spec['cameras'][0]]
            negative_spec['critical_roles'][0]['views'] = ['view.blocked']
            negative_spec['event_windows'][0]['views'] = ['view.blocked']
        else:
            missing_ref = observation_capture(store, episode, er, online,
                {**visibility, 'frames': [], 'status': 'abstain'},
                views={'sensor.blocked': 'view.blocked', 'sensor.clear': 'view.clear'})
            cameras = store.load(ArtifactRef.from_dict(missing_ref))['cameras']
            assert all('segmentation' not in f for c in cameras for f in c['frames'] + [c['terminal_frame']])
        cr = store.put_json('observation-capture', {**capture, 'cameras': cameras}).to_dict()
        sr = store.put_json('task-quality-spec', negative_spec).to_dict()
        gate = evaluate_observation_quality(store, er, sr, cr)
        assert gate['state_action_eligibility']['status'] == 'pass', gate
        assert gate['rgb_eligibility']['status'] == ('fail' if label == 'only-occluded' else 'abstain'), gate
        assert not gate['eligible']
        path = Path(summary['root']) / f'{label}-gate.json'
        path.write_text(json.dumps(gate, indent=2))
        controls.append({'case': label, 'capture_ref': cr, 'spec_ref': sr,
                         'state_action': gate['state_action_eligibility']['status'],
                         'rgb': gate['rgb_eligibility']['status'], 'gate_path': str(path)})
    assert store.load_bytes(ArtifactRef.from_dict(er)) == original
    assert all(sha256_file(p) == h for p, h in raw_hashes.items())
    summary.update(negative_binding_controls=rejected, negative_gate_controls=controls,
                   raw_rgb_and_episode_unchanged=True)
    (Path(summary['root']) / 'integration-case.json').write_text(json.dumps(summary, indent=2))


@pytest.mark.parametrize("last", [4, 5])
def test_conversion_cpu_preserves_periodic_and_terminal_files(tmp_path, monkeypatch, last):
    """Artifact conversion only; no renderer, physics, or invented real evidence."""
    from pathlib import Path
    from PIL import Image
    from datafarm.adapters.render.native_visibility import observation_capture
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.kernel.io import sha256_file, sha256_json
    from datafarm.kernel.store import ArtifactStore
    from datafarm.render.plan import matrix_pose
    store = ArtifactStore(tmp_path / "store")
    states = [{"control_step": i, "time_s": i / 120} for i in range(last + 1)]
    er = {"kind": "episode-ir", "sha256": "a" * 64, "media_type": "application/json"}
    sr = {"kind": "ir.scene-graph", "sha256": "b" * 64, "media_type": "application/json"}
    episode = {"setup": {"scene_ref": sr, "task_id": "cpu"}, "state_trace": states}
    k = {"width": 4, "height": 4, "fx": 3., "fy": 3., "cx": 2., "cy": 2.}
    online = {"episode_ref": er, "status": "complete", "write_finished": True,
        "render_request": {"every_n_steps": 2, "cameras": [{"camera_id": "camera.cpu", "intrinsics": k}]},
        "frames": []}
    visibility = {"frames": []}
    for index, (step, terminal) in enumerate([(i, False) for i in range(0, last + 1, 2)] + [(last, True)]):
        path = tmp_path / f"rgb-{index}.png"
        Image.new("RGB", (4, 4), (42 if terminal else 12, 2, 3)).save(path)
        seg = tmp_path / f"seg-{index}.npy"
        np.save(seg, np.ones((4, 4), dtype=np.uint32), allow_pickle=False)
        transform = np.eye(4); transform[2, 3] = 2 if terminal else 1
        clock = {"camera_id": "camera.cpu", "control_step": step, "time_s": states[step]["time_s"],
                 "state_sha256": sha256_json(states[step])}
        online["frames"].append({**clock, "event_kind": "terminal" if terminal else "periodic",
            "status": "ok", "write_finished": True, "T_world_camera_opencv": transform.tolist(),
            "image": {"path": str(path), "sha256": sha256_file(path)}})
        visibility["frames"].append({**clock, "terminal": terminal, "status": "pass",
            "T_world_camera": transform.tolist(), "segmentation_path": str(seg),
            "segmentation_sha256": sha256_file(seg), "mapping": {"method": "native_object_id",
                "reliable": True, "labels": [{"object_id": 1, "entity_id": "object"}], "background_ids": [0]}})
    original = Path.read_bytes
    def bounded(self):
        if self.suffix in (".png", ".npy"):
            pytest.fail("raw image/labels must use file publisher")
        return original(self)
    monkeypatch.setattr(Path, "read_bytes", bounded)
    ref = observation_capture(store, episode, er, online, visibility, views={"camera.cpu": "view.cpu"})
    camera = store.load(ArtifactRef.from_dict(ref))["cameras"][0]
    periodic = [r for r in online["frames"] if r["event_kind"] == "periodic"]
    assert [f["rgb_ref"]["sha256"] for f in camera["frames"]] == [r["image"]["sha256"] for r in periodic]
    assert [f["control_step"] for f in camera["frames"]] == list(range(0, last + 1, 2))
    terminal = camera["terminal_frame"]
    assert terminal["frame_index"] == len(periodic) and terminal["control_step"] == last
    assert terminal["rgb_ref"]["sha256"] == online["frames"][-1]["image"]["sha256"]
    assert terminal["T_world_camera"] == matrix_pose(np.array(online["frames"][-1]["T_world_camera_opencv"]))
    assert terminal["episode_ref"] == er and terminal["scene_ref"] == sr
    mapping = store.load(ArtifactRef.from_dict(terminal["segmentation"]["mapping_ref"]))
    assert mapping["frame_index"] == len(periodic) and mapping["control_step"] == last
    assert mapping["state_sha256"] == terminal["state_sha256"]
    assert len(store.load(ArtifactRef.from_dict(camera["extrinsics_ref"]))["frames"]) == len(periodic)
    online["frames"] = periodic
    with pytest.raises(ValueError, match="independent terminal"):
        observation_capture(store, episode, er, online, visibility)
