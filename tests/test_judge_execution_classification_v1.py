"""Eight independent synthetic fixture groups: no API, physics or old run data.

Host and generated Judge evidence are separate. Scripted verdicts test protocol,
not model quality, physical acceptance or real deployment authenticity.
"""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path

import pytest
from datafarm.judge.execution_classification import classify_episode
from datafarm.judge.protocol import error_result, result
from datafarm.kernel.io import sha256_file, sha256_json
from datafarm.ir.execution_outcome import classify_bound_classification, classify_result
from test_b_judge_episode import data, contract, seal_fixture


@pytest.fixture
def sample():
    payload = data()
    payload['setup']['control_profile'] = {
        'max_linear_speed_m_s': .15, 'max_angular_speed_rad_s': 1.5,
        'position_tolerance_m': .001, 'orientation_tolerance_rad': .01,
        'max_wall_time_s': 10, 'joint_speed_limits': {'joint': .2}}
    payload['setup']['task_contract_ref'] = {
        'kind':'judge-episode-contract', 'sha256':'c'*64, 'media_type':'application/json'}
    return payload, {'control_profile': deepcopy(payload['setup']['control_profile'])}, contract(payload)


def classify(sample, raw=None, *, trusted=True, images=False, image=None):
    payload, runtime, criteria = sample
    raw = result({'goal': True}) if raw is None else raw
    setup = payload['setup']
    binding = {**{k: deepcopy(setup[k]) for k in
                  ('task_ref','scene_ref','runtime_ref','expert_ref')},
               'episode_ref': {'kind':'episode-ir','sha256':sha256_json(payload),'media_type':'application/json'},
               'contract_ref': deepcopy(setup['task_contract_ref']),
               'raw_result_ref': {'kind':'judge-raw-result','sha256':sha256_json(raw),'media_type':'application/json'},
               'freeze_sha256':'f'*64, 'classifier_sha256':sha256_file(
                   Path(__file__).resolve().parents[1]/'src/datafarm/judge/execution_classification.py'),
               'control_profile_sha256':sha256_json(runtime['control_profile'])}
    sidecar = classify_episode(payload, runtime, criteria, raw, binding,
        capture_verified=trusted, require_images=images, image_review=image)
    assert sidecar['raw_result_sha256'] == sha256_json(raw)
    assert sidecar['source_binding'] == binding and sidecar['evidence']
    consumed = classify_bound_classification(sidecar, expected_sha256=sha256_json(sidecar),
                                            expected_binding=binding)
    assert consumed[0] == sidecar['classification']
    return sidecar


def interrupted(sample, reason, *, status='failed'):
    sample[0]['termination'].update(status=status, reason_code=reason)
    seal_fixture(sample[0])
    raw = error_result('EXECUTION_' + status.upper() + ':' + reason)
    if status == 'aborted': raw['outcome'] = 'aborted'
    return raw


def command_event():
    return {'kind':'command_limit_violation', 'control_step':1,
            'parameter':'linear_speed_m_s','commanded':.16,'frozen_limit':.15,
            'origin':'host_request_validation','raw_request':{'linear_speed_m_s':.16},'unit':'m/s'}


# 1. Complete successful state/action task, preserving raw result and input.
def test_pass_is_source_bound_and_does_not_mutate_raw(sample):
    raw=result({'goal':True}, {'phase':'retreat'}, 'settled')
    before=deepcopy((sample,raw))
    sidecar=classify(sample,raw)
    assert sidecar['classification']==sidecar['task_classification']=='PASS'
    assert sidecar['capture_classification']=='NOT_EVALUATED'
    assert (sample,raw)==before
    assert classify_result(raw)[:2]==('judged',True)


