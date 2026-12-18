import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
import web_app as w

class MixedBulk(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name).resolve()
        self.c=w.Controller(root,account=object())
        self.ids=['LZEDt3dFEs8','o1_FvfJD8fg']
        self.items=[dict(job_id=j,page='page_001',clip_id='c001',review=dict(start_ms=100,end_ms=3000,caption=j)) for j in self.ids]
        for j in self.ids:self.c.path(j).mkdir(parents=True)
        def fake(obj,name,**kw):
            p=patch.object(obj,name,**kw)
            self.addCleanup(p.stop)
            return p.start()
        fake(self.c,'saved',return_value={'settings':{}})
        fake(w.workflow,'authorized',return_value=True)
        fake(w.delivery,'folder',return_value=root)
        fake(w.posted,'history',return_value=[])
        self.posted=fake(w.posted,'match',return_value=False)
        fake(w.human,'build_review',side_effect=lambda job,p,c,r:(job/'choice.json',r))
        fake(w.human,'lookup',side_effect=lambda job,p,c:(job,None,c))
        fake(w.human,'state',side_effect=lambda folder,c:dict(review=w.human.read(folder/'choice.json')))
        fake(w.hd,'approved')
        self.render=fake(w.hd,'render')
        fake(w.hd,'available',return_value=('video',dict(sha256='abc')))
        def save(job,*args):
            file=job/(job.name+'.mp4')
            file.write_bytes(b'test')
            return file
        fake(w.workflow,'save_copy',side_effect=save)
        fake(self.c,'deliver',side_effect=lambda file,*args:(str(file),None))
    def test_same_clip_ids(self):
        self.c.bulk_export('*',dict(items=self.items))
        self.c.worker.join(5)
        self.assertEqual(self.c.run['exit_code'],0)
        self.assertEqual([a.args[0].name for a in self.render.call_args_list],self.ids)
        self.assertEqual(len(set(r['download_path'] for r in self.c.run['bulk_results'])),2)
        for j in self.ids:
            job=self.c.path(j)
            self.assertEqual(w.human.read(job/'choice.json')['caption'],j)
            self.assertEqual(w.bulk_recovery.load(job)['items'][0]['status'],'complete')
    def test_bad_choices(self):
        a,b=self.items
        for items in [[a,a],[a,b|dict(job_id='../bad')],[a]*21]:
            self.assertRaises(w.UserError,self.c.bulk_export,'*',dict(items=items))
        self.assertRaises(w.UserError,self.c.bulk_export,self.ids[0],dict(items=[b]))
        self.posted.side_effect=[False,True]
        self.assertRaises(w.UserError,self.c.bulk_export,'*',dict(items=self.items))
        self.assertFalse(any(self.c.jobs.glob('*/choice.json')))
        self.render.assert_not_called()
    def test_single_job_legacy(self):
        item=self.items[0].copy()
        del item['job_id']
        self.c.bulk_export(self.ids[0],dict(items=[item]))
        self.c.worker.join(5)
        self.assertEqual(self.c.run['exit_code'],0)
    def test_recover_failed_only(self):
        self.render.side_effect=[None,ValueError('test'),None]
        self.c.bulk_export('*',dict(items=self.items))
        self.c.worker.join(5)
        self.c.resume_bulk(self.ids[1])
        self.c.worker.join(5)
        self.assertEqual(self.c.run['exit_code'],0)
        self.assertEqual([a.args[0].name for a in self.render.call_args_list],self.ids+self.ids[1:])
