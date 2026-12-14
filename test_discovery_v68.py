import json,os,tempfile,unittest,shutil
from pathlib import Path
from unittest.mock import patch
import discovery_v68 as d
import job_runner as j
import pipeline as p


def answer(parts,missing=None):
    packet=json.loads(parts[0]['text'])
    return json.dumps(dict(decisions=[dict(block_id=b['id'],outcome='reject',reason='Synthetic fixture only; not an editorial judgment',events=[]) for b in packet['blocks'] if b['id']!=missing]))

class GroupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        src=os.environ.get('STREAMCUT_TEST_JOB')
        if not src:raise unittest.SkipTest('Set STREAMCUT_TEST_JOB to an existing discovery directory')
        cls.temp=tempfile.TemporaryDirectory();cls.job=Path(cls.temp.name)/'discovery';shutil.copytree(src,cls.job)
        cls.state,cls.manifest,cls.packets=p.job_scope(cls.job)
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def setUp(self):
        shutil.rmtree(self.job/'responses',ignore_errors=True);shutil.rmtree(self.job.parent/'requests',ignore_errors=True);(self.job/'active_discovery_v68.json').unlink(missing_ok=True)
    def budget(self,fn,limit=1,total=20):return j.RequestBudget(self.job.parent/'requests',limit,total,fn)
    def fake(self,s,m,parts,prompt,**kw):return answer(parts)
    def test_compact_coverage(self):
        original=self.packets[0][1];c=d.compact(original)
        self.assertEqual(c['tracks'],original['tracks']);self.assertEqual(c['frames'],[r[:2] for r in original['frames']])
        for a,b in zip(c['blocks'],original['blocks']):
            for k in ('id','core','context','line_ids','frame_ids'):self.assertEqual(a[k],b[k])
        groups=list(d.groups(self.manifest,self.packets));self.assertEqual([q['batch_id'] for g in groups for _,q in g],[q['batch_id'] for _,q in self.packets])
    def test_resume_after_existing_batch(self):
        row,q=self.packets[0];p.accept(self.job,self.manifest,q,p.decode_discovery(answer([{'text':d.encoded(q)}]),self.manifest,q),'mock','manual import')
        f=self.job/'responses'/(q['batch_id']+'.json');old=f.read_bytes()
        b=self.budget(self.fake);out=d.review(self.job,None,'mock',1,request=b)
        self.assertEqual(b.used,1);self.assertEqual(out['reviewed_batches'],1+len(next(d.groups(self.manifest,self.packets[1:]))));self.assertEqual(f.read_bytes(),old)
    def test_invalid_one_batch_preserves_valid_siblings(self):
        group=next(d.groups(self.manifest,self.packets));self.assertGreater(len(group),1);missing=group[-1][1]['blocks'][0]['id']
        b=self.budget(lambda s,m,parts,prompt,**kw:answer(parts,missing))
        with self.assertRaises(j.EditorialRejected):d.review(self.job,None,'mock',1,request=b)
        self.assertEqual(p.progress(self.job)['reviewed_batches'],len(group)-1);self.assertTrue((b.root/'rejected/000001.json').is_file());self.assertFalse((self.job/'active_discovery_v68.json').exists())
        b=self.budget(self.fake);out=d.review(self.job,None,'mock',1,request=b);self.assertGreater(out['reviewed_batches'],len(group)-1)
    def test_interruption_partial_commit_recovered_at_cap(self):
        group=next(d.groups(self.manifest,self.packets));self.assertGreater(len(group),1);original=p.accept;calls=[]
        def fail(*a,**k):
            calls.append(1)
            if len(calls)==2:raise OSError('simulated disk failure')
            return original(*a,**k)
        b=self.budget(self.fake,total=1)
        with patch.object(p,'accept',side_effect=fail),self.assertRaises(OSError):d.review(self.job,None,'mock',1,request=b)
        self.assertTrue(b.recoverable);self.assertEqual(p.progress(self.job)['reviewed_batches'],1)
        b=self.budget(lambda *a,**k:self.fail('No new cloud request'),total=1);out=d.review(self.job,None,'mock',1,request=b)
        self.assertEqual(b.used,0);self.assertEqual(out['reviewed_batches'],len(group));self.assertFalse(b.recoverable)
    def test_old_pending_recovered(self):
        row,q=self.packets[0];parts=p.content_for(self.job,row,q,self.state);b=self.budget(self.fake,total=1)
        with self.assertRaises(OSError):b.editorial(None,'mock',parts,p.INSTRUCTIONS,lambda raw:(_ for _ in ()).throw(OSError('disk failure')))
        b=self.budget(lambda *a,**k:self.fail('No new request'),total=1);out=d.review(self.job,None,'mock',1,request=b)
        self.assertEqual(b.used,0);self.assertEqual(out['reviewed_batches'],1)

if __name__=='__main__':unittest.main()