# 2. Grasp failure: observed failed predicate, not a guessed reason string.
def test_grasp_failure_is_fail_not_error(sample):
    from datafarm.judge.execution import run_source
    from datafarm.judge.episode_input import project_episode
    field = sample[2]['conditions'][0]['evidence_fields']
    sample[2]['conditions'] = [{'id': name, 'evidence_fields': field}
                              for name in ('grasp', 'transport')]
    source = "def evaluate(episode, task_contract, scene_metadata):\n    return result({'grasp': episode['state_trace'][-1]['entities']['object.a']['position_m'][2] > 0.1, 'transport': True}, {}, 'GRASP_FAILED')"
    raw = run_source(source, project_episode(sample[0]), sample[2], {})
    assert raw['predicate_results'] == {'grasp': False, 'transport': True}
    sidecar=classify(sample,raw)
    assert sidecar['classification']=='FAIL' and sidecar['reason_code']=='GRASP_FAILED'
    assert raw['outcome']=='failure' and raw['success'] is False


# 3. Transport failure, including unknown later goal with established command violation.
@pytest.mark.parametrize('mode',['task','command','partial-command','raw-claim'])
def test_transport_failure_requires_independent_evidence(sample,mode):
    if mode=='task':
        from datafarm.judge.execution import run_source
        from datafarm.judge.episode_input import project_episode
        field = sample[2]['conditions'][0]['evidence_fields']
        sample[2]['conditions'] = [{'id': name, 'evidence_fields': field}
                                  for name in ('grasp', 'transport')]
        source = "def evaluate(episode, task_contract, scene_metadata):\n    return result({'grasp': True, 'transport': episode['state_trace'][-1]['entities']['object.a']['position_m'][0] > 0.1}, {}, 'TRANSPORT_FAILED')"
        raw = run_source(source, project_episode(sample[0]), sample[2], {})
        assert raw['predicate_results'] == {'grasp': True, 'transport': False}
    else:
        raw=interrupted(sample,'INVALID_ARGUMENT')
        sample[0]['events'].append(command_event())
        if mode=='partial-command':
            sample[0]['state_trace'].pop();sample[0]['contacts'].pop()
            sample[0]['termination']['trace_complete']=False
            seal_fixture(sample[0])
        if mode=='raw-claim':
            raw=result({'goal':True})
    sidecar=classify(sample,raw)
    assert sidecar['classification']=='FAIL'
    if mode!='task':
        assert sidecar['reason_code']=='HOST_COMMAND_LIMIT_VIOLATION'
        assert sidecar['evidence'][-1]['location']==['payload','events',0]


# 4. Internal controller fault, including native independent predictor rejection.
@pytest.mark.parametrize('reason',['CONTROL_ERROR','SIMULATION_ERROR','CONTROL_SPEED_UNACHIEVABLE',
                                   'CONTROL_POSITION_UNACHIEVABLE','CONTROL_PREDICTION_NUMERICAL_ERROR'])
def test_controller_error_is_error_not_strategy_failure(sample,reason):
    raw=interrupted(sample,reason,status='error')
    if reason in ('CONTROL_SPEED_UNACHIEVABLE','CONTROL_POSITION_UNACHIEVABLE',
                  'CONTROL_PREDICTION_NUMERICAL_ERROR'):
        sample[0]['events'].append({'kind':'control_prediction_rejected','control_step':1,
            'cause':'controller_dynamic_response','trials':[{'acceptable':False}],
            'rejection_causes': ['POSITION_UNSAFE'] if reason=='CONTROL_POSITION_UNACHIEVABLE'
                else ['NONFINITE_STATE'] if reason=='CONTROL_PREDICTION_NUMERICAL_ERROR' else []})
    sidecar=classify(sample,raw)
    assert sidecar['classification']=='ERROR' and raw['success'] is None
    assert classify(sample,raw,trusted=False)['classification']=='INVALID'
    if reason in ('CONTROL_SPEED_UNACHIEVABLE','CONTROL_POSITION_UNACHIEVABLE',
                  'CONTROL_PREDICTION_NUMERICAL_ERROR'):
        original = deepcopy(sample[0]['events'][0])
        for bad in ({**original, 'control_step':0}, {**original, 'trials':[None]},
                    {**original, 'trials':[]}, {**original, 'trials':[{'acceptable':True}]}):
            sample[0]['events'][0] = bad
            assert classify(sample,raw)['classification']=='INVALID'
        sample[0]['events'][0] = original
        wrong_reason = {**raw, 'reason_code':'EXECUTION_ERROR:CONTROL_ERROR'}
        assert classify(sample,wrong_reason)['classification']=='INVALID'
        sample[0]['events'][0]['cause'] = 'untrusted_guess'
        assert classify(sample,raw)['classification']=='INVALID'
        sample[0]['events'] = []
        assert classify(sample,raw)['classification']=='INVALID'  # code alone is not authority


