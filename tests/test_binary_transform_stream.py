"""Dynamic binary production API; CPU regression, not real Q6 certification."""
from copy import deepcopy
import json

import numpy as np
import pytest

from datafarm.kernel import measurement_geometry_codec as c
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.store import ArtifactStore, ArtifactIntegrityError


def fixture(tmp_path, steps=2, shapes=3):
    store = ArtifactStore(tmp_path / 'store')
    entries = {}
    for i in range(shapes):
        entry = c.publish_analytic_plane(store,
            geometry_source=sorted(c.BINARY_GEOMETRY_SOURCES)[i % 3],
            source_identity={'shape_index': i}, local_transform=np.eye(4))
        entries[entry['geometry_id']] = entry
    catalog = {'schema': c.BINARY_GEOMETRY_SCHEMA, 'entries': entries}
    rows = []
    for step in range(steps):
        for sub in range(4):
            shapes_row = []
            for i, entry in enumerate(entries.values()):
                body = np.eye(4); body[0, 3] = step + sub / 4; body[1, 2] = .13
                body[0, 0] = -2.; body[2, 3] = -0.
                shape = np.eye(4); shape[1, 3] = i / 10
                shapes_row.append({'geometry_id': entry['geometry_id'], 'body_pose': body.tolist(),
                    'shape_transform': shape.tolist(), 'source_mapping': dict(entry['source_identity'])})
            rows.append({'control_step': step, 'substep_index': sub,
                'time_s': (step + (sub + 1) / 4) / 120, 'shapes': shapes_row})
    return store, catalog, rows, dict(action_count=steps, substeps=4, control_dt_s=1/120)


def seal(stream):
    stream['stream_hash'] = c._binary_json_digest({k:v for k,v in stream.items() if k != 'stream_hash'})


def test_publish_validate_resolve_lossless_all_samples_and_sources(tmp_path):
    store, catalog, rows, clock = fixture(tmp_path)
    before = deepcopy((catalog, rows))
    stream = c.publish_binary_transform_stream(store, catalog, rows, **clock)
    receipt = c.validate_binary_transform_stream(store, catalog, stream, **clock)
    assert receipt['binary_verified'] is True
    assert receipt['transform_records'] == 24
    assert stream['matrices']['shape'] == [24, 2, 4, 4]
    assert stream['matrices']['nbytes'] == 24 * 256
    for row in rows:
        out = c.resolve_binary_transform_sample(store, catalog, stream,
            control_step=row['control_step'], substep_index=row['substep_index'], **clock)
        assert out == row
        for expected, actual in zip(row['shapes'], out['shapes']):
            for key in ('body_pose', 'shape_transform'):
                assert np.asarray(expected[key],dtype='<f8').tobytes() == np.asarray(actual[key],dtype='<f8').tobytes()
    assert (catalog, rows) == before
    assert len({e['geometry_source'] for e in catalog['entries'].values()}) == 3


def test_72_step_110_shape_capacity_default_limits(tmp_path):
    store, catalog, rows, clock = fixture(tmp_path, steps=72, shapes=110)
    with pytest.raises(c.BinaryGeometryError) as error:
        c.validate_binary_geometry_metadata(catalog, rows, **clock)
    assert error.value.diagnostics['observed_nodes'] == 1_000_001
    stream = c.publish_binary_transform_stream(store, catalog, rows, **clock)
    receipt = c.validate_binary_transform_stream(store, catalog, stream, **clock)
    assert receipt['dynamic_samples'] == 288
    assert receipt['transform_records'] == 31680
    assert stream['matrices']['nbytes'] == 8110080
    assert len(json.dumps(stream).encode()) < c.BINARY_GEOMETRY_LIMITS['max_wire_bytes']
    last = c.resolve_binary_transform_sample(store, catalog, stream, control_step=71, substep_index=3, **clock)
    assert last == rows[-1]


