"""Offline HD export tests. No YouTube or cloud requests."""
import contextlib,hashlib,json,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import job_runner as runner
import web_app as w
from test_web_app import fixture_job, AUTH, HOST, TOKEN, VID
from fastapi.testclient import TestClient
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent / "Collector_V4"))
import production as p
import footage_hls as hls

class ProductionTests(unittest.TestCase):
    def test_format_choice_strict_and_no_preview_change(self):
        def video(id,w,h,fps):return dict(format_id=id,protocol='m3u8_native',url='https://example.googlevideo.com/a',vcodec='avc1.1',acodec='none',width=w,height=h,fps=fps,tbr=1000)
        audio=dict(format_id='a',protocol='m3u8_native',url='https://example.googlevideo.com/a',vcodec='none',acodec='mp4a.40.2',language='en',abr=128)
        info={'formats':[video('low',640,360,24),video('mid',1280,720,30),video('hd',1920,1080,30),video('hd60',1920,1080,60),audio]}
        self.assertEqual(hls.choose_hls(info,'en')[0]['format_id'],'low')
        self.assertEqual(hls.choose_hls(info,'en',720)[0]['format_id'],'mid')
        self.assertEqual(hls.choose_hls(info,'en',1080)[0]['format_id'],'hd60')
        with self.assertRaises(p.SectionError):hls.choose_hls({'formats':[info['formats'][0],audio]},'en',1080)
    def test_framing_validation(self):
        self.assertEqual(p.variant('crop',10,90),'crop-10-90')
        for v in [('foo',50,50),('crop',-1,50),('fit',True,50),('crop',50,101)]:
            with self.assertRaises(ValueError):p.variant(*v)
    def test_hd_cache_and_exports(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);local=root/'original.mp4'
            subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','testsrc2=size=1920x1080:rate=30','-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','6','-c:v','libx264','-threads','2','-preset','ultrafast','-c:a','aac',str(local)],check=True,timeout=90)
            identity=dict(video_id=VID,duration=6,start=1,end=4,resolution=1080,clip_id='c0000',schema=1)
            cache=root/'cache';src,m=p.source_cache(cache,identity,96,local=local)
            self.assertEqual((m['media']['width'],m['media']['height']),(1920,1080));self.assertEqual(m['network_bytes'],0)
            with patch.object(p.preview,'render',side_effect=AssertionError('unexpected render')):
                self.assertEqual(p.source_cache(cache,identity,96)[1],m)
            for mode in ('fit','crop','original'):
                r=p.export(cache,identity,src,m,mode,25,50)
                self.assertEqual((r['media']['width'],r['media']['height']),(1920,1080) if mode=='original' else (1080,1920));self.assertTrue(r['media']['audio'])
                self.assertAlmostEqual(r['media']['duration'],3,delta=.25)
                # Finished variant is reused without encoding.
                with patch.object(p.subprocess,'run',side_effect=AssertionError('repeat encode')):self.assertEqual(p.export(cache,identity,src,m,mode,25,50),r)
            fps=json.loads(subprocess.check_output(['ffprobe','-v','error','-select_streams','v:0','-show_entries','stream=avg_frame_rate','-of','json',str(cache/'fit/video.mp4')]))
            self.assertEqual(fps['streams'][0]['avg_frame_rate'],'30/1')
            src.write_bytes(b'tampered')
            with self.assertRaises(ValueError):p.source_cache(cache,identity,96)
    def test_failed_download_no_retry(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);identity=dict(video_id=VID,duration=60,start=1,end=4,resolution=1080,clip_id='c0000',schema=1)
            @contextlib.contextmanager
            def refused(*args):raise p.SectionError('http_403');yield
            with self.assertRaisesRegex(p.SectionError,'http_403'):p.source_cache(root,identity,96,provider=refused)
            self.assertEqual(json.loads((root/'attempt.json').read_text())['error'],'http_403')
            with self.assertRaisesRegex(p.SectionError,'previous_hd_attempt_incomplete'):p.source_cache(root,identity,96,provider=lambda *a: self.fail('Unexpected retry'))
    def test_manifest_binding(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);manifest=root/'manifest.json';file=root/'c0000.mp4';file.write_bytes(b'fixture');m=dict(schema=1,video_id=VID,source_duration=90,clips=[dict(clip_id='c0000',file=file.name,start=10,end=20,sha256=p.base.sha(file))]);manifest.write_text(json.dumps(m))
            identity,v=p.request(manifest,'c0000',1080,'fit');self.assertEqual(v,'fit');self.assertEqual(identity['start'],10)
            file.write_bytes(b'changed')
            with self.assertRaises(ValueError):p.request(manifest,'c0000',1080,'fit')
    def test_web_export_controls(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);job=fixture_job(root);c=w.Controller(root)
            with TestClient(w.create_app(c,HOST,TOKEN),base_url='http://'+HOST) as client:
                endpoint='/api/jobs/'+VID+'/export';data=dict(page='page_001',clip='c0000',resolution=1080,mode='fit',x=50,y=50,max_mib=96,consent=True)
                for bad in [dict(consent=False),dict(page='../'),dict(resolution=360),dict(x=101),dict(max_mib=1000),dict(clip='c9999')]:self.assertEqual(client.post(endpoint,json=data|bad,headers=AUTH).status_code,400)
                self.assertEqual(client.post(endpoint,json=data,headers={}).status_code,403)
                stub=root/'Collector_V4/production.py';stub.parent.mkdir();stub.write_text('import sys\nassert "--manifest" in sys.argv\nassert "--resolution" in sys.argv\nprint("Synthetic export complete",flush=True)\n')
                r=client.post(endpoint,json=data,headers=AUTH);self.assertEqual(r.status_code,200,r.text);c.worker.join(5);self.assertEqual(c.run['exit_code'],0)
                dest=job/'page_001/production/c0000/1080/fit';dest.mkdir(parents=True);file=dest/'video.mp4';file.write_bytes(bytes(range(100)))
                (dest/'export.json').write_text(json.dumps(dict(identity=dict(video_id=VID,clip_id='c0000',resolution=1080),variant='fit',bytes=100,media={'width':1080,'height':1920})))
                exports=client.get('/api/jobs/'+VID,headers=AUTH).json()['clips'][0]['exports'];self.assertEqual(len(exports),1)
                r=client.get(exports[0]['url'],headers={'Range':'bytes=0-5'});self.assertEqual(r.status_code,206);self.assertEqual(r.content,bytes(range(6)))
                self.assertEqual(client.get(exports[0]['url'].replace('/fit/','/original/')).status_code,404)
            c.close()
if __name__=='__main__':unittest.main()
