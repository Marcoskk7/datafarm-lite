"""Offline synthetic call evidence only: no live API, gateway or hidden Judge data.

Positive cases exercise production provenance admission mechanics, not a claim
that these synthetic replies are real model/physical task acceptance evidence.
"""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from datafarm.judge import compiler as c
from datafarm.judge import manifest as m
from datafarm.judge.provider import JudgeCodexProvider, response_schema
from datafarm.kernel.io import sha256_json, sha256_text
from test_judge_composition import inputs, OfflineFixture


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding='utf-8')


def offline_call(request, *, config, system, schema, validator, role, output_tokens,
                 source_digest, gateway, with_folder):
    """Generate labelled offline evidence matching the direct Responses wire contract."""
    value = deepcopy(REPLIES[role])
    folder = Path(config['work_root']) / role
    folder.mkdir(parents=True)
    source_hash = c.file_sha(Path(__file__))
    identity = sha256_json(dict(request=request, schema=schema, system=system, output_tokens=output_tokens,
        config=config, role=role, caller_source=source_digest, adapter_source=source_hash, kind=m.RESPONSES_KIND))
    prompt = system + '\nREQUEST JSON (data):\n' + json.dumps(request, ensure_ascii=False, allow_nan=False)
    response = dict(id='offline-response-' + role, status='completed', model='offline-model', error=None,
        incomplete_details=None, usage={'input_tokens': 1, 'output_tokens': 1}, output=[dict(type='function_call',
        name='submit_structured_response', call_id='offline-submission-' + role, status='completed',
        arguments=json.dumps(value))])
    body = dict(model=config['model'], instructions=system,
        input=[{'role':'user', 'content':json.dumps(request, ensure_ascii=False, allow_nan=False)}],
        tools=[dict(type='function', name='submit_structured_response', parameters=schema, strict=False)],
        tool_choice={'type':'function', 'name':'submit_structured_response'}, parallel_tool_calls=False,
        max_output_tokens=output_tokens, store=False, stream=True)
    for name, obj in (('request', request), ('schema', schema), ('response', response),
                      ('api-request', body), ('decision', value)):
        write(folder / (name + '.json'), obj)
    (folder / 'prompt.txt').write_text(prompt, encoding='utf-8')
    (folder / 'events.jsonl').write_text(json.dumps({'type':'response.completed', 'response':response})+'\n')
    receipt = dict(identity=identity, kind=m.RESPONSES_KIND, role=role, status='complete',
        call_id='offline-call-' + role, sessions=['offline-call-' + role], model=config['model'],
        base_url=config['base_url'], actual_model=response['model'], response_id=response['id'],
        usage=response['usage'], terminal_event='response.completed', sdk_retries=0,
        output_token_budget=output_tokens, request_sha256=sha256_json(request), schema_sha256=sha256_json(schema),
        config_sha256=sha256_json(config), prompt_sha256=sha256_text(prompt), decision_sha256=sha256_json(value),
        response_sha256=sha256_json(response), events_sha256=c.file_sha(folder / 'events.jsonl'),
        source_digest=source_digest, adapter_source_sha256=source_hash,
        isolation='OFFLINE SYNTHETIC TEST, not live API or Codex CLI')
    write(folder / 'receipt.json', receipt)
    return validator(value, request), folder


class OfflineResponses(JudgeCodexProvider):
    kind = m.RESPONSES_KIND


REPLIES = {}


@pytest.fixture
def provider(tmp_path, monkeypatch):
    i, candidate, _ = inputs()
    fixture = OfflineFixture(candidate, i['development_cases'])
    review, _ = fixture.complete('judge_reviewer', {})
    for case in review['independent_cases']:
        case['keyframes_json'] = None
    monkeypatch.setitem(REPLIES, 'judge_author', candidate)
    monkeypatch.setitem(REPLIES, 'judge_reviewer', review)
    source_hash = c.file_sha(Path(__file__))
    config = {'work_root': str(tmp_path / 'private'), 'model':'offline-model', 'base_url':'http://offline.invalid/v1'}
    transport = sha256_json({'responses':source_hash, 'entry':source_hash})
    return OfflineResponses(config, offline_call, transport_fingerprint=transport)


def pair(provider):
    candidate, author = provider.complete('judge_author', {'original':'offline-evidence'})
    review, reviewer = provider.complete('judge_reviewer', {'candidate':candidate})
    return candidate, author, review, reviewer


def test_real_type_with_independent_offline_evidence(provider):
    values = pair(provider)
    production, dependencies = m.production_pair(*values)
    assert production is False and len(dependencies) == 20
    assert values[1]['kind'] == values[3]['kind'] == 'openai_responses_api'
    assert values[1]['receipt']['sessions'] != values[3]['receipt']['sessions']
    assert 'codex_cli' not in json.dumps(values)