@pytest.mark.parametrize('mutation', ['hash','missing_tail','clock','duplicate','unknown_index','bool_index','dtype','nbytes','shape','mapping'])
def test_metadata_corruption_rejected(tmp_path, mutation):
    store, catalog, rows, clock = fixture(tmp_path)
    stream = c.publish_binary_transform_stream(store, catalog, rows, **clock)
    if mutation == 'hash': stream['stream_hash'] = 'f'*64
    elif mutation == 'missing_tail': stream['samples'].pop()
    elif mutation == 'clock': stream['samples'][-1]['time_s'] += .01
    elif mutation == 'duplicate': stream['samples'][0]['geometry_indices'][1] = stream['samples'][0]['geometry_indices'][0]
    elif mutation == 'unknown_index': stream['samples'][0]['geometry_indices'][0] = 999
    elif mutation == 'bool_index': stream['samples'][0]['geometry_indices'][0] = True
    elif mutation == 'dtype': stream['matrices']['dtype'] = '<f4'
    elif mutation == 'nbytes': stream['matrices']['nbytes'] += 8
    elif mutation == 'shape': stream['matrices']['shape'][0] += 1
    else: stream['geometry_ids'].reverse()
    if mutation != 'hash': seal(stream)
    with pytest.raises(ValueError): c.validate_binary_transform_metadata(catalog, stream, **clock)


def test_hash_bound_binary_tampering_rejected(tmp_path):
    store, catalog, rows, clock = fixture(tmp_path)
    stream = c.publish_binary_transform_stream(store, catalog, rows, **clock)
    ref = ArtifactRef.from_dict(stream['matrices']['ref'])
    with store._path(ref.sha256,ref.media_type).open('r+b') as f:
        f.seek(-1,2); f.write(b'x')
    with pytest.raises(ArtifactIntegrityError): c.validate_binary_transform_stream(store,catalog,stream,**clock)


@pytest.mark.parametrize('budget', ['max_nodes','max_wire_bytes','max_artifact_bytes','max_expanded_bytes'])
def test_preflight_rejects_before_publication(tmp_path, monkeypatch, budget):
    store, catalog, rows, clock = fixture(tmp_path)
    monkeypatch.setattr(store,'put_file',lambda *a,**k:pytest.fail('publication before budget'))
    with pytest.raises(c.BinaryGeometryError):
        c.publish_binary_transform_stream(store,catalog,rows,limits={budget:1},**clock)


def test_partial_stream_preserves_missing_clock_without_fabrication(tmp_path):
    store,catalog,rows,clock = fixture(tmp_path)
    rows.pop(2)
    kw = {**clock,'coverage':'partial','unavailable_reason':'BACKEND_READ_UNAVAILABLE'}
    stream = c.publish_binary_transform_stream(store,catalog,rows,**kw)
    assert c.validate_binary_transform_stream(store,catalog,stream,**kw)['coverage'] == 'partial'
    with pytest.raises(ValueError,match='unavailable'):
        c.resolve_binary_transform_sample(store,catalog,stream,control_step=0,substep_index=2,**kw)
    assert c.resolve_binary_transform_sample(store,catalog,stream,control_step=1,substep_index=3,**kw) == rows[-1]


@pytest.mark.parametrize('mutation',['mapping','nan','last_row','duplicate'])
def test_producer_bad_matrix_or_mapping_rejected(tmp_path,monkeypatch,mutation):
    store,catalog,rows,clock = fixture(tmp_path)
    shape=rows[0]['shapes'][0]
    if mutation=='mapping': shape['source_mapping']={'wrong':1}
    elif mutation=='nan': shape['body_pose'][0][0]=float('nan')
    elif mutation=='last_row': shape['body_pose'][3][0]=1
    else: rows[0]['shapes'][1]=deepcopy(shape)
    monkeypatch.setattr(store,'put_file',lambda *a,**k:pytest.fail('bad input published'))
    with pytest.raises(ValueError): c.publish_binary_transform_stream(store,catalog,rows,**clock)


def test_metadata_no_binary_reads_and_no_legacy_acceptance(tmp_path,monkeypatch):
    store,catalog,rows,clock=fixture(tmp_path)
    stream=c.publish_binary_transform_stream(store,catalog,rows,**clock)
    monkeypatch.setattr(c,'_read_binary_array',lambda *a,**k:pytest.fail('metadata read'))
    assert not c.validate_binary_transform_metadata(catalog,stream,**clock)['binary_verified']
    with pytest.raises(ValueError): c.validate_binary_transform_metadata(catalog,rows,**clock)


