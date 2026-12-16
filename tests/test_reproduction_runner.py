"""Deployment lifecycle tests; software fixtures, never Production evidence."""
from pathlib import Path
import sys
import pytest
from datafarm.entry.reproduction import Stages,write_new


def test_no_overwrite_and_identity_resume(tmp_path):
    out=tmp_path/'run';s=Stages(out,{'source':'a'})
    with pytest.raises(ValueError,match='fresh'):Stages(out,{'source':'a'})
    assert Stages(out,{'source':'a'},True).state==s.state
    with pytest.raises(ValueError,match='identity'):Stages(out,{'source':'b'},True)
    value=out/'input.json';write_new(value,{'x':1});before=value.read_bytes()
    write_new(value,{'x':1})
    with pytest.raises(ValueError,match='differs'):write_new(value,{'x':2})
    assert value.read_bytes()==before


def test_complete_reuse_checks_hash_and_failed_stage_not_replayed(tmp_path):
    s=Stages(tmp_path/'run',{'a':1});target=s.output/'answer'
    argv=[sys.executable,'-c',"from pathlib import Path; Path("+repr(str(target))+").write_text('ok')"]
    s.stage('probe',argv,outputs=[target]);before=target.stat().st_mtime_ns
    s.stage('probe',argv,outputs=[target]);assert target.stat().st_mtime_ns==before
    target.write_text('changed')
    with pytest.raises(ValueError,match='drifted'):s.stage('probe',argv,outputs=[target])
    with pytest.raises(RuntimeError,match='failed'):s.stage('fault',[sys.executable,'-c','raise SystemExit(7)'])
    assert s.state['stages']['fault']['returncode']==7
    with pytest.raises(ValueError,match='retained'):s.stage('fault',[sys.executable,'-c','pass'])
    assert s.state['status']=='failed'


def test_interrupted_stage_cannot_self_certify(tmp_path):
    s=Stages(tmp_path/'run',{'a':1});s.state['stages']['partial']={'status':'RUNNING','pid':123};s.save()
    resumed=Stages(s.output,{'a':1},True)
    with pytest.raises(ValueError,match='incomplete'):resumed.stage('partial',[sys.executable,'-c','pass'])


def test_rejected_existing_run_never_changes_evidence(tmp_path,monkeypatch):
    from datafarm.entry import reproduction as r
    out=tmp_path/'prior';out.mkdir();marker=out/'run.json';marker.write_text('{"status":"complete"}')
    before=marker.read_bytes()
    monkeypatch.setattr(r,'preflight',lambda *a,**k: (_ for _ in ()).throw(AssertionError('must reject before preflight')))
    assert r.main(['native','--restored',str(tmp_path/'missing'),'--output',str(out)])==2
    assert marker.read_bytes()==before


@pytest.fixture
def image_source(tmp_path):
    """Real tiny MP4s with synthetic IR; never a Production run."""
    import json
    from copy import deepcopy
    from test_b_image_hdf5 import source
    from test_render_isaac_plan import IDENTITY
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.adapters.export.hdf5_episode import write_episode_hdf5
    # Reuse the established software fixture, then make camera motion source-consistent.
    store, reference, manifest = source.__wrapped__(tmp_path)
    spec = store.load(ArtifactRef.from_dict(manifest['render_spec']))
    spec['engine'] = 'mujoco_native'; spec['lights'] = []
    for view, variant, stream in zip(spec['views'], spec['variants'], manifest['streams'], strict=True):
        camera = view.pop('camera_id')
        view.update(kind='virtual', pose=deepcopy(IDENTITY), intrinsics={'fx':12,'fy':12,'cx':8,'cy':8,'width':16,'height':16})
        stream['camera_id'] = 'view.'+view['view_id']; variant['light_set'] = []
        stream['extrinsics'] = store.put_json('camera.extrinsics', {'convention':'opencv', 'frames':[
            {'frame_index':i,'control_step':step,'T_world_camera':deepcopy(IDENTITY)} for i,step in enumerate((0,4,8))]}).to_dict()
        for row in manifest['frame_map']:
            if row['variant_id'] == stream['variant_id']:
                row['camera_id'] = stream['camera_id']; row['extrinsics'] = stream['extrinsics']
    manifest['render_spec'] = store.put_json('ir.render-spec',spec).to_dict()
    manifest['engine'] = {'name':'mujoco_native','mujoco':'3.12.0'}
    payload = store.document(ArtifactRef.from_dict(reference)).payload
    # Author new synthetic terminal images through the real capture API. This
    # exercises serialization and binding, not a live renderer or physical run.
    import numpy as np
    from datafarm.render import terminal_capture as tc
    event, origin = tc.source_event(payload)
    terminal_views = []
    for index, stream in enumerate(manifest['streams']):
        calibration = store.load(ArtifactRef.from_dict(stream['intrinsics']))
        pixels = np.full((calibration['height'], calibration['width'], 3),
                         event['control_step'] + 20 * index, dtype=np.uint8)
        row = tc.capture_view(event, stream['camera_id'], stream['variant_id'],
                              stream['intrinsics'], calibration, ['rgb'],
                              lambda: ({'rgb': pixels.copy()}, deepcopy(IDENTITY)), store)
        assert row['status'] == 'ok', row['reason']
        terminal_views.append(row)
    manifest['terminal_capture'] = tc.receipt(
        event=event, origin=origin, episode_ref=reference,
        scene_ref=manifest['scene_graph'], spec_ref=manifest['render_spec'],
        views=terminal_views, encode_complete=True, write_complete=True)
    mref = store.put_json('ir.render-manifest',manifest).to_dict()
    path = tmp_path/'images.h5'
    write_episode_hdf5(payload,path,episode_ref=reference,store=store,render_manifest_ref=mref)
    return store,payload,reference,mref,path


def test_synthetic_terminal_fixture_closes_actual_episode_tail(image_source):
    import h5py
    import numpy as np
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.render import terminal_capture as tc
    store,payload,reference,mref,path=image_source
    manifest=store.load(ArtifactRef.from_dict(mref))
    capture=manifest['terminal_capture']
    event,origin=tc.source_event(payload)
    assert capture['event']==event and capture['event_origin']==origin=='recorded'
    assert capture['episode']==reference and capture['status']=='complete'
    assert capture['flush']=={'encode':'complete','write':'complete','pending':0}
    with h5py.File(path,'r') as h:
        for index,stream in enumerate(manifest['streams']):
            group=h[f"frames/{stream['camera_id']}/{stream['variant_id']}"]
            assert group['control_step'][:].tolist()==[0,4,8]
            terminal=group['terminal']
            assert terminal['control_step'][()]==len(payload['actions'])==9
            assert terminal['time_s'][()]==payload['state_trace'][-1]['time_s']
            assert terminal.attrs['state_sha256']==event['state_sha256']
            np.testing.assert_array_equal(terminal['rgb'][:],np.full(
                (16,16,3),9+20*index,dtype=np.uint8))
            assert group['observation_intervals/end_step'][-1]==9
            assert group['observation_intervals/end_kind'].asstr()[-1]=='terminal'


@pytest.mark.parametrize('change',['missing','incomplete','state','time'])
def test_synthetic_terminal_fixture_still_rejects_invalid_capture(image_source,tmp_path,change):
    from datafarm.adapters.export.hdf5_episode import write_episode_hdf5
    from datafarm.kernel.artifacts import ArtifactRef
    store,payload,reference,mref,path=image_source
    manifest=store.load(ArtifactRef.from_dict(mref))
    capture=manifest['terminal_capture']
    if change=='missing':del manifest['terminal_capture']
    elif change=='incomplete':
        capture.update(status='failed',reason='SYNTHETIC_CAPTURE_FAILURE')
        capture['flush']['write']='failed'
    elif change=='state':capture['event']['state_sha256']='0'*64
    else:capture['views'][0]['time_s']+=1
    broken_ref=store.put_json('ir.render-manifest',manifest).to_dict()
    output=tmp_path/'rejected-terminal.h5'
    with pytest.raises(ValueError,match='terminal|capture'):
        write_episode_hdf5(payload,output,episode_ref=reference,store=store,render_manifest_ref=broken_ref)
    assert not output.exists()
    assert not list(tmp_path.glob('*.partial'))


def test_source_video_all_pixels_and_calibration_match(image_source):
    from datafarm.entry.reproduction import audit_source_images
    rows = audit_source_images(*image_source)
    assert len(rows) == 2
    assert all(row['all_decoded_pixels']=='PASS' for row in rows)


@pytest.mark.parametrize('change',['pixel','intrinsics-ref','intrinsics-value','extrinsics-ref','video-ref','pose','manifest-ref','fps','coverage'])
def test_source_image_single_variable_tamper_is_rejected(image_source, change):
    import h5py,json
    from datafarm.entry.reproduction import audit_source_images
    store,payload,reference,mref,path=image_source
    with h5py.File(path,'r+') as h:
        camera=next(iter(h['frames']));variant=next(iter(h['frames'][camera]));g=h['frames'][camera][variant]
        if change=='pixel':g['rgb'][1,0,0,0]=(int(g['rgb'][1,0,0,0])+1)%256
        elif change=='intrinsics-ref':g.attrs['intrinsics_ref']='{}'
        elif change=='intrinsics-value':g['intrinsics'].attrs['fx']=99
        elif change=='extrinsics-ref':g.attrs['extrinsics_ref']='{}'
        elif change=='video-ref':g.attrs['video_ref']='{}'
        elif change=='pose':g['T_world_camera'][0,0]=999
        elif change=='manifest-ref':h['meta'].attrs['render_manifest_ref']='{}'
        elif change=='fps':g.attrs['fps']=60
        else:del h['frames'][camera]
    with pytest.raises(ValueError):audit_source_images(store,payload,reference,mref,path)