# 5. Interruption / opaque SPEED_LIMIT cannot be classified by the legacy whitelist.
@pytest.mark.parametrize('reason',['SPEED_LIMIT','EXPERT_EXCEPTION','CANCELLED','LOCAL_IK_NONCONVERGENCE'])
def test_interruption_without_discriminating_evidence_is_invalid(sample,reason):
    raw=interrupted(sample,reason,status='aborted' if reason=='CANCELLED' else 'failed')
    sample[0]['termination']['trace_complete']=False
    sample[0]['state_trace'].pop();sample[0]['contacts'].pop()
    seal_fixture(sample[0])
    sidecar=classify(sample,raw)
    assert sidecar['classification']=='INVALID' and raw['success'] is None
    if reason=='SPEED_LIMIT':
        assert classify_result(raw)[:2]==('expert_error',False)  # unchanged old path
        sample[0]['events'].append({'kind':'measured_speed_limit','control_step':1,
            'component':'tcp_displacement','linear_speed_m_s':.04,'linear_limit_m_s':.07,
            'angular_speed_rad_s':.77,'angular_limit_rad_s':.7})
        assert classify(sample,raw)['classification']=='ERROR'  # not host-command overspeed
    assert classify(sample,result({'goal':True}))['classification']=='INVALID'


# 6. Image missing is a delivery gap, not a physical failure or fabricated image pass.
@pytest.mark.parametrize('scope',['state','missing','bad-digest','wrong-episode','pass','fail'])
def test_image_missing_and_alignment_have_separate_source_bound_scope(sample,scope):
    if scope=='state':
        assert classify(sample)['classification']=='PASS'
        return
    first=classify(sample)
    review={'schema':'datafarm.judge-image-alignment-review/1',
            'episode_ref':first['source_binding']['episode_ref'],
            'checks':{'full_coverage':scope!='fail','aligned':True,'source_bound':True},
            'verdict':'FAIL' if scope=='fail' else 'PASS','reason_code':'independent_fixture'}
    if scope=='wrong-episode':review['episode_ref']={**review['episode_ref'],'sha256':'0'*64}
    image={'reference':{'kind':'judge-image-alignment-review','sha256':sha256_json(review),
                       'media_type':'application/json'},'review':review}
    if scope=='bad-digest':image['reference']['sha256']='0'*64
    sidecar=classify(sample,images=True,image=None if scope=='missing' else image)
    assert sidecar['task_classification']=='PASS'
    assert sidecar['classification']==('PASS' if scope=='pass' else 'FAIL' if scope=='fail' else 'INVALID')


# 7. State/action or source mismatch, missing measurement, forged limit are INVALID.
@pytest.mark.parametrize('fault',['clock','tail','scene','null-goal','bad-limit','bad-unit',
                                 'bad-request','no-authority','raw-version','raw-predicates'])
