"""DEV completion/normalized-source regressions; CPU fixtures, no real autonomy."""
import hashlib
from unittest.mock import patch

import pytest

from datafarm.cap.io import read_json,source_digest
from datafarm.cap.tool_session import ToolSession,frozen_candidate,SCHEMA
from test_phase35_v2_actor_tools import setup,apply,action,CODE,CHECK,task

PASS_CHECK='def check(episode):\n    return not episode["execution"]["expert_error"]\n'


def executed_candidate(s,b,check=PASS_CHECK):
    apply(s,'write_candidate',code=CODE,parent_sha256=None,self_check=check)
    sha=s.state['candidate']
    with patch('datafarm.cap.xh.time.sleep',b.tick): apply(s,'rollout_dev',sha256=sha)
    return sha


def test_dev_complete_exits_without_more_model_calls_or_submission(tmp_path):
    s,b,kw=setup(tmp_path);calls=[]
    def call(context,**params):
        calls.append(context)
        last=context['last_tool_result']
        if not last: value=action('write_candidate',code=CODE,parent_sha256=None,self_check=PASS_CHECK)
        elif last['tool']=='write_candidate': value=action('rollout_dev',sha256=context['candidate'])
        else: value=action('complete_dev',sha256=context['candidate'])
        return params['validator'](value,context)
    s.provider.call=call
    with patch('datafarm.cap.xh.time.sleep',b.tick): result=s.run()
    assert result['status']=='dev_completed' and result['calls']==3< s.config.max_model_calls
    assert result['formal_submission'] is False and result['collection_eligible'] is False
    assert result['formal_evaluation']=='NOT_EVALUATED' and b.attempts==1
    assert result['success_basis']=='author_self_check'
    assert not any(read_json(p)['kind']=='submit' for p in (b.root/'broker/requests').glob('*.json'))
    before=read_json(s.root/'state.json')['state']
    restarted=ToolSession(**kw)
    assert restarted.run()==result
    after=read_json(s.root/'state.json')['state']
    assert after==before and len(calls)==3 and b.attempts==1
    with restarted.locked(),pytest.raises(RuntimeError,match='closed'):
        apply(restarted,'submit',sha256=result['sha256'])
    with pytest.raises(ValueError,match='differs'):
        frozen_candidate(ledger_dir=s.root,sha256=result['sha256'],task=task(),compatible=lambda *a:None)
    assert 'complete_dev' in SCHEMA['properties']['tool']['enum']


@pytest.mark.parametrize('case',['absent','failed','stale','probe','formal','missing_seed','partial'])
def test_dev_complete_rejects_unqualified_cases_no_extra_rollout(tmp_path,case):
    s,b,_=setup(tmp_path,dev_only=case!='formal')
    with s.locked():
        if case=='probe':
            with patch('datafarm.cap.xh.time.sleep',b.tick): apply(s,'probe',code=CODE)
            sha=source_digest(CODE)
        elif case=='absent': sha='f'*64
        else:
            sha=executed_candidate(s,b,CHECK if case=='failed' else PASS_CHECK)
            if case=='stale': sha='f'*64
            elif case=='missing_seed': next(iter(s.state['episodes'].values()))['seed']=999
            elif case=='partial': s.state['episodes'].clear()
        before=b.attempts
        assert apply(s,'complete_dev',sha256=sha)['status']=='rejected'
        assert not s.state.get('dev_completion') and not s.state['submission']
        assert b.attempts==before


def test_completion_rechecks_digest_without_rerun(tmp_path):
    import json
    s,b,_=setup(tmp_path)
    with s.locked():
        sha=executed_candidate(s,b);aid=next(iter(s.state['episodes']))
        p=b.root/'rollouts'/aid/'primitive.jsonl'
        row=json.loads(p.read_text());row['result']['reason']='changed';p.write_text(json.dumps(row)+'\n')
        assert apply(s,'complete_dev',sha256=sha)['status']=='rejected'
        assert not s.state.get('dev_completion') and b.attempts==1


def test_complete_obeys_existing_tool_budget_and_admission(tmp_path):
    s,b,_=setup(tmp_path,max_tools=2)
    with s.locked():
        sha=executed_candidate(s,b)
        with pytest.raises(RuntimeError,match='budget'): apply(s,'complete_dev',sha256=sha)
        assert s.state['tools']==2 and not s.state.get('dev_completion')


def test_crlf_write_hash_bytes_diff_readback_dedup_and_resume(tmp_path):
    s,b,kw=setup(tmp_path)
    crlf=CODE.replace('\n','\r\n')
    with s.locked():
        v=apply(s,'write_candidate',code=crlf,parent_sha256=None,self_check=PASS_CHECK)['result']
        sha=v['sha256'];raw=(s.root/'sources'/(sha+'.py')).read_bytes()
        assert b'\r' not in raw and raw==CODE.encode()
        assert hashlib.sha256(raw).hexdigest()==sha==source_digest(crlf)
        assert '\r' not in v['diff']
        assert apply(s,'write_candidate',code=CODE,parent_sha256=sha)['status']=='rejected'
        assert len(s.state['versions'])==1
    with ToolSession(**kw).locked(): pass
    restarted=ToolSession(**kw)
    with restarted.locked():
        assert apply(restarted,'read_public',file_id='candidate:'+sha,limit=1000)['result']['text']==CODE


def test_crlf_patch_matches_normalized_parent_and_hashes_final_bytes(tmp_path):
    s,b,_=setup(tmp_path)
    with s.locked(),patch('datafarm.cap.xh.time.sleep',b.tick):
        sha=executed_candidate(s,b)
        aid=next(iter(s.state['episodes']));apply(s,'inspect',episode_id=aid,event_ids=[0])
        result=apply(s,'patch_candidate',parent_sha256=sha,
                     old='        return None\r\n',new='        return 1\r\n')
        assert result['status']=='ok'
        v=result['result'];raw=(s.root/'sources'/(v['sha256']+'.py')).read_bytes()
        assert raw==CODE.replace('None','1').encode() and b'\r' not in raw
        assert hashlib.sha256(raw).hexdigest()==v['sha256'] and '\r' not in v['diff']
        assert v['parent_sha256']==sha


def test_completion_original_admission_denial_keeps_budget_and_no_submit(tmp_path):
    s,b,_=setup(tmp_path)
    with s.locked():
        sha=executed_candidate(s,b);before=s.state['tools']
        def deny(kind): raise RuntimeError('original round budget denied')
        s.admit=deny
        with pytest.raises(RuntimeError,match='budget denied'): apply(s,'complete_dev',sha256=sha)
        assert s.state['tools']==before and not s.state.get('dev_completion') and not s.state['submission']
        assert b.attempts==1


def test_crlf_candidate_budget_uses_canonical_bytes(tmp_path):
    s,b,_=setup(tmp_path)
    # Source is within exact LF budget; CRLF transport text would otherwise exceed it.
    code=CODE+'\n'*12000
    assert len(code.encode())<=24000<len(code.replace('\n','\r\n').encode())
    with s.locked():
        r=apply(s,'write_candidate',code=code.replace('\n','\r\n'),parent_sha256=None,self_check=PASS_CHECK)
        assert r['status']=='ok'
        raw=(s.root/'sources'/(r['result']['sha256']+'.py')).read_bytes()
        assert raw==code.encode() and hashlib.sha256(raw).hexdigest()==r['result']['sha256']
