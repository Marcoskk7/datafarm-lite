"""Configured output budget is not a weaker provenance check."""
import pytest
from datafarm.judge.provider import judge_output_tokens
from datafarm.judge.protocol import JudgeError

@pytest.mark.parametrize('role,default',[('judge_author',8000),('judge_reviewer',12000)])
def test_defaults_and_explicit_raise(role,default):
    assert judge_output_tokens(role,{})==default
    assert judge_output_tokens(role,{'output_tokens':16000})==16000
    assert judge_output_tokens(role,{'output_tokens':1024})==default

@pytest.mark.parametrize('value',[True,0,16001,8000.0,'16000',None])
def test_invalid_budget(value):
    with pytest.raises(JudgeError):judge_output_tokens('judge_author',{'output_tokens':value})

def test_unknown_role():
    with pytest.raises(JudgeError):judge_output_tokens('actor',{'output_tokens':16000})