@pytest.mark.parametrize('change',['q','dq','applied','requested','episode-ref'])
def test_complete_hdf5_state_action_tamper_is_rejected(image_source,change):
    import h5py
    from datafarm.entry.reproduction_backend_contract import audit_hdf5
    store,payload,reference,mref,path=image_source
    with h5py.File(path,'r+') as h:
        if change=='episode-ref':h['meta'].attrs['episode_ref']='{}'
        elif change in ('q','dq'):h['state/robots/robot/'+change][0,0]=9876
        else:h['action/robots/robot/'+change][0,0]=1234
    with pytest.raises(ValueError):audit_hdf5(payload,path,reference)



def test_complete_terminal_export_passes_both_reproduction_audits(image_source):
    from datafarm.entry.reproduction_backend_contract import audit_hdf5
    from datafarm.entry.reproduction import audit_source_images
    store, payload, reference, manifest_ref, path = image_source
    report = audit_hdf5(payload, path, reference)
    assert report['status'] == 'PASS'
    assert len(report['streams']) == 2  # terminal RGB is NOT another periodic stream
    assert all(s['terminal_timing_and_action_tail'] == 'PASS' for s in report['streams'])
    rows = audit_source_images(store, payload, reference, manifest_ref, path)
    assert all(r['terminal_pixels_time_pose_and_action_tail'] == 'PASS' for r in rows)


@pytest.mark.parametrize('selected_index', [0, 1])
def test_terminal_export_selected_variant_subset_passes_readback(image_source, tmp_path, selected_index):
    from datafarm.adapters.export.hdf5_episode import write_episode_hdf5
    from datafarm.entry.reproduction_backend_contract import audit_hdf5
    from datafarm.kernel.artifacts import ArtifactRef
    store, payload, reference, mref, _ = image_source
    manifest = store.load(ArtifactRef.from_dict(mref))
    stream = manifest['streams'][selected_index]
    path = tmp_path / 'selected-variant.h5'
    write_episode_hdf5(payload, path, episode_ref=reference, store=store,
                       render_manifest_ref=mref, variants=[stream['variant_id']])
    report = audit_hdf5(payload, path, reference)
    assert report['status'] == 'PASS'
    assert len(report['streams']) == 1
    assert report['streams'][0]['path'] == stream['camera_id'] + '/' + stream['variant_id']
    assert report['streams'][0]['terminal_timing_and_action_tail'] == 'PASS'


@pytest.mark.parametrize('fault', [
    'terminal', 'terminal-rgb', 'terminal-step', 'terminal-time', 'terminal-pose',
    'terminal-status', 'terminal-state-hash', 'terminal-mode', 'terminal-rgb-ref',
    'terminal-step-shape', 'terminal-time-dtype', 'terminal-pose-shape',
    'mapping', 'mapping-end_step', 'mapping-end_kind', 'mapping-end_index',
    'mapping-start_time_s', 'mapping-start_index', 'mapping-start_kind',
    'mapping-end-time', 'mapping-final-step', 'mapping-final-kind', 'mapping-final-index',
    'mapping-truncated', 'metadata-missing', 'metadata-incomplete',
    'metadata-event', 'terminal-coverage', 'metadata-and-terminal-downgraded',
])
def test_new_terminal_and_tail_corruption_rejected_by_both_audits(image_source, fault):
    import h5py
    import numpy as np
    import json
    from datafarm.entry.reproduction_backend_contract import audit_hdf5
    from datafarm.entry.reproduction import audit_source_images
    store, payload, reference, manifest_ref, path = image_source
    with h5py.File(path, 'r+') as h:
        camera = next(iter(h['frames'])); variant = next(iter(h['frames'][camera]))
        group = h['frames'][camera][variant]; terminal = group['terminal']
        mapping = group['observation_intervals']
        if fault == 'terminal': del group['terminal']
        elif fault == 'terminal-rgb': del terminal['rgb']
        elif fault == 'terminal-step': terminal['control_step'][()] = 8
        elif fault == 'terminal-time': terminal['time_s'][()] += .01
        elif fault == 'terminal-pose': terminal['T_world_camera'][0] = 99
        elif fault.startswith('terminal-') and fault in ('terminal-status', 'terminal-state-hash', 'terminal-mode', 'terminal-rgb-ref'):
            key = {'terminal-status':'capture_status', 'terminal-state-hash':'state_sha256',
                   'terminal-mode':'mode', 'terminal-rgb-ref':'rgb_ref'}[fault]
            terminal.attrs[key] = '{}' if key == 'rgb_ref' else 'corrupted'
        elif fault == 'terminal-step-shape':
            value = terminal['control_step'][()]; del terminal['control_step']
            terminal['control_step'] = np.array([value], dtype=np.int64)
        elif fault == 'terminal-time-dtype':
            value = terminal['time_s'][()]; del terminal['time_s']
            terminal['time_s'] = np.array(value, dtype=np.float32)
        elif fault == 'terminal-pose-shape':
            value = terminal['T_world_camera'][()]; del terminal['T_world_camera']
            terminal['T_world_camera'] = value.reshape(1, 7)
        elif fault == 'mapping': del group['observation_intervals']
        elif fault.startswith('mapping-') and fault.split('-', 1)[1] in mapping:
            del mapping[fault.split('-', 1)[1]]
        elif fault == 'mapping-end-time': mapping['end_time_s'][-1] -= .001
        elif fault == 'mapping-final-step': mapping['end_step'][-1] = 8
        elif fault == 'mapping-final-kind': mapping['end_kind'][-1] = 'periodic'
        elif fault == 'mapping-final-index': mapping['end_index'][-1] = 2
        elif fault == 'mapping-truncated':
            # Every retained row is valid, but action [8,9] is no longer covered.
            for key in list(mapping):
                values = mapping[key][()]; dtype = mapping[key].dtype
                del mapping[key]; mapping.create_dataset(key, data=values[:-1], dtype=dtype)
        elif fault == 'metadata-missing': del h['meta'].attrs['terminal_capture']
        elif fault in ('metadata-incomplete', 'metadata-event'):
            capture = json.loads(h['meta'].attrs['terminal_capture'])
            if fault == 'metadata-incomplete': capture['status'] = 'failed'
            else: capture['event']['time_s'] += .001
            h['meta'].attrs['terminal_capture'] = json.dumps(capture)
        elif fault == 'terminal-coverage': group.attrs['terminal_coverage'] = 'unknown_legacy'
        elif fault == 'metadata-and-terminal-downgraded':
            # Source manifest still declares a complete capture: no legacy bypass.
            h['meta'].attrs['terminal_capture'] = ''
            h['meta'].attrs['image_completeness'] = 'unknown_legacy'
            for cid in h['frames']:
                for vid in h['frames'][cid]:
                    g = h['frames'][cid][vid]
                    del g['terminal']; del g['observation_intervals']
                    g.attrs['terminal_coverage'] = 'unknown_legacy'
        else: raise AssertionError(fault)
    if fault == 'metadata-and-terminal-downgraded':
        # No-store audit cannot distinguish a completely stripped legacy file.
        # The independently authenticated RenderManifest makes the source audit
        # fail closed, even if every in-file new-format marker was removed.
        assert audit_hdf5(payload, path, reference)['status'] == 'PASS'
    else:
        with pytest.raises(ValueError, match='terminal|capture|mapping'):
            audit_hdf5(payload, path, reference)
    with pytest.raises(ValueError, match='terminal|capture|mapping'):
        audit_source_images(store, payload, reference, manifest_ref, path)


def test_terminal_pixel_tamper_requires_source_artifact_comparison(image_source):
    import h5py
    from datafarm.entry.reproduction_backend_contract import audit_hdf5
    from datafarm.entry.reproduction import audit_source_images
    store, payload, reference, manifest_ref, path = image_source
    with h5py.File(path, 'r+') as h:
        camera = next(iter(h['frames'])); variant = next(iter(h['frames'][camera]))
        rgb = h['frames'][camera][variant]['terminal/rgb']
        rgb[0, 0, 0] = (int(rgb[0, 0, 0]) + 1) % 256
    # A file hash/shape alone cannot authenticate source pixel content.
    assert audit_hdf5(payload, path, reference)['status'] == 'PASS'
    with pytest.raises(ValueError, match='terminal rgb pixels differ'):
        audit_source_images(store, payload, reference, manifest_ref, path)


