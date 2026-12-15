import io,json,os,tempfile,time,unittest,shutil
from pathlib import Path
from unittest.mock import patch
import job_runner as j
import pipeline as p
import cloud_editor as c

class BudgetTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.content=[{'type':'input_text','text':'synthetic'}]
    def tearDown(self):self.tmp.cleanup()
    def mock(self,*args,usage_observer):
        usage_observer(dict(input_tokens=10,output_tokens=5,total_tokens=15,ignored='x'));return 'answer'
    def test_limits_resume_and_usage(self):
        b=j.RequestBudget(self.root,1,2,self.mock);self.assertEqual(b(None,'test',self.content,'test'),'answer');self.assertEqual(b.remaining,0)
        with self.assertRaises(j.Pause):b(None,'test',self.content,'test')
        b=j.RequestBudget(self.root,2,2,self.mock);self.assertEqual(b.remaining,1);b(None,'test',self.content,'test');self.assertEqual(b.summary()['reported_tokens']['total_tokens'],30);self.assertEqual(b.remaining,0)
    def test_failure_counted(self):
        def fail(*args,**kw):raise c.CloudError('Provider HTTP 429')
        b=j.RequestBudget(self.root,1,2,fail)
        with self.assertRaises(c.CloudError):b(None,'test',self.content,'test')
        self.assertEqual(j.read(self.root/'000001.json')['status'],'failed');self.assertEqual(j.RequestBudget(self.root,3,2).remaining,1)
    def test_journal_does_not_store_content(self):
        b=j.RequestBudget(self.root,1,1,self.mock);b(None,'test',[{'type':'input_text','text':'PRIVATE_EVIDENCE'}],'PRIVATE_PROMPT');self.assertNotIn('PRIVATE',(self.root/'000001.json').read_text())
    def test_lock(self):
        with j.locked(self.root):
            with self.assertRaises(j.Pause):
                with j.locked(self.root):pass
        with j.locked(self.root):pass

