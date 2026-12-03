"""Batch migration from scene preparation to content-addressed MuJoCo packages."""
from __future__ import annotations

import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from datafarm.adapters.sim import mujoco_assets as converter
from datafarm.entry.scene_files import robot_delivery
from datafarm.ir import asset_record
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.io import atomic_write_json, sha256_bytes, sha256_file


def qualify(model, report):
    import mujoco
    import numpy as np

    original = report.pop('reference_model', None)
    if original is not None:
        indices = [model.body(original.body(i).name).id for i in range(1, original.nbody)]
        for quantity in ('body_mass', 'body_ipos', 'body_inertia', 'body_iquat'):
            if not np.allclose(getattr(model, quantity)[indices], getattr(original, quantity)[1:], rtol=2e-5, atol=1e-8):
                raise ValueError(f'URDF round-trip changed {quantity}')
        if not np.allclose(model.jnt_range, original.jnt_range, rtol=2e-5, atol=1e-8):
            raise ValueError('URDF round-trip changed joint limits')
        if model.neq != report['mimic_count'] or model.nu != len(report['driven_joints']):
            raise ValueError('robot drive or mimic coverage differs from its recipe')
        report['robot_contact_friction'] = [
            {'body': model.body(int(model.geom_bodyid[i])).name, 'effective': model.geom_friction[i].tolist()}
            for i in range(model.ngeom) if model.geom_contype[i] or model.geom_conaffinity[i]
        ]
    for row in report.get('inertials', []):
        body = model.body(row['body'])
        if not (np.allclose(body.mass, row['mass_kg']) and np.allclose(body.ipos, row['center_of_mass_m'])
                and np.allclose(body.inertia, row['inertia_diagonal'], atol=1e-12)
                and np.isclose(abs(np.dot(body.iquat[[1, 2, 3, 0]], row['principal_axes_xyzw'])), 1.0)):
            raise ValueError(f"compiled inertials differ for {row['body']}")
    for row in report.get('contacts', []):
        actual = model.geom(row['geom']).friction.tolist()
        if not np.isclose(actual[0], row['sliding_friction']):
            raise ValueError(f"compiled friction differs for {row['geom']}")
        row['effective'] = actual
    data = mujoco.MjData(model)
    blocked = []
    for row in report.get('joint_parameters', []):
        joint = model.joint(row['name'])
        if not (np.allclose(joint.range, [row['limits']['lower'], row['limits']['upper']])
                and np.allclose(joint.axis, row['axis'])
                and np.isclose(model.dof_damping[joint.dofadr[0]], row['compiled_damping'])):
            raise ValueError(f"compiled joint parameters differ for {row['name']}")
        worst, at = 0., None
        for q in np.linspace(*joint.range, 21):
            mujoco.mj_resetData(model, data)
            data.qpos[joint.qposadr[0]] = q
            mujoco.mj_forward(model, data)
            depth = max([0., *(-float(contact.dist) for contact in data.contact[:data.ncon])])
            if depth > worst:
                worst, at = depth, float(q)
        row['clearance'] = {'samples': 21, 'max_penetration_m': worst, 'joint_position_at_worst': at}
        if worst > .003:
            blocked.append(f"{row['name']}: {worst:.6f} m penetration in full-range geometry probe")
    mujoco.mj_resetData(model, data)
    # A bounded smoke checks numerical health, not grasp/contact equivalence.
    for _ in range(32):
        mujoco.mj_step(model, data)
    if not np.isfinite(data.qpos).all() or not np.isfinite(data.qvel).all() or data.warning.number.any():
        raise ValueError('MuJoCo reported a numerical failure during step smoke')
    report.update(joints=model.njnt, actuators=model.nu, equalities=model.neq, geoms=model.ngeom,
                  validation='compiled_and_stepped', steps=32, blocked_reasons=blocked)
    return report


def read_package(path):
    path = Path(path)
    manifest = json.loads((path / 'manifest.json').read_text(encoding='utf-8'))
    if manifest.get('schema') != 'datafarm.mujoco-asset/1' or 'model.xml' not in manifest['files']:
        raise ValueError('invalid MuJoCo asset manifest')
    for name, digest in manifest['files'].items():
        if sha256_file(converter.member(path, name)) != digest:
            raise ValueError(f'MuJoCo asset bytes changed: {name}')
    return manifest


def load_migrated(work, store, prepared):
    """Bind the checked package bytes to the currently prepared AssetRecords."""
    import mujoco

    from datafarm.ir.scene_graph import NATIVE_MUJOCO_BACKEND

    if mujoco.__version__ != NATIVE_MUJOCO_BACKEND['version']:
        raise ValueError(f"native assembly requires MuJoCo {NATIVE_MUJOCO_BACKEND['version']}")
    root = Path(work) / 'mujoco'
    results = json.loads((root / 'migration.json').read_text(encoding='utf-8'))['assets']
    if results.keys() != prepared['assets'].keys():
        raise ValueError('migration index does not cover the prepared assets; rerun prepare')
    packages, references = {}, {}
    for asset_id, result in results.items():
        if result['status'] != 'ready_for_probes':
            raise ValueError(f"{asset_id}: {result.get('reason', 'migration blocked')}")
        key = result['package']
        if not re.fullmatch('[0-9a-f]{64}', key):
            raise ValueError(f'{asset_id}: invalid migration package key')
        package = (root / key).resolve(strict=True)
        if package.parent != root.resolve():
            raise ValueError(f'{asset_id}: migration package escapes its bundle')
        manifest = read_package(package)
        entry = prepared['assets'][asset_id]
        if (manifest['key'] != result['package'] or manifest['identity']['record'] != entry['record']
                or manifest['identity']['mujoco'] != mujoco.__version__):
            raise ValueError(f'{asset_id}: migrated package has incompatible provenance')
        packages[asset_id] = package.resolve()
        references[asset_id] = store.put_json('sim.mujoco-asset-manifest', manifest).to_dict()
    bundle = store.put_json('sim.mujoco-asset-bundle', {'assets': references}).to_dict()
    return packages, bundle


