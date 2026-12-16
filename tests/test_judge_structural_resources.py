"""Structural resource regression: CPU fixtures, not physical acceptance."""
import json
import os
import sys
import time

import pytest

from datafarm.judge import execution, worker, episode_input
from test_b_judge_episode import data, contract, seal_fixture

SOURCE = "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'measured')"


def test_validation_borrows_tree_without_full_bytes(monkeypatch):
    raw = data()
    value = episode_input.project_episode(raw)
    def refuse(*args):
        raise AssertionError("full copy/canonical bytes")
    # Observation spec is small and independently validated; only full Episode
    # serialization is forbidden, not the small contract guard.
    original = episode_input.canonical_json_bytes
    monkeypatch.setattr(episode_input, 'canonical_json_bytes',
                        lambda v: refuse() if v is value else original(v))
    monkeypatch.setattr(episode_input, 'deepcopy', lambda v: refuse() if v is value else v)
    assert episode_input.validate_input(value, contract(raw)) is value


def test_borrowed_projection_keeps_all_fields():
    raw = data()
    value = episode_input.project_episode(raw, detach=False)
    assert value['state_trace'] is raw['state_trace']
    assert value['actions'] is raw['actions']
    assert value == episode_input.project_episode(raw)


def test_reference_path_without_expansion(monkeypatch):
    catalog = {'a': {'vertices': [[1, 2, 3]]}}
    value = {'episode_measurements': {'shapes': [{'$geometry_ref': 'a'}]}}
    monkeypatch.setattr(episode_input, 'logical_episode_view',
                        lambda v: pytest.fail('expanded tree'))
    assert episode_input.path_exists(value, json.dumps(['episode_measurements', 'shapes', 'vertices']),
                                     geometry_catalog=catalog)
    assert not episode_input.path_exists(value, json.dumps(['episode_measurements', 'shapes', 'missing']),
                                         geometry_catalog=catalog)
    assert not episode_input.path_exists(value, json.dumps(['episode_measurements', 'shapes', 'vertices']),
                                         geometry_catalog={})


def test_real_worker_diagnostics_and_unchanged_result():
    raw = data()
    value = execution.run_source(SOURCE, episode_input.project_episode(raw), contract(raw), {},
                                 diagnose_resources=True)
    assert value['outcome'] == 'success', value
    metrics = value['metrics']['resource_diagnostics']
    assert metrics['processing_stage'] == 'complete'
    for key in ('ingest_cpu_time', 'ingest_wall_time', 'judge_cpu_time', 'judge_wall_time',
                'total_wall_time', 'json_parse_cpu_time', 'validation_cpu_time'):
        assert metrics[key] >= 0
    assert metrics['peak_rss'] > 0


def test_unknown_sigkill_does_not_claim_oom(monkeypatch):
    raw = data()
    raw['termination'].update(status='timeout', reason_code='LOCAL_IK_NONCONVERGENCE')
    seal_fixture(raw)
    monkeypatch.setattr(execution.subprocess, 'run', lambda *a, **kw:
                        type('Process', (), {'returncode': -9, 'stdout': b''})())
    value = execution.run_source(SOURCE, episode_input.project_episode(raw), contract(raw), {},
                                 diagnose_execution=True)
    assert value['reason_code'] == 'EXECUTION_TIMEOUT:LOCAL_IK_NONCONVERGENCE'
    assert value['metrics']['execution_diagnostics']['resource_diagnostics']['termination_cause'] == 'UNKNOWN'


@pytest.mark.skipif(sys.platform != 'linux', reason='Linux fork/COW isolation')
def test_fork_cpu_budget_starts_after_ingestion():
    # Consume more CPU than the Judge budget before fork. A child has a fresh
    # rusage clock and must still evaluate successfully (no pickle transport).
    begin = time.process_time()
    while time.process_time() - begin < 1.1:
        pass
    raw = data()
    payload = {'source': SOURCE, 'episode': episode_input.project_episode(raw),
               'contract': contract(raw), 'scene': {}, 'timeout_s': 0.5, 'memory_mb': 512}
    value, metrics = worker._isolated_judge(payload)
    assert value['success'], metrics
    assert metrics['isolation'] == 'linux-fork-cow'
    assert metrics['judge_cpu_time'] < 0.5