class SessionLockTests(unittest.TestCase):
    def test_exclusive_cloud_session(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(p,'STATE_DIR',Path(d)),patch.object(c,'sign_in',return_value='mock') as signin,patch.object(c,'end_session',return_value=True) as end:
                with j.cloud_session() as s:
                    self.assertEqual(s,'mock')
                    with self.assertRaises(j.Pause):
                        with j.cloud_session():pass
                signin.assert_called_once();end.assert_called_once_with('mock')

class ModelTests(unittest.TestCase):
    def test_default(self):
        class S:
            def models(self):return [{'slug':'gpt-6.3-astra','display_name':'GPT-6.3 Astra'},{'slug':'x','display_name':'GPT-6.2'}]
        self.assertEqual(j.model_for(S()),'gpt-6.3-astra')
        with self.assertRaises(j.Pause):j.model_for(S(),'unavailable')
    def test_no_downgrade(self):
        class S:
            def models(self):return [{'slug':'x','display_name':'GPT-6.2'}]
        with self.assertRaises(j.Pause):j.model_for(S())
    def test_refresh(self):
        s=c.Session('oaiapp_test','user','','old','refresh',c.REQUIRED,time.time()-1)
        with patch.object(c,'json_request',return_value=dict(access_token='new',refresh_token='new_refresh',expires_in=3600,token_type='Bearer')) as f:
            self.assertEqual(s.access(),'new');self.assertEqual(s._refresh,'new_refresh');self.assertEqual(f.call_args.kwargs['form']['grant_type'],'refresh_token');self.assertNotIn('scope',f.call_args.kwargs['form']);self.assertEqual(s.access(),'new');self.assertEqual(f.call_count,1)
    def test_refresh_missing_scope_stops(self):
        s=c.Session('oaiapp_test','user','','old','refresh',c.REQUIRED,time.time()-1)
        with patch.object(c,'json_request',return_value=dict(access_token='new',expires_in=3600,token_type='Bearer',scope='openid')):
            with self.assertRaises(c.CloudError):s.access()
        self.assertIsNone(s._access)
    def test_usage_observer(self):
        ev=[{'type':'response.output_text.delta','delta':'blue'},{'type':'response.completed','response':{'status':'completed','usage':{'total_tokens':15,'input_tokens':10,'output_tokens':5,'other':'x'}}}];obs=[]
        self.assertEqual(c.read_sse(io.BytesIO(''.join('data: '+json.dumps(e)+'\n\n' for e in ev).encode()),obs.append),'blue');self.assertEqual(obs,[{'total_tokens':15,'input_tokens':10,'output_tokens':5}])

class PlanningTests(unittest.TestCase):
    def inputs(self,count,duration=5000):
        m=dict(video_id='abcdefghijk',duration=duration);m['package_id']=p.cr.digest(m)
        l=dict(video_id=m['video_id'],package_id=m['package_id'],review_complete=True,events=[dict(start=20+i*100,end=40+i*100,event_time=30+i*100,priority='high') for i in range(count)]);l['ledger_id']=p.cr.digest(l);return m,l
    def test_no_six_clip_quota(self):
        m,l=self.inputs(13);r=j.plan_pages(m,l,1000);self.assertEqual([len(x['items']) for x in r['pages']],[6,6,1]);self.assertEqual(len(r['chosen']),13);self.assertEqual(len({i['clip_id'] for x in r['pages'] for i in x['items']}),13)
    def test_budget_deferrals(self):
        m,l=self.inputs(5);r=j.plan_pages(m,l,110);self.assertEqual(len(r['chosen']),2);self.assertEqual(len(r['deferred']),3);self.assertLessEqual(r['conservative_seconds'],110)
    def test_zero(self):
        m,l=self.inputs(0);self.assertEqual(j.plan_pages(m,l,60)['pages'],[])
    def test_incomplete(self):
        m,l=self.inputs(1);l['review_complete']=False;l['ledger_id']=p.cr.digest({k:v for k,v in l.items() if k!='ledger_id'})
        with self.assertRaises(ValueError):j.plan_pages(m,l,60)
    def test_no_repeat_media_request(self):
        m,l=self.inputs(1);plan=j.plan_pages(m,l,60)['pages'][0]
        with tempfile.TemporaryDirectory() as d:
            with patch.object(j,'call',return_value=1) as f:
                with self.assertRaises(j.Pause):j.collect_page(Path(d),plan)
                with self.assertRaises(j.Pause):j.collect_page(Path(d),plan)
                self.assertEqual(f.call_count,1)

class SavedDataTests(unittest.TestCase):
    def test_full_queue_pause_resume(self):
        src=os.environ.get('STREAMCUT_TEST_REPLAY')
        if not src:self.skipTest('Set saved test replay')
        def mock(s,model,parts,prompt,**kw):
            packet=json.loads(parts[0]['text']);return json.dumps(dict(schema=2,batch_id=packet['batch_id'],video_id=packet['video_id'],decisions=[dict(block_id=b['id'],outcome='reject',reason='Synthetic test only, no editorial claim',events=[]) for b in packet['blocks']]))
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);vid=j.archive_info(src)['video_id'];job=j.prepare_source(root,vid,Path(src));n=p.progress(job)['total_batches']
            b=j.RequestBudget(root/'requests',2,100,mock);a=j.run(root,vid,b,None,'mock',bundle=Path(src));self.assertEqual(a['status'],'paused');self.assertGreaterEqual(a['discovery']['reviewed_batches'],2);self.assertLessEqual(a['discovery']['reviewed_batches'],6)
            b=j.RequestBudget(root/'requests',100,100,mock);a=j.run(root,vid,b,None,'mock',bundle=Path(src));self.assertEqual(a['status'],'no_media_candidates');self.assertLessEqual(a['requests']['job_attempts'],n);self.assertTrue(a['discovery']['review_complete']);self.assertFalse((root/'page_001').exists())
    def test_real_footage_reuse(self):
        src=os.environ.get('STREAMCUT_TEST_FOOTAGE');plan=os.environ.get('STREAMCUT_TEST_PLAN');dec=os.environ.get('STREAMCUT_TEST_DECISIONS')
        if not(src and plan and dec):self.skipTest('Set saved test footage, plan and decisions')
        src=Path(src);plan=j.read(plan);dec=j.read(dec)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);page=root/'page_001';folder=page/'collection'/plan['video_id'];folder.mkdir(parents=True);f=folder/f'StreamCut_Footage_{plan["video_id"]}.zip';shutil.copyfile(src,f)
            with patch.object(j,'call',side_effect=AssertionError('No network needed')):self.assertEqual(j.collect_page(page,plan),f)
            manifest=j.preview_page(page,dec,f);expected=[c['clip_id'] for c in dec['cuts']];self.assertTrue(expected);self.assertEqual([c['clip_id'] for c in j.read(manifest)['clips']],expected)
            with patch.object(j.render,'prepare',side_effect=AssertionError('No render needed')):self.assertEqual(j.preview_page(page,dec,f),manifest)
            j.review_html(root,{'status':'previews_ready'});self.assertEqual((root/'Review.html').read_text().count('<video'),len(expected))
if __name__=='__main__':unittest.main()
