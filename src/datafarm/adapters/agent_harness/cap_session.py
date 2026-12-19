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


if __name__ == '__main__':
    if len(sys.argv) != 3 or sys.argv[1] != '--worker':
        raise SystemExit('Use opt-in host factory, not a second standalone Actor')
    raise SystemExit(worker(sys.argv[2]))


def build_tool_session(*, provider, task, engine, library, config, ledger_dir,
                       public_files, policy, admit, submit_guard=None, dev_only=True,
                       native=True, max_tools=64, wall_s=600):
    """Explicit interactive attachment for I0's original round/host lifecycle.

    I0 holds round_lock and ticks its ONE Broker while a bounded worker runs this
    model-driven loop. No new backend/simulator/gateway or precompiled tool list.
    This trusted outer host does not waive RoundRunner's author PRoot gate.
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
