"""Boundary validation, retained-context review, and offline render tests."""
import json,shutil,subprocess,tempfile,time,unittest,zipfile
from pathlib import Path
from unittest.mock import Mock
from fastapi.testclient import TestClient
import edit_job as e
import review_v73 as r
import reviewed_batch as batch
import web_app as w
import test_edit_job
from test_web_app import VID,HOST,TOKEN,AUTH,write_json

class BoundaryTests(unittest.TestCase):
    def test_boundary_contract_and_legacy(self):
        t=test_edit_job.EditValidationTests();t.setUp();d=t.d['decisions'][0]
        cuts,_=e.validate(t.m,t.ev,t.d);self.assertNotIn('boundary_review',cuts[0])
        d['boundary_review']=dict(essential_start=2,reaction_end=19,opening_reason='The opening establishes the event.',ending_reason='The response finishes before the cut.',shorter_cut_reason='A shorter cut would lose the initial setup.',uncertainty='ending')
        cuts,_=e.validate(t.m,t.ev,t.d);self.assertEqual(cuts[0]['boundary_review']['reaction_end'],19)
        for bad in (21,14):
            d['boundary_review']['reaction_end']=bad
            with self.assertRaises(ValueError):e.validate(t.m,t.ev,t.d)
    def test_old_prompt_receipt(self):
        fixture=Path(__file__).parent/'Benchmark_Sh'
        if not fixture.is_dir():self.skipTest('Optional Shanghai fixture unavailable')
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'evidence';shutil.copytree(fixture,root,ignore=shutil.ignore_patterns('cloud_responses','Proposed_Edits.json'))
            m,rows=e.scope(root);_,ev=rows[0];parts=e.image_content(root,ev);parts.insert(0,dict(type='input_text',text=json.dumps({'video_id':m['video_id'],'plan_sha256':m['plan_sha256']})))
            calls=[]
            class Pending:
                recoverable=True
                def has_pending(self,model,content,prompt):return self.recoverable and prompt==e.V72_PROMPT and content==parts
                def editorial(self,session,model,content,prompt,commit):
                    assert self.has_pending(model,content,prompt);calls.append(prompt);commit(json.dumps({'decisions':[dict(clip_id=i['clip_id'],outcome='reject',reason='Synthetic recovery test') for i in ev['items']]}));self.recoverable=False
            req=Pending();self.assertTrue(e.has_pending(root,'mock',req));res=e.review(root,None,'mock',1,request=req);self.assertEqual(res['reviewed_sections'],1);self.assertEqual(calls,[e.V72_PROMPT])

class ContextTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory();cls.root=Path(cls.temp.name);cls.job=cls.root/'Jobs'/VID;cls.page=cls.job/'page_001';cls.source=cls.root/'source.mp4'
        subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=20','-f','lavfi','-i','sine=frequency=800:sample_rate=44100','-t','16','-c:v','libx264','-threads','2','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',str(cls.source)],check=True,timeout=30)
        info=batch.probe(cls.source);sha=batch.sha(cls.source);plan='a'*64
        report=dict(schema=1,video_id=VID,plan_sha256=plan,status='complete',duration=120,sections=[dict(name='section_01',source_start=10,source_end=26,duration=16,bytes=cls.source.stat().st_size,sha256=sha,width=info['width'],height=info['height'],audio=True,clips=[dict(clip_id='c0000',start=13,end=23)])])
        archive=cls.page/'collection'/VID/f'StreamCut_Footage_{VID}.zip';archive.parent.mkdir(parents=True)
        with zipfile.ZipFile(archive,'w') as z:z.write(cls.source,'section_01.mp4');z.writestr('footage.json',json.dumps(report))
        cut=dict(clip_id='c0000',start=13,end=23,title='Synthetic event',moment_rating='approved',edit_approval='pending',caption_approval='pending',captions=['Caption '+str(i) for i in range(5)],hook=17,payoff=20)
        batch.prepare(archive,dict(schema=1,video_id=VID,plan_sha256=plan,cuts=[cut]),cls.page/'previews');write_json(cls.page/'preview_identity.json',{'footage_sha256':batch.sha(archive)})
        cls.preview_sha=batch.sha(cls.page/'previews/c0000.mp4');cls.manifest_sha=batch.sha(cls.page/'previews/manifest.json')
        ev=dict(items=[{'clip_id':'c0000'}],source_start=10,source_end=26,tracks={'primary':{'lines':[{'start':12,'end':14,'text':'Test words'}]},'alternative':{'lines':[{'start':22,'end':24,'text':'Different clock'}]}},audio={'pauses':[[11.8,12.2],[23.6,24.0]]})
        ef=cls.page/'editing/section_01/evidence.json';write_json(ef,ev);write_json(cls.page/'editing/manifest.json',{'sections':[{'name':'section_01','evidence':batch.sha(ef)}]})
    @classmethod
    def tearDownClass(cls):cls.temp.cleanup()
    def setUp(self):
        for sub in ('review_context','human_reviews','human_exports'):shutil.rmtree(self.page/sub,ignore_errors=True)
    def payload(self,**kw):return dict(start_ms=12000,end_ms=24000,status='approved',caption='My chosen caption',overlay=True,placement='top',size=65)|kw
    def test_context_and_saved_state(self):
        with self.assertRaises(ValueError):r.save(self.job,'page_001','c0000',self.payload())
        meta=r.prepare(self.job,'page_001','c0000');self.assertEqual((meta['start_ms'],meta['end_ms']),(10000,26000));self.assertEqual(meta,r.prepare(self.job,'page_001','c0000'))
        saved=r.save(self.job,'page_001','c0000',self.payload());f,_,c=r.lookup(self.job,'page_001','c0000');self.assertEqual(r.state(f,c)['review'],saved)
        self.assertEqual(batch.sha(self.page/'previews/c0000.mp4'),self.preview_sha);self.assertEqual(batch.sha(self.page/'previews/manifest.json'),self.manifest_sha)
        for bad in (dict(start_ms=9999),dict(end_ms=26001),dict(start_ms=True),dict(start_ms=10000,end_ms=12000),dict(caption=''),dict(overlay='yes'),dict(status='maybe')):
            with self.assertRaises(ValueError,msg=str(bad)):r.save(self.job,'page_001','c0000',self.payload(**bad))
    def test_audit_keeps_independent_clocks(self):
        f,_,c=r.lookup(self.job,'page_001','c0000');audit=r.audit(f,c);self.assertEqual(audit['alternatives'],{'opening':12000,'ending':23800});self.assertTrue(any('primary' in x and 'Opening' in x for x in audit['flags']));self.assertTrue(any('alternative' in x and 'Ending' in x for x in audit['flags']))
    def test_context_checksum(self):
        r.prepare(self.job,'page_001','c0000');f,_,c=r.lookup(self.job,'page_001','c0000');target,_=r.cache_paths(f,c)
        with target.open('r+b') as fp:fp.seek(10);fp.write(b'BAD')
        with self.assertRaises(ValueError):r.prepare(self.job,'page_001','c0000')
    def test_render_and_reuse_with_caption(self):
        r.prepare(self.job,'page_001','c0000');r.save(self.job,'page_001','c0000',self.payload())
        export=r.render_local(self.job,'page_001','c0000');self.assertTrue(export['media']['audio']);self.assertEqual((export['media']['width'],export['media']['height']),(360,640));self.assertAlmostEqual(export['media']['duration'],12,delta=.15);self.assertIsNotNone(export['overlay']);self.assertEqual(r.render_local(self.job,'page_001','c0000'),export)
        f,_,c=r.lookup(self.job,'page_001','c0000');self.assertEqual(r.state(f,c)['local_export'],export);path,_=r.rendered_path(f,c,export['review'])
        from PIL import Image
        from io import BytesIO
        frame=subprocess.check_output(['ffmpeg','-v','error','-threads','2','-ss','2','-i',str(path/'video.mp4'),'-frames:v','1','-f','image2pipe','-vcodec','png','-threads','1','-']);im=Image.open(BytesIO(frame)).convert('RGB');self.assertGreater(sum(1 for pix in im.crop((0,45,360,120)).getdata() if min(pix)>180),50)
        r.save(self.job,'page_001','c0000',self.payload(status='rejected'));self.assertIsNone(r.state(f,c)['local_export']);self.assertTrue((path/'video.mp4').is_file())
        with self.assertRaises(ValueError):r.render_local(self.job,'page_001','c0000')
    def test_web_routes(self):
        account=Mock();account.status.return_value=dict(status='connected',detail='Test',saved=True,checked=int(time.time()))
        controller=w.Controller(self.root,account=account)
        with TestClient(w.create_app(controller,HOST,TOKEN),base_url='http://'+HOST) as client:
            prefix=f'/api/jobs/{VID}/review/page_001/c0000';self.assertEqual(client.post(prefix+'/context',json={}).status_code,403)
            res=client.post(prefix+'/context',json={},headers=AUTH);self.assertEqual(res.status_code,200,res.text);url=res.json()['url'];self.assertEqual(client.get(url,headers={'Range':'bytes=0-99'}).status_code,206)
            self.assertEqual(client.post(prefix+'/save',json=self.payload(start_ms=0),headers=AUTH).status_code,400);self.assertEqual(client.post(prefix+'/save',json=self.payload(),headers=AUTH).status_code,200)
            saved=client.get('/api/jobs/'+VID,headers=AUTH).json()['clips'][0];self.assertEqual(saved['review']['caption'],'My chosen caption');self.assertEqual(saved['context']['url'],url)
            self.assertEqual(client.post(prefix+'/export',json={},headers=AUTH).status_code,200);controller.worker.join(60);self.assertFalse(controller.worker.is_alive());self.assertEqual(controller.run['exit_code'],0)
            saved=client.get('/api/jobs/'+VID,headers=AUTH).json()['clips'][0];self.assertEqual(client.get(saved['local_export']['url'],headers={'Range':'bytes=0-99'}).status_code,206)
        controller.close()

if __name__=='__main__':unittest.main()
