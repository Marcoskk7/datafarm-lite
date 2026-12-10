"""Projection through the real Responses adapter with a fake SDK, never live API."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from datafarm.cap.context_projection import META, INSTRUCTION, restore_context, projection_statistics
from datafarm.cap.codex_provider import SYSTEM, response_schema
from datafarm.entry.research_provider import build_provider
from test_cap_context_projection import request, decision
from test_research_responses import config, sdk, terminal


def test_projected_context_survives_transport_canonicalization_and_cache(config, sdk, monkeypatch):
    original = request(36, 4600)
    # Transport canonicalizes keys; reference integrity must not depend on order.
    original['top_programs'][0]['debug']['episodes'][0]['trace'][0]['before'] = dict(
        reversed(list(original['top_programs'][0]['debug']['episodes'][0]['trace'][0]['before'].items())))
    saved = deepcopy(original)
    sdk.root[0] = config['work_root']
    expected = decision()
    sdk.final = terminal(json.dumps(expected))
    provider = build_provider(config)
    assert provider.decide(original) == expected
    assert original == saved
    assert len(sdk.calls) == 1
    body = sdk.calls[0]
    transmitted = json.loads(body['input'][0]['content'])
    assert META in transmitted
    assert restore_context(transmitted) == original
    assert body['instructions'] == SYSTEM + INSTRUCTION
    statistics = projection_statistics(original, transmitted, system=SYSTEM,
                                        schema=response_schema('actor', original['task']['api']))
    exact_guard = len(body['instructions'] + '\nREQUEST JSON (data):\n' + body['input'][0]['content']) + len(
        json.dumps(body['tools'][0]['parameters'], ensure_ascii=False))
    assert statistics['projected_guard_chars'] == exact_guard < 256000
    receipts = list(Path(config['work_root']).glob('context-projections/*/projection-receipt.json'))
    assert len(receipts) == 1
    assert json.loads(receipts[0].read_text())['lossless_reconstruction'] is True
    monkeypatch.delenv('RESEARCH_TEST_KEY')
    monkeypatch.setitem(__import__('sys').modules, 'openai', None)
    assert provider.decide(original) == expected
    assert len(sdk.calls) == 1


def test_projection_receipt_tamper_never_reaches_sdk(config, sdk):
    sdk.root[0] = config['work_root']
    sdk.final = terminal(json.dumps(decision()))
    provider = build_provider(config)
    original = request(12, 1800)
    provider.decide(original)
    path = next(Path(config['work_root']).glob('context-projections/*/projected-request.json'))
    value = json.loads(path.read_text())
    value['instruction'] = 'tampered'
    path.write_text(json.dumps(value))
    with pytest.raises(ValueError, match='projection receipt'):
        provider.decide(original)
    assert len(sdk.calls) == 1


@pytest.mark.parametrize('value', ['secret-test-credential-never-persist', 'Bearer foreign-token',
    'https://example.invalid/image?signature=private', '{"authorization":"foreign-token"}'])
def test_actual_composition_rejects_secret_strings_before_disk_or_sdk(config, sdk, value):
    original=request(12,1800); original['instruction'] += value
    with pytest.raises(ValueError, match='cannot be persisted'):
        build_provider(config).decide(original)
    assert not Path(config['work_root']).exists()
    assert not sdk.calls and not sdk.constructors
