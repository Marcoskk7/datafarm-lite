"""Environment deployment safety tests; subprocess doubles are not production evidence."""
import json
import os
import subprocess
import sys
from pathlib import Path
import pytest
from datafarm.entry import reproduction_environment as env


def result(stdout='', returncode=0):
    return {'returncode': returncode, 'stdout': stdout, 'stderr': '', 'duration_s':0}


@pytest.mark.parametrize('profile', env.PROFILES)
def test_profiles_are_logical_and_agent_optional(profile):
    _, p=env._profile(env.ROOT, profile)
    assert p['optional_agent_runtime'] is True
    assert 'codex' not in p['system_tools']
    assert p['provisioning']==('external' if profile.startswith('isaac') else 'pip')


def test_target_protection(tmp_path):
    existing=tmp_path/'unknown'; existing.mkdir(); (existing/'keep').write_text('preserve')
    with pytest.raises(env.EnvironmentError, match='unknown existing'):
        env.install(env.ROOT,'core',existing)
    assert (existing/'keep').read_text()=='preserve'


def test_symlink_target_rejected(tmp_path):
    directory=tmp_path/'directory'; directory.mkdir()
    symlink=tmp_path/'link'
    try: symlink.symlink_to(directory, target_is_directory=True)
    except OSError: pytest.skip('host does not permit symlinks; Linux run covers this test')
    with pytest.raises(env.EnvironmentError, match='symlinks'): env._validate_target(symlink)


def test_isaac_not_implicitly_installed(tmp_path):
    with pytest.raises(env.EnvironmentError, match='externally provisioned'):
        env.install(env.ROOT,'isaac-lab',tmp_path/'new')
    assert not (tmp_path/'new').exists()


def test_redaction():
    text=env.safe_text('https://user:secret@example.org/x?token=abc TOKEN=def password=ghi')
    assert all(secret not in text for secret in ('user','secret','example.org','abc','def','ghi'))


def test_invalid_lock_before_mutation(tmp_path):
    lock=tmp_path/'lock'; lock.write_text('--index-url https://private.example/token\n')
    with pytest.raises(env.EnvironmentError, match='exact distribution'):
        env.install(env.ROOT,'core',tmp_path/'new',lock=lock)
    assert not (tmp_path/'new').exists()


def test_completed_inventory_case_insensitive():
    assert env._inventory_matches([{'name':'Pillow','version':'12.0'}],[{'name':'pillow','version':'12.0'}])
    assert not env._inventory_matches([{'name':'Pillow','version':'13.0'}],[{'name':'pillow','version':'12.0'}])


def test_interruption_resume_and_idempotent(tmp_path, monkeypatch):
    target=tmp_path/'new'
    packages=[{'name':'pip','version':'25.3'},{'name':'datafarm-lite','version':'1.0.0'}]
    fail=[True]
    def process(command, **kwargs):
        cmd=list(map(str,command))
        if 'platform.python_version()' in ' '.join(cmd):
            return result(json.dumps({'version':'3.12.3','implementation':'CPython','machine':'x86_64','executable':'/usr/bin/python3'}))
        if 'venv' in cmd:
            env._python(target).parent.mkdir(parents=True)
            env._python(target).write_text('fixture')
            (target/'pyvenv.cfg').write_text('fixture')
        if 'assert sys.prefix' in ' '.join(cmd): return result(str(target))
        if 'pip' in cmd and 'check' not in cmd and 'dependencies' not in cmd and '-e' in cmd and fail[0]:
            fail[0]=False
            return result(returncode=1)
        return result()
    monkeypatch.setattr(env,'_process',process)
    monkeypatch.setattr(env,'_installed',lambda p: packages)
    monkeypatch.setattr(env,'sha256_file',lambda p: env.PIP['sha256'] if p.name.endswith('.whl') else 'a'*64)
    control=target.with_name(target.name+'.datafarm-install'); control.mkdir()
    (control/'pip-25.3-py3-none-any.whl').write_text('fixture')
    with pytest.raises(env.EnvironmentError, match='dependencies failed'):
        env.install(env.ROOT,'core',target)
    marker=json.loads((target/env.MARKER).read_text())
    assert marker['status']=='failed' and len(marker['attempts'])==1
    with pytest.raises(env.EnvironmentError, match='explicit --resume'):
        env.install(env.ROOT,'core',target)
    finished=env.install(env.ROOT,'core',target,resume=True)
    assert finished['status']=='complete' and len(finished['attempts'])==2
    assert Path(marker['attempts'][0],'failure.json').exists()
    reused=env.install(env.ROOT,'core',target)
    assert reused['reused'] is True
    monkeypatch.setattr(env,'_installed',lambda p: [])
    with pytest.raises(env.EnvironmentError, match='drifted'): env.install(env.ROOT,'core',target)