def resized_image_source(image_source, tmp_path, n, *, depth=False, bad_terminal_pose=False, legacy=False, physical=False):
    """Real exporter/PNG/MP4 path, synthetic recorded state and rendered pixels."""
    import numpy as np
    from copy import deepcopy
    from b_contract_fixtures import state
    from datafarm.adapters.render.isaac.video import Encoder
    from datafarm.adapters.export.hdf5_episode import write_episode_hdf5
    from datafarm.expert.episode import EpisodeRecorder
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.render import plan, terminal_capture as tc
    from test_render_isaac_plan import IDENTITY
    store, original, _, mref, _ = image_source
    original = deepcopy(original)
    manifest = store.load(ArtifactRef.from_dict(mref))
    spec = store.load(ArtifactRef.from_dict(manifest['render_spec']))
    if legacy or physical:
        graph = store.load(ArtifactRef.from_dict(original['setup']['scene_ref']))
        # Physical camera fixture includes a link-mounted wrist camera. Legacy
        # uses static mounts because it tests the format, not wrist motion.
        for camera in graph['cameras']:
            camera.update(mount='world', offset=deepcopy(IDENTITY))
            camera.pop('link', None)
        if physical:
            wrist = graph['cameras'][1]
            wrist.update(mount='robot', link='base_link', offset={**deepcopy(IDENTITY), 'frame_id':'base_link'})
        scene_ref = store.put_json('ir.scene-graph', graph).to_dict()
        original['setup']['scene_ref'] = scene_ref
        spec['scene_graph'] = scene_ref
        for view, stream, camera in zip(spec['views'], manifest['streams'], graph['cameras'], strict=True):
            view.pop('pose'); view.pop('intrinsics')
            view.update(kind='physical', camera_id=camera['camera_id'])
            stream['camera_id'] = camera['camera_id']
        if legacy:
            spec['engine'] = 'isaac_rtx'
            spec['lights'] = [{'light_id': 'legacy.fixture.light', 'type': 'dome',
                               'color_temperature': 6500., 'intensity': 1000.}]
            for variant in spec['variants']:
                variant['light_set'] = ['legacy.fixture.light']
    r = EpisodeRecorder(deepcopy(original['setup']), max_steps=20, max_bytes=1000000)
    def measured(k):
        result = {**state(k), 'time_s': k/120}
        if physical:
            result['entities']['robot']['links']['base_link'] = {k: deepcopy(IDENTITY[k]) for k in ('position_m', 'quaternion_xyzw')}
        return result
    r.initial(measured(0))
    for k in range(n):
        r.input({}, {}, {'call_id':'fixture'})
        r.measured(measured(k+1))
    payload = r.finish('completed', 'SOFTWARE_FIXTURE')
    ref = store.put_document(r.document(payload, created_at='2026-12-11T00:00:00Z')).to_dict()
    spec['episode'] = ref
    if depth:
        for view in spec['views']: view['modalities'] = ['rgb', 'depth']
    spec_ref = store.put_json('ir.render-spec', spec).to_dict()
    streams, frames = [], {}
    steps = list(range(0, n+1, 4))
    for i, stream in enumerate(manifest['streams']):
        stream = deepcopy(stream)
        encoder = Encoder(tmp_path / (stream['variant_id'] + '-resized.mp4'), width=16, height=16, fps=30, crf=18)
        for k in steps: encoder.write(np.full((16,16,3), k+20*i, dtype=np.uint8))
        stream['video'] = store.put_bytes('render.video', encoder.close(), media_type='video/mp4').to_dict()
        stream['frame_count'] = len(steps)
        stream['extrinsics'] = store.put_json('camera.extrinsics', {'convention':'opencv', 'frames':[
            {'frame_index':j, 'control_step':k, 'T_world_camera':deepcopy(IDENTITY)} for j,k in enumerate(steps)]}).to_dict()
        streams.append(stream)
        frames[stream['variant_id']] = [{'frame_index':j,'control_step':k,'status':'ok'} for j,k in enumerate(steps)]
    manifest = plan.manifest(spec_ref=spec_ref, spec=spec, streams=streams, frames=frames,
                             engine=({'name':'isaac_rtx','isaac_sim':'software-double','isaac_lab':'software-double'} if legacy else
                                     {'name':spec['engine'],'mujoco':'software-double'}), playback={
                                 'status':'verified','max_position_error_m':0,'max_joint_error':0,
                                 'tolerance_m':.001,'notes':'software fixture'})
    event, origin = tc.source_event(payload)
    rows = []
    for i, stream in enumerate(streams):
        calibration = store.load(ArtifactRef.from_dict(stream['intrinsics']))
        transform = deepcopy(IDENTITY)
        if bad_terminal_pose: transform['position_m'][0] = 123.
        pixels = {'rgb':np.full((16,16,3), n+20*i, dtype=np.uint8)}
        if depth: pixels['depth'] = np.full((16,16), .4+i, dtype=np.float32)
        row = tc.capture_view(event, stream['camera_id'], stream['variant_id'], stream['intrinsics'],
                              calibration, ['rgb','depth'] if depth else ['rgb'],
                              lambda: (pixels, transform), store)
        assert row['status'] == 'ok'
        rows.append(row)
        if depth: manifest['streams'][i]['depth_frames'] = [row['images']['depth']] * len(steps)
    if not legacy:
        manifest['terminal_capture'] = tc.receipt(event=event, origin=origin, episode_ref=ref,
            scene_ref=spec['scene_graph'], spec_ref=spec_ref, views=rows, encode_complete=True, write_complete=True)
    mref = store.put_json('ir.render-manifest', manifest).to_dict()
    path = tmp_path / 'resized.h5'
    write_episode_hdf5(payload, path, episode_ref=ref, store=store, render_manifest_ref=mref)
    return store, payload, ref, mref, path


@pytest.mark.parametrize('n', [0, 1, 4, 8, 9, 10])
def test_zero_actions_grid_hit_and_off_grid_terminal_exports_pass(image_source, tmp_path, n):
    from datafarm.entry.reproduction_backend_contract import audit_hdf5
    from datafarm.entry.reproduction import audit_source_images
    store, payload, reference, mref, path = resized_image_source(image_source, tmp_path, n)
    assert audit_hdf5(payload, path, reference)['status'] == 'PASS'
    rows = audit_source_images(store, payload, reference, mref, path)
    assert all(row['terminal_pixels_time_pose_and_action_tail'] == 'PASS' for row in rows)


@pytest.mark.parametrize('fault', [None, 'missing', 'pixel', 'nan', 'negative'])
def test_complete_rgb_depth_export_and_terminal_depth_corruption(image_source, tmp_path, fault):
    import h5py
    import numpy as np
    from datafarm.entry.reproduction_backend_contract import audit_hdf5
    from datafarm.entry.reproduction import audit_source_images
    store, payload, reference, mref, path = resized_image_source(image_source, tmp_path, 9, depth=True)
    if fault is None:
        assert audit_hdf5(payload, path, reference)['status'] == 'PASS'
        assert all(row['terminal_pixels_time_pose_and_action_tail'] == 'PASS'
                   for row in audit_source_images(store, payload, reference, mref, path))
        return
    with h5py.File(path, 'r+') as h:
        camera = next(iter(h['frames'])); variant = next(iter(h['frames'][camera]))
        terminal = h['frames'][camera][variant]['terminal']
        if fault == 'missing': del terminal['depth']
        else: terminal['depth'][0, 0] = {'pixel': .5, 'nan': np.nan, 'negative': -1.}[fault]
    with pytest.raises(ValueError, match='terminal.*depth'):
        audit_source_images(store, payload, reference, mref, path)


def test_terminal_pose_must_match_recorded_state_not_only_manifest(image_source, tmp_path):
    from datafarm.entry.reproduction_backend_contract import audit_hdf5
    from datafarm.entry.reproduction import audit_source_images
    case = resized_image_source(image_source, tmp_path, 9, bad_terminal_pose=True)
    assert audit_hdf5(case[1], case[-1], case[2])['status'] == 'PASS'
    with pytest.raises(ValueError, match='terminal camera transform differs from source state'):
        audit_source_images(*case)


def test_legacy_image_export_without_terminal_remains_readable(image_source, tmp_path):
    from datafarm.entry.reproduction_backend_contract import audit_hdf5
    from datafarm.entry.reproduction import audit_source_images
    case = resized_image_source(image_source, tmp_path, 9, legacy=True)
    report = audit_hdf5(case[1], case[-1], case[2])
    assert report['status'] == 'PASS'
    assert all(s['terminal_timing_and_action_tail'] == 'UNKNOWN LEGACY' for s in report['streams'])
    rows = audit_source_images(*case)
    assert all(row['terminal_pixels_time_pose_and_action_tail'] == 'UNKNOWN LEGACY' for row in rows)


@pytest.mark.parametrize('bad_terminal_pose', [False, True])
def test_physical_terminal_camera_is_derived_from_recorded_link_state(image_source, tmp_path, bad_terminal_pose):
    from datafarm.entry.reproduction import audit_source_images
    case = resized_image_source(image_source, tmp_path, 9, physical=True, bad_terminal_pose=bad_terminal_pose)
    if bad_terminal_pose:
        with pytest.raises(ValueError, match='terminal camera transform differs from source state'):
            audit_source_images(*case)
    else:
        assert all(row['terminal_pixels_time_pose_and_action_tail'] == 'PASS' for row in audit_source_images(*case))


