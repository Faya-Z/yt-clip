"""Regression tests: structural correctness, not simulated humour ratings."""
import hashlib,json,os,shutil,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import cloud_editor as cloud
import edit_job as edit
import editorial_batch_v78 as batch
import initial_planner as initial
import ranking_visual_v78 as visual
import pipeline as pipeline
import job_runner as j
from test_adaptive_planner import fixture
from test_initial_planner import decision


def make_evidence(root,n=3):
    root.mkdir(parents=True);rows=[]
    for i in range(n):
        name=f'section_{i+1:02}';sub=root/name;sub.mkdir();image=sub/'frames_01.jpg';Image.new('RGB',(64,32),(i*50,30,20)).save(image)
        start=i*100;cid=f'c{i:04}'
        ev=dict(name=name,source_start=start,source_end=start+32,items=[dict(clip_id=cid,start=start+3,end=start+25)],frames=[dict(id=0,time=start+4),dict(id=1,time=start+12)],images=[image.name])
        f=sub/'evidence.json';cloud.atomic_json(f,ev);rows.append(dict(name=name,frames=2,sheets=1,items=[cid],evidence=hashlib.sha256(f.read_bytes()).hexdigest()))
    cloud.atomic_json(root/'manifest.json',dict(schema=1,video_id='abcdefghijk',plan_sha256='a'*64,status='complete',sections=rows))


def answer(parts,*,bad=False):
    ident=json.loads(parts[0]['text']);sections=[]
    for part in parts[1:]:
        if part['type']!='input_text':continue
        e=json.loads(part['text']);rows=[]
        for item in e['items']:
            a=item['start'];cid=item['clip_id']
            if e['name']=='section_02':
                rows.append(dict(clip_id=cid,outcome='reject',reason='Synthetic ordinary interaction'))
            else:
                rows.append(dict(clip_id=cid,outcome='propose',reason='Synthetic test only',title='Synthetic event',event_anchor='Fixture only',start=a,hook=a+1,payoff=a+9,end=item['end'],frame_refs=[0,1],caption_pool=dict(pool=[f'Synthetic caption {i} 😭' for i in range(20)],selected=[dict(index=i,reason='Fixture only') for i in range(5)])))
        sections.append(dict(section=e['name'],decisions=rows))
    assert ident['expected_sections']==[s['section'] for s in sections]
    if bad:sections[-1]['decisions'][0]['clip_id']='c9999'
    return json.dumps(dict(sections=sections))

class GroupTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.ed=self.root/'editing';make_evidence(self.ed);self.calls=[]
    def model(self,s,model,parts,prompt,**kw):
        self.assertEqual(prompt,batch.V80_PROMPT);self.calls.append(json.loads(parts[0]['text'])['expected_sections']);return answer(parts)
    def budget(self,limit=3,fn=None,total=3):return j.RequestBudget(self.root/'requests',limit,total,fn or self.model)
    def test_budget_and_resume(self):
        self.assertTrue(batch.enable(self.ed));b=self.budget(1);a=batch.review(self.ed,None,'mock',1,b);self.assertEqual((a['reviewed_sections'],a['proposed_clips']),(2,1));self.assertEqual(b.used,1)
        b=self.budget(1);a=batch.review(self.ed,None,'mock',1,b);self.assertEqual((a['reviewed_sections'],a['proposed_clips']),(3,2));self.assertEqual(self.calls,[['section_01','section_02'],['section_03']]);self.assertEqual(b.used,1)
        b=self.budget(1,lambda *a,**k:self.fail('No new request'));self.assertEqual(batch.review(self.ed,None,'mock',1,b),a);self.assertEqual(b.used,0)
    def test_group_error_no_partial_commit(self):
        batch.enable(self.ed);b=self.budget(1,lambda s,m,p,pr,**kw:answer(p,bad=True));
        with self.assertRaises(j.EditorialRejected):batch.review(self.ed,None,'mock',1,b)
        self.assertEqual(b.used,1);self.assertFalse(list((self.ed/'cloud_responses').glob('*.json')));self.assertEqual(edit.finish(self.ed,True)['reviewed_sections'],0)
    def test_recover_partial_write_at_exhausted_cap(self):
        batch.enable(self.ed);b=self.budget(1,total=1);original=cloud.atomic_json
        def flaky(path,value):
            if Path(path)==self.ed/'cloud_responses'/'section_02.json':raise OSError('simulated sharing violation')
            return original(path,value)
        with patch.object(cloud,'atomic_json',side_effect=flaky),self.assertRaises(OSError):batch.review(self.ed,None,'mock',1,b)
        self.assertEqual(b.used,1);self.assertTrue(b.recoverable);self.assertTrue((self.ed/'cloud_responses'/'section_01.json').exists())
        b=self.budget(1,lambda *a,**k:self.fail('Receipt must recover without dispatch'),total=1);self.assertEqual(b.remaining,0);self.assertTrue(batch.has_pending(self.ed,'mock',b));a=batch.review(self.ed,None,'mock',1,b);self.assertEqual(a['reviewed_sections'],2);self.assertEqual(b.used,0);self.assertFalse(b.recoverable)
    def test_no_loss_of_frame_evidence(self):
        m,rows=batch.sections(self.ed);doc=batch.plan(self.ed,m,rows)
        for names in doc['groups']:
            p=batch.group_parts(self.ed,m,rows,names);self.assertEqual(p[1:],[part for name in names for part in edit.image_content(self.ed,rows[name])])
        with patch.object(batch,'MAX_IMAGES',1):self.assertFalse(batch.enable(self.ed));self.assertFalse((self.ed/batch.MARKER).exists())
    def test_no_upgrade_existing_single_section_receipt(self):
        m,rows=batch.sections(self.ed);ev=rows['section_01'];parts=[dict(type='input_text',text=json.dumps({'video_id':m['video_id'],'plan_sha256':m['plan_sha256']})),*edit.image_content(self.ed,ev)]
        raw=json.dumps({'decisions':[dict(clip_id='c0000',outcome='reject',reason='Synthetic legacy fixture')]});b=self.budget(1,lambda *a,**k:raw,total=1)
        with self.assertRaises(OSError):b.editorial(None,'mock',parts,edit.V77_PROMPT,lambda raw:(_ for _ in ()).throw(OSError('synthetic lock')))
        b=self.budget(1,lambda *a,**k:self.fail('No repeat'),total=1);self.assertTrue(edit.has_pending(self.ed,'mock',b));a=edit.review(self.ed,None,'mock',1,b);self.assertEqual(a['reviewed_sections'],1);self.assertEqual(b.used,0);self.assertFalse(batch.enable(self.ed))
    def test_changed_evidence_refuses_group(self):
        batch.enable(self.ed);image=self.ed/'section_02/frames_01.jpg';Image.new('RGB',(64,32),(255,255,255)).save(image)
        with self.assertRaisesRegex(ValueError,'Saved grouped editorial plan differs'):batch.scope(self.ed)

class RankingTests(unittest.TestCase):
    def test_new_packet_bound_and_old_receipts(self):
        m,l,_=fixture(4);old=initial.content_for(m,l);new=initial.content_for_v78(m,l);doc=json.loads(new[0]['text']);self.assertEqual([r['id'] for r in doc['candidates']],list(range(4)));self.assertTrue(all('timed_context' in x and 'cited_frame_times' in x for x in doc['candidates']));self.assertLessEqual(len(new[0]['text'].encode()),initial.MAX_COMBINED_BYTES)
        rows=[decision(n,e) for n,e in enumerate(l['events'])];raw=json.dumps({'decisions':rows})
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);cloud.atomic_json(root/'editorial_strategy_v78.json',dict(schema=1,strategy='bounded_section_groups'))
            for name,packet,prompt in [('old',old,initial.V77_PROMPT),('new',new,initial.V78_PROMPT)]:
                dest=root/name;dest.mkdir();cloud.atomic_json(dest/'editorial_strategy_v78.json',dict(schema=1,strategy='bounded_section_groups'))
                b=j.RequestBudget(dest/'requests',1,1,lambda *a,**k:raw)
                with self.assertRaises(OSError):b.editorial(None,'mock',packet,prompt,lambda raw:(_ for _ in ()).throw(OSError('simulated lock')))
                b=j.RequestBudget(dest/'requests',1,1,lambda *a,**k:self.fail('No repeat'));self.assertEqual(initial.assess(dest,m,l,None,'mock',b),rows);self.assertEqual(b.used,0);self.assertFalse(b.recoverable)

