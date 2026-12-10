"""Local prompt-only checks: no API, simulator, Judge or Holdout access."""
from copy import deepcopy
import json

import pytest

from datafarm.cap.context_projection import (project_context, restore_context,
    projection_statistics, json_text, META, REF, INSTRUCTION, _sha)
from datafarm.cap.codex_provider import CodexProvider, SYSTEM, public_request, response_schema

CHECK = 'def check(episode):\n    return not episode["execution"]["expert_error"]\n'


def request(size=1, state_chars=1200):
    snapshot = {'control_step': 1, 'time_s': .008333333333333333,
        'units': {'position': 'm', 'velocity': 'm/s'},
        'contacts': {'availability': 'unavailable', 'reason': 'missing is not zero'},
        'robot': {'q': [.04000000000000001, -.0], 'dq': [.012, -.001]},
        'entities': {'block': {'position_m': [.05, -.12, .8693364873328784]}},
        'detail': '测量' + 'x'*state_chars}
    trace = [{'event_id': i, 'call_id': 'c-%d'%i, 'api': 'move_gripper',
              'error': 'SPEED_LIMIT', 'start_step': i, 'end_step': i+1,
              'before': deepcopy(snapshot), 'after': deepcopy(snapshot),
              'result': {'status': 'failed', 'observed': deepcopy(snapshot)}}
             for i in range(size)]
    episode = {'episode_id': 'debug-public', 'phase': 'debug',
               'execution': {'expert_error': True, 'reason_code': 'SPEED_LIMIT'},
               'trace': trace, 'privileged_state': {'availability': 'available',
                   'initial': deepcopy(snapshot), 'final': deepcopy(snapshot)}}
    return {'role': 'actor', 'task': {'instruction': 'grasp measured block',
              'api': {'move_gripper': 'move_gripper(width_m)'},
              'program_contract': 'restricted class'}, 'skills': [],
            'top_programs': [{'candidate_id': 'public-candidate', 'code': 'failed source',
                              'hypothesis': 'measured width lag',
                              'debug': {'episodes': [episode], 'success_rate': 0.}}],
            'residual_failures': [], 'inspected_evidence': [],
            'instruction': 'Diagnose measured failure, do not invent success.',
            'self_check': {'status': 'frozen', 'source': CHECK},
            'observation_mode': 'privileged_state'}


@pytest.mark.parametrize('size,state_chars', [(1, 100), (12, 1800), (36, 4600)],
                         ids=['short', 'mid', 'long-failure'])
def test_lossless_reconstruction_and_original_evidence_unchanged(size,state_chars):
    original=request(size,state_chars)
    before=json_text(original)
    projected=project_context(original)
    assert json_text(original)==before
    assert restore_context(projected)==original
    assert _sha(restore_context(projected))==_sha(original)
    assert json_text(project_context(original))==json_text(projected)
    for field in ('task', 'instruction', 'role', 'self_check'):
        assert projected[field]==original[field]
    assert 'SPEED_LIMIT' in json_text(projected)
    assert 'missing is not zero' in json_text(projected)
    stats=projection_statistics(original,projected,system=SYSTEM,schema=response_schema('actor'))
    assert stats['within_known_char_cap']
    if size==36:
        assert stats['original_guard_chars']>256000
        assert stats['projected_guard_chars']<256000
        assert stats['table_entries']>0
        assert stats['token_count'] is None
        assert 'rough' in stats['token_estimate_basis']


def test_every_reference_resolves_to_model_visible_exact_content():
    original=request(18,2200)
    projected=project_context(original)
    table=projected[META]['table']
    assert all(set(e)=={'id','sha256','value'} for e in table)
    assert any('entities' in e['value'] for e in table if isinstance(e['value'],dict))
    assert 'not filesystem or external ArtifactRefs' in INSTRUCTION
    assert restore_context(json.loads(json_text(projected)))==original


def reseal(projected):
    projected[META].pop('projection_sha256',None)
    projected[META]['projection_sha256']=_sha(projected)
    return projected


@pytest.mark.parametrize('tamper',['table','projection','request-hash','unresolvable','duplicate','unused','mixed-marker'])
def test_corrupt_or_unresolvable_projection_fails_closed(tamper):
    projected=project_context(request(12,1800))
    metadata=projected[META]
    if tamper=='table':metadata['table'][0]['value']['detail']='altered'
    elif tamper=='projection':projected['instruction']='forged'
    elif tamper=='request-hash':metadata['request_sha256']='0'*64;reseal(projected)
    elif tamper=='unresolvable':projected['skills']=[{REF:'absent'}];reseal(projected)
    elif tamper=='duplicate':metadata['table'].append(deepcopy(metadata['table'][0]));reseal(projected)
    elif tamper=='unused':metadata['table'].append({'id':'unused','sha256':_sha('unused'),'value':'unused'});reseal(projected)
    else:projected['skills']=[{REF:metadata['table'][0]['id'],'extra':'not a reference'}];reseal(projected)
    with pytest.raises(ValueError):restore_context(projected)