def test_thin_production_run_cannot_self_certify(tmp_path):
    from datafarm.entry.reproduction import audit_run_integrity
    with pytest.raises(FileNotFoundError):audit_run_integrity(tmp_path,None,{}, {})


def test_verify_missing_store_never_creates_it(tmp_path):
    from datafarm.entry.reproduction import verify_native
    with pytest.raises(ValueError,match='read-only'):verify_native(tmp_path/'absent')
    assert not (tmp_path/'absent').exists()

@pytest.fixture
def deployment_source(tmp_path):
    """Minimal source-binding unit fixture; no simulator/Judge success claim."""
    import copy,json
    from datafarm.entry import reproduction as r
    from datafarm.kernel.io import sha256_file
    run=tmp_path/'new'; work=run/'scene'; original=tmp_path/'restored'/'run'/'scene'
    roots={'run':original.parent,'robot':tmp_path/'restored'/'robot','simready':tmp_path/'restored'/'simready'}
    digest='a'*64; anchor='b'*64; expert=b'def run(actions): pass\n'
    import hashlib
    digest=hashlib.sha256(expert).hexdigest()
    def write(path,value):
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text(json.dumps(value))
    selected=roots['run']/'broker-attempt-101-position/expert_snapshot.py'; selected.parent.mkdir(parents=True);selected.write_bytes(expert)
    (run/'broker').mkdir(parents=True);(run/'broker/expert_snapshot.py').write_bytes(expert)
    (run/'broker/expert.sha256').write_text(digest+'  expert_snapshot.py\n')
    write(run/'expert-source.json',{'source':str(selected),'sha256':digest,'new_model_calls':0})
    runtime_ref={'kind':'sim.runtime-profile','sha256':'c'*64,'media_type':'application/json'}
    scene_ref={'kind':'ir.scene-graph','sha256':'d'*64,'media_type':'application/json'}
    settings={'control_profile':{'speed':0.15},'initial_joint_positions':{'q':0},'settle_steps':240,'solver':{'substeps':8}}
    runtime={**copy.deepcopy(settings),'backend':'mujoco_native','control_dt_s':1/120}
    setup={'scene_ref':scene_ref,'runtime_ref':runtime_ref,'expert_ref':{'kind':'expert','sha256':digest,'media_type':'text/x-python'},'control_profile':copy.deepcopy(settings['control_profile']),'control_dt_s':1/120,'initialization':{'settle_steps':240},'task_ref':{},'task_contract_ref':{},'attempt_id':'attempt.phase2.native.101'}
    for path in (original/'run-config.json',work/'run-config.json'):write(path,settings)
    for path in (original/'layout.json',work/'layout.json'):write(path,{'robot':{'node_id':'r'}})
    for path in (original/'collision/r.usda',work/'collision/r.usda'):
        path.parent.mkdir(parents=True,exist_ok=True);path.write_text('original collision bytes')
    prepared={'assets':{'r':{'package':'/old/robot','wrapper':'/old/r.usda','record':scene_ref}}}
    write(original/'prepared.json',prepared);write(work/'prepared.original.json',prepared)
    relocated=copy.deepcopy(prepared);relocated['assets']['r'].update(package=str(roots['robot']),wrapper=str(work/'collision/r.usda'))
    write(work/'prepared.json',relocated)
    inputs={'resource_manifest':'e'*64,'factory_sha256':'f'*64}; bundle=run/'frozen'
    write(run/'deployment-locators.json',{'original_manifest':inputs['resource_manifest'],'mappings':[{'asset':'r','package':str(roots['robot']),'source_root':None,'wrapper':str(work/'collision/r.usda')}],'frozen_ir_rewritten':False})
    write(run/'deployment-config.json',r.native_deployment_config(work,setup['task_ref'],setup['task_contract_ref'],bundle,anchor))
    config_hash=sha256_file(run/'deployment-config.json')
    trusted={'configuration_sha256':config_hash,'entry':'datafarm.entry.scene_job','expert_isolation':'bwrap','factory_sha256':inputs['factory_sha256']}
    argv=['python','--config',str(run/'deployment-config.json'),'--config-sha256',config_hash,'--factory-sha256',inputs['factory_sha256'],'--expert-isolation','bwrap','--expert','{run_dir}/expert_snapshot.py:{expert_class}']
    write(run/'adapter.json',{'rollout':{'trusted_scene':trusted,'sim':{'argv':argv}},'isolation':{'rollout':{'mode':'bwrap'}}})
    write(run/'broker/harness-job.json',{'seed':101,'purpose':'dev','attempt_id':setup['attempt_id']})
    graph={'runtime_profile':runtime_ref}
    class Store:
        def load_bytes(self,ref):return expert
        def load(self,ref):return graph if ref.sha256==scene_ref['sha256'] else runtime
    return run,Store(),setup,roots,inputs,bundle,anchor,graph,runtime,write


def test_complete_deployment_binding_positive(deployment_source):
    from datafarm.entry.reproduction import audit_deployment_inputs
    result=audit_deployment_inputs(*deployment_source[:7])
    assert result['runtime_binding']=='PASS' and result['locator_mapping']=='PASS'


@pytest.mark.parametrize('change',['snapshot','expert-hash','expert-ref','settle','control','solver','layout','runtime-ref','captured-control','prepared','mapping','wrapper','seed-map','budget','adapter-hash','broker-seed'])
def test_deployment_input_single_variable_tamper_rejected(deployment_source,change):
    import json
    from datafarm.entry.reproduction import audit_deployment_inputs
    run,store,setup,roots,inputs,bundle,anchor,graph,runtime,write=deployment_source
    # The positive binding is checked first; negative cannot hide an earlier fixture failure.
    audit_deployment_inputs(*deployment_source[:7])
    def mutate(path,fn):
        value=json.loads(path.read_text());fn(value);write(path,value)
    if change=='snapshot':(run/'broker/expert_snapshot.py').write_bytes(b'raise RuntimeError()')
    elif change=='expert-hash':(run/'broker/expert.sha256').write_text('0'*64+' expert_snapshot.py')
    elif change=='expert-ref':setup['expert_ref']['sha256']='0'*64
    elif change in ('settle','control','solver'):
        key={'settle':'settle_steps','control':'control_profile','solver':'solver'}[change]
        mutate(run/'scene/run-config.json',lambda v:v.update({key:999}))
    elif change=='layout':write(run/'scene/layout.json',{'changed':True})
    elif change=='runtime-ref':graph['runtime_profile']={'changed':True}
    elif change=='captured-control':setup['control_profile']={'changed':True}
    elif change=='prepared':write(run/'scene/prepared.json',{'changed':True})
    elif change=='mapping':write(run/'deployment-locators.json',{'changed':True})
    elif change=='wrapper':(run/'scene/collision/r.usda').write_text('different geometry')
    elif change=='seed-map':mutate(run/'deployment-config.json',lambda v:v['scene_check_by_seed'].update({'102':'unchecked'}))
    elif change=='budget':mutate(run/'deployment-config.json',lambda v:v['expert_budget'].update(max_calls=999))
    elif change=='adapter-hash':mutate(run/'adapter.json',lambda v:v['rollout']['trusted_scene'].update(configuration_sha256='0'*64))
    else:mutate(run/'broker/harness-job.json',lambda v:v.update(seed=102))
    with pytest.raises(ValueError):audit_deployment_inputs(*deployment_source[:7])
@pytest.mark.parametrize('name',['state/robots/robot/q','frames/view.head/head.m0.l0/rgb'])
def test_image_audit_rejects_same_valued_external_dependency(image_source,tmp_path,name):
    import h5py,shutil
    from datafarm.entry.reproduction import audit_source_images
    store,payload,reference,mref,path=image_source
    with h5py.File(path,'r') as h:
        if name.startswith('frames/'):
            camera=next(iter(h['frames']));variant=next(iter(h['frames'][camera]));name=f'frames/{camera}/{variant}/rgb'
    outside=tmp_path/'outside.h5';shutil.copyfile(path,outside)
    with h5py.File(path,'r+') as h:
        del h[name];h[name]=h5py.ExternalLink(str(outside),'/'+name)
    with pytest.raises(ValueError,match='self-contained'):audit_source_images(store,payload,reference,mref,path)

