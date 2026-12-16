"""Opt-in retained qualification for historical native reproduction, never fresh checking."""
from __future__ import annotations

import argparse
from copy import deepcopy
import json
from pathlib import Path

from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import atomic_write_json, sha256_file
from datafarm.kernel.store import ArtifactStore

SCHEMA = 'datafarm.retained-native-scene/1'
FILES = ('layout.json', 'plan.json', 'check.json', 'scene-graph.json', 'run-config.json')


def read(path):
    return json.loads(Path(path).read_bytes())


def build_receipt(restored, work):
    """Revalidate original resource closure and exact copied subjects before binding."""
    from datafarm.entry.reproduction import restored_roots
    from datafarm.entry.reproduction_resources import verify_manifest
    from datafarm.entry.scene_files import verify_prepared_files
    from datafarm.ir import scene_graph

    restored, work = Path(restored).resolve(strict=True), Path(work).resolve(strict=True)
    manifest, roots = restored_roots(restored)
    if verify_manifest(manifest, roots)['status'] != 'PASS' or 'run' not in roots:
        raise ValueError('retained scene requires complete restored resource closure')
    original = roots['run'] / 'scene'
    # A manifest pass alone does not prove that the selected qualification was included.
    covered = {row['relative_path']: row['sha256'] for row in manifest['resources']
               if row['root'] == 'run' and row['availability'] == 'AVAILABLE'}
    files = {}
    for name in (*FILES, 'prepared.json'):
        source = original / name
        digest = sha256_file(source)
        if covered.get('scene/' + name) != digest:
            raise ValueError('retained subject outside authenticated manifest: ' + name)
        target = work / ('prepared.original.json' if name == 'prepared.json' else name)
        if target.read_bytes() != source.read_bytes():
            raise ValueError('retained subject bytes differ: ' + name)
        files[target.name] = digest
    prepared = read(original / 'prepared.json')
    inventory = prepared.get('bundle_files')
    assets = prepared.get('assets')
    if (not isinstance(inventory, list) or not inventory
            or not isinstance(assets, dict) or not assets):
        raise ValueError('retained preparation requires nonempty bundle_files inventory and assets')
    for item in inventory:
        if (not isinstance(item, dict) or not {'asset_id', 'role', 'sha256'} <= set(item)
                or not isinstance(item['asset_id'], str) or item['asset_id'] not in assets
                or item['role'] not in ('wrapper', 'simready', 'robot_layer')
                or not isinstance(item['sha256'], str)
                or len(item['sha256']) != 64
                or any(c not in '0123456789abcdef' for c in item['sha256'])
                or (item['role'] != 'wrapper' and
                    (not isinstance(item.get('member'), str) or not item['member']))):
            raise ValueError('retained bundle_files inventory format unsupported')
    expected = deepcopy(prepared)
    for entry in expected['assets'].values():
        if 'package' in entry:
            entry['package'] = str(roots['robot'])
        if 'source_root' in entry:
            entry['source_root'] = str(roots['simready'] / Path(entry['source_root']).name)
        name = Path(entry['wrapper']).name
        if sha256_file(work / 'collision' / name) != sha256_file(original / 'collision' / name):
            raise ValueError('retained collision wrapper differs')
        entry['wrapper'] = str(work / 'collision' / name)
    if read(work / 'prepared.json') != expected:
        raise ValueError('retained prepared locator mapping differs')
    verify_prepared_files(expected)
    files['prepared.json'] = sha256_file(work / 'prepared.json')
    if not (work / 'store').is_dir():
        raise ValueError('retained artifact store missing')
    store = ArtifactStore(work / 'store')
    report, plan, layout = (read(work / name) for name in ('check.json', 'plan.json', 'layout.json'))
    graph = store.load(ArtifactRef.from_dict(report['scene_graph']))
    evidence = store.load(ArtifactRef.from_dict(report['evidence']))
    scene_graph.validate(graph)
    runtime = store.load(ArtifactRef.from_dict(graph['runtime_profile']))
    if graph != read(work / 'scene-graph.json') or graph['backend'] != scene_graph.NATIVE_MUJOCO_BACKEND:
        raise ValueError('retained graph identity/backend differs')
    if (runtime.get('backend') != 'mujoco_native'
            or evidence.get('backend') != scene_graph.NATIVE_MUJOCO_BACKEND['physics']
            or report.get('ok') is not True or evidence.get('ok') is not True or plan.get('ok') is not True
            or evidence['spec_sha256'] != files['layout.json']
            or plan['spec_sha256'] != files['layout.json']
            or evidence['plan_sha256'] != files['plan.json']
            or evidence['asset_bundle'] != graph['asset_bundle']
            or runtime['assembly_evidence'] != report['evidence']
            or runtime['asset_bundle'] != graph['asset_bundle']):
        raise ValueError('retained qualification evidence binding differs')
    if any(report.get(key) != value for key, value in evidence.items()):
        raise ValueError('retained check summary differs from evidence')
    if 'prepared_sha256' in plan and plan['prepared_sha256'] != files['prepared.original.json']:
        raise ValueError('retained original preparation digest differs')
    if not all(graph['checks'][key][field] is True for key, field in
               (('settle', 'stable'), ('penetration', 'ok'), ('reachability', 'ok'))):
        raise ValueError('retained graph qualification failed')
    robot = layout['robot']
    if robot.get('mount_style') != 'tabletop' or 'mount' in robot:
        raise ValueError('retained compatibility supports historical tabletop only')
    robot_nodes = [node for node in graph['nodes'] if node['semantic_tag'] == 'robot']
    if (len(robot_nodes) != 1 or robot_nodes[0]['node_id'] != robot['node_id']
            or robot_nodes[0]['asset_id'] != robot['asset_id']
            or graph['robot']['asset_id'] != robot['asset_id']
            or robot_nodes[0]['pose'] != plan['robot_base_pose']
            or graph['robot']['base_pose'] != plan['robot_base_pose']
            or [node for node in graph['nodes'] if node['semantic_tag'] != 'robot'] != plan['nodes']):
        raise ValueError('retained planned geometry differs from frozen graph')
    records = {row['asset_id']: row['record'] for row in graph['assets']}
    if records != {key: entry['record'] for key, entry in expected['assets'].items()}:
        raise ValueError('retained graph AssetRecords differ')
    record = store.load(ArtifactRef.from_dict(records[robot['asset_id']]))
    if record['collision'].get('base_mount', {}).get('kind') != 'surface':
        raise ValueError('retained tabletop requires source-bound surface record')
    store.load(ArtifactRef.from_dict(graph['physics_parameter_ledger']))
    from datafarm.entry.mujoco_migration import read_package
    bundle = store.load(ArtifactRef.from_dict(graph['asset_bundle']))
    if (work / 'mujoco' / 'migration.json').read_bytes() != (original / 'mujoco' / 'migration.json').read_bytes():
        raise ValueError('retained migration index differs')
    migration = read(work / 'mujoco' / 'migration.json')['assets']
    if set(migration) != set(records) or set(bundle['assets']) != set(records):
        raise ValueError('retained migrated package coverage differs')
    for asset, item in migration.items():
        key = item['package']
        import re
        if item['status'] != 'ready_for_probes' or not re.fullmatch('[0-9a-f]{64}', key):
            raise ValueError('retained migrated package unavailable')
        package = (work / 'mujoco' / key).resolve(strict=True)
        if package.parent != (work / 'mujoco').resolve():
            raise ValueError('retained package escapes work')
        measured = read_package(package)
        frozen = store.load(ArtifactRef.from_dict(bundle['assets'][asset]))
        if (measured != frozen or measured['key'] != key
                or measured['identity']['record'] != records[asset]
                or measured['identity']['mujoco'] != runtime['version']):
            raise ValueError('retained migrated package provenance differs')
    settings = read(work / 'run-config.json')
    for key in ('control_profile', 'initial_joint_positions', 'settle_steps', 'solver'):
        if runtime[key] != settings[key]:
            raise ValueError('retained runtime settings differ: ' + key)
    return {'schema': SCHEMA, 'mode': 'retained_checked_scene', 'fresh_qualification': False,
            'restored_root': str(restored), 'work': str(work),
            'resource_manifest': manifest['manifest_sha256'], 'files': files,
            'scene_ref': report['scene_graph'], 'runtime_ref': graph['runtime_profile'],
            'evidence_ref': report['evidence'], 'validator_sha256': sha256_file(Path(__file__))}


def verify_receipt(binding, *, work, layout, checked):
    if not isinstance(binding, dict) or set(binding) != {'path', 'sha256'}:
        raise ValueError('explicit retained scene receipt binding required')
    path = Path(binding['path']).resolve(strict=True)
    work = Path(work).resolve(strict=True)
    if path != work.parent / 'retained-scene.json' or sha256_file(path) != binding['sha256']:
        raise ValueError('retained scene receipt path/hash differs')
    receipt = read(path)
    if Path(layout).resolve() != work / 'layout.json' or Path(checked).resolve() != work / 'check.json':
        raise ValueError('retained scene selected paths differ')
    if receipt != build_receipt(receipt['restored_root'], work):
        raise ValueError('retained scene receipt/content drifted')
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--restored', type=Path, required=True)
    parser.add_argument('--work', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.resolve() != args.work.resolve().parent / 'retained-scene.json' or args.output.exists():
        raise ValueError('fresh owned retained receipt output required')
    atomic_write_json(args.output, build_receipt(args.restored, args.work))


if __name__ == '__main__':
    main()
