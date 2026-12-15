"""Offline exact-approved-range export and overlay tests."""
import unittest,subprocess,tempfile,base64,io
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import test_review_v73 as fixture
import review_hd as hd
import review_v73 as r
from Collector_V4.framing_v65 import overlay_image
from test_web_app import write_json,VID,HOST,TOKEN,AUTH
from fastapi.testclient import TestClient
from unittest.mock import Mock
import web_app as w

class ApprovedHDTests(unittest.TestCase):
    setUpClass=classmethod(fixture.ContextTests.setUpClass.__func__)
    tearDownClass=classmethod(fixture.ContextTests.tearDownClass.__func__)
    def setUp(self):
        fixture.ContextTests.setUp(self)
        (self.job/'settings.json').unlink(missing_ok=True)
        import shutil
        shutil.rmtree(self.page/'review_hd',ignore_errors=True)
        m=r.read(self.page/'previews/manifest.json')
        if m['source_duration']!=120:
            m['source_duration']=120;write_json(self.page/'previews/manifest.json',m)
    payload=fixture.ContextTests.payload
    def test_caption_frame_and_web_consent(self):
        r.prepare(self.job,'page_001','c0000');data=self.payload(style='boxed')
        result=r.preview_caption(self.job,'page_001','c0000',data)
        self.assertEqual(result['overlay']['style'],'boxed');self.assertEqual(Image.open(io.BytesIO(base64.b64decode(result['image'].split(',')[1]))).size,(360,640))
        account=Mock();account.status.return_value=dict(status='connected',detail='Test',saved=True,checked=0)
        controller=w.Controller(self.root,account=account)
        try:
            with TestClient(w.create_app(controller,HOST,TOKEN),base_url='http://'+HOST) as c:
                url=f'/api/jobs/{VID}/review/page_001/c0000'
                self.assertEqual(c.post(url+'/caption-preview',json=data).status_code,403)
                self.assertEqual(c.post(url+'/caption-preview',json=data,headers=AUTH).status_code,200)
                self.assertEqual(c.post(url+'/save',json=data,headers=AUTH).status_code,200)
                self.assertEqual(c.post(url+'/export',json={'resolution':720},headers=AUTH).status_code,400)
                self.assertEqual(c.get(f'/approved-hd/{VID}/page_001/c0000.mp4/720').status_code,404)
        finally:controller.close()
    def test_approved_hd_interval_and_cache(self):
        original=self.root/'hd_original.mp4'
        subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','color=c=blue:size=1280x720:rate=12','-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','30','-c:v','libx264','-threads','2','-preset','ultrafast','-c:a','aac',str(original)],check=True,timeout=60)
        write_json(self.job/'settings.json',{'local_sha256':r.batch.sha(original)})
        r.prepare(self.job,'page_001','c0000');r.save(self.job,'page_001','c0000',self.payload(start_ms=12500,end_ms=23500))
        with self.assertRaises(ValueError):hd.render(self.job,'page_001','c0000',720,192,local=original)
        with self.assertRaises(ValueError):hd.render(self.job,'page_001','c0000',720,192,consent=True)
        mf=self.page/'previews/manifest.json';m=r.read(mf);m['source_duration']=30;write_json(mf,m)
        result=hd.render(self.job,'page_001','c0000',720,192,consent=True,local=original)
        self.assertEqual((result['identity']['start'],result['identity']['end']),(12.5,23.5));self.assertEqual((result['media']['width'],result['media']['height']),(720,1280));self.assertTrue(result['media']['audio']);self.assertAlmostEqual(result['media']['duration'],11,delta=.25);self.assertEqual(result['network_bytes'],0)
        self.assertEqual(hd.available(self.job,'page_001','c0000',720)[1],result)
        with patch.object(hd.p.preview,'render',side_effect=AssertionError('Repeated source retrieval')):
            self.assertEqual(hd.render(self.job,'page_001','c0000',720,192,consent=True,local=original),result)
            r.save(self.job,'page_001','c0000',self.payload(start_ms=12500,end_ms=23500,caption='A different caption',style='boxed'))
            self.assertIsNone(hd.available(self.job,'page_001','c0000',720))
            second=hd.render(self.job,'page_001','c0000',720,192,consent=True,local=original);self.assertEqual(second['source_sha256'],result['source_sha256']);self.assertNotEqual(second['variant'],result['variant'])
        r.save(self.job,'page_001','c0000',self.payload(status='rejected'));self.assertIsNone(hd.available(self.job,'page_001','c0000',720))

class OverlayTests(unittest.TestCase):
    def test_safe_bounded_overlay(self):
        with tempfile.TemporaryDirectory() as d:
            for w,h in [(360,640),(720,1280),(1080,1920)]:
                for placement in ['top','middle','bottom']:
                    target=Path(d)/'caption.png';meta=overlay_image(target,'That was definitely not part of the plan 😭',placement,58,w,h,review_style=True);box=Image.open(target).getbbox();self.assertLessEqual(meta['lines'],3);self.assertGreaterEqual(box[0],w*.06);self.assertLessEqual(box[2],w*.80);self.assertGreaterEqual(box[1],h*.10);self.assertLessEqual(box[3],h*.70)
    def test_long_caption_reflows(self):
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/'caption.png';meta=overlay_image(target,'A much longer caption that should wrap without filling the entire screen','top',90,720,1280,review_style=True);self.assertLessEqual(meta['lines'],3)