def test_combined_static_dynamic_readback_and_mesh_world(tmp_path):
    store,catalog,rows,clock=fixture(tmp_path,shapes=1)
    vertices=np.array([[1.,2.,3.],[-0.,4.,5.]],dtype='<f8')
    entry=c.publish_binary_geometry(store,geometry_source='source_geometry',
        source_identity={'shape_index':9},shape_type='mesh',local_transform=np.eye(4),vertices_local=vertices)
    catalog['entries'][entry['geometry_id']]=entry
    for row in rows:
        shape=deepcopy(row['shapes'][0]);shape['geometry_id']=entry['geometry_id'];shape['source_mapping']=entry['source_identity']
        row['shapes'].append(shape)
    stream=c.publish_binary_transform_stream(store,catalog,rows,**clock)
    assert c.validate_binary_geometry_stream(store,catalog,stream,**clock)['static_binary_verified']
    out=c.resolve_binary_geometry_stream_world(store,catalog,stream,entry['geometry_id'],control_step=1,substep_index=3,**clock)
    shape=rows[-1]['shapes'][-1]
    matrix=np.asarray(shape['body_pose'])@np.asarray(shape['shape_transform'])
    np.testing.assert_array_equal(out['vertices_world_m'],vertices@matrix[:3,:3].T+matrix[:3,3])
    plane_id=rows[-1]['shapes'][0]['geometry_id']
    out=c.resolve_binary_geometry_stream_world(store,catalog,stream,plane_id,control_step=1,substep_index=3,**clock)
    assert out['extent']=='unbounded'
    assert 'vertices_world_m' not in out
    ref=ArtifactRef.from_dict(entry['arrays']['vertices_local']['ref'])
    store._path(ref.sha256,ref.media_type).unlink()
    # Dynamic readback does not claim static file existence.
    assert c.validate_binary_transform_stream(store,catalog,stream,**clock)['binary_verified']
    with pytest.raises(ArtifactIntegrityError): c.validate_binary_geometry_stream(store,catalog,stream,**clock)


@pytest.mark.parametrize('mutation',['nan','last_row','header'])
def test_valid_file_hash_does_not_bypass_payload_validation(tmp_path,mutation):
    store,catalog,rows,clock=fixture(tmp_path)
    stream=c.publish_binary_transform_stream(store,catalog,rows,**clock)
    ref=ArtifactRef.from_dict(stream['matrices']['ref'])
    array=np.load(store._path(ref.sha256,ref.media_type),allow_pickle=False)
    if mutation=='nan': array[0,0,0,0]=np.nan
    elif mutation=='last_row': array[-1,1,3,0]=1
    else: array=array.astype('<f4')
    path=tmp_path/'bad.npy';np.save(path,array,allow_pickle=False)
    stream['matrices']['ref']=store.put_file('measurement.geometry-array',path,media_type=c.BINARY_GEOMETRY_MEDIA).to_dict()
    if mutation=='header':
        # Pad to the declared file length; hash is genuine but header is wrong.
        with path.open('ab') as f:f.write(b'\0'*(stream['matrices']['file_bytes']-path.stat().st_size))
        stream['matrices']['ref']=store.put_file('measurement.geometry-array',path,media_type=c.BINARY_GEOMETRY_MEDIA).to_dict()
    seal(stream)
    with pytest.raises(ValueError): c.validate_binary_transform_stream(store,catalog,stream,**clock)


def test_dynamic_validation_and_resolution_do_not_load_full_ndarray(tmp_path, monkeypatch):
    store,catalog,rows,clock=fixture(tmp_path)
    stream=c.publish_binary_transform_stream(store,catalog,rows,**clock)
    monkeypatch.setattr(c,'_read_binary_array',lambda *a,**k:pytest.fail('full dynamic array read'))
    monkeypatch.setattr(np,'load',lambda *a,**k:pytest.fail('full dynamic ndarray allocation'))
    assert c.validate_binary_transform_stream(store,catalog,stream,**clock)['binary_verified']
    assert c.resolve_binary_transform_sample(store,catalog,stream,control_step=1,substep_index=3,**clock)==rows[-1]


