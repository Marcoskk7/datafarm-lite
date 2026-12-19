# Inspect content bindings: public scripted broker, no model/Judge/physics run.
from copy import deepcopy
import json
from unittest.mock import patch

import pytest

from datafarm.cap.io import digest, read_json, write_json
from test_phase35_actor_protocol import ProtocolBroker


def evaluated(tmp_path,diagnostic=False):
    broker=ProtocolBroker(tmp_path/'round')
    with patch('datafarm.cap.xh.time.sleep',broker.tick):
        engine=broker.engine()
        episode=(engine.probe('micro',0) if diagnostic else engine.evaluate('micro',[0],'debug'))['episodes'][0]
    aid=episode['episode_id']
    reference=engine.cache/'episodes'/(aid+'.json')
    result=broker.root/'broker/results'/(aid+'.json')
    trace=broker.root/'rollouts'/aid/'primitive.jsonl'
    return broker,episode,reference,result,trace


@pytest.mark.parametrize('diagnostic',[False,True])
def test_exact_restarted_inspect_digest_and_identity_preserved(tmp_path,diagnostic):
    broker,episode,reference,result,trace=evaluated(tmp_path,diagnostic)
    saved=read_json(reference)
    assert saved['evidence_sha256']==digest(episode['trace'])
    assert saved['broker_result_sha256']==digest(read_json(result))
    names=sorted(p.name for p in (broker.root/'broker/requests').glob('*.json'))
    before=reference.read_bytes()
    assert broker.engine().inspect(episode['episode_id'],[0])==episode['trace']
    assert reference.read_bytes()==before
    assert broker.attempts==1
    assert sorted(p.name for p in (broker.root/'broker/requests').glob('*.json'))==names


@pytest.mark.parametrize('field',['result','before','after','api','start_step','end_step'])
def test_inspect_rejects_changed_evidence_after_restart_without_rerun(tmp_path,field):
    broker,episode,reference,result,trace=evaluated(tmp_path)
    row=json.loads(trace.read_text())
    if field in ('before','after'):
        row[field]['control_step']+=1
    elif field=='result':
        row[field]['reason']='forged-but-valid'
    elif field=='api':
        row[field]='observe'
    else:
        row[field]+=1
    trace.write_text(json.dumps(row)+'\n')
    before=reference.read_bytes()
    with pytest.raises(ValueError,match='evidence digest changed'):
        broker.engine().inspect(episode['episode_id'],[0])
    assert reference.read_bytes()==before and broker.attempts==1


def test_full_projection_bound_not_just_selected_event(tmp_path):
    broker,episode,reference,result,trace=evaluated(tmp_path)
    row=json.loads(trace.read_text())
    second=deepcopy(row);second['event_id']=1
    trace.write_text(json.dumps(row)+'\n'+json.dumps(second)+'\n')
    with pytest.raises(ValueError,match='evidence digest changed'):
        broker.engine().inspect(episode['episode_id'],[0])
    assert broker.attempts==1


def test_broker_content_change_with_same_ids_seed_sha_rejected(tmp_path):
    broker,episode,reference,result,trace=evaluated(tmp_path)
    raw=read_json(result)
    raw['fields']['reason_code']='FORGED_STATUS'
    write_json(result,raw)
    with pytest.raises(ValueError,match='Broker result digest changed'):
        broker.engine().inspect(episode['episode_id'],[0])
    assert broker.attempts==1


@pytest.mark.parametrize('missing',['evidence_sha256','broker_result_sha256'])
def test_legacy_cache_not_backfilled_by_inspect_or_evaluate(tmp_path,missing):
    broker,episode,reference,result,trace=evaluated(tmp_path)
    saved=read_json(reference);del saved[missing];write_json(reference,saved)
    before=reference.read_bytes()
    with pytest.raises(ValueError,match='Legacy.*without backfill or rerun'):
        broker.engine().inspect(episode['episode_id'],[0])
    with pytest.raises(ValueError,match='Legacy.*without backfill or rerun'):
        broker.engine().evaluate('micro',[0],'debug')
    assert reference.read_bytes()==before and broker.attempts==1


def test_cached_evaluate_cannot_rebaseline_modified_content(tmp_path):
    broker,episode,reference,result,trace=evaluated(tmp_path)
    row=json.loads(trace.read_text());row['result']['reason']='changed';trace.write_text(json.dumps(row))
    before=reference.read_bytes()
    with pytest.raises(ValueError,match='Persisted debug evidence changed'):
        broker.engine().evaluate('micro',[0],'debug')
    assert reference.read_bytes()==before and broker.attempts==1


def test_projection_ignores_only_unexposed_metadata_and_json_spacing(tmp_path):
    broker,episode,reference,result,trace=evaluated(tmp_path)
    row=json.loads(trace.read_text());row['extra_private_metadata']='different unexposed metadata'
    trace.write_text(json.dumps(row,indent=2).replace('\n',' ')+'\n')
    write_json(result,read_json(result))
    assert broker.engine().inspect(episode['episode_id'],[0])==episode['trace']
    assert broker.attempts==1
