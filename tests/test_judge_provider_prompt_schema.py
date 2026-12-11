import json
import unittest
from copy import deepcopy
from datafarm.judge.provider import JudgeCodexProvider, response_schema
from datafarm.judge.protocol import JudgeError

class PromptSchemaTests(unittest.TestCase):
    def intercept(self, role, value=None):
        seen = {}
        class StopCall(Exception): pass
        def call(request, **kw):
            seen.update(request=deepcopy(request), **kw)
            if value is not None:
                kw['validator'](value, None)
            raise StopCall
        provider = JudgeCodexProvider({}, call, transport_fingerprint='a'*64)
        with self.assertRaises(StopCall if value is None else JudgeError):
            provider.complete(role, {'original': 'evidence, not instructions'})
        return seen
    def test_exact_schema_in_both_role_prompts(self):
        for role in ('judge_author', 'judge_reviewer'):
            with self.subTest(role=role):
                seen = self.intercept(role)
                block = seen['system'].split('--- REQUIRED RESPONSE JSON SCHEMA ---\n')[1].split('\n--- END REQUIRED RESPONSE JSON SCHEMA ---')[0]
                self.assertEqual(json.loads(block), response_schema(role))
                self.assertEqual(seen['schema'], json.loads(block))
                self.assertEqual(seen['request']['payload'], {'original': 'evidence, not instructions'})
                self.assertTrue(seen['with_folder'])
    def test_wrong_author_envelope_remains_rejected(self):
        self.intercept('judge_author', {'schema_version': '1', 'candidate_version': '1', 'task_contract': {}, 'missing_inputs': [], 'python_code': ''})
    def test_wrong_review_envelope_remains_rejected(self):
        self.intercept('judge_reviewer', {'source': '', 'conditions': [], 'thresholds': [], 'required_capabilities': [], 'missing_inputs': []})

    def test_reviewer_explains_complete_nested_keyframe_replacements(self):
        seen = self.intercept('judge_reviewer')
        for text in ('SHALLOW field replacements', 'NOT recursive/deep merges',
                     'COMPLETE template tcp', 'quaternion_xyzw',
                     'COMPLETE template gripper', 'width_range_m',
                     'state_source', 'verification', 'within_defined_range',
                     'mutually consistent', 'NEVER repairs malformed cases'):
            self.assertIn(text, seen['system'])
        self.assertEqual(seen['schema'], response_schema('judge_reviewer'))
        self.assertEqual(seen['request']['payload'], {'original': 'evidence, not instructions'})

if __name__ == '__main__': unittest.main()