@pytest.mark.parametrize('kind', ['scripted_fixture', 'unknown'])
def test_fixture_and_unknown_type_never_production(kind):
    a = {'kind':kind, 'role':'judge_author'}
    r = {'kind':kind, 'role':'judge_reviewer'}
    assert m.production_pair({}, a, {}, r) == (False, {})


def test_kind_only_cannot_self_certify():
    with pytest.raises(ValueError, match='provenance'):
        m.production_pair({}, {'kind':m.RESPONSES_KIND, 'role':'judge_author'}, {},
                          {'kind':m.RESPONSES_KIND, 'role':'judge_reviewer'})


@pytest.mark.parametrize('name', m.EVIDENCE_FILES)
def test_changed_evidence_rejected(provider, name):
    candidate, author = provider.complete('judge_author', {})
    Path(author['provenance']['files'][name]['path']).write_text('{}')
    with pytest.raises(ValueError):
        m.validate_responses_execution(candidate, author)


@pytest.mark.parametrize('change', ['schema', 'failed', 'arguments', 'duplicate_terminal',
    'reuse_response', 'reuse_session', 'source_pin', 'identity', 'config', 'request', 'nested_type', 'api_history'])
def test_rehashed_invalid_provenance_cannot_pass(provider, change):
    candidate, author, review, reviewer = pair(provider)
    execution = author
    files = execution['provenance']['files']
    def replace(name, obj):
        path = Path(files[name]['path']); write(path, obj); files[name]['sha256'] = c.file_sha(path)
    receipt = execution['receipt']
    if change == 'schema':
        replace('schema.json', {'type':'object'}); receipt['schema_sha256'] = sha256_json({'type':'object'})
    elif change in ('failed', 'arguments'):
        response = json.loads(Path(files['response.json']['path']).read_text())
        if change == 'failed': response['status'] = 'failed'
        else: response['output'][0]['arguments'] = '{}'
        replace('response.json', response); receipt['response_sha256'] = sha256_json(response)
        replace('events.jsonl', {'type':'response.completed', 'response':response})
    elif change == 'duplicate_terminal':
        path = Path(files['events.jsonl']['path']); path.write_text(path.read_text()*2)
        files['events.jsonl']['sha256'] = c.file_sha(path)
    elif change == 'reuse_response':
        response = json.loads(Path(reviewer['provenance']['files']['response.json']['path']).read_text())
        response['id'] = receipt['response_id']
        rfiles = reviewer['provenance']['files']
        for name, obj in (('response.json',response), ('events.jsonl',{'type':'response.completed','response':response})):
            write(Path(rfiles[name]['path']), obj); rfiles[name]['sha256'] = c.file_sha(Path(rfiles[name]['path']))
        reviewer['receipt'].update(response_id=response['id'], response_sha256=sha256_json(response),
            events_sha256=rfiles['events.jsonl']['sha256'])
        reviewer['events_sha256'] = rfiles['events.jsonl']['sha256']
        write(Path(rfiles['receipt.json']['path']), reviewer['receipt'])
        rfiles['receipt.json']['sha256'] = c.file_sha(Path(rfiles['receipt.json']['path']))
    elif change == 'reuse_session':
        reviewer['receipt'].update(call_id=receipt['call_id'], sessions=receipt['sessions'])
        path = Path(reviewer['provenance']['files']['receipt.json']['path']);write(path,reviewer['receipt'])
        reviewer['provenance']['files']['receipt.json']['sha256'] = c.file_sha(path)
    elif change == 'api_history':
        body = json.loads(Path(files['api-request.json']['path']).read_text())
        body['previous_response_id'] = 'hidden-history'
        replace('api-request.json', body)
    elif change == 'source_pin': receipt['adapter_source_sha256'] = '0'*64
    elif change == 'identity': receipt['identity'] = '0'*64
    elif change == 'config': execution['config']['model'] = 'changed'
    elif change == 'request':
        with pytest.raises(ValueError, match='request differs'):
            m.validate_responses_execution(candidate, author, expected_request={'role':'judge_author','payload':{'different':True}})
        return
    else:
        candidate['conditions'][0]['unit'] = 7
        replace('decision.json', candidate); receipt['decision_sha256'] = sha256_json(candidate)
        execution['response_sha256'] = sha256_json(candidate)
    receipt['events_sha256'] = files['events.jsonl']['sha256']
    execution['events_sha256'] = files['events.jsonl']['sha256']
    replace('receipt.json', receipt)
    with pytest.raises(ValueError):
        m.production_pair(candidate, author, review, reviewer)


