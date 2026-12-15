"""Offline V7.7 quality-policy and journal regression; no claim of model humour."""
import json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import adaptive_rounds as r
import adaptive_planner as a
import initial_planner as i
import caption_workflow_v49 as c
import edit_job as e
import job_runner as j
from test_adaptive_planner import fixture,response
from test_initial_planner import decision

class QualityV77Tests(unittest.TestCase):
    def test_new_policy_and_legacy_preserved(self):
        self.assertIn('No emoji quota', e.V74_PROMPT)
        self.assertNotIn('No emoji quota', e.PROMPT)
        self.assertIn('At least three', e.PROMPT)
        self.assertNotIn('User feedback favored the existing humour', e.PROMPT)
        self.assertEqual(c.emoji_count(['text','nah 😭','💀','text 🙏','plain']),3)
    def test_vetted_emoji_reserves_no_regeneration(self):
        from test_edit_job import EditValidationTests
        fixture=EditValidationTests();fixture.setUp();pool=fixture.d['decisions'][0]['caption_pool']
        pool['pool'][:5]=['Plain choice '+str(n) for n in range(5)]
        pool['pool'][0]+=' 😭'
        old=c.validate(pool)['captions'];self.assertEqual(c.emoji_count(old),1)
        pool['emoji_reserves']=[dict(index=n,reason='Model vetted reserve') for n in (5,6,7)]
        new=c.validate(pool)['captions'];self.assertEqual(c.emoji_count(new),3);self.assertEqual(new[:3],old[:3]);self.assertEqual(new[3:], [pool['pool'][6],pool['pool'][5]])
        self.assertEqual(c.validate(pool)['captions'],new)
    def test_reuse_admissions_and_reconsider_only_deferred(self):
        m,l,_=fixture(5)
        # Deliberately interleave review and defer rows in global output.
        rows=[decision(n,l['events'][n],n in (0,2,4)) for n in range(5)]
        base=j.plan_pages(m,l,100,assessment=rows,reuse_admission=True)
        self.assertEqual(base['deferred'],[2,4,1,3]); processed=[];requests=[]
        def process(records):
            processed[:]=[x['chosen']['event_index'] for x in records];return len(processed)
        def feedback(root,b,records):
            return dict(schema=1,base_sha256=a.fingerprint(b),outcomes=[dict(id=x['chosen']['event_index'],outcome='reject',reason='Synthetic result') for x in records])
        def model(s,mod,parts,prompt,**kw):
            doc=json.loads(parts[0]['text']);requests.append(doc['expected_ids']);self.assertEqual(prompt,a.FEEDBACK_PROMPT_V77+a.policy.SELECTION)
            self.assertEqual([x['id'] for x in doc['footage_review']],[2,4]);return response(doc)
        with tempfile.TemporaryDirectory() as d,patch.object(r,'extended_feedback',side_effect=feedback):
            root=Path(d);summary={};b=j.RequestBudget(root/'requests',2,5,model)
            r.run(root,m,l,base,None,'mock',b,300,summary,process,lambda s:None,j.Pause,initial_assessment=rows)
            self.assertEqual(processed,[2,4]);self.assertEqual(requests,[[1,3]]);self.assertEqual(b.used,1)
            self.assertTrue(summary['adaptive_complete']);self.assertEqual(summary['adaptive_seconds_committed'],184)
            b=j.RequestBudget(root/'requests',2,5,lambda *a,**k:self.fail('No repeated screening'))
            r.run(root,m,l,base,None,'mock',b,300,summary,process,lambda s:None,j.Pause,initial_assessment=rows)
            self.assertEqual(b.used,0);self.assertEqual(processed,[2,4])
    def test_reuse_saved_admission_without_screening_when_budget_filled(self):
        m,l,_=fixture(4);rows=[decision(n,x) for n,x in enumerate(l['events'])]
        base=j.plan_pages(m,l,100,assessment=rows,reuse_admission=True)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);summary={};b=j.RequestBudget(root/'requests',1,4,lambda *a,**k:self.fail('No screening needed'))
            r.run(root,m,l,base,None,'mock',b,100,summary,lambda rows:len(rows),lambda s:None,j.Pause,initial_assessment=rows)
            self.assertEqual(summary['adaptive_selected'],1);self.assertEqual(summary['adaptive_over_budget'],2);self.assertEqual(b.used,0)
            r.run(root,m,l,base,None,'mock',b,300,summary,lambda rows:len(rows),lambda s:None,j.Pause,initial_assessment=rows)
            self.assertEqual(summary['adaptive_selected'],3);self.assertTrue(summary['adaptive_complete']);self.assertEqual(b.used,0)
    def test_legacy_initial_receipt_recovery(self):
        m,l,_=fixture(3);rows=[decision(n,x) for n,x in enumerate(l['events'])]
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);b=j.RequestBudget(root/'requests',1,1,lambda *a,**k:json.dumps({'decisions':rows}))
            with self.assertRaises(OSError):
                b.editorial(None,'mock',i.content_for(m,l),i.V76_PROMPT,lambda raw:(_ for _ in ()).throw(OSError('simulated commit lock')))
            b=j.RequestBudget(root/'requests',1,1,lambda *a,**k:self.fail('No second model call'))
            self.assertEqual(i.assess(root,m,l,None,'mock',b),rows);self.assertEqual(b.used,0)
