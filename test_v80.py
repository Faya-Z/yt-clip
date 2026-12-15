"""V8 offline acceptance checks; no live editorial or account calls."""
import hashlib,json,shutil,subprocess,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch
import edit_job as e
import editorial_batch_v78 as group
import edit_ranges_v80 as ranges
import presentation_v80 as v3
import caption_calibration_v80 as calibration
import feedback_v80 as feedback
import review_v73 as review
import review_hd as hd
import test_edit_job as fixtures
import test_review_v75 as reviewfixtures
from test_web_app import write_json,VID,HOST,TOKEN,AUTH

class Contracts(unittest.TestCase):
    def test_old_prompt_receipts_frozen(self):
        self.assertEqual(hashlib.sha256(e.V79_PROMPT.encode()).hexdigest(),'f1c585c7a4a2b856451dfe67392314e78bd9c2e6e35187fdbd1f47e407794f37')
        self.assertEqual(hashlib.sha256(group.PROMPT.encode()).hexdigest(),'db489c1d887f2d732fb32338944222220c0a3409c547247dac1335b003f7bb3a')
        self.assertIn('stranded house cat',e.V80_PROMPT)
        self.assertIn('cheating on Ronaldo with Ronaldo',e.V80_PROMPT)
    def test_duration_and_legacy(self):
        t=fixtures.EditValidationTests();t.setUp();d=t.d['decisions'][0];self.assertEqual(len(e.validate(t.m,t.ev,t.d)[0]),1)
        t.d['editorial_policy']='v80';self.assertEqual(e.validate(t.m,t.ev,t.d)[0],[])
        d['end']=21;self.assertEqual(len(e.validate(t.m,t.ev,t.d)[0]),1)
        t.ev['source_end']=105;d['end']=101;self.assertEqual(len(e.validate(t.m,t.ev,t.d)[0]),1)
        d['end']=102
        with self.assertRaises(ValueError):e.validate(t.m,t.ev,t.d)
    def test_skips_protect_anchors(self):
        d=dict(start=0,end=30,hook=2,payoff=20,boundary_review=dict(essential_start=1,reaction_end=25),internal_skips=[dict(start=8,end=10,reason='Unnecessary pause',frame_refs=[8])]);frames={i:i for i in range(31)}
        self.assertEqual(len(ranges.model_skips(d,frames)),1)
        d['internal_skips'][0].update(start=19,end=21,frame_refs=[20]);self.assertEqual(ranges.model_skips(d,frames),[])
        d['internal_skips'][0].update(start=8,end=10,frame_refs=[22]);self.assertEqual(ranges.model_skips(d,frames),[])
    def test_subtitle_groups_and_remap(self):
        data=dict(timing='source',cues=[dict(start_ms=0,end_ms=1500,text='>> You going to take that?'),dict(start_ms=2100,end_ms=2600,text='[music]'),dict(start_ms=3000,end_ms=3500,text='oh my god I did it'),dict(start_ms=3800,end_ms=4600,text='that hurt'),dict(start_ms=5000,end_ms=5500,text='wait what')]);out=v3.subtitle_groups(data)
        self.assertEqual(' '.join(c['text'] for c in out['cues']),'You going to take that? oh my god I did it that hurt wait what')
        self.assertEqual({c['colour'] for c in out['cues']},{'FFDF00','79F04F','FF6262','62C6FF'})
        new=ranges.remap(out,0,6000,[dict(start_ms=1800,end_ms=2800)]);self.assertEqual(new['cues'][-1]['start_ms'],4000)
    def test_geometry_and_advisory_crop(self):
        g=v3.geometry(360,640,1280,720);self.assertTrue(g['subtitle_below']);self.assertTrue(g['headline_above']);self.assertGreater(g['subtitle_y'],g['video_y']+g['video_height'])
        self.assertFalse(v3.geometry(360,640,720,1280)['subtitle_below']);crop=v3.geometry(360,640,1280,720,{'x':35,'y':50});self.assertFalse(crop['subtitle_below']);self.assertIn('crop=',v3.video_filter(crop))
        c=dict(clip_id='c0000',sha256='a'*64,start=13,end=37,framing=dict(advisory=True,mode='crop',x=35,y=50),editorial_version='v80');data=dict(start_ms=13000,end_ms=37000,status='approved',caption='Test headline',overlay=True,placement='auto',size=58,style='v3')
        self.assertEqual(review.valid_choice(c,data)['crop_focus'],{'x':35,'y':50})
        self.assertNotIn('crop_focus',review.valid_choice(c,data|{'end_ms':38000},{'start_ms':10000,'end_ms':40000}));self.assertNotIn('crop_focus',review.valid_choice(c,data|{'frame_mode':'fit'}))

