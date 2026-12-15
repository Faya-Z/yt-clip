"""V8.2 offline regression coverage. No model requests or remote retrieval."""
import shutil, subprocess, time, unittest, tempfile, json, hashlib
from pathlib import Path
from unittest.mock import Mock,patch
from fastapi.testclient import TestClient
import web_app as web, review_hd as hd, review_v73 as r
import export_workflow_v81 as workflow
import download_exports_v83 as delivery
import test_review_v75 as fixtures
from test_web_app import VID, HOST, TOKEN, AUTH, write_json

class ExportReuse(unittest.TestCase):
    setUpClass=classmethod(fixtures.ReviewFeatures.setUpClass.__func__)
    tearDownClass=classmethod(fixtures.ReviewFeatures.tearDownClass.__func__)
    setUp=fixtures.ReviewFeatures.setUp
    payload=fixtures.ReviewFeatures.payload
    def test_contained_range_caption_and_exact_reuse(self):
        r.prepare(self.job,'page_001','c0000')
        data=self.payload(start_ms=12000,end_ms=16000,style='v3',placement='auto',subtitles='primary',subtitle_size=94,size=58)
        r.save(self.job,'page_001','c0000',data)
        root,ident,_,_=hd.approved(self.job,'page_001','c0000',1080,192);root.mkdir(parents=True,exist_ok=True);source=root/'source.mp4'
        subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=size=1920x1080:rate=24','-f','lavfi','-i','sine=frequency=440','-t','4','-c:v','libx264','-threads','4','-preset','ultrafast','-c:a','aac',str(source)],check=True,timeout=40)
        write_json(root/'source.json',dict(identity=ident,sha256=r.batch.sha(source),media=r.batch.probe(source),network_bytes=0,network_requests=0,transport='fixture'))
        account=Mock();account.status.return_value=dict(status='connected',detail='Fixture',saved=True,checked=int(time.time()))
        dest=self.root/'TestDownloads';dest.mkdir(exist_ok=True);delivery.set_folder(self.root,str(dest))
        controller=web.Controller(self.root,account=account);url=f'/api/jobs/{VID}/review/page_001/c0000/approve-export'
        try:
            with TestClient(web.create_app(controller,HOST,TOKEN),base_url='http://'+HOST) as client:
                def submit(review,consent=False):
                    resp=client.post(url,json={'review':review,'consent':consent},headers=AUTH);self.assertEqual(resp.status_code,200,resp.text);return resp.json()
                submit(data,True);controller.worker.join(90);self.assertEqual(controller.run['exit_code'],0,controller.run)
                before=controller.worker;path=controller.run['output']
                with patch.object(hd,'render',side_effect=AssertionError('No render for unchanged approval')):
                    res=submit(data);self.assertTrue(res['reused']);self.assertFalse(res['running']);self.assertIs(controller.worker,before);self.assertEqual(res['output'],path)
                changed=data|{'caption':'A new caption 💀','start_ms':13000,'end_ms':15000}
                with patch.object(hd.p,'source_cache',side_effect=AssertionError('Contained source must not be downloaded or prepared again')),patch.object(hd.p.collect,'bootstrap',side_effect=AssertionError('No retrieval worker')):
                    submit(changed);controller.worker.join(90);self.assertEqual(controller.run['exit_code'],0,controller.run)
                result=hd.available(self.job,'page_001','c0000',1080)[1];self.assertAlmostEqual(result['media']['duration'],2,delta=.25);self.assertEqual(result['source_sha256'],r.batch.sha(source));self.assertEqual(len(list((self.job/'Exports').glob('*.mp4'))),2)
                newroot,newident,_,_=hd.approved(self.job,'page_001','c0000',1080,192)
                self.assertIsNone(hd.covering_source(newroot,newident|{'end':17.0}))
                self.assertIsNone(hd.covering_source(newroot,newident|{'preview_sha256':'0'*64}))
                source.write_bytes(b'corrupt');self.assertIsNone(hd.covering_source(newroot,newident))
        finally:
            controller.close();shutil.rmtree(dest,ignore_errors=True);shutil.rmtree(self.page/'review_hd',ignore_errors=True);shutil.rmtree(self.job/'Exports',ignore_errors=True)

    def test_explicit_bulk_serial_cache_and_validation(self):
        r.prepare(self.job,'page_001','c0000')
        data=self.payload(start_ms=13000,end_ms=15000,style='v3',placement='auto',subtitles='primary',subtitle_size=94,size=58)
        r.save(self.job,'page_001','c0000',data)
        root,ident,_,_=hd.approved(self.job,'page_001','c0000',1080,192);root.mkdir(parents=True,exist_ok=True);source=root/'source.mp4'
        subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=size=1920x1080:rate=24','-f','lavfi','-i','sine=frequency=440','-t','2','-c:v','libx264','-threads','4','-preset','ultrafast','-c:a','aac',str(source)],check=True,timeout=30)
        write_json(root/'source.json',dict(identity=ident,sha256=r.batch.sha(source),media=r.batch.probe(source),network_bytes=0,network_requests=0,transport='fixture'))
        second=self.job/'page_002';shutil.copytree(self.page,second)
        account=Mock();account.status.return_value=dict(status='connected',detail='Fixture',saved=True,checked=int(time.time()))
        dest=self.root/'TestDownloads';dest.mkdir(exist_ok=True);delivery.set_folder(self.root,str(dest))
        controller=web.Controller(self.root,account=account);url=f'/api/jobs/{VID}/bulk-export'
        one=dict(page='page_001',clip_id='c0000',review=data|{'caption':'Changed first caption'})
        two=dict(page='page_002',clip_id='c0000',review=data|{'caption':'Changed second caption'})
        try:
            with TestClient(web.create_app(controller,HOST,TOKEN),base_url='http://'+HOST) as client:
                def submit(items,auth=True):return client.post(url,json={'items':items,'consent':auth},headers=AUTH)
                self.assertEqual(submit([one,one]).status_code,400)
                self.assertEqual(submit([one,two|{'review':data|{'start_ms':0}}]).status_code,400)
                f,_,c=r.lookup(self.job,'page_001','c0000');self.assertEqual(r.state(f,c)['review']['caption'],data['caption'])
                response=submit([one,two]);self.assertEqual(response.status_code,200,response.text)
                controller.worker.join(90);self.assertFalse(controller.worker.is_alive());self.assertEqual(controller.run['exit_code'],0,controller.run)
                self.assertEqual([(x['page'],x['status']) for x in controller.run['bulk_results']],[('page_001','complete'),('page_002','complete')]);self.assertEqual(len(list((self.job/'Exports').glob('*.mp4'))),2)
                self.assertTrue(all((self.job/x['output']).is_file() for x in controller.run['bulk_results']));self.assertEqual(len(list(dest.glob('*.mp4'))),2);self.assertTrue(all(Path(x['download_path']).is_file() and r.batch.sha(Path(x['download_path']))==r.batch.sha(self.job/x['output']) for x in controller.run['bulk_results']))
                with patch.object(hd.p,'source_cache',side_effect=AssertionError('Repeated source retrieval')):
                    response=submit([one,two],False);self.assertEqual(response.status_code,200,response.text);controller.worker.join(30);self.assertEqual(controller.run['exit_code'],0,controller.run)
                self.assertEqual(len(list((self.job/'Exports').glob('*.mp4'))),2)
                render=hd.render
                def fail_first(job,page,*args,**kwargs):
                    if page=='page_001':raise ValueError('Synthetic source failure')
                    return render(job,page,*args,**kwargs)
                with patch.object(hd,'render',side_effect=fail_first):
                    response=submit([one,two],False);self.assertEqual(response.status_code,200,response.text);controller.worker.join(30)
                self.assertEqual(controller.run['exit_code'],1);self.assertEqual([x['status'] for x in controller.run['bulk_results']],['failed','complete']);self.assertEqual(len(list((self.job/'Exports').glob('*.mp4'))),2)
        finally:
            controller.close();shutil.rmtree(dest,ignore_errors=True);shutil.rmtree(second,ignore_errors=True);shutil.rmtree(self.page/'review_hd',ignore_errors=True);shutil.rmtree(self.job/'Exports',ignore_errors=True)

class Preparation(unittest.TestCase):
    def test_real_preparation_progress_and_exact_clock(self):
        from Collector_V4 import preview
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/'original.mp4';output=root/'prepared.mp4'
            subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=size=1280x720:rate=30','-f','lavfi','-i','sine=frequency=440','-t','5','-c:v','libx264','-threads','4','-preset','ultrafast','-c:a','aac',str(source)],check=True,timeout=30)
            events=[];result=preview.render(output,1.23,3.71,local=source,duration=5,resolution=720,progress=events.append)
            self.assertEqual(events[0]['percent'],0);self.assertEqual(events[-1]['percent'],100);self.assertTrue(all(x['phase']=='preparing_source' for x in events));self.assertAlmostEqual(result['duration'],2.48,delta=.25);self.assertTrue(result['audio']);self.assertAlmostEqual(result['first_source_pts']['video'],1.23,delta=.15);self.assertAlmostEqual(result['first_source_pts']['audio'],1.23,delta=.15)

if __name__=='__main__':unittest.main()
