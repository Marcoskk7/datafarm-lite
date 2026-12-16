"""CPU module/distribution metadata identity tests; no Isaac startup or GPU claim."""
import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from datafarm.adapters.sim import isaac_ik
from datafarm.simulation.robot_binding import BindingError


@pytest.fixture
def metadata(tmp_path, monkeypatch):
    names = ('isaaclab_newton.controllers.differential_ik',
             'isaaclab_newton.controllers.differential_ik_cfg')
    files = {}
    for name in names:
        path = tmp_path / (name.replace('.', '/') + '.py')
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('# actual CPU source\n', encoding='utf-8')
        files[name] = path
    owners = ['isaaclab']
    dist = SimpleNamespace(version='3.0.0', files=list(files.values()), locate_file=lambda p: p)
    monkeypatch.setattr(isaac_ik.importlib.metadata, 'packages_distributions',
                        lambda: {'isaaclab_newton': owners})
    requested = []
    def distribution(owner):
        requested.append(owner)
        return dist
    monkeypatch.setattr(isaac_ik.importlib.metadata, 'distribution', distribution)
    monkeypatch.setattr(isaac_ik.importlib, 'import_module',
                        lambda name: SimpleNamespace(__file__=str(files[name])))
    return files, owners, dist, requested


@pytest.mark.parametrize('owner,version', [('isaaclab', '3.0.0'), ('isaaclab_newton', '2.9.1'),
                                          ('isaaclab-newton', '3.0.0+split')])
def test_merged_and_split_actual_owner_version_and_hash(metadata, owner, version):
    files, owners, dist, requested = metadata
    owners[:] = [owner]
    dist.version = version
    result = isaac_ik.newton_ik_distribution_identity()
    assert set(result) == set(files)
    assert requested == [owner, owner]
    for name, row in result.items():
        assert row == {'owner': owner, 'version': version, 'module': name,
                       'source_sha256': hashlib.sha256(files[name].read_bytes()).hexdigest()}


@pytest.mark.parametrize('owners_value', [[], ['isaaclab', 'isaaclab_newton'], ['unrelated-provider']])
def test_missing_ambiguous_foreign_owner_rejected(metadata, owners_value):
    _, owners, _, _ = metadata
    owners[:] = owners_value
    with pytest.raises(BindingError, match='distribution owner'):
        isaac_ik.newton_ik_distribution_identity()


def test_missing_distribution_metadata_not_replaced_by_module_version(metadata, monkeypatch):
    def missing(name):
        raise isaac_ik.importlib.metadata.PackageNotFoundError(name)
    monkeypatch.setattr(isaac_ik.importlib.metadata, 'distribution', missing)
    with pytest.raises(isaac_ik.importlib.metadata.PackageNotFoundError):
        isaac_ik.newton_ik_distribution_identity()


@pytest.mark.parametrize('change', ['foreign_source', 'missing_inventory', 'empty_version'])
def test_source_inventory_and_version_fail_closed(metadata, tmp_path, monkeypatch, change):
    _, _, dist, _ = metadata
    if change == 'foreign_source':
        foreign = tmp_path/'foreign.py'
        foreign.write_text('# foreign source\n')
        monkeypatch.setattr(isaac_ik.importlib, 'import_module', lambda name: SimpleNamespace(__file__=str(foreign)))
    elif change == 'missing_inventory':
        dist.files = None
    else:
        dist.version = ''
    with pytest.raises(BindingError):
        isaac_ik.newton_ik_distribution_identity()


def test_import_error_propagates_unchanged(metadata, monkeypatch):
    error = ImportError('actual dependency import failure')
    def fail(name):
        raise error
    monkeypatch.setattr(isaac_ik.importlib, 'import_module', fail)
    with pytest.raises(ImportError) as caught:
        isaac_ik.newton_ik_distribution_identity()
    assert caught.value is error


def test_real_source_change_changes_identity_hash(metadata):
    files, _, _, _ = metadata
    before = isaac_ik.newton_ik_distribution_identity()
    name = next(iter(files))
    files[name].write_text('# changed real source\n')
    after = isaac_ik.newton_ik_distribution_identity()
    assert before[name]['source_sha256'] != after[name]['source_sha256']


@pytest.mark.parametrize('owner', ['isaaclab', 'isaaclab_newton'])
def test_real_distribution_record_inventory(tmp_path, monkeypatch, owner):
    import importlib.metadata
    module_name = 'isaaclab_newton.controllers.differential_ik'
    member = 'isaaclab_newton/controllers/differential_ik.py'
    source = tmp_path/member
    source.parent.mkdir(parents=True)
    source.write_bytes(b'# actual source bytes\n')
    info = tmp_path/(owner+'-3.0.0.dist-info')
    info.mkdir()
    (info/'METADATA').write_text('Metadata-Version: 2.1\nName: '+owner+'\nVersion: 3.0.0\n')
    (info/'RECORD').write_text(member+',,\n'+info.name+'/METADATA,,\n')
    dist = importlib.metadata.PathDistribution(info)
    monkeypatch.setattr(isaac_ik.importlib.metadata, 'packages_distributions', lambda: {'isaaclab_newton': [owner]})
    monkeypatch.setattr(isaac_ik.importlib.metadata, 'distribution', lambda name: dist)
    monkeypatch.setattr(isaac_ik.importlib, 'import_module', lambda name: SimpleNamespace(__file__=str(source)))
    result = isaac_ik.module_distribution_identity(module_name, allowed_owners=('isaaclab', 'isaaclab_newton'))
    assert result['owner'] == owner and result['version'] == '3.0.0'
    assert result['source_sha256'] == hashlib.sha256(source.read_bytes()).hexdigest()
    foreign = tmp_path/'elsewhere.py'
    foreign.write_bytes(source.read_bytes())
    monkeypatch.setattr(isaac_ik.importlib, 'import_module', lambda name: SimpleNamespace(__file__=str(foreign)))
    with pytest.raises(BindingError, match='Foreign module source'):
        isaac_ik.module_distribution_identity(module_name, allowed_owners=('isaaclab', 'isaaclab_newton'))


def test_backend_manifest_uses_resolved_distribution_identity():
    import inspect
    source = inspect.getsource(isaac_ik.IsaacLabIKBackend.__init__)
    assert 'distribution_identity = newton_ik_distribution_identity()' in source
    assert 'runtime_distributions=distribution_identity' in source
    assert '"isaaclab_newton": newton_lab_version' in source
    assert '("isaaclab", "isaaclab_newton", "newton"' not in source