@pytest.mark.parametrize('private',['judge','Judge-Source','judge_code','hidden_seeds','heldout',
    'holdout','evaluation-seeds','api_key','credentials','provider_sessions','images','video'])
def test_public_privacy_filter_precedes_projection_and_persistence(tmp_path,private):
    original=request(12,1800)
    original['top_programs'][0]['debug']['private']={private:'NEVER_PERSIST'}
    calls=[]
    provider=CodexProvider({'work_root':str(tmp_path/'calls')},lambda *a,**k:calls.append(a))
    with pytest.raises(ValueError):provider.decide(original)
    assert calls==[] and not (tmp_path/'calls').exists()


@pytest.mark.parametrize('field',['unknown_host_data','_context_projection'])
def test_top_level_public_allowlist_is_not_bypassed(field):
    original=request();original[field]={}
    with pytest.raises(ValueError):project_context(original)


def test_private_table_injection_fails_even_with_recomputed_hashes():
    projected=project_context(request(12,1800))
    metadata=projected[META];entry=metadata['table'][0]
    entry['value']['hidden_seeds']=['DO_NOT_READ']
    entry['sha256']=_sha(entry['value'])
    # Construct the matching restored hash without calling privacy-aware decoder.
    original=request(12,1800)
    def inject(value):
        if isinstance(value,dict):
            if 'detail' in value:value['hidden_seeds']=['DO_NOT_READ']
            for child in list(value.values()):inject(child)
        elif isinstance(value,list):
            for child in value:inject(child)
    inject(original);metadata['request_sha256']=_sha(original);reseal(projected)
    with pytest.raises(ValueError):restore_context(projected)


def test_marker_collisions_are_not_silently_reinterpreted():
    original=request();original['skills']=[{REF:'literal-value'}]
    with pytest.raises(ValueError,match='Reserved'):project_context(original)


def test_verifier_cannot_inherit_proposer_history():
    original=request();original['role']='verifier';original.pop('self_check')
    with pytest.raises(ValueError,match='inherit'):project_context(original)


def test_unique_large_context_is_rejected_without_api_and_receipt_is_retained(tmp_path):
    original=request(0);original['skills']=['unique-'+str(i)+'x'*300000 for i in range(1)]
    calls=[]
    provider=CodexProvider({'work_root':str(tmp_path)},lambda *a,**k:calls.append(a))
    with pytest.raises(ValueError,match='still exceeds'):provider.decide(original)
    assert calls==[]
    receipt=next(tmp_path.glob('context-projections/*/projection-receipt.json'))
    assert json.loads(receipt.read_text())['statistics']['within_known_char_cap'] is False
    assert json.loads(receipt.with_name('original-request.json').read_text())==original


def decision(check=None):
    return {'action':'propose','code':'def run(actions):\n    pass\n','check':check,
            'hypothesis':'measured lag','expected_failure':'no motion improvement',
            'episode_id':None,'event_ids':[],'proposal_applied_as_written':None}


@pytest.mark.parametrize('status',['required','frozen'])
def test_provider_projects_only_prompt_and_validator_retains_original_selfcheck(tmp_path,status):
    original=request(18,2200);original['self_check']={'status':status}
    if status=='frozen':original['self_check']['source']=CHECK
    saved=json_text(original);sent=[]
    def call(transmitted,**kwargs):
        sent.append(deepcopy(transmitted))
        assert META in transmitted and INSTRUCTION in kwargs['system']
        assert restore_context(transmitted)==original
        value=decision(CHECK if status=='required' else None)
        assert kwargs['validator'](value,transmitted)==value
        with pytest.raises(ValueError):kwargs['validator'](decision(None if status=='required' else CHECK),transmitted)
        return value
    provider=CodexProvider({'work_root':str(tmp_path)},call)
    provider.decide(original)
    assert saved==json_text(original)
    receipt=json.loads(next(tmp_path.glob('context-projections/*/projection-receipt.json')).read_text())
    assert receipt['lossless_reconstruction'] is True
    assert receipt['original_request_sha256']!=receipt['projected_request_sha256']
    assert set(receipt['sources_sha256'])=={'codex_provider.py','context_projection.py'}
    assert receipt['statistics']['projected_guard_chars']<receipt['statistics']['original_guard_chars']
    for name in ('original-request.json','projected-request.json'):
        assert next(tmp_path.glob('context-projections/*/'+name)).is_file()


def test_receipt_tamper_blocks_call_without_rewriting_original_history(tmp_path):
    original=request(12,1800);calls=[]
    provider=CodexProvider({'work_root':str(tmp_path)},lambda *a,**k:calls.append(a) or decision())
    provider.decide(original)
    path=next(tmp_path.glob('context-projections/*/projection-receipt.json'))
    value=json.loads(path.read_text());value['original_request_sha256']='0'*64;path.write_text(json.dumps(value))
    with pytest.raises(ValueError,match='receipt'):provider.decide(original)
    assert len(calls)==1


