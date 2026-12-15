"""V7.2 offline admission/continuation tests. All editorial choices are fixtures."""
import hashlib,json,random,subprocess,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
import adaptive_planner as a
import initial_planner as init
import job_runner as j
import pipeline as p
from test_adaptive_planner import fixture,response


def decision(i,event,review=True):
    row=dict(id=i,outcome='review' if review else 'defer',reason='Synthetic test only')
    if review:row.update(start=event['start'],end=event['end'])
    return row


class InitialTests(unittest.TestCase):
    def test_adaptive_count_and_rank(self):
        m,l,_=fixture(12);events=l['events'];all_rows=[decision(i,events[i],i in (11,2,4)) for i in [11,2,4,*[i for i in range(12) if i not in (11,2,4)]]]
        q=j.plan_pages(m,l,600,assessment=all_rows)
        self.assertEqual([r['event_index'] for r in q['chosen']],[11,2,4]);self.assertEqual(q['conservative_seconds'],276);self.assertEqual(len(q['deferred']),9)
        q=j.plan_pages(m,l,600,assessment=[decision(i,e,False) for i,e in enumerate(events)])
        self.assertEqual(q['conservative_seconds'],0);self.assertFalse(q['pages']);self.assertEqual(len(q['deferred']),12)
        q=j.plan_pages(m,l,600,assessment=[decision(i,e) for i,e in enumerate(events)])
        self.assertEqual(len(q['chosen']),6);self.assertLessEqual(q['conservative_seconds'],600)
        q=j.plan_pages(m,l,1500,assessment=[decision(i,e) for i,e in enumerate(events)])
        self.assertEqual(len(q['chosen']),12);self.assertEqual(len(q['pages']),3) # 540s max page
    def test_shared_handles_and_distinct_nearby_moments(self):
        m,l,_=fixture(2);l['events'][0].update(start=100,end=110,event_time=104);l['events'][1].update(start=114,end=124,event_time=118)
        l['ledger_id']=p.cr.digest({k:v for k,v in l.items() if k!='ledger_id'})
        rows=[decision(i,e) for i,e in enumerate(l['events'])];q=j.plan_pages(m,l,60,assessment=rows)
        self.assertEqual(len(q['chosen']),2);self.assertEqual(q['conservative_seconds'],58);self.assertEqual(len(q['pages']),1)
        self.assertEqual(len(j.plan_pages(m,l,60,order=[0,1])['chosen']),1)
    def test_randomized_charge_never_exceeds_ceiling(self):
        rng=random.Random(12)
        for _ in range(150):
            m,l,_=fixture(25)
            for e in l['events']:
                start=rng.randrange(0,4900);width=rng.randrange(8,91);e.update(start=start,end=start+width,event_time=start+width/2)
            l['ledger_id']=p.cr.digest({k:v for k,v in l.items() if k!='ledger_id'});cap=rng.randrange(60,1000)
            rows=[decision(i,e,rng.random()<.7) for i,e in enumerate(l['events'])];rng.shuffle(rows);q=j.plan_pages(m,l,cap,assessment=rows)
            self.assertLessEqual(q['conservative_seconds'],cap+.001);self.assertEqual(a.eligible(l,q),q['deferred'])
            self.assertAlmostEqual(sum(init.page_charge(pg['items'],m['duration']) for pg in q['pages']),q['conservative_seconds'],places=3)
            for pg in q['pages']:self.assertLessEqual(len(pg['items']),6);self.assertLessEqual(init.page_charge(pg['items'],m['duration']),540)
    def test_empty_and_invalid_response(self):
        m,l,_=fixture(0)
        with tempfile.TemporaryDirectory() as d:
            b=j.RequestBudget(Path(d)/'requests',1,1,lambda *args,**kw:self.fail('No candidates, no request'))
            self.assertEqual(init.assess(d,m,l,None,'mock',b),[]);self.assertEqual(b.used,0)
        m,l,_=fixture(2);rows=[decision(i,e) for i,e in enumerate(l['events'])]
        for bad in (rows[:1],rows+[rows[0]],[dict(rows[0],id=True),rows[1]],[dict(rows[0],start=0),rows[1]],[dict(rows[0],reason=''),rows[1]]):
            with self.assertRaises(ValueError):init.validate({'decisions':bad},l)
    def test_combined_one_request_and_receipt_recovery(self):
        m,l,_=fixture(4);rows=[decision(i,l['events'][i],i==2) for i in [2,0,3,1]];calls=[]
        def model(*args,**kw):calls.append(1);return json.dumps({'decisions':rows})
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);b=j.RequestBudget(root/'requests',1,1,model);real=j.cloud.atomic_json
            def fail(path,value):
                if Path(path).name=='initial_assessment.json':raise OSError('Synthetic disk failure')
                real(path,value)
            with patch.object(j.cloud,'atomic_json',side_effect=fail),self.assertRaises(OSError):init.assess(root,m,l,None,'mock',b)
            self.assertTrue(b.recoverable);self.assertFalse((root/'initial_assessment.json').exists())
            b=j.RequestBudget(root/'requests',1,1,lambda *args,**kw:self.fail('No duplicate request'))
            self.assertEqual(init.assess(root,m,l,None,'mock',b),rows);self.assertEqual(b.used,0);self.assertFalse(b.recoverable)
            self.assertEqual(init.assess(root,m,l,None,'mock',b),rows);self.assertEqual(calls,[1])
            with self.assertRaises(ValueError):init.assess(root,m,l,None,'other',b)
    @patch.object(init,'SMALL_LIMIT',40)
    def test_large_set_rank_and_resume(self):
        m,l,_=fixture(41);calls=[]
        def model(s,mod,parts,prompt,**kw):
            doc=json.loads(parts[0]['text'])
            if 'expected_ids' not in doc:calls.append('rank');return json.dumps({'order':list(reversed(range(41)))})
            calls.append(doc['expected_ids']);return response(doc)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);b=j.RequestBudget(root/'requests',2,4,model)
            with self.assertRaises(j.Pause):init.assess(root,m,l,None,'mock',b)
            b=j.RequestBudget(root/'requests',2,4,model);rows=init.assess(root,m,l,None,'mock',b)
            self.assertEqual([r['id'] for r in rows],list(reversed(range(41))));self.assertEqual(calls[0],'rank');self.assertEqual([len(x) for x in calls[1:]],[20,20,1]);self.assertEqual(b.used,2)
            self.assertEqual(init.assess(root,m,l,None,'mock',b),rows)
    def test_feedback_bound_to_exact_request(self):
        m,l,base=fixture(5);context=dict(schema=1,base_sha256=a.fingerprint(base),outcomes=[dict(id=base['chosen'][0]['event_index'],outcome='reject',reason='Fixture, ordinary dialogue')]);calls=[]
        def model(s,mod,parts,prompt,**kw):
            doc=json.loads(parts[0]['text']);self.assertEqual(doc['footage_review'],context['outcomes']);self.assertEqual(prompt,a.FEEDBACK_PROMPT+a.policy.SELECTION);calls.append(1);return response(doc)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);b=j.RequestBudget(root/'requests',1,1,model);rows=a.screening(root,m,l,base,None,'mock',b,feedback=context)
            self.assertEqual(a.screening(root,m,l,base,None,'mock',b,feedback=context),rows);self.assertEqual(calls,[1]);self.assertEqual(b.used,1)
            with self.assertRaises(ValueError):a.screening(root,m,l,base,None,'mock',b,feedback=dict(context,outcomes=[]))


