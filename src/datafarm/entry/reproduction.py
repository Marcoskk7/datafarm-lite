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


def preflight(root, profile, level, *, restored=None, output_root=None, run_proof=None):
    if level not in range(5): raise ValueError('preflight level must be 0..4')
    env = probe_environment(root, profile, min(level, 2))
    checks = []
    def add(id, at, status, expected, actual, evidence=None, fix=None, required=True):
        checks.append(dict(check_id=id, profile=profile, level=at, status=status,
            expected=expected, actual=actual, evidence=evidence, failure_reason=None if status=='PASS' else str(actual),
            suggested_fix=fix, required=required))
    for row in env['checks']:
        add(row['name'], row['level'], row['status'], 'selected profile prerequisite', row['detail'], fix=row.get('remedy'), required=row['required'])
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
        # A real guest IPC/readonly/private-boundary canary, no paid model/provider call.
        if profile=='native-mujoco':
            import tempfile
            from datafarm.adapters.agent_harness.scene_execution import run_expert
            with tempfile.TemporaryDirectory(prefix='datafarm-worker-probe-') as d:
                expert=Path(d)/'expert.py'; expert.write_text('def run(actions):\n    assert actions.observe()["canary"] == 7\n')
                class Actions:
                    def observe(self): return {'canary':7}
                try:
                    run_expert(expert,Actions(),timeout_s=20,max_calls=1,expected_source=expert.read_bytes())
                    add('worker.ipc',3,'PASS','real strong bwrap worker observes and returns','actual IPC complete; repository allowlist/network/PID isolation')
                except Exception as exc:
                    add('worker.ipc',3,'FAIL','real strong bwrap IPC',type(exc).__name__+': '+str(exc),fix='inspect worker interpreter/mounts/loader; never substitute PRoot')
        add('agent.provider',3,'SKIP','optional explicitly authorized paid model test','no model calls required by this frozen-artifact smoke',required=False)
    if level>=4:
        if run_proof:
            proof=verify_native(run_proof)
            add('production.smoke',4,proof['status'],'independent raw readback of completed native smoke',proof,str(Path(run_proof)/'run.json'))
        else:
            add('production.smoke',4,'BLOCKED','completed source-bound native smoke and separate verify','execute native then verify; preflight never self-certifies production',fix='run reproduction.py native and verify --run')
    states=[r['status'] for r in checks if r['required']]
    status='FAIL' if 'FAIL' in states else 'BLOCKED' if 'BLOCKED' in states else 'PASS'
    return dict(schema='datafarm.reproduction-preflight/1',profile=profile,level=level,status=status,checks=checks,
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


def native(restored,output,*,resume=False):
    if Path(output).exists() and not resume:raise ValueError('fresh output required; explicit --resume for owned run')
    restored=Path(restored).resolve();manifest,roots=restored_roots(restored)
    resource=verify_manifest(manifest,roots)
    if resource['status']!='PASS':raise ValueError('restored resource closure not PASS')
    if 'run' not in roots:raise ValueError('native baseline requires explicit run resource root')
    inputs={'resource_manifest':manifest['manifest_sha256'],'root':str(ROOT),'python':sys.executable,
        'source_sha':subprocess.check_output(['git','-C',str(ROOT),'rev-parse','HEAD'],text=True).strip(),
        'runner_sha256':sha256_file(Path(__file__)), 'factory_sha256':sha256_file(ROOT/'src/datafarm/entry/native_scene_rollout.py'),
        'environment':None,'backend':'mujoco_native','kind':'Frozen-artifact Smoke Test; approximate environment reproduction'}
    # Inventory timestamps must not invalidate legitimate resume.
    inputs['environment']=sha256_json({'python':sys.version,'packages':inventory()['packages']})
    prerequisites=preflight(ROOT,'native-mujoco',3,restored=restored)
    if prerequisites['status']!='PASS':raise ValueError('Native L3 prerequisite failed; run preflight for diagnostics')
    stages=Stages(output,inputs,resume);out=stages.output;run=roots['run'];work=out/'scene'
    if not (out/'preflight.json').exists():write_new(out/'preflight.json',prerequisites)
    if not work.exists():
        shutil.copytree(run/'scene',work)
        prepared=read(work/'prepared.json');write_new(work/'prepared.original.json',prepared)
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
    from datafarm.judge.contract_binding import bind_contract
    store=ArtifactStore(work/'store');task=read(run/'task-ref.json');bundle=Path(build['bundle']);anchor=build['freeze_ref']['sha256']
    contract=bind_contract(store,task,actual,bundle,anchor).to_dict();write_new(out/'contract-ref.json',contract)
    source=run/'broker-attempt-101-position/expert_snapshot.py'
    if not source.is_file():raise ValueError('retained successful Expert snapshot missing from selected closure')
    write_new(out/'expert-source.json',{'source':str(source),'sha256':sha256_file(source),'origin':'historical host-authored diagnostic, NOT CaP','new_model_calls':0})
    config={'work':str(work),'layout':str(work/'layout.json'),'native_config':str(work/'run-config.json'),
        'scene_check_by_seed':{'101':str(work/'check.json')},'task_ref':task,'task_contract_ref':contract,
        'family':'family.native_smoke','expert_budget':{'timeout_s':60,'max_calls':10},'judge_freeze':{'directory':str(bundle),'sha256':anchor}}
    write_new(out/'deployment-config.json',config)
    from datafarm.entry.scene_job import bind_scene_adapter
    from datafarm.expert.rollout import LocalRolloutBackend,AttemptSpec,prepare_run_dir
    raw={'schema':'datafarm.expert-harness.adapter/1','identity_profile':'datafarm.logical-identity/1','task_id':store.load(__import__('datafarm.kernel.artifacts',fromlist=['ArtifactRef']).ArtifactRef.from_dict(task))['payload']['task_id'],'rollout':{'backend':'local'},'verifier':{},'expert':{},'isolation':{'rollout':{'mode':'bwrap'}}}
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
    stages.state['status']='awaiting_independent_verify';stages.save()
    return {'status':'PASS','run':str(out),'scope':'real Native production infrastructure smoke; independent verify still required; no full task/visibility acceptance'}


def verify_native(run, *, emit_samples=False):
    import h5py,numpy as np
    from datafarm.kernel.store import ArtifactStore
    from datafarm.kernel.artifacts import ArtifactRef
    run=Path(run);store=ArtifactStore(run/'scene/store');ref=read(run/'broker/native-parent/native/episode-ref.json')['episode_ref'];doc=store.load(ArtifactRef.from_dict(ref));p=doc['payload'];states=p['state_trace'];actions=p['actions'];report=[]
    def check(id,ok,actual):report.append({'check_id':id,'status':'PASS' if ok else 'FAIL','actual':actual})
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
    p=sub.add_parser('preflight');p.add_argument('--profile',choices=['core','native-mujoco','isaac-lab','isaac-rtx'],required=True);p.add_argument('--level',type=int,choices=range(5),default=0);p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--restored',type=Path);p.add_argument('--output-root',type=Path);p.add_argument('--run-proof',type=Path);p.add_argument('--output',type=Path,required=True)
    p=sub.add_parser('native');p.add_argument('--restored',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--resume',action='store_true')
    p=sub.add_parser('verify');p.add_argument('--run',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    args=parser.parse_args(argv)
    try:
        if args.command=='preflight': result=preflight(args.root,args.profile,args.level,restored=args.restored,output_root=args.output_root,run_proof=args.run_proof)
        elif args.command=='native': result=native(args.restored,args.output,resume=args.resume)
        else:result=verify_native(args.run)
        if args.command!='native':write_new(args.output,result)
        print(json.dumps(result,indent=2));return 0 if result['status']=='PASS' else 2
    except (ValueError,RuntimeError,OSError,KeyError,TypeError) as exc:
        failure={'status':'FAIL','operation':args.command,'reason':type(exc).__name__+': '+str(exc)}
        print(json.dumps(failure),file=sys.stderr);return 2

if __name__=='__main__':raise SystemExit(main())