@pytest.mark.skipif(sys.platform != 'linux', reason='Linux signal accounting')
def test_fork_busy_judge_reports_cpu_signal(monkeypatch):
    # A loaded CI worker can receive less than one CPU second within the normal
    # two-second wall guard. Isolate the CPU signal test with a larger wall
    # window while installing the same real one-second RLIMIT_CPU in the child.
    # Wall-time supervision has its own regression; production limits unchanged.
    original_limits = worker.resource_limits
    monkeypatch.setattr(worker, 'resource_limits',
                        lambda memory_mb, timeout_s: original_limits(memory_mb, 1))
    payload = {'source': 'def evaluate(episode, task_contract, scene_metadata):\n    while True:\n        pass',
               'episode': {}, 'contract': {}, 'scene': {}, 'timeout_s': 10, 'memory_mb': 512}
    value, metrics = worker._isolated_judge(payload)
    assert value is None
    assert metrics['termination_cause'] == 'RLIMIT_CPU_SIGXCPU'
    assert metrics['judge_cpu_time'] >= 0.9

def test_binary_descriptor_path_never_expands_or_claims_world(monkeypatch):
    from datafarm.kernel import measurement_geometry_codec as codec
    seen = []
    monkeypatch.setattr(codec, 'validate_binary_geometry_metadata',
                        lambda *args, **kw: seen.append(kw) or {'binary_verified': False})
    from datafarm.kernel import episode_measurements
    monkeypatch.setattr(episode_measurements, 'validate_sample_clock',
                        lambda value, count, dt: seen.append({'action_count': count}))
    monkeypatch.setattr(codec, '_prepare', lambda *args, **kw: pytest.fail('old codec'))
    value = {'actions': [{}], 'control_dt_s': .1,
             'episode_measurements': {'geometry_catalog': {'schema': codec.BINARY_GEOMETRY_SCHEMA,
                                                          'entries': {'g': {'geometry_hash': 'hash'}}},
                                      'geometry_transforms': [], 'configured_substeps': 1,
                                      'coverage': 'complete'}}
    assert episode_input.path_exists(value, json.dumps(['episode_measurements', 'geometry_catalog',
                                                       'entries', 'g', 'geometry_hash']))
    assert seen[0]['action_count'] == 1
    assert not episode_input.path_exists(value, json.dumps(['episode_measurements', 'vertices_world_m']))


def test_encoding_budget_error_preserves_recorded_ik_failure(monkeypatch):
    raw = data()
    raw['termination'].update(status='timeout', reason_code='LOCAL_IK_NONCONVERGENCE')
    seal_fixture(raw)
    def fail(*args):
        raise execution.JudgeError('INPUT_ENCODING_CPU_TIME_EXCEEDED')
    monkeypatch.setattr(execution, '_spool_payload', fail)
    value = execution.run_source(SOURCE, episode_input.project_episode(raw), contract(raw), {})
    assert value['reason_code'] == 'EXECUTION_TIMEOUT:LOCAL_IK_NONCONVERGENCE'
    assert value['metrics']['execution_diagnostics']['availability'] == 'unavailable'

@pytest.mark.skipif(sys.platform != 'linux', reason='Linux pipe supervision')
def test_fork_eof_does_not_block_wait(monkeypatch):
    def close_output_and_sleep(payload):
        # Reproduce a child closing its result channel but remaining alive.
        for fd in range(3, 256):
            try:
                os.close(fd)
            except OSError:
                pass
        time.sleep(10)
    monkeypatch.setattr(worker, '_evaluate', close_output_and_sleep)
    begin = time.monotonic()
    value, metrics = worker._isolated_judge({'timeout_s': .1, 'memory_mb': 512})
    assert value is None
    assert metrics['termination_cause'] == 'JUDGE_WALL_TIME_EXCEEDED'
    assert time.monotonic() - begin < 3
    assert metrics['reaped']


@pytest.mark.skipif(sys.platform != 'linux', reason='Linux bounded result pipe')
def test_fork_large_result_has_bounded_exit():
    # A fresh interpreter excludes pytest/NumPy collection VMS. Exercise the
    # actual pipe cap with the unchanged 512 MiB budget, not a larger allowance.
    import subprocess
    import textwrap
    from pathlib import Path
    script = textwrap.dedent(r"""
        import json, sys
        sys.path.insert(0, sys.argv[1])
        from datafarm.judge import worker
        worker._evaluate = lambda payload: {'huge': list(range(400000))}
        value, metrics = worker._isolated_judge({'timeout_s': 5, 'memory_mb': 512})
        assert value is None, metrics
        assert metrics['exit_code'] == 126, metrics
        assert metrics['termination_cause'] == 'JUDGE_OUTPUT_LIMIT_EXCEEDED', metrics
        assert metrics['reaped'], metrics
        print(json.dumps(metrics))
    """)
    completed = subprocess.run([sys.executable, '-I', '-S', '-B', '-c', script,
                               str(Path(worker.__file__).resolve().parents[2])],
                              capture_output=True, text=True, timeout=15)
    assert completed.returncode == 0, completed.stdout + completed.stderr
    metrics = json.loads(completed.stdout)
    assert metrics['exit_code'] == 126
    assert metrics['termination_cause'] == 'JUDGE_OUTPUT_LIMIT_EXCEEDED'


