"""Phase-2 deployment orchestration; existing simulation/Judge/Broker remain authoritative."""
from __future__ import annotations
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from datafarm.kernel.io import atomic_write_json, sha256_file, sha256_json, utc_now
from datafarm.entry.reproduction_environment import probe_environment, inventory
from datafarm.entry.reproduction_resources import verify_manifest, roots_from_json

ROOT = Path(__file__).resolve().parents[3]


def read(path):
    return json.loads(Path(path).read_bytes())


def write_new(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(value, indent=2, sort_keys=True, allow_nan=False)+"\n").encode()
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError("existing evidence differs: "+str(path))
    else:
        with path.open('xb') as handle: handle.write(data)


def restored_roots(restored):
    manifest = read(Path(restored)/'manifest.json')
    names = {r['root'] for r in manifest['resources']}
    roots = roots_from_json({n: str((Path(restored)/'payload'/n).resolve()) for n in names})
    return manifest, roots


def selected_expert_runtime(value):
    """Dictionary API retained for existing callers; CLI pins the original JSON path."""
    if value is None:
        return None, None
    from datafarm.adapters.sandbox.scene_runtime import validate_runtime, runtime_record
    config = validate_runtime(value)
    return config, runtime_record(config)


def runtime_dependency_record(value):
    if value is None: return None
    from datafarm.adapters.sandbox.scene_runtime import runtime_dependencies
    return runtime_dependencies(value)


def expert_runtime_binding(path):
    """Pin original JSON plus all stdlib/bytecode/libpython and launcher bytes."""
    from datafarm.adapters.sandbox import scene_proot
    path = Path(path).resolve(strict=True)
    raw = path.read_bytes()
    configuration, record = selected_expert_runtime(json.loads(raw))
    dependencies = runtime_dependency_record(configuration)
    if configuration['mode'] == 'process':
        return {'mode':'process', 'document':{'path':str(path),'sha256':hashlib.sha256(raw).hexdigest()},
                'configuration':configuration,'runtime':record,'dependencies':dependencies}
    if not dependencies['stdlib_files']:
        raise ValueError('explicit expert stdlib has no runtime files')
    return {'mode': 'proot', 'document': {'path': str(path), 'sha256': hashlib.sha256(raw).hexdigest()},
            'configuration': configuration, 'runtime': record, 'dependencies': dependencies,
            'stdlib_sha256': sha256_json(dependencies['stdlib_files']),
            'scene_proot_sha256': sha256_file(scene_proot.__file__)}


def check_expert_runtime(binding):
    if binding is not None and expert_runtime_binding(binding['document']['path']) != binding:
        raise ValueError('expert runtime hash/configuration changed')


def runtime_selection(value):
    """One runtime, with path binding for CLI and explicit legacy dictionary support."""
    if isinstance(value, dict):
        config, record = selected_expert_runtime(value)
        return None, config, record, runtime_dependency_record(config)
    binding = expert_runtime_binding(value) if value is not None else None
    return (binding, None if binding is None else binding['configuration'],
            None if binding is None else binding['runtime'],
            None if binding is None else binding['dependencies'])


def runtime_inputs(inputs):
    """Normalize without rewriting historical run evidence or upgrading its profile."""
    value = inputs.get('expert_runtime')
    if value is None:
        if 'expert_runtime_record' in inputs or 'expert_runtime_dependencies' in inputs:
            raise ValueError('unexpected weak runtime in historical bwrap run')
        return None, None, None, None
    if 'configuration' in value:
        check_expert_runtime(value)
        return value, value['configuration'], value['runtime'], value.get('dependencies')
    config, record = selected_expert_runtime(value)
    dependencies = inputs.get('expert_runtime_dependencies')
    if value != config or inputs.get('expert_runtime_record') != record or dependencies != runtime_dependency_record(config):
        raise ValueError('selected PRoot runtime configuration/binaries/dependencies binding differs')
    return None, config, record, dependencies


def episode_runtime(record, dependencies):
    if record is None: return None
    from datafarm.adapters.sandbox.scene_runtime import dependency_identity
    return record if dependencies is None else {**record, 'dependencies': dependency_identity(dependencies)}