class Review(unittest.TestCase):
    setUpClass=classmethod(reviewfixtures.ReviewFeatures.setUpClass.__func__)
    tearDownClass=classmethod(reviewfixtures.ReviewFeatures.tearDownClass.__func__)
    setUp=reviewfixtures.ReviewFeatures.setUp
    payload=reviewfixtures.ReviewFeatures.payload
    def test_v3_render_and_subtitles(self):
        review.prepare(self.job,'page_001','c0000');data=self.payload(style='v3',placement='auto',subtitles='primary',subtitle_size=94,skips=[dict(start_ms=16000,end_ms=18000)])
        stage=review.presentation_preview(self.job,'page_001','c0000',data);self.assertTrue(stage['image'].startswith('data:image/png;base64,'));self.assertTrue(stage['layout']['subtitle_below']);self.assertEqual(stage['cues'][0]['text'],'Test words')
        review.save(self.job,'page_001','c0000',data);result=review.render_local(self.job,'page_001','c0000');self.assertTrue(result['media']['audio']);self.assertAlmostEqual(result['media']['duration'],10,delta=.25);self.assertEqual(result['presentation']['skips'],data['skips']);self.assertEqual(review.render_local(self.job,'page_001','c0000'),result)
    def test_feedback_and_stable_future_calibration(self):
        import web_app as web
        from fastapi.testclient import TestClient
        controller=web.Controller(self.root);labels=['unknown','usable','not_usable','unknown','unknown'];payload=dict(quality='Excellent',labels=labels,timing='Slightly early end',notes='PRIVATE COMMENT NOT PROMPT')
        try:
            with TestClient(web.create_app(controller,HOST,TOKEN),base_url='http://'+HOST) as client:
                prefix=f'/api/jobs/{VID}/review/page_001/c0000';self.assertEqual(client.post(prefix+'/feedback',json=payload).status_code,403)
                response=client.post(prefix+'/feedback',json=payload,headers=AUTH);self.assertEqual(response.status_code,200,response.text);self.assertEqual(response.json()['labels'],labels)
                self.assertEqual(client.post(prefix+'/feedback',json=payload|{'labels':['usable']},headers=AUTH).status_code,400)
                self.assertEqual(client.get('/api/jobs/'+VID+'/feedback',headers=AUTH).json()['feedback'][0]['labels'],labels)
                f,_,c=review.lookup(self.job,'page_001','c0000');self.assertIsNone(review.state(f,c)['review'])
            future=self.job.parent/'zyxwvutsrqp'/'page_001'/'editing';future.mkdir(parents=True,exist_ok=True);first=calibration.suffix(future,create=True)
            self.assertIn('Caption 1',first);self.assertIn('Caption 2',first);self.assertNotIn('Caption 0',first);self.assertNotIn('PRIVATE COMMENT',first)
            feedback.save(self.job,'page_001','c0000',payload|{'labels':['usable','not_usable','unknown','unknown','unknown']});self.assertEqual(calibration.suffix(future,create=True),first)
        finally:controller.close()
    def test_v3_hd_local_and_reuse(self):
        original=self.root/'original_v80_hd.mp4'
        subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','testsrc2=size=1280x720:rate=12','-f','lavfi','-i','sine=frequency=440','-t','30','-c:v','libx264','-threads','2','-preset','ultrafast','-c:a','aac','-y',str(original)],check=True,timeout=45)
        write_json(self.job/'settings.json',{'local_sha256':review.batch.sha(original)});review.prepare(self.job,'page_001','c0000');review.save(self.job,'page_001','c0000',self.payload(start_ms=12000,end_ms=16000,placement='auto',style='v3',subtitles='primary',subtitle_size=94,skips=[dict(start_ms=14000,end_ms=15000)]))
        manifest=self.page/'previews/manifest.json';old=manifest.read_bytes();m=review.read(manifest);m['source_duration']=30;write_json(manifest,m)
        try:
            result=hd.render(self.job,'page_001','c0000',720,192,consent=True,local=original);self.assertEqual(result['media']['width'],720);self.assertEqual(result['media']['height'],1280);self.assertTrue(result['media']['audio']);self.assertAlmostEqual(result['media']['duration'],3,delta=.25);self.assertEqual(hd.available(self.job,'page_001','c0000',720)[1],result)
        finally:manifest.write_bytes(old);(self.job/'settings.json').unlink(missing_ok=True)

if __name__=='__main__':unittest.main()
