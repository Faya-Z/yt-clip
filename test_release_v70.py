"""Release-gate tests. No network or new AI requests; mock editorial decisions.
The real replay/footage fixture is optional and intentionally not in Git.
"""
import hashlib,json,os,shutil,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
import candidate_rank as rank
import edit_job as edit
import job_runner as j
import pipeline as p

class ReleaseTests(unittest.TestCase):
    def test_rank_permutation(self):
        self.assertEqual(rank.validate({'order':[2,0,1]},3),[2,0,1])
        for invalid in ({'order':[0,0,2]},{'order':[True,0,2]},{'order':[0,1]},{'order':[0,1,2],'extra':1}):
            with self.assertRaises(ValueError):rank.validate(invalid,3)
    def test_rank_not_earliest(self):
        m=dict(video_id='abcdefghijk',duration=5000);m['package_id']=p.cr.digest(m)
        l=dict(video_id=m['video_id'],package_id=m['package_id'],review_complete=True,events=[dict(start=20+i*100,end=40+i*100,event_time=30+i*100,priority='high') for i in range(6)]);l['ledger_id']=p.cr.digest(l)
        plan=j.plan_pages(m,l,110,order=[5,4,0,1,2,3]);self.assertEqual([r['event_index'] for r in plan['chosen']],[5,4]);self.assertEqual(len(plan['deferred']),4)
    def test_receipt_recovery_after_journal_write_failure(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);parts=[dict(type='input_text',text='fixture')];calls=[];real=j.write
            def fake(*a,usage_observer):
                calls.append(1);usage_observer(dict(input_tokens=10,output_tokens=5,total_tokens=15));return 'answer'
            def failure(path,value):
                if Path(path).parent==root and value.get('status')=='received':raise PermissionError('simulated journal lock')
                real(path,value)
            b=j.RequestBudget(root,1,1,fake)
            with patch.object(j,'write',side_effect=failure),self.assertRaises(PermissionError):b.editorial(None,'mock',parts,'prompt',lambda raw:self.fail('not committed'))
            self.assertEqual(j.read(root/'000001.json')['status'],'submitted');self.assertTrue(b.recoverable)
            b=j.RequestBudget(root,1,1,lambda *a,**kw:self.fail('No duplicate call'));self.assertEqual(b.remaining,0)
            seen=[];b.editorial(None,'mock',parts,'prompt',seen.append);self.assertEqual(seen,['answer']);self.assertEqual(b.summary()['reported_tokens']['total_tokens'],15);self.assertEqual(calls,[1]);self.assertFalse(b.recoverable)
    def test_unrelated_pending_never_dispatches(self):
        with tempfile.TemporaryDirectory() as d:
            b=j.RequestBudget(Path(d),3,3,lambda *a,**kw:'answer');parts=[dict(type='input_text',text='fixture')]
            with self.assertRaises(OSError):b.editorial(None,'mock',parts,'old',lambda raw:(_ for _ in ()).throw(OSError('disk')))
            with self.assertRaises(j.Pause):b.editorial(None,'mock',parts,'new',lambda raw:None)
            self.assertEqual(b.used,1)
    def test_edit_compact_envelope(self):
        m=dict(video_id='abcdefghijk',plan_sha256='a'*64);e=dict(name='section_01',items=[dict(clip_id='c0000')],source_start=0,source_end=30,frames=[])
        raw=json.dumps({'decisions':[dict(clip_id='c0000',outcome='reject',reason='Fixture only')]});doc=edit.decode(raw,m,e);self.assertEqual(edit.validate(m,e,doc)[1][0]['clip_id'],'c0000')
        wrong=dict(doc,plan_sha256='b'*64)
        with self.assertRaises(ValueError):edit.validate(m,e,edit.decode(json.dumps(wrong),m,e))

