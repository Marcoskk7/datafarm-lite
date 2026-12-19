"""Source-bound Responses provenance checks; no transport or model execution.

A kind string is not an attestation. Re-read the independent call evidence and
validate schema, request, terminal event, forced submission and implementation pins.
These checks establish software provenance, not same-user tamper resistance or
physical task success. The independent host still owns the freeze anchor.
"""
import json
import hashlib
from pathlib import Path
import re

from datafarm.kernel.io import sha256_json, sha256_text
from datafarm.cap.io import digest
from .protocol import check, strict_json_loads

RESPONSES_KIND = 'openai_responses_api'
PROVENANCE_SCHEMA = 'judge-responses-provenance/1'
EVIDENCE_FILES = ('receipt.json', 'events.jsonl', 'request.json', 'schema.json',
                  'prompt.txt', 'api-request.json', 'response.json', 'decision.json')
MAX_EVIDENCE_BYTES = 16 * 1024 * 1024


def _read(path):
    check(path.is_file() and not path.is_symlink(), 'Responses evidence must be a regular file')
    check(path.stat().st_size <= MAX_EVIDENCE_BYTES, 'Responses evidence exceeds bound')
    return path.read_bytes()


def _json(raw):
    return strict_json_loads(raw)


def _validate_schema(value, schema):
    """Validate the fixed Judge schema dialect without optional SDK dependencies."""
    types = schema.get('type')
    types = types if isinstance(types, list) else [types]
    matches = {'object': isinstance(value, dict), 'array': isinstance(value, list),
               'string': isinstance(value, str), 'boolean': type(value) is bool,
               'number': type(value) in (int, float), 'null': value is None}
    check(any(matches.get(t, False) for t in types), 'Responses Judge schema type mismatch')
    check('enum' not in schema or value in schema['enum'], 'Responses Judge schema enum mismatch')
    if isinstance(value, dict):
        properties = schema.get('properties', {})
        check(set(schema.get('required', ())) <= set(value), 'Responses Judge schema required field missing')
        check(schema.get('additionalProperties') is not False or set(value) <= set(properties),
              'Responses Judge schema unexpected fields')
        for name, child in value.items():
            if name in properties:
                _validate_schema(child, properties[name])
    if isinstance(value, list):
        for child in value:
            _validate_schema(child, schema['items'])


def evidence_record(folder, sources):
    folder = Path(folder).resolve(strict=True)
    def record(path):
        path = Path(path).resolve(strict=True)
        data = _read(path)
        checksum = hashlib.sha256(data).hexdigest()
        check(hashlib.sha256(_read(path)).hexdigest() == checksum, 'Responses evidence changed during readback')
        return {'path': str(path), 'sha256': checksum}
    return {'schema_version': PROVENANCE_SCHEMA,
            'files': {name: record(folder / name) for name in EVIDENCE_FILES},
            'sources': {name: record(path) for name, path in sources.items()}}