def test_freeze_pins_resource_implementation():
    from datafarm.judge.compiler import runtime_dependencies
    paths = {p.resolve() for p in runtime_dependencies()}
    for name in ('worker.py', 'execution.py', 'episode_input.py', 'protocol.py'):
        assert (worker.Path(worker.__file__).parent / name).resolve() in paths


def test_judge_phase_has_no_episode_validation(monkeypatch):
    # Ingest validates/prepares. Judge phase executes only the audited program.
    import datafarm.judge.protocol as protocol
    monkeypatch.setattr(protocol, 'validate_episode', lambda *a: pytest.fail('judge validates input again'))
    assert worker._evaluate({'source': SOURCE, 'episode': {}, 'contract': {}, 'scene': {}})['success']

def test_current_partial_measurement_paths_are_unavailable():
    from datafarm.kernel.episode_measurements import PROFILE
    value = {'episode_measurements': {'profile': PROFILE, 'coverage': 'partial',
                                      'geometry_catalog': {'schema': 'binary-geometry-catalog/2',
                                                           'entries': {'g': {'geometry_hash': 'hash'}}}}}
    assert not episode_input.path_exists(value, json.dumps(['episode_measurements', 'geometry_catalog',
                                                           'entries', 'g', 'geometry_hash']),
                                         geometry_catalog={})

def test_partial_measurement_parent_field_itself_is_unavailable():
    from datafarm.kernel.episode_measurements import PROFILE
    value = {'episode_measurements': {'profile': PROFILE, 'coverage': 'partial'}}
    assert not episode_input.path_exists(value, json.dumps(['episode_measurements']), geometry_catalog={})

def test_host_resolves_only_explicit_geometry_without_mutation(monkeypatch):
    from datafarm.kernel import measurement_geometry_codec as codec
    seen = []
    def resolve(store, catalog, transforms, gid, **kwargs):
        seen.append((gid, kwargs))
        return {'geometry_id': gid, 'vertices_world_m': [[1., 2., 3.]], 'expanded_bytes': 8}
    monkeypatch.setattr(codec, 'resolve_binary_geometry_stream_world', resolve)
    value = {'actions': [{}], 'control_dt_s': .1, 'episode_measurements': {
        'geometry_catalog': {'schema': codec.BINARY_GEOMETRY_SCHEMA, 'entries': {}},
        'geometry_transforms': [], 'configured_substeps': 1, 'coverage': 'complete'}}
    before = json.dumps(value)
    requested = [{'geometry_id': 'selected', 'control_step': 0, 'substep_index': 0}]
    output = episode_input.resolve_requested_geometry(object(), value, requested,
                                                      limits={'max_expanded_bytes': 16})
    assert len(output) == 1 and seen[0][0] == 'selected'
    assert seen[0][1]['limits']['max_expanded_bytes'] == 16
    assert json.dumps(value) == before
    with pytest.raises(ValueError, match='duplicate'):
        episode_input.resolve_requested_geometry(object(), value, requested * 2,
                                                 limits={'max_expanded_bytes': 16})

def test_namespace_v1_mount_root_mapping():
    membership = '5:memory:/kubepods/burstable/pod/ctr\n4:cpu,cpuacct:/kubepods/burstable/pod/ctr\n'
    mounts = ('40 31 0:35 /kubepods/burstable/pod/ctr /sys/fs/cgroup/memory rw - cgroup cgroup rw,memory\n'
              '41 31 0:36 /kubepods/burstable/pod /sys/fs/cgroup/cpu rw - cgroup cgroup rw,cpu,cpuacct\n')
    result = worker._cgroup_mounts(membership, mounts)
    assert result[0]['path'] == '/sys/fs/cgroup/memory'
    assert result[1]['path'] == '/sys/fs/cgroup/cpu/ctr'
    assert result[0]['membership'] == '/kubepods/burstable/pod/ctr'


