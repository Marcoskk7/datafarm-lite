"""Software-only resource migration tests; not production simulation evidence."""
from __future__ import annotations

import io
import json
from pathlib import Path
import tarfile

import pytest

from datafarm.entry import reproduction_resources as rr
from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.store import ArtifactStore


def dataset(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    store = ArtifactStore(source / 'store')
    leaf = store.put_bytes('mesh', b'actual-mesh-bytes', media_type='model/stl')
    child = store.put_json('evidence', {'files': [leaf.to_dict()]})
    root = store.put_json('episode', {'evidence': child.to_dict()})
    (source / 'episode-ref.json').write_text(json.dumps(root.to_dict()), encoding='utf-8')
    (source / 'assets').mkdir()
    (source / 'assets' / 'robot.urdf').write_bytes(b'<robot/>')
    selection = {'schema': rr.SELECTION, 'artifact_stores': [{'root': 'smoke', 'relative_path': 'store'}],
                 'resources': [{'id': 'episode', 'type': 'episode-reference', 'root': 'smoke',
                                'relative_path': 'episode-ref.json', 'dependencies': ['assets']},
                               {'id': 'assets', 'type': 'robot', 'root': 'smoke',
                                'relative_path': 'assets', 'tree': True}],
                 'locator_mappings': [{'original': '/old/robot-package', 'root': 'smoke', 'relative_path': 'assets'}]}
    roots = {'smoke': source}
    return source, store, leaf, selection, roots


def rehash(manifest):
    manifest['manifest_sha256'] = rr._digest({k: v for k, v in manifest.items() if k != 'manifest_sha256'})


def write_archive(path, manifest, members):
    with tarfile.open(path, 'w') as tar:
        encoded = rr._encoded(manifest)
        info = tarfile.TarInfo('manifest.json')
        info.size = len(encoded)
        tar.addfile(info, io.BytesIO(encoded))
        for name, data, kind in members:
            info = tarfile.TarInfo(name)
            if kind == 'file':
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            else:
                info.type = tarfile.SYMTYPE if kind == 'symlink' else tarfile.LNKTYPE
                info.linkname = '../escape'
                tar.addfile(info)


def test_recursive_closure_pack_restore_bindings(tmp_path):
    source, store, leaf, selection, roots = dataset(tmp_path)
    manifest = rr.build_manifest(selection, roots)
    assert len(manifest['resources']) == 5
    assert rr.build_manifest(selection, roots) == manifest
    assert rr.verify_manifest(manifest, roots)['status'] == 'PASS'
    assert ArtifactRef.from_dict(next(r['artifact_ref'] for r in manifest['resources'] if r.get('artifact_ref'))) 
    archive = tmp_path / 'backup.tar'
    assert rr.pack_resources(manifest, roots, archive)['status'] == 'PASS'
    assert rr.pack_resources(manifest, roots, archive)['reused']
    assert rr.inspect_archive(archive) == manifest
    destination = tmp_path / 'restored'
    assert rr.restore_resources(archive, destination)['status'] == 'PASS'
    moved = rr.roots_from_json({'smoke': str(destination / 'payload' / 'smoke')})
    assert rr.verify_manifest(manifest, moved)['status'] == 'PASS'
    bindings = rr.deployment_bindings(manifest, moved)
    assert bindings['frozen_bytes_rewritten'] is False
    assert bindings['locator_mappings'] == [{'original': '/old/robot-package',
                                           'physical_path': str((moved['smoke'] / 'assets').resolve())}]
    assert ArtifactStore(moved['smoke'] / 'store').load_bytes(leaf) == b'actual-mesh-bytes'
    # Original source is not needed for restored reads.
    source.rename(tmp_path / 'source-hidden')
    assert rr.verify_manifest(manifest, moved)['status'] == 'PASS'
    assert rr.restore_resources(archive, destination, resume=True)['reused']
    with pytest.raises(rr.ResourceError, match='destination exists'):
        rr.restore_resources(archive, destination)


@pytest.mark.parametrize('bad', ['../x', '/x', 'C:/x', 'a\\b', 'a/../b', 'a//b', 'a/./b',
                                 'CON', 'x:ads', 'trailing.', 'space ', '.', 'a\x00b'])
def test_safe_relative_paths(bad):
    with pytest.raises(rr.ResourceError):
        rr.relative_path(bad)


def test_missing_recursive_ref_and_corrupt_store(tmp_path):
    _, store, leaf, selection, roots = dataset(tmp_path)
    path = store._path(leaf.sha256, leaf.media_type)
    path.unlink()
    with pytest.raises(rr.ResourceError, match='missing recursive'):
        rr.build_manifest(selection, roots)
    path.write_bytes(b'corrupt')
    with pytest.raises(rr.ResourceError, match='corrupt ArtifactStore'):
        rr.build_manifest(selection, roots)


def test_manifest_hash_and_edges_fail_closed(tmp_path):
    _, _, _, selection, roots = dataset(tmp_path)
    manifest = rr.build_manifest(selection, roots)
    manifest['resources'][0]['file_size'] += 1
    with pytest.raises(rr.ResourceError, match='identity mismatch'):
        rr.verify_manifest(manifest, roots)
    rehash(manifest)
    assert rr.verify_manifest(manifest, roots)['status'] == 'FAIL'
    manifest = rr.build_manifest(selection, roots)
    row = next(r for r in manifest['resources'] if r['id'] == 'episode')
    row['dependencies'] = []
    rehash(manifest)
    assert rr.verify_manifest(manifest, roots)['status'] == 'FAIL'


def test_symlinks_refused(tmp_path, monkeypatch):
    source, _, _, selection, roots = dataset(tmp_path)
    target = source / 'assets' / 'robot.urdf'
    target.unlink()
    outside = tmp_path / 'outside'
    outside.write_bytes(b'<robot/>')
    try:
        target.symlink_to(outside)
    except OSError:
        # On unprivileged Windows, exercise the policy branch with a test double;
        # the same test uses an actual filesystem symlink on WSL/Linux.
        target.write_bytes(b'<robot/>')
        original = Path.is_symlink
        monkeypatch.setattr(Path, 'is_symlink', lambda p: p == target or original(p))
    with pytest.raises(rr.ResourceError, match='symlink'):
        rr.build_manifest(selection, roots)


def test_directory_symlink_refused(tmp_path, monkeypatch):
    source, _, _, selection, roots = dataset(tmp_path)
    outside = tmp_path / 'outside'
    outside.mkdir()
    try:
        (source / 'assets' / 'link').symlink_to(outside, target_is_directory=True)
    except OSError:
        target = source / 'assets' / 'link'
        target.mkdir()
        original = Path.is_symlink
        monkeypatch.setattr(Path, 'is_symlink', lambda p: p == target or original(p))
    with pytest.raises(rr.ResourceError, match='symlink'):
        rr.build_manifest(selection, roots)


def test_unknown_license_protected_no_git(tmp_path):
    source, _, _, selection, roots = dataset(tmp_path)
    manifest = rr.build_manifest(selection, roots)
    with pytest.raises(rr.ResourceError, match='redistribution'):
        rr.pack_resources(manifest, roots, tmp_path / 'public.tar', visibility='public')
    (source / 'frozen').mkdir()
    (source / 'frozen' / 'judge.py').write_bytes(b'opaque test fixture')
    selection['resources'].append({'id': 'judge', 'type': 'frozen-judge', 'root': 'smoke',
                                   'relative_path': 'frozen/judge.py', 'dependencies': ['episode']})
    manifest = rr.build_manifest(selection, roots)
    assert all(r['access'] == 'protected' for r in manifest['resources'])
    with pytest.raises(rr.ResourceError, match='include-protected'):
        rr.pack_resources(manifest, roots, tmp_path / 'private.tar')
    assert rr.pack_resources(manifest, roots, tmp_path / 'private.tar', include_protected=True)['status'] == 'PASS'
    checkout = tmp_path / 'checkout'
    checkout.mkdir()
    (checkout / '.git').write_text('gitdir: elsewhere')
    with pytest.raises(rr.ResourceError, match='Git checkout'):
        rr.pack_resources(manifest, roots, checkout / 'private.tar', include_protected=True)
    with pytest.raises(rr.ResourceError, match='Git checkout'):
        rr.restore_resources(tmp_path / 'private.tar', checkout / 'restored')


@pytest.mark.parametrize('bad', ['.env', '.ssh/key', 'credentials.json', 'config.toml', 'tls.key'])
def test_credentials_not_read(tmp_path, bad):
    _, _, _, selection, roots = dataset(tmp_path)
    selection['resources'] = [{'id': 'credential', 'type': 'file', 'root': 'smoke', 'relative_path': bad}]
    with pytest.raises(rr.ResourceError, match='credential/Git'):
        rr.build_manifest(selection, roots)


@pytest.mark.parametrize('metadata', [{'password': 'secret'}, {'source': 'https://site/file?token=secret'},
                                     {'source': 'https://user:secret@site/file'}])
def test_credentials_metadata_refused(tmp_path, metadata):
    _, _, _, selection, roots = dataset(tmp_path)
    selection['resources'][0].update(metadata)
    with pytest.raises(rr.ResourceError):
        rr.build_manifest(selection, roots)


def test_missing_resource_records_blocked(tmp_path):
    _, _, _, selection, roots = dataset(tmp_path)
    selection['resources'].append({'id': 'historical-source', 'type': 'source-snapshot', 'root': 'smoke',
                                   'relative_path': 'missing.py', 'availability': 'MISSING',
                                   'sha256': 'a' * 64, 'reason': 'Recover exact historical Git object; do not substitute main.'})
    manifest = rr.build_manifest(selection, roots)
    assert rr.verify_manifest(manifest, roots)['status'] == 'BLOCKED'
    with pytest.raises(rr.ResourceError, match='BLOCKED'):
        rr.pack_resources(manifest, roots, tmp_path / 'bad.tar')


def test_pack_interruption_safe_restart(tmp_path):
    _, _, _, selection, roots = dataset(tmp_path)
    manifest = rr.build_manifest(selection, roots)
    archive = tmp_path / 'backup.tar'
    with pytest.raises(rr.ResourceError, match='injected pack'):
        rr.pack_resources(manifest, roots, archive, fail_after=2)
    assert not archive.exists()
    assert (tmp_path / '.backup.tar.partial').exists()
    assert rr.pack_resources(manifest, roots, archive)['status'] == 'PASS'
    log = (tmp_path / 'backup.tar.operations.jsonl').read_text()
    assert 'INCOMPLETE' in log and 'PASS' in log


def test_restore_interruption_resume_and_tampering(tmp_path):
    _, _, _, selection, roots = dataset(tmp_path)
    manifest = rr.build_manifest(selection, roots)
    archive, destination = tmp_path / 'backup.tar', tmp_path / 'restored'
    rr.pack_resources(manifest, roots, archive)
    with pytest.raises(rr.ResourceError, match='injected restore'):
        rr.restore_resources(archive, destination, fail_after=2)
    assert not destination.exists()
    stage = tmp_path / f'.restored.restore-{manifest["manifest_sha256"][:16]}'
    assert not (stage / 'restore-receipt.json').exists()
    with pytest.raises(rr.ResourceError, match='explicitly --resume'):
        rr.restore_resources(archive, destination)
    assert rr.restore_resources(archive, destination, resume=True)['status'] == 'PASS'
    (destination / 'payload' / 'smoke' / 'episode-ref.json').write_bytes(b'changed')
    with pytest.raises(rr.ResourceError, match='changed bytes'):
        rr.restore_resources(archive, destination, resume=True)


@pytest.mark.parametrize('member,kind', [('../escape', 'file'), ('/tmp/escape', 'file'),
                                       ('payload/smoke/assets/robot.urdf', 'symlink'),
                                       ('payload/smoke/assets/robot.urdf', 'hardlink')])
def test_malicious_archive_no_extraction(tmp_path, member, kind):
    _, _, _, selection, roots = dataset(tmp_path)
    manifest = rr.build_manifest(selection, roots)
    archive = tmp_path / 'malicious.tar'
    write_archive(archive, manifest, [(member, b'bad', kind)])
    with pytest.raises(rr.ResourceError):
        rr.restore_resources(archive, tmp_path / 'restored')
    assert not (tmp_path / 'restored').exists()
    assert not (tmp_path / 'escape').exists()


def test_archive_payload_tamper_duplicate_and_incomplete(tmp_path):
    _, _, _, selection, roots = dataset(tmp_path)
    manifest = rr.build_manifest(selection, roots)
    row = manifest['resources'][0]
    name = f"payload/{row['root']}/{row['relative_path']}"
    data = rr._member(roots, row['root'], row['relative_path']).read_bytes()
    for index, members in enumerate([[(name, b'x' * len(data), 'file')],
                                      [(name, data, 'file'), (name, data, 'file')], []]):
        archive = tmp_path / f'bad-{index}.tar'
        write_archive(archive, manifest, members)
        with pytest.raises(rr.ResourceError):
            rr.inspect_archive(archive)


def test_existing_outputs_not_overwritten_and_cli(tmp_path, capsys):
    _, _, _, selection, roots = dataset(tmp_path)
    selection_path, roots_path, manifest_path = [tmp_path / x for x in ('selection.json', 'roots.json', 'manifest.json')]
    selection_path.write_text(json.dumps(selection))
    roots_path.write_text(json.dumps({k: str(v) for k, v in roots.items()}))
    args = ['manifest', '--selection', str(selection_path), '--roots', str(roots_path), '--output', str(manifest_path)]
    assert rr.main(args) == 0
    initial = manifest_path.read_bytes()
    assert rr.main(args) == 0 and manifest_path.read_bytes() == initial
    assert rr.main(['verify', '--manifest', str(manifest_path), '--roots', str(roots_path)]) == 0
    selection['resources'][0]['version'] = 'different'
    selection_path.write_text(json.dumps(selection))
    assert rr.main(args) == 2 and manifest_path.read_bytes() == initial
    assert 'existing output differs' in capsys.readouterr().err


def test_duplicate_case_paths_unknown_fields_and_pins(tmp_path):
    source, _, _, selection, roots = dataset(tmp_path)
    selection['resources'][0]['sha256'] = '0' * 64
    with pytest.raises(rr.ResourceError, match='pin mismatch'):
        rr.build_manifest(selection, roots)
    del selection['resources'][0]['sha256']
    selection['unknown'] = True
    with pytest.raises(rr.ResourceError, match='invalid fields'):
        rr.build_manifest(selection, roots)
    del selection['unknown']
    selection['resources'].append({'id': 'collision', 'type': 'file', 'root': 'smoke',
                                   'relative_path': 'ASSETS/robot.urdf'})
    with pytest.raises(rr.ResourceError, match='case-colliding'):
        rr.build_manifest(selection, roots)


def test_locator_requires_covered_target(tmp_path):
    _, _, _, selection, roots = dataset(tmp_path)
    selection['locator_mappings'][0]['relative_path'] = 'outside-unselected'
    with pytest.raises(rr.ResourceError, match='not covered'):
        rr.build_manifest(selection, roots)


def test_atomic_publication_never_overwrites_empty_directory(tmp_path):
    stage, destination = tmp_path / 'stage', tmp_path / 'existing'
    stage.mkdir()
    destination.mkdir()
    with pytest.raises((OSError, rr.ResourceError)):
        rr._publish_directory(stage, destination)
    assert stage.is_dir() and destination.is_dir()



def test_standalone_frozen_raw_bytes_resolve_without_store(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'frozen').mkdir()
    # Intentionally noncanonical JSON, preserve bytes and hash exactly.
    raw = b'{ "controls" : [] }\n'
    digest = rr.hashlib.sha256(raw).hexdigest()
    (source / 'frozen' / 'controls.json').write_bytes(raw)
    (source / 'frozen' / 'freeze.json').write_text(json.dumps({
        'controls': {'kind': 'judge-controls', 'sha256': digest, 'media_type': 'application/json'}}))
    selection = {'schema': rr.SELECTION, 'artifact_stores': [],
                 'resources': [{'id':'bundle', 'type':'frozen-judge', 'root':'run',
                                'relative_path':'frozen', 'tree':True}]}
    roots = {'run':source}
    manifest = rr.build_manifest(selection, roots)
    assert rr.verify_manifest(manifest, roots)['status'] == 'PASS'
    archive = tmp_path / 'private.tar'
    rr.pack_resources(manifest, roots, archive, include_protected=True)
    rr.restore_resources(archive, tmp_path / 'restored')
    assert (tmp_path / 'restored' / 'payload' / 'run' / 'frozen' / 'controls.json').read_bytes() == raw
    assert not (source / 'store').exists()


def test_standalone_binary_requires_matching_type(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    raw = b'opaque bytes'
    digest = rr.hashlib.sha256(raw).hexdigest()
    ref = {'kind':'image', 'sha256':digest, 'media_type':'image/png'}
    (source / 'image.bin').write_bytes(raw)
    (source / 'root.json').write_text(json.dumps({'ref':ref}))
    selection = {'schema':rr.SELECTION,'artifact_stores':[], 'resources':[
        {'id':'image','type':'image','root':'run','relative_path':'image.bin'},
        {'id':'root','type':'json','root':'run','relative_path':'root.json'}]}
    with pytest.raises(rr.ResourceError, match='missing recursive'):
        rr.build_manifest(selection, {'run':source})
    selection['resources'][0]['artifact_ref'] = ref
    assert rr.verify_manifest(rr.build_manifest(selection, {'run':source}), {'run':source})['status'] == 'PASS'
    selection['resources'][0]['artifact_ref'] = dict(ref, media_type='image/jpeg')
    with pytest.raises(rr.ResourceError, match='missing recursive'):
        rr.build_manifest(selection, {'run':source})


def test_artifact_extra_fields_do_not_create_arbitrary_hash_edges(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'root.json').write_text(json.dumps({'kind':'source', 'sha256':'a'*64,'other':'provenance'}))
    selection = {'schema':rr.SELECTION,'artifact_stores':[], 'resources':[
        {'id':'root','type':'json','root':'run','relative_path':'root.json'}]}
    manifest = rr.build_manifest(selection, {'run':source})
    assert manifest['resources'][0]['dependencies'] == []


def test_unowned_partial_preserved(tmp_path):
    _, _, _, selection, roots = dataset(tmp_path)
    manifest = rr.build_manifest(selection, roots)
    partial = tmp_path / '.backup.tar.partial'
    partial.write_bytes(b'user data')
    with pytest.raises(rr.ResourceError, match='unowned'):
        rr.pack_resources(manifest, roots, tmp_path / 'backup.tar')
    assert partial.read_bytes() == b'user data'



def test_completed_restore_rejects_unlisted_shadow_content(tmp_path):
    _, _, _, selection, roots = dataset(tmp_path)
    manifest = rr.build_manifest(selection, roots)
    archive = tmp_path / 'backup.tar'
    rr.pack_resources(manifest, roots, archive)
    destination = tmp_path / 'restored'
    rr.restore_resources(archive, destination)
    (destination / 'payload' / 'smoke' / 'assets' / 'unlisted.py').write_bytes(b'not selected')
    with pytest.raises(rr.ResourceError, match='unexpected content'):
        rr.restore_resources(archive, destination, resume=True)


def test_restore_resume_rejects_unknown_staging_bytes(tmp_path):
    _, _, _, selection, roots = dataset(tmp_path)
    manifest = rr.build_manifest(selection, roots)
    archive = tmp_path / 'backup.tar'
    rr.pack_resources(manifest, roots, archive)
    destination = tmp_path / 'restored'
    with pytest.raises(rr.ResourceError, match='injected'):
        rr.restore_resources(archive, destination, fail_after=1)
    stage = tmp_path / f'.restored.restore-{manifest["manifest_sha256"][:16]}'
    (stage / 'unlisted.txt').write_bytes(b'keep me')
    with pytest.raises(rr.ResourceError, match='unexpected content'):
        rr.restore_resources(archive, destination, resume=True)
    assert (stage / 'unlisted.txt').read_bytes() == b'keep me'


def test_public_archive_requires_explicit_license_and_scope(tmp_path):
    _, _, _, selection, roots = dataset(tmp_path)
    for row in selection['resources']:
        row.update(access='public', license='MIT', redistribution_allowed=True)
    manifest = rr.build_manifest(selection, roots)
    # Automatically discovered dependencies default private/UNKNOWN; explicitly
    # identify and authorize every resource before publication.
    with pytest.raises(rr.ResourceError, match='redistribution'):
        rr.pack_resources(manifest, roots, tmp_path / 'public.tar', visibility='public')
    for row in manifest['resources']:
        row.update(access='public', license='MIT', redistribution_allowed=True)
    rehash(manifest)
    assert rr.pack_resources(manifest, roots, tmp_path / 'public.tar', visibility='public')['status'] == 'PASS'


def test_restore_copying_interruption_reuses_exact_manifest(tmp_path):
    _, _, _, selection, roots = dataset(tmp_path)
    manifest = rr.build_manifest(selection, roots)
    archive = tmp_path / 'backup.tar'
    rr.pack_resources(manifest, roots, archive)
    destination = tmp_path / 'restored'
    with pytest.raises(rr.ResourceError, match='injected'):
        rr.restore_resources(archive, destination, fail_after=1)
    stage = tmp_path / f'.restored.restore-{manifest["manifest_sha256"][:16]}'
    row = next(r for r in manifest['resources'] if not (stage / 'payload' / r['root'] / r['relative_path']).exists())
    target = stage / 'payload' / row['root'] / row['relative_path']
    target.parent.mkdir(parents=True, exist_ok=True)
    (target.parent / ('.' + target.name + '.copying')).write_bytes(b'truncated copy')
    assert rr.restore_resources(archive, destination, resume=True)['status'] == 'PASS'


def test_strict_json_duplicate_and_nonfinite(tmp_path):
    with pytest.raises(rr.ResourceError, match='duplicate'):
        rr._json_load(b'{"schema":"x","schema":"y"}')
    with pytest.raises(rr.ResourceError, match='nonfinite'):
        rr._json_load(b'{"size":NaN}')


def test_archive_limit_checks_before_payload(tmp_path):
    _, _, _, selection, roots = dataset(tmp_path)
    manifest = rr.build_manifest(selection, roots)
    archive = tmp_path / 'backup.tar'
    rr.pack_resources(manifest, roots, archive)
    with pytest.raises(rr.ResourceError, match='resource limits'):
        rr.inspect_archive(archive, max_bytes=1)
    with pytest.raises(rr.ResourceError, match='resource limits'):
        rr.inspect_archive(archive, max_files=1)



def test_missing_external_resource_does_not_probe_unbound_root(tmp_path):
    _, _, _, selection, roots = dataset(tmp_path)
    selection['resources'].append({'id':'server-only', 'type':'historical-input',
                                   'root':'oldserver', 'relative_path':'run1206/input.json',
                                   'availability':'UNKNOWN','reason':'Server unavailable; explicitly recover original input.'})
    manifest = rr.build_manifest(selection, roots)
    assert rr.verify_manifest(manifest, roots)['status'] == 'BLOCKED'


def test_unicode_tree_member_keeps_portable_identity(tmp_path):
    source, _, _, selection, roots = dataset(tmp_path)
    (source / 'assets' / '\u673a\u5668\u4eba.urdf').write_bytes(b'<robot/>')
    manifest = rr.build_manifest(selection, roots)
    assert rr.verify_manifest(manifest, roots)['status'] == 'PASS'
    row = next(row for row in manifest['resources'] if '\u673a\u5668' in row['relative_path'])
    assert row['id'].startswith('assets/') and len(row['id']) == len('assets/') + 64



def test_unowned_restore_stage_not_modified(tmp_path):
    _, _, _, selection, roots = dataset(tmp_path)
    manifest = rr.build_manifest(selection, roots)
    archive = tmp_path / 'backup.tar'
    rr.pack_resources(manifest, roots, archive)
    stage = tmp_path / f'.restored.restore-{manifest["manifest_sha256"][:16]}'
    stage.mkdir()
    (stage / 'user.txt').write_bytes(b'keep')
    with pytest.raises(rr.ResourceError, match='unowned'):
        rr.restore_resources(archive, tmp_path / 'restored', resume=True)
    assert [p.name for p in stage.iterdir()] == ['user.txt']



def test_restore_resume_after_link_before_temp_cleanup(tmp_path):
    _, _, _, selection, roots = dataset(tmp_path)
    manifest = rr.build_manifest(selection, roots)
    archive = tmp_path / 'backup.tar'
    rr.pack_resources(manifest, roots, archive)
    destination = tmp_path / 'restored'
    with pytest.raises(rr.ResourceError, match='injected'):
        rr.restore_resources(archive, destination, fail_after=1)
    stage = tmp_path / f'.restored.restore-{manifest["manifest_sha256"][:16]}'
    row = manifest['resources'][0]
    target = stage / 'payload' / row['root'] / row['relative_path']
    assert target.exists()
    (target.parent / ('.' + target.name + '.copying')).write_bytes(target.read_bytes())
    assert rr.restore_resources(archive, destination, resume=True)['status'] == 'PASS'