class ActualEvidenceTests(unittest.TestCase):
    def test_visual_ranking_cache_and_receipt(self):
        path=os.environ.get('STREAMCUT_TEST_V78_JOB')
        if not path:self.skipTest('Optional live job evidence unavailable')
        root=Path(path);_,m,packets=pipeline.job_scope(root/'discovery');ledger=pipeline.v43.ledger(m,pipeline.pairs_for(root/'discovery',m,packets))
        refs,by_id=visual.select(m,ledger);self.assertEqual(len(refs),97);self.assertEqual(sum(bool(x) for x in by_id.values()),37)
        with tempfile.TemporaryDirectory() as d:
            dest=Path(d);shutil.copytree(root/'discovery',dest/'discovery')
            cloud.atomic_json(dest/'editorial_strategy_v78.json',dict(schema=1,strategy='bounded_section_groups'))
            parts=visual.content(dest,m,ledger,initial.content_for_v78(m,ledger));self.assertEqual(len(parts)-1,5);self.assertLessEqual(len(json.dumps(parts).encode()),visual.MAX_PAYLOAD)
            self.assertEqual(parts,visual.content(dest,m,ledger,initial.content_for_v78(m,ledger)))
            rows=initial.validate({'decisions':edit.load(root/'initial_assessment.json')['decisions']},ledger);raw=json.dumps({'decisions':rows});b=j.RequestBudget(dest/'requests',1,1,lambda *a,**k:raw)
            with self.assertRaises(OSError):b.editorial(None,'mock',parts,initial.V78_VISUAL_PROMPT,lambda raw:(_ for _ in ()).throw(OSError('simulated lock')))
            b=j.RequestBudget(dest/'requests',1,1,lambda *a,**k:self.fail('No repeated visual ranking'));self.assertEqual(initial.assess(dest,m,ledger,None,'mock',b),rows);self.assertEqual(b.used,0);self.assertFalse(b.recoverable)
            cache=dest/visual.CACHE;doc=edit.load(cache);doc['parts'][1]['image_url']+='tampered';cloud.atomic_json(cache,doc)
            with self.assertRaisesRegex(ValueError,'Saved visual ranking evidence differs'):visual.content(dest,m,ledger,initial.content_for_v78(m,ledger))

    def test_live_fixture_group_and_immutable_old_results(self):
        path=os.environ.get('STREAMCUT_TEST_V78_JOB')
        if not path:self.skipTest('Optional live job evidence unavailable')
        root=Path(path);counts=[]
        for ed in sorted(root.glob('page_*/editing')):
            old=(ed/'Proposed_Edits.json').read_bytes();res=edit.finish(ed);counts.append(res['proposed_clips']);self.assertEqual(old,(ed/'Proposed_Edits.json').read_bytes())
        self.assertEqual(sum(counts),7)
        with tempfile.TemporaryDirectory() as d:
            ed=Path(d)/'editing';shutil.copytree(root/'page_001/editing',ed,ignore=shutil.ignore_patterns('cloud_responses','Proposed_Edits.json'));self.assertTrue(batch.enable(ed));m,rows,doc=batch.scope(ed);self.assertEqual(doc['groups'],[['section_01','section_02'],['section_03']]);self.assertEqual(sum(len(e['images']) for e in rows.values()),12)
            def replay_model(s,model,parts,prompt,**kw):
                names=json.loads(parts[0]['text'])['expected_sections'];return json.dumps({'sections':[dict(section=name,decisions=edit.load(root/'page_001/editing/cloud_responses'/f'{name}.json')['response']['decisions']) for name in names]})
            for names in doc['groups']:
                parts=batch.group_parts(ed,m,rows,names)
                b=j.RequestBudget(Path(d)/'requests',1,2,replay_model)
                with self.assertRaises(OSError):b.editorial(None,'mock',parts,batch.V78_PROMPT,lambda raw:(_ for _ in ()).throw(OSError('simulated lock')))
                b=j.RequestBudget(Path(d)/'requests',1,2,lambda *a,**k:self.fail('No repeated request'));res=batch.review(ed,None,'mock',1,b);self.assertEqual(b.used,0)
            self.assertEqual(res['reviewed_sections'],3);self.assertEqual(res['proposed_clips'],3);self.assertEqual(edit.load(ed/'Proposed_Edits.json'),edit.load(root/'page_001/editing/Proposed_Edits.json'))

if __name__=='__main__':unittest.main()
