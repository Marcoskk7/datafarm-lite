"""Retained scene binding tests: synthetic receipts, no simulation or global gate claim."""
from copy import deepcopy
import json
from pathlib import Path
import shutil

import pytest

from datafarm.entry import reproduction_retained_scene as retained
from datafarm.kernel.io import atomic_write_json, sha256_file
from datafarm.kernel.store import ArtifactStore


@pytest.fixture
def case(tmp_path, monkeypatch):
    from datafarm.entry import reproduction
    from datafarm.entry import reproduction_resources
    from datafarm.ir import scene_graph
    from datafarm.entry import mujoco_migration
    original = tmp_path / 'original' / 'scene'
    original.mkdir(parents=True)
    store = ArtifactStore(original / 'store')
    put = lambda kind, value: store.put_json(kind, value).to_dict()
    pose = {'frame_id': 'world', 'position_m': [0, 0, 1], 'quaternion_xyzw': [0, 0, 0, 1]}
    robot = {'node_id': 'robot.r', 'asset_id': 'asset.r', 'mount_style': 'tabletop'}
    record = put('ir.asset-record', {'collision': {'base_mount': {'kind': 'surface'}}})
    layout = {'robot': robot}
    atomic_write_json(original / 'layout.json', layout)
    plan = {'ok': True, 'nodes': [], 'robot_base_pose': pose, 'spec_sha256': sha256_file(original / 'layout.json')}
    atomic_write_json(original / 'plan.json', plan)
    package_key = 'a' * 64
    package = {'key': package_key, 'identity': {'record': record, 'mujoco': '3.12.0'}}
    bundle = put('sim.mujoco-asset-bundle', {'assets': {'asset.r': put('sim.mujoco-asset-manifest', package)}})
    evidence = {'backend': scene_graph.NATIVE_MUJOCO_BACKEND['physics'], 'ok': True, 'spec_sha256': sha256_file(original / 'layout.json'),
                'plan_sha256': sha256_file(original / 'plan.json'), 'asset_bundle': bundle}
    evidence_ref = put('scene.check-evidence', evidence)
    settings = {'control_profile': {}, 'initial_joint_positions': {}, 'settle_steps': 1, 'solver': {}}
    runtime_ref = put('sim.runtime-profile', {**settings, 'backend': 'mujoco_native', 'version': '3.12.0',
                      'assembly_evidence': evidence_ref, 'asset_bundle': bundle})
    graph = {'nodes': [{**{k: robot[k] for k in ('node_id', 'asset_id')}, 'semantic_tag': 'robot', 'pose': pose}],
             'robot': {'asset_id': 'asset.r', 'base_pose': pose}, 'backend': scene_graph.NATIVE_MUJOCO_BACKEND,
             'assets': [{'asset_id': 'asset.r', 'record': record}], 'runtime_profile': runtime_ref,
             'asset_bundle': bundle, 'physics_parameter_ledger': put('ir.physics-ledger', {}),
             'checks': {'settle': {'stable': True}, 'penetration': {'ok': True}, 'reachability': {'ok': True}}}
    graph_ref = put('ir.scene-graph', graph)
    atomic_write_json(original / 'scene-graph.json', graph)
    atomic_write_json(original / 'check.json', {**evidence, 'scene_graph': graph_ref, 'evidence': evidence_ref})
    atomic_write_json(original / 'run-config.json', settings)
    (original / 'collision').mkdir()
    (original / 'collision' / 'r.usda').write_bytes(b'original wrapper')
    prepared = {'assets': {'asset.r': {'record': record, 'wrapper': str(original / 'collision' / 'r.usda')}},
                'bundle_files': [{'asset_id': 'asset.r', 'role': 'wrapper',
                                  'sha256': sha256_file(original / 'collision' / 'r.usda')}]}
    atomic_write_json(original / 'prepared.json', prepared)
    native = original / 'mujoco'
    (native / package_key).mkdir(parents=True)
    atomic_write_json(native / 'migration.json', {'assets': {'asset.r': {'package': package_key, 'status': 'ready_for_probes'}}})
    monkeypatch.setattr(mujoco_migration, 'read_package', lambda path: deepcopy(package))
    work = tmp_path / 'output' / 'scene'
    shutil.copytree(original, work)
    shutil.copyfile(work / 'prepared.json', work / 'prepared.original.json')
    prepared['assets']['asset.r']['wrapper'] = str(work / 'collision' / 'r.usda')
    atomic_write_json(work / 'prepared.json', prepared)
    roots = {'run': original.parent}
    manifest = {'manifest_sha256': 'f' * 64, 'resources': [
        {'root': 'run', 'availability': 'AVAILABLE', 'relative_path': 'scene/' + name,
         'sha256': sha256_file(original / name)} for name in (*retained.FILES, 'prepared.json')]}
    monkeypatch.setattr(reproduction, 'restored_roots', lambda path: (manifest, roots))
    monkeypatch.setattr(reproduction_resources, 'verify_manifest', lambda *a: {'status': 'PASS'})
    # Fixture is intentionally minimal; production validator still calls full IR validation.
    monkeypatch.setattr(scene_graph, 'validate', lambda value: None)
    restored = tmp_path / 'restored'
    restored.mkdir()
    receipt = retained.build_receipt(restored, work)
    path = work.parent / 'retained-scene.json'
    atomic_write_json(path, receipt)
    binding = {'path': str(path), 'sha256': sha256_file(path)}
    return restored, work, original, binding, manifest, package