def test_incomplete_input_mismatch_rejected(tmp_path):
    target=tmp_path/'owned'; target.mkdir()
    (target/env.MARKER).write_text(json.dumps({'schema':'datafarm.environment-install/1','input_sha256':'different'}))
    with pytest.raises(env.EnvironmentError,match='different input hashes'):
        env.install(env.ROOT,'core',target,resume=True)


def test_l0_does_not_import_backend(monkeypatch):
    calls=[]
    monkeypatch.setattr(env,'_process',lambda cmd,**kw: calls.append(cmd) or result())
    monkeypatch.setattr(env.shutil,'which',lambda name: '/usr/bin/'+name)
    r=env.probe_environment(env.ROOT,'native-mujoco',0)
    assert not calls and not any(c['name'].startswith('import:') for c in r['checks'])


def test_native_bwrap_failure_no_fallback(monkeypatch):
    monkeypatch.setattr(env.shutil,'which',lambda name: '/usr/bin/'+name)
    monkeypatch.setattr(env,'_process',lambda cmd,**kw: result(returncode=1 if 'bwrap' in str(cmd[0]) else 0))
    r=env.probe_environment(env.ROOT,'native-mujoco',2)
    assert r['status']=='BLOCKED'
    assert next(c for c in r['checks'] if c['name']=='bwrap-namespaces')['status']=='BLOCKED'


def test_output_never_overwrites(tmp_path):
    out=tmp_path/'result.json'; out.write_text('original')
    with pytest.raises(SystemExit): env.main(['inventory','--output',str(out)])
    assert out.read_text()=='original'


def test_doctor_preserves_legacy_core_and_routes_new_profiles(monkeypatch):
    from datafarm.entry import doctor as doc
    assert doc.doctor(env.ROOT,'core')['schema']=='datafarm.release-doctor/1'
    monkeypatch.setattr(env,'probe_environment',lambda root,profile,level: {'profile':profile,'level':level,'passed':True})
    assert doc.doctor(env.ROOT,'core',0)['level']==0
    assert doc.doctor(env.ROOT,'native-mujoco')['level']==1
    with pytest.raises(ValueError,match='only for reproduction'): doc.doctor(env.ROOT,'seedance',0)


def symlink_or_skip(link, target, *, directory=False):
    try:
        link.symlink_to(target, target_is_directory=directory)
    except OSError:
        pytest.skip('host does not permit symlinks; native Linux run must cover this')


@pytest.mark.parametrize('dangling', [False, True])
def test_install_lock_symlink_rejects_without_writing_target(tmp_path, dangling):
    control=tmp_path/'control'; control.mkdir()
    target=tmp_path/'private-file'
    if not dangling:
        target.write_bytes(b'ORIGINAL')
    symlink_or_skip(control/'installer.lock', target)
    with pytest.raises(env.EnvironmentError):
        with env._install_lock(control):
            pytest.fail('unsafe lock accepted')
    assert not target.exists() if dangling else target.read_bytes()==b'ORIGINAL'
    assert (control/'installer.lock').is_symlink()


