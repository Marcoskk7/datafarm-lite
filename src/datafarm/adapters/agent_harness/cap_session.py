"""Opt-in CaP AgentBackend: one sandbox guest, host Responses, original xh broker.

The original SessionRunner ticks rollouts; this bounded decision mailbox creates
no gateway or second rollout scheduler. Provider credentials never enter guest env.
"""
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict
import json
import os
from pathlib import Path
import sys
import threading
import time

from datafarm.adapters.agent_harness.codex.exec_backend import CodexJsonParser
from datafarm.adapters.agent_harness.session import AgentBackend
from datafarm.cap.codex_provider import public_request
from datafarm.cap.io import digest, write_json
from datafarm.cap.library import SkillLibrary
from datafarm.cap.search import SearchConfig, SearchRunner
from datafarm.cap.xh import XHEngine

MAX_MESSAGE_BYTES = 2 * 1024 * 1024


def read_message(path):
    import stat
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        st = os.fstat(stream.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_MESSAGE_BYTES:
            raise ValueError('CaP message must be a bounded regular file')
        raw = stream.read(MAX_MESSAGE_BYTES + 1)
    if len(raw) > MAX_MESSAGE_BYTES:
        raise ValueError('CaP message exceeds budget')
    return json.loads(raw)


class FileProvider:
    def __init__(self, root, timeout_s):
        self.root, self.timeout_s, self.calls = Path(root), timeout_s, 0

    def decide(self, request):
        self.calls += 1
        name = f'{self.calls:04d}.json'
        path = self.root/'requests'/name
        if path.exists():
            raise RuntimeError('Existing CaP decision; do not restart')
        write_json(path, {'request':request, 'sha256':digest(request)})
        response = self.root/'responses'/name
        deadline = time.monotonic() + self.timeout_s
        while time.monotonic() < deadline:
            if response.exists():
                value = read_message(response)
                if value.get('request_sha256') != digest(request):
                    raise ValueError('CaP decision binding differs')
                if value.get('status') != 'complete':
                    raise RuntimeError('Host CaP decision unresolved; inspect original receipt')
                return value['decision']
            time.sleep(.05)
        raise TimeoutError('Host CaP decision pending; do not resubmit')


class CapSessionBackend(AgentBackend):
    name = 'cap-responses'
    call_backend = 'openai_responses_api'
    uses_stdin_prompt = False

    def __init__(self, *, provider, task, search, engine, library, python=sys.executable,
                 self_check=None, decision_timeout_s=360, run_as=None):
        super().__init__({'model':provider.config['model']})
        self.provider, self.task = provider, deepcopy(task)
        self.search = SearchConfig(**search).validate()
        if self.search.observation_mode != 'privileged_state':
            raise ValueError('CaP session requires privileged_state')
        self.engine_config = deepcopy(engine)
        self.round_dir = Path(engine['round_dir']).resolve()
        self.library, self.python, self.self_check = library, str(python), self_check
        self.run_as = run_as
        if type(decision_timeout_s) not in (int,float) or not 0 < decision_timeout_s <= 3600:
            raise ValueError('Invalid decision timeout')
        self.decision_timeout_s = decision_timeout_s
        self.receipts, self.calls, self._used, self._failure = [], 0, False, None
        public_request({'role':'actor','task':self.task,'observation_mode':'privileged_state',
                        'self_check':{'status':'required'}})

    def command(self, spec):
        if not hasattr(self, 'config_path'):
            raise ValueError('Command requires active CaP session')
        return [self.python, '-m', 'datafarm.adapters.agent_harness.cap_session',
                '--worker', str(self.config_path)]

    def parser(self):
        return CodexJsonParser(model=self.model)

    @contextmanager
    def session(self, spec, directory):
        if self._used or spec.index != 1 or spec.resume_id:
            raise ValueError('CaP search is write-once; inspect prior decisions before restart')
        if spec.max_budget_usd is not None:
            raise ValueError('Unknown Responses USD cost cannot honor a hard USD cap')
        workspace = self.round_dir/'workspace'
        if Path(spec.cwd).resolve() != workspace.resolve():
            raise ValueError('CaP must use its prepared round workspace')
        self._used = True
        channel = workspace/'cap-session'
        channel.mkdir(exist_ok=False)
        for name in ('requests','responses','skills'):
            (channel/name).mkdir()
        self.channel = channel
        guidance = self.library.retrieve(self.task)
        for item in guidance:
            key = digest(item)
            write_json(channel/'skills'/(key+'.json'), {'schema':'datafarm.cap.skill/1','id':key,'payload':item})
        write_json(channel/'retrieval.json',self.library.retrieval_report)
        self.config_path = channel/'config.json'
        write_json(self.config_path, {'task':self.task,'search':asdict(self.search),
            'engine':self.engine_config,'library':str(channel/'skills'),'channel':str(channel),
            'self_check':self.self_check,'decision_timeout_s':self.decision_timeout_s})
        if self.run_as:
            for path in [channel,*channel.rglob('*')]:
                os.chown(path,self.run_as['uid'],self.run_as['gid'])
        self._guidance, self._seen = deepcopy(guidance), set()
        stop = threading.Event()
        def service():
            while not stop.is_set():
                for path in sorted((channel/'requests').glob('*.json')):
                    if path.name in self._seen:
                        continue
                    self._seen.add(path.name)
                    response, envelope = channel/'responses'/path.name, {}
                    try:
                        if path.name != f'{self.calls+1:04d}.json' or self.calls >= self.search.max_model_calls:
                            raise ValueError('CaP decision sequence/budget exceeded')
                        envelope = read_message(path)
                        request = public_request(envelope['request'])
                        if envelope.get('sha256') != digest(request) or request.get('task') != self.task:
                            raise ValueError('CaP public task/hash differs')
                        if request['role'] == 'actor' and request.get('skills') != self._guidance:
                            raise ValueError('CaP guidance differs from frozen retrieval')
                        if (type(request.get('probes_remaining',0)) is not int
                                or not 0 <= request.get('probes_remaining',0) <= self.search.max_probes):
                            raise ValueError('CaP probe budget differs')
                        self.calls += 1  # Reserve before any potentially paid decision.
                        write_json(Path(directory)/(path.stem+'.cap-intent.json'),request)
                        decision = self.provider.decide(request)
                        write_json(response,{'status':'complete','decision':decision,'request_sha256':digest(request)})
                    except Exception as exc:
                        self._failure = type(exc).__name__
                        write_json(response,{'status':'unresolved','error_type':self._failure,
                                             'request_sha256':envelope.get('sha256')})
                        stop.set()
                        break
                stop.wait(.02)
        thread = threading.Thread(target=service,name='cap-host-decisions',daemon=True)
        thread.start()
        try:
            yield
        finally:
            stop.set()
            thread.join(timeout=self.decision_timeout_s)
            if thread.is_alive():
                self._failure = 'UnresolvedProviderThread'

    def settle(self, parsed):
        # Author stdout is never a provider usage/cost receipt.
        records = [read_message(path) for path in self.receipts]
        parsed.model = (records[-1].get('actual_model') or self.model) if records else self.model
        parsed.cost_usd = parsed.cost_source = None
        parsed.input_tokens = parsed.output_tokens = parsed.cache_read_tokens = parsed.cache_write_tokens = None
        parsed.turns = self.calls
        if records and len(records) == self.calls:
            for name in ('input_tokens','output_tokens'):
                values = [(row.get('usage') or {}).get(name) for row in records]
                if all(type(value) is int and value >= 0 for value in values):
                    setattr(parsed,name,sum(values))
        if self._failure:
            parsed.is_error = True
            parsed.error_texts.append('CaP decision unresolved: '+self._failure)
        return parsed


def worker(config_path):
    config = read_message(config_path)
    root = Path(config['channel'])
    engine = XHEngine(**config['engine'])
    print(json.dumps({'type':'thread.started','thread_id':'cap-single-session'}),flush=True)
    try:
        report = SearchRunner(FileProvider(root,config['decision_timeout_s']),engine,
            SkillLibrary(config['library']),SearchConfig(**config['search'])).run(
                config['task'],root/'search',self_check=config.get('self_check'))
        if not report['ready_for_harness_submission']:
            raise RuntimeError('Development selection did not pass')
        write_json(root/'submission.json',engine.submit((root/'search/program.py').read_text()))
        print(json.dumps({'type':'item.completed','item':{'type':'agent_message',
            'text':'CaP submitted development-selected expert; formal Judge not evaluated'}}),flush=True)
        print(json.dumps({'type':'turn.completed','usage':{}}),flush=True)
        return 0
    except Exception as exc:
        print(json.dumps({'type':'turn.failed','error':{'message':'CaP stopped: '+type(exc).__name__}}),flush=True)
        return 2


def build_tool_session(*, provider, task, engine, library, config, ledger_dir,
                       public_files, policy, admit, submit_guard=None, dev_only=True,
                       native=True, max_tools=64, wall_s=600):
    """Explicit interactive attachment for I0's original round/host lifecycle.

    I0 holds round_lock and ticks its ONE Broker while a bounded worker runs this
    model-driven loop. No new backend/simulator/gateway or precompiled tool list.
    This trusted host still checks the selected author runtime.
    Whole-task admission and formal freeze remain injected original host checks.
    Never use this development factory in frozen collection.
    """
    from datafarm.cap.tool_session import ToolSession
    return ToolSession(provider=provider,task=task,engine=engine,library=library,
        config=config,ledger_dir=ledger_dir,public_files=public_files,policy=policy,
        admit=admit,submit_guard=submit_guard,dev_only=dev_only,native=native,
        max_tools=max_tools,wall_s=wall_s)


def build_tool_session_from_config(config, *, provider, task, engine, library,
                                   policy, admit, submit_guard=None):
    """JSON-config bridge for I0 entry; execution ports stay trusted Python objects.

    This function neither reads an adapter/Judge nor launches a model or broker.
    Search/round/whole-task limits are still the caller's pinned budgets; no
    transport selector, task proposal, gate override or production-stage routing.
    DEV_ONLY deliberately defaults true and never permits formal submit.
    """
    allowed = {'search', 'ledger_dir', 'public_files', 'dev_only', 'native', 'max_tools', 'wall_s'}
    if (not isinstance(config, dict) or set(config)-allowed
            or not {'search','ledger_dir','public_files'} <= set(config)):
        raise ValueError('Explicit tool search/ledger/public manifest config required')
    if not isinstance(config['search'], dict):
        raise ValueError('Tool search must use existing SearchConfig fields')
    if (not isinstance(config['ledger_dir'], str) or not Path(config['ledger_dir']).is_absolute()
            or not isinstance(config['public_files'], dict)):
        raise ValueError('Absolute private ledger and explicit public manifest required')
    if not callable(getattr(provider, 'call', None)) or not isinstance(getattr(provider, 'config', None), dict):
        raise ValueError('Existing explicit Responses provider config/call port required')
    return build_tool_session(provider=provider, task=task, engine=engine, library=library,
        config=config['search'], ledger_dir=config['ledger_dir'], public_files=config['public_files'],
        policy=policy, admit=admit, submit_guard=submit_guard,
        dev_only=config.get('dev_only', True), native=config.get('native', True),
        max_tools=config.get('max_tools', 64), wall_s=config.get('wall_s', 600))


# This guest is only a stdlib receipt waiter. It imports no datafarm/provider,
# touches no source/engine/ledger, and cannot authorize host completion.
TOOL_RECEIPT_WAITER = r"""
import hashlib,json,os,stat,sys,time
path,expected=sys.argv[1:3]
def read(path):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size>8192: raise ValueError('bounded receipt required')
        return f.read(8193)
config_raw=read(path)
if hashlib.sha256(config_raw).hexdigest()!=expected: raise ValueError('waiter config changed')
c=json.loads(config_raw)
print(json.dumps({'type':'thread.started','thread_id':c['session_id']}),flush=True)
deadline=time.monotonic()+c['wait_s']
while time.monotonic()<deadline:
    if os.path.lexists(c['receipt_path']):
        r=json.loads(read(c['receipt_path']))
        if r.get('binding_sha256')!=c['binding_sha256']: raise ValueError('receipt binding differs')
        status=r.get('status')
        if status in ('dev_completed','submitted'):
            text=json.dumps({'status':status,'candidate_sha256':r.get('candidate_sha256'),
                'formal_evaluation':'NOT_EVALUATED','formal_submission':status=='submitted',
                'isolation_mode':r['isolation_mode'],'security_boundary':False})
            print(json.dumps({'type':'item.completed','item':{'type':'agent_message','text':text}}),flush=True)
            print(json.dumps({'type':'turn.completed','usage':{}}),flush=True)
            raise SystemExit(0)
        print(json.dumps({'type':'turn.failed','error':{'message':'ToolSession '+str(status)}}),flush=True)
        raise SystemExit(2)
    time.sleep(.05)
print(json.dumps({'type':'turn.failed','error':{'message':'ToolSession receipt pending; do not repeat'}}),flush=True)
raise SystemExit(75)
"""


class ToolSessionBackend(AgentBackend):
    """Narrow existing SessionRunner bridge: ONE host loop, guest receipt waiter.

    I0 injects the existing ToolSession and original round isolation preflight
    callback. Explicit PRoot checks launch/masks/workspace only: weak path
    translation, NOT a security boundary. No readonly/PID/net/UID guarantee.
    This does NOT create/tick Broker or change adapter/gates/finalize.
    ``outcome`` is host-authenticated; entry must handle dev_completed without
    state.stop=done or RoundRunner._auto_final. Unresolved host threads are fenced
    persistently and never restarted, even if they eventually return.
    """
    name = 'cap-tools-responses'
    call_backend = 'openai_responses_api'
    uses_stdin_prompt = False

    def __init__(self, *, tool_session, isolation_check, python=sys.executable,
                 join_timeout_s=1, guest_wait_s=600, execution_mode="proot"):
        import math
        from datafarm.adapters.llm import responses
        from datafarm.cap.tool_session import ToolSession
        if not isinstance(tool_session, ToolSession) or not callable(isolation_check):
            raise ValueError('Existing ToolSession and original isolation preflight required')
        for value,maximum in ((join_timeout_s,30),(guest_wait_s,3600)):
            if type(value) not in (int,float) or not math.isfinite(value) or not 0<value<=maximum:
                raise ValueError('Bounded host join/guest wait required')
        if not Path(python).is_absolute():
            raise ValueError('Explicit absolute Python required')
        cfg=responses.validate_config(tool_session.provider.config)
        responses._tokens(cfg.get('output_tokens'))
        if cfg['call_log'] is not True or Path(cfg['work_root']).is_relative_to(tool_session.engine.round):
            raise ValueError('Responses evidence/key must remain on private host outside round')
        super().__init__({'model':cfg['model']})
        if execution_mode not in ("process", "proot"):
            raise ValueError("Explicit author execution mode required")
        self.execution_mode = execution_mode
        self.tool_session,self.isolation_check=tool_session,isolation_check
        self.python,self.join_timeout_s,self.guest_wait_s=str(python),join_timeout_s,guest_wait_s
        self.outcome=None
        self.thread=None
        self._active=False
        self._record=None
        self._mutex=threading.Lock()
        self._stop=threading.Event()
        self._private=tool_session.root/'agent-backend.json'
        self.binding_sha=digest({'tool_session':tool_session.binding_sha,'python':self.python,'mode':execution_mode,
                                'join_timeout_s':join_timeout_s,'guest_wait_s':guest_wait_s,
                                'backend_source_sha256':__import__('hashlib').sha256(Path(__file__).read_bytes()).hexdigest()})

    def _persist(self, record):
        self._record=deepcopy(record)
        write_json(self._private,{'binding_sha256':self.binding_sha,'record':record,'record_sha256':digest(record)})

    def _read_record(self):
        from datafarm.expert.util import read_regular_nofollow
        value=json.loads(read_regular_nofollow(self.tool_session.root,self._private.name,max_bytes=MAX_MESSAGE_BYTES))
        if value.get('binding_sha256')!=self.binding_sha or digest(value['record'])!=value.get('record_sha256'):
            raise ValueError('Host bridge source/config/record binding changed')
        return value['record']

    @property
    def dev_only(self):
        # Immutable mode from this session's source-bound host configuration.
        return self.tool_session.binding['dev_only']

    @property
    def security_boundary(self):
        return False

    def _execution_proof(self, spec):
        # I0's trusted callback must check current runner host/lifecycle/source,
        # then return its ORIGINAL actually executed launch/HIDDEN/workspace probe.
        # A saved JSON/config alone is not authorization. No second probe here.
        proof = self.isolation_check(spec)
        if self.execution_mode == "process":
            if (not isinstance(proof, dict) or proof.get("mode") != "process"
                    or proof.get("workspace_ready") is not True
                    or proof.get("acknowledge_weak_isolation") is not True
                    or any(proof.get(k) is not False for k in
                           ("security_boundary","readonly_enforced","network_isolated","pid_isolated","uid_isolated"))):
                raise ValueError("process workspace preflight required")
            return deepcopy(proof)
        counts = ('checked_masks', 'leaks', 'umounted', 'writable_readonly', 'unwritable_workspace')
        if (not isinstance(proof, dict) or proof.get('mode') != 'proot'
                or proof.get('ok') is not True or proof.get('degraded') is not False
                or proof.get('acknowledge_weak_isolation') is not True
                or proof.get('security_boundary') is not False
                or proof.get('functional_path_probe') is not True or proof.get('ro_soft') is not True
                or any(proof.get(k) is not False for k in
                       ('readonly_enforced', 'network_isolated', 'pid_isolated', 'uid_isolated'))
                or proof.get('error') is not None
                or any(type(proof.get(k)) is not int or proof[k] < 0 for k in counts)
                or proof['checked_masks'] < 1 or proof['leaks'] != 0
                or proof['umounted'] != 0 or proof['unwritable_workspace'] != 0):
            raise ValueError('Actual PRoot launch/mask/workspace isolation preflight required; no host loop launched')
        digest(proof)  # finite JSON evidence; never includes provider credentials.
        return deepcopy(proof)

    @property
    def result(self):
        """Trusted post-context ToolSession return for I0's narrow lifecycle hook.

        Never derive completion from guest stdout or mutable ``outcome``.
        Cross-check private bridge receipt with settled ToolSession state. An
        active/unresolved thread cannot signal completion, including late return.
        DEV completion is NOT formal round done/submission/qualification.
        """
        from datafarm.expert.util import read_regular_nofollow
        if self._active or self.thread is not None and self.thread.is_alive():
            return None
        if not self._private.exists(): return None
        record=self._read_record()
        if record['status'] not in ('dev_completed','submitted','budget_exhausted'): return None
        result=record.get('outcome')
        if not isinstance(result,dict) or result.get('status')!=record['status']:
            raise ValueError('Host result differs from ToolSession completion')
        saved=json.loads(read_regular_nofollow(self.tool_session.root,'state.json',max_bytes=MAX_MESSAGE_BYTES))
        state=saved['state']
        author_rows=self.tool_session._author_snapshots()
        consumed=state.get('author_snapshot_sha256s',[])
        if [digest(row) for row in author_rows[:len(consumed)]]!=consumed:
            raise ValueError('Previously consumed author instruction history missing/changed')
        if (saved.get('binding_sha256')!=self.tool_session.binding_sha
                or saved.get('state_sha256')!=digest(state) or state.get('pending_call') or state.get('pending_tool')):
            raise ValueError('ToolSession completion state is unbound or unsettled')
        if result.get('candidate_sha256')!=state['candidate'] or result.get('calls')!=state['calls']:
            raise ValueError('Host result source/call counters differ from ToolSession')
        if record['status']=='dev_completed':
            completed=state.get('dev_completion')
            if (self.dev_only is not True or not isinstance(completed,dict) or state.get('submission')
                    or any(result.get(k)!=v for k,v in completed.items())
                    or result.get('tools')!=state['tools']
                    or result.get('formal_submission') is not False or result.get('collection_eligible') is not False):
                raise ValueError('DEV completion differs from actual non-submitting ToolSession result')
        elif record['status']=='submitted':
            if self.dev_only is not False or not state.get('submission') or result.get('submission')!=state['submission']:
                raise ValueError('Formal result differs from original guarded submission')
        elif state.get('submission') or state.get('dev_completion'):
            raise ValueError('Budget result conflicts with settled completion')
        return {**deepcopy(result), 'isolation_mode': self.execution_mode, 'security_boundary': False}

    def _public(self,record):
        result=record.get('outcome') or {}
        value={k:result[k] for k in ('candidate_sha256','calls','tools','formal_evaluation') if k in result}
        value.update(binding_sha256=self.binding_sha,status=record['status'],
                     isolation_mode=self.execution_mode,security_boundary=False)
        # No private paths, provider config, errors, raw evidence or source.
        write_json(self.receipt_path,value)

    def command(self,spec):
        if not self._active: raise ValueError('Command requires active ToolSession backend context')
        return [self.python,'-I','-S','-c',TOOL_RECEIPT_WAITER,str(self.config_path),self.config_sha]

    def parser(self):
        return CodexJsonParser(model=self.model)

    def _bind_author_prompt(self, spec):
        from datafarm.cap.tool_session import validate_author_instructions
        from datafarm.expert.util import read_regular_nofollow
        key = self.tool_session.provider.config.get('api_key_env')
        validate_author_instructions(spec.prompt, credential_values=(os.environ.get(key, '') if key else '',))
        # Original RoundRunner records this before backend.session(). When present,
        # verify actual prompt and repository-selected source bundle, host-only.
        receipt = self.tool_session.engine.round/f'agent-instructions-{spec.index:03d}.json'
        if not os.path.lexists(receipt) and '--- PROJECT INSTRUCTION:' in spec.prompt:
            raise ValueError('Original RoundRunner author instruction receipt missing')
        if os.path.lexists(receipt):
            from datafarm.instructions import build_context
            saved = json.loads(read_regular_nofollow(receipt.parent,receipt.name,max_bytes=200000))
            original = build_context('task-expert-author')
            if (saved.get('expanded_prompt_sha256') != __import__('hashlib').sha256(spec.prompt.encode('utf-8')).hexdigest()
                    or saved.get('role') != 'task-expert-author'
                    or saved.get('files') != original['receipt']['files']
                    or not spec.prompt.startswith(original['messages'][0]['content']+'\n\n')):
                raise ValueError('Original RoundRunner author prompt/source receipt differs')
        return self.tool_session.bind_author_instructions(spec.prompt,session_index=spec.index,
            backend_source_sha256=__import__('hashlib').sha256(Path(__file__).read_bytes()).hexdigest())

    @contextmanager
    def session(self,spec,directory):
        import fcntl
        import hashlib
        import uuid
        if self._active or self.thread is not None and self.thread.is_alive():
            raise RuntimeError('Host tool thread active/unresolved; never start another Actor')
        if type(spec.index) is not int or spec.index<1:
            raise ValueError('Original positive session index required')
        if spec.max_budget_usd is not None:
            raise ValueError('Unknown Responses USD cannot satisfy original hard budget')
        workspace=self.tool_session.engine.round/'workspace'
        if Path(spec.cwd)!=workspace or workspace.resolve()!=workspace:
            raise ValueError('Original canonical round workspace required')
        if spec.resume_id and spec.resume_id!='cap-tools-'+self.binding_sha[:24]:
            raise ValueError('Resume ID differs from this original tool session')
        # Explicit execution mode; actual checks before any model/thread.
        # Never fall back to none/bwrap or claim strong isolation.
        proof=self._execution_proof(spec)
        self.tool_session.root.mkdir(parents=True,exist_ok=True)
        fd=os.open(self.tool_session.root/'agent-backend.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        original_admit=self.tool_session.admit
        original_provider=self.tool_session.provider
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            existing=self._read_record() if self._private.exists() else None
            if existing and existing['status'] not in ('dev_completed','submitted','budget_exhausted'):
                raise RuntimeError('Persisted unresolved host execution; inspect IDs, never restart')
            if existing and existing['status']=='budget_exhausted':
                raise RuntimeError('Existing tool budget exhausted; cannot reset on resume')
            author_snapshot=self._bind_author_prompt(spec)
            # PRoot has no enforced readonly. Guest receipt/config is NOT authority;
            # completion is cross-checked against host-private ToolSession state.
            nonce=uuid.uuid4().hex
            self.receipt_path=self.tool_session.engine.round/'broker/responses'/('cap-tools-'+nonce+'.json')
            self.config_path=workspace/('cap-tools-wait-'+nonce+'.json')
            config={'receipt_path':str(self.receipt_path),'binding_sha256':self.binding_sha,
                    'session_id':'cap-tools-'+self.binding_sha[:24],'wait_s':self.guest_wait_s}
            with self.config_path.open('x',encoding='utf-8') as f:
                json.dump(config,f);f.flush();os.fsync(f.fileno())
            self.config_sha=hashlib.sha256(self.config_path.read_bytes()).hexdigest()
            self._stop=threading.Event();self._active=True
            if existing:
                self.outcome=deepcopy(existing['outcome'])
                self._persist({**existing,'session_calls':0,'session_tools':0,'receipts':[],
                               'isolation_proof':proof,'security_boundary':False,
                               'author_snapshot_sha256':digest(author_snapshot)})
                self._public(self._record)
            else:
                record={'status':'running','outcome':None,'session_index':spec.index,
                        'session_calls':0,'session_tools':0,'receipts':[],
                        'isolation_proof':proof,'security_boundary':False,
                        'author_snapshot_sha256':digest(author_snapshot)}
                self._persist(record)
                # Stop is checked at every original admission and before/after
                # a paid response. It cannot interrupt in-flight network/physics.
                def admit(kind):
                    if self._stop.is_set(): raise RuntimeError('ToolSession backend stopped; pending IDs retained')
                    return original_admit(kind)
                backend=self
                class HostProvider:
                    config=original_provider.config
                    def call(self,request,**kwargs):
                        if backend._stop.is_set(): raise RuntimeError('Stopped before model call')
                        value,folder=original_provider.call(request,with_folder=True,**kwargs)
                        receipt=Path(folder)/'receipt.json'
                        root=Path(self.config['work_root']).resolve()
                        if not receipt.resolve().is_relative_to(root):
                            raise ValueError('Provider receipt must be original private work_root')
                        with backend._mutex:
                            if backend._record['status']=='running':
                                backend._record['receipts'].append(str(receipt));backend._persist(backend._record)
                        if backend._stop.is_set(): raise RuntimeError('Stopped after model call; do not repeat paid response')
                        return value
                self.tool_session.admit=admit;self.tool_session.provider=HostProvider()
                def host_loop():
                    before_calls=before_tools=0
                    state=self.tool_session.root/'state.json'
                    if state.exists():
                        prior=read_message(state)['state'];before_calls=prior['calls'];before_tools=prior['tools']
                    try:
                        result=self.tool_session.run()
                        status=result.get('status')
                        if status not in ('dev_completed','submitted','budget_exhausted'):
                            raise ValueError('Unknown ToolSession completion')
                    except BaseException as exc:
                        result=None;status='unresolved';error=type(exc).__name__
                    with self._mutex:
                        if self._stop.is_set() or self._record['status']!='running': return
                        row={**self._record,'status':status,'outcome':result}
                        if state.exists():
                            current=read_message(state)['state']
                            row.update(session_calls=current['calls']-before_calls,session_tools=current['tools']-before_tools,
                                       pending_call=current.get('pending_call'),pending_tool=current.get('pending_tool'))
                        if result is None: row['error_type']=error
                        self.outcome=deepcopy(result);self._persist(row);self._public(row)
                state_path=self.tool_session.root/'state.json'
                prior=read_message(state_path)['state'] if state_path.exists() else {}
                self._persist({**self._record,'start_calls':prior.get('calls',0),'start_tools':prior.get('tools',0)})
                self.thread=threading.Thread(target=host_loop,name='cap-tools-host',daemon=True)
                self.thread.start()
            try:
                yield
            finally:
                self._stop.set()
                if self.thread is not None: self.thread.join(timeout=self.join_timeout_s)
                with self._mutex:
                    if (self.thread is not None and self.thread.is_alive()) or self._record['status']=='running':
                        state_path=self.tool_session.root/'state.json'
                        unresolved={**self._record,'status':'unresolved',
                            'host_thread_alive':bool(self.thread and self.thread.is_alive()),
                            'error_type':'UnresolvedHostThread','outcome':None}
                        if state_path.exists():
                            prior=read_message(state_path)['state']
                            unresolved.update(session_calls=prior['calls']-self._record.get('start_calls',0),
                                session_tools=prior['tools']-self._record.get('start_tools',0),
                                pending_call=prior.get('pending_call'),pending_tool=prior.get('pending_tool'))
                        self._persist(unresolved)
                        self.outcome=None;self._public(self._record)
                self._active=False
        finally:
            if self.thread is None or not self.thread.is_alive():
                self.tool_session.admit=original_admit;self.tool_session.provider=original_provider
            self._active=False
            os.close(fd)

    def settle(self,parsed):
        # Guest success/usage/text is not host evidence. Read private digest-bound
        # result only. Unknown/missing provider usage stays None, never zero.
        record=self._read_record()
        parsed.cost_usd=parsed.cost_source=None
        parsed.input_tokens=parsed.output_tokens=parsed.cache_read_tokens=parsed.cache_write_tokens=None
        parsed.turns=record.get('session_calls',0);parsed.tool_uses=record.get('session_tools',0)
        self.outcome=deepcopy(record.get('outcome'))
        parsed.result_text=json.dumps(self.outcome) if self.outcome else None
        parsed.subtype=record['status']
        if record['status'] not in ('dev_completed','submitted'):
            parsed.is_error=True;parsed.error_texts.append('Host ToolSession '+record['status'])
        receipts=[read_message(path) for path in record.get('receipts',[])]
        if receipts and len(receipts)==parsed.turns and all(r.get('status')=='complete' for r in receipts):
            parsed.model=receipts[-1].get('actual_model') or self.model
            for key in ('input_tokens','output_tokens'):
                values=[(r.get('usage') or {}).get(key) for r in receipts]
                if all(type(v) is int and v>=0 for v in values): setattr(parsed,key,sum(values))
        return parsed


if __name__ == '__main__':
    if len(sys.argv)!=3 or sys.argv[1]!='--worker':
        raise SystemExit('Use opt-in host factory, not a second standalone Actor')
    raise SystemExit(worker(sys.argv[2]))