def test_namespace_v2_mapping_and_unmatched_no_fallback():
    mounts = '40 31 0:35 /tenant/container /sys/fs/cgroup rw - cgroup2 cgroup rw\n'
    result = worker._cgroup_mounts('0::/tenant/container/job\n', mounts)
    assert result[0]['path'] == '/sys/fs/cgroup/job'
    assert result[0]['controllers'] == ('unified',)
    assert worker._cgroup_mounts('0::/another/container\n', mounts) == []


def test_cgroup_unreadable_is_unknown(monkeypatch):
    monkeypatch.setattr(worker.sys, 'platform', 'linux')
    def read(path):
        if str(path).replace('\\', '/') == '/proc/self/cgroup':
            return '5:memory:/kubepods/pod/ctr\n'
        if str(path).replace('\\', '/') == '/proc/self/mountinfo':
            return '40 31 0:35 /kubepods/pod/ctr /sys/fs/cgroup/memory rw - cgroup cgroup rw,memory\n'
        raise FileNotFoundError(str(path))
    monkeypatch.setattr(worker.Path, 'read_text', read)
    result = worker._cgroup_snapshot()
    assert result['availability'] == 'unknown'
    assert result['mounts'][0]['path'] == '/sys/fs/cgroup/memory'
    assert result['mounts'][0]['availability'] == 'unknown'

def derived_fixture(tmp_path):
    from datafarm.judge.protocol import sha
    from datafarm.kernel import measurement_geometry_codec as codec
    from datafarm.kernel.store import ArtifactStore
    import numpy as np
    store = ArtifactStore(tmp_path / 'derived-store')
    entry = codec.publish_binary_geometry(store, geometry_source='cooked_geometry',
        source_identity={'geom_index': 0}, shape_type='mesh',
        vertices_local=np.array([[1.,2.,3.]]), local_transform=np.eye(4))
    gid=entry['geometry_id']; catalog={'schema':codec.BINARY_GEOMETRY_SCHEMA,'entries':{gid:entry}}
    rows=[{'control_step':0,'substep_index':0,'time_s':.1,'shapes':[{
        'geometry_id':gid,'body_pose':np.eye(4).tolist(),'shape_transform':np.eye(4).tolist(),
        'source_mapping':entry['source_identity']}]}]
    stream=codec.publish_binary_transform_stream(store,catalog,rows,action_count=1,substeps=1,control_dt_s=.1)
    episode = {'actions': [{}], 'control_dt_s': .1, 'episode_measurements_sha256': 'a'*64,
               'episode_measurements': {'configured_substeps': 1,'coverage':'complete',
                   'geometry_catalog':catalog,'geometry_transforms':stream}}
    body = {'schema_version':'judge-derived-geometry/1', 'episode_sha256':sha(episode),
            'measurement_sha256':'a'*64,
            'requests':[{'geometry_id':gid,'control_step':0,'substep_index':0}],
            'records':[{'geometry_id':gid,'control_step':0,'substep_index':0,'time_s':.1,
                        'geometry_hash':entry['geometry_hash'],'geometry_source':'cooked_geometry','vertices_world_m':[[1.,2.,3.]]}]}
    return episode, {**body,'receipt_sha256':sha(body)}


def test_derived_receipt_numeric_access_and_tamper_rejection(tmp_path):
    from datafarm.judge.protocol import sha
    episode, receipt = derived_fixture(tmp_path)
    assert episode_input.validate_geometry_receipt(receipt, episode) is receipt
    gid=receipt["requests"][0]["geometry_id"]
    source = f"def evaluate(episode, task_contract, scene_metadata):\n    return result({{'goal': geometry('{gid}', 0, 0)[0][0] == 1.0}})"
    execution.audit_source(source)
    assert worker._evaluate({'source': source, 'episode': episode, 'contract': {}, 'scene': {},
                             'geometry_evidence': receipt})['success']
    receipt['records'][0]['vertices_world_m'][0][0] = 2
    with pytest.raises(ValueError, match='source/hash'):
        episode_input.validate_geometry_receipt(receipt, episode)
    receipt['receipt_sha256']=sha({k:v for k,v in receipt.items() if k!='receipt_sha256'})
    receipt['records'][0]['time_s']=.2
    receipt['receipt_sha256']=sha({k:v for k,v in receipt.items() if k!='receipt_sha256'})
    with pytest.raises(ValueError, match='source/time'):
        episode_input.validate_geometry_receipt(receipt, episode)


