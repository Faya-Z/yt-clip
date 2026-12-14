import unittest, tempfile,os,json,shutil
from pathlib import Path
import edit_job as e
import cloud_editor as c

class EditValidationTests(unittest.TestCase):
    def setUp(self):
        self.m=dict(video_id='abcdefghijk',plan_sha256='a'*64)
        self.ev=dict(name='section_01',items=[{'clip_id':'c001'}],source_start=0,source_end=30,frames=[{'id':0,'time':2},{'id':1,'time':15}])
        anchor='A clear visible payoff in the sample.'
        pool=dict(schema=1,clip_id='c001',event_anchor=anchor,pool=[f'Different test caption {i} 😭' for i in range(20)],selected=[dict(index=i,reason='Synthetic test reason') for i in range(5)],editorial_review='proposed')
        self.d=dict(schema=1,video_id=self.m['video_id'],plan_sha256=self.m['plan_sha256'],section='section_01',decisions=[dict(clip_id='c001',outcome='propose',reason='Synthetic validation example',title='Test event',event_anchor=anchor,start=1,hook=2,payoff=15,end=20,frame_refs=[0,1],caption_pool=pool)])
    def test_valid(self):
        cuts,rej=e.validate(self.m,self.ev,self.d);self.assertEqual(len(cuts),1);self.assertEqual(cuts[0]['edit_approval'],'pending');self.assertEqual(cuts[0]['moment_rating_source'],'model_proposal_not_user_rating');self.assertEqual(len(cuts[0]['captions']),5);self.assertFalse(rej)
    def test_all_emoji_allowed(self):
        cuts,_=e.validate(self.m,self.ev,self.d);self.assertTrue(all('😭' in x for x in cuts[0]['captions']))
    def test_framing_advisory(self):
        self.ev['frames']=[{'id':i,'time':i} for i in range(21)]
        self.d['decisions'][0]['framing']=dict(mode='crop',x=35,y=50,reason='Subjects fit in the narrow area',frame_refs=[1,6,11,16,20])
        cuts,_=e.validate(self.m,self.ev,self.d);self.assertEqual(cuts[0]['framing']['x'],35);self.assertTrue(cuts[0]['framing']['advisory'])
        self.d['decisions'][0]['framing']['frame_refs']=[1,20]
        cuts,_=e.validate(self.m,self.ev,self.d);self.assertNotIn('framing',cuts[0])
    def test_missing_payoff(self):
        self.d['decisions'][0]['payoff']=29
        with self.assertRaises(ValueError):e.validate(self.m,self.ev,self.d)
    def test_bad_frame(self):
        self.d['decisions'][0]['frame_refs']=[99]
        with self.assertRaises(ValueError):e.validate(self.m,self.ev,self.d)
    def test_duplicate_captions(self):
        self.d['decisions'][0]['caption_pool']['pool'][1]=self.d['decisions'][0]['caption_pool']['pool'][0]
        with self.assertRaises(ValueError):e.validate(self.m,self.ev,self.d)
    def test_reject(self):
        self.d['decisions']=[dict(clip_id='c001',outcome='reject',reason='Synthetic example only')]
        cuts,reject=e.validate(self.m,self.ev,self.d);self.assertFalse(cuts);self.assertEqual(len(reject),1)
    def test_incomplete(self):
        self.d['decisions']=[]
        with self.assertRaises(ValueError):e.validate(self.m,self.ev,self.d)

class ActualFootageEvidenceTests(unittest.TestCase):
    def test_resume_and_reject_all(self):
        source=os.environ.get('STREAMCUT_TEST_EDIT')
        if not source:self.skipTest('Set STREAMCUT_TEST_EDIT to actual prepared edit evidence')
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'edit';shutil.copytree(source,path,ignore=shutil.ignore_patterns('cloud_responses','Proposed_Edits.json'))
            def fake(s,model,parts,prompt):
                id=json.loads(parts[0]['text']);ev=json.loads(parts[1]['text']);self.assertTrue(any(x['type']=='input_image' for x in parts))
                return json.dumps(dict(schema=1,**id,section=ev['name'],decisions=[dict(clip_id=i['clip_id'],outcome='insufficient_evidence',reason='Synthetic state test, no editorial claim') for i in ev['items']]))
            a=e.review(path,None,'mock',1,request=fake);self.assertEqual(a['reviewed_sections'],1);self.assertEqual(a['status'],'partial')
            a=e.review(path,None,'mock',6,request=fake);self.assertEqual(a['reviewed_sections'],6);self.assertEqual(a['proposed_clips'],0);self.assertEqual(e.load(path/'Proposed_Edits.json')['cuts'],[])
if __name__=='__main__':unittest.main()
