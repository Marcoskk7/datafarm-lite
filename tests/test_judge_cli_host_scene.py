"""Actual installed CLI source; provider/evaluation mocked only for argument/JSON tests."""
import difflib,types,unittest,tempfile,json
from pathlib import Path
from unittest.mock import patch
class Pending(unittest.TestCase):
 def source(self):
  return (Path(__file__).resolve().parents[1]/'src/datafarm/entry/judge_cli.py').read_text(encoding='utf-8')
 def run_cli(self,host=None,raw='{}'):
  m=types.ModuleType('pending_cli');exec(compile(self.source(),'pending_cli','exec'),m.__dict__)
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'e').write_text(raw);(p/'s').write_text(host or '{}')
   args=['evaluate','--bundle',str(p/'bundle'),'--freeze-sha256','a'*64,'--episode',str(p/'e'),'--output',str(p/'out')]
   if host is not None:args+=['--host-scene',str(p/'s')]
   with patch.object(m,'evaluate_bundle',return_value={'result':'fixture'}) as evaluate,patch.object(m,'build_provider',side_effect=AssertionError('model')):
    if '"x":1,"x":2' in (host or raw):
     with self.assertRaises(SystemExit):m.main(args)
     self.assertFalse(evaluate.called)
    else:
     self.assertEqual(m.main(args),0);self.assertEqual(evaluate.call_args.kwargs['host_scene'],json.loads(host) if host else None)
 def test_legacy(self):self.run_cli()
 def test_host(self):self.run_cli('{"measurement":1}')
 def test_duplicate_host(self):self.run_cli('{"x":1,"x":2}')
 def test_duplicate_episode(self):self.run_cli(raw='{"x":1,"x":2}')
if __name__=='__main__':unittest.main()
