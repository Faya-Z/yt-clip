"""V6.5 offline tests."""
import json, subprocess, tempfile, unittest, importlib.util
from pathlib import Path
from unittest.mock import Mock
from fastapi.testclient import TestClient
import job_runner as runner
import web_app as w
import storage_v65 as storage
from test_web_app import fixture_job, AUTH, HOST, TOKEN, VID, write_json
from Collector_V4 import framing_v65 as fr
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent/'Collector_V4'))
import production as p

class RecoveryTests(unittest.TestCase):
    def test_recover_without_request(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);request=Mock(return_value='{"good":true}');content=[{'type':'input_text','text':'example'}];b=runner.RequestBudget(root,1,2,request)
            def interrupted(raw):raise OSError('disk full')
            with self.assertRaises(OSError):b.editorial(None,'test',content,'prompt',interrupted)
            self.assertEqual(b.remaining,0);self.assertEqual(request.call_count,1)
            b=runner.RequestBudget(root,1,2,request);commit=Mock();b.editorial(None,'test',content,'prompt',commit)
            self.assertEqual(request.call_count,1);commit.assert_called_once_with('{"good":true}');self.assertEqual(b.used,0)
    def test_invalid_not_reused(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);request=Mock(return_value='bad');b=runner.RequestBudget(root,2,2,request)
            for _ in range(2):
                with self.assertRaises(ValueError):b.editorial(None,'test',[],'prompt',json.loads)
            self.assertEqual(request.call_count,2)

class StorageTests(unittest.TestCase):
    def fixture(self,root):
        job=fixture_job(root);cache=job/'page_001/production/c0000/720';out=cache/'fit';out.mkdir(parents=True)
        source=cache/'source.mp4';source.write_bytes(b'fixture-source');video=out/'video.mp4';video.write_bytes(b'fixture-video');ident=dict(clip_id='c0000',resolution=720,video_id=VID)
        write_json(cache/'source.json',dict(identity=ident,sha256=storage.digest(source)));write_json(cache/'attempt.json',{'status':'complete'});write_json(out/'export.json',dict(identity=ident,source_sha256=storage.digest(source),variant='fit',sha256=storage.digest(video),bytes=video.stat().st_size));return job,cache,video
    def test_cleanup_preserves_export_and_input(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);job,cache,video=self.fixture(root);c=w.Controller(root)
            with TestClient(w.create_app(c,HOST,TOKEN),base_url='http://'+HOST) as cl:
                url='/api/jobs/'+VID+'/evict-hd';self.assertEqual(cl.post(url,json={'consent':False},headers=AUTH).status_code,400);self.assertEqual(cl.post(url,json={'consent':True}).status_code,403)
                self.assertEqual(cl.get('/api/storage',headers=AUTH).json()['reclaimable_count'],1);r=cl.post(url,json={'consent':True},headers=AUTH);self.assertEqual(r.status_code,200,r.text);self.assertEqual(r.json()['removed'],1)
                self.assertFalse((cache/'source.mp4').exists());self.assertTrue(video.is_file());self.assertTrue((job/'page_001/previews/c0000.mp4').is_file())
            c.close()
    def test_tampered_export_protected(self):
        with tempfile.TemporaryDirectory() as d:
            job,cache,video=self.fixture(Path(d));video.write_bytes(b'x'*len(video.read_bytes()));self.assertEqual(storage.evict(job)['skipped'],1);self.assertTrue((cache/'source.mp4').is_file())
    def test_incomplete_cache_preserved(self):
        with tempfile.TemporaryDirectory() as d:
            job,cache,video=self.fixture(Path(d));(cache/'attempt.json').write_text('{"status":"stopped"}');self.assertEqual(storage.evict(job)['removed'],0);self.assertTrue((cache/'source.mp4').is_file())