@pytest.fixture
def i04_raw_source(tmp_path):
    """I04 raw PNG/heterogeneous camera fixture, not simulator evidence."""
    from copy import deepcopy
    from dataclasses import replace
    from test_camera_decoupling import case_factory
    from test_render_isaac_plan import IDENTITY
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.render import plan, terminal_capture as tc

    def build(*, engine='isaac_rtx', count=3, sync=False, variants=1, legacy_view=None):
        case = case_factory.__wrapped__(tmp_path)(engine, count=count, last=9,
            mixed_fps=not sync, sync=sync, variants=variants)
        # Bind every physical pose to a real declared static mount. The existing
        # camera fixture deliberately uses arbitrary poses for export-only tests.
        for camera in case.scene['cameras']:
            camera.update(mount='world', offset=deepcopy(IDENTITY))
            camera.pop('link', None)
            if camera['camera_id'] == 'camera.overhead':
                camera['camera_id'] = 'sensor.overhead'
                case.spec['views'][0]['camera_id'] = 'sensor.overhead'
        scene_ref = case.store.put_json('ir.scene-graph', case.scene).to_dict()
        case.episode['setup']['scene_ref'] = scene_ref
        document = case.store.document(ArtifactRef.from_dict(case.episode_ref))
        case.episode_ref = case.store.put_document(replace(document, payload=case.episode)).to_dict()
        case.spec.update(scene_graph=scene_ref, episode=case.episode_ref)
        spec_ref = case.store.put_json('ir.render-spec', case.spec).to_dict()
        streams, frames = [], {}
        for source in case.manifest['streams']:
            stream = deepcopy(source)
            if stream['view_id'] == legacy_view:
                del stream['rgb_frames']
            stream['camera_id'] = plan.stream_camera_id(case.spec, stream['view_id'])
            entries = [r for r in case.manifest['frame_map'] if r['variant_id'] == stream['variant_id']]
            stream['extrinsics'] = case.store.put_json('camera.extrinsics', {
                'convention': 'opencv', 'frames': [
                    {'frame_index': r['frame_index'], 'control_step': r['control_step'],
                     'T_world_camera': deepcopy(IDENTITY)} for r in entries]}).to_dict()
            streams.append(stream)
            frames[stream['variant_id']] = [{'frame_index': r['frame_index'],
                'control_step': r['control_step'], 'status': 'ok'} for r in entries]
        case.manifest = plan.manifest(spec_ref=spec_ref, spec=case.spec, streams=streams,
            frames=frames, engine=case.manifest['engine'], playback=case.manifest['state_playback'])
        event, origin = tc.source_event(case.episode)
        rows = []
        for stream in streams:
            calibration = case.store.load(ArtifactRef.from_dict(stream['intrinsics']))
            pixels = case.pixels[stream['variant_id']][-1].copy()
            rows.append(tc.capture_view(event, stream['camera_id'], stream['variant_id'],
                stream['intrinsics'], calibration, ['rgb'],
                lambda pixels=pixels: ({'rgb': pixels}, deepcopy(IDENTITY)), case.store))
        case.manifest['terminal_capture'] = tc.receipt(event=event, origin=origin,
            episode_ref=case.episode_ref, scene_ref=scene_ref, spec_ref=spec_ref,
            views=rows, encode_complete=True, write_complete=True)
        case.manifest_ref = case.store.put_json('ir.render-manifest', case.manifest).to_dict()
        return case
    return build


def export_i04_case(case, **selectors):
    from datafarm.adapters.export.hdf5_episode import write_episode_hdf5
    write_episode_hdf5(case.episode, case.output, episode_ref=case.episode_ref,
        store=case.store, render_manifest_ref=case.manifest_ref, **selectors)


@pytest.mark.parametrize('engine', ['isaac_rtx', 'mujoco_native', 'newton_warp'])
@pytest.mark.parametrize('count,sync', [(1, False), (3, False), (3, True)])
def test_i04_raw_png_full_export_passes_source_audit(i04_raw_source, engine, count, sync):
    import h5py
    import numpy as np
    from datafarm.entry.reproduction import audit_source_images
    from datafarm.entry.reproduction_backend_contract import audit_hdf5
    from datafarm.adapters.export.hdf5_frames import _decode_video
    case = i04_raw_source(engine=engine, count=count, sync=sync)
    export_i04_case(case)
    assert audit_hdf5(case.episode, case.output, case.episode_ref)['status'] == 'PASS'
    rows = audit_source_images(case.store, case.episode, case.episode_ref, case.manifest_ref, case.output)
    assert len(rows) == count
    assert all(r['rgb_source'] == 'raw_png' and r['video_integrity'] == 'PASS' and
               r['terminal_pixels_time_pose_and_action_tail'] == 'PASS' for r in rows)
    # Explicitly demonstrate why comparing PNG to decoded lossy MP4 is invalid.
    stream = case.manifest['streams'][0]
    decoded = np.empty_like(case.pixels[stream['variant_id']])
    class Frames:
        shape = decoded.shape
        name = 'lossy diagnostic'
        def __setitem__(self, i, image): decoded[i] = image
    _decode_video(case.store, stream['video'], Frames(), 30)
    assert not np.array_equal(decoded, case.pixels[stream['variant_id']])
    with h5py.File(case.output, 'r') as h:
        for stream in case.manifest['streams']:
            group = h['frames'][stream['camera_id']][stream['variant_id']]
            np.testing.assert_array_equal(group['rgb'][()], case.pixels[stream['variant_id']])
            assert group['terminal/control_step'][()] == 9
            assert group['observation_intervals/end_step'][-1] == 9
            assert group.attrs['sync_group'] == ('rig.main' if sync else '')


@pytest.mark.parametrize('selector', ['camera', 'variant', 'both'])
@pytest.mark.parametrize('sync', [False, True])
def test_i04_explicit_subset_source_audit(i04_raw_source, selector, sync):
    from datafarm.entry.reproduction import audit_source_images
    case = i04_raw_source(sync=sync)
    stream = case.manifest['streams'][1]  # Virtual view, not a head/wrist alias.
    selection = {}
    if selector in ('camera', 'both'): selection['camera_ids'] = [stream['camera_id']]
    if selector in ('variant', 'both'): selection['variants'] = [stream['variant_id']]
    export_i04_case(case, **selection)
    args = (case.store, case.episode, case.episode_ref, case.manifest_ref, case.output)
    rows = audit_source_images(*args, **selection)
    assert len(rows) == 1 and rows[0]['camera'] == stream['camera_id']
    # Missing cameras must not be inferred as an authorized subset.
    with pytest.raises(ValueError, match='selected camera variants differ'):
        audit_source_images(*args)


def test_i04_ambiguous_variants_need_explicit_source_selection(i04_raw_source):
    from datafarm.entry.reproduction import audit_source_images
    case = i04_raw_source(count=1, variants=2)
    selection = {'variants': [case.manifest['streams'][1]['variant_id']]}
    export_i04_case(case, **selection)
    args = (case.store, case.episode, case.episode_ref, case.manifest_ref, case.output)
    assert len(audit_source_images(*args, **selection)) == 1
    with pytest.raises(ValueError, match='ambiguous'):
        audit_source_images(*args)


@pytest.mark.parametrize('fault', ['terminal', 'tail', 'tail-truncated', 'tail-kind',
    'terminal-pixel', 'raw-pixel', 'raw-refs', 'raw-ref-tamper', 'raw-source', 'raw-fidelity',
    'sync', 'sync-meta', 'rgb-meta', 'view-kind', 'view-id', 'time-source', 'downgrade'])
def test_i04_raw_terminal_tail_and_provenance_faults_rejected(i04_raw_source, fault):
    import h5py
    import numpy as np
    from datafarm.entry.reproduction import audit_source_images
    from datafarm.entry.reproduction_backend_contract import audit_hdf5
    case = i04_raw_source(sync=True)
    export_i04_case(case)
    args = (case.store, case.episode, case.episode_ref, case.manifest_ref, case.output)
    assert len(audit_source_images(*args)) == 3
    with h5py.File(case.output, 'r+') as h:
        stream = case.manifest['streams'][0]
        g = h['frames'][stream['camera_id']][stream['variant_id']]
        if fault == 'terminal': del g['terminal']
        elif fault == 'tail': del g['observation_intervals']
        elif fault == 'tail-truncated':
            mapping = g['observation_intervals']
            for key in list(mapping):
                data = mapping[key][()]; dtype = mapping[key].dtype
                del mapping[key]; mapping.create_dataset(key, data=data[:-1], dtype=dtype)
        elif fault == 'tail-kind': g['observation_intervals/end_kind'][-1] = 'periodic'
        elif fault in ('terminal-pixel', 'raw-pixel'):
            rgb = g['terminal/rgb'] if fault == 'terminal-pixel' else g['rgb']
            index = (0,0,0) if fault == 'terminal-pixel' else (0,0,0,0)
            rgb[index] = (int(rgb[index])+1)%256
        elif fault == 'raw-refs': del g['rgb_frame_refs']
        elif fault == 'raw-ref-tamper': g['rgb_frame_refs'][0] = g['rgb_frame_refs'].asstr()[1]
        elif fault in ('raw-source', 'raw-fidelity', 'view-kind', 'view-id', 'time-source', 'sync'):
            key = {'raw-source':'rgb_source', 'raw-fidelity':'rgb_fidelity', 'view-kind':'camera_kind',
                   'view-id':'view_id', 'time-source':'time_source', 'sync':'sync_group'}[fault]
            g.attrs[key] = 'corrupted'
        elif fault == 'sync-meta': h['meta'].attrs['camera_sync_groups'] = '{}'
        elif fault == 'rgb-meta': h['meta'].attrs['camera_rgb_sources'] = '{}'
        elif fault == 'downgrade':
            h['meta'].attrs['terminal_capture'] = ''
            h['meta'].attrs['image_completeness'] = 'unknown_legacy'
            for cid in h['frames']:
                for vid in h['frames'][cid]:
                    group = h['frames'][cid][vid]
                    del group['terminal']; del group['observation_intervals']
                    group.attrs['terminal_coverage'] = 'unknown_legacy'
        else: raise AssertionError(fault)
    with pytest.raises(ValueError): audit_source_images(*args)
    if fault in ('terminal', 'tail', 'tail-truncated', 'tail-kind', 'raw-refs',
                 'raw-source', 'raw-fidelity', 'sync', 'sync-meta', 'rgb-meta'):
        with pytest.raises(ValueError): audit_hdf5(case.episode, case.output, case.episode_ref)



