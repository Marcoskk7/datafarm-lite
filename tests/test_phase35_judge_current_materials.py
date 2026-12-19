"""Optional checks against explicit current I0 public materials; no model/physics."""
import json
import os
from pathlib import Path
import pytest
from datafarm.judge.public_facts import contact_fact, detachment_fact
from datafarm.judge.compiler import model_inputs, restore_layout, episode_layout
from datafarm.judge.protocol import build_input, validate_episode, validate_composition, sha


def materials():
    directory=os.environ.get('PHASE35_JUDGE_PUBLIC_MATERIALS')
    if directory is None: pytest.skip('explicit I0 public materials directory not supplied')
    root=Path(directory)
    return {name:json.loads((root/(name+'.json')).read_text()) for name in
            ('task','scene','observations','cases','runtime-scene','truth','receipt')}


def categorical_history(episode,mapping):
    # Independent TEST expectation, not code exposed to production Judge/model.
    g=mapping['host_numeric_policy']['geometry']
    obj=g['object'];support=g['support'];dest=g['destination'];pads=g['pads']
    lifted=False;dropped=False;released=False
    for a,b in zip(episode['state_trace'],episode['state_trace'][1:]):
        ca=contact_fact(a,obj['node_id'],pads)['contact']
        cb=contact_fact(b,obj['node_id'],pads)['contact']
        if ca is None or cb is None:return None
        top=a['entities'][support['node_id']]['position_m'][2]+support['center_local_m'][2]+support['half_extents_m'][2]
        gap=a['entities'][obj['node_id']]['position_m'][2]-top
        if ca and gap >= .03:lifted=True  # exact current task-owned requirement
        trans=detachment_fact(a,b,obj['node_id'],pads)['detached_transition']
        x,y,z=a['entities'][obj['node_id']]['position_m']
        target=all(abs(v-c)+h<=half for v,c,h,half in zip([x,y],dest['center_xy_m'],obj['half_extents_m'],dest['half_extents_xy_m']))
        if trans:
            if lifted and target:released=True
            elif lifted:dropped=True
    tail=episode['state_trace'][-1]
    x,y,z=tail['entities'][obj['node_id']]['position_m']
    target=all(abs(v-c)+h<=half for v,c,h,half in zip([x,y],dest['center_xy_m'],obj['half_extents_m'],dest['half_extents_xy_m']))
    contact=contact_fact(tail,obj['node_id'],['asset_root'])['contact']
    return lifted and released and not dropped and target and contact is True


def test_current_materials_format_bindings_and_independent_truth():
    m=materials();obs=m['observations']
    inputs=build_input(m['task'],m['scene'],obs,m['cases'])
    validate_composition(inputs,m['runtime-scene'])
    contract=dict(schema_version='task-contract/1',source_binding=obs['source_binding'],observations=obs,conditions=[])
    summaries=model_inputs(inputs)['development_case_summary']
    truths={row['id']:row['expected_outcome'] for row in m['truth']}
    for i,case in enumerate(m['cases']):
        validate_episode(case['episode'],contract)
        assert restore_layout(summaries,i)==episode_layout(case['episode'])
        expected={'success':True,'failure':False,'error':None}[truths[case['id']]]
        assert categorical_history(case['episode'],m['runtime-scene']) is expected,case['id']
        assert case['expected_outcome']==truths[case['id']]
    assert sha(m['scene'])==m['receipt']['source_scene_sha256']
    assert sha(m['task'])==m['receipt']['task_sha256']