def migrate_prepared(work, store, prepared, recipes):
    import mujoco

    output = Path(work) / 'mujoco'
    output.mkdir(parents=True, exist_ok=True)
    results = {}
    for asset_id, spec in prepared['assets'].items():
        try:
            record_ref = spec['record']
            record = store.load(ArtifactRef.from_dict(record_ref))
            asset_record.validate(record)
            if record['asset_id'] != asset_id:
                raise ValueError('source record does not match asset ID')
            recipe = recipes.get(asset_id, {})
            if recipe and recipe.get('source_sha256') != record_ref['sha256']:
                raise ValueError('migration recipe is not bound to the source AssetRecord')
            bundle = [row for row in prepared['bundle_files'] if row['asset_id'] == asset_id]
            if not bundle:
                raise ValueError('asset has no source dependency inventory')
            for row in bundle:
                role = row['role']
                if role == 'wrapper':
                    source = Path(spec['wrapper'])
                else:
                    roots = {'robot_layer': 'package', 'simready': 'source_root'}
                    source = converter.member(Path(spec[roots[role]]), row['member'])
                if sha256_file(source) != row['sha256']:
                    raise ValueError(f"source digest differs: {row.get('member', role)}")
            identity = {'record': record_ref, 'bundle': bundle, 'recipe': recipe, 'mujoco': mujoco.__version__,
                        'converter_sha256': sha256_file(Path(converter.__file__)),
                        'pipeline_sha256': sha256_file(Path(__file__))}
            native = {f['artifact']['sha256'] for f in record['files'] if f['format'] == 'mjcf'}
            native_members = [row for row in bundle if row['sha256'] in native and 'member' in row]
            if native:
                if len(native_members) != 1:
                    raise ValueError('authored MJCF must have one root file in the source inventory')
                row, = native_members
                native_root = Path(spec[{'robot_layer': 'package', 'simready': 'source_root'}[row['role']]])
                identity['mjcf_member'] = row['member']
            elif spec['body'] == 'robot':
                package = Path(spec['package'])
                delivery = robot_delivery(package, spec['package_asset'])
                source = converter.member(package, delivery['urdf'])
                if [f['artifact']['sha256'] for f in record['files'] if f['format'] == 'urdf'] != [sha256_file(source)]:
                    raise ValueError('robot URDF differs from source record')
                identity['urdf_meshes'] = converter.robot_meshes(source, package)
            else:
                from pxr import Usd
                from importlib.metadata import PackageNotFoundError, version
                identity['openusd'] = list(Usd.GetVersion())
                try:
                    identity['usd_decoder'] = version('mujoco-usd')
                except PackageNotFoundError:
                    identity['usd_decoder'] = None
                if recipe.get('derive_inertia') is True:
                    identity['trimesh'] = version('trimesh')
            key = sha256_bytes(json.dumps(identity, sort_keys=True, allow_nan=False).encode())
            target = output / key
            cached = target.exists()
            if not cached:
                with TemporaryDirectory(dir=output, prefix='.migration-') as temp:
                    stage = Path(temp) / 'package'
                    stage.mkdir()
                    if native:
                        report = converter.package_mjcf(native_root, row['member'],
                                                        [item['member'] for item in bundle if item['role'] == row['role']], stage)
                    elif spec['body'] == 'robot':
                        report = converter.convert_robot(source, package, stage, recipe)
                    else:
                        wrapper = Path(spec['wrapper'])
                        probe = converter.usd_import_probe(wrapper)
                        report = converter.convert_usd(wrapper, spec['body'], stage, recipe)
                        report['native_usd_probe'] = probe
                    model = mujoco.MjModel.from_xml_path(str(stage / 'model.xml'))
                    validation = qualify(model, report)
                    files = {file.relative_to(stage).as_posix(): sha256_file(file)
                             for file in sorted(stage.rglob('*')) if file.is_file()}
                    atomic_write_json(stage / 'manifest.json', {
                        'schema': 'datafarm.mujoco-asset/1', 'key': key, 'identity': identity,
                        'files': files, 'qualification': validation,
                        'physical_quantities': record['physical_quantities'],
                    }, allow_nan=False)
                    try:
                        stage.rename(target)
                    except OSError:
                        if not target.is_dir():
                            raise
            migrated = read_package(target)
            if migrated['key'] != key or migrated['identity'] != identity:
                raise ValueError('cached package has the wrong source identity')
            qualification = migrated['qualification']
            reasons = qualification['blocked_reasons']
            results[asset_id] = {'status': 'blocked' if reasons else 'ready_for_probes', 'package': key, 'cache_hit': cached,
                                 'qualification': qualification}
            if reasons:
                results[asset_id]['reason'] = '. '.join(reasons)
        except (OSError, ValueError, TypeError, KeyError, RuntimeError, ImportError) as exc:
            results[asset_id] = {'status': 'blocked', 'reason': str(exc)}
    atomic_write_json(output / 'migration.json', {'assets': results}, allow_nan=False)
    return results
