"""Original RoundRunner DEV result hook; no formal submission from self-check."""
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from datafarm.expert.round import RoundRunner
from datafarm.expert.state import TERMINAL


def runner(result):
    r=object.__new__(RoundRunner)
    r.agent_backend=SimpleNamespace(dev_only=True,result=result)
    r.state=SimpleNamespace(data={'sessions':[],'submissions':[], 'manifest':{'ok':True}},save=Mock())
    r.broker=SimpleNamespace(session_index=0,tick=Mock(),in_flight_ids=lambda:[])
    r._tick=Mock();r._stop_reason=lambda: 'error' if r.fatal else None
    r._run_session=lambda:{};r.fatal=None;r.interrupted=False
    return r


def valid():
    return {'status':'dev_completed','sha256':'a'*64,'formal_submission':False,
            'collection_eligible':False,'formal_evaluation':'NOT_EVALUATED'}


def test_dev_result_is_not_formal_completed_or_stop_done():
    r=runner(valid())
    assert r._loop()=='dev_completed'
    assert r.state.data['development_result']==valid() and r.state.data['submissions']==[]
    assert 'dev_completed' in TERMINAL and 'stop' not in r.state.data


@pytest.mark.parametrize('field,value',[('formal_submission',True),('collection_eligible',True),
    ('formal_evaluation','success'),('formal_submission',None)])
def test_forged_dev_completion_rejected(field,value):
    result=valid();result[field]=value;r=runner(result)
    assert r._loop()=='error' and 'development_result' not in r.state.data


def test_dev_completion_requires_no_formal_submission_or_inflight():
    r=runner(valid());r.state.data['submissions']=[{'id':'bad'}]
    assert r._loop()=='error'
    r=runner(valid());r.broker.in_flight_ids=lambda:['pending']
    assert r._loop()=='error'


def test_all_dev_auto_final_calls_are_noops_even_without_workspace():
    r=object.__new__(RoundRunner);r.agent_backend=SimpleNamespace(dev_only=True)
    assert r._auto_final() is None


def test_formal_backend_result_is_not_consumed_as_development():
    r=runner(valid());r.agent_backend.dev_only=False;seen=[]
    r._run_session=lambda:seen.append('session') or {}
    r._stop_reason=lambda:'sessions_exhausted' if seen else None
    assert r._loop()=='sessions_exhausted' and 'development_result' not in r.state.data


@pytest.mark.parametrize("condition", ["fatal", "failed", "api_outage", "interrupted", "manifest"])
def test_trusted_dev_result_cannot_hide_session_or_integrity_failure(condition):
    r = runner(valid())
    if condition in ("fatal", "failed", "api_outage"):
        r._run_session = lambda: {condition: "host failure"}
    elif condition == "interrupted":
        r.interrupted = True
    else:
        r.state.data["manifest"]["ok"] = False
    assert r._loop() == "error"
    assert "development_result" not in r.state.data


def test_formal_backend_does_not_read_dev_result_property():
    class Formal:
        dev_only = False
        @property
        def result(self):
            raise AssertionError("Formal backend result must not be read by DEV hook")
    r = runner(valid()); r.agent_backend = Formal(); seen = []
    r._run_session = lambda: seen.append(True) or {}
    r._stop_reason = lambda: "sessions_exhausted" if seen else None
    assert r._loop() == "sessions_exhausted"