def test_i04_mixed_raw_and_legacy_camera_audit(i04_raw_source):
    from datafarm.entry.reproduction import audit_source_images
    case = i04_raw_source(legacy_view='observer1')
    export_i04_case(case)
    rows = audit_source_images(case.store, case.episode, case.episode_ref, case.manifest_ref, case.output)
    assert [r['rgb_source'] for r in rows].count('legacy_decoded_mp4') == 1
    assert [r['rgb_source'] for r in rows].count('raw_png') == 2
    assert all(r['terminal_pixels_time_pose_and_action_tail'] == 'PASS' for r in rows)


@pytest.mark.parametrize('key', ['view_id', 'camera_kind', 'sync_group', 'time_source'])
def test_i04_raw_camera_provenance_must_not_disappear(i04_raw_source, key):
    import h5py
    from datafarm.entry.reproduction import audit_source_images
    case = i04_raw_source(count=1)
    export_i04_case(case)
    stream = case.manifest['streams'][0]
    with h5py.File(case.output, 'r+') as h:
        del h['frames'][stream['camera_id']][stream['variant_id']].attrs[key]
    with pytest.raises(ValueError, match='provenance missing'):
        audit_source_images(case.store, case.episode, case.episode_ref, case.manifest_ref, case.output)


def test_i04_raw_pixels_still_require_valid_video(i04_raw_source):
    import shutil
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.entry.reproduction import audit_source_images
    from datafarm.adapters.export.hdf5_frames import load_streams
    case = i04_raw_source(count=1)
    export_i04_case(case)
    reference = ArtifactRef.from_dict(case.manifest['streams'][0]['video'])
    # Confirm raw PNG/source IR checks succeed even with the video blob absent;
    # the later independent video check must still reject it (no fallback).
    blob = case.store._path(reference.sha256, reference.media_type)
    backup = blob.with_suffix('.backup')
    shutil.copyfile(blob, backup)
    try:
        blob.unlink()
        assert load_streams(case.store, case.episode, case.episode_ref, case.manifest_ref)
        from datafarm.kernel.store import ArtifactIntegrityError
        with pytest.raises((ValueError, FileNotFoundError, ArtifactIntegrityError)):
            audit_source_images(case.store, case.episode, case.episode_ref, case.manifest_ref, case.output)
    finally:
        shutil.copyfile(backup, blob)



def test_legacy_file_without_additive_i04_metadata_remains_readable(image_source, tmp_path):
    import h5py
    from datafarm.entry.reproduction import audit_source_images
    case = resized_image_source(image_source, tmp_path, 9, legacy=True)
    with h5py.File(case[-1], 'r+') as h:
        for key in ('terminal_capture', 'image_completeness', 'camera_sync_groups', 'camera_rgb_sources'):
            del h['meta'].attrs[key]
        for camera in h['frames']:
            for variant in h['frames'][camera]:
                group = h['frames'][camera][variant]
                for key in ('terminal_coverage', 'view_id', 'camera_kind', 'sync_group',
                            'time_source', 'rgb_source', 'rgb_fidelity'):
                    del group.attrs[key]
    rows = audit_source_images(*case)
    assert all(r['rgb_source'] == 'legacy_decoded_mp4' and
               r['terminal_pixels_time_pose_and_action_tail'] == 'UNKNOWN LEGACY' for r in rows)


@pytest.mark.parametrize('selectors', [{'camera_ids':'sensor.overhead'},
    {'camera_ids':['absent']}, {'camera_ids':['sensor.overhead','sensor.overhead']},
    {'variants':['absent']}, {'variants':['observer0.v0'], 'camera_ids':['view.observer1']}])
def test_i04_source_audit_invalid_explicit_selection_rejected(i04_raw_source, selectors):
    from datafarm.entry.reproduction import audit_source_images
    case = i04_raw_source()
    export_i04_case(case)
    with pytest.raises(ValueError):
        audit_source_images(case.store, case.episode, case.episode_ref,
                            case.manifest_ref, case.output, **selectors)


@pytest.fixture
def proot_selection(monkeypatch):
    """Explicit test double, not installed runtime or physics evidence."""
    from datafarm.adapters.sandbox import scene_proot
    config={'mode':'proot','acknowledge_weak_isolation':True,'executable':'/private/proot',
            'python':'/private/python','stdlib':'/private/stdlib','run_as':{'uid':65534,'gid':65534}}
    metadata={'mode':'proot','acknowledge_weak_isolation':True,'security_boundary':False,
              'readonly_enforced':False,'network_isolated':False,'pid_isolated':False,
              'configuration_sha256':'1'*64,'executable_sha256':'2'*64,'python_sha256':'3'*64}
    monkeypatch.setattr(scene_proot,'validate_runtime',lambda v: dict(v))
    monkeypatch.setattr(scene_proot,'runtime_record',lambda v: dict(metadata))
    from datafarm.entry import reproduction as r
    monkeypatch.setattr(r,'runtime_dependency_record',lambda v: {'schema':'datafarm.reproduction-runtime-dependencies/1','sha256':'6'*64,'stdlib_files':{},'libpython':{}})
    monkeypatch.setattr(r,'probe_proot_compat',lambda v: {'ptrace':'passed','rootfs':'dedicated-unbound-host-path-absent',
        'mapping':'rootfs-mapping-nonroot-ok','uid':65534,'gid':65534,'exit_code':7,
        'timed_out':True,'timeout_exit':-9,'security_boundary':False})
    return config, metadata


def test_native_cli_forwards_explicit_runtime(tmp_path,monkeypatch,proot_selection):
    import json
    from datafarm.entry import reproduction as r
    config,_=proot_selection; path=tmp_path/'runtime.json';path.write_text(json.dumps(config));calls=[]
    monkeypatch.setattr(r,'native',lambda *a,**kw: calls.append(kw) or {'status':'PASS'})
    assert r.main(['native','--restored',str(tmp_path/'restore'),'--output',str(tmp_path/'run'),
                   '--expert-runtime',str(path)])==0
    assert calls==[{'resume':False,'expert_runtime':path}]


def test_native_cli_missing_runtime_never_launches(tmp_path,monkeypatch):
    from datafarm.entry import reproduction as r
    monkeypatch.setattr(r,'native',lambda *a,**kw: pytest.fail('must not launch'))
    assert r.main(['native','--restored',str(tmp_path),'--output',str(tmp_path/'run'),
                   '--expert-runtime',str(tmp_path/'absent')])==2
    assert not (tmp_path/'run').exists()


@pytest.mark.parametrize('selected',[False,True])
@pytest.mark.parametrize('worker_fails',[False,True])
def test_preflight_selects_one_runtime_without_fallback(tmp_path,monkeypatch,proot_selection,selected,worker_fails):
    from datafarm.entry import reproduction as r
    from datafarm.adapters.agent_harness import scene_execution
    config,metadata=proot_selection;calls=[]
    monkeypatch.setattr(r,'probe_environment',lambda *a,**kw: calls.append(('environment',kw)) or {'checks':[]})
    monkeypatch.setattr(r,'inventory',lambda: {})
    def worker(*a,**kw):
        calls.append(('worker',kw))
        if worker_fails: raise RuntimeError('selected runtime unavailable')
        a[1].observe()
        if 'while True' in a[0].read_text(): raise TimeoutError('bounded worker')
    monkeypatch.setattr(scene_execution,'run_expert',worker)
    report=r.preflight(r.ROOT,'native-mujoco',3,expert_runtime=config if selected else None)
    assert calls[0][1]==({'expert_runtime':config} if selected else {})
    assert len([c for c in calls if c[0]=='worker'])==(2 if selected else 1)
    options=calls[1][1]
    assert options.get('runtime')==(config if selected else None)
    check=next(c for c in report['checks'] if c['check_id']=='worker.ipc')
    assert check['status']==('FAIL' if worker_fails else 'PASS')
    if selected and not worker_fails: assert check['actual']['runtime']==metadata and check['actual']['security_boundary'] is False


def test_preflight_rejects_proot_for_other_profiles(proot_selection):
    from datafarm.entry import reproduction as r
    with pytest.raises(ValueError,match='native-mujoco'):
        r.preflight(r.ROOT,'isaac-lab',0,expert_runtime=proot_selection[0])


def test_runtime_is_part_of_resume_identity(tmp_path,proot_selection):
    config,metadata=proot_selection
    inputs={'expert_runtime':config,'expert_runtime_record':metadata}
    Stages(tmp_path/'run',inputs)
    other={**inputs,'expert_runtime_record':{**metadata,'python_sha256':'4'*64}}
    with pytest.raises(ValueError,match='identity'):Stages(tmp_path/'run',other,True)
    with pytest.raises(ValueError,match='identity'):Stages(tmp_path/'run',{},True)


