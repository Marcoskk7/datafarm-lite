"""Public source materialization, independent from measured Robot channels."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import pytest
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.store import ArtifactStore
from datafarm.entry.task_plan import materialize_routed_plan
from datafarm.cap.public_task import validate_public_task
from test_phase35_v2_responsibility_materialize import data
from test_phase35_v2_actor_tools import task


def descriptor():
    return {'id':'state.entities.object.one.geometry','file_id':'scene-geometry',
        'source_ref':{'kind':'public-source-geometry','media_type':'application/json','sha256':'a'*64},
        'selector':['geometry','object.one'],'unit':'m','frame_id':'world','availability':'source_resolved'}


def test_static_geometry_not_runtime_observation():
    public=task(); public['public_sources']=[descriptor()]
    validated=validate_public_task(public)
    assert validated['public_sources']==[descriptor()]
    assert 'state.entities.object.one.geometry' not in [o['id'] for o in validated['observations']]


@pytest.mark.parametrize('field,value',[('unit','cm'),('frame_id','unknown'),('availability','available'),
    ('source_ref',{'kind':'judge','media_type':'application/json','sha256':'a'*64}),('selector',['private','object.one'])])
def test_invalid_source_descriptors_refused(field,value):
    public=task();d=descriptor();d[field]=value;public['public_sources']=[d]
    with pytest.raises(ValueError):validate_public_task(public)


def test_duplicate_static_source_refused():
    public=task();public['public_sources']=[descriptor(),descriptor()]
    with pytest.raises(ValueError):validate_public_task(public)


def inputs(tmp_path):
    result={'budgets':{'max_actions':10,'max_steps':100,'max_wall_s':5},'class_name':'Expert'}
    for key in ('work','layout','check','native_config'):
        p=tmp_path/key
        if key=='work':p.mkdir();(p/'prepared.json').write_text('{}')
        else:p.write_text('{}')
        result[key]=str(p)
    return result


def test_unknown_supplemental_scene_cannot_replace_old_task(tmp_path,monkeypatch):
    store,result,r,p=data(tmp_path)
    import datafarm.entry.phase35_grounding as entry
    monkeypatch.setattr(entry,'checked_factory',lambda *args:(None,{}, {'scene_graph':
        {'kind':'ir.scene-graph','media_type':'application/json','sha256':'f'*64}}))
    before=store.load(ArtifactRef.from_dict(result['table_ref']))
    with pytest.raises(ValueError,match='scene differs'):
        materialize_routed_plan(store,result,r,p,tmp_path/'native-out',native_inputs=inputs(tmp_path))
    assert store.load(ArtifactRef.from_dict(result['table_ref']))==before


def test_native_supplement_does_not_delete_outer_missing_or_old_table(tmp_path,monkeypatch):
    store,result,r,p=data(tmp_path)
    table=store.load(ArtifactRef.from_dict(result['table_ref']));scene=table['scene_refs'][0]
    cap=store.load(ArtifactRef.from_dict(table['capability_refs'][0]))
    host=SimpleNamespace(control_step=0,step_attempts=0,service=SimpleNamespace(calls=0))
    import datafarm.entry.phase35_grounding as entry
    import datafarm.entry.scene_rollout as rollout
    import datafarm.task.capabilities as caps
    import datafarm.judge.input_assembly as assembly
    monkeypatch.setattr(entry,'checked_factory',lambda *args:(lambda:host,{}, {'scene_graph':scene}))
    monkeypatch.setattr(rollout,'SceneActions',lambda *args:None)
    monkeypatch.setattr(caps,'native_from_host',lambda *args,**kw:cap)
    node=next(n for n in store.load(ArtifactRef.from_dict(scene))['nodes'] if n['semantic_tag']!='robot')
    monkeypatch.setattr(assembly,'source_geometry',lambda *args:{'geometry':{node['node_id']:
        {'status':'source_resolved','source_motion':'stationary','support_plane_local':{'normal':[0,0,1],'offset_m':0.1}}}})
    out=materialize_routed_plan(store,result,r,p,tmp_path/'native-out',native_inputs=inputs(tmp_path))
    row=out['tasks'][0]
    assert row['status']=='dev_inputs_ready' and len(row['outer_missing'])==1
    assert out['native_evidence'] and out['collection_authorized'] is False
    assert row['public_file_refs']['scene-geometry']['kind']=='public-source-geometry'
    assert 'root' not in row['public_file_refs']['scene-geometry']
    assert store.load(ArtifactRef.from_dict(result['table_ref']))==table
    assert all(v['reset_called'] is False for v in out['native_evidence'].values())


def test_unexpected_physics_step_refused(tmp_path,monkeypatch):
    store,result,r,p=data(tmp_path)
    table=store.load(ArtifactRef.from_dict(result['table_ref']));scene=table['scene_refs'][0]
    cap=store.load(ArtifactRef.from_dict(table['capability_refs'][0]))
    host=SimpleNamespace(control_step=1,step_attempts=1,service=SimpleNamespace(calls=0))
    import datafarm.entry.phase35_grounding as entry
    import datafarm.entry.scene_rollout as rollout
    import datafarm.task.capabilities as caps
    monkeypatch.setattr(entry,'checked_factory',lambda *args:(lambda:host,{}, {'scene_graph':scene}))
    monkeypatch.setattr(rollout,'SceneActions',lambda *args:None)
    monkeypatch.setattr(caps,'native_from_host',lambda *args,**kw:cap)
    with pytest.raises(ValueError,match='stepped physics'):
        materialize_routed_plan(store,result,r,p,tmp_path/'native-out',native_inputs=inputs(tmp_path))
