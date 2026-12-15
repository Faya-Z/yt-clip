"""Adaptive continuation regression tests. Mock editorial calls; no live network."""
import json,os,shutil,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
import adaptive_planner as a
import job_runner as j
import pipeline as p


def fixture(n=5):
    m=dict(video_id='abcdefghijk',duration=5000);m['package_id']=p.cr.digest(m)
    ledger=dict(video_id=m['video_id'],package_id=m['package_id'],review_complete=True,events=[dict(start=100+i*100,end=160+i*100,event_time=130+i*100,priority='high',premise='Fixture only',payoff_to_check='Fixture only',evidence=[]) for i in range(n)]);ledger['ledger_id']=p.cr.digest(ledger)
    base=j.plan_pages(m,ledger,100,order=list(range(n)))
    return m,ledger,base


def response(doc,selected=None,omit=()):
    selected=selected or {};return json.dumps({'decisions':[dict(id=i,outcome='review',reason='Synthetic fixture only',start=selected[i][0],end=selected[i][1]) if i in selected else dict(id=i,outcome='defer',reason='Synthetic fixture only') for i in doc['expected_ids'] if i not in omit]})


class PlannerTests(unittest.TestCase):
    def test_no_quota_and_cap_extension(self):
        m,l,b=fixture();ids=b['deferred'];self.assertEqual(len(b['chosen']),1)
        rows=[dict(id=i,outcome='review',reason='Synthetic fixture only',start=l['events'][i]['event_time']-5,end=l['events'][i]['event_time']+5) for i in ids]
        first=a.next_record(m,l,b,rows,[],60);self.assertEqual(first['charge'],42);self.assertEqual(first['page'],2)
        self.assertIsNone(a.next_record(m,l,b,rows,[first],60))
        second=a.next_record(m,l,b,rows,[first],100);self.assertEqual(second['page'],3);self.assertNotEqual(first['chosen']['event_index'],second['chosen']['event_index'])
        self.assertEqual(a.state(m,l,b,rows,[first,second],100)['seconds'],84)
        with self.assertRaises(ValueError):a.state(m,l,b,rows,[first,second],60)
        rejected=[dict(id=i,outcome='defer',reason='Synthetic fixture only') for i in ids]
        self.assertIsNone(a.next_record(m,l,b,rejected,[],600));self.assertEqual(len(a.state(m,l,b,rejected,[],600)['screened']),len(ids))
    def test_bounds_and_missing_or_duplicate(self):
        m,l,b=fixture();ids=b['deferred'];rows=[dict(id=i,outcome='defer',reason='Synthetic fixture only') for i in ids]
        for bad in [rows[:-1],rows+[rows[0]],rows+[dict(rows[0],id=999)], [dict(id=ids[0],outcome='review',reason='Synthetic fixture only',start=0,end=90)]+rows[1:]]:
            with self.assertRaises(ValueError):a.validate({'decisions':bad},l,b)
    def test_append_only_plan_tamper_and_collision(self):
        m,l,b=fixture();rows=[dict(id=i,outcome='review',reason='Synthetic fixture only',start=l['events'][i]['event_time']-5,end=l['events'][i]['event_time']+5) for i in b['deferred']]
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp);first=a.save_next(r,m,l,b,rows,[],60);self.assertEqual(a.load_records(r,m,l,b,rows,200),[first]);file=r/'adaptive_pages/page_002.json';old=file.read_bytes()
            (r/'page_003').mkdir()
            with self.assertRaises(ValueError):a.save_next(r,m,l,b,rows,[first],200)
            self.assertEqual(file.read_bytes(),old)
            j.write(file,dict(first,charge=1))
            with self.assertRaises(ValueError):a.load_records(r,m,l,b,rows,200)
    def test_partial_screening_repairs_only_missing(self):
        m,l,b=fixture(25);seen=[];missing=b['deferred'][3]
        def first(s,model,parts,prompt,**kw):
            doc=json.loads(parts[0]['text']);seen.extend(doc['expected_ids']);return response(doc,omit=[missing])
        def repair(s,model,parts,prompt,**kw):
            doc=json.loads(parts[0]['text']);seen.extend(doc['expected_ids']);return response(doc)
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp);budget=j.RequestBudget(r/'requests',1,10,first)
            with self.assertRaises(j.EditorialRejected):a.screening(r,m,l,b,None,'mock',budget)
            self.assertEqual(len(j.read(r/'adaptive_screening_partial.json')['decisions']),19);self.assertEqual(len(seen),20)
            budget=j.RequestBudget(r/'requests',2,10,repair);rows=a.screening(r,m,l,b,None,'mock',budget)
            self.assertEqual(len(rows),24);self.assertEqual(seen.count(missing),2);self.assertTrue(all(seen.count(i)==1 for i in b['deferred'] if i!=missing));self.assertEqual(budget.used,1)
            budget=j.RequestBudget(r/'requests',1,10,lambda *args,**kw:self.fail('No repeated screening'))
            self.assertEqual(a.screening(r,m,l,b,None,'mock',budget),rows);self.assertEqual(budget.used,0)
    def test_screening_recovery_after_journal_failure(self):
        m,l,b=fixture();calls=[];real=j.write
        def mock(s,model,parts,prompt,**kw):calls.append(1);return response(json.loads(parts[0]['text']))
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp);budget=j.RequestBudget(r/'requests',1,1,mock)
            def fail(path,value):
                if Path(path).parent==r/'requests' and value.get('status')=='received':raise PermissionError('Synthetic lock')
                real(path,value)
            with patch.object(j,'write',side_effect=fail),self.assertRaises(PermissionError):a.screening(r,m,l,b,None,'mock',budget)
            budget=j.RequestBudget(r/'requests',1,1,lambda *args,**kw:self.fail('No repeated request'))
            self.assertEqual(len(a.screening(r,m,l,b,None,'mock',budget)),len(b['deferred']));self.assertEqual(calls,[1]);self.assertEqual(budget.used,0)