def probe_proot_compat(configuration):
    """Real nonroot ptrace/rootfs/mapping/timeout/exit probes; not an Expert bypass.

    The trusted canary imports the same shared runner as proot_exec --prepare under
    the expert OS identity. Only canary bytes, not assets/Judge/store, are guest binds.
    PRoot does not enforce readonly/network/PID isolation or escape containment.
    """
    from datafarm.adapters.sandbox.model import setpriv_prefix
    code = r"""
import json, os, sys, tempfile
from pathlib import Path
cfg=json.load(sys.stdin)
sys.path.insert(0,cfg['source_root'])
from datafarm.adapters.sandbox.proot import ProotSpec, ProotBind, preflight, run_proot
assert os.getuid()!=0
with tempfile.TemporaryDirectory(prefix='datafarm-proot-compat-') as d:
 root=Path(d); guest=root/'rootfs'
 for name in ('work','tmp','home/agent'): (guest/name).mkdir(parents=True)
 sentinel=root/'sentinel'; sentinel.write_text('mapped-canary')
 system=[Path(p) for p in ('/usr','/bin','/lib','/lib64') if Path(p).exists()]
 paths=[(p.resolve(),str(p)) for p in system]
 for p in (Path(cfg['python']),Path(cfg['stdlib'])):
  p=p.resolve(strict=True)
  if not any(p==s.resolve() or p.is_relative_to(s.resolve()) for s in system): paths.append((p,str(p)))
 for directory in {Path(cfg['stdlib']).parent,Path(cfg['python']).parent.parent/'lib'}:
  for p in sorted(directory.glob('libpython*.so*')):
   p=p.resolve(strict=True)
   if not any(p==s.resolve() or p.is_relative_to(s.resolve()) for s in system): paths.append((p,str(p)))
 paths=list(dict.fromkeys(paths)); paths.append((sentinel,'/mapped/sentinel'))
 def spec(timeout):
  return ProotSpec(executable=Path(cfg['executable']),rootfs=guest,
   binds=tuple(ProotBind(p,q) for p,q in paths),cwd='/work',
   acknowledge_weak_isolation=True,timeout_s=timeout,max_output_bytes=16384)
 env={'PROOT_NO_SECCOMP':'1'}
 launch=preflight(spec(10),env=env)
 command=[cfg['python'],'-I','-S','-B','-c']
 test="import os; from pathlib import Path; assert Path('/mapped/sentinel').read_text()=='mapped-canary'; assert not Path("+repr(str(sentinel))+").exists(); assert os.getcwd()=='/work'; assert os.getuid()!=0; print('rootfs-mapping-nonroot-ok')"
 mapped=run_proot(spec(10),command+[test],env=env)
 assert mapped.succeeded and mapped.stdout.strip()=='rootfs-mapping-nonroot-ok'
 exited=run_proot(spec(10),command+['raise SystemExit(7)'],env=env)
 assert exited.returncode==7 and not exited.timed_out and not exited.output_limited
 timed=run_proot(spec(2),command+['import time; time.sleep(30)'],env=env)
 assert timed.timed_out and timed.returncode!=0 and not timed.output_limited
 print(json.dumps({'ptrace':launch['launch_probe'],'rootfs':'dedicated-unbound-host-path-absent',
  'mapping':mapped.stdout.strip(),'uid':os.getuid(),'gid':os.getgid(),
  'exit_code':exited.returncode,'timed_out':timed.timed_out,'timeout_exit':timed.returncode,
  'security_boundary':False,'cleanup':'current process group only'}))
"""
    prefix = []
    if os.getuid() == 0:
        user = configuration['run_as']
        prefix = setpriv_prefix((user['uid'], user['gid']))
    process = subprocess.Popen(prefix + [configuration['python'], '-I', '-S', '-B', '-c', code],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'}, start_new_session=True)
    try:
        data, error = process.communicate(json.dumps({**configuration, 'source_root': str(ROOT/'src')}).encode(), timeout=35)
        if process.returncode or len(data) > 16384:
            raise RuntimeError('PROOT_COMPAT failed: runtime/helper must be readable by nonroot; '
                               + error.decode(errors='replace')[-1200:])
        result = json.loads(data)
        expected_user = configuration.get('run_as', {'uid': os.getuid(), 'gid': os.getgid()})
        if (result['uid'] != expected_user['uid'] or result['gid'] != expected_user['gid']
                or result['uid'] == 0 or result['ptrace'] != 'passed'
                or result['rootfs'] != 'dedicated-unbound-host-path-absent'
                or result['mapping'] != 'rootfs-mapping-nonroot-ok' or result['exit_code'] != 7
                or result['timed_out'] is not True or result['timeout_exit'] == 0
                or result['security_boundary'] is not False):
            raise ValueError('PROOT_COMPAT actual execution differs')
        return result
    finally:
        import signal
        try: os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError: pass
        process.wait(timeout=5)


def audit_expert_execution(run, inputs, setup=None):
    """Mode/hash agreement across preflight, bound deployment, Broker and Episode."""
    binding, runtime, record, dependencies = runtime_inputs(inputs)
    mode = 'bwrap' if runtime is None else runtime['mode']
    config = read(run/'deployment-config.json')
    if runtime is None:
        if inputs.get('execution_profile', 'strong-bwrap') != 'strong-bwrap':
            raise ValueError('default execution profile differs')
        if config.get('expert_runtime') is not None or (setup or {}).get('execution_runtime') is not None:
            raise ValueError('default bwrap run cannot carry a weak expert runtime')
    else:
        if config.get('expert_runtime') != runtime or config.get('expert_runtime_dependencies') != dependencies:
            raise ValueError('deployment expert runtime binding differs')
        proof = read(run/'preflight.json')
        if proof['status'] != 'PASS':
            raise ValueError('PRoot preflight not PASS')
        if setup is not None and setup.get('execution_runtime') != episode_runtime(record, dependencies):
            raise ValueError('Episode expert execution runtime hash/mode differs')
        legacy = binding is None and 'execution_profile' not in inputs
        if mode == 'process':
            rows = {r['check_id']: r for r in proof['checks']}
            required = ('worker.ipc', 'worker.ipc-timeout', 'resource.closure', 'native-egl')
            if (inputs.get('execution_profile') != 'PROCESS'
                    or proof.get('expert_runtime') != (binding or runtime)
                    or any(k not in rows or rows[k]['status'] != 'PASS' or rows[k]['required'] is not True
                           for k in required)
                    or rows['worker.ipc']['actual'] != {'mode':'process','isolation':'weak',
                                                        'security_boundary':False,'runtime':record}
                    or rows['worker.ipc-timeout']['actual'] != {'calls':1,'timeout_s':2}):
                raise ValueError('process preflight identity or evidence differs')
        elif legacy:
            # Historical I04 dictionary runs have IPC/dependency evidence, not full PROOT_COMPAT canaries.
            # Verify available evidence without rewriting it or awarding the newer execution profile.
            rows = {r['check_id']: r for r in proof['checks']}
            ipc=rows.get('worker.ipc',{}).get('actual')
            if not isinstance(ipc,dict) or ipc.get('runtime') != record or ipc.get('mode')!='proot' or ipc.get('isolation')!='weak' or ipc.get('security_boundary') is not False:
                raise ValueError('legacy preflight runtime/weak IPC identity differs')
            required = {'worker.ipc','resource.closure','native-egl'}
            if any(k not in rows or rows[k]['status']!='PASS' or rows[k]['required'] is not True for k in required):
                raise ValueError('legacy PRoot/resource/EGL/IPC evidence incomplete')
        else:
            if proof.get('expert_runtime') != (binding if binding is not None else runtime):
                raise ValueError('PRoot preflight runtime hash/configuration differs')
            if inputs.get('execution_profile') != 'PROOT_COMPAT':
                raise ValueError('explicit PRoot execution profile required')
            required = {'proot.compat', 'worker.ipc', 'worker.ipc-timeout', 'resource.closure', 'native-egl'}
            rows = {r['check_id']: r for r in proof['checks']}
            if any(k not in rows or rows[k]['status'] != 'PASS' or rows[k]['required'] is not True for k in required):
                raise ValueError('PROOT_COMPAT/resource/EGL/IPC evidence incomplete')
            compat=rows['proot.compat']['actual']; timed=rows['worker.ipc-timeout']['actual']
            if (compat.get('ptrace') != 'passed' or compat.get('rootfs') != 'dedicated-unbound-host-path-absent'
                    or compat.get('mapping') != 'rootfs-mapping-nonroot-ok' or compat.get('uid', 0) == 0
                    or compat.get('exit_code') != 7 or compat.get('timed_out') is not True
                    or compat.get('timeout_exit', 0) == 0 or compat.get('security_boundary') is not False
                    or timed != {'calls':1,'timeout_s':2}):
                raise ValueError('PROOT_COMPAT actual evidence differs')
            user=runtime.get('run_as')
            if user is not None and (compat['uid'],compat['gid']) != (user['uid'],user['gid']):
                raise ValueError('PROOT_COMPAT actual nonroot identity differs')
    job = read(run/'broker/harness-job.json')
    if job['isolation_backend'] != mode or job['sim_exit'] != 0 or read(run/'broker-exit.json')['exit'] != 0:
        raise ValueError('production Broker isolation/exit differs')
    if mode != 'bwrap' and (job.get('isolation') != 'weak' or job.get('security_boundary') is not False):
        raise ValueError('PRoot Broker must explicitly report weak isolation')
    if mode == 'bwrap' and (job.get('isolation') != 'ok' or job.get('security_boundary') is not None):
        raise ValueError('default Broker bwrap boundary differs')
    return {'mode': mode, 'security_boundary': False if mode != 'bwrap' else None,
            'profile': 'PROCESS' if mode == 'process' else ('legacy-proot-dictionary' if binding is None and 'execution_profile' not in inputs else 'PROOT_COMPAT') if mode == 'proot' else 'strong-bwrap',
            'runtime': episode_runtime(record, dependencies)}


def preflight(root, profile, level, *, restored=None, output_root=None, run_proof=None, expert_runtime=None):
    if level not in range(5): raise ValueError('preflight level must be 0..4')
    if expert_runtime is not None and profile != 'native-mujoco':
        raise ValueError('expert runtime is only supported by explicit native-mujoco reproduction')
    binding, runtime, runtime_metadata, dependencies = runtime_selection(expert_runtime)
    env = probe_environment(root, profile, min(level, 2), expert_runtime=runtime) if runtime is not None else probe_environment(root, profile, min(level, 2))
    checks = []
    def add(id, at, status, expected, actual, evidence=None, fix=None, required=True):
        checks.append(dict(check_id=id, profile=profile, level=at, status=status,
            expected=expected, actual=actual, evidence=evidence, failure_reason=None if status=='PASS' else str(actual),
            suggested_fix=fix, required=required))
    for row in env['checks']:
        bwrap_only = runtime is not None and row['name'] in ('tool:bwrap', 'bwrap-namespaces')
        add(row['name'], row['level'], row['status'], 'diagnostic only for explicit weak runtime' if bwrap_only else 'selected profile prerequisite', row['detail'], fix=row.get('remedy'), required=False if bwrap_only else row['required'])
    git = subprocess.run(['git','-C',str(root),'rev-parse','HEAD'],capture_output=True,text=True)
    add('code.sha',0,'PASS' if git.returncode==0 else 'FAIL','full Git SHA',git.stdout.strip(),fix='use pinned complete checkout')
    if output_root:
        target=Path(output_root)
        add('output.permissions',0,'PASS' if target.is_dir() and os.access(target,os.W_OK) else 'BLOCKED','existing writable output parent',str(target),fix='provision an explicit persistent directory')
    if level>=2:
        if restored:
            manifest,roots=restored_roots(restored); result=verify_manifest(manifest,roots)
            add('resource.closure',2,result['status'],'all selected files and recursive refs match',{'files':result['files'],'bytes':result['total_bytes']},str(Path(restored)/'manifest.json'),fix='restore complete same-identity backup')
        else:
            add('resource.closure',2,'BLOCKED','explicit restored resources','not supplied',fix='pass --restored')
    if level>=3:
        # Real selected-runtime IPC canary; never infer readonly/namespace isolation for PRoot.
        if profile=='native-mujoco':
            import tempfile
            from datafarm.adapters.agent_harness.scene_execution import run_expert
            if runtime is not None and runtime['mode']=='proot':
                try:
                    actual = probe_proot_compat(runtime)
                    add('proot.compat',3,'PASS','actual nonroot ptrace/rootfs/mapping/timeout/exit',actual)
                except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
                    add('proot.compat',3,'FAIL','actual nonroot ptrace/rootfs/mapping/timeout/exit',str(exc),fix='install explicit PRoot and deploy publicly readable runtime/helper; no source permission mutation')
            with tempfile.TemporaryDirectory(prefix='datafarm-worker-probe-') as d:
                expert=Path(d)/'expert.py'; expert.write_text('def run(actions):\n    assert actions.observe()["canary"] == 7\n')
                class Actions:
                    calls = 0
                    def observe(self):
                        self.calls += 1
                        return {'canary':7}
                actions = Actions()
                try:
                    run_expert(expert,actions,timeout_s=20,max_calls=1,runtime=runtime,expected_source=expert.read_bytes())
                    if runtime is not None and (selected_expert_runtime(runtime)[1] != runtime_metadata or runtime_dependency_record(runtime) != dependencies):
                        raise ValueError('selected PRoot runtime changed during preflight')
                    if actions.calls != 1: raise ValueError('worker did not complete actual IPC')
                    add('worker.ipc',3,'PASS','actual selected-runtime worker observes and returns', {'mode':runtime['mode'],'isolation':'weak','security_boundary':False,'runtime':runtime_metadata} if runtime is not None else 'actual IPC complete; strong bwrap allowlist/network/PID isolation')
                except Exception as exc:
                    add('worker.ipc',3,'FAIL','real selected-runtime IPC',type(exc).__name__+': '+str(exc),fix='inspect explicit worker interpreter/mounts/loader; no automatic fallback')
                if runtime is not None:
                    expert.write_text('def run(actions):\n    actions.observe()\n    while True:\n        pass\n')
                    timed_actions = Actions()
                    try:
                        run_expert(expert,timed_actions,timeout_s=2,max_calls=1,runtime=runtime,expected_source=expert.read_bytes())
                    except TimeoutError:
                        add('worker.ipc-timeout',3,'PASS' if timed_actions.calls == 1 else 'FAIL','IPC followed by bounded worker timeout',{'calls':timed_actions.calls,'timeout_s':2})
                    except Exception as exc:
                        add('worker.ipc-timeout',3,'FAIL','IPC followed by bounded worker timeout',str(exc))
                    else:
                        add('worker.ipc-timeout',3,'FAIL','IPC followed by bounded worker timeout','worker unexpectedly returned')
        add('agent.provider',3,'SKIP','optional explicitly authorized paid model test','no model calls required by this frozen-artifact smoke',required=False)
    if level>=4:
        if run_proof:
            proof=verify_native(run_proof)
            prior=read(Path(run_proof)/'run.json')['inputs']
            selected=binding if binding is not None else runtime
            matches=prior.get('expert_runtime') == selected
            if binding is None and runtime is not None:
                matches=matches and prior.get('expert_runtime_record')==runtime_metadata and prior.get('expert_runtime_dependencies')==dependencies
            if restored is not None:
                matches=matches and prior.get('resource_manifest')==restored_roots(restored)[0]['manifest_sha256']
            add('production.selection',4,'PASS' if matches else 'FAIL','same selected runtime/dependencies and restored resources',
                'matched' if matches else 'proof runtime or resource identity differs',str(Path(run_proof)/'run.json'))
            add('production.smoke',4,proof['status'],'independent raw readback of completed native smoke',proof,str(Path(run_proof)/'run.json'))
        else:
            add('production.smoke',4,'BLOCKED','completed source-bound native smoke and separate verify','execute native then verify; preflight never self-certifies production',fix='run reproduction.py native and verify --run')
    if runtime is not None:
        try:
            check_expert_runtime(binding)
            if selected_expert_runtime(runtime)[1] != runtime_metadata or runtime_dependency_record(runtime) != dependencies:
                raise ValueError('selected PRoot runtime changed during preflight')
            add('runtime.identity',3 if level>=3 else level,'PASS','unchanged runtime dependencies', 'matched')
        except (ValueError, OSError, KeyError) as exc:
            add('runtime.identity',3 if level>=3 else level,'FAIL','unchanged runtime dependencies',str(exc))
    states=[r['status'] for r in checks if r['required']]
    status='FAIL' if 'FAIL' in states else 'BLOCKED' if 'BLOCKED' in states else 'PASS'
    return dict(schema='datafarm.reproduction-preflight/1',profile=profile,level=level,status=status,checks=checks,
        expert_runtime=binding if binding is not None else runtime, expert_runtime_record=runtime_metadata, expert_runtime_dependencies=dependencies, execution_profile=('PROCESS' if runtime['mode']=='process' else 'PROOT_COMPAT') if runtime is not None else 'strong-bwrap',
        environment_fingerprint=inventory(),scope='explicit bounded infrastructure checks; no task capability or visual acceptance')


class Stages:
    def __init__(self, output, inputs, resume=False):
        self.output=Path(output).resolve();self.path=self.output/'run.json'
        identity=sha256_json(inputs)
        if self.output.exists():
            if not resume or not self.path.is_file(): raise ValueError('fresh output required; explicit --resume for owned run')
            self.state=read(self.path)
            if self.state['input_sha256']!=identity: raise ValueError('resume input/source identity differs')
        else:
            self.output.mkdir(parents=True)
            self.state=dict(schema='datafarm.reproduction-run/1',status='working',inputs=inputs,input_sha256=identity,stages={},started_at=utc_now())
            self.save()
    def save(self): atomic_write_json(self.path,self.state)
    def stage(self,name,argv,*,env=None,timeout=180,outputs=()):
        old=self.state['stages'].get(name)
        if old:
            if old['status']=='PASS':
                if any(not Path(f).is_file() or sha256_file(f)!=h for f,h in old['outputs'].items()): raise ValueError('completed stage output drifted: '+name)
                return
            raise ValueError('incomplete/failed stage retained; new run ID required: '+name)
        item=dict(status='RUNNING',argv=list(map(str,argv)),started_at=utc_now());self.state['stages'][name]=item;self.save()
        log=self.output/(name+'.log')
        try:
            with log.open('xb') as handle:
                process=subprocess.Popen(list(map(str,argv)),cwd=ROOT,env=env,stdout=handle,stderr=subprocess.STDOUT,start_new_session=True)
                item['pid']=process.pid;self.save()
                try: code=process.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    import signal
                    os.killpg(process.pid,signal.SIGKILL);process.wait();raise TimeoutError(name+' exceeded bounded timeout')
            item.update(returncode=code,status='PASS' if code==0 else 'FAIL',finished_at=utc_now(),log=str(log),outputs={str(f):sha256_file(f) for f in outputs if Path(f).is_file()})
            if code or len(item['outputs'])!=len(outputs): item['status']='FAIL';raise RuntimeError(name+' failed; see '+str(log))
        except BaseException as exc:
            item.update(status='FAIL',reason=type(exc).__name__+': '+str(exc));self.state['status']='failed';raise
        finally:self.save()


def native_deployment_config(work, task, contract, bundle, anchor, *, expert_runtime=None, runtime_dependencies=None, retained_scene=None):
    """The existing Phase-2 smoke deployment, not a task/Robot API policy."""
    result = {'work':str(work),'layout':str(work/'layout.json'),'native_config':str(work/'run-config.json'),
        'scene_check_by_seed':{'101':str(work/'check.json')},'task_ref':task,'task_contract_ref':contract,
        'family':'family.native_smoke','expert_budget':{'timeout_s':60,'max_calls':10},
        'judge_freeze':{'directory':str(bundle),'sha256':anchor}}
    if retained_scene is not None:
        result['retained_scene'] = retained_scene
    if expert_runtime is not None:
        from datafarm.adapters.sandbox.scene_runtime import validate_runtime
        result['expert_runtime'] = validate_runtime(expert_runtime)
        if runtime_dependencies is not None: result['expert_runtime_dependencies'] = runtime_dependencies
    return result


def audit_deployment_inputs(run, store, setup, roots, inputs, bundle, anchor):
    """Read-only binding of retained inputs to the actually captured Expert/runtime."""
    from datafarm.kernel.artifacts import ArtifactRef
    work=run/'scene'; original=roots['run']/'scene'
    selected=roots['run']/'broker-attempt-101-position/expert_snapshot.py'
    digest=sha256_file(selected)
    expert=setup['expert_ref']
    if expert['kind']!='expert' or expert['sha256']!=digest or hashlib.sha256(store.load_bytes(ArtifactRef.from_dict(expert))).hexdigest()!=digest:
        raise ValueError('selected Expert/Episode source differs')
    if sha256_file(run/'broker/expert_snapshot.py')!=digest or (run/'broker/expert.sha256').read_text().split()!=[digest,'expert_snapshot.py']:
        raise ValueError('executed Expert snapshot/hash differs')
    note=read(run/'expert-source.json')
    if note['sha256']!=digest or Path(note['source']).resolve()!=selected.resolve() or note['new_model_calls']!=0:
        raise ValueError('selected Expert deployment binding differs')
    graph=store.load(ArtifactRef.from_dict(setup['scene_ref']))
    runtime=store.load(ArtifactRef.from_dict(setup['runtime_ref']))
    settings=read(work/'run-config.json')
    if graph['runtime_profile']!=setup['runtime_ref'] or runtime['backend']!='mujoco_native':
        raise ValueError('SceneGraph/Episode runtime binding differs')
    if settings!=read(original/'run-config.json') or read(work/'layout.json')!=read(original/'layout.json'):
        raise ValueError('restored native settings/layout differs')
    for key in ('control_profile','initial_joint_positions','settle_steps','solver'):
        if runtime[key]!=settings[key]: raise ValueError('native runtime configuration differs: '+key)
    if setup['control_profile']!=runtime['control_profile'] or setup['control_dt_s']!=runtime['control_dt_s'] or setup['initialization']['settle_steps']!=runtime['settle_steps']:
        raise ValueError('captured control/initialization differs')
    original_prepared=read(original/'prepared.json')
    if read(work/'prepared.original.json')!=original_prepared:
        raise ValueError('original prepared resource binding differs')
    expected=__import__('copy').deepcopy(original_prepared); mappings=[]
    for asset,entry in expected['assets'].items():
        if 'package' in entry: entry['package']=str(roots['robot'])
        if 'source_root' in entry: entry['source_root']=str(roots['simready']/Path(entry['source_root']).name)
        name=Path(entry['wrapper']).name;entry['wrapper']=str(work/'collision'/name)
        if sha256_file(work/'collision'/name)!=sha256_file(original/'collision'/name):
            raise ValueError('deployment collision wrapper differs: '+asset)
        mappings.append({'asset':asset,'package':entry.get('package'),'source_root':entry.get('source_root'),'wrapper':entry['wrapper']})
    if read(work/'prepared.json')!=expected or read(run/'deployment-locators.json')!={'original_manifest':inputs['resource_manifest'],'mappings':mappings,'frozen_ir_rewritten':False}:
        raise ValueError('deployment locator mapping differs')
    retained_binding = None
    if inputs.get('scene_mode') == 'retained_checked_scene':
        from datafarm.entry.reproduction_retained_scene import verify_receipt
        retained_binding = read(run/'deployment-config.json').get('retained_scene')
        receipt = verify_receipt(retained_binding, work=work, layout=work/'layout.json', checked=work/'check.json')
        if (receipt['resource_manifest'] != inputs['resource_manifest']
                or receipt['restored_root'] != str(Path(inputs['restored_root']).resolve())
                or receipt['scene_ref'] != setup['scene_ref'] or receipt['runtime_ref'] != setup['runtime_ref']
                or receipt['validator_sha256'] != inputs['retained_validator_sha256']):
            raise ValueError('retained deployment authority differs')
    elif inputs.get('scene_mode') is not None:
        raise ValueError('unknown reproduction scene mode')
    binding, runtime_config, runtime_metadata, dependencies = runtime_inputs(inputs)
    mode = runtime_config['mode'] if runtime_config is not None else 'bwrap'
    if runtime_config is None and setup.get('execution_runtime') is not None:
        raise ValueError('default bwrap Episode cannot carry a weak runtime')
    if runtime_config is not None and setup.get('execution_runtime') != episode_runtime(runtime_metadata, dependencies):
        raise ValueError('Episode expert runtime hash/mode differs')
    config=read(run/'deployment-config.json')
    if config!=native_deployment_config(work,setup['task_ref'],setup['task_contract_ref'],bundle,anchor,expert_runtime=runtime_config,runtime_dependencies=dependencies,retained_scene=retained_binding):
        raise ValueError('production deployment configuration differs')
    adapter=read(run/'adapter.json'); trusted=adapter['rollout']['trusted_scene']
    configuration=sha256_file(run/'deployment-config.json')
    expected_trusted={'configuration_sha256':configuration,'entry':'datafarm.entry.scene_job','factory_sha256':inputs['factory_sha256']}
    isolation={'mode':'bwrap'} if runtime_config is None else {'mode':mode,'acknowledge_weak_isolation':True}
    if runtime_config is None: expected_trusted['expert_isolation']='bwrap'
    if trusted!=expected_trusted or adapter['isolation']['rollout']!=isolation:
        raise ValueError('Broker trusted configuration/source differs')
    argv=adapter['rollout']['sim']['argv']
    flags=[('--config',str(run/'deployment-config.json')),('--config-sha256',configuration),('--factory-sha256',inputs['factory_sha256']),('--expert','{run_dir}/expert_snapshot.py:{expert_class}')]
    if runtime_config is None: flags.append(('--expert-isolation','bwrap'))
    else:
        from datafarm.expert.adapter import validate_weak_rollout
        from datafarm.expert.util import ConfigError
        try: validate_weak_rollout(adapter)
        except ConfigError as exc: raise ValueError('PRoot Broker configuration differs: '+str(exc)) from exc
        if mode == 'proot' and '--expert-isolation' in argv: raise ValueError('PRoot Broker cannot claim bwrap execution')
        expected_argv=[inputs['python'],'-m','datafarm.entry.scene_job',
            '--factory',str(Path(inputs['root'])/'src/datafarm/entry/native_scene_rollout.py'),
            '--factory-sha256',inputs['factory_sha256'],'--config',str(run/'deployment-config.json'),
            '--expert','{run_dir}/expert_snapshot.py:{expert_class}','--seed','{seed}',
            '--attempt-id','{attempt_id}','--output','{run_dir}/native-parent/native',
            '--config-sha256',configuration]
        if mode == 'process': expected_argv += ['--expert-isolation','process']
        if argv != expected_argv: raise ValueError('PRoot Broker trusted argv differs')
    for flag,value in flags:
        if argv.count(flag)!=1 or argv[argv.index(flag)+1]!=value:
            raise ValueError('Broker execution configuration differs: '+flag)
    job=read(run/'broker/harness-job.json')
    if mode != 'bwrap' and (job.get('isolation_backend')!=mode or job.get('isolation')!='weak' or job.get('security_boundary') is not False):
        raise ValueError('Broker PRoot weak-isolation receipt differs')
    if job['seed']!=101 or job['purpose']!='dev' or job['attempt_id']!=setup['attempt_id']:
        raise ValueError('Broker authorized seed/attempt differs')
    return {'expert_sha256':digest,'runtime_binding':'PASS','configuration_sha256':configuration,'locator_mapping':'PASS',
            'expert_isolation':mode,'security_boundary':False if mode != 'bwrap' else None}

def native(restored,output,*,resume=False,expert_runtime=None,retained_checked_scene=False):
    if Path(output).exists() and not resume:raise ValueError('fresh output required; explicit --resume for owned run')
    binding, runtime, runtime_metadata, dependencies = runtime_selection(expert_runtime)
    restored=Path(restored).resolve();manifest,roots=restored_roots(restored)
    resource=verify_manifest(manifest,roots)
    if resource['status']!='PASS':raise ValueError('restored resource closure not PASS')
    if 'run' not in roots:raise ValueError('native baseline requires explicit run resource root')
    inputs={'resource_manifest':manifest['manifest_sha256'],'root':str(ROOT),'python':sys.executable,
        'source_sha':subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip(),
        'runner_sha256':sha256_file(Path(__file__)), 'factory_sha256':sha256_file(ROOT/'src/datafarm/entry/native_scene_rollout.py'),
        'restored_root':str(restored),'environment':None,'backend':'mujoco_native','kind':'Frozen-artifact Smoke Test; approximate environment reproduction'}
    if retained_checked_scene:
        inputs['scene_mode'] = 'retained_checked_scene'
        inputs['kind'] = 'Frozen-artifact Smoke Test; retained historical qualification, NOT fresh scene check'
        inputs['retained_validator_sha256'] = sha256_file(ROOT/'src/datafarm/entry/reproduction_retained_scene.py')
    # Inventory timestamps must not invalidate legitimate resume.
    inputs['environment']=sha256_json({'python':sys.version,'packages':inventory()['packages']})
    if runtime is not None:
        inputs['expert_runtime']=binding if binding is not None else runtime
        inputs['execution_profile']='PROCESS' if runtime['mode']=='process' else 'PROOT_COMPAT'
        if binding is None:
            inputs.update(expert_runtime_record=runtime_metadata, expert_runtime_dependencies=dependencies)
    stages=Stages(output,inputs,resume);out=stages.output;run=roots['run'];work=out/'scene'
    prerequisites=read(out/'preflight.json') if (out/'preflight.json').is_file() else preflight(ROOT,'native-mujoco',3,restored=restored,expert_runtime=expert_runtime)
    if prerequisites['status']=='PASS' and prerequisites.get('expert_runtime') != (binding if binding is not None else runtime): raise ValueError('preflight expert runtime identity differs')
    if not (out/'preflight.json').exists():write_new(out/'preflight.json',prerequisites)
    if prerequisites['status']!='PASS':
        stages.state['status']='failed';stages.save()
        raise ValueError('Native L3 prerequisite failed; retained preflight.json, new run required')
    check_expert_runtime(binding)
    if not work.exists():
        shutil.copytree(run/'scene',work)
        prepared=read(work/'prepared.json')
        if retained_checked_scene:
            shutil.copyfile(work/'prepared.json', work/'prepared.original.json')
        else:
            write_new(work/'prepared.original.json',prepared)
        mappings=[]
        for asset,entry in prepared['assets'].items():
            if 'package' in entry:
                entry['package']=str(roots['robot'])
            if 'source_root' in entry:
                entry['source_root']=str(roots['simready']/Path(entry['source_root']).name)
            entry['wrapper']=str(work/'collision'/Path(entry['wrapper']).name)
            mappings.append({'asset':asset,'package':entry.get('package'),'source_root':entry.get('source_root'),'wrapper':entry['wrapper']})
        atomic_write_json(work/'prepared.json',prepared)
        write_new(out/'deployment-locators.json',{'original_manifest':manifest['manifest_sha256'],'mappings':mappings,'frozen_ir_rewritten':False})
    env={**os.environ,'MUJOCO_GL':'egl','PYOPENGL_PLATFORM':'egl','PYTHONPATH':str(ROOT/'src')}
    retained_binding = None
    if retained_checked_scene:
        stages.stage('retained-scene-validate', [sys.executable, '-m',
            'datafarm.entry.reproduction_retained_scene', '--restored', restored, '--work', work,
            '--output', out/'retained-scene.json'], env=env, outputs=[out/'retained-scene.json'])
        retained_binding = {'path': str(out/'retained-scene.json'),
                            'sha256': sha256_file(out/'retained-scene.json')}
        from datafarm.entry.reproduction_retained_scene import verify_receipt
        verify_receipt(retained_binding, work=work, layout=work/'layout.json', checked=work/'check.json')
    else:
        stages.stage('scene-plan',[sys.executable,ROOT/'tools/scene_assemble.py','plan','--work',work,'--spec',work/'layout.json'],env=env,outputs=[work/'plan.json'])
        stages.stage('scene-check',[sys.executable,ROOT/'tools/scene_assemble.py','check','--work',work,'--spec',work/'layout.json','--backend','mujoco_native','--mujoco-config',work/'run-config.json'],env=env,outputs=[work/'check.json'])
    expected=read(run/'scene/check.json')['scene_graph'];actual=read(work/'check.json')['scene_graph']
    if actual!=expected:raise ValueError('fresh check changed frozen scene identity; do not alter Task/Judge to force pass')
    # Retain distinct real author/reviewer executions only after EXACT request equality.
    from datafarm.judge.compiler import JudgeCompiler
    class Retained:
        fingerprint=sha256_json({'author':sha256_file(run/'judge-author-low-12000/author-response.json'),'reviewer':sha256_file(run/'reviewer-response.json'),'mode':'exact retained request receipts; no provider requests'})
        def complete(self,role,payload):
            request=run/('author-request.json' if role=='judge_author' else 'reviewer-request.json')
            if read(request)!=payload:raise ValueError('retained Judge execution request differs; never resend implicitly')
            response=read(run/('judge-author-low-12000/author-response.json' if role=='judge_author' else 'reviewer-response.json'))
            return response['value'],response['execution']
    judge_result_path=out/'judge-build-result.json'
    if not judge_result_path.exists():
        result=JudgeCompiler(Retained(),max_candidates=1).build(read(run/'judge-input.json'),out/'judge-build',dependencies={'source-task':run/'task-ref.json','checked-scene':run/'scene/check.json'})
        write_new(judge_result_path,result)
    build=read(judge_result_path)
    if build['status']!='frozen' or build.get('ready_for_cap') is not True:raise ValueError('same-criteria source-bound Judge freeze failed; see judge build')
    # New deployment freeze is explicit. The historical frozen bytes remain untouched.
    from datafarm.kernel.store import ArtifactStore
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.judge.contract_binding import bind_contract
    store=ArtifactStore(work/'store');task=read(run/'task-ref.json');bundle=Path(build['bundle']);anchor=build['freeze_ref']['sha256']
    contract=bind_contract(store,task,actual,bundle,anchor).to_dict();write_new(out/'contract-ref.json',contract)
    source=run/'broker-attempt-101-position/expert_snapshot.py'
    if not source.is_file():raise ValueError('retained successful Expert snapshot missing from selected closure')
    write_new(out/'expert-source.json',{'source':str(source),'sha256':sha256_file(source),'origin':'historical host-authored diagnostic, NOT CaP','new_model_calls':0})
    config=native_deployment_config(work,task,contract,bundle,anchor,expert_runtime=runtime,runtime_dependencies=dependencies,retained_scene=retained_binding)
    write_new(out/'deployment-config.json',config)
    from datafarm.entry.scene_job import bind_scene_adapter
    from datafarm.expert.rollout import LocalRolloutBackend,AttemptSpec,prepare_run_dir
    raw={'schema':'datafarm.expert-harness.adapter/1','identity_profile':'datafarm.logical-identity/1','task_id':store.load(__import__('datafarm.kernel.artifacts',fromlist=['ArtifactRef']).ArtifactRef.from_dict(task))['payload']['task_id'],'rollout':{'backend':'local'},'verifier':{},'expert':{},'isolation':{'rollout':{'mode':'bwrap'} if runtime is None else {'mode':runtime['mode'],'acknowledge_weak_isolation':True}}}
    factory=ROOT/'src/datafarm/entry/native_scene_rollout.py'
    bound=bind_scene_adapter(raw,factory=factory,factory_sha256=sha256_file(factory),config=out/'deployment-config.json',store_root=store.root,contract_ref_document=out/'contract-ref.json',bundle=bundle,anchor=anchor)
    write_new(out/'adapter.json',bound)
    class Adapter:
        raw=bound;rollout=bound['rollout']
        def isolation(self,n):return bound['isolation'][n]
        def shell_paths(self,p):return p
        def x(self,value,**kw):
            kw.pop('keep_env',None)
            return [v.format(**kw) for v in value] if isinstance(value,list) else value.format(**kw)
    job=out/'broker';ep=job/'native-parent/native/episode-ref.json'
    check_expert_runtime(binding)
    if not job.exists():
        spec=AttemptSpec('attempt.phase2.native.101','dev',101,'Expert',job,'job.phase2.native')
        adapter=Adapter();prepare_run_dir(spec,source.read_bytes(),adapter)
        backend=LocalRolloutBackend(adapter,masked=[str(bundle),str(out/'contract-ref.json')])
        os.environ.update({k:env[k] for k in ('MUJOCO_GL','PYOPENGL_PLATFORM','PYTHONPATH')})
        receipt=backend.launch(spec);write_new(out/'broker-launch.json',receipt)
        process=backend.procs[spec.attempt_id]
        try:code=process.wait(timeout=90)
        except subprocess.TimeoutExpired:
            import signal
            os.killpg(process.pid,signal.SIGKILL);process.wait();raise
        write_new(out/'broker-exit.json',{'exit':code})
    if not ep.is_file():raise ValueError('Broker produced no Episode; retain failure, use new run')
    try:
        captured=store.load(ArtifactRef.from_dict(read(ep)['episode_ref']))['payload']['setup']
        execution=audit_expert_execution(out,inputs,captured)
        audit_deployment_inputs(out,store,captured,roots,inputs,bundle,anchor)
    except (ValueError, RuntimeError, OSError, KeyError, TypeError):
        stages.state['status']='failed';stages.save();raise
    check_expert_runtime(binding)
    stages.stage('judge-evaluate',[sys.executable,'-m','datafarm.entry.judge_cli','evaluate-recorded','--store',store.root,'--bundle',bundle,'--freeze-sha256',anchor,'--episode-ref',ep,'--contract-ref',out/'contract-ref.json','--output',out/'judge-verdict.json'],env=env,outputs=[out/'judge-verdict.json'])
    variants={'schema':'datafarm.isaac-render-variants/1','materials':[],'material_sets':[{'set_id':'m0','members':[]}],'lights':[],'light_sets':[{'set_id':'l0','members':[]}],'virtual_views':{'third_person':{'eye_m':[0.2,-1.5,1.7],'target_m':[-0.16,0,0.95],'intrinsics':{'fx':420.,'fy':420.,'cx':320.,'cy':240.,'width':640,'height':480},'fps':30}},'output':{'codec':'h264','crf':18,'format':'mp4'}}
    # Derive virtual-view parameters from unchanged historical RenderSpec, not an invented camera.
    from datafarm.kernel.artifacts import ArtifactRef
    historical=store.load(ArtifactRef.from_dict(read(run/'production-render-spec.json')['render_spec']))
    from datafarm.render.plan import pose_matrix
    virtual=next(v for v in historical['views'] if v['kind']=='virtual');matrix=pose_matrix(virtual['pose']);eye=matrix[:3,3];target=eye+matrix[:3,2]
    variants['virtual_views']['third_person'].update(eye_m=eye.tolist(),target_m=target.tolist(),intrinsics=virtual['intrinsics'])
    write_new(out/'variants.json',variants)
    stages.stage('render-spec',[sys.executable,ROOT/'tools/render_episode.py','spec','--work',work,'--episode',ep,'--variants',out/'variants.json','--render',json.dumps({'engine':'mujoco_native','views':['head','left_wrist','third_person'],'materials':1,'lights':1}),'--out',out/'render-spec.json'],env=env,outputs=[out/'render-spec.json'])
    stages.stage('state-playback',[sys.executable,ROOT/'tools/render_episode.py','render','--work',work,'--spec',out/'render-spec.json','--out',out/'render.json','--headless'],env=env,outputs=[out/'render.json'])
    stages.stage('hdf5-export',[sys.executable,'-m','datafarm.entry.episode_export','--store',store.root,'--episode-ref',ep,'--render-manifest',out/'render.json','--verdict',out/'judge-verdict.json','--output',out/'episode.h5','--manifest',out/'hdf5.json'],env=env,outputs=[out/'episode.h5',out/'hdf5.json'])
    check_expert_runtime(binding)
    if retained_checked_scene:
        stages.state['scene_qualification'] = 'retained historical evidence; no fresh scene qualification'
    stages.state['status']='awaiting_independent_verify';stages.save()
    result = {'status':'PASS','run':str(out),'expert_execution':execution,'scope':'real Native production infrastructure smoke; independent verify still required; no full task/visibility acceptance'}
    if retained_checked_scene:
        result.update(scene_mode='retained_checked_scene', fresh_qualification=False,
                      scope='current execution using retained historical scene qualification; independent verify still required; no global gate acceptance')
    return result


def audit_source_images(store, payload, episode_ref, manifest_ref, path, *, variants=(), camera_ids=()):
    """Audit explicit selected streams against raw PNGs or legacy decoded video.

    Default selection still requires all unambiguous source streams. Subsets must
    be explicitly requested, never inferred from possibly incomplete HDF5 bytes.
    No visibility, physics or task acceptance is asserted.
    """
    import h5py
    import numpy as np
    from datafarm.adapters.export.hdf5_frames import load_streams, _decode_video, decode_image
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.render.plan import pose_matrix, static_camera_world, optical_offset
    from datafarm.entry.reproduction_backend_contract import audit_hdf5, _audit_self_contained_hdf5

    streams = load_streams(store, payload, episode_ref, manifest_ref, variants, camera_ids=camera_ids)
    manifest = store.load(ArtifactRef.from_dict(manifest_ref))
    spec = store.load(ArtifactRef.from_dict(manifest['render_spec']))
    graph = store.load(ArtifactRef.from_dict(payload['setup']['scene_ref']))
    # Includes scalar terminal metadata and exact complete action-tail mapping.
    # Keep this audit independently callable, not dependent on its caller.
    audit_hdf5(payload, path, episode_ref)
    checked = []
    with h5py.File(path, 'r') as handle:
        _audit_self_contained_hdf5(handle)
        meta = handle['meta'].attrs
        if json.loads(meta['render_manifest_ref']) != manifest_ref:
            raise ValueError('HDF5 RenderManifest reference differs')
        capture = manifest.get('terminal_capture')
        if json.loads(meta.get('terminal_capture') or 'null') != capture:
            raise ValueError('HDF5 terminal capture differs from source RenderManifest')
        expected_completeness = 'complete' if capture is not None else 'unknown_legacy'
        if meta.get('image_completeness', 'unknown_legacy') != expected_completeness:
            raise ValueError('HDF5 terminal image completeness differs from source RenderManifest')
        selected_variants = {stream['camera_id']: stream['variant_id'] for stream, *_ in streams}
        if json.loads(meta['render_variants']) != selected_variants:
            raise ValueError('HDF5 selected camera variants differ')
        actual = {(c, v) for c in handle['frames'] for v in handle['frames'][c]}
        if actual != set(selected_variants.items()):
            raise ValueError('HDF5 camera/variant coverage differs')
        for key, values in (('camera_sync_groups', {s['camera_id']: s.get('sync_group') for s, *_ in streams}),
                            ('camera_rgb_sources', {s['camera_id']: 'raw_png' if 'rgb_frames' in s else 'legacy_decoded_mp4' for s, *_ in streams})):
            if key in meta and json.loads(meta[key]) != values:
                raise ValueError('HDF5 '+key+' differs from source RenderSpec/Manifest')
        for stream, steps, fps, intrinsics, poses in streams:
            camera, variant = stream['camera_id'], stream['variant_id']
            group = handle['frames'][camera][variant]
            for key in ('video', 'intrinsics', 'extrinsics'):
                if json.loads(group.attrs[key+'_ref']) != stream[key]:
                    raise ValueError(camera+': '+key+' reference differs')
            if group.attrs['fps'] != fps or group.attrs['camera_convention'] != 'opencv':
                raise ValueError(camera+': fps/convention differs')
            if dict(group['intrinsics'].attrs) != intrinsics:
                raise ValueError(camera+': intrinsics values differ')
            if not np.array_equal(group['T_world_camera'][:], poses):
                raise ValueError(camera+': extrinsics differ from manifest')
            if not np.array_equal(group['control_step'][:], steps):
                raise ValueError(camera+': source sampling grid differs')
            view = next(v for v in spec['views'] if v['view_id'] == stream['view_id'])
            for key, value in (('view_id', stream['view_id']), ('camera_kind', view['kind']),
                               ('sync_group', stream.get('sync_group', '')), ('time_source', 'episode.state_trace')):
                if key in group.attrs and group.attrs[key] != value:
                    raise ValueError(camera+': '+key+' differs from source view')
            if 'sync_group' in stream and group.attrs.get('sync_group') != stream['sync_group']:
                raise ValueError(camera+': explicit sync group missing')
            # Independently derive world-camera transforms from the declared view kind.
            if view['kind'] == 'physical':
                cam = next(c for c in graph['cameras'] if c['camera_id'] == camera)
                expected = [pose_matrix(payload['state_trace'][step]['entities'][cam['mount']]['links'][cam['link']]) @ optical_offset(cam)
                            if cam.get('link') else static_camera_world(graph, cam) for step in steps]
            else:
                expected = [pose_matrix(view['pose']) for _ in steps]
            observed = [pose_matrix({'position_m': p[:3], 'quaternion_xyzw': p[3:]}) for p in poses]
            if not np.allclose(observed, expected, rtol=0, atol=3e-6):
                raise ValueError(camera+': camera transform differs from source state')
            rgb = group['rgb']
            if rgb.shape != (len(steps), intrinsics['height'], intrinsics['width'], 3):
                raise ValueError(camera+': RGB/calibration shape differs')
            class CompareFrames:
                shape = rgb.shape
                name = rgb.name
                def __setitem__(self, index, image):
                    if not np.array_equal(rgb[index], image):
                        raise ValueError(camera+': decoded RGB differs at frame '+str(index))
            raw = 'rgb_frames' in stream
            if raw and any(key not in group.attrs for key in
                           ('view_id', 'camera_kind', 'sync_group', 'time_source')):
                raise ValueError(camera+': raw RGB view/sync/time provenance missing')
            rgb_source = 'raw_png' if raw else 'legacy_decoded_mp4'
            fidelity = 'exact_source_pixels' if raw else 'lossy_video_decode'
            for key, value in (('rgb_source', rgb_source), ('rgb_fidelity', fidelity)):
                if (raw or key in group.attrs) and group.attrs.get(key) != value:
                    raise ValueError(camera+': '+key+' differs from source images')
            if raw:
                refs = group.get('rgb_frame_refs')
                if (not isinstance(refs, h5py.Dataset) or refs.shape != (len(steps),) or
                        h5py.check_string_dtype(refs.dtype) is None or
                        [json.loads(r) for r in refs.asstr()[()]] != stream['rgb_frames']):
                    raise ValueError(camera+': raw RGB frame references differ')
                for index, reference in enumerate(stream['rgb_frames']):
                    if not np.array_equal(rgb[index], decode_image(store, reference, 'rgb', intrinsics)):
                        raise ValueError(camera+': raw RGB pixels differ from source artifact at frame '+str(index))
            elif 'rgb_frame_refs' in group:
                raise ValueError(camera+': legacy video has unexpected raw RGB references')
            # Authenticate/count/decode video even when PNGs are authoritative;
            # lossy video pixels must not replace or be compared to raw RGB.
            _decode_video(store, stream['video'], CompareFrames(), fps, write_rgb=not raw)
            terminal_status = 'UNKNOWN LEGACY'
            if 'terminal_capture' in stream:
                row = stream['terminal_capture']
                terminal = group['terminal']
                for modality, reference in row['images'].items():
                    image = decode_image(store, reference, modality, intrinsics)
                    if not np.array_equal(terminal[modality][()], image):
                        raise ValueError(camera+': terminal '+modality+' pixels differ from source artifact')
                transform = row['T_world_camera']
                observed_terminal = pose_matrix(transform)
                if view['kind'] == 'physical':
                    expected_terminal = (pose_matrix(payload['state_trace'][row['control_step']]['entities'][cam['mount']]['links'][cam['link']]) @ optical_offset(cam)
                                         if cam.get('link') else static_camera_world(graph, cam))
                else:
                    expected_terminal = pose_matrix(view['pose'])
                if not np.allclose(observed_terminal, expected_terminal, rtol=0, atol=3e-6):
                    raise ValueError(camera+': terminal camera transform differs from source state')
                terminal_status = 'PASS'
            checked.append({'camera': camera, 'variant': variant, 'frames': len(steps),
                            'all_decoded_pixels': 'PASS', 'rgb_source': rgb_source,
                            'video_integrity': 'PASS', 'terminal_pixels_time_pose_and_action_tail': terminal_status})
    return checked


def audit_run_integrity(run, store, payload, episode_ref):
    """Require production run/source/freeze evidence; thin copies cannot self-certify."""
    from datafarm.entry.reproduction_backend_contract import audit_hdf5
    from datafarm.kernel.artifacts import ArtifactRef
    from datafarm.judge.compiler import evaluate_bundle
    from datafarm.judge.contract_binding import verify_contract
    from datafarm.judge.episode_input import project_episode

    state = read(run/'run.json'); inputs = state['inputs']
    if sha256_json(inputs) != state['input_sha256'] or inputs['backend'] != 'mujoco_native':
        raise ValueError('run input/backend identity differs')
    if state['status'] not in ('awaiting_independent_verify', 'complete'):
        raise ValueError('production run has not finished capture/export')
    required = {'scene-plan', 'scene-check', 'judge-evaluate', 'render-spec', 'state-playback', 'hdf5-export'}
    if inputs.get('scene_mode') == 'retained_checked_scene':
        required = (required - {'scene-plan', 'scene-check'}) | {'retained-scene-validate'}
    elif inputs.get('scene_mode') is not None:
        raise ValueError('unknown reproduction scene mode')
    if set(state['stages']) != required:
        raise ValueError('production stage coverage differs')
    if inputs.get('scene_mode') == 'retained_checked_scene':
        retained_stage = state['stages']['retained-scene-validate']
        expected_argv = [inputs['python'], '-m', 'datafarm.entry.reproduction_retained_scene',
                         '--restored', inputs['restored_root'], '--work', str(run/'scene'),
                         '--output', str(run/'retained-scene.json')]
        if (retained_stage.get('argv') != expected_argv
                or set(retained_stage['outputs']) != {str(run/'retained-scene.json')}):
            raise ValueError('retained validation stage execution differs')
    for name, stage in state['stages'].items():
        if stage['status'] != 'PASS' or stage['returncode'] != 0 or not stage['outputs']:
            raise ValueError('incomplete production stage: '+name)
        for file, digest in stage['outputs'].items():
            path = Path(file).resolve()
            if not path.is_relative_to(run.resolve()) or sha256_file(path) != digest:
                raise ValueError('production stage output drifted: '+name)
    # Check bytes against the actual historical execution commit, not today's HEAD.
    source = inputs['source_sha']
    paths = {'src/datafarm/entry/reproduction.py': inputs['runner_sha256'],
             'src/datafarm/entry/native_scene_rollout.py': inputs['factory_sha256']}
    if inputs.get('scene_mode') == 'retained_checked_scene':
        paths['src/datafarm/entry/reproduction_retained_scene.py'] = inputs['retained_validator_sha256']
    for module, digest in payload['setup']['source_sha256'].items():
        paths['src/'+module.replace('.', '/')+'.py'] = digest
    value=inputs.get('expert_runtime')
    if value is not None:
        metadata=value.get('runtime', inputs.get('expert_runtime_record', {}))
        runtime_sources=metadata.get('launcher_source_sha256') if isinstance(metadata,dict) else None
        if (not isinstance(runtime_sources,dict) or ('scene_runtime.py' if metadata.get('mode')=='process' else 'scene_proot.py') not in runtime_sources
                or any(not isinstance(name,str) or Path(name).name!=name or not name.endswith('.py')
                       or not isinstance(digest,str) or len(digest)!=64
                       for name,digest in runtime_sources.items())):
            raise ValueError('PRoot runtime launcher source pin missing or malformed')
        for name,digest in runtime_sources.items(): paths['src/datafarm/adapters/sandbox/'+name]=digest
        runtime_inputs(inputs)
    for path, digest in paths.items():
        raw = subprocess.check_output(['git', '-C', str(ROOT), 'show', source+':'+path], stderr=subprocess.DEVNULL)
        if digest not in {hashlib.sha256(raw).hexdigest(), hashlib.sha256(raw.replace(b'\n', b'\r\n')).hexdigest()}:
            raise ValueError('execution source pin differs: '+path)
    locators = read(run/'deployment-locators.json')
    if locators['original_manifest'] != inputs['resource_manifest'] or locators['frozen_ir_rewritten']:
        raise ValueError('deployment resource identity differs')
    restored = inputs.get('restored_root')
    if restored is None:
        # Compatibility with earlier Phase-2 runs: explicit robot deployment mapping.
        packages = [Path(m['package']) for m in locators['mappings'] if m.get('package')]
        if not packages: raise ValueError('restored resource binding missing')
        restored = packages[0].parent.parent
    manifest, roots = restored_roots(restored)
    closure = verify_manifest(manifest, roots)
    if closure['status'] != 'PASS' or manifest['manifest_sha256'] != inputs['resource_manifest']:
        raise ValueError('restored resource closure differs')
    check = read(run/'scene/check.json'); setup = payload['setup']
    if not check['ok'] or check['scene_graph'] != setup['scene_ref']:
        raise ValueError('Episode is not bound to the passed scene check')
    build = read(run/'judge-build-result.json'); anchor = build['freeze_ref']['sha256']
    if build['status'] != 'frozen' or build['ready_for_cap'] is not True:
        raise ValueError('production Judge not frozen')
    bundle = Path(build['bundle'])
    deployment = audit_deployment_inputs(run, store, setup, roots, inputs, bundle, anchor)
    verify_contract(store, setup['task_contract_ref'], task_ref=setup['task_ref'],
                    scene_ref=setup['scene_ref'], bundle=bundle, anchor=anchor)
    if read(run/'contract-ref.json') != setup['task_contract_ref']:
        raise ValueError('run/Episode Judge contract differs')
    verdict = read(run/'judge-verdict.json')
    computed = evaluate_bundle(bundle, project_episode(payload), anchor)
    if computed != {k: v for k, v in verdict.items() if k not in ('receipt_ref', 'episode_ref')}:
        raise ValueError('retained Judge verdict differs from independent reevaluation')
    receipt = store.load(ArtifactRef.from_dict(verdict['receipt_ref']))
    if verdict['episode_ref'] != episode_ref or receipt['episode_ref'] != episode_ref or receipt['contract_ref'] != setup['task_contract_ref'] or receipt['freeze_sha256'] != anchor or receipt['result'] != computed:
        raise ValueError('Judge evaluation receipt/source differs')
    execution = audit_expert_execution(run, inputs, setup)
    export = read(run/'hdf5.json'); manifest_ref = read(run/'render.json')['render_manifest']
    if export['sha256'] != sha256_file(run/'episode.h5') or export['episode_ref'] != episode_ref or export['render_manifest_ref'] != manifest_ref:
        raise ValueError('HDF5 export hash/source differs')
    audit_hdf5(payload, run/'episode.h5', episode_ref)
    import h5py
    with h5py.File(run/'episode.h5', 'r') as handle:
        if json.loads(handle['meta'].attrs['judge_result']) != verdict:
            raise ValueError('HDF5 Judge result differs')
    return {'images': audit_source_images(store, payload, episode_ref, manifest_ref, run/'episode.h5'),
            'source_scope': 'exact Git bytes or explicit Windows CRLF checkout bytes; not arbitrary WIP',
            'restored_files': closure['files'], 'all_numeric_datasets': 'PASS', 'live_freeze': 'PASS', 'deployment': deployment, 'expert_execution': execution}


def verify_native(run, *, emit_samples=False):
    import h5py,numpy as np
    from datafarm.kernel.store import ArtifactStore
    from datafarm.kernel.artifacts import ArtifactRef
    run=Path(run).resolve()
    if not (run/'scene/store').is_dir(): raise ValueError('existing production store required; verifier is read-only')
    store=ArtifactStore(run/'scene/store');ref=read(run/'broker/native-parent/native/episode-ref.json')['episode_ref'];doc=store.load(ArtifactRef.from_dict(ref));p=doc['payload'];states=p['state_trace'];actions=p['actions'];report=[]
    def check(id,ok,actual):report.append({'check_id':id,'status':'PASS' if ok else 'FAIL','actual':actual})
    try:
        image_checks = audit_run_integrity(run, store, p, ref)
        check('production.integrity', True, image_checks)
    except (ValueError, RuntimeError, OSError, KeyError, TypeError) as exc:
        check('production.integrity', False, type(exc).__name__+': '+str(exc))
    check('episode.trace',len(states)==len(actions)+1 and p['termination']['trace_complete'],{'states':len(states),'actions':len(actions),'termination':p['termination']})
    job=read(run/'broker/harness-job.json');check('broker.exit',job['sim_exit']==0,job['sim_exit'])
    verdict=read(run/'judge-verdict.json');check('judge.evaluation',verdict['outcome']=='success',verdict['outcome'])
    manifest=store.load(ArtifactRef.from_dict(read(run/'render.json')['render_manifest']))
    with h5py.File(run/'episode.h5','r') as f:
        st=f['state/control_step'][:];ts=f['state/time_s'][:];intervals=f['action/interval_steps'][:]
        check('state.full',np.array_equal(st,[s['control_step'] for s in states]) and np.array_equal(ts,[s['time_s'] for s in states]) and np.all(np.diff(ts)>0),'full source control steps/timestamps')
        check('action.intervals',np.array_equal(intervals,[[a['control_step'],a['control_step']+1] for a in actions]),len(intervals))
        streams=[]
        for camera in f['frames']:
            for variant in f['frames'][camera]:
                g=f['frames'][camera][variant];steps=g['control_step'][:];times=g['time_s'][:];rgb=g['rgb'];n=len(steps)
                good=(n>0 and rgb.shape[0]==n and rgb.shape[-1]==3 and rgb.dtype==np.uint8 and np.array_equal(g['frame_index'][:],np.arange(n)) and np.all(np.diff(times)>0) and np.array_equal(times,ts[np.searchsorted(st,steps)]) and np.array_equal(g['action_interval_steps'][:],np.column_stack((steps[:-1],steps[1:]))) and g['T_world_camera'].shape==(n,7))
                check('camera.'+camera+'.'+variant,good,{'frames':n,'shape':list(rgb.shape),'sampled_steps':steps.tolist()})
                # Actual image bytes are sampled at first/middle/last; semantic grasp stages do not apply to TCP smoke.
                samples=[]
                for index in sorted({0,n//2,n-1}):
                    image=rgb[index];name='sample-'+camera+'-'+str(index)+'.png'
                    if emit_samples and not (run/name).exists():
                        from PIL import Image
                        Image.fromarray(image).save(run/name)
                    samples.append({'frame':index,'control_step':int(steps[index]),'std':float(image.std()),'image':name})
                check('pixels.'+camera,all(s['std']>0 for s in samples),samples);streams.append(camera)
                stream=next((x for x in manifest['streams'] if x['camera_id']==camera and x['variant_id']==variant),None)
                if stream is None:
                    check('binding.'+camera,False,'missing manifest stream');continue
                extrinsics=store.load(ArtifactRef.from_dict(stream['extrinsics']));intrinsics=store.load(ArtifactRef.from_dict(stream['intrinsics']))
                mapping=[x for x in manifest['frame_map'] if x['camera_id']==camera and x['variant_id']==variant]
                expected_pose=[x['T_world_camera']['position_m']+x['T_world_camera']['quaternion_xyzw'] for x in extrinsics['frames']]
                binding_ok=(stream['frame_count']==n and np.array_equal(g['T_world_camera'][:],expected_pose) and np.array_equal(steps,[x['control_step'] for x in mapping]) and all(x['intrinsics']==stream['intrinsics'] and x['extrinsics']==stream['extrinsics'] and x['image']==stream['video'] and x['status']=='ok' for x in mapping))
                check('binding.'+camera,binding_ok,{'intrinsics_ref':stream['intrinsics'],'extrinsics_ref':stream['extrinsics'],'frame_map':len(mapping),'convention':extrinsics.get('convention')})
                video=store.load_bytes(ArtifactRef.from_dict(stream['video']));check('video.'+camera,len(video)>0,{'bytes':len(video),'sha256':stream['video']['sha256']})
        check('multiview.coverage',set(streams)=={'camera.head','camera.left_wrist','view.third_person'},streams)
    check('manifest.source',manifest['episode']==ref and manifest['scene_graph']==p['setup']['scene_ref'] and manifest['state_playback']['status']=='verified',{'episode':manifest['episode'],'scene':manifest['scene_graph'],'state_playback':manifest['state_playback']})
    return {'schema':'datafarm.reproduction-alignment/1','status':'PASS' if all(c['status']=='PASS' for c in report) else 'FAIL','checks':report,'hdf5_sha256':sha256_file(run/'episode.h5'),'episode_ref':ref,'scope':'independent process raw array/trace/image readback; state playback != action replay; visibility NOT ACCEPTED'}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('preflight');p.add_argument('--profile',choices=['core','native-mujoco','isaac-lab','isaac-rtx'],required=True);p.add_argument('--level',type=int,choices=range(5),default=0);p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--restored',type=Path);p.add_argument('--output-root',type=Path);p.add_argument('--run-proof',type=Path);p.add_argument('--output',type=Path,required=True);p.add_argument('--expert-runtime',type=Path,help='explicit acknowledged process or PRoot JSON; omitted means strong bwrap')
    p=sub.add_parser('native');p.add_argument('--restored',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--resume',action='store_true');p.add_argument('--expert-runtime',type=Path,help='explicit acknowledged process or PRoot JSON with nonroot run_as when host is root')
    p.add_argument('--retained-checked-scene', action='store_true', help='opt in to authenticated historical tabletop qualification; no fresh scene plan/check')
    p=sub.add_parser('verify');p.add_argument('--run',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(argv)
    try:
        if getattr(args,'expert_runtime',None) is not None and not isinstance(read(args.expert_runtime),dict):
            raise ValueError('explicit expert-runtime JSON must be an object; no implicit bwrap fallback')
        if args.command=='preflight': result=preflight(args.root,args.profile,args.level,restored=args.restored,output_root=args.output_root,run_proof=args.run_proof,expert_runtime=args.expert_runtime)
        elif args.command=='native': result=native(args.restored,args.output,resume=args.resume,expert_runtime=args.expert_runtime,**({'retained_checked_scene':True} if args.retained_checked_scene else {}))
        else:result=verify_native(args.run)
        if args.command!='native':write_new(args.output,result)
        print(json.dumps(result,indent=2));return 0 if result['status']=='PASS' else 2
    except (ValueError,RuntimeError,OSError,KeyError,TypeError) as exc:
        failure={'status':'FAIL','operation':args.command,'reason':type(exc).__name__+': '+str(exc)}
        print(json.dumps(failure),file=sys.stderr);return 2

if __name__=='__main__':raise SystemExit(main())
