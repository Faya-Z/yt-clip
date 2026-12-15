"""Offline export acceptance and progress regressions. No provider or model calls."""
import json,shutil,subprocess,tempfile,threading,unittest,time
from pathlib import Path
from unittest.mock import patch,Mock
from fastapi.testclient import TestClient
import web_app as web
import export_progress_v81 as progress
import export_workflow_v81 as workflow
import download_exports_v83 as delivery
import presentation_v80 as v3
import review_v73 as r
import review_hd as hd
import test_review_v75 as fixtures
from test_web_app import VID,HOST,TOKEN,AUTH,write_json

class Progress(unittest.TestCase):
    def test_progress_and_cancel(self):
        events=[]
        cmd=['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=160x90:rate=20','-t','1','-f','null','-']
        progress.run_ffmpeg(cmd,duration=1,callback=events.append,timeout=15)
        self.assertEqual(events[0]['percent'],0);self.assertEqual(events[-1]['percent'],100)
        self.assertTrue(all(0<=x['percent']<=100 for x in events))
        c=threading.Event();c.set()
        with self.assertRaises(progress.Cancelled):progress.run_ffmpeg(cmd,duration=1,cancel=c,timeout=15)
        # Cancel a running process, not merely a pre-cancelled call.
        c.clear();timer=threading.Timer(.6,c.set);timer.start()
        try:
            with self.assertRaises(progress.Cancelled):progress.run_ffmpeg(['ffmpeg','-v','error','-re','-f','lavfi','-i','testsrc2=size=160x90:rate=20','-t','20','-f','null','-'],duration=20,cancel=c,timeout=15)
        finally:timer.cancel()
    def test_permission_and_no_clobber(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);self.assertFalse(workflow.authorized(root));workflow.set_authorized(root,True);self.assertTrue(workflow.authorized(root));workflow.set_authorized(root,False);self.assertFalse(workflow.authorized(root))
            with self.assertRaises(ValueError):workflow.set_authorized(root,1)
            source=root/'source.mp4';source.write_bytes(b'original');rec={'sha256':r.batch.sha(source)}
            target=workflow.save_copy(root,'page_001','c0000',1080,source,rec);self.assertEqual(target.read_bytes(),b'original');self.assertEqual(workflow.save_copy(root,'page_001','c0000',1080,source,rec),target)
            target.write_bytes(b'edited');self.assertRaises(ValueError,workflow.save_copy,root,'page_001','c0000',1080,source,rec);self.assertEqual(target.read_bytes(),b'edited')

class Workflow(unittest.TestCase):
    setUpClass=classmethod(fixtures.ReviewFeatures.setUpClass.__func__)
    tearDownClass=classmethod(fixtures.ReviewFeatures.tearDownClass.__func__)
    setUp=fixtures.ReviewFeatures.setUp
    payload=fixtures.ReviewFeatures.payload
    def test_one_click_real_render_cached_source(self):
        r.prepare(self.job,'page_001','c0000')
        data=self.payload(start_ms=13000,end_ms=15000,style='v3',placement='auto',subtitles='primary',subtitle_size=94,size=58)
        account=Mock();account.status.return_value=dict(status='connected',detail='Fixture',saved=True,checked=int(time.time()))
        dest=self.root/'TestDownloads';dest.mkdir(exist_ok=True);delivery.set_folder(self.root,str(dest))
        c=web.Controller(self.root,account=account);prefix=f'/api/jobs/{VID}/review/page_001/c0000/approve-export'
        # Seed an exact, verified synthetic HD source, so the complete real render
        # workflow can run offline without any network or model call.
        try:
            with TestClient(web.create_app(c,HOST,TOKEN),base_url='http://'+HOST) as client:
                self.assertEqual(client.post(prefix,json={'review':data,'consent':True}).status_code,403)
                self.assertEqual(client.post(prefix,json={'review':data},headers=AUTH).status_code,400)
                f,_,clip=r.lookup(self.job,'page_001','c0000');self.assertIsNone(r.state(f,clip)['review'])
                r.save(self.job,'page_001','c0000',data);root,ident,_,_=hd.approved(self.job,'page_001','c0000',1080,192);root.mkdir(parents=True,exist_ok=True);source=root/'source.mp4'
                subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=size=1920x1080:rate=24','-f','lavfi','-i','sine=frequency=440','-t','2','-c:v','libx264','-threads','4','-preset','ultrafast','-c:a','aac',str(source)],check=True,timeout=30)
                write_json(root/'source.json',dict(identity=ident,sha256=r.batch.sha(source),media=r.batch.probe(source),network_bytes=0,network_requests=0,transport='fixture'))
                response=client.post(prefix,json={'review':data,'consent':True},headers=AUTH);self.assertEqual(response.status_code,200,response.text)
                c.worker.join(90);self.assertFalse(c.worker.is_alive());self.assertEqual(c.run['exit_code'],0,c.run);self.assertEqual(c.run['phase'],'complete');self.assertTrue(workflow.authorized(self.root));path=self.job/c.run['output'];self.assertTrue(path.is_file());self.assertEqual(r.batch.probe(path)['height'],1920);self.assertEqual(Path(c.run['download_path']).parent,dest);self.assertEqual(r.batch.sha(Path(c.run['download_path'])),r.batch.sha(path))
                self.assertTrue(any('Rendering' in line['text'] for line in c.lines));self.assertTrue(any('Verifying' in line['text'] for line in c.lines))
                with patch.object(hd.p,'source_cache',side_effect=AssertionError('Cached export must not retrieve again')):
                    response=client.post(prefix,json={'review':data},headers=AUTH);self.assertEqual(response.status_code,200,response.text);c.worker.join(30);self.assertEqual(c.run['exit_code'],0,c.run)
                self.assertEqual(len(list((self.job/'Exports').glob('*.mp4'))),1)
                self.assertEqual(client.post('/api/export-preference',json={'enabled':False},headers=AUTH).status_code,200)
                self.assertFalse(workflow.authorized(self.root));self.assertEqual(client.post(prefix,json={'review':data},headers=AUTH).status_code,400)
        finally:c.close();shutil.rmtree(dest,ignore_errors=True);shutil.rmtree(self.page/'review_hd',ignore_errors=True);shutil.rmtree(self.job/'Exports',ignore_errors=True)
if __name__=='__main__':unittest.main()