def test_retained_positive_preserves_subject_bytes(case):
    restored, work, original, binding, *_ = case
    receipt = retained.verify_receipt(binding, work=work, layout=work/'layout.json', checked=work/'check.json')
    assert receipt['fresh_qualification'] is False
    assert receipt['scene_ref'] == retained.read(original/'check.json')['scene_graph']
    for name in retained.FILES:
        assert (work/name).read_bytes() == (original/name).read_bytes()


@pytest.mark.parametrize('name', [*retained.FILES, 'prepared.original.json', 'prepared.json', 'collision/r.usda'])
def test_retained_subject_tamper_rejected(case, name):
    _, work, _, binding, *_ = case
    (work/name).write_bytes(b'changed')
    with pytest.raises((ValueError, json.JSONDecodeError)):
        retained.verify_receipt(binding, work=work, layout=work/'layout.json', checked=work/'check.json')


@pytest.mark.parametrize('change', ['receipt', 'missing-binding', 'manifest', 'package', 'selected-path'])
def test_retained_authority_tamper_rejected(case, change):
    _, work, _, binding, manifest, package = case
    kwargs = dict(work=work, layout=work/'layout.json', checked=work/'check.json')
    if change == 'receipt':
        Path(binding['path']).write_bytes(b'{}')
    elif change == 'missing-binding':
        binding = None
    elif change == 'manifest':
        manifest['resources'].pop()
    elif change == 'package':
        package['identity']['mujoco'] = 'different'
    else:
        kwargs['layout'] = work/'other.json'
    with pytest.raises(ValueError):
        retained.verify_receipt(binding, **kwargs)


def test_default_deployment_has_no_retained_mode(tmp_path):
    from datafarm.entry.reproduction import native_deployment_config
    default = native_deployment_config(tmp_path, {}, {}, tmp_path, 'a'*64)
    assert 'retained_scene' not in default
    selected = native_deployment_config(tmp_path, {}, {}, tmp_path, 'a'*64, retained_scene={'path': 'p', 'sha256': 's'})
    assert selected['retained_scene'] == {'path': 'p', 'sha256': 's'}

