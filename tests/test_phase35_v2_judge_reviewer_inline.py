"""Host-only complete public originals; no model/Actor/Reviewer attestation."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import pytest
from datafarm.judge.input_assembly import evidence_index,reviewer_inline_evidence


def originals(tmp_path):
    a=tmp_path/'source.json';a.write_bytes(b'{\n  "known_fail": false, "unknown": null\n}\n')
    b=tmp_path/'source.py';b.write_bytes('# 原始源\nvalue = None\n'.encode())
    return evidence_index({'json':a,'source':b}),a,b


def test_selected_order_exact_text_hash_and_no_implicit_summary(tmp_path):
    index,a,b=originals(tmp_path);before=deepcopy(index)
    rows=reviewer_inline_evidence(index,['source','json'],max_total_bytes=a.stat().st_size+b.stat().st_size)
    assert [r['id'] for r in rows]==['source','json'] and index==before
    for row,path in zip(rows,[b,a]):
        assert row['complete'] is True and row['content'].encode()==path.read_bytes()
        assert row['sha256']==hashlib.sha256(row['content'].encode()).hexdigest()
        assert row['bytes']==len(row['content'].encode())
        assert 'summary' not in row and 'reviewed' not in row
    assert json.loads(rows[1]['content'])=={'known_fail':False,'unknown':None}


@pytest.mark.parametrize('selection',[[],['absent'],['json','json'],[None]])
def test_absent_or_duplicate_selection_never_filled(tmp_path,selection):
    index,_,_=originals(tmp_path)
    with pytest.raises(ValueError):reviewer_inline_evidence(index,selection,max_total_bytes=1000)


@pytest.mark.parametrize('limit',[0,-1,True,None,1.5])
def test_explicit_real_byte_limit_required(tmp_path,limit):
    index,_,_=originals(tmp_path)
    with pytest.raises(ValueError):reviewer_inline_evidence(index,['json'],max_total_bytes=limit)


def test_no_partial_file_or_sibling_on_over_limit(tmp_path):
    index,a,b=originals(tmp_path)
    with pytest.raises(ValueError,match='no truncated substitution'):
        reviewer_inline_evidence(index,['json','source'],max_total_bytes=a.stat().st_size+b.stat().st_size-1)
    assert len(reviewer_inline_evidence(index,['json'],max_total_bytes=a.stat().st_size))==1


@pytest.mark.parametrize('change',['selected_hash','unselected_hash','size','missing','duplicate_index'])
def test_original_changed_or_inventory_ambiguous_rejected(tmp_path,change):
    index,a,b=originals(tmp_path)
    if change=='selected_hash':a.write_bytes(b'changed')
    elif change=='unselected_hash':b.write_bytes(b'changed')
    elif change=='size':index[0]['bytes']+=1
    elif change=='missing':a.unlink()
    else:index.append(deepcopy(index[0]))
    with pytest.raises(ValueError):reviewer_inline_evidence(index,['json'],max_total_bytes=1000)


def test_binary_original_not_lossy_decoded(tmp_path):
    p=tmp_path/'opaque.bin';p.write_bytes(b'\xff\x00')
    index=evidence_index({'binary':p})
    with pytest.raises(ValueError,match='UTF-8'):reviewer_inline_evidence(index,['binary'],max_total_bytes=2)


def test_current_r3_selected_originals_inline_without_old_truth_rebinding():
    root=os.environ.get('PHASE35_V2_JUDGE_RUN')
    if root is None:pytest.skip('explicit current I0 public materials not supplied')
    root=Path(root);plan=root/'i0/v2-task-plan-output-r3/task-plan-2aadd0c5c59075f521bd6a6685df97477988fa382b115c2f4ca76aeca7155724'
    result=json.loads((plan/'result.json').read_text());store=root/'i0/source-scene/store/sha256'
    table_ref=result['table_ref'];table_path=store/table_ref['sha256'][:2]/(table_ref['sha256']+'.json')
    table=json.loads(table_path.read_text());task_ref=table['tasks'][0]['task_ref']
    task_path=store/task_ref['sha256'][:2]/(task_ref['sha256']+'.json')
    index=evidence_index({'r3-proposal':plan/'proposal.json','r3-table':table_path,'r3-task':task_path})
    rows=reviewer_inline_evidence(index,['r3-task','r3-table','r3-proposal'],max_total_bytes=sum(r['bytes'] for r in index))
    assert rows[0]['sha256']=='d7aaf86dd9f0498af0560fd009a5c0726df4c0767c93619cdccb01a3346913fe'
    assert len(json.loads(rows[0]['content'])['payload']['predicates'])==5
    assert json.loads(rows[1]['content'])['tasks'][0]['status']=='needs_capability'
    assert json.loads(rows[1]['content'])['semantic_review']=='unverified'
    assert all(r['complete'] and 'reviewed' not in r for r in rows)


def test_compiler_review_request_full_original_and_prepaid_budget(tmp_path):
    from test_judge_composition import OfflineFixture, inputs
    from datafarm.judge.compiler import JudgeCompiler
    import json
    data,candidate,_=inputs()
    provider=OfflineFixture(candidate,data['development_cases'])
    compiler=JudgeCompiler(provider,max_candidates=1)
    task=tmp_path/'original.json'
    task.write_text(json.dumps(data['task']['original'],indent=2)+'\n')
    with pytest.raises(ValueError,match='byte limit'):
        compiler.build(data,tmp_path/'small',{'task':task},reviewer_public_ids=['task'],reviewer_max_bytes=1)
    assert not provider.calls
    compiler.build(data,tmp_path/'ok',{'task':task},reviewer_public_ids=['task'],
                   reviewer_max_bytes=task.stat().st_size)
    author,reviewer=provider.calls
    assert 'public_originals' not in author[1]
    original,=reviewer[1]['public_originals']
    assert original['content']==task.read_text() and original['complete'] and 'path' not in original
