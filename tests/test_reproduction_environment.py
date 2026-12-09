"""Environment deployment safety tests; subprocess doubles are not production evidence."""
import json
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