@pytest.mark.parametrize('mode', ['default', 'retained', 'invalid'])
def test_factory_geometry_requires_authenticated_opt_in(case, monkeypatch, mode):
    from types import SimpleNamespace
    from datafarm.entry import native_scene_rollout as rollout
    _, work, _, binding, _, _ = case
    graph = retained.read(work/'scene-graph.json')
    monkeypatch.setattr(rollout, 'validate_config', lambda config, **kw: config)
    store = ArtifactStore(work/'store')
    prepared = retained.read(work/'prepared.json')
    monkeypatch.setattr(rollout, 'load_prepared', lambda work: (store, prepared, {}))
    monkeypatch.setattr(rollout, 'load_migrated', lambda *a: ({}, graph['asset_bundle']))
    monkeypatch.setattr(rollout, 'robot_descriptor', lambda *a: ({}, None))
    prepared['assets']['asset.r'].update(package=str(work), package_asset='r')
    monkeypatch.setattr(retained, 'build_receipt', lambda *a: retained.read(work.parent/'retained-scene.json'))
    monkeypatch.setattr(rollout.ControlProfile, 'from_dict', lambda *a: {})
    calls = []
    monkeypatch.setattr(rollout.native, 'build_scene', lambda value, *a, **kw: calls.append(value) or object())
    monkeypatch.setattr(rollout.native, 'NativeScene', lambda *a: SimpleNamespace())
    monkeypatch.setattr(rollout, 'runtime_profile', lambda *a: {})
    def checked(*a, **kw):
        assert kw['nodes'] == graph['nodes']
        return graph['runtime_profile'], graph['runtime_profile']
    monkeypatch.setattr(rollout, 'load_checked_scene', checked)
    from datafarm.scene import layout
    monkeypatch.setattr(layout, 'resolve_nodes', lambda *a: [])
    def strict(*a):
        raise ValueError('normal strict layout rejection')
    monkeypatch.setattr(layout, 'robot_base_pose', strict)
    expert = work/'expert.py'
    expert.write_bytes(b'pass')
    settings = retained.read(work/'run-config.json')
    settings.update(robot_profile='r', max_bytes=100)
    atomic_write_json(work/'run-config.json', settings)
    config = dict(work=str(work), layout=str(work/'layout.json'), native_config=str(work/'run-config.json'),
                  scene_check_by_seed={'101': str(work/'check.json')}, expert_snapshot=str(expert),
                  task_ref={}, task_contract_ref={}, expert_budget={})
    if mode != 'default':
        config['retained_scene'] = binding if mode == 'retained' else None
    if mode == 'retained':
        rollout.factory(config, seed=101)
        assert calls == [graph]
    else:
        with pytest.raises(ValueError):
            rollout.factory(config, seed=101)
        if mode == 'invalid':
            assert not calls


def test_cli_opt_in_is_explicit(monkeypatch, tmp_path, capsys):
    from datafarm.entry import reproduction
    calls = []
    monkeypatch.setattr(reproduction, 'native', lambda *a, **kw: calls.append(kw) or {'status': 'PASS'})
    args = ['native', '--restored', str(tmp_path), '--output', str(tmp_path/'out')]
    assert reproduction.main(args) == 0
    assert 'retained_checked_scene' not in calls[-1]
    assert reproduction.main(args + ['--retained-checked-scene']) == 0
    assert calls[-1]['retained_checked_scene'] is True

@pytest.mark.parametrize('mode,names', [
    ('retained_checked_scene', {'scene-plan', 'scene-check', 'judge-evaluate', 'render-spec', 'state-playback', 'hdf5-export'}),
    (None, {'retained-scene-validate', 'judge-evaluate', 'render-spec', 'state-playback', 'hdf5-export'}),
])
def test_auditor_rejects_false_stage_accounting(tmp_path, mode, names):
    from datafarm.entry.reproduction import audit_run_integrity
    from datafarm.kernel.io import sha256_json
    inputs = {'backend': 'mujoco_native'}
    if mode is not None:
        inputs['scene_mode'] = mode
    atomic_write_json(tmp_path/'run.json', {'inputs': inputs, 'input_sha256': sha256_json(inputs),
        'status': 'awaiting_independent_verify', 'stages': {name: {} for name in names}})
    with pytest.raises(ValueError, match='stage coverage'):
        audit_run_integrity(tmp_path, None, {}, {})


def test_retained_stage_requires_real_validator_command(tmp_path):
    from datafarm.entry.reproduction import audit_run_integrity
    from datafarm.kernel.io import sha256_json
    inputs = {'backend': 'mujoco_native', 'scene_mode': 'retained_checked_scene',
              'python': 'python', 'restored_root': str(tmp_path/'restored')}
    names = {'retained-scene-validate', 'judge-evaluate', 'render-spec', 'state-playback', 'hdf5-export'}
    atomic_write_json(tmp_path/'run.json', {'inputs': inputs, 'input_sha256': sha256_json(inputs),
        'status': 'awaiting_independent_verify', 'stages': {name: {'argv': ['fake'], 'outputs': {}} for name in names}})
    with pytest.raises(ValueError, match='stage execution'):
        audit_run_integrity(tmp_path, None, {}, {})