@pytest.mark.parametrize('location', ['control', 'control-parent', 'target-parent', 'marker'])
def test_installer_link_paths_reject_before_mutation(tmp_path, location, monkeypatch):
    outside=tmp_path/'outside'; outside.mkdir()
    sentinel=outside/'private-file'; sentinel.write_bytes(b'ORIGINAL')
    target=tmp_path/'new'
    control=target.with_name(target.name+'.datafarm-install')
    if location=='control':
        symlink_or_skip(control, outside, directory=True)
    elif location=='control-parent':
        alias=tmp_path/'alias'; symlink_or_skip(alias, outside, directory=True)
        control=alias/'control'
    elif location=='target-parent':
        alias=tmp_path/'alias'; symlink_or_skip(alias, outside, directory=True)
        target=alias/'new'
    else:
        target.mkdir(); symlink_or_skip(target/env.MARKER, sentinel)
    monkeypatch.setattr(env, '_process', lambda *a, **k: result(json.dumps({'version':'3.12.3'})))
    with pytest.raises(env.EnvironmentError):
        if location=='control-parent':
            with env._install_lock(control):
                pytest.fail('unsafe ancestor accepted')
        else:
            env.install(env.ROOT,'core',target)
    assert sentinel.read_bytes()==b'ORIGINAL'
    assert sorted(p.name for p in outside.iterdir())==['private-file']
    if location!='marker':
        assert not target.exists()
    else:
        assert (target/env.MARKER).is_symlink()


@pytest.mark.parametrize(('location','kind'), [
    (location,kind) for location in ('control','lock','marker','ancestor','target')
    for kind in ('directory','file','fifo')
    if kind=='fifo' or (kind=='directory') != (location in ('control','ancestor','target'))
])
def test_installer_nonregular_paths_rejected(tmp_path, location, kind):
    if kind=='fifo' and not hasattr(os,'mkfifo'):
        pytest.skip('FIFO is POSIX-only')
    control=tmp_path/'control'
    target=tmp_path/'target'
    bad={'control':control, 'lock':control/'installer.lock', 'marker':target/env.MARKER,
         'ancestor':tmp_path/'ancestor', 'target':target}[location]
    bad.parent.mkdir(parents=True,exist_ok=True)
    if kind=='directory':
        bad.mkdir(); (bad/'keep').write_bytes(b'ORIGINAL')
    elif kind=='file':
        bad.write_bytes(b'ORIGINAL')
    else:
        os.mkfifo(bad)
    before=bad.lstat()
    with pytest.raises(env.EnvironmentError):
        if location in ('control','lock'):
            with env._install_lock(control):
                pytest.fail('invalid lock/control accepted')
        elif location=='ancestor':
            env._validate_target(bad/'new')
        else:
            env._validate_target(target)
    assert os.path.samestat(before,bad.lstat())
    if kind=='file':
        assert bad.read_bytes()==b'ORIGINAL'
    elif kind=='directory':
        assert (bad/'keep').read_bytes()==b'ORIGINAL'


@pytest.mark.parametrize('location', ['lock','marker'])
def test_installer_hardlink_rejected_without_target_mutation(tmp_path, location):
    outside=tmp_path/'private-file'; outside.write_bytes(b'ORIGINAL')
    directory=tmp_path/'owned'; directory.mkdir()
    os.link(outside, directory/('installer.lock' if location=='lock' else env.MARKER))
    with pytest.raises(env.EnvironmentError):
        if location=='lock':
            with env._install_lock(directory):
                pytest.fail('hardlinked lock accepted')
        else:
            env._validate_target(directory)
    assert outside.read_bytes()==b'ORIGINAL'


def test_install_lock_repeated_acquisition_does_not_append(tmp_path):
    control=tmp_path/'nested'/'control'
    with env._install_lock(control):
        pass
    lock=control/'installer.lock'; initial=lock.read_bytes()
    for _ in range(3):
        with env._install_lock(control):
            pass
    assert lock.read_bytes()==initial
    lock.write_bytes(b'ORIGINAL')
    with env._install_lock(control):
        pass
    assert lock.read_bytes()==b'ORIGINAL'


