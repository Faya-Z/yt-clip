"""Real HD fragments via mocked HTTP, no actual network requests."""
import contextlib,io,pathlib,subprocess,tempfile,unittest
from urllib.parse import urlsplit
import footage_hls as hls, production as p

class Response(io.BytesIO):
    status=200
    def __init__(self,data,url):super().__init__(data);self.url=url;self.headers={'Content-Length':str(len(data))}

class HlsProductionTests(unittest.TestCase):
    def test_real_hd_segment_pipeline(self):
        with tempfile.TemporaryDirectory() as d:
            root=pathlib.Path(d);fixture=root/'fixture';fixture.mkdir();calls=[]
            for kind in ('video','audio'):
                dest=fixture/kind;dest.mkdir()
                if kind=='video':args=['-f','lavfi','-i','testsrc2=size=1280x720:rate=30','-c:v','libx264','-threads','2','-preset','ultrafast','-g','60','-sc_threshold','0','-an']
                else:args=['-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-c:a','aac','-vn']
                subprocess.run(['ffmpeg','-nostdin','-v','error',*args,'-t','10','-hls_time','2','-hls_playlist_type','vod','-hls_segment_type','fmp4','-hls_segment_filename',str(dest/'seg%03d.m4s'),str(dest/'index.m3u8')],check=True,timeout=90)
            class Fake:
                def urlopen(self,req):
                    calls.append(req.url);return Response((fixture/urlsplit(req.url).path.lstrip('/')).read_bytes(),req.url)
            @contextlib.contextmanager
            def provider(plan,budget,transport,resolution):
                self.assertEqual((transport,resolution),('hls',720));fake=Fake();tracks={k:hls.HlsTrack(fake,{'url':'https://manifest.googlevideo.com/'+k+'/index.m3u8','format_id':'synthetic'},budget,10,k) for k in ('video','audio')};yield tracks
            identity=dict(schema=1,video_id='abcdefghijk',duration=10,start=3,end=5,resolution=720,clip_id='c0000')
            path,meta=p.source_cache(root/'cache',identity,32,provider=provider)
            self.assertEqual((meta['media']['width'],meta['media']['height']),(1280,720));self.assertGreater(meta['network_bytes'],0);self.assertLess(meta['network_bytes'],sum(f.stat().st_size for f in fixture.rglob('*') if f.is_file()))
            self.assertFalse(any('/seg000.m4s' in u or '/seg004.m4s' in u for u in calls))
            r=p.export(root/'cache',identity,path,meta,'crop',60,50);self.assertEqual((r['media']['width'],r['media']['height']),(720,1280))
            self.assertAlmostEqual(r['media']['duration'],2,delta=.25)
if __name__=='__main__':unittest.main()
