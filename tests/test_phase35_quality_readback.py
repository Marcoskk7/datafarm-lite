# New synthetic CPU controls only; independent process reads fresh HDF5.
from copy import deepcopy
import json
import os
import subprocess
import sys
from types import SimpleNamespace
import h5py
import numpy as np
import pytest
from datafarm.kernel.io import sha256_file
from datafarm.render import native_online_capture as capture
from test_hdf5_native_online import make_case, write, reseal_manifest
from test_observation_quality import fixture, evaluate

READBACK = r'''
import hashlib, json, os, pathlib, subprocess, sys
import datafarm.adapters.export.hdf5_native_online as export
import datafarm.render.native_online_capture as capture
import h5py, numpy as np
p, source = map(pathlib.Path, sys.argv[1:])
e = json.loads(source.read_text()); n = len(e['actions']); states = e['state_trace']
assert len(states) == n+1
with h5py.File(p, 'r') as h:
    assert h['state/control_step'][...].tolist() == list(range(n+1))
    np.testing.assert_array_equal(h['state/time_s'], [s['time_s'] for s in states])
    assert h['action/interval_steps'][...].tolist() == [[i, i+1] for i in range(n)]
    robot_id = h['meta'].attrs['robot_id']
    for key in ('q', 'dq'):
        np.testing.assert_array_equal(h[f'state/robots/{robot_id}/{key}'], [s['robot'][key] for s in states])
    for key, target in (('requested', 'requested_joint_targets'), ('applied', 'applied_joint_targets')):
        names = json.loads(h['meta'].attrs['control_names_'+key])
        assert h[f'action/robots/{robot_id}/{key}'][...].tolist() == [
            [a[target][name] for name in names] for a in e['actions']]
    assert [json.loads(v) for v in h['action/command'].asstr()[...]] == [a['command'] for a in e['actions']]
    m = json.loads(h['provenance/online_manifest_json'].asstr()[()])
    assert h['meta'].attrs['dataset_admission'] == 'unverified'
    assert h['meta'].attrs['calibration_pixel_verification'] == 'unverified'
    dt = h['meta'].attrs['control_dt_s']
    np.testing.assert_allclose(h['state/time_s'], np.arange(n+1)*dt, rtol=0, atol=1e-12)
    clocks = []
    for cam in m['render_request']['cameras']:
        cid = cam['camera_id']; g = h['frames'][cid]['online']
        rows = [r for r in m['frames'] if r['camera_id'] == cid]
        steps = [r['control_step'] for r in rows]
        assert g.attrs['clipping_evidence'] == 'recorded_not_pixel_verified'
        assert g['event_kind'].asstr()[-1] == 'terminal'
        assert steps[-1] == n and g['control_step'][-1] == n
        assert g['callback_id'].asstr()[-1] != g['callback_id'].asstr()[-2]
        assert g['current_state_index'][...].tolist() == steps
        assert g['action_index'][...].tolist() == [s-1 if s else -1 for s in steps]
        assert g['action_interval_steps'][...].tolist() == [[s-1,s] if s else [-1,-1] for s in steps]
        assert g['observation_interval_steps'][...].tolist() == [[a,b] for a,b in zip(steps[:-1], steps[1:])]
        assert g['rgb'].shape == (len(rows), cam['intrinsics']['height'], cam['intrinsics']['width'], 3)
        assert g['rgb'].dtype == np.uint8
        np.testing.assert_array_equal(g['near_clip_m'], [.08]*len(rows))
        np.testing.assert_array_equal(g['far_clip_m'], [20.]*len(rows))
        assert np.all(g['host_capture_end_monotonic_ns'][...] >= g['host_capture_start_monotonic_ns'][...])
        assert np.all(np.diff(g['host_capture_start_monotonic_ns'][...]) > 0)
        for i,r in enumerate(rows):
            from PIL import Image
            raw = pathlib.Path(r['image']['path'])
            assert hashlib.sha256(raw.read_bytes()).hexdigest() == r['image']['sha256']
            with Image.open(raw) as png:
                np.testing.assert_array_equal(g['rgb'][i], np.asarray(png))
            np.testing.assert_array_equal(g['T_world_camera_opencv'][i], r['T_world_camera_opencv'])
            assert g['state_sha256'].asstr()[i] == r['state_sha256']
            assert g['time_s'][i] == states[r['control_step']]['time_s']
            assert abs(g['model_time_s'][i] - m['model_time_offset_s'] - g['time_s'][i]) <= 1e-8
        clocks.append(g['time_s'][...].tolist())
    assert all(c == clocks[0] for c in clocks)
print(json.dumps({'status':'pass','kind':'CPU_SYNTHETIC_NOT_NEW_TASK_CAPTURE',
                  'actions':n,'states':len(states),'cameras':len(clocks),
                   'terminal_step':n,'visual_review':'unverified','reader_pid':os.getpid(),
                  'python':sys.executable,'worktree_sha':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),
                  'modules':{m.__name__:{'path':m.__file__, 'sha256':hashlib.sha256(pathlib.Path(m.__file__).read_bytes()).hexdigest()} for m in (export,capture)}}))
'''


def clipped_case(tmp_path, monkeypatch, last, termination):
    original = capture.NativeOnlineCapture
    def build(host, request, **kw):
        host.model = SimpleNamespace(vis=SimpleNamespace(map=SimpleNamespace(znear=.01, zfar=10.)),
                                     stat=SimpleNamespace(extent=2.))
        request = deepcopy(request)
        for cam in request['cameras']:
            cam['near_clip_m'] = .08
        return original(host, request, **kw)
    monkeypatch.setattr(capture, 'NativeOnlineCapture', build)
    return make_case(tmp_path, monkeypatch, last=last, termination=termination)


