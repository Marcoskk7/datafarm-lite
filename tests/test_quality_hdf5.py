"""Actual HDF5 readback with synthetic Q fixtures; not Isaac GPU qualification."""
from copy import deepcopy
import json

import h5py
import numpy as np
import pytest

from datafarm.adapters.export.quality_hdf5 import write_training_sample
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import sha256_json
from test_observation_quality import fixture
from datafarm.task.observation_quality import evaluate_observation_quality


def sources(tmp_path, *, revise_spec=None, **kwargs):
    store, old_ref, spec, capture = fixture(tmp_path, **kwargs)
    document = store.document(ArtifactRef.from_dict(old_ref))
    payload = deepcopy(document.payload)
    payload['replay'] = {'state_playback': 'unverified', 'action_replay': 'unverified'}
    payload['termination']['reason_code'] = 'SYNTHETIC_TEST_FAILED_TERMINAL'
    from dataclasses import replace
    er = store.put_document(replace(document, payload=payload)).to_dict()
    capture['episode_ref'] = er
    for camera in capture['cameras']:
        camera['terminal_frame']['episode_ref'] = er
        for f in camera['frames'] + [camera['terminal_frame']]:
            if 'segmentation' in f:
                mapping = store.load(ArtifactRef.from_dict(f['segmentation']['mapping_ref']))
                mapping['episode_ref'] = er
                f['segmentation']['mapping_ref'] = store.put_json('capture.mapping', mapping).to_dict()
    if revise_spec is not None:
        revise_spec(spec)
    sr = store.put_json('task-quality-spec', spec).to_dict()
    cr = store.put_json('observation-capture', capture).to_dict()
    receipt = evaluate_observation_quality(store, er, sr, cr)
    rr = store.put_json('observation-quality-receipt', receipt).to_dict()
    return store, er, rr, receipt


def test_full_sample_raw_pixels_source_alignment(tmp_path):
    store, er, rr, _ = sources(tmp_path)
    output = tmp_path / 'sample.h5'
    result = write_training_sample(store, er, rr, output)
    assert result['camera_ids'] == ['camera.0']
    with h5py.File(output, 'r') as h:
        assert h['state/control_step'][:].tolist() == [0, 1, 2, 3, 4]
        assert h['action/interval_steps'][:].tolist() == [[0, 1], [1, 2], [2, 3], [3, 4]]
        assert h['frames/camera.0/raw/rgb'].shape == (5, 4, 4, 3)
        np.testing.assert_array_equal(h['frames/camera.0/raw/rgb'][0, 0, 0], [120, 60, 20])
        assert h['frames/camera.0/raw/control_step'][:].tolist() == [0, 1, 2, 3, 4]
        assert h['action/training_mask'][:].all()
        paths = []; h.visit(paths.append)
        assert not any('segmentation' in p for p in paths)
    with pytest.raises(FileExistsError):
        write_training_sample(store, er, rr, output)


def test_occluded_rgb_rejected_state_action_retained(tmp_path):
    store, er, rr, _ = sources(tmp_path, masks=[[False] * 5])
    with pytest.raises(ValueError, match='RGB not admitted'):
        write_training_sample(store, er, rr, tmp_path / 'reject.h5')
    assert not (tmp_path / 'reject.h5').exists()
    write_training_sample(store, er, rr, tmp_path / 'states.h5', modalities=('state_action',))
    with h5py.File(tmp_path / 'states.h5', 'r') as h:
        assert 'frames' not in h and h['action/interval_steps'].shape == (4, 2)


def test_only_passed_camera_exported(tmp_path):
    store, er, rr, _ = sources(tmp_path, cameras=2, masks=[[False] * 5, [True] * 5])
    result = write_training_sample(store, er, rr, tmp_path / 'valid.h5')
    assert result['camera_ids'] == ['camera.1']
    with pytest.raises(ValueError, match='camera not independently admitted'):
        write_training_sample(store, er, rr, tmp_path / 'invalid.h5', camera_ids=['camera.0'])


def test_partial_sample_keeps_source_indices_not_stitching(tmp_path):
    store, er, rr, receipt = sources(tmp_path, values=[0, .1, .2, .2, .2, .2, .3, .4])
    assert receipt['status'] == 'fail'
    with pytest.raises(ValueError, match='State-Action not admitted'):
        write_training_sample(store, er, rr, tmp_path / 'whole.h5')
    result = write_training_sample(store, er, rr, tmp_path / 'segment.h5', segment=(5, 7))
    assert result['source_action_interval'] == [5, 7]
    with h5py.File(tmp_path / 'segment.h5', 'r') as h:
        assert h['state/control_step'][:].tolist() == [5, 6, 7]
        assert h['action/interval_steps'][:].tolist() == [[5, 6], [6, 7]]
        assert h['frames/camera.0/raw/control_step'][:].tolist() == [5, 6, 7]
    with pytest.raises(ValueError, match='exactly match'):
        write_training_sample(store, er, rr, tmp_path / 'stitched.h5', segment=(1, 7))


