"""Explicit resource closure, byte-preserving backups and deployment locators.

Standard library only. Reuses ArtifactRef and ArtifactStore layout without
constructing writable stores, changing frozen IR or discovering external roots.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import sys
import tarfile
import tempfile

from datafarm.kernel.artifacts import ArtifactRef
from datafarm.kernel.file_lock import exclusive_lock
from datafarm.kernel.io import canonical_json_bytes, is_sha256, sha256_file, utc_now

MANIFEST = 'datafarm.reproduction-resources/1'
SELECTION = 'datafarm.reproduction-selection/1'
BINDINGS = 'datafarm.reproduction-bindings/1'
_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/+-]{0,511}')
_ROOT = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}')
AVAILABILITY = {'AVAILABLE', 'MISSING', 'BLOCKED', 'UNKNOWN'}
ROW_KEYS = {'id', 'type', 'root', 'relative_path', 'source', 'version', 'license',
            'acquisition_method', 'required_by', 'dependencies', 'availability',
            'sha256', 'file_size', 'reason', 'access', 'redistribution_allowed', 'artifact_ref'}


class ResourceError(ValueError):
    """Fail-closed input/integrity error, never exposing resource contents."""


def _object(value, keys, required, label):
    if not isinstance(value, dict) or set(value) - keys or required - set(value):
        raise ResourceError(f'{label}: invalid fields')
    return value


def _text(value, label):
    if not isinstance(value, str) or not value or '\x00' in value:
        raise ResourceError(f'{label}: expected nonempty text')
    return value


def _ident(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ResourceError('invalid resource ID')
    return value


def relative_path(value):
    """One portable spelling; no drive, ADS, traversal or reserved names."""
    text = _text(value, 'relative_path')
    path = PurePosixPath(text)
    if (path.is_absolute() or '\\' in text or ':' in text or text != path.as_posix()
            or not path.parts or any(p in {'.', '..'} or p.endswith((' ', '.')) for p in path.parts)):
        raise ResourceError('unsafe relative path')
    reserved = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)),
                *(f'LPT{i}' for i in range(1, 10))}
    for part in path.parts:
        if part.split('.')[0].upper() in reserved or any(ord(c) < 32 or c in '<>"|?*' for c in part):
            raise ResourceError('nonportable path')
    return text


def _secret_name(relative):
    for part in PurePosixPath(relative).parts:
        lower = part.lower()
        if (lower in {'.git', '.ssh', 'credentials', 'credentials.json', 'credentials.toml',
                      'id_rsa', 'id_ed25519', 'config.toml'} or lower == '.env'
                or lower.startswith('.env.') or lower.endswith(('.pem', '.key'))):
            raise ResourceError(f'credential/Git path excluded: {relative}')


def _safe_metadata(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key).lower() in {'api_key', 'access_token', 'refresh_token', 'password',
                                    'private_key', 'authorization'} and item not in (None, '', 'UNKNOWN', 'REDACTED'):
                raise ResourceError('credential-bearing input excluded')
            _safe_metadata(item)
    elif isinstance(value, list):
        for item in value:
            _safe_metadata(item)
    elif isinstance(value, str):
        if (re.search(r'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----', value)
                or re.search(r'https?://[^\s]*[?&](?:token|key|signature|x-amz-signature|api_key)=', value, re.I)
                or re.search(r'https?://[^/\s]+:[^/\s]+@', value)):
            raise ResourceError('credential-bearing URL/key excluded')


def _json_load(encoded):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ResourceError('duplicate JSON key')
            result[key] = value
        return result
    def nonfinite(_):
        raise ResourceError('nonfinite JSON')
    try:
        return json.loads(encoded, object_pairs_hook=unique, parse_constant=nonfinite)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ResourceError('invalid JSON document') from exc


def _read_json(path):
    return _json_load(Path(path).read_bytes())


def _encoded(value):
    return canonical_json_bytes(value) + b'\n'


def _digest(value):
    return hashlib.sha256(canonical_json_bytes(value)).hexdigest()


def _no_links(path):
    for item in (path, *path.parents):
        if item.is_symlink() or getattr(item, 'is_junction', lambda: False)():
            raise ResourceError('symlink/junction path refused')


def _new_file(path, data):
    """Atomic exclusive creation or identical reuse; never publish partial bytes."""
    path = Path(path).absolute()
    _no_links(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=f'.{path.name}.', suffix='.writing', dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, 'wb') as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.link(temporary, path)
        except FileExistsError:
            if not path.is_file() or path.read_bytes() != data:
                raise ResourceError('existing output differs; use a new path') from None
    finally:
        temporary.unlink(missing_ok=True)


def roots_from_json(value):
    if not isinstance(value, dict) or not value:
        raise ResourceError('roots must be an explicit nonempty name/path mapping')
    result = {}
    for name, raw in value.items():
        if not isinstance(name, str) or not _ROOT.fullmatch(name):
            raise ResourceError('invalid root name')
        path = Path(_text(raw, 'root'))
        if not path.is_absolute() or path.is_symlink():
            raise ResourceError('root must be absolute and not a symlink')
        _no_links(path)
        path = path.resolve(strict=True)
        if not path.is_dir():
            raise ResourceError('root must be a directory')
        result[name] = path
    return result


def _member(roots, root, relative):
    relative_path(relative)
    if root not in roots:
        raise ResourceError(f'unbound resource root: {root}')
    base = Path(roots[root])
    _no_links(base)
    if not base.is_absolute() or base.is_symlink():
        raise ResourceError('invalid root binding')
    current = base
    for part in PurePosixPath(relative).parts:
        current /= part
        if current.is_symlink() or getattr(current, 'is_junction', lambda: False)():
            raise ResourceError(f'symlink/junction resource refused: {root}/{relative}')
    if not current.resolve().is_relative_to(base.resolve()):
        raise ResourceError('resource escapes root')
    return current


def _refs(value):
    """Only an actual ArtifactRef shape is an edge, not arbitrary SHA fields."""
    if isinstance(value, dict):
        if 'kind' in value and 'sha256' in value and set(value) <= {'kind', 'sha256', 'media_type'}:
            if (not isinstance(value['kind'], str) or not is_sha256(value['sha256'])
                    or not isinstance(value.get('media_type', 'application/json'), str)
                    or '/' not in value.get('media_type', 'application/json')):
                raise ResourceError('invalid ArtifactRef')
            yield ArtifactRef.from_dict(value)
        else:
            for item in value.values():
                yield from _refs(item)
    elif isinstance(value, list):
        for item in value:
            yield from _refs(item)


def _file_refs(path):
    if path.suffix.lower() == '.json':
        value = _read_json(path)
        _safe_metadata(value)
        return list(_refs(value))
    return []


def _store(store):
    _object(store, {'root', 'relative_path'}, {'root', 'relative_path'}, 'artifact store')
    if not _ROOT.fullmatch(_text(store['root'], 'root')):
        raise ResourceError('invalid store root')
    relative_path(store['relative_path'])
    return store


def _artifact_member(store, ref):
    # The exact ArtifactStore._path convention, with no store creation side effects.
    suffix = '.json' if ref.media_type == 'application/json' else '.blob'
    return store['root'], f"{store['relative_path']}/sha256/{ref.sha256[:2]}/{ref.sha256}{suffix}"



def _ref_media_matches(row, ref):
    declared = row.get('artifact_ref')
    if declared is not None:
        return declared.get('sha256') == ref.sha256 and declared.get('media_type', 'application/json') == ref.media_type
    suffix = PurePosixPath(row['relative_path']).suffix.lower()
    if ref.media_type == 'application/json':
        return suffix == '.json'
    # .blob is ArtifactStore's opaque exact-byte carrier. Other standalone
    # binaries must declare artifact_ref with their precise media type.
    return suffix == '.blob'

def build_manifest(selection, roots):
    _object(selection, {'schema', 'resources', 'artifact_stores', 'locator_mappings'},
            {'schema', 'resources', 'artifact_stores'}, 'selection')
    if selection['schema'] != SELECTION or not isinstance(selection['resources'], list):
        raise ResourceError('invalid selection schema')
    _safe_metadata(selection)
    if not isinstance(selection['artifact_stores'], list):
        raise ResourceError('artifact_stores must be a list')
    stores = [_store(item) for item in selection['artifact_stores']]
    rows, groups, locations, queue = {}, {}, {}, []

    def add(raw):
        row = dict(raw)
        row.pop('tree', None)
        _text(row['type'], 'type')
        if not _ROOT.fullmatch(_text(row['root'], 'root')):
            raise ResourceError('invalid root name')
        _ident(row['id'])
        if row['id'] in rows or row['id'] in groups:
            raise ResourceError('duplicate resource ID')
        relative_path(row['relative_path'])
        _secret_name(row['relative_path'])
        location = (row['root'], row['relative_path'].casefold())
        if location in locations:
            raise ResourceError('duplicate or case-colliding resource path')
        for key, default in {'source': 'UNKNOWN', 'version': 'UNKNOWN', 'license': 'UNKNOWN',
                             'acquisition_method': 'explicit-local-selection', 'availability': 'AVAILABLE',
                             'reason': '', 'access': 'private', 'redistribution_allowed': False}.items():
            row.setdefault(key, default)
        for key in ('required_by', 'dependencies'):
            if not isinstance(row.get(key, []), list):
                raise ResourceError('dependencies/required_by must be lists')
        row['required_by'] = list(row.get('required_by', []))
        row['dependencies'] = list(row.get('dependencies', []))
        if row['availability'] not in AVAILABILITY:
            raise ResourceError('invalid availability')
        if any(part.startswith('.') and part.endswith('.copying') for part in PurePosixPath(row['relative_path']).parts):
            raise ResourceError('reserved restore staging filename')
        if any('judge' in p.lower() or 'frozen' in p.lower() for p in PurePosixPath(row['relative_path']).parts):
            row['access'] = 'protected'
        if row['availability'] == 'AVAILABLE':
            path = _member(roots, row['root'], row['relative_path'])
            if not path.is_file() or not stat.S_ISREG(path.stat().st_mode):
                raise ResourceError(f"missing/nonregular selected resource: {row['id']}")
            digest, size = sha256_file(path), path.stat().st_size
            if row.get('sha256') not in (None, digest) or row.get('file_size') not in (None, size):
                raise ResourceError(f"selected resource pin mismatch: {row['id']}")
            row['sha256'], row['file_size'] = digest, size
            queue.append(row)
        else:
            row.setdefault('sha256', None)
            row.setdefault('file_size', None)
            if not row['reason']:
                raise ResourceError('unavailable resource requires recovery reason')
        rows[row['id']], locations[location] = row, row['id']
        return row

    for raw in selection['resources']:
        _object(raw, ROW_KEYS | {'tree'}, {'id', 'type', 'root', 'relative_path'}, 'resource')
        if type(raw.get('tree', False)) is not bool:
            raise ResourceError('tree must be boolean')
        if not raw.get('tree'):
            add(raw)
            continue
        parent = _member(roots, raw['root'], raw['relative_path'])
        _secret_name(raw['relative_path'])
        if not parent.is_dir():
            raise ResourceError('selected tree is not a directory')
        group = _ident(raw['id'])
        if group in groups or group in rows:
            raise ResourceError('duplicate tree ID')
        groups[group] = []
        for path in sorted(parent.rglob('*')):
            relative = path.relative_to(roots[raw['root']]).as_posix()
            _member(roots, raw['root'], relative)
            _secret_name(relative)
            if path.is_dir():
                continue
            member_id = hashlib.sha256(path.relative_to(parent).as_posix().encode()).hexdigest()
            row = add(dict(raw, id=f"{group}/{member_id}", relative_path=relative))
            groups[group].append(row['id'])
        if not groups[group]:
            raise ResourceError('empty selected tree')
    cursor = 0
    while cursor < len(queue):
        row = queue[cursor]
        cursor += 1
        for ref in _file_refs(_member(roots, row['root'], row['relative_path'])):
            candidates = []
            for store in stores:
                root, relative = _artifact_member(store, ref)
                path = _member(roots, root, relative)
                if path.is_file():
                    if sha256_file(path) != ref.sha256:
                        raise ResourceError(f'corrupt ArtifactStore member: {ref.sha256}')
                    candidates.append((root, relative))
            # Frozen standalone documents are source-bound raw file bytes, not
            # necessarily canonical JSON in ArtifactStore. Resolve only explicitly
            # selected, exact-byte-hash, type-compatible resources as fallback.
            selected = [item for item in rows.values()
                        if item['availability'] == 'AVAILABLE' and item['sha256'] == ref.sha256
                        and _ref_media_matches(item, ref)]
            if candidates:
                root, relative = candidates[0]
                dep = locations.get((root, relative.casefold()))
            elif selected:
                found = sorted(selected, key=lambda item: item['id'])[0]
                root, relative, dep = found['root'], found['relative_path'], found['id']
            else:
                raise ResourceError(f'missing recursive ArtifactRef: {ref.sha256}')
            if dep is None:
                dep = f'artifact:{ref.kind}:{ref.sha256}'
                add({'id': dep, 'type': 'artifact', 'root': root, 'relative_path': relative,
                     'artifact_ref': ref.to_dict(), 'source': f'ArtifactStore:{root}', 'version': ref.sha256,
                     'access': row['access'], 'required_by': [row['id']], 'sha256': ref.sha256})
            rows[dep].setdefault('artifact_ref', ref.to_dict())
            if dep not in row['dependencies']:
                row['dependencies'].append(dep)
            if row['id'] not in rows[dep]['required_by']:
                rows[dep]['required_by'].append(row['id'])
            if row['access'] == 'protected':
                rows[dep]['access'] = 'protected'
    for row in rows.values():
        row['dependencies'] = sorted({member for dep in row['dependencies'] for member in groups.get(dep, [dep])})
        row['required_by'] = sorted(set(row['required_by']))
        if any(dep not in rows for dep in row['dependencies']):
            raise ResourceError('unknown resource dependency')
    changed = True
    while changed:
        changed = False
        for row in rows.values():
            if row['access'] == 'protected':
                for dep in row['dependencies']:
                    if rows[dep]['access'] != 'protected':
                        rows[dep]['access'] = 'protected'
                        changed = True
    manifest = {'schema': MANIFEST, 'resources': sorted(rows.values(), key=lambda row: row['id']),
                'artifact_stores': stores, 'locator_mappings': selection.get('locator_mappings', [])}
    manifest['manifest_sha256'] = _digest(manifest)
    validate_manifest(manifest)
    return manifest


def validate_manifest(manifest):
    _object(manifest, {'schema', 'resources', 'artifact_stores', 'locator_mappings', 'manifest_sha256'},
            {'schema', 'resources', 'artifact_stores', 'locator_mappings', 'manifest_sha256'}, 'manifest')
    if manifest['schema'] != MANIFEST or not isinstance(manifest['resources'], list) or not manifest['resources']:
        raise ResourceError('invalid resource manifest schema')
    if manifest['manifest_sha256'] != _digest({k: v for k, v in manifest.items() if k != 'manifest_sha256'}):
        raise ResourceError('manifest identity mismatch')
    _safe_metadata(manifest)
    resources, paths = {}, set()
    for row in manifest['resources']:
        _object(row, ROW_KEYS, ROW_KEYS - {'artifact_ref'}, 'manifest resource')
        _ident(row['id'])
        if row['id'] in resources:
            raise ResourceError('duplicate resource ID')
        for key in ('type', 'source', 'version', 'license', 'acquisition_method', 'root'):
            _text(row[key], key)
        if not _ROOT.fullmatch(row['root']):
            raise ResourceError('invalid root name')
        relative_path(row['relative_path'])
        _secret_name(row['relative_path'])
        location = (row['root'], row['relative_path'].casefold())
        if location in paths:
            raise ResourceError('duplicate or case-colliding resource path')
        paths.add(location)
        if row['availability'] not in AVAILABILITY or row['access'] not in {'private', 'protected', 'public'}:
            raise ResourceError('invalid availability/access')
        if type(row['redistribution_allowed']) is not bool or not isinstance(row['reason'], str):
            raise ResourceError('invalid resource metadata')
        for key in ('required_by', 'dependencies'):
            if not isinstance(row[key], list) or any(not isinstance(x, str) for x in row[key]):
                raise ResourceError('invalid dependency list')
            if len(set(row[key])) != len(row[key]):
                raise ResourceError('duplicate dependency')
            for value in row[key]:
                _ident(value)
        if row['sha256'] is not None and not is_sha256(row['sha256']):
            raise ResourceError('invalid resource digest')
        if row['file_size'] is not None and (type(row['file_size']) is not int or row['file_size'] < 0):
            raise ResourceError('invalid file size')
        if row['availability'] == 'AVAILABLE' and (row['sha256'] is None or row['file_size'] is None):
            raise ResourceError('available resources require hash and size')
        if row['availability'] != 'AVAILABLE' and not row['reason']:
            raise ResourceError('unavailable resources require reason')
        if 'artifact_ref' in row:
            references = list(_refs(row['artifact_ref']))
            if (set(row['artifact_ref']) - {'kind', 'sha256', 'media_type'}
                    or len(references) != 1 or references[0].sha256 != row['sha256']):
                raise ResourceError('artifact identity mismatch')
        if any('judge' in p.lower() or 'frozen' in p.lower() for p in PurePosixPath(row['relative_path']).parts):
            if row['access'] != 'protected':
                raise ResourceError('Judge/frozen resource must be protected')
        resources[row['id']] = row
    if not isinstance(manifest['artifact_stores'], list) or not isinstance(manifest['locator_mappings'], list):
        raise ResourceError('invalid store/locator lists')
    for store in manifest['artifact_stores']:
        _store(store)
    locators = set()
    for locator in manifest['locator_mappings']:
        _object(locator, {'original', 'root', 'relative_path'}, {'original', 'root', 'relative_path'}, 'locator')
        original = _text(locator['original'], 'original locator')
        if not (original.startswith('/') or re.match(r'^[A-Za-z]:[/\\]', original)):
            raise ResourceError('original locator must be an absolute path')
        if original in locators or not _ROOT.fullmatch(_text(locator['root'], 'root')):
            raise ResourceError('duplicate/invalid locator')
        locators.add(original)
        relative_path(locator['relative_path'])
        _secret_name(locator['relative_path'])
        # A directory locator must be covered by selected descendants, not an arbitrary root escape.
        if not any(row['root'] == locator['root'] and (row['relative_path'] == locator['relative_path']
                   or row['relative_path'].startswith(locator['relative_path'] + '/')) for row in resources.values()):
            raise ResourceError('locator target is not covered by resource manifest')
    for row in resources.values():
        if any(dep not in resources for dep in row['dependencies']):
            raise ResourceError('unknown resource dependency')
        if row['access'] == 'protected' and any(resources[dep]['access'] != 'protected' for dep in row['dependencies']):
            raise ResourceError('protected dependency scope not preserved')
    return manifest


def verify_manifest(manifest, roots):
    validate_manifest(manifest)
    findings = []
    rows = {row['id']: row for row in manifest['resources']}
    for row in manifest['resources']:
        if row['availability'] != 'AVAILABLE':
            findings.append({'id': row['id'], 'status': 'BLOCKED', 'reason': row['reason']})
            continue
        try:
            path = _member(roots, row['root'], row['relative_path'])
            if not path.is_file() or not stat.S_ISREG(path.stat().st_mode):
                raise ResourceError('missing/nonregular file')
            if path.stat().st_size != row['file_size'] or sha256_file(path) != row['sha256']:
                raise ResourceError('hash/size mismatch')
            for ref in _file_refs(path):
                dependencies = [rows[dep] for dep in row['dependencies'] if rows[dep]['sha256'] == ref.sha256]
                if not any(_ref_media_matches(dep, ref) for dep in dependencies):
                    raise ResourceError('recursive ArtifactRef/edge absent from manifest')
            if any(rows[dep]['availability'] != 'AVAILABLE' for dep in row['dependencies']):
                raise ResourceError('dependency unavailable')
            status, reason = 'PASS', ''
        except (OSError, ResourceError) as exc:
            status, reason = 'FAIL', str(exc)
        findings.append({'id': row['id'], 'status': status, 'reason': reason})
    return {'schema': 'datafarm.reproduction-verification/1', 'manifest_sha256': manifest['manifest_sha256'],
            'status': 'FAIL' if any(r['status'] == 'FAIL' for r in findings)
            else 'BLOCKED' if any(r['status'] == 'BLOCKED' for r in findings) else 'PASS',
            'files': len(findings), 'total_bytes': sum(row['file_size'] or 0 for row in rows.values()),
            'resources': findings}


def _outside_git(path):
    for parent in (path.resolve(), *path.resolve().parents):
        if (parent / '.git').exists():
            raise ResourceError('private resource output must be outside a Git checkout')


def _eligible(manifest, visibility, include_protected):
    if visibility not in {'private', 'public'}:
        raise ResourceError('invalid pack visibility')
    for row in manifest['resources']:
        if row['access'] == 'protected' and not include_protected:
            raise ResourceError('protected resources require explicit --include-protected authorization')
        if visibility == 'public' and (row['access'] != 'public' or not row['redistribution_allowed']
                                      or row['license'].upper() in {'UNKNOWN', 'UNVERIFIED'}):
            raise ResourceError('resource not approved for public redistribution')


def _log(path, operation, status, identity, **extra):
    if path.is_symlink():
        raise ResourceError('operation log is a symlink')
    row = {'time': utc_now(), 'operation': operation, 'status': status,
           'manifest_sha256': identity, **extra}
    with path.open('a', encoding='utf-8') as handle:
        os.chmod(path, 0o600)
        handle.write(json.dumps(row, sort_keys=True) + '\n')
        handle.flush()
        os.fsync(handle.fileno())


def _lock_file(path):
    if path.is_symlink():
        raise ResourceError('operation lock is a symlink')
    handle = path.open('a+b')
    os.chmod(path, 0o600)
    return handle


def _publish_directory(stage, destination):
    """Atomic no-replace publication; a competing empty directory is not overwritten."""
    if sys.platform.startswith('linux'):
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        rename = getattr(libc, 'renameat2', None)
        if rename is None:
            raise ResourceError('atomic no-replace directory publication unavailable')
        rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
        rename.restype = ctypes.c_int
        if rename(-100, os.fsencode(stage), -100, os.fsencode(destination), 1):
            raise OSError(ctypes.get_errno(), 'atomic no-replace directory publication failed')
    elif os.name == 'nt':
        stage.rename(destination)  # Windows rejects an existing destination.
    else:
        raise ResourceError('atomic no-replace directory publication unsupported on this platform')


def pack_resources(manifest, roots, output, *, visibility='private', include_protected=False, fail_after=None):
    validate_manifest(manifest)
    _eligible(manifest, visibility, include_protected)
    report = verify_manifest(manifest, roots)
    if report['status'] != 'PASS':
        raise ResourceError(f"closure cannot be packed: {report['status']}")
    output = Path(output).absolute()
    _no_links(output)
    if visibility == 'private':
        _outside_git(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    if output.is_symlink():
        raise ResourceError('archive output is a symlink')
    with _lock_file(output.parent / f'.{output.name}.lock') as lock, exclusive_lock(lock):
        if output.exists():
            existing = inspect_archive(output)
            if existing != manifest:
                raise ResourceError('archive exists with different identity')
            return dict(report, reused=True, archive_sha256=sha256_file(output))
        partial = output.parent / f'.{output.name}.partial'
        identity_path = output.parent / f'.{output.name}.partial-identity.json'
        if partial.exists() and not identity_path.exists():
            raise ResourceError('unowned archive staging exists; use a new output')
        _new_file(identity_path, _encoded({'manifest_sha256': manifest['manifest_sha256']}))
        if partial.is_symlink():
            raise ResourceError('archive staging is a symlink')
        log = output.parent / f'{output.name}.operations.jsonl'
        _log(log, 'pack', 'STARTED', manifest['manifest_sha256'])
        try:
            # A partial archive is never a complete result. Regenerate this named partial only.
            with partial.open('wb') as raw, tarfile.open(fileobj=raw, mode='w') as archive:
                os.chmod(partial, 0o600)
                encoded = _encoded(manifest)
                info = tarfile.TarInfo('manifest.json')
                info.size, info.mode = len(encoded), 0o600
                archive.addfile(info, io.BytesIO(encoded))
                for index, row in enumerate(manifest['resources'], 1):
                    path = _member(roots, row['root'], row['relative_path'])
                    info = tarfile.TarInfo(f"payload/{row['root']}/{row['relative_path']}")
                    info.size, info.mode = row['file_size'], 0o600
                    with path.open('rb') as source:
                        archive.addfile(info, source)
                    if fail_after is not None and index >= fail_after:
                        raise ResourceError('injected pack interruption')
                raw.flush()
                os.fsync(raw.fileno())
            inspect_archive(partial)
            os.link(partial, output)  # Atomic file publication with no replace.
            partial.unlink()
            identity_path.unlink()
            _log(log, 'pack', 'PASS', manifest['manifest_sha256'])
        except BaseException:
            _log(log, 'pack', 'INCOMPLETE', manifest['manifest_sha256'])
            raise
    return dict(report, reused=False, archive_sha256=sha256_file(output))


def inspect_archive(path, *, max_bytes=1 << 40, max_files=1_000_000):
    """Preflight every member/hash; never use tar.extract or extractall."""
    if Path(path).is_symlink():
        raise ResourceError('archive input is a symlink')
    with tarfile.open(path, 'r:*') as archive:
        first = archive.next()
        if first is None or first.name != 'manifest.json' or not first.isfile() or first.size > 16 << 20:
            raise ResourceError('archive must start with bounded regular manifest.json')
        handle = archive.extractfile(first)
        assert handle is not None
        encoded = handle.read()
        manifest = _json_load(encoded)
        validate_manifest(manifest)
        if encoded != _encoded(manifest):
            raise ResourceError('noncanonical archive manifest')
        expected = {f"payload/{row['root']}/{row['relative_path']}": row for row in manifest['resources']
                    if row['availability'] == 'AVAILABLE'}
        if len(expected) > max_files or sum(row['file_size'] for row in expected.values()) > max_bytes:
            raise ResourceError('archive exceeds explicit resource limits')
        seen = set()
        for item in archive:
            if item is first:
                continue
            relative_path(item.name)
            if item.name not in expected or item.name in seen or not item.isfile() or item.sparse:
                raise ResourceError('unexpected/duplicate/nonregular archive member')
            row = expected[item.name]
            if item.size != row['file_size']:
                raise ResourceError('archive member size mismatch')
            handle = archive.extractfile(item)
            assert handle is not None
            digest = hashlib.sha256()
            for block in iter(lambda: handle.read(1 << 20), b''):
                digest.update(block)
            if digest.hexdigest() != row['sha256']:
                raise ResourceError('archive member digest mismatch')
            seen.add(item.name)
        if seen != set(expected):
            raise ResourceError('archive dependency payload incomplete')
    return manifest


def _restored_roots(manifest, destination, *, create=False):
    names = {row['root'] for row in manifest['resources']} | {row['root'] for row in manifest['artifact_stores']}
    roots = {name: destination / 'payload' / name for name in names}
    for root in roots.values():
        if root.is_symlink() or root.parent.is_symlink():
            raise ResourceError('restored root symlink refused')
        if create:
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
    return roots



def _verify_restore_inventory(manifest, directory, *, incomplete=False):
    expected = {f"payload/{row['root']}/{row['relative_path']}" for row in manifest['resources']}
    allowed = {'manifest.json', 'operations.jsonl', 'restore-receipt.json', *expected}
    if incomplete:
        allowed.update(str(PurePosixPath(name).parent / ('.' + PurePosixPath(name).name + '.copying')) for name in expected)
    directories = {str(parent) for name in allowed for parent in PurePosixPath(name).parents if str(parent) != '.'}
    for existing in directory.rglob('*'):
        relative = existing.relative_to(directory).as_posix()
        if existing.is_symlink() or getattr(existing, 'is_junction', lambda: False)():
            raise ResourceError('unexpected symlink in restore directory')
        if (existing.is_dir() and relative not in directories) or (not existing.is_dir() and relative not in allowed):
            raise ResourceError('unexpected content in restore directory')

def restore_resources(archive, destination, *, resume=False, fail_after=None):
    manifest = inspect_archive(archive)
    if any(row['availability'] != 'AVAILABLE' for row in manifest['resources']):
        raise ResourceError('cannot restore an incomplete closure')
    destination = Path(destination).absolute()
    _no_links(destination)
    _outside_git(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_symlink():
        raise ResourceError('restore destination is a symlink')
    identity = manifest['manifest_sha256']
    stage = destination.parent / f'.{destination.name}.restore-{identity[:16]}'
    with _lock_file(destination.parent / f'.{destination.name}.restore.lock') as lock, exclusive_lock(lock):
        if destination.exists():
            marker = destination / 'restore-receipt.json'
            if not resume or not marker.is_file() or marker.is_symlink():
                raise ResourceError('destination exists; refusing overwrite')
            receipt = _read_json(marker)
            if (receipt.get('schema') != 'datafarm.reproduction-restore/1'
                    or receipt.get('manifest_sha256') != identity or receipt.get('status') != 'PASS'
                    or (destination / 'manifest.json').is_symlink()
                    or _read_json(destination / 'manifest.json') != manifest):
                raise ResourceError('destination is not this completed restore')
            _verify_restore_inventory(manifest, destination)
            if verify_manifest(manifest, _restored_roots(manifest, destination))['status'] != 'PASS':
                raise ResourceError('completed restore has changed bytes')
            return dict(receipt, reused=True)
        if stage.is_symlink():
            raise ResourceError('restore staging symlink refused')
        if stage.exists():
            if not resume:
                raise ResourceError('incomplete staging exists; explicitly --resume or use new destination')
            marker = stage / 'manifest.json'
            if not marker.is_file() or marker.is_symlink() or _read_json(marker) != manifest:
                raise ResourceError('unowned or different restore staging; use new destination')
        stage.mkdir(mode=0o700, exist_ok=resume)
        os.chmod(stage, 0o700)
        _new_file(stage / 'manifest.json', _encoded(manifest))
        log = stage / 'operations.jsonl'
        _log(log, 'restore', 'STARTED', identity)
        expected = {f"payload/{row['root']}/{row['relative_path']}": row for row in manifest['resources']}
        _verify_restore_inventory(manifest, stage, incomplete=True)
        try:
            roots = _restored_roots(manifest, stage, create=True)
            seen = set()
            with tarfile.open(archive, 'r:*') as tar:
                first = tar.next()
                if first is None or first.name != 'manifest.json' or first.size > 16 << 20:
                    raise ResourceError('archive changed after preflight')
                if tar.extractfile(first).read() != _encoded(manifest):
                    raise ResourceError('archive manifest changed after preflight')
                for index, item in enumerate((x for x in tar if x.name != 'manifest.json'), 1):
                    if item.name not in expected or item.name in seen or not item.isfile() or item.sparse:
                        raise ResourceError('archive member changed after preflight')
                    row = expected[item.name]
                    if item.size != row['file_size']:
                        raise ResourceError('archive size changed after preflight')
                    seen.add(item.name)
                    target = _member(roots, row['root'], row['relative_path'])
                    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    if target.exists():
                        if (not target.is_file() or target.stat().st_size != row['file_size']
                                or sha256_file(target) != row['sha256']):
                            raise ResourceError('staged resource changed; refusing overwrite')
                        # Crash after link publication but before unlink may leave
                        # the reserved, explicitly owned copying file beside it.
                        copying = target.parent / f'.{target.name}.copying'
                        if copying.exists():
                            if not copying.is_file() or copying.is_symlink():
                                raise ResourceError('invalid copy staging file')
                            copying.unlink()
                    else:
                        source = tar.extractfile(item)
                        assert source is not None
                        temp = target.parent / f'.{target.name}.copying'
                        if temp.is_symlink():
                            raise ResourceError('copy staging symlink refused')
                        with source, temp.open('wb') as handle:
                            shutil.copyfileobj(source, handle, length=1 << 20)
                            handle.flush()
                            os.fsync(handle.fileno())
                        os.chmod(temp, 0o600)
                        if sha256_file(temp) != row['sha256']:
                            raise ResourceError('restore digest mismatch')
                        os.link(temp, target)
                        temp.unlink()
                    _log(log, 'restore-file', 'PASS', identity, resource_id=row['id'])
                    if fail_after is not None and index >= fail_after:
                        raise ResourceError('injected restore interruption')
            if seen != set(expected):
                raise ResourceError('archive became incomplete after preflight')
            report = verify_manifest(manifest, roots)
            if report['status'] != 'PASS':
                raise ResourceError('restored recursive closure failed verification')
            receipt = {'schema': 'datafarm.reproduction-restore/1', 'status': 'PASS',
                       'manifest_sha256': identity, 'archive_sha256': sha256_file(archive),
                       'total_bytes': report['total_bytes'], 'files': report['files']}
            _new_file(stage / 'restore-receipt.json', _encoded(receipt))
            _log(log, 'restore', 'PASS', identity)
            _verify_restore_inventory(manifest, stage)
            _publish_directory(stage, destination)
        except BaseException:
            _log(log, 'restore', 'INCOMPLETE', identity)
            raise
    return dict(receipt, reused=False)


def deployment_bindings(manifest, roots):
    if verify_manifest(manifest, roots)['status'] != 'PASS':
        raise ResourceError('bindings require complete verified resources')
    mappings = []
    for row in manifest['locator_mappings']:
        path = _member(roots, row['root'], row['relative_path'])
        if not path.exists():
            raise ResourceError('locator mapping target missing')
        mappings.append({'original': row['original'], 'physical_path': str(path.resolve())})
    return {'schema': BINDINGS, 'manifest_sha256': manifest['manifest_sha256'],
            'roots': {key: str(value.resolve()) for key, value in sorted(roots.items())},
            'resources': {row['id']: {'sha256': row['sha256'],
                          'physical_path': str(_member(roots, row['root'], row['relative_path']).resolve())}
                          for row in manifest['resources']},
            'locator_mappings': mappings,
            'artifact_stores': [str(_member(roots, row['root'], row['relative_path']).resolve())
                                for row in manifest['artifact_stores']],
            'frozen_bytes_rewritten': False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for command in ('manifest', 'verify', 'pack', 'bindings'):
        child = sub.add_parser(command)
        child.add_argument('--roots', type=Path, required=True)
        child.add_argument('--selection' if command == 'manifest' else '--manifest', type=Path, required=True)
        child.add_argument('--output', type=Path, required=command != 'verify')
        if command == 'pack':
            child.add_argument('--visibility', choices=('private', 'public'), default='private')
            child.add_argument('--include-protected', action='store_true')
            child.add_argument('--fail-after', type=int, help='explicit fault-injection file count')
    restore = sub.add_parser('restore')
    restore.add_argument('--archive', type=Path, required=True)
    restore.add_argument('--destination', type=Path, required=True)
    restore.add_argument('--resume', action='store_true')
    restore.add_argument('--fail-after', type=int, help='explicit fault-injection file count')
    args = parser.parse_args(argv)
    try:
        if args.command == 'restore':
            report = restore_resources(args.archive, args.destination, resume=args.resume, fail_after=args.fail_after)
        else:
            roots = roots_from_json(_read_json(args.roots))
            if args.command == 'manifest':
                report = build_manifest(_read_json(args.selection), roots)
                if any(row['access'] != 'public' for row in report['resources']):
                    _outside_git(args.output)
                _new_file(args.output, _encoded(report))
            else:
                manifest = _read_json(args.manifest)
                if args.command == 'verify':
                    report = verify_manifest(manifest, roots)
                    if args.output:
                        _new_file(args.output, _encoded(report))
                elif args.command == 'pack':
                    report = pack_resources(manifest, roots, args.output, visibility=args.visibility,
                                            include_protected=args.include_protected, fail_after=args.fail_after)
                else:
                    report = deployment_bindings(manifest, roots)
                    _outside_git(args.output)
                    _new_file(args.output, _encoded(report))
        print(json.dumps(report, sort_keys=True, indent=2))
        return 0 if report.get('status', 'PASS') == 'PASS' else 2
    except (OSError, ValueError, TypeError, KeyError, tarfile.TarError) as exc:
        print(json.dumps({'schema': 'datafarm.reproduction-error/1', 'status': 'FAIL',
                          'operation': args.command, 'reason': str(exc)}), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
