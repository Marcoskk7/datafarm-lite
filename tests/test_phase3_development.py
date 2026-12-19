"""Phase 3 development loop. Fixtures exercise the interface, not a real model."""
from copy import deepcopy

import pytest

from b_contract_fixtures import state
from datafarm.cap.codex_provider import CodexProvider, public_request
from datafarm.cap.io import read_json, digest, write_json
from datafarm.cap.library import SkillLibrary
from datafarm.cap.search import SearchConfig, SearchRunner
from datafarm.judge.compiler import model_inputs, episode_layout, repair_evidence
from test_cap_search import TASK, SKILL, CHECK, Engine


def diagnostic(**updates):
    return dict(dict(action='probe', code='micro', hypothesis='test motion',
                     expected_failure='no response', check=None, episode_id=None,
                     proposal_applied_as_written=None, event_ids=[]), **updates)


class Measured(Engine):
    def evaluate(self, code, seeds, phase):
        result = super().evaluate(code, seeds, phase)
        for episode in result['episodes']:
            episode['privileged_state'] = dict(schema_version='privileged-state/1',
                availability='available', initial=state(0), final=state(1))
        return result


def test_probe_then_inspect_then_propose(tmp_path):
    probe = diagnostic()
    candidate_code = 'repaired after inspecting the measured obstruction'
    assert candidate_code != probe['code']  # Never promote a diagnostic unchanged.
    actions = iter([probe, diagnostic(action='inspect', code=None, episode_id='e0', event_ids=[0]),
                    diagnostic(action='propose', code=candidate_code, check=CHECK,
                               hypothesis='repair the obstruction measured by probe and inspect')])
    requests = []

    def call(request, schema, validator, **kw):
        requests.append(deepcopy(request))
        decision = next(actions)
        assert decision['action'] in schema['properties']['action']['enum']
        return validator(decision, request)

    engine = Measured()
    settings = SearchConfig(max_probes=1, max_model_calls=3, observation_mode='privileged_state')
    root = tmp_path / 'run'
    payload = dict(guidance=SKILL)
    key = digest(payload)
    write_json(tmp_path/'skills'/f'{key}.json', dict(schema='datafarm.cap.skill/1', id=key, payload=payload))
    runner = SearchRunner(CodexProvider({}, call), engine, SkillLibrary(tmp_path/'skills'), settings)
    report = runner.run(TASK, root)
    assert report['ready_for_harness_submission']
    assert report['development_probes'] == report['candidates_evaluated'] == report['retrieved_skills'] == 1
    assert requests[0]['skills'] == [payload]
    assert requests[1]['self_check']['status'] == 'required'
    assert requests[1]['development_probes'][0]['privileged_state']['final'] == state(1)
    assert requests[2]['inspected_evidence'][0]['events'][0]['result']['reason'] == 'blocked'
    assert [x for x in engine.executions if x[0] == 'micro'] == [('micro', 0, 'debug')]
    assert 'success' not in read_json(root/'probes/001/episode.json')
    assert (root/'program.py').read_text() == candidate_code
    assert (root/'program.py').read_text() != (root/'probes/001/probe.py').read_text()
    assert any(code == candidate_code and phase == 'debug' for code, _, phase in engine.executions)


@pytest.mark.parametrize('updates', [dict(check=CHECK), dict(episode_id='hidden'),
                                      dict(code=' '), dict(expected_failure='')])
def test_malformed_probe_never_runs(tmp_path, updates):
    engine = Engine()
    runner = SearchRunner(None, engine, None)
    with pytest.raises(ValueError):
        runner.probe(diagnostic(**updates), tmp_path)
    assert not engine.executions


@pytest.mark.parametrize('limit,calls,count', [(0, 5, 0), (1, 1, 0), (1, 5, 1), (2, 5, 1)])
def test_disabled_reserved_budget_and_duplicate(tmp_path, limit, calls, count):
    class Repeat:
        def decide(self, request):
            return diagnostic()
    engine = Engine()
    runner = SearchRunner(Repeat(), engine, SkillLibrary(tmp_path/'skills'),
                          SearchConfig(max_probes=limit, max_model_calls=calls))
    with pytest.raises(ValueError, match='Duplicate|not authorized'):
        runner.run(TASK, tmp_path/'run')
    assert len(engine.executions) == count


def test_probe_context_is_author_only():
    for role in ('distiller', 'verifier'):
        with pytest.raises(ValueError):
            public_request(dict(role=role, observation_mode='privileged_state', development_probes=[]))
    with pytest.raises(ValueError):
        public_request(dict(role='actor', observation_mode='privileged_state', self_check={'status':'required'},
                            development_probes=[{'hidden_seeds':[99]}]))


def test_lossless_layout_and_sparse_repair():
    states = [state(i) for i in range(10)]
    for s in states:
        s['contacts'].update(availability='available', coverage='complete', rows=[])
    states[4]['contacts'].update(availability='unavailable', coverage='unknown', rows=None)
    a = dict(id='a', expected_outcome='success', episode=dict(state_trace=states, frame_id='world'))
    b = deepcopy(a)
    b['id'] = 'b'
    b['episode']['frame_id'] = 'changed'
    original = deepcopy([a, b])
    first, second = model_inputs(dict(development_cases=[a,b]))['development_case_summary']
    reconstructed = {k:first['layout'][k] for k in second['copy_from_first_layout']}
    reconstructed.update(second['layout'])
    assert reconstructed == episode_layout(b['episode'])
    assert 'state_trace' not in second['layout']
    win, = repair_evidence([a,b], [dict(id='a', passed=False), dict(id='b', passed=True)])
    assert [s['control_step'] for s in win['samples']] == [0,3,4,5,9]
    assert win['samples'][2]['contact_preview'] is None
    assert [a,b] == original


def test_malformed_failure_does_not_mask_original_error():
    for states in ([], [None], [{}]):
        assert repair_evidence([dict(id='x', episode=dict(state_trace=states))],
                               [dict(id='x', passed=False)]) == []