def prepare_proot_deployment(case,selection):
    import copy
    from datafarm.entry import reproduction as r
    from datafarm.kernel.io import sha256_file
    run,store,setup,roots,inputs,bundle,anchor,graph,runtime,write=case
    config,metadata=selection;inputs.update(expert_runtime=copy.deepcopy(config),expert_runtime_record=copy.deepcopy(metadata),
        expert_runtime_dependencies=r.runtime_dependency_record(config),root=str(r.ROOT),python=sys.executable)
    from datafarm.adapters.sandbox.scene_proot import dependency_identity
    setup['execution_runtime']={**copy.deepcopy(metadata),'dependencies':dependency_identity(r.runtime_dependency_record(config))}
    write(run/'deployment-config.json',r.native_deployment_config(run/'scene',setup['task_ref'],setup['task_contract_ref'],bundle,anchor,expert_runtime=config,runtime_dependencies=r.runtime_dependency_record(config)))
    digest=sha256_file(run/'deployment-config.json')
    trusted={'entry':'datafarm.entry.scene_job','configuration_sha256':digest,'factory_sha256':inputs['factory_sha256']}
    argv=[sys.executable,'-m','datafarm.entry.scene_job','--factory',str(r.ROOT/'src/datafarm/entry/native_scene_rollout.py'),'--factory-sha256',inputs['factory_sha256'],
          '--config',str(run/'deployment-config.json'),'--expert','{run_dir}/expert_snapshot.py:{expert_class}',
          '--seed','{seed}','--attempt-id','{attempt_id}','--output','{run_dir}/native-parent/native','--config-sha256',digest]
    write(run/'adapter.json',{'rollout':{'trusted_scene':trusted,'sim':{'argv':argv},'verdict':{'schema':'judge-result/1'}},
                             'verifier':{'judge_bundle':{}},'isolation':{'rollout':{'mode':'proot','acknowledge_weak_isolation':True}}})
    write(run/'broker/harness-job.json',{'seed':101,'purpose':'dev','attempt_id':setup['attempt_id'],
                                        'isolation_backend':'proot','isolation':'weak','security_boundary':False})
    return case


def test_complete_proot_deployment_binding(deployment_source,proot_selection):
    from datafarm.entry import reproduction as r
    case=prepare_proot_deployment(deployment_source,proot_selection)
    assert r.audit_deployment_inputs(*case[:7])['runtime_binding']=='PASS'


@pytest.mark.parametrize('change',['runtime','runtime-hash','dependencies','episode','backend','security','isolation','fallback','argv','judge','interpreter','factory','seed','attempt','output'])
def test_proot_deployment_single_variable_tamper_rejected(deployment_source,proot_selection,change):
    import json
    from datafarm.entry import reproduction as r
    case=prepare_proot_deployment(deployment_source,proot_selection)
    run,_,setup,_,inputs,_,_,_,_,write=case
    r.audit_deployment_inputs(*case[:7])
    if change=='runtime': inputs['expert_runtime']['python']='/different'
    elif change=='runtime-hash': inputs['expert_runtime_record']['python_sha256']='4'*64
    elif change=='dependencies': inputs['expert_runtime_dependencies']['sha256']='7'*64
    elif change=='episode': setup['execution_runtime']['security_boundary']=True
    else:
        path=run/('broker/harness-job.json' if change in ('backend','security','isolation') else 'adapter.json')
        value=json.loads(path.read_text())
        if change=='backend': value['isolation_backend']='bwrap'
        elif change=='security': value['security_boundary']=True
        elif change=='isolation': value['isolation']='ok'
        elif change=='fallback': value['isolation']['rollout']['fallback']=['bwrap']
        elif change=='argv': value['rollout']['sim']['argv']+=['--expert-isolation','bwrap']
        elif change=='judge': value['verifier']={}
        elif change=='interpreter': value['rollout']['sim']['argv'][0]='/different/python'
        elif change in ('factory','seed','attempt','output'):
            flag={'factory':'--factory','seed':'--seed','attempt':'--attempt-id','output':'--output'}[change]
            argv=value['rollout']['sim']['argv'];argv[argv.index(flag)+1]='different'
        write(path,value)
    with pytest.raises((ValueError,RuntimeError)):r.audit_deployment_inputs(*case[:7])


@pytest.mark.parametrize('value',['null','[]','"proot"'])
def test_native_cli_nonobject_runtime_never_defaults_to_bwrap(tmp_path,monkeypatch,value):
    from datafarm.entry import reproduction as r
    path=tmp_path/'runtime.json';path.write_text(value)
    monkeypatch.setattr(r,'native',lambda *a,**kw: pytest.fail('must not fallback'))
    assert r.main(['native','--restored',str(tmp_path),'--output',str(tmp_path/'run'),
                   '--expert-runtime',str(path)])==2
    assert not (tmp_path/'run').exists()


def test_preflight_cli_forwards_runtime(tmp_path,monkeypatch,proot_selection):
    import json
    from datafarm.entry import reproduction as r
    path=tmp_path/'runtime.json';path.write_text(json.dumps(proot_selection[0]));calls=[]
    monkeypatch.setattr(r,'preflight',lambda *a,**kw: calls.append(kw) or {'status':'PASS'})
    assert r.main(['preflight','--profile','native-mujoco','--level','3','--expert-runtime',str(path),
                   '--output',str(tmp_path/'preflight.json')])==0
    assert calls[0]['expert_runtime']==path


def test_preflight_runtime_drift_not_accepted(tmp_path,monkeypatch,proot_selection):
    from datafarm.entry import reproduction as r
    from datafarm.adapters.sandbox import scene_proot
    from datafarm.adapters.agent_harness import scene_execution
    config,metadata=proot_selection
    monkeypatch.setattr(r,'probe_environment',lambda *a,**kw: {'checks':[]})
    monkeypatch.setattr(r,'inventory',lambda: {})
    def worker(*a,**kw):
        monkeypatch.setattr(scene_proot,'runtime_record',lambda v: {**metadata,'python_sha256':'5'*64})
    monkeypatch.setattr(scene_execution,'run_expert',worker)
    report=r.preflight(r.ROOT,'native-mujoco',3,expert_runtime=config)
    row=next(c for c in report['checks'] if c['check_id']=='worker.ipc')
    assert row['status']=='FAIL' and 'changed' in row['actual']


@pytest.mark.parametrize('selection',['bwrap','other-proot','other-resource'])
def test_l4_rejects_mismatched_proof(tmp_path,monkeypatch,proot_selection,selection):
    import json
    from datafarm.entry import reproduction as r
    from datafarm.adapters.agent_harness import scene_execution
    config,metadata=proot_selection
    monkeypatch.setattr(r,'probe_environment',lambda *a,**kw:{'checks':[]})
    monkeypatch.setattr(r,'inventory',lambda:{})
    monkeypatch.setattr(r,'restored_roots',lambda p:({'manifest_sha256':'a'*64},{}))
    monkeypatch.setattr(r,'verify_manifest',lambda *a:{'status':'PASS','files':0,'total_bytes':0})
    monkeypatch.setattr(scene_execution,'run_expert',lambda *a,**kw:None)
    monkeypatch.setattr(r,'verify_native',lambda p:{'status':'PASS'})
    inputs={'expert_runtime':config,'expert_runtime_record':metadata,'expert_runtime_dependencies':{'schema':'datafarm.reproduction-runtime-dependencies/1','sha256':'6'*64,'stdlib_files':{},'libpython':{}},'resource_manifest':'a'*64}
    if selection=='bwrap':inputs={}
    elif selection=='other-proot':inputs['expert_runtime']={**config,'python':'other'}
    else:inputs['resource_manifest']='b'*64
    proof=tmp_path/'proof';proof.mkdir();(proof/'run.json').write_text(json.dumps({'inputs':inputs}))
    report=r.preflight(r.ROOT,'native-mujoco',4,expert_runtime=config,restored=tmp_path/'restored',run_proof=proof)
    assert report['status']=='FAIL'
    assert next(c for c in report['checks'] if c['check_id']=='production.selection')['status']=='FAIL'


def test_rejected_resume_does_not_execute_preflight(tmp_path,monkeypatch,proot_selection):
    from datafarm.entry import reproduction as r
    config,_=proot_selection;out=tmp_path/'run';Stages(out,{'different':'identity'})
    monkeypatch.setattr(r,'restored_roots',lambda p:({'manifest_sha256':'a'*64},{'run':tmp_path/'assets'}))
    monkeypatch.setattr(r,'verify_manifest',lambda *a:{'status':'PASS'})
    monkeypatch.setattr(r,'inventory',lambda:{'packages':{}})
    monkeypatch.setattr(r.subprocess,'check_output',lambda *a,**kw:'a'*40)
    monkeypatch.setattr(r,'preflight',lambda *a,**kw:pytest.fail('must reject before execution'))
    with pytest.raises(ValueError,match='identity'):r.native(tmp_path/'restore',out,resume=True,expert_runtime=config)