def test_state_action_mismatch_and_forged_evidence_are_invalid(sample,fault):
    raw=result({'goal':True})
    if fault=='clock':sample[0]['actions'][0]['control_step']=4
    elif fault=='tail':sample[0]['state_trace'].pop();sample[0]['contacts'].pop()
    elif fault=='scene':sample[2]['source_binding']['scene_ref']['sha256']='0'*64
    elif fault=='null-goal':raw=result({'goal':None})
    elif fault=='raw-version':raw['schema_version']='cap-self-check/1'
    elif fault=='raw-predicates':raw['predicate_results']={'unbound':True}
    else:
        sample[0]['events'].append(command_event())
        raw=interrupted(sample,'INVALID_ARGUMENT')
        if fault=='bad-limit':sample[0]['events'][0]['frozen_limit']=.14
        if fault=='bad-unit':sample[0]['events'][0]['unit']='rad/s'
        if fault=='bad-request':sample[0]['events'][0]['raw_request']['linear_speed_m_s']=.01
    sidecar=classify(sample,raw,trusted=fault!='no-authority')
    assert sidecar['classification']=='INVALID'


# 8. Fresh fixture freeze, exact refs, explicit consumer, no rewriting legacy/raw.
def test_new_freeze_and_explicit_consumer_integrity(tmp_path,monkeypatch,sample):
    from test_b_judge_episode import test_one_freeze_binding_and_evaluation as build_fixture
    from datafarm.judge.contract_binding import (evaluate_episode,
        _verify_classification_dependencies, _classification_capture_verified)
    runtime={'backend':'mujoco_native','version':'3.12.0','physics_dt_s':1/960,
             'substeps':8,'control_dt_s':1/120,'control_profile':{'dt_s':1/120},'solver':{}}
    store,episode,authority,bundle,anchor=build_fixture(tmp_path,monkeypatch,None,None,runtime_config=runtime)
    from datafarm.kernel.artifacts import ArtifactRef
    before=store.load_bytes(ArtifactRef.from_dict(episode))
    old,_=evaluate_episode(store,episode,authority,bundle,anchor,allow_fixture=True)
    assert 'classification_ref' not in old
    new,ref=evaluate_episode(store,episode,authority,bundle,anchor,allow_fixture=True,classification=True)
    assert new['result']==old['result'] and store.load(ref)==new
    sidecar=store.load(ArtifactRef.from_dict(new['classification_ref']))
    assert sidecar['classification']=='PASS' and sidecar['capture_verified'] is False
    assert before==store.load_bytes(ArtifactRef.from_dict(episode))
    missing_image,_=evaluate_episode(store,episode,authority,bundle,anchor,
        allow_fixture=True,classification=True,require_images=True)
    assert store.load(ArtifactRef.from_dict(missing_image['classification_ref']))['classification']=='INVALID'
    document=store.document(ArtifactRef.from_dict(episode))
    mismatched=deepcopy(document.payload)
    mismatched['actions'][0]['control_step']=3
    mismatch_ref=store.put_document(replace(document,payload=mismatched)).to_dict()
    invalid,_=evaluate_episode(store,mismatch_ref,authority,bundle,anchor,
                             allow_fixture=True,classification=True)
    assert invalid['result']['outcome']=='error' and invalid['result']['success'] is None
    assert store.load(ArtifactRef.from_dict(invalid['classification_ref']))['classification']=='INVALID'
    assert before==store.load_bytes(ArtifactRef.from_dict(episode))
    _verify_classification_dependencies(bundle)
    raw=interrupted(sample,'SPEED_LIMIT')
    sc=classify(sample,raw)
    assert classify_bound_classification(sc,expected_sha256='0'*64,
                                        expected_binding=sc['source_binding'])[0]=='INVALID'
    changed=deepcopy(sc);changed['classification']='PASS'
    assert classify_bound_classification(changed,expected_sha256=sha256_json(sc),
                                        expected_binding=sc['source_binding'])[0]=='INVALID'
    wrong=deepcopy(sc['source_binding']);wrong['freeze_sha256']='0'*64
    assert classify_bound_classification(sc,expected_sha256=sha256_json(sc),expected_binding=wrong)[0]=='INVALID'
    pins={}
    for module,relative in {
        'datafarm.entry.native_scene_rollout':'entry/native_scene_rollout.py',
        'datafarm.adapters.sim.mujoco_runtime':'adapters/sim/mujoco_runtime.py',
        'datafarm.simulation.tcp_control':'simulation/tcp_control.py',
        'datafarm.entry.scene_job':'entry/scene_job.py',
        'datafarm.adapters.agent_harness.scene_execution':'adapters/agent_harness/scene_execution.py',
        'datafarm.adapters.agent_harness.scene_worker':'adapters/agent_harness/scene_worker.py',
        'datafarm.expert.episode':'expert/episode.py'}.items():
        pins[module]=sha256_file(Path(__file__).resolve().parents[1]/'src/datafarm'/relative)
    sample[0]['setup']['source_sha256']=pins
    assert _classification_capture_verified(sample[0],bundle)
    failed_payload=deepcopy(document.payload)
    failed_payload['setup']['source_sha256']=deepcopy(pins)
    failed_payload['termination'].update(status='error',reason_code='CONTROL_SPEED_UNACHIEVABLE')
    failed_payload['events'].append({'kind':'control_prediction_rejected',
        'control_step':len(failed_payload['actions']),'cause':'controller_dynamic_response',
        'trials':[{'acceptable':False}]})
    seal_fixture(failed_payload)
    failed_ref=store.put_document(replace(document,payload=failed_payload)).to_dict()
    failed_receipt,_=evaluate_episode(store,failed_ref,authority,bundle,anchor,
        allow_fixture=True,classification=True)
    failed_sidecar=store.load(ArtifactRef.from_dict(failed_receipt['classification_ref']))
    assert failed_sidecar['classification']=='ERROR' and failed_sidecar['capture_verified'] is True
    assert failed_sidecar['source_binding']['episode_ref']==failed_ref
    assert failed_sidecar['evidence'][-1]['location']==['payload','events',0]
    assert failed_receipt['result']['outcome']=='error' and failed_receipt['result']['success'] is None
    failed_payload['setup']['source_sha256']['datafarm.simulation.tcp_control']='0'*64
    untrusted_ref=store.put_document(replace(document,payload=failed_payload)).to_dict()
    untrusted_receipt,_=evaluate_episode(store,untrusted_ref,authority,bundle,anchor,
        allow_fixture=True,classification=True)
    untrusted_sidecar=store.load(ArtifactRef.from_dict(untrusted_receipt['classification_ref']))
    assert untrusted_sidecar['classification']=='INVALID' and untrusted_sidecar['capture_verified'] is False
    pins['datafarm.simulation.tcp_control']='0'*64
    assert not _classification_capture_verified(sample[0],bundle)
    old_bundle=tmp_path/'old-freeze';old_bundle.mkdir()
    (old_bundle/'freeze.json').write_text(json.dumps({'manifest':{'entries':{}}}),encoding='utf-8')
    with pytest.raises(ValueError,match='new source-pinned freeze'):
        _verify_classification_dependencies(old_bundle)
    with pytest.raises(ValueError,match='requires explicit sidecar mode'):
        evaluate_episode(store,episode,authority,bundle,anchor,allow_fixture=True,require_images=True)


