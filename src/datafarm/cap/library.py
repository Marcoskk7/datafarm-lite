"""Content-addressed reusable repair guidance, separate from whole-expert admission."""
from copy import deepcopy
from pathlib import Path

from .io import digest, read_json, write_json

FIELDS = {'name', 'failure_signature', 'when_to_apply', 'repair', 'limitations', 'requires'}


class SkillLibrary:
    def __init__(self, root):
        self.root = Path(root)
        self.retrieval_report = {}

    def entries(self):
        result = []
        for filename in sorted(self.root.glob('*.json')):
            entry = read_json(filename)
            if (set(entry) != {'schema','id','payload'} or entry['schema'] not in ('datafarm.cap.skill/1', 'datafarm.cap.skill/2')
                    or digest(entry['payload']) != entry['id'] or filename.stem != entry['id']):
                raise ValueError('Skill integrity check failed: '+filename.name)
            if entry['schema'] == 'datafarm.cap.skill/2':
                from datafarm.kernel.identifiers import logical_id
                from datafarm.kernel.io import is_sha256
                payload = entry['payload']
                for key in ('source_task_id', 'source_task_revision', 'request_id'):
                    logical_id(payload.get(key), label=key)
                if not is_sha256(payload.get('request_sha256')):
                    raise ValueError('Skill request binding is missing')
            result.append(entry['payload'])
        return result

    @staticmethod
    def lint(proposal, api):
        if not isinstance(proposal, dict) or set(proposal) != FIELDS:
            raise ValueError('Skill proposal must contain exactly the six guidance fields')
        for key in FIELDS-{'requires'}:
            if not isinstance(proposal[key],str) or not proposal[key].strip() or not 1 <= len(proposal[key]) <= 1800:
                raise ValueError('Skill guidance must be bounded, nonempty text')
        requires = proposal['requires']
        if (not isinstance(requires,list) or not requires or any(not isinstance(k,str) for k in requires)
                or not set(requires) <= set(api)):
            raise ValueError('Skill requires an unavailable API')

    def retrieve(self, task, limit=6):
        if type(limit) is not int or not 0 <= limit <= 6:
            raise ValueError('Skill retrieval limit must be an integer in [0,6]')
        words = set((task['name']+' '+task['instruction']).lower().split())
        eligible, excluded = [], []
        for entry in self.entries():
            guidance = entry.get('guidance')
            if not isinstance(guidance, dict) or not isinstance(guidance.get('requires'), list):
                raise ValueError('Stored skill has invalid guidance')
            self.lint(guidance, guidance['requires'])
            identity = digest(entry)
            missing = sorted(set(guidance['requires']) - set(task['api']))
            if missing:
                excluded.append({'payload_sha256':identity, 'missing_apis':missing})
                continue
            matches = sorted(words & set(' '.join(guidance[k] for k in
                ('name', 'failure_signature', 'when_to_apply', 'repair', 'limitations')).lower().split()))
            eligible.append((entry, identity, matches))
        eligible.sort(key=lambda row: (-len(row[2]), row[1]))
        selected = eligible[:limit]
        self.retrieval_report = {
            'status':'retrieved' if selected else 'cold_start',
            'compatibility_basis':'required API keys only; semantics must be checked by Actor',
            'selected':[{'payload_sha256':identity, 'matched_terms':matches,
                         'reason':'required APIs available; lexical overlap ranking'}
                        for _, identity, matches in selected],
            'excluded':excluded,
        }
        # Provenance and verification episodes stay in the library, not model context.
        return [{'guidance':deepcopy(entry['guidance'])} for entry, _, _ in selected]

    def admit(self, proposal, task, source, verification):
        self.lint(proposal, task['api'])
        episodes = verification['episodes']
        if (source['repaired_failure'] is not True or source['debug_success_rate'] != 1
                or source['validation_success_rate'] != 1 or not episodes
                or verification['success_rate'] != 1
                or any(e['success'] is not True or e['phase'] != 'verification' for e in episodes)):
            raise ValueError('Skill admission requires measured repair and fresh successful verification')
        payload = {'guidance':proposal,'source_task':task['name'], 'source':source,
                   'verification':verification}
        schema = 'datafarm.cap.skill/1'
        if 'profile' in task:
            from .public_task import validate_public_task
            task = validate_public_task(task)
            schema = 'datafarm.cap.skill/2'
            payload.update(source_task_id=task['task_id'], source_task_revision=task['task_revision'],
                           request_id=task['request_id'], request_sha256=task['request_sha256'])
        identity = digest(payload)
        write_json(self.root/(identity+'.json'), {'schema':schema,'id':identity,'payload':payload})
        return identity