def test_forged_rehashed_receipt_cannot_override_gate(tmp_path):
    store, er, rr, receipt = sources(tmp_path, masks=[[False] * 5])
    receipt['rgb_eligibility'] = {'status': 'pass', 'eligible': True, 'reason_codes': []}
    receipt.pop('receipt_sha256'); receipt['receipt_sha256'] = sha256_json(receipt)
    forged = store.put_json('observation-quality-receipt', receipt).to_dict()
    with pytest.raises(ValueError, match='re-evaluation mismatch'):
        write_training_sample(store, er, forged, tmp_path / 'forged.h5')
    assert not list(tmp_path.glob('*.h5'))


def test_complementary_views_are_jointly_admitted_not_individual_pass_required(tmp_path):
    store, er, rr, receipt = sources(tmp_path, cameras=2,
        masks=[[True, False, True, False, True], [False, True, False, True, False]])
    assert receipt['rgb_eligibility']['status'] == 'pass'
    assert all(c['status'] == 'fail' for c in receipt['per_camera_eligibility'])
    result = write_training_sample(store, er, rr, tmp_path / 'both.h5')
    assert set(result['camera_ids']) == {'camera.0', 'camera.1'}
    for camera in ('camera.0', 'camera.1'):
        with pytest.raises(ValueError, match='selected-set RGB'):
            write_training_sample(store, er, rr, tmp_path / (camera + '.h5'), camera_ids=[camera])


@pytest.mark.parametrize('segment', [None, (0, 4)])
def test_selection_cannot_omit_required_event_view(tmp_path, segment):
    def revise(spec):
        t = spec['visibility']['min_pixels']
        spec['event_windows'] = [{'id': 'grasp', 'event_kind': 'grasp', 'required': True,
            'before_steps': 1, 'after_steps': 1, 'roles': ['interaction'], 'views': ['view.0'],
            'min_visible_samples': {**t, 'value': 2}, 'allow_occlusion_steps': {**t, 'value': 1}}]
    store, er, rr, receipt = sources(tmp_path, cameras=2, events=[{'kind': 'grasp', 'control_step': 2}],
                                     revise_spec=revise)
    assert receipt['status'] == 'pass'
    with pytest.raises(ValueError, match='selected-set RGB'):
        write_training_sample(store, er, rr, tmp_path / 'omit.h5', camera_ids=['camera.1'], segment=segment)
    assert not (tmp_path / 'omit.h5').exists()
    write_training_sample(store, er, rr, tmp_path / 'both.h5', camera_ids=['camera.0', 'camera.1'], segment=segment)


def assert_raw_readback(store, path, episode_ref, receipt_ref, camera_ids, interval):
    from datafarm.adapters.export.hdf5_frames import decode_image
    receipt = store.load(ArtifactRef.from_dict(receipt_ref))
    capture = store.load(ArtifactRef.from_dict(receipt['capture_ref']))
    episode = store.document(ArtifactRef.from_dict(episode_ref)).payload
    start, end = interval
    count = 0
    with h5py.File(path, 'r') as h:
        assert h['state/control_step'][:].tolist() == list(range(start, end + 1))
        assert h['action/interval_steps'][:].tolist() == [[i, i + 1] for i in range(start, end)]
        assert json.loads(h['meta'].attrs['selected_camera_quality'])['rgb_eligibility']['status'] == 'pass'
        for camera in capture['cameras']:
            if camera['camera_id'] not in camera_ids:
                continue
            group = h[f"frames/{camera['camera_id']}/{camera['variant_id']}"]
            frames = [f for f in camera['frames'] if start <= f['control_step'] <= end]
            calibration = store.load(ArtifactRef.from_dict(camera['intrinsics_ref']))
            assert group['frame_index'][:].tolist() == [f['frame_index'] for f in frames]
            assert group['control_step'][:].tolist() == [f['control_step'] for f in frames]
            assert group['time_s'][:].tolist() == [f['time_s'] for f in frames]
            for i, frame in enumerate(frames):
                np.testing.assert_array_equal(group['rgb'][i], decode_image(store, frame['rgb_ref'], 'rgb', calibration))
                assert group['state_sha256'].asstr()[i] == sha256_json(episode['state_trace'][frame['control_step']])
                assert json.loads(group['rgb_frame_refs'].asstr()[i]) == frame['rgb_ref']
                count += 1
        paths = []; h.visit(paths.append)
        assert not any('segmentation' in p for p in paths)
    return count


