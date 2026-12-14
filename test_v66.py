import hashlib,json,tempfile,unittest,sys,subprocess,shutil
from pathlib import Path
from unittest.mock import Mock,patch
from fastapi.testclient import TestClient
from test_web_app import fixture_job,write_json,VID,HOST,TOKEN,AUTH
import web_app as w
from Collector_V4 import subtitles_v66 as sub
import storage_v65 as storage

class SubtitleTests(unittest.TestCase):
    def fixture(self,root):
        job=fixture_job(root);page=job/'page_001';mf=page/'previews/manifest.json';e=page/'editing/section_01/evidence.json'
        lines=[dict(start=9,end=11,text='Before the clip'),dict(start=11,end=14,text='Hello <b>literal</b> {\\pos(1,1)}'),dict(start=13.5,end=17,text='A longer sentence '+ 'and then something happens. '*5),dict(start=22,end=24,text='End of the clip')]
        write_json(e,dict(name='section_01',source_start=5,source_end=28,items=[{'clip_id':'c0000'}],tracks={'primary':dict(caption='English auto',lines=lines),'alternative':dict(caption='English creator',lines=[dict(start=12,end=14,text='Alternate clock')])}))
        write_json(page/'editing/manifest.json',dict(schema=1,video_id=VID,sections=[dict(name='section_01',items=['c0000'],evidence=hashlib.sha256(e.read_bytes()).hexdigest())]))
        return job,mf,e
    def test_timing_and_tracks(self):
        with tempfile.TemporaryDirectory() as d:
            _,mf,_=self.fixture(Path(d));data=sub.load(mf,'c0000','primary');c=data['cues'];self.assertEqual(c[0]['start_ms'],0);self.assertEqual(c[-1]['end_ms'],13000);self.assertTrue(all(0<=x['start_ms']<x['end_ms']<=13000 for x in c));self.assertTrue(all(a['end_ms']<=b['start_ms'] for a,b in zip(c,c[1:])))
            alt=sub.load(mf,'c0000','alternative',500);self.assertEqual(alt['cues'][0]['start_ms'],2500);self.assertEqual(alt['cues'][0]['text'],'Alternate clock');self.assertNotEqual(sub.key(data,54),sub.key(alt,54));self.assertNotEqual(sub.key(data,54),sub.key(data,55))
            self.assertIn('&lt;b&gt;',sub.sidecar(data,'vtt'));self.assertNotIn('\\pos(1,1)',sub.ass(data,720,1280,54));self.assertIn('0:00:00.00',sub.ass(data,720,1280,54))
    def test_invalid_and_tampered(self):
        with tempfile.TemporaryDirectory() as d:
            _,mf,e=self.fixture(Path(d));self.assertEqual(len(sub.available(mf,'c0000')),2);e.write_text('{}');self.assertEqual(sub.available(mf,'c0000'),[])
            with self.assertRaises(ValueError):sub.load(mf,'c0000','primary')
            for args in [('bogus',0,54),('primary',2001,54),('primary',True,54),('primary',0,90)]:
                with self.assertRaises(ValueError):sub.options(*args)
    def test_web_preview_and_export_options(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);job,mf,_=self.fixture(root);account=Mock();account.status.return_value=dict(status='connected',saved=True);c=w.Controller(root,account=account)
            with TestClient(w.create_app(c,HOST,TOKEN),base_url='http://'+HOST) as cl:
                result=cl.get('/api/jobs/'+VID,headers=AUTH).json();self.assertEqual(len(result['clips'][0]['subtitle_tracks']),2)
                url=f'/subtitles/{VID}/page_001/c0000';r=cl.get(url+'/vtt?track=alternative&offset_ms=500');self.assertEqual(r.status_code,200);self.assertIn('00:00:02.500',r.text);self.assertIn('Alternate clock',r.text);self.assertNotIn('literal',r.text)
                self.assertIn('attachment',cl.get(url+'/srt').headers['content-disposition']);self.assertEqual(cl.get(url+'/vtt?offset_ms=9999').status_code,404);self.assertEqual(cl.get(url+'/vtt',headers={'Sec-Fetch-Site':'cross-site'}).status_code,403)
                payload=dict(page='page_001',clip='c0000',resolution=720,mode='fit',x=50,y=50,max_mib=96,subtitles='primary',subtitle_offset=100,subtitle_size=54,trim_start=500,trim_end=2500,consent=True)
                with patch.object(c,'_execute') as worker:
                    r=cl.post('/api/jobs/'+VID+'/export',json=payload,headers=AUTH);self.assertEqual(r.status_code,200,r.text);c.worker.join();worker.call_args.args[1].cleanup();args=worker.call_args.args[0];self.assertIn('--subtitles',args);self.assertIn('primary',args);self.assertIn('--subtitle-offset',args);self.assertIn('--trim-start',args);c.run['running']=False
                self.assertEqual(cl.post('/api/jobs/'+VID+'/export',json=payload|dict(text='Title',placement='bottom'),headers=AUTH).status_code,400)
            c.close()
    @unittest.skipUnless(shutil.which('ffmpeg'),'ffmpeg missing')
    def test_burn_render(self):
        sys.path.insert(0,str(Path(__file__).parent/'Collector_V4'));import production as p
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);src=root/'source.mp4';subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','color=c=black:s=1280x720:r=25','-f','lavfi','-i','sine=frequency=440','-t','2','-c:v','libx264','-threads','2','-c:a','aac',str(src)],check=True,timeout=30)
            ident=dict(video_id=VID,clip_id='c0000',start=0,end=2,resolution=720,duration=60,schema=1);meta=dict(sha256=p.base.sha(src),media={'width':1280,'height':720},network_bytes=0)
            data=dict(track='primary',offset_ms=0,cues=[dict(start_ms=500,end_ms=1500,text='Visible subtitle')],timing='source')
            r=p.export(root,ident,src,meta,'fit',50,50,'Title','top',65,data,54);self.assertTrue(storage.VARIANT.fullmatch(r['variant']));self.assertEqual(r['subtitles']['cues'],1)
            import numpy as np
            def image(t):return np.frombuffer(subprocess.check_output(['ffmpeg','-v','error','-ss',str(t),'-i',str(root/r['variant']/'video.mp4'),'-frames:v','1','-vf','format=gray','-f','rawvideo','-']),dtype=np.uint8).reshape(1280,720)
            a=image(.2);b=image(1.0);self.assertGreater(float(b[800:1100].max()),180);self.assertLess(float(a[800:1100].max()),40)
            r2=p.export(root,ident,src,meta,'original',50,50,subtitle_data=data);self.assertEqual(r2['media']['width'],1280)
            r3=p.export(root,ident,src,meta,'fit',50,50,subtitle_data=data,trim=(500,1750));self.assertEqual(r3['trim_ms'],[500,1750]);self.assertAlmostEqual(r3['media']['duration'],1.25,delta=.12);self.assertTrue(storage.VARIANT.fullmatch(r3['variant']));self.assertNotEqual(r['variant'],r3['variant'])
            with self.assertRaises(ValueError):p.export(root,ident,src,meta,'fit',50,50,trim=(500,600))
if __name__=='__main__':unittest.main()
