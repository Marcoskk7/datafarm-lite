"""Explicit public materials regression; original synthetic truth is never edited."""
import json
import os
from pathlib import Path
from copy import deepcopy
import pytest
from datafarm.judge.input_assembly import assemble_public_input, verify_evidence_index
from datafarm.judge.compiler import model_inputs, restore_layout, episode_layout
from datafarm.judge.protocol import sha
from datafarm.judge.public_facts import boundary_fact
from datafarm.kernel.store import ArtifactStore


def current():
    root=os.environ.get('PHASE35_V2_JUDGE_RUN')
    if root is None:pytest.skip('explicit current I0 public materials not supplied')
    root=Path(root);inputs=root/'i0/task-inputs-v2';scene=root/'i0/source-scene'
    paths={key:inputs/(name+'.json') for key,name in [('task','task'),('scene','scene'),('observations','observations'),('initial_state','initial-observe')]}
    paths['runtime_config']=scene/'run-config.json'
    old=root/'judge-output/single-arm-v2'
    paths.update(cases=old/'cases.json',truth=old/'truth.json',previous_receipt=old/'receipt.json')
    load=lambda p:json.loads(p.read_text())
    values={k:load(p) for k,p in paths.items()}
    parents=values['task']['payload']['predicates']
    rows=[dict(**p,owners=['environment','batch','host'] if p['id']=='variation.xy' else ['task'],status='unverified') for p in parents]
    return values,rows,ArtifactStore(scene/'store'),paths


def assemble():
    values,rows,store,paths=current()
    return assemble_public_input(values['task'],values['scene'],values['observations'],values['cases'],
        requirement_owners=rows,initial_state=values['initial_state'],store=store,
        runtime_config=values['runtime_config'],public_paths=paths), values


def test_actual_public_input_assembly_original_refs_clock_and_exact_geometry():
    out,values=assemble();inputs=out['inputs'];mapping=out['runtime_scene']['host_numeric_policy']['public_input_mapping']
    assert len(inputs['task']['requirements'])==4 and inputs['task']['original']==values['task']
    assert sha(inputs['task']['original'])=='6803934ef5ae1137534cf6bc5612f4a1697f5a2906f765f1f47c5c1aa231f11a'
    assert mapping['clocks']['status']=='configured'
    assert [mapping['clocks'][k] for k in ('physics_dt_s','control_dt_s','substeps')]==[.002,.02,10]
    assert mapping['clocks']['within_cycle_order'] is None
    geometry=mapping['geometry']
    assert geometry['object.box']['status']==geometry['object.table']['status']=='source_resolved'
    assert min(v[2] for v in geometry['object.box']['vertices_local_m'])==0
    assert geometry['object.table']['support_plane_local']['offset_m']==.72
    assert geometry['object.box']['centre_of_mass_local_m'] is None
    assert geometry['robot.airbot']['vertices_local_m'] is None
    assert mapping['contact_bodies']['robot.airbot']['body_candidates']==['left_g2_left_link','left_g2_right_link']
    assert mapping['task_parameters']==[]
    assert all(r['status']=='unverified' for r in inputs['requirement_owners'])
    assert verify_evidence_index(out['evidence_index'])
    assert out['runtime_scene']['hard_attestation']['hard_results'] is None
    summaries=model_inputs(inputs)['development_case_summary']
    truth={r['id']:r['expected_outcome'] for r in values['truth']}
    assert len(truth)==10
    for n,case in enumerate(inputs['development_cases']):
        assert case['expected_outcome']==truth[case['id']]
        assert restore_layout(summaries,n)==episode_layout(case['episode'])
    world=boundary_fact(values['initial_state'],'object.table',geometry['object.table']['vertices_local_m'],geometry['object.table']['source_asset_record'])
    assert max(v[2] for v in world['vertices_world_m'])==pytest.approx(.721)


def test_tampered_original_cannot_be_automatically_rebound():
    values,rows,store,paths=current();values['runtime_config']['runtime_physics']['physics_dt_s']=.004
    with pytest.raises(ValueError,match='Public original differs'):
        assemble_public_input(values['task'],values['scene'],values['observations'],values['cases'],requirement_owners=rows,
            initial_state=values['initial_state'],store=store,runtime_config=values['runtime_config'],public_paths=paths)