@pytest.mark.parametrize('steps', [0, 2])
def test_empty_catalog_partial_publishes_hash_bound_zero_payload(tmp_path, steps):
    store = ArtifactStore(tmp_path / 'store')
    catalog = {'schema': c.BINARY_GEOMETRY_SCHEMA, 'entries': {}}
    rows = [{'control_step': step, 'substep_index': sub,
             'time_s': (step + (sub + 1) / 4) / 120, 'shapes': []}
            for step in range(steps) for sub in range(4)]
    clock = dict(action_count=steps, substeps=4, control_dt_s=1/120,
                 coverage='partial', unavailable_reason='BACKEND_READ_UNAVAILABLE')
    stream = c.publish_binary_transform_stream(store, catalog, rows, **clock)
    assert stream['geometry_ids'] == []
    assert stream['matrices']['shape'] == [0, 2, 4, 4]
    assert stream['matrices']['nbytes'] == 0
    assert stream['matrices']['file_bytes'] > 0  # NPY header is charged, not omitted
    assert len(stream['samples']) == steps * 4
    receipt = c.validate_binary_geometry_stream(store, catalog, stream, **clock)
    assert receipt['coverage'] == 'partial'
    assert receipt['unavailable_reason'] == 'BACKEND_READ_UNAVAILABLE'
    assert receipt['transform_records'] == 0
    assert receipt['artifact_bytes'] == stream['matrices']['file_bytes']
    if steps:
        assert c.resolve_binary_transform_sample(store, catalog, stream,
            control_step=steps-1, substep_index=3, **clock) == rows[-1]
    else:
        with pytest.raises(ValueError, match='unavailable'):
            c.resolve_binary_transform_sample(store, catalog, stream,
                control_step=0, substep_index=0, **clock)
    ref = ArtifactRef.from_dict(stream['matrices']['ref'])
    with store.open_verified_file(ref) as handle:
        assert np.load(handle, allow_pickle=False).shape == (0, 2, 4, 4)
    with store._path(ref.sha256, ref.media_type).open('r+b') as handle:
        handle.seek(-1, 2); handle.write(b'x')
    with pytest.raises(ArtifactIntegrityError):
        c.validate_binary_transform_stream(store, catalog, stream, **clock)


@pytest.mark.parametrize('steps', [0, 1])
@pytest.mark.parametrize('coverage,reason', [('complete',None), ('partial',None), ('partial',''), ('partial',' ')])
def test_empty_catalog_cannot_claim_complete_or_missing_reason(tmp_path, monkeypatch, steps, coverage, reason):
    store = ArtifactStore(tmp_path / 'store')
    catalog = {'schema': c.BINARY_GEOMETRY_SCHEMA, 'entries': {}}
    monkeypatch.setattr(store, 'put_file', lambda *a,**k: pytest.fail('invalid empty capture published'))
    with pytest.raises(ValueError):
        c.publish_binary_transform_stream(store, catalog, [], action_count=steps,
            substeps=4, control_dt_s=1/120, coverage=coverage, unavailable_reason=reason)


def test_empty_catalog_partial_rejects_nonempty_shape_indices(tmp_path):
    store = ArtifactStore(tmp_path / 'store')
    catalog = {'schema': c.BINARY_GEOMETRY_SCHEMA, 'entries': {}}
    rows = [{'control_step':0,'substep_index':0,'time_s':1/480,'shapes':[]}]
    clock = dict(action_count=1,substeps=4,control_dt_s=1/120,
                 coverage='partial',unavailable_reason='NO_GEOMETRY')
    stream = c.publish_binary_transform_stream(store,catalog,rows,**clock)
    stream['samples'][0]['geometry_indices'] = [0]
    seal(stream)
    with pytest.raises(ValueError,match='shape mapping'):
        c.validate_binary_transform_metadata(catalog,stream,**clock)


@pytest.mark.parametrize('coverage,reason', [('complete',None), ('partial','NO_ACTION_EXECUTED')])
def test_zero_actions_nonempty_catalog_has_no_dynamic_samples(tmp_path, coverage, reason):
    store,catalog,_,clock = fixture(tmp_path,steps=0)
    clock.update(coverage=coverage,unavailable_reason=reason)
    stream = c.publish_binary_transform_stream(store,catalog,[],**clock)
    receipt = c.validate_binary_geometry_stream(store,catalog,stream,**clock)
    assert receipt['coverage'] == coverage
    assert receipt['dynamic_samples'] == receipt['transform_records'] == 0
    assert receipt['static_binary_verified'] is True
    stream['samples'] = [{'control_step':0,'substep_index':0,'time_s':1/480,'geometry_indices':[]}]
    seal(stream)
    with pytest.raises(ValueError,match='substep coverage'):
        c.validate_binary_transform_metadata(catalog,stream,**clock)


def test_empty_partial_still_charges_header_artifact_and_metadata(tmp_path, monkeypatch):
    store=ArtifactStore(tmp_path/'store')
    catalog={'schema':c.BINARY_GEOMETRY_SCHEMA,'entries':{}}
    monkeypatch.setattr(store,'put_file',lambda *a,**k:pytest.fail('budget bypass'))
    for limits in ({'max_artifact_bytes':1},{'max_nodes':1},{'max_wire_bytes':1}):
        with pytest.raises(c.BinaryGeometryError):
            c.publish_binary_transform_stream(store,catalog,[],action_count=0,substeps=4,
                control_dt_s=1/120,coverage='partial',unavailable_reason='NO_GEOMETRY',limits=limits)