def test_install_lock_concurrent_rejection_preserves_bytes(tmp_path):
    control=tmp_path/'control'; control.mkdir()
    lock=control/'installer.lock'; lock.write_bytes(b'ORIGINAL')
    code="""import sys
from pathlib import Path
sys.path.insert(0,sys.argv[2])
from datafarm.entry import reproduction_environment as env
try:
    with env._install_lock(Path(sys.argv[1])): pass
except env.EnvironmentError:
    print('rejected')
else:
    raise SystemExit('contender acquired lock')
"""
    with env._install_lock(control):
        run=subprocess.run([sys.executable,'-I','-c',code,str(control),str(env.ROOT/'src')],
                           capture_output=True,text=True,timeout=20)
        assert run.returncode==0,run.stdout+run.stderr
        assert run.stdout.strip()=='rejected'
        if os.name!='nt':  # Windows byte-range locks prohibit other-handle reads.
            assert lock.read_bytes()==b'ORIGINAL'
    assert lock.read_bytes()==b'ORIGINAL'
    with env._install_lock(control):
        pass
    assert lock.read_bytes()==b'ORIGINAL'


@pytest.mark.parametrize('location', ['lock','marker'])
def test_regular_file_swapped_to_symlink_during_open_rejected(tmp_path, monkeypatch, location):
    directory=tmp_path/'control'; directory.mkdir()
    path=directory/('installer.lock' if location=='lock' else env.MARKER)
    path.write_bytes(b'{}' if location=='marker' else b'ORIGINAL')
    outside=tmp_path/'private-file'; outside.write_bytes(b'ORIGINAL')
    probe=tmp_path/'probe'; symlink_or_skip(probe,outside); probe.unlink()
    real_open=os.open
    swapped=[]
    def racing_open(name,flags,*args,**kwargs):
        if str(name) in (path.name,str(path)) and not swapped:
            path.unlink(); path.symlink_to(outside); swapped.append(True)
        return real_open(name,flags,*args,**kwargs)
    monkeypatch.setattr(env.os,'open',racing_open)
    with pytest.raises(env.EnvironmentError):
        if location=='lock':
            with env._install_lock(directory):
                pytest.fail('raced symlink accepted')
        else:
            env._read_marker(path)
    assert swapped and outside.read_bytes()==b'ORIGINAL'


def test_control_swapped_to_symlink_during_open_rejected(tmp_path, monkeypatch):
    control=tmp_path/'control'; control.mkdir()
    (control/'installer.lock').write_bytes(b'ORIGINAL')
    outside=tmp_path/'outside'; outside.mkdir()
    victim=outside/'installer.lock'; victim.write_bytes(b'ORIGINAL')
    probe=tmp_path/'probe'; symlink_or_skip(probe,outside,directory=True); probe.unlink()
    real_open=os.open; swapped=[]
    def racing_open(name,flags,*args,**kwargs):
        if str(name) in ('installer.lock',str(control/'installer.lock')) and not swapped:
            control.rename(tmp_path/'retained-control'); control.symlink_to(outside,target_is_directory=True)
            swapped.append(True)
        return real_open(name,flags,*args,**kwargs)
    monkeypatch.setattr(env.os,'open',racing_open)
    with pytest.raises(env.EnvironmentError):
        with env._install_lock(control):
            pytest.fail('raced control accepted')
    assert swapped and victim.read_bytes()==b'ORIGINAL'
    assert (tmp_path/'retained-control'/'installer.lock').read_bytes()==b'ORIGINAL'


def test_marker_write_rejects_symlink_and_preserves_target(tmp_path):
    target=tmp_path/'target'; target.mkdir()
    outside=tmp_path/'private-file'; outside.write_bytes(b'ORIGINAL')
    marker=target/env.MARKER; symlink_or_skip(marker,outside)
    with pytest.raises(env.EnvironmentError):
        env._write_marker(marker,{'status':'failed'})
    assert outside.read_bytes()==b'ORIGINAL'
    assert list(target.iterdir())==[marker]