@pytest.mark.parametrize('composition', [False, True])
def test_compiler_freeze_binds_evidence_and_sources(provider, tmp_path, composition):
    i, _, runtime = inputs()
    result = c.JudgeCompiler(provider,max_candidates=1).build(i,tmp_path/'build',
        runtime_scene=runtime if composition else None)
    assert result['status'] == 'frozen', result
    assert result['ready_for_cap'] is False
    bundle, anchor = Path(result['bundle']), result['freeze_ref']['sha256']
    contract = c.verify_bundle(bundle,anchor,allow_fixture=True)
    assert contract['ready_for_cap'] is False
    entries = c.read_json(bundle/'freeze.json')['manifest']['entries']
    assert str(Path(__file__).resolve()) in entries
    assert any('responses-transport' in path for path in entries)
    assert any('events.jsonl' in path for path in entries)
    proof = c.read_json(bundle/'author-execution.json')['provenance']
    assert str(Path(proof['files']['receipt.json']['path'])) in entries
    Path(proof['files']['events.jsonl']['path']).write_text('{}')
    with pytest.raises(ValueError): c.verify_bundle(bundle,anchor,allow_fixture=True)


def test_transport_source_dependency_changes_invalidate_freeze(provider,tmp_path):
    i, _, _ = inputs()
    path=tmp_path/'transport-pin.py';path.write_text('# offline source pin\n')
    result=c.JudgeCompiler(provider,max_candidates=1).build(i,tmp_path/'build',dependencies={'transport-probe':path})
    assert result['status']=='frozen',result
    path.write_text('# changed source\n')
    with pytest.raises(ValueError): c.verify_bundle(result['bundle'],result['freeze_ref']['sha256'],allow_fixture=True)


def test_existing_fixture_stays_unready(tmp_path):
    i,candidate,_=inputs()
    result=c.JudgeCompiler(OfflineFixture(candidate,i['development_cases']),max_candidates=1).build(i,tmp_path/'fixture')
    assert result['status']=='frozen' and result['ready_for_cap'] is False
    with pytest.raises(ValueError):c.verify_bundle(result['bundle'],result['freeze_ref']['sha256'])


def test_source_mutation_during_generation_fails_closed(provider,tmp_path):
    i, _, _=inputs(); path=tmp_path/'source.py';path.write_text('# before\n')
    original=provider.complete
    def complete(role,payload):
        result=original(role,payload)
        if role=='judge_reviewer':path.write_text('# after\n')
        return result
    provider.complete=complete
    result=c.JudgeCompiler(provider,max_candidates=1).build(i,tmp_path/'build',dependencies={'probe-source':path})
    assert result['status']=='validation_failed'
    assert 'Dependency' in result['attempts'][0]['reason']


@pytest.mark.parametrize('dependency', ['responses-transport', 'responses-composition'])
def test_registered_transport_dependency_copy_tamper(provider, tmp_path, dependency):
    i, _, _ = inputs()
    result = c.JudgeCompiler(provider, max_candidates=1).build(i, tmp_path/'build')
    assert result['status'] == 'frozen', result
    copied = Path(result['bundle'])/'dependencies'/dependency
    assert copied.is_file()
    copied.write_text('# changed transport source snapshot\n')
    with pytest.raises(ValueError):
        c.verify_bundle(result['bundle'], result['freeze_ref']['sha256'],allow_fixture=True)


def test_provider_wrong_channel_fingerprint_rejected(provider):
    provider.transport_fingerprint = '0'*64
    with pytest.raises(ValueError, match='transport fingerprint'):
        provider.complete('judge_author', {})


def test_missing_schema_dependency_not_needed_in_core(provider, monkeypatch):
    # Fixed Judge schemas are validated locally; no optional SDK/library import.
    import sys
    monkeypatch.setitem(sys.modules, 'jsonschema', None)
    candidate, author = provider.complete('judge_author', {})
    assert m.validate_responses_execution(candidate, author)


@pytest.mark.parametrize('kind', ['codex_cli', m.RESPONSES_KIND])
def test_production_label_without_completed_evidence_rejected(kind):
    with pytest.raises(ValueError):
        m.production_pair({}, {'kind':kind,'role':'judge_author'}, {},
                          {'kind':kind,'role':'judge_reviewer'})