class RenderTests(unittest.TestCase):
    def make(self,root,cut=False):
        import cv2,numpy as np
        rng=np.random.default_rng(1);patch=rng.integers(15,240,(108,108,3),dtype=np.uint8);patch=cv2.resize(patch,(160,160));path=root/'input.mp4';w,h=1280,720;fps=25
        args=['ffmpeg','-nostdin','-v','error','-f','rawvideo','-pixel_format','bgr24','-video_size',f'{w}x{h}','-framerate',str(fps),'-i','-','-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','3','-c:v','libx264','-threads','2','-preset','ultrafast','-pix_fmt','yuv420p','-c:a','aac',str(path)]
        proc=subprocess.Popen(args,stdin=subprocess.PIPE)
        for i in range(75):
            frame=np.full((h,w,3),65,dtype=np.uint8)
            if not cut or i<38:
                cx=300+int(i*7);frame[280:440,cx-80:cx+80]=patch
            proc.stdin.write(frame.tobytes())
        proc.stdin.close();self.assertEqual(proc.wait(timeout=90),0);return path
    @unittest.skipUnless(importlib.util.find_spec("cv2"),"Optional OpenCV not installed")
    def test_tracking_overlay_render(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=self.make(root);out=root/'track.cmd';t=fr.tracking_commands(source,1280,720,23,50,out);self.assertEqual(t['status'],'tracked',t);self.assertGreater(t['tracked_samples'],8)
            commands=out.read_text().splitlines();self.assertNotEqual(commands[0].split(' x ')[1],commands[-1].split(' x ')[1]);identity=dict(video_id=VID,clip_id='c0000',start=0,end=3,resolution=720,duration=60,schema=1);meta=dict(sha256=p.base.sha(source),media={'width':1280,'height':720},network_bytes=0)
            r=p.export(root,identity,source,meta,'track',23,50,'Speed vs the future 💀','top',65);self.assertEqual(r['tracking']['status'],'tracked');self.assertEqual((r['media']['width'],r['media']['height']),(720,1280));self.assertEqual(r['overlay']['text'],'Speed vs the future 💀');self.assertTrue((root/r['variant']/'video.mp4').is_file())
            import cv2,numpy as np
            cap=cv2.VideoCapture(str(root/r['variant']/'video.mp4'));cap.set(cv2.CAP_PROP_POS_MSEC,2700);ok,frame=cap.read();cap.release();self.assertTrue(ok);self.assertGreater(float(frame[560:720,280:440].std()),12,'Moving texture should still be near crop center')
    @unittest.skipUnless(importlib.util.find_spec("cv2"),"Optional OpenCV not installed")
    def test_lost_target_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=self.make(root,cut=True);t=fr.tracking_commands(source,1280,720,23,50,root/'track.cmd');self.assertEqual(t['status'],'fit_fallback',t);self.assertFalse((root/'track.cmd').exists())
    def test_existing_export_without_hd_cache(self):
        with tempfile.TemporaryDirectory() as d:
            job=fixture_job(Path(d));preview=job/'page_001/previews';mf=preview/'manifest.json';data=json.loads(mf.read_text());data.update(schema=1,source_duration=100);data['clips'][0]['sha256']=p.base.sha(preview/'c0000.mp4');write_json(mf,data)
            identity,name=p.request(mf,'c0000',720,'fit');dest=job/'page_001/production/c0000/720'/name;dest.mkdir(parents=True);out=dest/'video.mp4';out.write_bytes(b'fixture completed export');write_json(dest/'export.json',dict(identity=identity,variant=name,sha256=p.base.sha(out)))
            from unittest.mock import patch
            with patch.object(sys,'argv',['production.py','--manifest',str(mf),'--clip','c0000','--resolution','720']),patch.object(p.collect,'bootstrap',side_effect=AssertionError('Unexpected network setup')):
                self.assertEqual(p.main(),0)
            self.assertFalse((dest.parent/'source.mp4').exists())
    def test_caption_validation(self):
        for a in [('x'*241,'top',65),('x','evil',65),('x','top',True),('x\x00','top',65)]:
            with self.assertRaises(ValueError):fr.validate_overlay(*a)
        self.assertNotEqual(p.variant('fit',50,50,'A'),p.variant('fit',50,50,'B'));self.assertEqual(p.variant('fit',50,50),'fit');self.assertTrue(storage.VARIANT.fullmatch(p.variant('track',23,50,'💀')))
if __name__=='__main__':unittest.main()
