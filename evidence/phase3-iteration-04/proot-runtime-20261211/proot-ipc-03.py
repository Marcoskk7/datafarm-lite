import datetime,hashlib,json,os,pathlib,sys,sysconfig,time,traceback
R=pathlib.Path('/opt/data/private/datafarm-i04-resume-20261211');sys.path.insert(0,str(R/'checkout/src'))
from datafarm.adapters.agent_harness.scene_execution import run_expert
from datafarm.adapters.sandbox.scene_proot import runtime_record,expert_command
from datafarm.adapters.agent_harness import scene_worker
out=R/'evidence/proot-ipc-03';out.mkdir(exist_ok=False)
runtime={'mode':'proot','acknowledge_weak_isolation':True,'executable':str(R/'environment/proot-runtime-01/proot'),'python':'/usr/bin/python3.10','stdlib':'/usr/lib/python3.10','run_as':{'uid':65534,'gid':65534}}
(out/'expert-runtime.json').write_text(json.dumps(runtime,indent=2)+'\n')
class Actions:
 def __init__(self):self.calls=[]
 def observe(self):self.calls.append('observe');return {'robot':{'q':[0.25]},'canary':7}
 def move_tcp(self,x):self.calls.append(['move_tcp',x]);return {'status':'completed'}
 def move_gripper(self,x):self.calls.append(['move_gripper',x]);return {'status':'completed'}
result=[]
def case(name,source,expected=None,max_calls=3,timeout=10):
 p=out/(name+'.py');p.write_text(source);a=Actions();start=time.monotonic()
 try:
  run_expert(p,a,timeout_s=timeout,max_calls=max_calls,runtime=runtime,class_name='Expert' if name=='class-IPC' else None,expected_source=p.read_bytes());error=None
 except Exception as exc:error={'type':type(exc).__name__,'message':str(exc)}
 passed=(error is None and a.calls==['observe',['move_tcp',{'x':.25}],['move_gripper',{'width_m':.1}]]) if expected is None else error is not None and expected in (error['type']+':'+error['message'])
 row={'name':name,'status':'PASS' if passed else 'FAIL','elapsed_s':time.monotonic()-start,'calls':a.calls,'error':error,'source_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'expectation':expected or 'real observe/move_tcp/move_gripper IPC exact calls; no physics'};result.append(row);print(json.dumps(row),flush=True)
case('module-IPC','def run(actions):\n s=actions.observe()\n actions.move_tcp({"x":s["robot"]["q"][0]})\n actions.move_gripper({"width_m":.1})\n')
case('class-IPC','class Expert:\n def run(self,actions):\n  s=actions.observe()\n  actions.move_tcp({"x":s["robot"]["q"][0]})\n  actions.move_gripper({"width_m":.1})\n')
case('import-rejected','def run(actions):\n import os\n','ExpertAuditRejected')
case('call-budget','def run(actions):\n actions.observe()\n actions.observe()\n','REQUEST_REJECTED',max_calls=1)
case('timeout','def run(actions):\n while True:\n  pass\n','TIMEOUT',timeout=2)
case('worker-exception','def run(actions):\n raise ValueError("canary")\n','ExpertRaised')
summary={'schema':'datafarm.proot-ipc-evidence/1','created_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'source_head':os.popen('LD_LIBRARY_PATH='+str(R/'environment/sysroot/usr/lib/x86_64-linux-gnu')+' '+str(R/'environment/sysroot/usr/bin/git')+' -C '+str(R/'checkout')+' rev-parse HEAD').read().strip(),'trusted_parent_python':sys.executable,'trusted_parent_version':sys.version,'explicit_worker_python':'/usr/bin/python3.10','runtime':runtime,'runtime_record':runtime_record(runtime),'results':result,'status':'PASS' if all(x['status']=='PASS' for x in result) else 'FAIL','isolation':'weak','security_boundary':False,'physics':'NOT EXECUTED','isaac_rtx':'NOT EXECUTED','source_changed':False,'supersedes_diagnostic_expectation_only': 'probe01incorrectexceptionlabels; raw failures retained'}
(out/'result.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary,indent=2),flush=True)
sys.exit(0 if summary['status']=='PASS' else 1)