def test_no_repetition_short_request_preserves_legacy_json_shape(tmp_path):
    original={'role':'actor','task':{'api':{'move':'move()'}},'self_check':{'status':'required'},
              'observation_mode':'privileged_state'}
    assert project_context(original)==original
    def call(transmitted,**kwargs):
        assert transmitted==original and kwargs['system']==SYSTEM
        return kwargs['validator'](decision(CHECK),transmitted)
    assert CodexProvider({'work_root':str(tmp_path)},call).decide(original)['check']==CHECK


def test_frozen_selfcheck_runs_identically_over_original_and_restored_episode():
    from datafarm.cap.self_check import run_check
    original=request(12,1800)
    restored=restore_context(project_context(original))
    original_episode=original['top_programs'][0]['debug']['episodes']
    restored_episode=restored['top_programs'][0]['debug']['episodes']
    assert run_check(CHECK,original_episode)==run_check(CHECK,restored_episode)
    assert run_check(CHECK,original_episode)[0]['success'] is False


def test_reconstruction_preserves_json_key_order_and_numeric_types():
    original=request(12,1800)
    # Equal dictionaries with a different insertion order must not be merged
    # if it would change exact transport JSON upon lossless reconstruction.
    trace=original['top_programs'][0]['debug']['episodes'][0]['trace']
    trace[0]['after']=dict(reversed(list(trace[0]['after'].items())))
    trace[1]['before']['robot']['q']=[1,1.,-.0]
    projected=project_context(original)
    assert json_text(restore_context(projected))==json_text(original)


@pytest.mark.parametrize('value',[float('nan'),float('inf'),(1,2),{1:'nonstring-key'}])
def test_non_json_or_nonfinite_public_context_cannot_reach_call(tmp_path,value):
    original=request();original['skills']=[value]
    called=[]
    provider=CodexProvider({'work_root':str(tmp_path)},lambda *a,**k:called.append(a))
    with pytest.raises(ValueError):provider.decide(original)
    assert called==[] and not list(tmp_path.iterdir())

@pytest.mark.parametrize('value', ['my-active-private-key', 'Bearer placeholder-token',
    'https://example.invalid/image?signature=private', 'https://user:password@example.invalid/image'])
def test_secret_strings_refused_before_any_projection_persistence(tmp_path, monkeypatch, value):
    monkeypatch.setenv('CAP_CONTEXT_TEST_KEY', 'my-active-private-key')
    original=request(12,1800)
    original['instruction'] += value
    calls=[]
    from datafarm.cap.context_projection import check_persistable_context
    provider=CodexProvider({'work_root':str(tmp_path/'private')}, lambda *a,**k:calls.append(a),
                          context_guard=lambda r: check_persistable_context(r, credentials=('my-active-private-key',)))
    with pytest.raises(ValueError, match='cannot be persisted'):
        provider.decide(original)
    assert calls == [] and not (tmp_path/'private').exists()


def test_injected_cli_gateway_secret_refused_before_projection(tmp_path):
    from types import SimpleNamespace
    original=request(12,1800); original['instruction'] += ' active-cli-key'
    calls=[]
    provider=CodexProvider({'work_root':str(tmp_path/'private')}, lambda *a,**k:calls.append(a),
                          gateway=SimpleNamespace(owner=SimpleNamespace(_key='active-cli-key')),
                          context_guard=lambda r: __import__('datafarm.cap.context_projection', fromlist=['check_persistable_context']).check_persistable_context(r, credentials=('active-cli-key',)))
    with pytest.raises(ValueError, match='cannot be persisted'):
        provider.decide(original)
    assert calls == [] and not (tmp_path/'private').exists()


@pytest.mark.parametrize('value', ['{"authorization":"dummy-foreign-credential"}',
    '[{"password":"dummy-value"}]'])
def test_string_encoded_credentials_never_persist(tmp_path, value):
    original=request(); original['instruction'] += value
    with pytest.raises(ValueError, match='cannot be persisted'):
        CodexProvider({'work_root': str(tmp_path/'private')}, lambda *a,**k: None).decide(original)
    assert not (tmp_path/'private').exists()


def test_projection_parent_symlink_rejected_without_writes(tmp_path):
    root=tmp_path/'private'; root.mkdir(); target=tmp_path/'elsewhere'; target.mkdir()
    try:
        (root/'context-projections').symlink_to(target, target_is_directory=True)
    except OSError:
        pytest.skip('host does not permit symlinks')
    with pytest.raises(ValueError, match='Symlinked'):
        CodexProvider({'work_root':str(root)}, lambda *a,**k:None).decide(request())
    assert list(target.iterdir()) == []