@pytest.mark.parametrize('segment', [None, (0, 4)])
def test_complementary_event_views_export_preserves_every_source_pixel(tmp_path, segment):
    def revise(spec):
        t = spec['visibility']['min_pixels']
        spec['event_windows'] = [{'id': 'grasp', 'event_kind': 'grasp', 'required': True,
            'before_steps': 1, 'after_steps': 1, 'roles': ['interaction'], 'views': ['view.0', 'view.1'],
            'min_visible_samples': {**t, 'value': 2}, 'allow_occlusion_steps': {**t, 'value': 1}}]
    store, er, rr, receipt = sources(tmp_path, cameras=2,
        masks=[[True, False, True, False, True], [False, True, False, True, False]],
        events=[{'kind': 'grasp', 'control_step': 2}], revise_spec=revise)
    assert receipt['rgb_eligibility']['status'] == 'pass'
    output = tmp_path / 'complementary.h5'
    result = write_training_sample(store, er, rr, output, segment=segment)
    assert set(result['camera_ids']) == {'camera.0', 'camera.1'}
    assert assert_raw_readback(store, output, er, rr, result['camera_ids'], (0, 4)) == 10
    for camera in result['camera_ids']:
        rejected = tmp_path / (camera + '.h5')
        with pytest.raises(ValueError, match='selected-set RGB'):
            write_training_sample(store, er, rr, rejected, camera_ids=[camera], segment=segment)
        assert not rejected.exists()


@pytest.mark.parametrize('segment', [None, (0, 4)])
def test_exporter_partitioned_roles_requires_both_authorized_views(tmp_path, segment):
    store, er, spec, capture = fixture(tmp_path, cameras=2)
    spec['critical_roles'] = [
        {'role': 'interaction', 'entity_id': 'object.a', 'views': ['view.0']},
        {'role': 'hardware', 'entity_id': 'robot', 'views': ['view.1']}]
    for frame in capture['cameras'][1]['frames'] + [capture['cameras'][1]['terminal_frame']]:
        mapping = store.load(ArtifactRef.from_dict(frame['segmentation']['mapping_ref']))
        for label in mapping['labels']:
            if label['entity_id'] == 'object.a':
                label['entity_id'] = 'robot'
        frame['segmentation']['mapping_ref'] = store.put_json('capture.mapping', mapping).to_dict()
    document = store.document(ArtifactRef.from_dict(er))
    payload = deepcopy(document.payload)
    payload['replay'] = {'state_playback': 'unverified', 'action_replay': 'unverified'}
    payload['termination']['reason_code'] = 'SYNTHETIC_TEST_FAILED_TERMINAL'
    from dataclasses import replace
    er = store.put_document(replace(document, payload=payload)).to_dict()
    capture['episode_ref'] = er
    for camera in capture['cameras']:
        camera['terminal_frame']['episode_ref'] = er
        for frame in camera['frames'] + [camera['terminal_frame']]:
            mapping = store.load(ArtifactRef.from_dict(frame['segmentation']['mapping_ref']))
            mapping['episode_ref'] = er
            frame['segmentation']['mapping_ref'] = store.put_json('capture.mapping', mapping).to_dict()
    sr = store.put_json('task-quality-spec', spec).to_dict()
    cr = store.put_json('observation-capture', capture).to_dict()
    receipt = evaluate_observation_quality(store, er, sr, cr)
    rr = store.put_json('observation-quality-receipt', receipt).to_dict()
    assert receipt['status'] == 'pass'
    for camera in ['camera.0', 'camera.1']:
        path = tmp_path / (camera + '.h5')
        with pytest.raises(ValueError, match='selected-set RGB'):
            write_training_sample(store, er, rr, path, camera_ids=[camera], segment=segment)
        assert not path.exists()
    output = tmp_path / 'all-roles.h5'
    result = write_training_sample(store, er, rr, output, camera_ids=['camera.0', 'camera.1'], segment=segment)
    assert assert_raw_readback(store, output, er, rr, result['camera_ids'], (0, 4)) == 10


def test_nonzero_context_training_mask_and_raw_source_indices(tmp_path):
    def revise(spec):
        spec['segment_policy']['context_before_steps']['value'] = 1
    store, er, rr, _ = sources(tmp_path, values=[0, .1, .2, .2, .2, .2, .3, .4], revise_spec=revise)
    path = tmp_path / 'context.h5'
    result = write_training_sample(store, er, rr, path, segment=(5, 7))
    assert result['source_action_interval'] == [5, 7]
    assert result['source_context_interval'] == [4, 7]
    assert assert_raw_readback(store, path, er, rr, result['camera_ids'], (4, 7)) == 4
    with h5py.File(path, 'r') as h:
        assert h['action/training_mask'][:].tolist() == [False, True, True]


