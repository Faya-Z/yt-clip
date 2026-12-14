import json,os,tempfile,unittest,shutil
from pathlib import Path
from unittest.mock import patch
import discovery_v69 as d
import discovery_v68 as old
import job_runner as j
import pipeline as p


def answer(parts,missing=(),duplicate=None):
    packet=json.loads(parts[0]['text']);rows=[dict(block_id=b['id'],outcome='reject',reason='Synthetic test only; no editorial judgement.',events=[]) for b in packet['blocks'] if b['id'] not in missing]
    if duplicate:rows.append(next(x.copy() for x in rows if x['block_id']==duplicate))
    return json.dumps(dict(decisions=rows))

class RepairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        src=os.environ.get('STREAMCUT_TEST_JOB')
        if not src:raise unittest.SkipTest('Set STREAMCUT_TEST_JOB to saved discovery directory')
        cls.temp=tempfile.TemporaryDirectory();cls.job=Path(cls.temp.name)/'discovery';shutil.copytree(src,cls.job)
        cls.state,cls.m,cls.packets=p.job_scope(cls.job)
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def setUp(self):
        for path in (self.job/'responses',self.job/'partial_v69',self.job.parent/'requests'):shutil.rmtree(path,ignore_errors=True)
        for name in (d.MARKER,'active_discovery_v68.json'):(self.job/name).unlink(missing_ok=True)
    def budget(self,fn,limit=1,total=20):return j.RequestBudget(self.job.parent/'requests',limit,total,fn)
    def fake(self,s,m,parts,prompt,**kw):return answer(parts)
    def first(self):
        row,q=self.packets[0];p.accept(self.job,self.m,q,p.decode_discovery(answer([{'text':old.encoded(q)}]),self.m,q),'mock','ChatGPT plan')
    def test_legacy_missing_block_repair(self):
        self.first();group=next(old.groups(self.m,self.packets[1:]));self.assertEqual(len(group),3);q=group[1][1];missing=q['blocks'][2]['id']
        b=self.budget(lambda s,m,parts,prompt,**kw:answer(parts,[missing]));
        with self.assertRaises(j.EditorialRejected):old.review(self.job,None,'mock',1,request=b)
        self.assertEqual(p.progress(self.job)['reviewed_batches'],3)
        prior={f.name:f.read_bytes() for f in (self.job/'responses').glob('*.json')};seen=[]
        def repair(s,m,parts,prompt,**kw):
            seen.extend(json.loads(parts[0]['text'])['expected_block_ids']);return answer(parts)
        b=self.budget(repair);out=d.review(self.job,None,'mock',1,request=b)
        self.assertEqual(seen,[missing]);self.assertEqual(b.used,1);self.assertEqual(out['reviewed_batches'],4)
        for f,data in prior.items():self.assertEqual((self.job/'responses'/f).read_bytes(),data)
    def test_new_partial_duplicate_and_repair(self):
        self.first();q=self.packets[1][1];missing=q['blocks'][0]['id'];duplicate=q['blocks'][1]['id']
        b=self.budget(lambda s,m,parts,prompt,**kw:answer(parts,[missing],duplicate))
        with self.assertRaises(j.EditorialRejected):d.review(self.job,None,'mock',1,request=b)
        saved=d.saved(self.job,self.m,q,'mock');self.assertNotIn(missing,saved);self.assertNotIn(duplicate,saved);self.assertEqual(len(saved),len(q['blocks'])-2)
        seen=[]
        def repair(s,m,parts,prompt,**kw):seen.extend(json.loads(parts[0]['text'])['expected_block_ids']);return answer(parts)
        b=self.budget(repair);d.review(self.job,None,'mock',1,request=b)
        self.assertEqual(seen,[missing,duplicate]);self.assertTrue((self.job/'responses'/(q['batch_id']+'.json')).is_file())
    def test_interrupted_commit_recovery_at_cap(self):
        original=p.accept;calls=[]
        def fail(*a,**k):
            calls.append(1)
            if len(calls)==2:raise OSError('simulated failure')
            return original(*a,**k)
        b=self.budget(self.fake,total=1)
        with patch.object(p,'accept',side_effect=fail),self.assertRaises(OSError):d.review(self.job,None,'mock',1,request=b)
        self.assertTrue(b.recoverable);self.assertEqual(p.progress(self.job)['reviewed_batches'],1)
        b=self.budget(lambda *a,**k:self.fail('No new cloud request'),total=1);out=d.review(self.job,None,'mock',1,request=b)
        self.assertEqual(b.used,0);self.assertEqual(out['reviewed_batches'],2);self.assertFalse(b.recoverable)
    def test_default_group_and_explicit_ids(self):
        seen=[]
        def capture(s,m,parts,prompt,**kw):
            doc=json.loads(parts[0]['text']);self.assertEqual(doc['expected_block_ids'],[x['id'] for x in doc['blocks']]);seen.extend(doc['expected_block_ids']);return answer(parts)
        b=self.budget(capture);out=d.review(self.job,None,'mock',1,request=b)
        self.assertEqual(b.used,1);self.assertLessEqual(out['reviewed_batches'],2);self.assertEqual(len(seen),out['reviewed_blocks'])
    def test_legacy_pending(self):
        b=self.budget(self.fake,total=1)
        with patch.object(p,'accept',side_effect=OSError('simulated failure')),self.assertRaises(OSError):old.review(self.job,None,'mock',1,request=b)
        b=self.budget(lambda *a,**k:self.fail('No new cloud request'),total=1);out=d.review(self.job,None,'mock',1,request=b)
        self.assertEqual(b.used,0);self.assertEqual(out['reviewed_batches'],3);self.assertFalse(b.recoverable)
    def test_tampered_rejected_response_not_used(self):
        self.first();q=self.packets[2][1];missing=q['blocks'][2]['id'];b=self.budget(lambda s,m,parts,prompt,**kw:answer(parts,[missing]))
        with self.assertRaises(j.EditorialRejected):old.review(self.job,None,'mock',1,request=b)
        path=b.root/'rejected/000001.json';r=p.load(path);r['raw']+=' ';j.write(path,r)
        b=self.budget(lambda *a,**k:self.fail('No new cloud request'))
        with self.assertRaises(ValueError):d.review(self.job,None,'mock',1,request=b)
        self.assertEqual(b.used,0)

if __name__=='__main__':unittest.main()
