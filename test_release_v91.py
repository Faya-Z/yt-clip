"""Offline preview, receipt and FFmpeg checks."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
import publication_v91 as pub
import reaction_v91 as rx
import review_v73 as review
import presentation_v80 as v3

class Preview(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name).resolve()
        self.job=self.root/'Jobs'/'abcdefghijk'
        self.folder=self.job/'page_001'
        self.clip=dict(start=10,end=34,title='Failed landing',payoff=25,clip_id='c001',file='c001.mp4',sha256='a'*64)
        self.data=dict(style='v3',start_ms=10000,end_ms=34000,status='approved',overlay=False,caption='Test')

    def test_post(self):
        f=self.folder/'previews'
        f.mkdir(parents=True)
        (f/'c001.mp4').write_bytes(b'fixture')
        self.clip['sha256']=review.batch.sha(f/'c001.mp4')
        review.cloud.atomic_json(f/'manifest.json',dict(schema=1,video_id=self.job.name,clips=[self.clip]))
        args=(self.root,self.job,'page_001','c001')
        with self.assertRaises(ValueError):pub.mark(*args,True)
        review.cloud.atomic_json(review.review_path(self.folder,self.clip),dict(self.data,schema=1,identity=review.identity(self.clip)))
        pub.mark(*args,True)
        pub.mark(*args,True)
        rows=pub.history(self.root,self.job.name)
        self.assertEqual(len(rows),1)
        self.assertFalse(pub.match(rows,'other',11000,35000)['own'])
        self.assertIsNone(pub.match(rows,'other',20000,45000))
        self.assertFalse(pub.history(self.root,'zyxwvutsrqp'))
        self.assertEqual(pub.summary(self.root)[0]['video'],self.job.name)
        pub.forget(self.root,self.job.name,rows[0]['key'])
        self.assertEqual(pub.summary(self.root),[])
        pub.mark(*args,True)
        pub.mark(*args,False)
        self.assertFalse(pub.history(self.root,self.job.name))

    def test_timing(self):
        self.assertFalse(rx.suggestion(self.clip)['recommended'])
        self.assertTrue(rx.suggestion(dict(self.clip,event_anchor='Crowd cheers'))['recommended'])
        choice=review.valid_choice(self.clip,dict(self.data,reaction_ms=25150))
        rows=rx.captions(dict(cues=[dict(start_ms=15000,end_ms=16000,text='yes')]),choice)['cues']
        self.assertEqual([(r['start_ms'],r['end_ms']) for r in rows],[(0,850),(16500,17500)])
        self.assertIsNone(rx.suggestion(dict(self.clip,title='Heartfelt reunion')))
        for k in [0,26000,True]:
            with self.assertRaises(ValueError):review.valid_choice(self.clip,dict(self.data,reaction_ms=k))
        self.assertNotIn('reaction_ms',review.valid_choice(self.clip,self.data))

    def test_render(self):
        source=self.root/'input.mp4'
        output=self.root/'out.mp4'
        subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i',
            'color=red:size=320x180:rate=30:duration=24,drawbox=color=blue:t=fill:enable=gte(t\\,15)',
            '-f','lavfi','-i','sine=duration=24','-threads','2','-c:v','libx264','-c:a','aac',str(source)],check=True)
        choice=review.valid_choice(self.clip,dict(self.data,reaction_ms=25150,overlay=True))
        cues=rx.captions(dict(cues=[dict(start_ms=15000,end_ms=16000,text='yes',colour='FFDF00')]),choice)
        result=v3.render(source,output,self.root,choice,cues,dict(width=320,height=180,audio=True),10000,360)
        self.assertEqual(result['duration'],25.5)
        media=review.batch.probe(output)
        self.assertAlmostEqual(media['duration'],25.5,delta=.12)
        self.assertTrue(media['audio'])
        for t,blue in [(0.4,True),(1.9,False),(18,True)]:
            pixel=subprocess.check_output(['ffmpeg','-v','error','-ss',str(t),'-i',str(output),'-frames:v','1','-vf','crop=2:2:180:320','-pix_fmt','rgb24','-f','rawvideo','-'])
            self.assertEqual(pixel[2]>pixel[0],blue)
