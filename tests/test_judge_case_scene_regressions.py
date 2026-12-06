"""Generic case-scene and runtime trust-boundary regressions, no model calls."""
import json
from copy import deepcopy
from pathlib import Path
import pytest
from datafarm.judge import compiler as c
from datafarm.judge.protocol import strict_json_loads, file_sha, sha
from datafarm.judge.provider import response_schema

def test_duplicate_nested_and_nonfinite_json():
    for raw in ['{"x":{"a":1,"a":2}}', '{"x":NaN}']:
        with pytest.raises(ValueError):strict_json_loads(raw)

def test_explicit_scene_refs_and_summary(tmp_path):
    path=tmp_path/'scene.json';path.write_text('{"marker":7}')
    cases=[{'id':'a','episode':{'state_trace':[{}]},'expected_outcome':'error','violates':[],
        'scene_metadata_ref':{'path':path.name,'sha256':file_sha(path)}}]
    materialized,deps=c.resolve_case_scenes(cases,{},tmp_path)
    assert materialized[0]['scene_metadata']=={'marker':7}
    summary=c.model_inputs({'development_cases':cases})
    assert 'development_cases' not in summary and summary['development_case_summary'][0]['state_count']==1
    pins={k:file_sha(v) for k,v in deps.items()};snap=c.snapshot_dependencies(deps,pins)
    path.write_text('{"marker":8}')
    with pytest.raises(ValueError):c.snapshot_dependencies(deps,pins)
    assert list(snap.values())==[b'{"marker":7}']
    with pytest.raises(ValueError):c.resolve_case_scenes(cases,{},tmp_path)

def test_unsafe_scene_ref_and_ambiguous(tmp_path):
    base={'id':'a','episode':{},'expected_outcome':'error'}
    for row in [dict(base,scene_metadata={},scene_metadata_ref={'path':'x','sha256':'0'*64}),
                dict(base,scene_metadata_ref={'path':'../x','sha256':'0'*64})]:
        with pytest.raises(ValueError):c.resolve_case_scenes([row],{},tmp_path)

def test_selected_scene_for_both_runs(monkeypatch):
    calls=[]
    def run(source,episode,contract,scene):
        calls.append(scene);return {'outcome':'failure','predicate_results':{'p':False}}
    monkeypatch.setattr(c,'run_source',run)
    rows=c.test_cases('source',{}, {'marker':0},[{'id':'a','episode':{},'expected_outcome':'failure','violates':['p'],'scene_metadata':{'marker':1}}])
    assert rows[0]['passed'] and calls==[{'marker':1},{'marker':1}]

def test_freeze_copy_does_not_repin_changed_source(tmp_path):
    path=tmp_path/'dep';path.write_bytes(b'first');deps={'d':path};pins={'d':file_sha(path)};snaps=c.snapshot_dependencies(deps,pins);path.write_bytes(b'changed')
    with pytest.raises(ValueError):c.freeze(tmp_path,{}, {},{}, {},{},[],[],deps,dependency_pins=pins,dependency_snapshots=snaps)
    assert not (tmp_path/'frozen/freeze.json').exists()

def test_remote_nullable_scene_and_legacy_review():
    case=response_schema('judge_reviewer')['properties']['independent_cases']['items']
    assert 'scene_json' in case['required'] and case['properties']['scene_json']['type']==['string','null']
    candidate={'conditions':[{'id':'p'}]}
    review={'verdict':'revise','condition_checks':[{'condition_id':'p'}],'issues':[],
        'independent_cases':[{'id':'legacy','episode_json':'{}','expected_outcome':'error','violates':[]}]}
    assert 'scene_metadata' not in c.reviewed_cases(review,candidate,{})[0]
    review['independent_cases'][0]['scene_json']='{"a":1,"a":2}'
    with pytest.raises(ValueError):c.reviewed_cases(review,candidate,{})

def test_host_scene_constants_and_current_episode(tmp_path,monkeypatch):
    scene={'source_scene_graph_sha256':'a'*64,'mass':2,'geometry_trust':{'algorithm':'p','source_episode_sha256':None},'hard_attestation':{'policy':'x','source_episode_sha256':None,'hard_results':[],'executed_substep_count':0},'solved_samples':[]}
    (tmp_path/'scene.json').write_text(json.dumps(scene));(tmp_path/'judge.py').write_text('source')
    monkeypatch.setattr(c,'verify_bundle',lambda *a,**kw:{'source_binding':{'scene_ref':{'sha256':'a'*64}}})
    monkeypatch.setattr(c,'run_source',lambda source,episode,contract,scene:scene)
    episode={'scene_ref':{'sha256':'a'*64}};host=deepcopy(scene)
    for key in ['geometry_trust','hard_attestation']:host[key]['source_episode_sha256']=sha(episode)
    assert c.evaluate_bundle(tmp_path,episode,allow_fixture=True,host_scene=host)==host
    bad=deepcopy(host);bad['mass']=3
    with pytest.raises(ValueError):c.evaluate_bundle(tmp_path,episode,host_scene=bad)
    bad=deepcopy(host);bad['hard_attestation']['policy']='waived'
    with pytest.raises(ValueError):c.evaluate_bundle(tmp_path,episode,host_scene=bad)
    with pytest.raises(ValueError):c.evaluate_bundle(tmp_path,{'scene_ref':{'sha256':'b'*64}},host_scene=host)