@pytest.mark.parametrize('last', [0, 1, 3, 4])
@pytest.mark.parametrize('termination', ['completed', 'failed'])
def test_fresh_hdf5_independent_process_full_tail(tmp_path, monkeypatch, last, termination):
    case = clipped_case(tmp_path, monkeypatch, last, termination)
    pins = {str(p): sha256_file(p) for p in case.path.parent.iterdir() if p.is_file()}
    write(case)
    source = tmp_path/'readback-source.json'; source.write_text(json.dumps(case.episode))
    proc = subprocess.run([sys.executable, '-c', READBACK, str(case.output), str(source)],
                          capture_output=True, text=True, timeout=30)
    (tmp_path/'independent-readback.json').write_text(json.dumps({
        'rc':proc.returncode, 'stdout':proc.stdout, 'stderr':proc.stderr, 'parent_pid':os.getpid(),
        'source_files_unchanged':all(sha256_file(p)==v for p,v in pins.items())}))
    assert proc.returncode == 0, proc.stdout+proc.stderr
    assert all(sha256_file(p)==v for p,v in pins.items())
    assert json.loads(proc.stdout)['states'] == last+1
    assert json.loads(proc.stdout)['reader_pid'] != os.getpid()


def test_missing_historical_clip_evidence_is_not_backfilled(tmp_path, monkeypatch):
    case = make_case(tmp_path, monkeypatch); before = case.path.read_bytes(); write(case)
    with h5py.File(case.output, 'r') as h:
        for cam in h['frames'].values():
            assert cam['online'].attrs['clipping_evidence'] == 'unverified'
            assert np.isnan(cam['online']['near_clip_m'][...]).all()
    assert case.path.read_bytes() == before


@pytest.mark.parametrize('field,value', [('near_clip_m', 0), ('far_clip_m', .01),
                                        ('near_clip_m', .09), ('near_origin', 'guessed')])
def test_clip_negative_control_refuses_publication(tmp_path, monkeypatch, field, value):
    case = clipped_case(tmp_path, monkeypatch, 4, 'completed')
    case.manifest['frames'][0]['clipping_planes'][field] = value
    reseal_manifest(case)  # only this newly-created fixture, never old source
    pins = {str(p): sha256_file(p) for p in case.path.parent.iterdir() if p.is_file()}
    with pytest.raises(ValueError, match='clip'):
        write(case)
    assert not case.output.exists() and all(sha256_file(p)==v for p,v in pins.items())


@pytest.mark.parametrize('control,expected', [('all_occluded','fail'), ('short_bracketed','pass'),
    ('unrecovered_edge','fail'), ('time_shift','fail'), ('state_shift','fail'),
    ('camera_swap','fail'), ('missing_terminal','fail'), ('missing_labels','abstain')])
def test_public_quality_controls_preserve_state_actions(tmp_path, control, expected):
    masks = [[False]*5] if control=='all_occluded' else (
        [[True, True, False, True, True]] if control=='short_bracketed' else (
        [[True, False, True, True, True]] if control=='unrecovered_edge' else None))
    case = fixture(tmp_path, masks=masks, events=[{'kind':'grasp','control_step':2}])
    if control in ('short_bracketed', 'unrecovered_edge'):
        t = case[2]['visibility']['min_pixels']
        case[2]['event_windows'] = [{'id':'grasp-context','event_kind':'grasp','required':True,
            'before_steps':1,'after_steps':1,'roles':['interaction'],'views':['view.0'],
            'min_visible_samples':{**t,'value':2},'allow_occlusion_steps':{**t,'value':1}}]
    cam = case[3]['cameras'][0]
    if control=='time_shift': cam['frames'][2]['time_s'] += .1
    if control=='state_shift': cam['frames'][2]['state_sha256'] = 'f'*64
    if control=='camera_swap': cam['camera_id'] = 'camera.wrong'
    if control=='missing_terminal': cam.pop('terminal_frame')
    if control=='missing_labels':
        for f in cam['frames'] + [cam['terminal_frame']]: f.pop('segmentation')
    from datafarm.kernel.artifacts import ArtifactRef
    original = case[0].load_bytes(ArtifactRef.from_dict(case[1]))
    result = evaluate(case)
    (tmp_path/'negative-control.json').write_text(json.dumps({
        'control':control,'kind':'CPU_SYNTHETIC_NOT_VISUAL_REVIEW','receipt':result}))
    assert result['state_action_eligibility']['status'] == 'pass', result
    assert result['rgb_eligibility']['status'] == expected, result
    assert case[0].load_bytes(ArtifactRef.from_dict(case[1])) == original


@pytest.mark.parametrize('control', ['extrinsic_shift', 'action_shift'])
def test_export_spatial_and_action_misalignment_negative(tmp_path, monkeypatch, control):
    case = make_case(tmp_path, monkeypatch)
    row = case.manifest['frames'][2]
    if control == 'extrinsic_shift':
        row['T_world_camera_opencv'][0][3] += .1
    else:
        row['action_index'] += 1
    reseal_manifest(case)
    pins = {str(p): sha256_file(p) for p in case.path.parent.iterdir() if p.is_file()}
    with pytest.raises(ValueError, match='extrinsics|mapping'):
        write(case)
    assert not case.output.exists() and all(sha256_file(p)==v for p,v in pins.items())