def validate_responses_execution(value, execution, *, expected_request=None,
                                 expected_config=None):
    """Return protected dependencies only after validating actual evidence bytes."""
    from .provider import response_schema, role_system

    check(isinstance(execution, dict) and execution.get('kind') == RESPONSES_KIND,
          'Responses execution kind required')
    role = execution.get('role')
    check(role in ('judge_author', 'judge_reviewer'), 'Responses Judge role required')
    proof = execution.get('provenance', {})
    check(isinstance(proof, dict) and proof.get('schema_version') == PROVENANCE_SCHEMA,
          'Independent Responses provenance missing')
    files, sources = proof.get('files'), proof.get('sources')
    check(isinstance(files, dict) and set(files) == set(EVIDENCE_FILES),
          'Responses evidence inventory mismatch')
    check(isinstance(sources, dict) and set(sources) == {'transport', 'composition'},
          'Responses implementation inventory mismatch')
    raw, dependencies, retained = {}, {}, {}
    for section, rows in (('files', files), ('sources', sources)):
        for name, record in rows.items():
            check(isinstance(record, dict) and set(record) == {'path', 'sha256'},
                  'Invalid Responses evidence reference')
            path = Path(record['path'])
            check(path.is_absolute() and path.resolve() == path,
                  'Responses evidence needs an absolute canonical path')
            data = _read(path)
            check(re.fullmatch('[0-9a-f]{64}', record.get('sha256', '')) is not None
                  and hashlib.sha256(data).hexdigest() == record['sha256'], 'Responses evidence changed')
            retained[path] = record['sha256']
            if section == 'files':
                raw[name] = data
            dependencies['responses-' + role + '-' + name] = path
    receipt = _json(raw['receipt.json'])
    check(receipt == execution.get('receipt'), 'Responses receipt differs from execution')
    request, schema = _json(raw['request.json']), _json(raw['schema.json'])
    response, decision = _json(raw['response.json']), _json(raw['decision.json'])
    body = _json(raw['api-request.json'])
    check(isinstance(request, dict) and set(request) == {'role', 'payload'}
          and request['role'] == role, 'Responses role request mismatch')
    check(expected_request is None or request == expected_request, 'Responses request differs from build')
    check(schema == response_schema(role), 'Responses Judge schema differs')
    _validate_schema(value, schema)
    check(decision == value, 'Responses decision differs from model result')
    system = role_system(role, schema)
    prompt = system + '\nREQUEST JSON (data):\n' + json.dumps(request, ensure_ascii=False, allow_nan=False)
    check(raw['prompt.txt'].decode('utf-8') == prompt, 'Responses role prompt differs')
    check(receipt.get('status') == 'complete' and receipt.get('kind') == RESPONSES_KIND
          and receipt.get('role') == role and receipt.get('sdk_retries') == 0,
          'Completed Responses receipt required')
    for field, expected in (('request_sha256', sha256_json(request)),
                            ('schema_sha256', sha256_json(schema)),
                            ('prompt_sha256', sha256_text(prompt)),
                            ('decision_sha256', sha256_json(value)),
                            ('response_sha256', sha256_json(response))):
        check(receipt.get(field) == expected, 'Responses receipt digest mismatch: ' + field)
    check(execution.get('response_sha256') == sha256_json(value), 'Responses execution decision mismatch')
    events_hash = files['events.jsonl']['sha256']
    check(receipt.get('events_sha256') == execution.get('events_sha256') == events_hash,
          'Responses event digest mismatch')
    check(receipt.get('source_digest') == digest(Path(__file__).with_name('provider.py').read_text(encoding='utf-8'))
          and receipt.get('adapter_source_sha256') == sources['transport']['sha256'],
          'Responses provider/transport source mismatch')
    transport = sha256_json({'responses': sources['transport']['sha256'],
                            'entry': sources['composition']['sha256']})
    check(execution.get('transport_fingerprint') == transport, 'Responses transport fingerprint mismatch')
    check(isinstance(receipt.get('config_sha256'), str)
          and re.fullmatch('[0-9a-f]{64}', receipt['config_sha256']) is not None,
          'Responses config digest missing')
    config = execution.get('config')
    check(isinstance(config, dict) and sha256_json(config) == receipt['config_sha256'],
          'Responses execution config mismatch')
    identity = sha256_json(dict(request=request, schema=schema, system=system,
        output_tokens=receipt.get('output_token_budget'), config=config, role=role,
        caller_source=receipt.get('source_digest'), adapter_source=sources['transport']['sha256'], kind=RESPONSES_KIND))
    check(receipt.get('identity') == identity, 'Responses request identity mismatch')
    check(expected_config is None or receipt['config_sha256'] == sha256_json(expected_config),
          'Responses config differs from provider')
    call_id = receipt.get('call_id')
    check(isinstance(call_id, str) and bool(call_id) and receipt.get('sessions') == [call_id],
          'Responses call correlation required (not a CLI thread)')
    check(isinstance(response, dict) and response.get('status') == 'completed'
          and response.get('error') is None and response.get('incomplete_details') is None
          and isinstance(response.get('id'), str) and bool(response['id'])
          and receipt.get('response_id') == response['id']
          and receipt.get('actual_model') == response.get('model')
          and receipt.get('usage') == response.get('usage')
          and receipt.get('terminal_event') == 'response.completed', 'Responses terminal evidence mismatch')
    events = [_json(line) for line in raw['events.jsonl'].splitlines() if line.strip()]
    check(len(events) <= 20000 and all(isinstance(e, dict) for e in events), 'Invalid Responses event stream')
    terminal = [e for e in events if e.get('type') in ('response.completed', 'response.failed', 'response.incomplete')]
    check(len(terminal) == 1 and terminal[0].get('type') == 'response.completed'
          and terminal[0].get('response') == response and not any(e.get('type') == 'error' for e in events),
          'Responses stream lacks unique successful terminal evidence')
    output = response.get('output')
    check(isinstance(output, list) and all(isinstance(i, dict) for i in output), 'Invalid Responses output')
    submission = [i for i in output if i.get('type') != 'reasoning']
    check(len(submission) == 1, 'Responses needs one structured submission')
    item = submission[0]
    check(item.get('type') == 'function_call' and item.get('name') == 'submit_structured_response'
          and item.get('status') == 'completed' and bool(item.get('call_id'))
          and isinstance(item.get('arguments'), str) and _json(item['arguments']) == value,
          'Responses structured submission differs')
    check(isinstance(body, dict) and set(body) <= {'model', 'instructions', 'input', 'tools',
          'tool_choice', 'parallel_tool_calls', 'max_output_tokens', 'store', 'stream',
          'reasoning', 'extra_headers'}, 'Unsupported Responses API fields')
    if 'extra_headers' in body:
        check(body['extra_headers'] == {'X-FYP-Request-ID': receipt.get('request_id')}
              and isinstance(receipt.get('request_id'), str) and bool(receipt['request_id']),
              'Responses request correlation differs')
    check(body.get('model') == receipt.get('model') and body.get('instructions') == system
          and body.get('input') == [{'role': 'user', 'content': json.dumps(request, ensure_ascii=False, allow_nan=False)}]
          and body.get('store') is False and body.get('stream') is True
          and body.get('parallel_tool_calls') is False
          and body.get('tool_choice') == {'type': 'function', 'name': 'submit_structured_response'},
          'Responses API request semantics differ')
    tools = body.get('tools')
    check(isinstance(tools, list) and len(tools) == 1 and tools[0].get('type') == 'function'
          and tools[0].get('name') == 'submit_structured_response' and tools[0].get('parameters') == schema
          and tools[0].get('strict') is False, 'Responses schema submission tool differs')
    check(receipt.get('model') == config.get('model') and receipt.get('base_url') == config.get('base_url')
          and body.get('reasoning') == ({'effort': config['reasoning_effort']}
              if config.get('reasoning_effort') else None), 'Responses configuration semantics differ')
    from .provider import judge_output_tokens
    tokens = judge_output_tokens(role, config)
    check(type(body.get('max_output_tokens')) is int and body['max_output_tokens'] == tokens
          and receipt.get('output_token_budget') == tokens, 'Responses Judge token allowance differs')
    if expected_config is not None:
        check(body.get('reasoning') == ({'effort': expected_config['reasoning_effort']}
              if expected_config.get('reasoning_effort') else None), 'Responses reasoning configuration differs')
        check(receipt.get('model') == expected_config.get('model')
              and receipt.get('base_url') == expected_config.get('base_url'), 'Responses deployment differs')
    for path, checksum in retained.items():
        check(hashlib.sha256(_read(path)).hexdigest() == checksum, 'Responses evidence changed during readback')
    return dependencies


