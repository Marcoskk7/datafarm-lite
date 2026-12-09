"""Minimal interpreter runtime mounts for a stdlib-only Linux Python guest.

Do not inherit host loader search paths or mount an entire interpreter prefix:
that can expose site-packages and unrelated deployment/private resources.
"""
from pathlib import Path
import sys
import sysconfig


def python_runtime():
    """Return explicit read-only runtime paths and a sanitized loader environment.

    setup-python distributions need their non-system libpython at startup, before
    ``-I -S`` can take effect. LIBDIR may be a build-time path after relocation;
    prefer the running base prefix, then the stdlib parent, then configured LIBDIR.
    Only the configured library basenames are mounted, never an inherited
    LD_LIBRARY_PATH or the whole lib directory. Existing stdlib mounts stay intact.
    """
    executable = str(Path(sys.executable).resolve())
    stdlib = sysconfig.get_path('stdlib')
    platstdlib = sysconfig.get_path('platstdlib')
    paths = {executable, stdlib, platstdlib}
    env = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'}
    if sysconfig.get_config_var('Py_ENABLE_SHARED'):
        names = [sysconfig.get_config_var(key) for key in ('INSTSONAME', 'LDLIBRARY')]
        names = [name for name in names if isinstance(name, str)
                 and name.startswith('libpython') and Path(name).name == name]
        directories = [Path(sys.base_prefix) / 'lib', Path(stdlib).parent]
        libdir = sysconfig.get_config_var('LIBDIR')
        if isinstance(libdir, str) and Path(libdir).is_absolute():
            directories.append(Path(libdir))
        for directory in directories:
            libraries = [directory / name for name in names if (directory / name).is_file()]
            if libraries:
                for library in libraries:
                    paths.update((str(library), str(library.resolve())))
                env['LD_LIBRARY_PATH'] = str(directory)
                break
    return tuple((path, path, False) for path in sorted(paths)), env
