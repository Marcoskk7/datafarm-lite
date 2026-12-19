"""Source-only geometry: no model/physics/candidate/truth inputs or success logic."""
from copy import deepcopy
import json
import os
from pathlib import Path
import pytest
from b_contract_fixtures import planning_fixture
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.store import ArtifactStore, ArtifactIntegrityError
from datafarm.judge.input_assembly import source_geometry, verify_evidence_index
from datafarm.judge.protocol import sha

BOX='<mujoco><worldbody><body name="source_root"><geom type="box" size="0.02 0.03 0.04" pos="0 0 0.04"/></body></worldbody></mujoco>'


def fixture(tmp_path, xml=BOX, collision='primitive'):
    store,_,ref,_,_,_=planning_fixture(tmp_path)
    graph=store.load(ArtifactRef.from_dict(ref))
    node=next(n for n in graph['nodes'] if n['node_id']=='object.plate')
    entry=next(a for a in graph['assets'] if a['asset_id']==node['asset_id'])
    record=store.load(ArtifactRef.from_dict(entry['record']))
    mesh=store.put_bytes('asset.mjcf',xml.encode(),media_type='application/xml')
    record.update(collision={'kind':collision},files=[{'format':'mjcf','artifact':mesh.to_dict()}])
    entry['record']=store.put_json('ir.asset-record',record).to_dict()
    return store,graph,node,entry,mesh


@pytest.mark.parametrize('mode',['graph','reference','artifact_ref'])
def test_source_only_exact_local_geometry_identity_units_and_dependencies(tmp_path,mode):
    store,graph,node,entry,_=fixture(tmp_path)
    before=deepcopy(graph)
    arg=graph
    if mode!='graph':
        ref=store.put_json('ir.scene-graph',graph)
        arg=ref if mode=='artifact_ref' else ref.to_dict()
    out=source_geometry(store,arg)
    assert set(out)=={'geometry','dependencies','evidence_index'}
    assert set(out['geometry'])=={n['node_id'] for n in graph['nodes']}
    g=out['geometry'][node['node_id']]
    assert g['status']=='source_resolved' and g['units']=='m'
    assert g['node_id']==g['frame_id']==node['node_id'] and g['asset_id']==node['asset_id']
    assert g['source_root_frame_id']==node['asset_id']
    assert g['source_scene_graph_sha256']==sha(graph)
    assert g['source_asset_record']==entry['record'] and g['body_name']=='source_root'
    assert g['half_extents_m']==[.02,.03,.04]
    assert g['support_plane_local']=={'normal':[0,0,1],'offset_m':.08}
    assert len(g['vertices_local_m'])==8 and min(v[2] for v in g['vertices_local_m'])==0
    assert g['centre_of_mass_local_m'] is None and 'success' not in g
    assert out['geometry']['robot.arm']['status']=='unknown'
    assert verify_evidence_index(out['evidence_index'])
    assert 'public-'+entry['record']['sha256'] in out['dependencies']
    if mode!='graph':assert 'public-'+ref.sha256 in out['dependencies']
    assert graph==before
    moved=deepcopy(graph);moved['nodes'][0]['pose']['position_m']=[100,200,300]
    assert source_geometry(store,moved)['geometry'][node['node_id']]['vertices_local_m']==g['vertices_local_m']


@pytest.mark.parametrize('xml,collision',[
    (BOX,'mesh'),
    (BOX.replace('<worldbody>','<default/><worldbody>'),'primitive'),
    (BOX.replace('<worldbody>','<include file="not-read.xml"/><worldbody>'),'primitive'),
    (BOX.replace('name="source_root"','name="source_root" pos="1 0 0"'),'primitive'),
    (BOX.replace('type="box"','type="box" quat="1 0 0 0"'),'primitive'),
    (BOX.replace('<geom','<body name="nested"><geom').replace('/></body>','/></body></body>'),'primitive'),
    (BOX.replace('type="box"','type="ellipsoid"'),'primitive')])
def test_unsupported_source_stays_unknown_without_bbox_fallback(tmp_path,xml,collision):
    store,graph,node,_,_=fixture(tmp_path,xml,collision)
    g=source_geometry(store,graph)['geometry'][node['node_id']]
    assert g['status']=='unknown' and g['vertices_local_m'] is None
    assert g['centre_of_mass_local_m'] is None and g['support_plane_local'] is None
    assert g['units']=='m' and g['frame_id']==node['node_id']


@pytest.mark.parametrize('change',['scene_units','record_identity','missing_record','tampered_mjcf','bad_dimensions'])
def test_invalid_or_unsealed_source_rejected_not_relabelled_unknown(tmp_path,change):
    store,graph,node,entry,mesh=fixture(tmp_path)
    if change=='scene_units':graph['units']='mm'
    elif change=='record_identity':
        record=store.load(ArtifactRef.from_dict(entry['record']));record['asset_id']='different.asset'
        entry['record']=store.put_json('ir.asset-record',record).to_dict()
    elif change=='missing_record':store._path(entry['record']['sha256'],'application/json').unlink()
    elif change=='tampered_mjcf':store._path(mesh.sha256,mesh.media_type).write_bytes(b'<changed/>')
    else:
        record=store.load(ArtifactRef.from_dict(entry['record']))
        bad=store.put_bytes('asset.mjcf',BOX.replace('0.02 0.03 0.04','-0.02 0.03 0.04').encode(),media_type='application/xml')
        record['files'][0]['artifact']=bad.to_dict();entry['record']=store.put_json('ir.asset-record',record).to_dict()
    with pytest.raises((ValueError,ArtifactIntegrityError)):source_geometry(store,graph)


def test_public_dependency_mutation_invalidates_original_index(tmp_path):
    store,graph,_,_,mesh=fixture(tmp_path)
    index=source_geometry(store,graph)['evidence_index']
    store._path(mesh.sha256,mesh.media_type).write_bytes(b'<changed/>')
    with pytest.raises(ValueError,match='dependency changed'):verify_evidence_index(index)


def test_current_source_scene_only_and_assembly_share_exact_parser(monkeypatch):
    root=os.environ.get('PHASE35_V2_JUDGE_RUN')
    if root is None:pytest.skip('explicit current I0 public materials not supplied')
    from datafarm.judge import input_assembly as module
    source=Path(root)/'i0/source-scene'
    graph=json.loads((source/'scene-graph.json').read_text())
    out=source_geometry(ArtifactStore(source/'store'),graph)
    assert sha(graph)=='f500d5fab292d16aa189814d233939636291ca44336e7d858252ab8c445a3b13'
    assert {k:v['status'] for k,v in out['geometry'].items()}=={
        'robot.airbot':'unknown','object.table':'source_resolved','object.box':'source_resolved'}
    assert out['geometry']['object.box']['half_extents_m']==[.025,.025,.025]
    assert out['geometry']['object.table']['support_plane_local']['offset_m']==.72
    assert verify_evidence_index(out['evidence_index'])
    # Assembly regression supplies its own public task originals; geometry itself
    # takes only store+graph. Spy proves no second geometry implementation.
    from test_phase35_v2_judge_assembly import assemble
    calls=[]
    original=module.source_geometry
    def spy(store,scene):
        calls.append(sha(scene));return original(store,scene)
    monkeypatch.setattr(module,'source_geometry',spy)
    assembled,_=assemble()
    assert calls==[sha(graph)]
    assert assembled['runtime_scene']['host_numeric_policy']['public_input_mapping']['geometry']==out['geometry']
