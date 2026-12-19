"""Explicit local process runner. No namespace, file, credential or network boundary."""
from contextlib import contextmanager
import hashlib
from pathlib import Path
import sys
import tempfile

from datafarm.kernel.io import sha256_json


def validate_runtime(value):
    if isinstance(value, dict) and value.get('mode') == 'process':
        if set(value) != {'mode', 'acknowledge_weak_isolation'} or value['acknowledge_weak_isolation'] is not True:
            raise ValueError('process requires explicit weak isolation acknowledgement only')
        return dict(value)
    from . import scene_proot
    return scene_proot.validate_runtime(value)


def _hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def runtime_record(value):
    if not isinstance(value, dict) or value.get('mode') != 'process':
        from . import scene_proot
        return scene_proot.runtime_record(value)
    config = validate_runtime(value)
    return {**config, 'security_boundary': False, 'readonly_enforced': False,
            'network_isolated': False, 'pid_isolated': False, 'uid_isolated': False,
            'configuration_sha256': sha256_json(config), 'python_sha256': _hash(sys.executable),
            'launcher_source_sha256': {'scene_runtime.py': _hash(__file__)}}


def runtime_dependencies(value):
    if not isinstance(value, dict) or value.get('mode') != 'process':
        from . import scene_proot
        return scene_proot.runtime_dependencies(value)
    config = validate_runtime(value)
    record = runtime_record(config)
    return {'schema': 'datafarm.process-runtime/1', 'sha256': sha256_json(record),
            'interpreter': str(Path(sys.executable).resolve()), 'runtime': record}


def dependency_identity(record):
    if record['schema'] == 'datafarm.process-runtime/1':
        return {'schema': record['schema'], 'sha256': record['sha256']}
    from . import scene_proot
    return scene_proot.dependency_identity(record)


@contextmanager
def process_command(runtime, source, worker, class_name):
    if validate_runtime(runtime)['mode'] != 'process':
        raise ValueError('process configuration required')
    # Run the exact bytes audited by the host, never reopen an editable candidate.
    with tempfile.TemporaryDirectory(prefix='df-expert-') as directory:
        snapshot = Path(directory) / 'candidate.py'
        snapshot.write_bytes(source)
        snapshot.chmod(0o400)
        yield directory, [str(Path(sys.executable).resolve()), '-I', '-S', '-B', str(worker),
               str(snapshot)] + ([class_name] if class_name else [])