def test_dependency_manifest_detects_stdlib_and_libpython_drift(tmp_path,monkeypatch):
    from datafarm.entry import reproduction as r
    from datafarm.adapters.sandbox import scene_proot
    root=tmp_path/'python';stdlib=root/'lib/python3.12';stdlib.mkdir(parents=True);(root/'bin').mkdir()
    module=stdlib/'module.py';module.write_text('original');library=root/'lib/libpython3.12.so';library.write_bytes(b'original')
    value={'stdlib':str(stdlib),'python':str(root/'bin/python')}
    monkeypatch.setattr(scene_proot,'validate_runtime',lambda v:v)
    before=r.runtime_dependency_record(value)
    module.write_text('different');after=r.runtime_dependency_record(value);assert before!=after
    library.write_bytes(b'different');assert after!=r.runtime_dependency_record(value)


@pytest.mark.parametrize('kind',['directory-link','fifo','alias','cache'])
def test_runtime_manifest_edge_cases(tmp_path,monkeypatch,kind):
    import os
    from datafarm.adapters.sandbox import scene_proot
    root=tmp_path/'runtime';stdlib=root/'lib/python3.12';stdlib.mkdir(parents=True);(root/'bin').mkdir()
    monkeypatch.setattr(scene_proot,'validate_runtime',lambda v:v)
    config={'stdlib':str(stdlib),'python':str(root/'bin/python')}
    if kind=='directory-link':
        target=tmp_path/'extensions';target.mkdir();
        try:(stdlib/'lib-dynload').symlink_to(target,target_is_directory=True)
        except OSError:pytest.skip('host disallows symlinks; POSIX regression covers')
        with pytest.raises(ValueError,match='directory symlinks'):scene_proot.runtime_dependencies(config)
    elif kind=='fifo':
        if not hasattr(os,'mkfifo'):pytest.skip('POSIX FIFO test')
        os.mkfifo(root/'lib/libpython-test.so')
        with pytest.raises(ValueError,match='regular file'):scene_proot.runtime_dependencies(config)
    elif kind=='alias':
        a=root/'lib/libpython-a.so';b=root/'lib/libpython-b.so';a.write_bytes(b'a');b.write_bytes(b'b')
        link=root/'lib/libpython.so'
        try:link.symlink_to(a)
        except OSError:pytest.skip('host disallows symlinks; POSIX regression covers')
        before=scene_proot.runtime_dependencies(config)
        link.unlink();link.symlink_to(b);assert before!=scene_proot.runtime_dependencies(config)
    else:
        (stdlib/'sample.py').write_text('pass');before=scene_proot.runtime_dependencies(config)
        cache=stdlib/'__pycache__';cache.mkdir();(cache/'sample.cpython-312.pyc').write_bytes(b'cache')
        after=scene_proot.runtime_dependencies(config);assert after!=before
        (cache/'sourceless.cpython-312.pyc').write_bytes(b'code');assert scene_proot.runtime_dependencies(config)!=after


def test_preflight_dependency_drift_rejected(monkeypatch,proot_selection):
    from datafarm.entry import reproduction as r
    from datafarm.adapters.agent_harness import scene_execution
    monkeypatch.setattr(r,'probe_environment',lambda *a,**kw:{'checks':[]})
    monkeypatch.setattr(r,'inventory',lambda:{})
    def worker(*a,**kw):monkeypatch.setattr(r,'runtime_dependency_record',lambda v:{'sha256':'7'*64})
    monkeypatch.setattr(scene_execution,'run_expert',worker)
    report=r.preflight(r.ROOT,'native-mujoco',3,expert_runtime=proot_selection[0])
    assert next(c for c in report['checks'] if c['check_id']=='worker.ipc')['status']=='FAIL'


@pytest.mark.parametrize('metadata',[['scene_proot.py'],{'scene_proot.py':[]},None])
def test_malformed_proot_source_metadata_rejected(tmp_path,monkeypatch,metadata):
    import json
    from datafarm.entry import reproduction as r
    from datafarm.kernel.io import sha256_json
    run=tmp_path/'run';run.mkdir()
    inputs={'backend':'mujoco_native','source_sha':'a'*40,'runner_sha256':'b'*64,'factory_sha256':'c'*64,
            'expert_runtime':{'mode':'proot'},'expert_runtime_record':{'launcher_source_sha256':metadata}}
    names={'scene-plan','scene-check','judge-evaluate','render-spec','state-playback','hdf5-export'}
    output=run/'output';output.write_bytes(b'output')
    from datafarm.kernel.io import sha256_file
    stage={'status':'PASS','returncode':0,'outputs':{str(output):sha256_file(output)}}
    (run/'run.json').write_text(json.dumps({'inputs':inputs,'input_sha256':sha256_json(inputs),
        'status':'awaiting_independent_verify','stages':{name:stage for name in names}}))
    with pytest.raises(ValueError,match='source pin missing'):
        r.audit_run_integrity(run,None,{'setup':{'source_sha256':{}}},{})


@pytest.mark.parametrize('drift',['none','before','during'])
def test_scene_job_dependency_boundary(tmp_path,monkeypatch,proot_selection,drift):
    from types import SimpleNamespace
    from datafarm.entry import scene_job
    from datafarm.adapters.sandbox import scene_proot
    config,metadata=proot_selection;expected={'schema':'datafarm.reproduction-runtime-dependencies/1','sha256':'6'*64,'stdlib_files':{},'libpython':{}};current=dict(expected)
    monkeypatch.setattr(scene_proot,'runtime_dependencies',lambda v:dict(current))
    monkeypatch.setattr('datafarm.judge.contract_binding.verify_contract',lambda *a,**kw:None)
    expert=tmp_path/'expert.py';expert.write_bytes(b'def run(actions): pass')
    def factory(config,seed):
        if drift=='before':current['sha256']='7'*64
        return {'store':SimpleNamespace(load_bytes=lambda ref:expert.read_bytes()),'expert_ref':{'kind':'expert','sha256':'a'*64,'media_type':'text/x-python'},
                'task_ref':{},'scene_ref':{},'task_contract_ref':{},'expert_budget':{'timeout_s':1,'max_calls':1}}
    calls=[]
    def recorder(**kw):
        from datafarm.adapters.sandbox.scene_proot import dependency_identity
        calls.append(kw);assert kw['execution_runtime']=={**metadata,'dependencies':dependency_identity(expected)}
        if drift=='during':current['sha256']='8'*64
        return {'episode_ref':{'sha256':'9'*64}}
    monkeypatch.setattr(scene_job,'record_scene_episode',recorder)
    cfg={'family':'family.a','expert_runtime':config,'expert_runtime_dependencies':expected,
         'judge_freeze':{'directory':'/trusted/freeze','sha256':'f'*64}}
    output=tmp_path/'out'
    if drift=='none':
        scene_job.execute_job(cfg,factory,expert,1,'attempt.a',output);assert output.exists()
    else:
        with pytest.raises(ValueError,match='dependency manifest changed'):
            scene_job.execute_job(cfg,factory,expert,1,'attempt.a',output)
        assert not output.exists()
        assert len(calls)==(1 if drift=='during' else 0)



def test_divergent_executable_bytecode_changes_runtime_identity(tmp_path,monkeypatch):
    import importlib.util, marshal, struct, subprocess
    from datafarm.adapters.sandbox import scene_proot
    stdlib=tmp_path/'stdlib';stdlib.mkdir();module=stdlib/'sample.py';module.write_text('VALUE=1\n')
    config={'stdlib':str(stdlib),'python':str(tmp_path/'bin/python')}
    monkeypatch.setattr(scene_proot,'validate_runtime',lambda v:v)
    before=scene_proot.runtime_dependencies(config)
    cache=Path(importlib.util.cache_from_source(str(module)));cache.parent.mkdir()
    stamp=int(module.stat().st_mtime);size=module.stat().st_size
    cache.write_bytes(importlib.util.MAGIC_NUMBER+struct.pack('<III',0,stamp,size)+marshal.dumps(compile('VALUE=999\n',str(module),'exec')))
    after=scene_proot.runtime_dependencies(config);assert after!=before
    result=subprocess.check_output([sys.executable,'-I','-S','-B','-c',
        'import sys;sys.path.insert(0,sys.argv[1]);import sample;print(sample.VALUE)',str(stdlib)],text=True)
    assert result.strip()=='999'  # why executable caches must be included, not ignored



def test_dependency_episode_identity_is_portable(tmp_path):
    from datafarm.adapters.sandbox.scene_proot import dependency_identity
    from datafarm.kernel.schema import canonical_json_bytes
    manifest={'schema':'datafarm.reproduction-runtime-dependencies/1','sha256':'a'*64,
              'stdlib_files':{'module.py':{'resolved_target':str(tmp_path/'module.py')}},
              'libpython':{'/private/libpython.so':{'resolved_target':'/private/target.so'}}}
    value=dependency_identity(manifest)
    canonical_json_bytes({'setup':{'execution_runtime':{'dependencies':value}}})
    assert value['stdlib_file_count']==1 and value['library_count']==1
    assert '/private' not in str(value)