@pytest.mark.parametrize('change', ['geometry', 'failed-check', 'failed-plan', 'edge-mount', 'original-digest', 'runtime-settings'])
def test_rebound_subjects_cannot_bypass_internal_evidence(case, change):
    _, work, original, binding, manifest, _ = case
    name = {'geometry': 'plan.json', 'failed-check': 'check.json', 'failed-plan': 'plan.json',
            'edge-mount': 'layout.json', 'original-digest': 'plan.json', 'runtime-settings': 'run-config.json'}[change]
    value = retained.read(original/name)
    if change == 'geometry':
        value['robot_base_pose']['position_m'][0] = 100
    elif change in ('failed-check', 'failed-plan'):
        value['ok'] = False
    elif change == 'edge-mount':
        value['robot']['mount'] = {'edge': '+x'}
    elif change == 'original-digest':
        value['prepared_sha256'] = '0'*64
    else:
        value['solver'] = {'changed': True}
    for root in (original, work):
        atomic_write_json(root/name, value)
    next(row for row in manifest['resources'] if row['relative_path'] == 'scene/'+name)['sha256'] = sha256_file(original/name)
    with pytest.raises(ValueError):
        retained.verify_receipt(binding, work=work, layout=work/'layout.json', checked=work/'check.json')


def test_retained_package_file_drift_rejected(case, monkeypatch):
    from datafarm.entry import mujoco_migration
    _, work, original, binding, _, package = case
    package = deepcopy(package)
    package['schema'] = 'datafarm.mujoco-asset/1'
    key = package['key']
    for root in (original, work):
        (root/'mujoco'/key/'model.xml').write_bytes(b'original model')
    package['files'] = {'model.xml': sha256_file(work/'mujoco'/key/'model.xml')}
    for root in (original, work):
        atomic_write_json(root/'mujoco'/key/'manifest.json', package)
    # Use the real read_package validator here, not the fixture's provenance stub.
    from importlib import reload
    monkeypatch.setattr(mujoco_migration, 'read_package', reload(mujoco_migration).read_package)
    (work/'mujoco'/key/'model.xml').write_bytes(b'changed model')
    with pytest.raises(ValueError, match='asset bytes changed'):
        retained.verify_receipt(binding, work=work, layout=work/'layout.json', checked=work/'check.json')

@pytest.mark.parametrize('inventory', [None, [], {}, [{'asset_id': 'asset.r', 'role': 'wrapper'}]])
def test_retained_missing_or_unsupported_inventory_is_value_error(case, inventory):
    _, work, original, binding, manifest, _ = case
    source = retained.read(original/'prepared.json')
    deployed = retained.read(work/'prepared.json')
    for value in (source, deployed):
        if inventory is None:
            value.pop('bundle_files')
        else:
            value['bundle_files'] = inventory
    atomic_write_json(original/'prepared.json', source)
    atomic_write_json(work/'prepared.original.json', source)
    atomic_write_json(work/'prepared.json', deployed)
    next(row for row in manifest['resources'] if row['relative_path'] == 'scene/prepared.json')['sha256'] = sha256_file(original/'prepared.json')
    with pytest.raises(ValueError, match='bundle_files inventory'):
        retained.verify_receipt(binding, work=work, layout=work/'layout.json', checked=work/'check.json')


def test_retained_real_inventory_rejects_matching_copies_with_wrong_hash(case):
    _, work, original, binding, _, _ = case
    # Equality of original/deployed wrappers is insufficient: the declared inventory
    # hash must still authenticate them. This reaches real verify_prepared_files.
    for root in (original, work):
        (root/'collision'/'r.usda').write_bytes(b'same unauthorized replacement')
    with pytest.raises(ValueError, match='prepared dependency bytes changed'):
        retained.verify_receipt(binding, work=work, layout=work/'layout.json', checked=work/'check.json')


@pytest.mark.parametrize('role', ['wrapper', 'simready', 'robot_layer'])
def test_real_prepared_file_inventory_small_file_positive_and_negative(tmp_path, role):
    from datafarm.entry.scene_files import verify_prepared_files
    source = tmp_path/'small.bin'
    source.write_bytes(b'authenticated small dependency')
    assets = {'asset.a': {'wrapper': str(source), 'source_root': str(tmp_path), 'package': str(tmp_path)}}
    item = {'asset_id': 'asset.a', 'role': role, 'sha256': sha256_file(source)}
    if role != 'wrapper':
        item['member'] = source.name
    prepared = {'assets': assets, 'bundle_files': [item]}
    verify_prepared_files(prepared)
    source.write_bytes(b'changed dependency')
    with pytest.raises(ValueError, match='prepared dependency bytes changed'):
        verify_prepared_files(prepared)
