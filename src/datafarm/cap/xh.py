"""CaP execution over the existing author-visible xh file protocol.

The broker still owns source audit, seed authorization, isolation and jobs. Development
rollouts return execution facts only; task success is decided by CaP's own self-check
(``SearchRunner``), and the frozen Judge scores only the final submission on hidden
holdout seeds. This client never launches a simulator or opens the harness-private
directory, and never forwards a Judge verdict to the author.
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time

from .io import digest, read_json, source_digest, write_json, write_source


class XHEngine:
    def __init__(self, round_dir, expert_class, trace_relative, *, timeout_s=600, poll_s=.25,
                 observation_mode='primitive_trace'):
        self.round = Path(round_dir).resolve()
        if any(not (self.round/'broker'/name).is_dir() for name in ('requests','responses','results')):
            raise ValueError('Use a prepared expert-harness round with public broker directories')
        self.workspace = self.round/'workspace'
        self.cache = self.workspace/'cap-state'
        self.cache.mkdir(parents=True,exist_ok=True)
        if not isinstance(expert_class,str) or not expert_class.isidentifier():
            raise ValueError('expert_class must be a Python identifier')
        trace = Path(trace_relative)
        if trace.is_absolute() or '..' in trace.parts or not trace.parts:
            raise ValueError('trace_relative must stay within each public rollout directory')
        if not 0 < timeout_s <= 86400 or not 0 < poll_s <= 5:
            raise ValueError('Invalid broker wait budget')
        self.expert_class,self.trace_relative = expert_class,trace
        self.timeout_s,self.poll_s = timeout_s,poll_s
        if observation_mode not in ('primitive_trace','privileged_state'):
            raise ValueError('Unsupported observation mode')
        self.observation_mode = observation_mode

    def _request(self, kind, args):
        identity = digest({'kind':kind,'args':args})
        rid = 'cap-'+identity[:32]
        intent = self.cache/(rid+'.json')
        if not intent.exists():
            write_json(intent,{'schema':'datafarm.expert-harness.request/1','request_id':rid,
                               'kind':kind,'args':args,
                               'created_at':datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')})
        body=read_json(intent)
        if body.get('request_id')!=rid or body.get('kind')!=kind or body.get('args')!=args:
            raise ValueError('Persisted broker intent was modified')
        request = self.round/'broker/requests'/(rid+'.json')
        response = self.round/'broker/responses'/(rid+'.json')
        if not request.exists() and not response.exists():
            write_json(request,body)
        deadline = time.monotonic()+self.timeout_s
        while time.monotonic() < deadline:
            if response.exists():
                answer = read_json(response)
                if answer.get('request_id') != rid or answer.get('status') != 'accepted':
                    raise ValueError('Expert broker refused the request: '+str(answer.get('reason','invalid response')))
                return answer
            time.sleep(self.poll_s)
        raise TimeoutError('Broker request remains queued under stable ID '+rid+'; query/resume it rather than resubmit')

    def _source(self, code):
        name = 'cap-'+source_digest(code)+'.py'
        target = self.workspace/name
        if target.exists() and source_digest(target.read_text(encoding='utf-8')) != source_digest(code):
            raise ValueError('Content-addressed expert source was modified')
        if not target.exists():write_source(target,code)
        return name

    def _result(self, attempt_id):
        if not isinstance(attempt_id,str) or not re.fullmatch(r'[Aa]-[0-9]+',attempt_id):
            raise ValueError('Invalid broker attempt ID')
        target=self.round/'broker/results'/(attempt_id+'.json')
        deadline=time.monotonic()+self.timeout_s
        while time.monotonic()<deadline:
            if target.exists():return read_json(target)
            time.sleep(self.poll_s)
        raise TimeoutError('Rollout '+attempt_id+' remains pending; its broker identity is preserved')

    def _trace(self, raw):
        directory=Path(raw['run_dir']).resolve()
        public_rollouts=(self.round/'rollouts').resolve()
        if not directory.is_relative_to(public_rollouts):
            raise ValueError('Broker result did not identify a public rollout directory')
        trace=(directory/self.trace_relative).resolve()
        if not trace.is_relative_to(directory):
            raise ValueError('Public trace is outside the rollout')
        if not trace.exists() and self.trace_relative == Path('primitive.jsonl'):
            # Preserve existing configs when the standard scene entry owns the file.
            trace = (directory/'native-parent/native/primitive.jsonl').resolve()
        if not trace.is_relative_to(directory):
            raise ValueError('Public trace is outside the rollout')
        if not trace.exists() and raw.get('outcome_class')=='expert_error':
            return []  # A counted import/runtime failure can precede the first primitive.
        if trace.stat().st_size>8*1024*1024:
            raise ValueError('Public trace exceeds the evidence budget')
        records=[json.loads(s) for s in trace.read_text(encoding='utf-8').splitlines() if s.strip()]
        primitives = [row for row in records if row.get('event') == 'primitive']
        boundaries = [row for row in records if row.get('event') == 'episode_boundary']
        if boundaries and (len(boundaries) != 1 or primitives):
            raise ValueError('Invalid episode boundary record')
        ids=[r.get('event_id') for r in primitives]
        if (any(type(i) is not int or i<0 for i in ids) or len(set(ids)) != len(ids)
                or any(not isinstance(r.get('api'),str) for r in primitives)):
            raise ValueError('Primitive trace has invalid or duplicate event IDs')
        return primitives or boundaries

    @staticmethod
    def _evidence(trace):
        # Digest and return the exact same complete author-visible projection.
        return [{key: row[key] for key in (
            'event_id', 'api', 'error', 'result', 'call_id', 'start_step', 'end_step', 'before', 'after',
        ) if key in row} for row in trace if row['event'] == 'primitive']

    @staticmethod
    def _require_evidence_hashes(saved):
        if not isinstance(saved, dict) or not {'evidence_sha256','broker_result_sha256'} <= set(saved):
            raise ValueError('Legacy debug cache lacks evidence hashes; refused without backfill or rerun')
        if any(not isinstance(saved[key], str) or not re.fullmatch(r'[0-9a-f]{64}', saved[key])
               for key in ('evidence_sha256','broker_result_sha256')):
            raise ValueError('Persisted debug evidence hashes are invalid')

    def probe(self, code, seed):
        # Separate broker identity: a diagnostic can never be reused as a candidate.
        return self._evaluate(code, [seed], 'debug', diagnostic=True)

    def evaluate(self, code, seeds, phase):
        return self._evaluate(code, seeds, phase)

    def _evaluate(self, code, seeds, phase, *, diagnostic=False):
        if (phase not in ('debug','validation','verification') or not isinstance(seeds, (list, tuple))
                or not seeds or any(type(seed) is not int or seed < 0 for seed in seeds)
                or len(set(seeds)) != len(seeds)):
            raise ValueError('Invalid development phase or seed schedule')
        name=self._source(code);episodes=[]
        note = 'CaP probe' if diagnostic else 'CaP '+phase
        for seed in seeds:
            reply=self._request('rollout',{'seed':seed,'file':name,'class':self.expert_class,
                                          'note':note,'hypothesis':'candidate '+source_digest(code)})
            raw=self._result(reply['attempt_id'])
            if (raw.get('attempt_id') != reply['attempt_id'] or raw.get('seed') != seed
                    or raw.get('expert_sha256') != source_digest(code)):
                raise ValueError('Broker outcome is not bound to the requested expert and seed')
            cls=raw.get('outcome_class')
            if raw.get('counted') is not True or cls not in ('executed','expert_error','judged'):
                raise RuntimeError('Infrastructure outcome cannot be treated as a program failure: '+str(cls))
            trace=self._trace(raw)
            fields=raw.get('fields') if cls=='executed' and isinstance(raw.get('fields'),dict) else {}
            # Only execution facts reach the author. A legacy adapter that still judges
            # development rollouts ('judged') is reduced to "executed": its verdict, reason
            # and predicate results are withheld so the Judge cannot steer the search.
            execution={'expert_error':cls=='expert_error',
                       'execution_status':fields.get('execution_status'),
                       'reason_code':(fields.get('reason_code') if cls=='executed'
                                      else str(raw.get('detail',''))[:300] if cls=='expert_error' else None)}
            episode={'episode_id':raw['attempt_id'],'phase':phase,'seed':seed,'execution':execution,
                     'trace':self._evidence(trace)}
            if self.observation_mode == 'privileged_state':
                from .state_feedback import feedback
                episode['privileged_state'] = feedback(trace, cls=='expert_error')
            if phase == 'debug':
                # Persist only an authorized reference, not copied evaluation evidence.
                reference = self.cache/'episodes'/(raw['attempt_id']+'.json')
                saved = {
                    'episode_id':raw['attempt_id'], 'source':name, 'sha256':source_digest(code),
                    'seed':seed, 'request_id':reply['request_id'], 'note':note,
                    'evidence_sha256':digest(episode['trace']), 'broker_result_sha256':digest(raw)}
                if reference.exists():
                    previous = read_json(reference)
                    self._require_evidence_hashes(previous)
                    if previous != saved:
                        raise ValueError('Persisted debug evidence changed; refused without backfill or rerun')
                else:
                    write_json(reference, saved)
            episodes.append(episode)
        return {'episodes':episodes}

    def inspect(self, episode_id, event_ids):
        if (not isinstance(episode_id, str) or not re.fullmatch(r'[Aa]-[0-9]+', episode_id)
                or not isinstance(event_ids, list) or not 1 <= len(event_ids) <= 6
                or any(type(i) is not int or i < 0 for i in event_ids)
                or len(set(event_ids)) != len(event_ids)):
            raise ValueError('Invalid debug episode or inspect event budget')
        reference = self.cache/'episodes'/(episode_id+'.json')
        if not reference.is_file():
            raise ValueError('Only an evaluated debug episode can be inspected')
        saved = read_json(reference)
        self._require_evidence_hashes(saved)
        if (not isinstance(saved, dict) or set(saved) != {'episode_id','source','sha256','seed','request_id','note','evidence_sha256','broker_result_sha256'}
                or saved['note'] not in ('CaP debug','CaP probe')
                or saved['episode_id'] != episode_id or type(saved['seed']) is not int or saved['seed'] < 0
                or not isinstance(saved['sha256'], str) or not re.fullmatch(r'[0-9a-f]{64}', saved['sha256'])
                or saved['source'] != 'cap-'+saved['sha256']+'.py'):
            raise ValueError('Persisted debug reference was modified')
        source = self.workspace/saved['source']
        if source_digest(source.read_text(encoding='utf-8')) != saved['sha256']:
            raise ValueError('Content-addressed expert source was modified')
        args = {'seed':saved['seed'], 'file':saved['source'], 'class':self.expert_class,
                'note':saved['note'], 'hypothesis':'candidate '+saved['sha256']}
        rid = 'cap-'+digest({'kind':'rollout','args':args})[:32]
        if saved['request_id'] != rid:
            raise ValueError('Persisted debug reference is not bound to its request')
        # Read an existing response only: inspect must never enqueue another rollout.
        reply = read_json(self.round/'broker/responses'/(rid+'.json'))
        if reply.get('request_id') != rid or reply.get('status') != 'accepted' or reply.get('attempt_id') != episode_id:
            raise ValueError('Debug episode is not bound to an accepted broker request')
        raw = self._result(episode_id)
        if (raw.get('attempt_id') != episode_id or raw.get('seed') != saved['seed']
                or raw.get('expert_sha256') != saved['sha256'] or raw.get('counted') is not True
                or raw.get('outcome_class') not in ('executed','expert_error','judged')):
            raise ValueError('Broker outcome is not bound to the debug reference')
        if digest(raw) != saved['broker_result_sha256']:
            raise ValueError('Broker result digest changed since debug evaluation')
        records = self._evidence(self._trace(raw))
        selected=[r for r in records if r['event_id'] in event_ids]
        if {r['event_id'] for r in selected} != set(event_ids):
            raise ValueError('Unknown primitive event ID')
        if len(str(selected))>24000:
            raise ValueError('Selected evidence exceeds the context budget; inspect fewer events')
        if digest(records) != saved['evidence_sha256']:
            raise ValueError('Debug evidence digest changed since evaluation')
        return selected

    def submit(self, code):
        return self._request('submit',{'file':self._source(code),'class':self.expert_class,
                                        'note':'CaP self-check-selected final draft; the frozen Judge scores it once on hidden holdout',
                                        'final':True})


def build_engine(config):
    return XHEngine(**config)