class ActualJobContinuation(unittest.TestCase):
    def test_real_completed_job_adds_reference_clips_without_repeating_discovery(self):
        src=os.environ.get('STREAMCUT_COMPLETED_JOB');foot=os.environ.get('STREAMCUT_RELEASE_FOOTAGE');feedback=os.environ.get('STREAMCUT_RELEASE_FEEDBACK')
        if not all((src,foot,feedback)):self.skipTest('Set completed job, reference footage and feedback fixtures')
        actual=Path(src);known={c['clip_id']:c for c in j.read(feedback)['cuts']}
        with tempfile.TemporaryDirectory() as td,zipfile.ZipFile(foot) as z:
            root=Path(td)/'job';shutil.copytree(actual,root);base=j.read(root/'media_pages.json');vid=base['video_id'];model=j.read(root/'settings.json')['model'];report=json.loads(z.read('footage.json'));used=[];media=[];actual_call=j.call
            # Derive selected intervals from local fixtures, not hard-coded user
            # decisions or video details embedded in the public repository.
            _,manifest,packets=p.job_scope(root/'discovery');ledger=p.v43.ledger(manifest,p.pairs_for(root/'discovery',manifest,packets));selected={};covered=set()
            for i in base['deferred']:
                e=ledger['events'][i]
                for sec in report['sections']:
                    clip=sec['clips'][0];ref=known[clip['clip_id']];start=max(clip['start'],e['start']);end=min(clip['end'],e['end'])
                    if clip['clip_id'] not in covered and start<=e['event_time']<end and end-start>=8 and start<=ref['start'] and ref['end']<=end:
                        selected[i]=(start,end);covered.add(clip['clip_id']);break
            self.assertEqual(len(selected),4)
            protected=[root/'media_pages.json' ,root/'candidate_ranking.json',*list((root/'discovery/responses').glob('*.json')),*list((root/'page_001/previews').glob('*'))];hashes={f:j.p.digest(f) for f in protected if f.is_file()}
            def adapter(args):
                if Path(args[0]).name!='media_collect_v46.py':return actual_call(args)
                plan=j.read(args[args.index('--plan')+1]);c=plan['items'][0];media.append((c['start'],c['end']));out=Path(args[args.index('--output')+1])/vid;out.mkdir(parents=True);dest=out/f'StreamCut_Footage_{vid}.zip'
                old=next(sec for sec in report['sections'] if sec['source_start']<=c['start']-15+.001 and sec['source_end']>=c['end']+15-.001);name='section_01';sec=dict(old,name=name,clips=[dict(clip_id=c['clip_id'],start=c['start'],end=c['end'])]);new=dict(report,plan_sha256=j.fingerprint(plan),sections=[sec])
                with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED,compresslevel=1) as zz:
                    zz.writestr(name+'.mp4',z.read(old['name']+'.mp4'));zz.writestr(name+'.json',z.read(old['name']+'.json'));zz.writestr('footage.json',json.dumps(new))
                return 0
            def mock(session,mod,parts,prompt,**kw):
                doc=json.loads(parts[0]['text']);kw['usage_observer']({'total_tokens':100})
                if 'expected_ids' in doc:used.append('screening');return response(doc,selected)
                used.append('editing');e=json.loads(parts[1]['text']);item=e['items'][0];sec=next(s for s in report['sections'] if s['source_start']<=item['start']-15+.001 and s['source_end']>=item['end']+15-.001);ref=known[sec['clips'][0]['clip_id']];start,end=ref['start'],ref['end'];refs=[f['id'] for f in e['frames'] if start<=f['time']<=end];pool=ref['proposed_captions']+[f'Unselected synthetic fixture {i}' for i in range(15)]
                return json.dumps({'decisions':[dict(clip_id=item['clip_id'],outcome='propose',reason='Synthetic reference fixture',title='Reference clip '+ref['clip_id'],event_anchor='Previously reviewed event',start=start,hook=start,payoff=(start+end)/2,end=end,frame_refs=refs,caption_pool=dict(pool=pool,selected=[dict(index=i,reason='Reference fixture') for i in range(5)]))]})
            with patch.object(j,'call',side_effect=adapter),patch.object(j.cloud,'http',side_effect=AssertionError('No live network')):
                b=j.RequestBudget(root/'requests',4,100,mock);first=j.run(root,vid,b,None,model,max_seconds=240,adaptive_seconds=150);self.assertEqual(first['status'],'paused');self.assertEqual(first['previews'],2);self.assertEqual(used,['screening']*4);self.assertEqual(media,[])
                b=j.RequestBudget(root/'requests',2,100,mock);second=j.run(root,vid,b,None,model,max_seconds=240,adaptive_seconds=150);self.assertEqual(second['previews'],4);self.assertEqual(second['adaptive_selected'],2);self.assertEqual(second['adaptive_over_budget'],2);self.assertEqual(len(media),2)
                b=j.RequestBudget(root/'requests',4,100,mock);third=j.run(root,vid,b,None,model,max_seconds=240,adaptive_seconds=360);self.assertEqual(third['previews'],6);self.assertTrue(third['adaptive_complete']);self.assertEqual(third['adaptive_selected'],4);self.assertEqual(len(media),4);self.assertEqual(used,['screening']*4+['editing']*4)
                b=j.RequestBudget(root/'requests',1,100,lambda *args,**kw:self.fail('No repeated provider request'))
                with patch.object(j,'call',side_effect=AssertionError('No repeated media')),patch.object(j.render,'prepare',side_effect=AssertionError('No repeated render')):self.assertEqual(j.run(root,vid,b,None,model,max_seconds=240,adaptive_seconds=360)['previews'],6)
                self.assertEqual(b.used,0);self.assertTrue(all(j.p.digest(f)==h for f,h in hashes.items()))
                for mf in root.glob('page_*/previews/manifest.json'):
                    for clip in j.read(mf)['clips']:self.assertTrue(clip['media']['audio']);self.assertEqual(len(clip['captions']),5)

if __name__=='__main__':unittest.main()