def test_responses_production_composition_constants_enforced(provider, tmp_path, monkeypatch):
    i, _, runtime = inputs()
    review = deepcopy(REPLIES['judge_reviewer'])
    changed = deepcopy(runtime)
    changed['host_numeric_policy']['limit'] = 2
    review['independent_cases'][0]['scene_json'] = json.dumps(changed)
    monkeypatch.setitem(REPLIES, 'judge_reviewer', review)
    result = c.JudgeCompiler(provider, max_candidates=1).build(i, tmp_path/'build', runtime_scene=runtime)
    assert result['status'] == 'validation_failed', result
    assert 'Production case changed runtime policy constants' in result['attempts'][0]['reason']


def test_provenance_validation_failure_marks_model_ledger(provider, tmp_path):
    original = provider.complete
    def complete(role, payload):
        value, execution = original(role, payload)
        execution['config']['model'] = 'forged'
        return value, execution
    provider.complete = complete
    compiler = c.JudgeCompiler(provider)
    work = tmp_path/'ledger'; work.mkdir()
    with pytest.raises(ValueError): compiler._complete(work, 'judge_author', {})
    ledger = c.read_json(work/'model-usage.json')
    assert {call['status'] for call in ledger['calls'].values()} == {'pending_or_failed'}


def official_policy(fixture=False):
    root = Path(m.__file__).resolve().parent.parent
    sources = {'transport': root/'adapters/llm/responses.py',
               'composition': root/'entry/research_provider.py'}
    return dict(schema_version=m.TRUST_SCHEMA, fixture=fixture,
        reviewed_by='isolated-test-host', review_ref='offline-policy-mechanism-test',
        identities=deepcopy(m.OFFICIAL_IDENTITIES),
        sources={k: {'path':str(p), 'sha256':c.file_sha(p)} for k,p in sources.items()})


def test_offline_cannot_be_approved_by_official_host_policy(provider):
    values = pair(provider)
    assert m.production_pair(*values, trusted_responses=official_policy())[0] is False


def test_offline_compiler_with_official_policy_rejected_before_dispatch(provider, tmp_path):
    i, _, _ = inputs()
    with pytest.raises(ValueError, match='official callable'):
        c.JudgeCompiler(provider, trusted_responses=official_policy()).build(i, tmp_path/'build')
    assert not (tmp_path/'private').exists()


def test_arbitrary_source_allowlist_cannot_self_certify(provider):
    values = pair(provider)
    policy = official_policy()
    policy['sources'] = deepcopy(values[1]['provenance']['sources'])
    with pytest.raises(ValueError, match='official Responses sources'):
        m.production_pair(*values, trusted_responses=policy)


@pytest.mark.parametrize('fixture', [False, True])
def test_explicit_official_policy_admission_mechanism_only(fixture):
    # Synthetic metadata exercises host trust predicate ONLY, not live evidence.
    policy = official_policy(fixture)
    execution = dict(implementation_identities=deepcopy(m.OFFICIAL_IDENTITIES),
                     provenance={'sources':deepcopy(policy['sources'])})
    assert m.trusted_responses_execution(execution, policy) is (not fixture)
    execution['fixture'] = True
    assert m.trusted_responses_execution(execution, policy) is False


def test_host_policy_digest_change_rejected():
    policy = official_policy()
    policy['sources']['transport']['sha256'] = '0'*64
    with pytest.raises(ValueError, match='source changed'):
        m.trusted_responses_execution({}, policy)


def test_retained_bytes_not_replacement_hash(provider, monkeypatch):
    candidate, execution = provider.complete('judge_author', {})
    record = execution['provenance']['files']['prompt.txt']
    path = Path(record['path'])
    before, after = path.read_bytes(), b'INVALID CHANGED PROMPT'
    import hashlib
    record['sha256'] = hashlib.sha256(after).hexdigest()
    original = m._read
    def race(p):
        if p == path:
            path.write_bytes(after)
            return before
        return original(p)
    monkeypatch.setattr(m, '_read', race)
    with pytest.raises(ValueError, match='evidence changed'):
        m.validate_responses_execution(candidate, execution)


def test_readback_mutation_rejected(provider, monkeypatch):
    candidate, execution = provider.complete('judge_author', {})
    path = Path(execution['provenance']['files']['prompt.txt']['path'])
    original = m._read
    def race(p):
        data = original(p)
        if p == path:
            path.write_bytes(b'INVALID CHANGED PROMPT')
        return data
    monkeypatch.setattr(m, '_read', race)
    with pytest.raises(ValueError, match='readback'):
        m.validate_responses_execution(candidate, execution)


def test_mixed_cli_responses_rejected(provider):
    candidate, author, review, reviewer = pair(provider)
    reviewer['kind'] = 'codex_cli'
    with pytest.raises(ValueError, match='Mixed CLI/Responses'):
        m.production_pair(candidate, author, review, reviewer)