# CLI-only compatibility fixtures. The evaluator is stubbed so these cannot
# invoke API/physics or alter a runtime-dependent freeze during concurrent work.
@pytest.mark.parametrize('outcome', ['success', 'failure', 'error', 'aborted'])
@pytest.mark.parametrize('opt_in', [False, True])
@pytest.mark.parametrize('wrapped', [False, True])
def test_cli_opt_in_preserves_all_raw_keys(tmp_path, monkeypatch, outcome, opt_in, wrapped):
    from datafarm.entry.judge_cli import main
    from datafarm.kernel.artifacts import ArtifactRef
    import datafarm.judge.contract_binding as glue
    episode = {'kind':'episode-ir','sha256':'e'*64,'media_type':'application/json'}
    authority = {'kind':'judge-episode-contract','sha256':'c'*64,'media_type':'application/json'}
    receipt_ref = ArtifactRef(kind='judge-episode-receipt',sha256='a'*64)
    sidecar_ref = {'kind':'judge-execution-classification','sha256':'b'*64,'media_type':'application/json'}
    raw = result({'goal':outcome=='success'}, {'untouched':[1, 2]}, 'original_reason')
    if outcome in ('error', 'aborted'):
        raw = error_result('EXECUTION_ERROR:CONTROL_ERROR')
        raw['outcome'] = outcome
    raw['additional_raw_key'] = {'must_be_preserved':True}
    before = deepcopy(raw)
    calls = []
    def evaluate(store, ep, contract_ref, bundle, anchor, **options):
        assert ep == episode and contract_ref == authority and anchor == 'f'*64
        calls.append(options)
        receipt = {'result':raw}
        if options.get('classification'):
            receipt['classification_ref'] = sidecar_ref
        return receipt, receipt_ref
    monkeypatch.setattr(glue, 'evaluate_episode', evaluate)
    ep_file, authority_file, output = (tmp_path/n for n in ('episode.json','contract.json','verdict.json'))
    ep_file.write_text(json.dumps({'episode_ref':episode} if wrapped else episode),encoding='utf-8')
    authority_file.write_text(json.dumps(authority),encoding='utf-8')
    args = ['evaluate-recorded','--store',str(tmp_path/'store'), '--bundle',str(tmp_path/'unused'),
            '--freeze-sha256','f'*64,'--episode-ref',str(ep_file),
            '--contract-ref',str(authority_file),'--output',str(output)]
    if opt_in: args.append('--classify-execution')
    assert main(args) == 0
    saved = json.loads(output.read_bytes())
    assert {k:saved[k] for k in raw} == before and raw == before
    assert set(saved) == set(raw) | {'receipt_ref','episode_ref'} | ({'classification_ref'} if opt_in else set())
    assert saved['receipt_ref'] == receipt_ref.to_dict() and saved['episode_ref'] == episode
    assert calls == ([{'classification':True}] if opt_in else [{}])
    assert 'schema' not in saved and 'classification' not in saved
    if opt_in: assert saved['classification_ref'] == sidecar_ref
    # Retrying the same output is rejected before another evaluator invocation.
    with pytest.raises(SystemExit) as exc: main(args)
    assert exc.value.code == 2 and len(calls) == 1
    assert json.loads(output.read_bytes()) == saved


