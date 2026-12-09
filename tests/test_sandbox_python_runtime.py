"""Runtime compatibility: exact loader files, not weaker guest isolation."""
import importlib
from pathlib import Path

import pytest

runtime = importlib.import_module('datafarm.adapters.sandbox.python_runtime')


def configure(monkeypatch, tmp_path, *, shared=True, relocated=True):
    prefix = tmp_path / 'runtime'
    stdlib = prefix / 'lib/python3.11'
    stdlib.mkdir(parents=True)
    executable = prefix / 'bin/python3.11'
    executable.parent.mkdir()
    executable.write_bytes(b'executable fixture')
    build_lib = tmp_path / 'build-time/lib' if relocated else stdlib.parent
    values = dict(Py_ENABLE_SHARED=int(shared), LIBDIR=str(build_lib),
                  INSTSONAME='libpython3.11.so.1.0', LDLIBRARY='libpython3.11.so')
    monkeypatch.setattr(runtime.sys, 'executable', str(executable))
    monkeypatch.setattr(runtime.sys, 'base_prefix', str(prefix))
    monkeypatch.setattr(runtime.sysconfig, 'get_path', lambda _: str(stdlib))
    monkeypatch.setattr(runtime.sysconfig, 'get_config_var', values.get)
    return prefix, stdlib, executable, values


def test_relocated_shared_python_binds_only_loader_files(tmp_path, monkeypatch):
    prefix, stdlib, executable, _ = configure(monkeypatch, tmp_path)
    lib = stdlib.parent
    soname = lib / 'libpython3.11.so.1.0'
    soname.write_bytes(b'shared library fixture')
    (lib / 'libpython3.11.so').symlink_to(soname.name)
    (lib / 'site-packages').mkdir()
    (lib / 'private-judge').write_text('must not be mounted')
    monkeypatch.setenv('LD_LIBRARY_PATH', '/private/credentials:/arbitrary/plugin')
    monkeypatch.setenv('LD_PRELOAD', '/arbitrary/preload.so')
    binds, env = runtime.python_runtime()
    assert binds == tuple((str(p), str(p), False) for p in sorted([
        executable, stdlib, soname, lib / 'libpython3.11.so']))
    assert env == {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'LD_LIBRARY_PATH': str(lib)}
    assert all(src != str(lib) and not writable for src, _, writable in binds)
    assert str(lib / 'private-judge') not in {src for src, _, _ in binds}


@pytest.mark.parametrize('shared', [False, True])
def test_static_or_system_linked_python_has_no_inherited_loader_path(tmp_path, monkeypatch, shared):
    _, stdlib, executable, _ = configure(monkeypatch, tmp_path, shared=shared)
    monkeypatch.setenv('LD_LIBRARY_PATH', '/private/credentials')
    binds, env = runtime.python_runtime()
    assert binds == tuple((str(p), str(p), False) for p in sorted([executable, stdlib]))
    assert env == {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'}


def test_configured_libdir_fallback_with_resolved_library_target(tmp_path, monkeypatch):
    _, stdlib, _, values = configure(monkeypatch, tmp_path)
    lib = tmp_path / 'configured-lib'
    lib.mkdir()
    target = lib / 'libpython-real.so'
    target.write_bytes(b'library fixture')
    soname = lib / values['INSTSONAME']
    soname.symlink_to(target.name)
    values['LIBDIR'] = str(lib)
    binds, env = runtime.python_runtime()
    assert (str(soname), str(soname), False) in binds
    assert (str(target), str(target), False) in binds
    assert (str(lib), str(lib), False) not in binds
    assert env['LD_LIBRARY_PATH'] == str(lib)
    assert (str(stdlib), str(stdlib), False) in binds


@pytest.mark.parametrize('name', ['/private/libpython.so', '../libpython.so', 'unrelated.so'])
def test_configured_library_name_cannot_be_a_path_or_unrelated_file(tmp_path, monkeypatch, name):
    _, stdlib, _, values = configure(monkeypatch, tmp_path)
    values.update(INSTSONAME=name, LDLIBRARY=name)
    (stdlib.parent / 'unrelated.so').write_bytes(b'not libpython')
    binds, env = runtime.python_runtime()
    assert 'LD_LIBRARY_PATH' not in env
    assert len(binds) == 2