def test_run_source_explicit_host_geometry_forwarding(monkeypatch):
    raw = data()
    episode = episode_input.project_episode(raw)
    before=json.dumps(episode)
    receipt={'test':'host-only'}
    monkeypatch.setattr(episode_input,'geometry_receipt', lambda store, ep, requests, **kw: receipt)
    def launch(argv, **kwargs):
        payload=json.load(kwargs['stdin'])
        assert payload['geometry_evidence']==receipt
        assert payload['episode']==episode
        return type('Process',(),{'returncode':0,'stdout':json.dumps({'ok':True,'result':
            {'schema_version':'judge-result/1','outcome':'success','success':True,'reason_code':'measured',
             'predicate_results':{'goal':True},'metrics':{}}}).encode()})()
    monkeypatch.setattr(execution.subprocess,'run',launch)
    value=execution.run_source(SOURCE,episode,contract(raw),{},geometry_store=object(),
                              geometry_requests=[{'geometry_id':'g','control_step':0,'substep_index':0}])
    assert value['outcome']=='success' and json.dumps(episode)==before
    value=execution.run_source(SOURCE,episode,contract(raw),{},geometry_requests=[])
    assert value['outcome']=='error'

def test_minimal_partial_without_actions_returns_false():
    from datafarm.kernel.episode_measurements import PROFILE
    value = {'episode_measurements': {'profile': PROFILE, 'coverage': 'partial', 'hard_substeps': []}}
    assert not episode_input.path_exists(value, json.dumps(['episode_measurements','hard_substeps']))

def test_actual_binary_host_to_worker_roundtrip_preserves_episode(tmp_path):
    from test_binary_measurement_callers import fixture
    from datafarm.kernel.episode_measurements import bind_measurements
    from datafarm.judge.protocol import sha
    store, raw, measurement = fixture(tmp_path)
    raw['termination'].update(status='completed', reason_code='done')
    seal_fixture(raw)
    raw['episode_measurements'] = bind_measurements(raw, measurement, store=store)
    ep = episode_input.project_episode(raw, detach=False)
    before = sha(ep)
    gid = next(iter(measurement['geometry_catalog']['entries']))
    requests = [{'geometry_id':gid, 'control_step':0, 'substep_index':1}]
    receipt=episode_input.geometry_receipt(store,ep,requests)
    assert episode_input.validate_geometry_receipt(receipt,ep) is receipt
    policy=contract(raw)
    field=episode_input.evidence_path(['geometry',gid,'0','1'])
    policy['observations']['available_fields'].append(field)
    policy['conditions'][0]['evidence_fields']=[field]
    source=("def evaluate(episode, task_contract, scene_metadata):\n"
            "    return result({'goal': len(geometry('"+gid+"', 0, 1)) == 3}, {}, 'measured')")
    verdict=execution.run_source(source,ep,policy,{},geometry_store=store,geometry_requests=requests)
    assert verdict['outcome']=='success', verdict
    assert sha(ep)==before
    with pytest.raises(ValueError):
        episode_input.geometry_receipt(store,ep,requests,limits={'max_expanded_bytes':1})

@pytest.mark.parametrize('source',[
    'def geometry(a, b, c):\n    return [[0,0,0]]\ndef evaluate(episode, task_contract, scene_metadata):\n    return result({})',
    'def evaluate(episode, task_contract, scene_metadata):\n    geometry = 1\n    return result({})'])
def test_generated_source_cannot_replace_geometry_helper(source):
    with pytest.raises(execution.JudgeError):
        execution.audit_source(source)


def test_compiler_forwards_explicit_geometry_arguments(tmp_path, monkeypatch):
    from datafarm.judge import compiler
    raw=data(); ep=episode_input.project_episode(raw); policy=contract(raw)
    (tmp_path/'scene.json').write_text('{}')
    (tmp_path/'judge.py').write_text(SOURCE)
    monkeypatch.setattr(compiler,'verify_bundle',lambda *a,**kw:policy)
    seen={}
    def invoke(source, episode, contract, scene, **kw):
        seen.update(kw); return {'outcome':'success'}
    monkeypatch.setattr(compiler,'run_source',invoke)
    store=object(); requests=[{'geometry_id':'g','control_step':0,'substep_index':0}]
    compiler.evaluate_bundle(tmp_path,ep,geometry_store=store,geometry_requests=requests,
                             geometry_limits={'max_expanded_bytes':16})
    assert seen['geometry_store'] is store and seen['geometry_requests'] is requests
    assert seen['geometry_limits']=={'max_expanded_bytes':16}