@pytest.mark.parametrize('fault',['missing','wrong-kind','wrong-digest','evaluation-error'])
def test_cli_opt_in_missing_or_invalid_sidecar_fails_closed(tmp_path, monkeypatch, fault):
    from datafarm.entry.judge_cli import main
    from datafarm.kernel.artifacts import ArtifactRef
    import datafarm.judge.contract_binding as glue
    episode = {'kind':'episode-ir','sha256':'e'*64,'media_type':'application/json'}
    authority = {'kind':'judge-episode-contract','sha256':'c'*64,'media_type':'application/json'}
    def evaluate(*args, **kwargs):
        assert kwargs == {'classification':True}
        if fault == 'evaluation-error': raise ValueError('Frozen judge dependency changed')
        receipt = {'result':error_result('original_error')}
        if fault != 'missing':
            receipt['classification_ref'] = {'kind':'judge-execution-classification',
                                            'sha256':'b'*64,'media_type':'application/json'}
            if fault == 'wrong-kind': receipt['classification_ref']['kind']='judge-result'
            if fault == 'wrong-digest': receipt['classification_ref']['sha256']='not-a-digest'
        return receipt, ArtifactRef(kind='judge-episode-receipt',sha256='a'*64)
    monkeypatch.setattr(glue, 'evaluate_episode', evaluate)
    ep_file, authority_file, output = (tmp_path/n for n in ('episode.json','contract.json','verdict.json'))
    ep_file.write_text(json.dumps(episode),encoding='utf-8')
    authority_file.write_text(json.dumps(authority),encoding='utf-8')
    with pytest.raises(SystemExit) as exc:
        main(['evaluate-recorded','--store',str(tmp_path/'store'), '--bundle',str(tmp_path/'unused'),
              '--freeze-sha256','f'*64,'--episode-ref',str(ep_file),'--contract-ref',str(authority_file),
              '--output',str(output),'--classify-execution'])
    assert exc.value.code == 2 and not output.exists()