class AdaptiveIntegration(unittest.TestCase):
    def test_short_recording_with_feedback_and_resume(self):
        # Actual decoded synthetic video/audio; all model decisions are mocked.
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);vid='abcdefghijk';sig=root/f'StreamCut_Signals_{vid}.zip';bundle=root/'replay.zip';local=root/'source.mp4';job=root/'job';job.mkdir()
            words=[[20.,22.,'First setup.',None],[28.,30.,'First payoff.',None],[78.,80.,'Second setup.',None],[88.,90.,'Second payoff.',None]]
            saved=dict(version=2,id=vid,title='Synthetic test only',duration=120.,read_at=0,heat=[[0,120,.5]],chat={},words=words,caption='synthetic',warnings=[],chapters=[])
            with zipfile.ZipFile(sig,'w') as z:z.writestr('signals.json',json.dumps(saved));z.writestr('diagnostics.json',json.dumps(dict(video_id=vid,status='success')))
            with zipfile.ZipFile(bundle,'w') as z:
                z.writestr('replay.json',json.dumps(dict(schema=1,video_id=vid,duration=120.,status='partial',media_downloaded=False,inputs={'signals':dict(file=sig.name,size=sig.stat().st_size,sha256=hashlib.sha256(sig.read_bytes()).hexdigest(),usable=True,status='success')})));z.write(sig,sig.name)
            subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i','testsrc2=size=320x180:rate=24','-f','lavfi','-i','sine=frequency=440:sample_rate=44100','-t','120','-c:v','libx264','-threads','2','-preset','ultrafast','-c:a','aac',str(local)],check=True,timeout=90)
            calls=[]
            def model(s,mod,parts,prompt,**kw):
                x=json.loads(parts[0]['text'])
                if 'blocks' in x:
                    calls.append('discovery');rows=[]
                    for b in x['blocks']:
                        es=[]
                        for t in (28,88):
                            if b['core'][0]<=t<b['core'][1]:es.append(dict(start=t-10,end=t+6,event_time=t,premise=f'Synthetic event {t}',payoff_to_check=f'Synthetic payoff {t}',evidence=[['primary',b['line_ids']['primary'][0]]],priority='high'))
                        rows.append(dict(block_id=b['id'],outcome='needs_media' if es else 'reject',reason='Synthetic test only',events=es))
                    return json.dumps({'decisions':rows})
                if 'expected_ids' in x:
                    calls.append('feedback');self.assertEqual(x['footage_review'][0]['outcome'],'proposed');self.assertEqual(len(x['footage_review']),1)
                    return response(x,{c['id']:(c['start'],c['end']) for c in x['candidates']})
                if 'candidates' in x:
                    calls.append('initial');rows=[]
                    for c in x['candidates']:
                        rows.append(decision(c['id'],c,c['event_time']==28))
                    return json.dumps({'decisions':rows})
                calls.append('edit');e=json.loads(parts[1]['text']);rows=[]
                for it in e['items']:
                    a0,b0=it['start']-2,it['end']+3;refs=[f['id'] for f in e['frames'] if a0<=f['time']<=b0]
                    rows.append(dict(clip_id=it['clip_id'],outcome='propose',reason='Synthetic test only',title='Synthetic example',event_anchor='Fixture only, no real editorial judgement',start=a0,hook=a0,payoff=b0-3,end=b0,frame_refs=refs,caption_pool=dict(pool=[f'Synthetic test option {i} 😭' for i in range(20)],selected=[dict(index=i,reason='Fixture only') for i in range(5)])))
                return json.dumps({'decisions':rows})
            def run(limit,**kwargs):
                b=j.RequestBudget(job/'requests',limit,10,model)
                return j.run(job,vid,b,None,'mock',bundle=bundle,local=local,max_seconds=120,**kwargs)
            with patch.object(j.cloud,'http',side_effect=AssertionError('No network')):
                out=run(1,adaptive_initial=True);self.assertEqual(out['status'],'paused');self.assertFalse((job/'page_001').exists())
                out=run(1);self.assertEqual(out['status'],'paused');self.assertEqual(out['initial_screened'],1);self.assertFalse((job/'page_001').exists())
                out=run(1);self.assertEqual(out['status'],'previews_ready_with_deferred_leads');self.assertEqual(out['previews'],1);self.assertEqual(out['planned_footage_seconds'],48)
                prior=(job/'media_pages.json').read_bytes();preview=(job/'page_001/previews/manifest.json').read_bytes()
                out=run(2,adaptive_seconds=60);self.assertEqual(out['status'],'previews_ready');self.assertEqual(out['previews'],2);self.assertEqual(out['feedback_events'],1)
                self.assertEqual(calls,['discovery','initial','edit','feedback','edit']);self.assertEqual((job/'media_pages.json').read_bytes(),prior);self.assertEqual((job/'page_001/previews/manifest.json').read_bytes(),preview)
                with patch.object(j,'call',side_effect=AssertionError('No duplicate media')),patch.object(j.render,'prepare',side_effect=AssertionError('No duplicate render')):
                    out=run(1,adaptive_seconds=60);self.assertEqual(out['previews'],2);self.assertEqual(out['requests']['run_attempts'],0)
                self.assertEqual(len(calls),5)

if __name__=='__main__':unittest.main()