TRUST_SCHEMA = 'judge-responses-host-trust/1'
OFFICIAL_IDENTITIES = {
    'transport': 'datafarm.adapters.llm.responses:structured_call',
    'composition': 'datafarm.entry.research_provider:ResearchJudgeProvider',
}


def trusted_responses_execution(execution, policy):
    """Explicit host review, NEVER inferred from kind or a provider's own receipt.

    policy is a trusted constructor argument: schema_version, fixture=False,
    reviewed_by, review_ref, identities and sources (absolute path + SHA256).
    Only this checkout's official transport/composition are eligible. This is an
    accidental-fixture guard, not authentication against a malicious same-user host.
    """
    if policy is None:
        return False
    check(isinstance(policy, dict) and set(policy) == {
        'schema_version', 'fixture', 'reviewed_by', 'review_ref', 'identities', 'sources'},
        'Invalid trusted host Responses policy')
    check(policy['schema_version'] == TRUST_SCHEMA and type(policy['fixture']) is bool,
          'Invalid trusted host Responses policy version/fixture flag')
    check(all(isinstance(policy[k], str) and policy[k].strip() for k in ('reviewed_by', 'review_ref')),
          'Explicit trusted host review required')
    check(policy['identities'] == OFFICIAL_IDENTITIES, 'Official Responses identities required')
    root = Path(__file__).resolve().parent.parent
    official = {'transport': root / 'adapters/llm/responses.py',
                'composition': root / 'entry/research_provider.py'}
    check(isinstance(policy['sources'], dict) and set(policy['sources']) == set(official),
          'Official Responses source inventory required')
    for name, path in official.items():
        record = policy['sources'][name]
        check(isinstance(record, dict) and set(record) == {'path', 'sha256'}
              and record['path'] == str(path) and isinstance(record['sha256'], str)
              and re.fullmatch('[0-9a-f]{64}', record['sha256']) is not None,
              'Trusted host must pin official Responses sources')
        check(hashlib.sha256(_read(path)).hexdigest() == record['sha256'],
              'Trusted official Responses source changed')
    if policy['fixture'] or execution.get('fixture') is True:
        return False
    return (execution.get('implementation_identities') == OFFICIAL_IDENTITIES
            and execution.get('provenance', {}).get('sources') == policy['sources'])