def test_cli_classification_flag_is_only_for_recorded_entry(tmp_path):
    from datafarm.entry.judge_cli import main
    with pytest.raises(SystemExit) as exc:
        main(['evaluate','--bundle',str(tmp_path/'unused'),'--freeze-sha256','f'*64,
              '--episode',str(tmp_path/'unused.json'),'--output',str(tmp_path/'out.json'),
              '--classify-execution'])
    assert exc.value.code == 2 and not (tmp_path/'out.json').exists()


@pytest.mark.parametrize('with_measurements', [False, True])
def test_projection_verifies_event_then_keeps_exact_judge_termination(with_measurements):
    from datafarm.judge.episode_input import project_episode, validate_input
    from datafarm.kernel.episode_measurements import bind_measurements
    from test_episode_measurements_v1 import capture
    payload=data()
    if with_measurements:
        payload['episode_measurements']=bind_measurements(payload,capture())
    original=deepcopy(payload)
    projected=project_episode(payload)
    assert set(projected['termination']) == {'status','reason_code','trace_complete'}
    assert projected['source_termination_event'] == original['termination']['event']
    validate_input(projected,contract(payload))
    assert payload==original
    if with_measurements:
        assert projected['episode_measurements'] == payload['episode_measurements']
        broken=deepcopy(projected)
        del broken['source_termination_event']
        with pytest.raises(ValueError):validate_input(broken,contract(payload))
    # Raw seal tampering is rejected, not normalized during projection.
    payload['state_trace'][-1]['entities']['object.a']['position_m'][0]=1
    with pytest.raises(ValueError,match='terminal event|measurement Episode digest'):project_episode(payload)
    broken=deepcopy(projected);broken['source_termination_event']['event_id']='0'*64
    with pytest.raises(ValueError,match='terminal event'):validate_input(broken,contract(original))


@pytest.mark.parametrize('relative', ['render/terminal_capture.py', 'render/native_online_capture.py', 'ir/common.py'])
def test_terminal_semantic_dependency_drift_rejects_new_freeze(tmp_path, monkeypatch, relative):
    from datafarm.judge.compiler import runtime_dependencies, verify_bundle
    from datafarm.expert.manifest import build_manifest
    package = Path(__file__).resolve().parents[1]/'src/datafarm'
    dependency = package/relative
    assert dependency.resolve() in [p.resolve() for p in runtime_dependencies()]
    # Copy only to a temporary software bundle; never edit live runtime source.
    snapshot = tmp_path/'dependency.py'
    snapshot.write_bytes(dependency.read_bytes())
    manifest = build_manifest([str(snapshot)])
    bundle = tmp_path/'new-fixture-freeze';bundle.mkdir()
    freeze = {'schema_version':'judge-freeze/1','ready_for_cap':False,'manifest':manifest}
    (bundle/'freeze.json').write_text(json.dumps(freeze),encoding='utf-8')
    anchor = sha256_file(bundle/'freeze.json')
    snapshot.write_bytes(snapshot.read_bytes()+b'\n# intentional fixture drift\n')
    with pytest.raises(ValueError,match='Frozen judge dependency changed'):
        verify_bundle(bundle,anchor,allow_fixture=True)