@pytest.mark.parametrize('segment', [None, (0, 4)])
def test_cli_rejects_omitting_required_camera_before_publication(tmp_path, segment):
    import os
    import subprocess
    import sys
    from pathlib import Path
    def revise(spec):
        t = spec['visibility']['min_pixels']
        spec['event_windows'] = [{'id': 'grasp', 'event_kind': 'grasp', 'required': True,
            'before_steps': 1, 'after_steps': 1, 'roles': ['interaction'], 'views': ['view.0'],
            'min_visible_samples': {**t, 'value': 2}, 'allow_occlusion_steps': {**t, 'value': 1}}]
    store, er, rr, _ = sources(tmp_path, cameras=2, events=[{'kind': 'grasp', 'control_step': 2}], revise_spec=revise)
    (tmp_path / 'episode.json').write_text(json.dumps({'episode_ref': er}))
    (tmp_path / 'quality.json').write_text(json.dumps({'quality_receipt_ref': rr}))
    root = Path(__file__).resolve().parents[1]
    output = tmp_path / 'cli.h5'
    command = [sys.executable, str(root / 'tools/export_quality_sample.py'), '--store', str(store.root),
        '--episode-ref', str(tmp_path / 'episode.json'), '--quality-receipt-ref', str(tmp_path / 'quality.json'),
        '--output', str(output), '--camera-id', 'camera.1']
    if segment is not None:
        command += ['--segment', *(str(i) for i in segment)]
    result = subprocess.run(command, capture_output=True, text=True, timeout=30,
                            env={**os.environ, 'PYTHONPATH': str(root / 'src')})
    assert result.returncode == 2 and 'EVENT_VIEW_MISSING' in result.stderr, result
    assert not output.exists()


def sync_sources(tmp_path, groups, *, strides=None, echo=True):
    from test_observation_quality import sync_case
    original = sources(tmp_path, cameras=len(groups))
    store, er, rr, receipt = original
    spec = store.load(ArtifactRef.from_dict(receipt["quality_spec_ref"]))
    capture = store.load(ArtifactRef.from_dict(receipt["capture_ref"]))
    sync_case((store, er, spec, capture), groups, strides=strides, echo=echo)
    sr = store.put_json("task-quality-spec", spec).to_dict()
    cr = store.put_json("observation-capture", capture).to_dict()
    receipt = evaluate_observation_quality(store, er, sr, cr)
    rr = store.put_json("observation-quality-receipt", receipt).to_dict()
    return store, er, rr, receipt


@pytest.mark.parametrize("groups,strides", [(["rig.main", "rig.main"], [2, 2]),
    (["rig.main", "rig.other"], [1, 2]), (["__absent__", "__absent__"], [1, 2])])
def test_sync_group_export_authoritative_metadata(tmp_path, groups, strides):
    store, er, rr, _ = sync_sources(tmp_path, groups, strides=strides, echo=False)
    path = tmp_path / "groups.h5"
    write_training_sample(store, er, rr, path, camera_ids=["camera.0", "camera.1"])
    expected = {f"camera.{i}": g if g != "__absent__" else "" for i, g in enumerate(groups)}
    with h5py.File(path, "r") as h:
        assert json.loads(h["meta"].attrs["camera_sync_groups"]) == expected
        for cid, group in expected.items():
            assert h[f"frames/{cid}/raw"].attrs["sync_group"] == group


@pytest.mark.parametrize("ids", [["camera.0"], ["camera.1"], ["camera.0", "camera.1"]])
def test_sync_group_export_cannot_bypass_bad_group_by_selection(tmp_path, ids):
    store, er, rr, _ = sync_sources(tmp_path, ["rig.main", "rig.main", "rig.other"], strides=[1, 2, 1])
    path = tmp_path / "rejected.h5"
    with pytest.raises(ValueError, match="not independently admitted"):
        write_training_sample(store, er, rr, path, camera_ids=ids)
    assert not path.exists()
    valid = tmp_path / "valid.h5"
    result = write_training_sample(store, er, rr, valid)
    assert result["camera_ids"] == ["camera.2"]
    with h5py.File(valid, "r") as h:
        assert json.loads(h["meta"].attrs["camera_sync_groups"]) == {"camera.2": "rig.other"}


@pytest.mark.parametrize("group", [None, ""])
def test_sync_group_invalid_spec_export_keeps_state_action(tmp_path, group):
    store, er, rr, receipt = sync_sources(tmp_path, [group])
    assert receipt["state_action_eligibility"]["status"] == "pass"
    rejected = tmp_path / "invalid-group.h5"
    with pytest.raises(ValueError, match="RGB not admitted"):
        write_training_sample(store, er, rr, rejected)
    assert not rejected.exists()
    path = tmp_path / "states-only.h5"
    write_training_sample(store, er, rr, path, modalities=("state_action",))
    with h5py.File(path, "r") as h:
        assert "frames" not in h
        assert json.loads(h["meta"].attrs["camera_sync_groups"]) == {}