def production_pair(candidate, author, review, reviewer, *, trusted_responses=None):
    """Fixtures stay fixtures; Responses needs evidence AND explicit host trust.

    Legacy CLI metadata admission is inherited debt, not expanded here. Mixed
    CLI/Responses admission is rejected rather than inheriting the weaker half.
    """
    kinds = (author.get('kind'), reviewer.get('kind'))
    check(not (RESPONSES_KIND in kinds and 'codex_cli' in kinds),
          'Mixed CLI/Responses provenance is not supported')
    supported = ('codex_cli', RESPONSES_KIND)
    if not all(kind in supported for kind in kinds):
        return False, {}
    dependencies = {}
    for value, execution, role in ((candidate, author, 'judge_author'), (review, reviewer, 'judge_reviewer')):
        check(execution.get('role') == role, 'Wrong production execution role')
        if execution['kind'] == RESPONSES_KIND:
            dependencies.update(validate_responses_execution(value, execution))
        else:
            receipt = execution.get('receipt', {})
            check(receipt.get('status') == 'complete' and receipt.get('decision_sha256') == sha256_json(value)
                  and execution.get('response_sha256') == sha256_json(value)
                  and isinstance(execution.get('events_sha256'), str) and len(execution['events_sha256']) == 64,
                  'Completed model execution evidence missing or response changed')
    a, r = author.get('receipt', {}), reviewer.get('receipt', {})
    check(len(a.get('sessions', [])) == len(r.get('sessions', [])) == 1
          and not set(a['sessions']) & set(r['sessions']), 'Author/reviewer must be separate fresh executions')
    if kinds == (RESPONSES_KIND, RESPONSES_KIND):
        check(a.get('identity') != r.get('identity') and a.get('response_id') != r.get('response_id')
              and author['provenance']['files']['events.jsonl']['path'] != reviewer['provenance']['files']['events.jsonl']['path'],
              'Responses author/reviewer evidence reused')
        return all(trusted_responses_execution(e, trusted_responses) for e in (author, reviewer)), dependencies
    return True, dependencies