class ActualReplayRelease(unittest.TestCase):
    def test_shenzhen_full_pipeline(self):
        base=os.environ.get('STREAMCUT_RELEASE_JOB');foot=os.environ.get('STREAMCUT_RELEASE_FOOTAGE');feedback=os.environ.get('STREAMCUT_RELEASE_FEEDBACK')
        if not all((base,foot,feedback)):self.skipTest('Set real saved job, footage and feedback fixtures')
        base=Path(base);source=base/'source.zip';known={c['clip_id']:c for c in j.read(feedback)['cuts']};archive=Path(foot)
        with tempfile.TemporaryDirectory() as td,zipfile.ZipFile(archive) as z:
            root=Path(td);vid=j.archive_info(source)['video_id'];shutil.copyfile(source,root/'source.zip');shutil.copytree(base/'discovery',root/'discovery',ignore=shutil.ignore_patterns('responses','partial_v69','active_discovery_v68.json','active_discovery_v69.json'))
            _,m,_=p.job_scope(root/'discovery');report=json.loads(z.read('footage.json'));events={};old_by_time={}
            for sec in report['sections']:
                c=sec['clips'][0];t=(c['start']+c['end'])/2;b=next(b for b in m['blocks'] if b['core'][0]<=t<b['core'][1]);a=max(c['start'],b['context'][0]);end=min(c['end'],b['context'][1]);refs=[['frame',i] for i in b['frame_ids'] if a-10<=m['frames'][i][0]<=end+10]
                self.assertTrue(refs);events[b['id']]=dict(start=a,end=end,event_time=t,premise='Fixture: historically reviewed clip',payoff_to_check='Fixture: use saved reference boundaries',evidence=refs[:2],priority='high');old_by_time[t]=(sec,c,known[c['clip_id']])
            actual_call=j.call;used=[];rendered=[]
            def mock(s,model,parts,prompt,**kw):
                x=json.loads(parts[0]['text']);kw['usage_observer']({'total_tokens':100});
                if 'blocks' in x:
                    used.append('discovery');return json.dumps({'decisions':[dict(block_id=b['id'],outcome='needs_media' if b['id'] in events else 'reject',reason='Offline fixture only',events=[events[b['id']]] if b['id'] in events else []) for b in x['blocks']]})
                if 'candidates' in x:
                    used.append('ranking');return json.dumps({'order':list(reversed(range(len(x['candidates']))))})
                used.append('editing');e=json.loads(parts[1]['text']);rows=[]
                for item in e['items']:
                    _,_,ref=min(old_by_time.values(),key=lambda v:abs((v[1]['start']+v[1]['end'])/2-(item['start']+item['end'])/2));a,b=ref['start'],ref['end'];self.assertTrue(e['source_start']<=a<b<=e['source_end']);refs=[f['id'] for f in e['frames'] if a<=f['time']<=b];self.assertTrue(refs)
                    pool=ref['proposed_captions']+[f'Offline filler option {i} (not selected)' for i in range(15)];rows.append(dict(clip_id=item['clip_id'],outcome='propose',reason='Offline reference fixture, not autonomous editorial judgement',title='Reference clip '+ref['clip_id'],event_anchor='Historically reviewed reference event',start=a,hook=a,payoff=(a+b)/2,end=b,frame_refs=refs,caption_pool=dict(pool=pool,selected=[dict(index=i,reason='Saved reference caption') for i in range(5)])))
                return json.dumps({'decisions':rows})
            def adapter(args):
                if Path(args[0]).name!='media_collect_v46.py':return actual_call(args)
                # Offline transport adapter: real unchanged media, exact matching
                # source interval and fresh plan identity. No video is fabricated.
                plan=j.read(args[args.index('--plan')+1]);out=Path(args[args.index('--output')+1])/vid;out.mkdir(parents=True);dest=out/f'StreamCut_Footage_{vid}.zip';new=dict(report,plan_sha256=j.fingerprint(plan),sections=[])
                with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED,compresslevel=1) as zz:
                    for i,c in enumerate(sorted(plan['items'],key=lambda c:c['start']),1):
                        group=dict(a=max(0,c['start']-15),b=min(plan['duration'],c['end']+15),items=[c])
                        old=next(sec for sec in report['sections'] if sec['source_start']<=group['a']+.001 and sec['source_end']>=group['b']-.001);name=f'section_{i:02}';sec=dict(old,name=name,clips=[dict(clip_id=c['clip_id'],start=c['start'],end=c['end']) for c in group['items']]);new['sections'].append(sec);zz.writestr(name+'.mp4',z.read(old['name']+'.mp4'));zz.writestr(name+'.json',z.read(old['name']+'.json'))
                    zz.writestr('footage.json',json.dumps(new))
                return 0
            with patch.object(j,'call',side_effect=adapter),patch.object(j.cloud,'http',side_effect=AssertionError('No network')):
                budget=j.RequestBudget(root/'requests',100,100,mock);result=j.run(root,vid,budget,None,'mock',max_seconds=540)
                self.assertEqual(result['status'],'previews_ready');self.assertEqual(result['previews'],6);self.assertEqual(used.count('ranking'),1);self.assertEqual(result['discovery']['reviewed_blocks'],271)
                for path in root.glob('page_*/previews/manifest.json'):
                    for c in j.read(path)['clips']:
                        self.assertEqual(len(c['captions']),5);self.assertTrue(c['media']['audio']);rendered.append(c)
                self.assertEqual(len(rendered),6);self.assertEqual((root/'Review.html').read_text().count('<video'),6)
                b=j.RequestBudget(root/'requests',1,100,lambda *a,**kw:self.fail('No duplicate model call'))
                with patch.object(j,'call',side_effect=AssertionError('No duplicate media step')),patch.object(j.render,'prepare',side_effect=AssertionError('No duplicate render')):self.assertEqual(j.run(root,vid,b,None,'mock',max_seconds=540)['previews'],6)
                self.assertEqual(b.used,0)

if __name__=='__main__':unittest.main()