def test_marker_symlink_swap_before_publication_rejected(tmp_path, monkeypatch):
    target=tmp_path/'target'; target.mkdir()
    marker=target/env.MARKER; marker.write_bytes(b'{}')
    outside=tmp_path/'private-file'; outside.write_bytes(b'ORIGINAL')
    probe=tmp_path/'probe'; symlink_or_skip(probe,outside); probe.unlink()
    real_dump=env.json.dump
    def racing_dump(*args,**kwargs):
        real_dump(*args,**kwargs)
        marker.unlink(); marker.symlink_to(outside)
    monkeypatch.setattr(env.json,'dump',racing_dump)
    with pytest.raises(env.EnvironmentError):
        env._write_marker(marker,{'status':'complete'})
    assert outside.read_bytes()==b'ORIGINAL'
    assert list(target.iterdir())==[marker]


def test_marker_atomic_repeat_and_read(tmp_path):
    target=tmp_path/'target'; target.mkdir()
    marker=target/env.MARKER
    for value in ({'status':'installing'},{'status':'failed'},{'status':'complete'}):
        env._write_marker(marker,value)
        assert env._read_marker(marker)==value
    assert list(target.iterdir())==[marker]


@pytest.mark.parametrize('directory', [False,True])
def test_windows_reparse_attribute_rejected(tmp_path, directory):
    from types import SimpleNamespace
    path=tmp_path/'reparse'
    if directory:
        path.mkdir()
    else:
        path.write_bytes(b'ORIGINAL')
    info=path.lstat()
    reparse=SimpleNamespace(st_mode=info.st_mode,st_file_attributes=0x400)
    with pytest.raises(env.EnvironmentError,match='junctions'):
        env._check_kind(reparse,path,directory=directory)
    if not directory:
        assert path.read_bytes()==b'ORIGINAL'


@pytest.mark.skipif(os.name!='nt',reason='real junction creation is Windows-only')
@pytest.mark.parametrize('location',['control','ancestor','target'])
def test_windows_junction_rejected(tmp_path, location):
    outside=tmp_path/'outside'; outside.mkdir()
    sentinel=outside/'private-file'; sentinel.write_bytes(b'ORIGINAL')
    link=tmp_path/'junction'
    run=subprocess.run(['cmd','/c','mklink','/J',str(link),str(outside)],capture_output=True,text=True)
    assert run.returncode==0,run.stdout+run.stderr
    try:
        with pytest.raises(env.EnvironmentError,match='junctions'):
            if location=='control':
                with env._install_lock(link):
                    pytest.fail('junction accepted')
            else:
                env._validate_target(link if location=='target' else link/'new')
        assert sentinel.read_bytes()==b'ORIGINAL'
        assert sorted(p.name for p in outside.iterdir())==['private-file']
    finally:
        link.rmdir()  # Only the junction, never recursively remove its target.


@pytest.mark.skipif(not hasattr(os,'mkfifo'),reason='Unix socket is POSIX-only')
@pytest.mark.parametrize('location',['lock','marker'])
def test_installer_socket_rejected(tmp_path,location):
    import socket
    directory=tmp_path/'control'; directory.mkdir()
    path=directory/('installer.lock' if location=='lock' else env.MARKER)
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as sock:
        sock.bind(str(path))
        before=path.lstat()
        with pytest.raises(env.EnvironmentError):
            if location=='lock':
                with env._install_lock(directory):
                    pytest.fail('socket accepted')
            else:
                env._validate_target(directory)
        assert os.path.samestat(before,path.lstat())


def test_missing_lock_swapped_to_symlink_on_exclusive_create_rejected(tmp_path,monkeypatch):
    control=tmp_path/'control'; control.mkdir()
    lock=control/'installer.lock'
    outside=tmp_path/'private-file'; outside.write_bytes(b'ORIGINAL')
    probe=tmp_path/'probe'; symlink_or_skip(probe,outside); probe.unlink()
    real_open=os.open; swapped=[]
    def racing_open(name,flags,*args,**kwargs):
        if str(name) in (lock.name,str(lock)) and flags & os.O_CREAT and not swapped:
            lock.symlink_to(outside); swapped.append(True)
        return real_open(name,flags,*args,**kwargs)
    monkeypatch.setattr(env.os,'open',racing_open)
    with pytest.raises(env.EnvironmentError):
        with env._install_lock(control):
            pytest.fail('raced creation accepted')
    assert swapped and outside.read_bytes()==b'ORIGINAL'
