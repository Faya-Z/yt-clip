import contextlib,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
import web_app as w,hd_session_v90 as h
from Collector_V4 import sections
class Track:
    def __init__(self,b):self.budget=b;self.failure={'code':None}
class CacheTests(unittest.TestCase):
    def test_reuse_fresh_budget_and_expiry(self):
        calls=[];closed=[];clock=[0]
        @contextlib.contextmanager
        def provider(plan,budget,transport,res):
            calls.append(plan['video_id']);budget.count(20000);budget.requests+=2
            try:yield {'video':Track(budget),'audio':Track(budget)}
            finally:closed.append(1)
        cache=h.ProviderCache(provider,clock=lambda:clock[0],ttl=300);plan={'video_id':'a','duration':100}
        start=time.monotonic()
        for i in range(5):
            b=sections.Budget(1000000)
            with cache(plan,b,'hls',1080) as tracks:
                self.assertIs(tracks['video'].budget,b);self.assertEqual(b.received,20000 if i==0 else 0)
                b.count(1000)
            self.assertEqual(b.received,21000 if i==0 else 1000)
        # Five requests share one metadata/playlist opening; each clip has independent accounting.
        self.assertEqual(calls,['a']);clock[0]=301
        with cache(plan,sections.Budget(1000000),'hls',1080):pass
        self.assertEqual(len(calls),2)
        with cache(dict(plan,video_id='b'),sections.Budget(1000000),'hls',1080):pass
        self.assertEqual(len(calls),3);cache.close();self.assertEqual(len(closed),3)
    def test_refusal_closes_session(self):
        closed=[]
        @contextlib.contextmanager
        def provider(*args):
            try:yield {'video':Track(args[1])}
            finally:closed.append(1)
        cache=h.ProviderCache(provider)
        with self.assertRaises(ValueError):
            with cache({'video_id':'a','duration':100},sections.Budget(1000000),'hls',1080):raise ValueError('http_429')
        self.assertEqual(closed,[1]);self.assertIsNone(cache.tracks)
    def test_worker_multiple_requests(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'worker.py';f.write_text('import sys,json\nfor l in sys.stdin:\n print(\'SC_PROGRESS {"phase":"downloading","received_bytes":123}\',flush=True)\n print("SC_DONE ok",flush=True)\n')
            worker=h.Worker(sys.executable,f)
            try:
                rows=[];worker.retrieve(d,'page_001','c001',1080,192,rows.append);pid=worker.proc.pid
                worker.retrieve(d,'page_001','c002',1080,192,rows.append)
                self.assertEqual(pid,worker.proc.pid);self.assertEqual(len(rows),2)
            finally:worker.close()
class QueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.c=w.Controller(Path(self.tmp.name));self.c.run={'running':True,'kind':'export','job_id':'abcdefghijk','page':'page_001','clip_id':'c001'}
        w.workflow.set_authorized(self.c.root,True)
    def tearDown(self):self.tmp.cleanup()
    def test_queue_durable_no_duplicate(self):
        c=self.c
        with patch.object(c,'saved',return_value={'settings':{}}),patch.object(w.human,'build_review',return_value=(None,{'status':'approved','identity':{'clip':'c002'}})):
            ret=c.approve_export('abcdefghijk','page_001','c002',{'review':{'status':'approved'}})
            self.assertTrue(ret['queued']);self.assertEqual(len(c.queue_snapshot()),1)
            c2=w.Controller(c.root);self.assertEqual(c2.queued_exports(),c.queued_exports())
            with self.assertRaises(w.UserError):c.approve_export('abcdefghijk','page_001','c002',{'review':{}})
            with self.assertRaises(w.UserError):c.approve_export('abcdefghijk','page_001','c001',{'review':{}})
        c.run['running']=False
        with patch.object(c,'approve_export',return_value={'running':True}) as start:
            c.drain_export_queue();start.assert_called_once();self.assertEqual(c.queued_exports(),[])
    def test_paused_queue_requires_resume(self):
        c=self.c;c.run['running']=False;c.save_export_queue([dict(job_id='abcdefghijk',page='page_001',clip_id='c002',review={},status='paused')])
        with patch.object(c,'approve_export',return_value={}) as start:
            c.drain_export_queue();start.assert_not_called();c.manage_export_queue({'action':'resume'});start.assert_called_once()
    def test_interrupted_dispatch_not_repeated(self):
        c=self.c;c.run['running']=False;c.save_export_queue([dict(job_id='abcdefghijk',page='page_001',clip_id='c002',review={},status='starting')])
        with patch.object(c,'approve_export') as start:
            c.drain_export_queue();start.assert_not_called();self.assertEqual(c.queued_exports()[0]['status'],'failed')
    def test_revoked_consent_no_dispatch(self):
        c=self.c;c.run['running']=False;c.save_export_queue([dict(job_id='abcdefghijk',page='page_001',clip_id='c002',review={},status='queued')]);w.workflow.set_authorized(c.root,False)
        with patch.object(c,'approve_export') as start:c.drain_export_queue();start.assert_not_called()
if __name__=='__main__':unittest.main(verbosity=2)