def test_portable_resource_metrics_store_roundtrip(tmp_path):
    from datafarm.kernel.store import ArtifactStore
    from datafarm.kernel.schema import _validate_portable_value
    private = {'availability':'observed','mounts':[{'controllers':['memory'],
        'path':'/sys/fs/cgroup/memory','membership':'/kubepods/private',
        'mount_root':'/kubepods/private','mount_point':'/sys/fs/cgroup/memory',
        'counters':{'memory.limit_in_bytes':'64357400576'},'availability':'observed','errors':{}}]}
    portable=worker._portable_cgroup(private)
    _validate_portable_value(portable)
    assert portable['mounts'][0]['counters']==private['mounts'][0]['counters']
    assert portable['mounts'][0]['membership_sha256']
    assert private['mounts'][0]['path']=='/sys/fs/cgroup/memory'
    assert '/kubepods/private' not in json.dumps(portable)
    raw=data()
    verdict=execution.run_source(SOURCE,episode_input.project_episode(raw),contract(raw),{},
                                 diagnose_resources=True)
    assert verdict['outcome']=='success',verdict
    _validate_portable_value(verdict)
    store=ArtifactStore(tmp_path/'store')
    ref=store.put_json('judge-resource-result',verdict)
    assert store.load(ref)['metrics']['resource_diagnostics']['judge_cpu_time']>=0

def test_private_resource_sink_preserves_full_evidence():
    raw=data(); private=[]
    value=execution.run_source(SOURCE,episode_input.project_episode(raw),contract(raw),{},
                               diagnose_resources=True,resource_diagnostics_sink=private.append)
    assert value['outcome']=='success'
    assert len(private)==1 and set(private[0])=={'cgroup_before','cgroup_after'}
    assert 'private_resource_diagnostics' not in json.dumps(value)

def test_binary_policy_is_host_bound_not_metadata_authorized(tmp_path, monkeypatch):
    from test_binary_measurement_callers import fixture
    from datafarm.kernel import measurement_geometry_codec as codec
    from datafarm.kernel.episode_measurements import bind_measurements
    store, raw, measurement = fixture(tmp_path)
    with codec.binary_geometry_scope():
        raw['setup'].update(codec.binary_geometry_binding())
        raw['episode_measurements']=bind_measurements(raw,measurement,store=store)
        ep=episode_input.project_episode(raw)
        assert ep[codec.BINARY_GEOMETRY_POLICY_KEY]==raw['setup'][codec.BINARY_GEOMETRY_POLICY_KEY]
        policy=contract(raw)
        episode_input.validate_input(ep,policy)
        changed=codec.current_binary_geometry_limits()
        changed['max_nodes']+=1
    with codec.binary_geometry_scope(changed):
        with pytest.raises(ValueError,match='policy binding'):
            episode_input.validate_input(ep,policy)
    raw=data();ep=episode_input.project_episode(raw);seen=[]
    def launch(argv,**kwargs):
        payload=json.load(kwargs['stdin']);seen.append(payload['binary_geometry_limits'])
        return type('Process',(),{'returncode':0,'stdout':b'{"ok":false,"error":"probe"}'})()
    monkeypatch.setattr(execution.subprocess,'run',launch)
    with codec.binary_geometry_scope(changed):
        execution.run_source(SOURCE,ep,contract(raw),{})
    assert seen==[changed]

def test_receipt_releases_each_array_before_next_resolution(tmp_path, monkeypatch):
    import weakref
    import numpy as np
    from test_binary_geometry_catalog import build
    from datafarm.kernel import measurement_geometry_codec as codec
    from datafarm.judge.protocol import sha
    store, vertices, entry, catalog, transforms = build(tmp_path)
    transforms = codec.publish_binary_transform_stream(store, catalog, transforms,
        action_count=1, substeps=2, control_dt_s=.1)
    episode = {'actions': [{}], 'control_dt_s': .1,
               'episode_measurements': {'geometry_catalog': catalog,
                   'geometry_transforms': transforms, 'configured_substeps': 2,
                   'coverage': 'complete'}}
    episode['episode_measurements_sha256'] = sha(episode['episode_measurements'])
    previous = []
    calls = []
    def resolve(*args, **kwargs):
        assert all(ref() is None for ref in previous), 'previous request ndarray still retained'
        array = np.array(vertices, copy=True)
        previous.append(weakref.ref(array))
        calls.append(kwargs['limits']['max_expanded_bytes'])
        return {'geometry_id': entry['geometry_id'], 'geometry_source': entry['geometry_source'],
                'control_step': 0, 'substep_index': kwargs['substep_index'],
                'time_s': transforms['samples'][kwargs['substep_index']]['time_s'],
                'vertices_world_m': array, 'expanded_bytes': 100}
    monkeypatch.setattr(codec, 'resolve_binary_geometry_stream_world', resolve)
    requests = [{'geometry_id': entry['geometry_id'], 'control_step': 0, 'substep_index': i}
                for i in range(2)]
    before = sha(episode)
    receipt = episode_input.geometry_receipt(store, episode, requests,
                                           limits={'max_expanded_bytes': 65536})
    assert calls == [65536, 65436]
    assert all(ref() is None for ref in previous)
    assert len(receipt['records']) == 2
    assert all(record['vertices_world_m'] == vertices.tolist() for record in receipt['records'])
    assert episode_input.validate_geometry_receipt(receipt, episode) is receipt
    assert sha(episode) == before
    with pytest.raises(ValueError):
        episode_input.geometry_receipt(store, episode, requests,
                                      limits={'max_expanded_bytes': 100})


