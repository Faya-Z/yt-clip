import base64,io,json,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock
from PIL import Image
import discovery_v69 as d
import job_runner as runner
from Collector_V4.review_session_v91 import Metadata,reuse_seconds

class Efficiency(unittest.TestCase):
    def test_pause_resume(self):
        def answer(*args,usage_observer):
            usage_observer(dict(input_tokens=95,output_tokens=12,total_tokens=107))
            return 'answer'
        with tempfile.TemporaryDirectory() as folder:
            call=Mock(side_effect=answer)
            b=runner.RequestBudget(folder,4,6,call,token_limit=100)
            b.stage='discovery'
            with self.assertRaises(OSError):
                b.editorial(None,'model',[],'prompt',Mock(side_effect=OSError()))
            self.assertEqual(b.remaining,0)
            self.assertRaises(runner.Pause,b,None,'model',[],'next')
            saved=[]
            b.editorial(None,'model',[],'prompt',saved.append)
            self.assertEqual(saved,['answer'])
            self.assertEqual(call.call_count,1)
            b=runner.RequestBudget(folder,4,6,call,token_limit=100)
            self.assertEqual(b.run_tokens,0)
            b.stage='editing'
            b(None,'model',[],'next')
            self.assertEqual(b.summary()['reported_by_stage'],{'discovery':107,'editing':107})
            self.assertEqual(b.summary()['reported_tokens']['total_tokens'],214)

    def test_expiry(self):
        now=Mock(return_value=1000)
        clock=Mock(return_value=0)
        cache=Metadata(clock,now)
        fetch=Mock(side_effect=[1,2,3])
        plan=dict(video_id='LZEDt3dFEs8',duration=5000)
        selected=[dict(url='https://example.invalid/expire/3000/x'),dict(url='https://example.invalid/?expire=2000')]
        self.assertEqual(reuse_seconds(selected,1000),880)
        self.assertEqual(reuse_seconds(selected[:1]+[{}],1000),300)
        self.assertEqual(reuse_seconds(selected,1950),0)
        self.assertEqual(cache.get(plan,fetch),1)
        cache.selected(selected)
        clock.return_value=600
        now.return_value=1600
        self.assertEqual(cache.get(plan,fetch),1)
        now.return_value=1880
        self.assertEqual(cache.get(plan,fetch),2)
        self.assertEqual(cache.get(plan|dict(language='fr'),fetch),3)

    def test_formats(self):
        subprocess.run([sys.executable,'-c',"""
from collect import review_formats
try:review_formats({},'en')
except ValueError as exc:assert 'No compatible review formats' in str(exc)
else:raise AssertionError()
f=dict(url='https://test.googlevideo.com/track',protocol='m3u8_native')
assert review_formats(dict(formats=[dict(f,acodec='none',vcodec='avc1',height=360,width=640),dict(f,acodec='mp4a',vcodec='none')]),'en')=='hls'
"""],cwd=Path(__file__).parent/'Collector_V4',check=True)

    def test_evidence(self):
        self.assertEqual(d.ranges([1,2,3,5,8,9]),[[1,3],[5,5],[8,9]])
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            hashes={}
            track=dict(fragmented=False,lines=[dict(id=i,start=i,end=i+1,text='line') for i in range(44)])
            m=dict(package_id='a'*64,video_id='LZEDt3dFEs8',duration=44,tracks=dict(primary=track,alternative=track),frames=[[i,'s',i] for i in range(44)],audience_available=False,replay_available=False)
            group=[]
            for n in [0,1]:
                ids=list(range(20*n,20*n+24))
                block=dict(id=f'b000{n}',frame_ids=ids,line_ids=dict(primary=ids,alternative=ids),context=[ids[0],ids[-1]+1],core=[22*n,22*n+22])
                q=d.p.v43.packet(m,[block])
                folder=root/'review'/str(n)
                folder.mkdir(parents=True)
                path=folder/'img.jpg'
                Image.new('RGB',(960,990),['red','blue'][n]).save(path)
                hashes[str(n)+'/img.jpg']=d.p.digest(path)
                group.append((dict(directory=str(n),images=['img.jpg']),q))
            def build(ids,efficient):
                return d.content_for(root,dict(evidence_hashes=hashes),m,group,ids,efficient)
            ids=['b0000','b0001']
            packet,legacy=build(ids,False)
            same,new=build(ids,True)
            self.assertEqual(packet,same)
            self.assertEqual(len(same['frames']),44)
            self.assertEqual(new,build(ids,True)[1])
            self.assertEqual(json.loads(new[0]['text'])['tracks']['alternative']['same_as'],'primary')
            def pixels(parts):
                return sum(im.width*im.height for im in (Image.open(io.BytesIO(base64.b64decode(x['image_url'].split(',')[1]))) for x in parts[1:]))
            print('Synthetic comparison (bytes, pixels)',[(len(x[0]['text']),pixels(x)) for x in (legacy,new)])
            self.assertLess(pixels(new),pixels(legacy))
            self.assertLess(len(new[0]['text']),len(legacy[0]['text']))
            self.assertEqual(len(build(ids[1:],True)[1]),2)
            path.write_bytes(b'changed')
            self.assertRaises(ValueError,build,ids,True)
