import unittest,tempfile,shutil,json
from pathlib import Path
import quality_check as q
import edit_job as e
import job_runner as j
@unittest.skipUnless(q.FIXTURE.is_dir(), "Optional Shanghai fixture not bundled with source-only kit")
class BenchmarkTests(unittest.TestCase):
    def test_fixture(self):
        _,rows=q.verify_fixture(q.FIXTURE);self.assertEqual(len(rows),2);self.assertEqual(q.report(q.FIXTURE)['reviewed'],0)
    def test_compare_only_after_response(self):
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/'evidence';shutil.copytree(q.FIXTURE,target)
            def mock(s,model,parts,prompt,**kw):
                # This mock does not predict real model quality.
                identity=json.loads(parts[0]['text']);ev=json.loads(parts[1]['text']);return json.dumps(dict(schema=1,**identity,section=ev['name'],decisions=[dict(clip_id=i['clip_id'],outcome='reject',reason='Synthetic test only, not editorial judgement') for i in ev['items']]))
            budget=j.RequestBudget(Path(d)/'journal',2,2,mock);e.review(target,None,'mock',2,request=budget);r=q.report(target);self.assertEqual(r['reviewed'],2);self.assertEqual(r['matches'],1);self.assertFalse(r['quality_proven'])
    def test_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/'evidence';shutil.copytree(q.FIXTURE,target);p=next(target.glob('section_*/*.jpg'));p.write_bytes(p.read_bytes()+b'changed')
            with self.assertRaises(ValueError):q.verify_fixture(target)
if __name__=='__main__':unittest.main()