@pytest.mark.skipif(sys.platform != 'linux', reason='Linux non-root rlimit inheritance')
def test_small_ingest_budget_allows_larger_judge_budget():
    import shutil
    import subprocess
    import tempfile
    import textwrap
    from pathlib import Path

    def drop_root():
        if os.geteuid() == 0:
            os.setgroups([])
            os.setgid(65534)
            os.setuid(65534)

    # Probe before exercising production: a private root-owned venv is not an
    # executable non-root interpreter. Do not chmod any deployment resources.
    interpreter = None
    candidates = ['/usr/bin/python3', '/usr/local/bin/python3', sys.executable]
    for candidate in dict.fromkeys(candidates):
        try:
            probe = subprocess.run([candidate, '-I', '-S', '-c',
                'import os; assert os.geteuid() != 0; print(os.geteuid())'],
                cwd='/', preexec_fn=drop_root, capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            continue
        if probe.returncode == 0:
            interpreter = candidate
            break
    if interpreter is None:
        pytest.skip('no interpreter executable as non-root; deployment permissions unchanged')

    raw = data()
    fixture = {'episode': episode_input.project_episode(raw), 'contract': contract(raw)}
    script = textwrap.dedent(r"""
        import json, os, sys
        assert os.geteuid() != 0
        sys.path.insert(0, sys.argv[1])
        from datafarm.judge import execution
        with open(sys.argv[2]) as stream:
            fixture = json.load(stream)
        source = "def evaluate(episode, task_contract, scene_metadata):\n    return result({'goal': True}, {}, 'measured')"
        value = execution.run_source(source, fixture['episode'], fixture['contract'], {},
                                     timeout_s=10, diagnose_resources=True)
        assert value['outcome'] == 'success', value
        assert value['metrics']['resource_diagnostics']['isolation'] == 'linux-fork-cow'
        print('nonroot uid=' + str(os.geteuid()) + ' fork-cow success')
    """)
    # Only this test-owned copy is made accessible. Source checkout, private
    # venv and server directory permissions remain untouched. Fixture is JSON,
    # so the child needs neither pytest nor NumPy nor the tests package.
    with tempfile.TemporaryDirectory(prefix='datafarm-nonroot-') as temporary:
        root = Path(temporary)
        source = root / 'src'
        shutil.copytree(Path(worker.__file__).resolve().parents[1], source / 'datafarm',
                        ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        fixture_path = root / 'fixture.json'
        fixture_path.write_text(json.dumps(fixture), encoding='utf-8')
        root.chmod(0o755)
        for path in root.rglob('*'):
            path.chmod(0o755 if path.is_dir() else 0o644)
        env = dict(os.environ, DATAFARM_JUDGE_MAX_INGEST_CPU_S='1')
        completed = subprocess.run([interpreter, '-I', '-S', '-c', script,
                                   str(source), str(fixture_path)], env=env, cwd='/',
                                  preexec_fn=drop_root, capture_output=True, text=True, timeout=30)
        assert completed.returncode == 0, completed.stdout + completed.stderr
        assert 'fork-cow success' in completed.stdout


@pytest.mark.parametrize('error', [ValueError('complete current binary geometry required'),
                                   KeyError('inactive'), OSError('missing artifact'),
                                   execution.JudgeError('GEOMETRY_RECEIPT_WORKING_BUDGET_EXCEEDED')])
def test_geometry_preparation_failure_keeps_semantic_failure(monkeypatch, error):
    raw = data()
    raw['termination'].update(status='timeout', reason_code='LOCAL_IK_NONCONVERGENCE')
    seal_fixture(raw)
    def fail(*args, **kwargs):
        raise error
    monkeypatch.setattr(episode_input, 'geometry_receipt', fail)
    value = execution.run_source(SOURCE, episode_input.project_episode(raw), contract(raw), {},
        geometry_store=object(), geometry_requests=[{'geometry_id':'g','control_step':0,'substep_index':0}])
    assert value['reason_code'] == 'EXECUTION_TIMEOUT:LOCAL_IK_NONCONVERGENCE'
    assert value['metrics']['execution_diagnostics']['task_acceptance'] is False
    assert type(error).__name__ in value['metrics']['execution_diagnostics']['reason_code']


def receipt_budget_fixture(count=1):
    from datafarm.kernel import measurement_geometry_codec as codec
    episode = {'actions':[{}], 'control_dt_s':.1, 'episode_measurements': {
        'coverage':'complete', 'configured_substeps':1,
        'geometry_catalog':{'schema':codec.BINARY_GEOMETRY_SCHEMA,'entries': {'g': {
            'geometry_id':'g', 'geometry_hash':'b'*64, 'geometry_source':'cooked_geometry',
            'arrays':{'vertices_local':{'shape':[count,3], 'nbytes':count*24}}}}},
        'geometry_transforms':[]}}
    episode['episode_measurements_sha256'] = 'a'*64
    return episode, [{'geometry_id':'g','control_step':0,'substep_index':0}]


@pytest.mark.parametrize('kwargs,reason', [
    ({'max_receipt_working_bytes':8192}, 'WORKING_BUDGET'),
    ({'max_receipt_wire_bytes':8192}, 'WIRE_BUDGET')])
def test_numeric_receipt_preflight_before_any_array_allocation(monkeypatch, kwargs, reason):
    from datafarm.kernel import measurement_geometry_codec as codec
    episode, requests = receipt_budget_fixture(100)
    monkeypatch.setattr(codec, 'resolve_binary_geometry_stream_world',
                        lambda *a, **kw: pytest.fail('allocation before preflight'))
    with pytest.raises(execution.JudgeError, match=reason):
        episode_input.geometry_receipt(object(), episode, requests, **kwargs)


def test_receipt_preflight_charges_aggregate_retained_lists(monkeypatch):
    from datafarm.kernel import measurement_geometry_codec as codec
    episode, requests = receipt_budget_fixture(100)
    requests += [{'geometry_id':'g','control_step':0,'substep_index':1}]
    monkeypatch.setattr(codec, 'resolve_binary_geometry_stream_world',
                        lambda *a, **kw: pytest.fail('allocation before aggregate preflight'))
    with pytest.raises(execution.JudgeError, match='WORKING_BUDGET'):
        episode_input.geometry_receipt(object(), episode, requests, max_receipt_working_bytes=50000)


@pytest.mark.parametrize('clock,reason', [('process_time','CPU_TIME'), ('monotonic','WALL_TIME')])
def test_numeric_preparation_checks_phase_clock_before_resolution(monkeypatch, clock, reason):
    import time
    from datafarm.kernel import measurement_geometry_codec as codec
    episode, requests = receipt_budget_fixture()
    readings = iter([0., 10000.])
    monkeypatch.setattr(time, clock, lambda: next(readings,10000.))
    monkeypatch.setattr(codec, 'resolve_binary_geometry_stream_world',
                        lambda *a, **kw: pytest.fail('resolution after expired budget'))
    with pytest.raises(execution.JudgeError, match=reason):
        episode_input.geometry_receipt(object(), episode, requests)


def test_receipt_phase_guard_runs_before_each_resolver(monkeypatch):
    from datafarm.kernel import measurement_geometry_codec as codec
    episode, requests = receipt_budget_fixture()
    visited = []
    def expired():
        visited.append('guard')
        raise execution.JudgeError('GEOMETRY_PREPARATION_CPU_TIME_EXCEEDED')
    monkeypatch.setattr(codec, 'resolve_binary_geometry_stream_world',
                        lambda *a, **kw: pytest.fail('resolution after guard failure'))
    with pytest.raises(execution.JudgeError, match='CPU_TIME'):
        list(episode_input._iter_requested_geometry(object(), episode, requests,
                                                   limits=None, phase_check=expired))
    assert visited == ['guard']
