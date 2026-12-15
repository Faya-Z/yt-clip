"""User-calibration wiring, receipt compatibility and real-evidence regressions.
Mocks test contracts and recovery, not entertainment quality or model humour.
"""
from pathlib import Path
import hashlib,json,os,tempfile,unittest
from unittest.mock import patch
import editorial_policy_v79 as policy
import caption_workflow_v49 as captions
import edit_job as edit
import editorial_batch_v78 as batch
import initial_planner as initial
import adaptive_planner as adaptive
import candidate_rank as rank
import discovery_v69 as discovery
import screening_evidence_v79 as evidence
import job_runner as job
import pipeline as p
from test_adaptive_planner import fixture,response
from test_editorial_v78 import make_evidence,answer
import test_edit_job

class PolicyTests(unittest.TestCase):
    def test_all_user_examples_and_selection_rules(self):
        self.assertEqual((len(policy.APPROVED),len(policy.REJECTED),len(policy.RATINGS)),(13,18,9))
        self.assertEqual([r for _,r in policy.RATINGS].count('Good'),3)
        for prompt in (edit.PROMPT,batch.PROMPT):
            for line in policy.APPROVED+policy.REJECTED:self.assertIn(line,prompt)
            self.assertIn('NOT viewer comments',prompt);self.assertNotIn('write a reaction from a viewer',prompt)
        for prompt in (edit.PROMPT,batch.PROMPT,initial.V79_PROMPT,initial.V79_VISUAL_PROMPT,rank.PROMPT,discovery.PROMPT):
            self.assertIn(policy.SELECTION,prompt)
        self.assertIn('Mid is below the final threshold',policy.SELECTION)
    def test_previous_prompts_exact_hashes(self):
        expected={'edit':'90920db8b5b84041ca3a451f0a1e08ab7322c4bc94fbd9205dfb840433e0fde1','group':'a018c9ec2015364fff780399a50411dbd3647ab6c8a1e7821467567d8b7a977c','rank':'8a255033b280878c1fbca8d40b7d84a50a55e713f808f41fe8c042eca409bcf3','discovery':'665b94a5e3b3391c1011d324bef86f52c1e6ab80a5965925a9ef872720ef4886','initial':'1133898cd0dab74fa86bff0986a354c6bc165f34169ca40459cfde58f4bd8fd5','visual':'cb5f1d914998774bf5d341d6773789b6fd4da80ed1f5321a68fa9d5ce577a662','adaptive':'a75d999b0a9752201298073a615b034aa287a67fe5cc14c66dddeb6c63a35f47','feedback':'f13d6edd7ee7526e87a4e76f12c2bc3d5120d6ae238f01516d768d0b6bfe2d96','reconsider':'38ccd536c258e31fa53c6eb146fcedab705193fb7da8fc6ca4a144f309d52430'}
        vals={'edit':edit.V78_PROMPT,'group':batch.V78_PROMPT,'rank':rank.V78_PROMPT,'discovery':discovery.V78_PROMPT,'initial':initial.V78_PROMPT,'visual':initial.V78_VISUAL_PROMPT,'adaptive':adaptive.PROMPT,'feedback':adaptive.FEEDBACK_PROMPT,'reconsider':adaptive.FEEDBACK_PROMPT_V77}
        self.assertEqual(expected,{k:hashlib.sha256(v.encode()).hexdigest() for k,v in vals.items()})
    def test_censorship_and_audit_only_on_new_proposal(self):
        self.assertEqual(policy.censor('FUCKED shit fucking Scunthorpe f*ck'), 'F*CKED sh*t f*cking Scunthorpe f*ck')
        t=test_edit_job.EditValidationTests();t.setUp();pool=t.d['decisions'][0]['caption_pool'];pool['pool'][:5]=[policy.APPROVED[11],policy.REJECTED[0],'Distinct test headline 😭','Test title with no emoji','Other test choice 💀']
        original=json.dumps(t.d,ensure_ascii=False)
        old,_=edit.validate(t.m,t.ev,t.d);new=edit.decode(original,t.m,t.ev,v79=True);cuts,_=edit.validate(t.m,t.ev,new)
        self.assertIn('fucked',old[0]['captions'][0]);self.assertIn('f*cked',cuts[0]['captions'][0]);self.assertNotIn('headline_audit',old[0]);self.assertEqual(cuts[0]['headline_audit']['emoji_options'],4)
        self.assertIn({'flag':'exact_rejected_example','index':1},cuts[0]['headline_audit']['flags']);self.assertEqual(json.dumps(t.d,ensure_ascii=False),original)
        self.assertEqual(new['decisions'][0]['caption_pool']['pool'][0],policy.APPROVED[11])
    def test_v79_missing_emoji_flag_does_not_make_another_request(self):
        t=test_edit_job.EditValidationTests();t.setUp();pool=t.d['decisions'][0]['caption_pool'];pool['pool'][:5]=[f'Plain test option {i}' for i in range(5)]
        result=captions.validate(pool,v79=True);self.assertEqual(len(result['captions']),5);self.assertIn({'flag':'insufficient_emoji_options'},result['flags'])
    def test_vetted_reserve_replaces_exact_rejected_example(self):
        t=test_edit_job.EditValidationTests();t.setUp();pool=t.d['decisions'][0]['caption_pool'];pool['pool'][1]=policy.REJECTED[0];pool['pool'][5]='An actually distinct vetted headline 😭';pool['emoji_reserves']=[dict(index=5,reason='Vetted alternative')]
        checked=captions.validate(pool,v79=True);self.assertEqual(checked['captions'][1],pool['pool'][5]);self.assertNotIn(policy.REJECTED[0],checked['captions']);self.assertEqual(captions.validate(pool)['captions'][1],policy.REJECTED[0])
    def test_grouped_v78_pending_recovered_without_new_policy(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);ed=root/'edit';make_evidence(ed);self.assertTrue(batch.enable(ed));m,rows,doc=batch.scope(ed);names=doc['groups'][0];parts=batch.group_parts(ed,m,rows,names)
            b=job.RequestBudget(root/'requests',1,1,lambda *a,**k:answer(parts))
            with self.assertRaises(OSError):b.editorial(None,'mock',parts,batch.V78_PROMPT,lambda raw:(_ for _ in ()).throw(OSError('simulated lock')))
            b=job.RequestBudget(root/'requests',1,1,lambda *a,**k:self.fail('Unexpected provider request'));self.assertTrue(batch.has_pending(ed,'mock',b));out=batch.review(ed,None,'mock',1,b)
            self.assertEqual(out['reviewed_sections'],2);self.assertEqual(b.used,0);self.assertFalse(b.recoverable)
            saved=edit.load(ed/'cloud_responses/section_01.json');self.assertNotIn('editorial_policy',saved['response'])
    def test_rank_v78_pending_recovered(self):
        m,l,_=fixture(3);parts=rank.content_for(m,l)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);b=job.RequestBudget(root/'requests',1,1,lambda *a,**k:'{"order":[2,1,0]}')
            with self.assertRaises(OSError):b.editorial(None,'mock',parts,rank.V78_PROMPT,lambda raw:(_ for _ in ()).throw(OSError('simulated lock')))
            b=job.RequestBudget(root/'requests',1,1,lambda *a,**k:self.fail('Unexpected provider request'));self.assertEqual(rank.order(root,m,l,None,'mock',b),[2,1,0]);self.assertEqual(b.used,0)
    def test_adaptive_v78_pending_recovered(self):
        m,l,base=fixture(4)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);ids=base['deferred'];parts=adaptive.content_for(m,l,base,ids)
            pth=root/'adaptive_screening_active.json';job.write(pth,dict(schema=1,ledger_id=l['ledger_id'],base_sha256=adaptive.fingerprint(base),model='mock',ids=ids))
            b=job.RequestBudget(root/'requests',1,1,lambda *a,**k:response(json.loads(parts[0]['text'])))
            with self.assertRaises(OSError):b.editorial(None,'mock',parts,adaptive.PROMPT,lambda raw:(_ for _ in ()).throw(OSError('simulated lock')))
            b=job.RequestBudget(root/'requests',1,1,lambda *a,**k:self.fail('Unexpected provider request'));self.assertEqual(len(adaptive.screening(root,m,l,base,None,'mock',b)),len(ids));self.assertEqual(b.used,0)

class ActualCalibrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path=os.environ.get('STREAMCUT_TEST_V79_JOB')
        if not path:raise unittest.SkipTest('Optional real V7.8 calibration job unavailable')
        cls.root=Path(path);_,cls.m,packets=p.job_scope(cls.root/'discovery');cls.ledger=p.v43.ledger(cls.m,p.pairs_for(cls.root/'discovery',cls.m,packets))
    def test_all_large_screening_batches_have_real_cues(self):
        self.assertEqual(len(self.ledger['events']),161);base=initial.all_base(self.m,self.ledger,list(range(161)))
        with tempfile.TemporaryDirectory() as d:
            for a in range(0,161,20):
                ids=list(range(a,min(a+20,161)));plain=adaptive.content_for(self.m,self.ledger,base,ids);parts=evidence.content(d,self.root,self.m,self.ledger,plain);doc=json.loads(parts[0]['text'])
                self.assertEqual(doc['expected_ids'],ids);self.assertTrue(all('timed_context' in r for r in doc['candidates']));self.assertGreater(len(parts),1)
                for row in doc['candidates']:
                    allowed={i for k,i in self.ledger['events'][row['id']]['evidence'] if k=='frame'}
                    self.assertTrue(set(row['ranking_frame_refs'])<=allowed)
                self.assertEqual(evidence.content(d,self.root,self.m,self.ledger,plain),parts)
            cache=next((Path(d)/'screening_evidence_v79').glob('*.json'));rec=job.read(cache);rec['parts'][0]['text']+='tampered';job.write(cache,rec)
            ids=rec['ids'];plain=adaptive.content_for(self.m,self.ledger,base,ids)
            with self.assertRaisesRegex(ValueError,'Saved screening evidence differs'):evidence.content(d,self.root,self.m,self.ledger,plain)
    def test_real_screening_visual_receipt_recovery(self):
        base=initial.all_base(self.m,self.ledger,list(range(161)));ids=list(range(20))
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);plain=adaptive.content_for(self.m,self.ledger,base,ids);parts=evidence.content(root,self.root,self.m,self.ledger,plain);prompt=adaptive.PROMPT+policy.SELECTION+evidence.INSTRUCTIONS
            job.write(root/'adaptive_screening_active.json',dict(schema=1,ledger_id=self.ledger['ledger_id'],base_sha256=adaptive.fingerprint(base),model='mock',scope=ids,ids=ids))
            b=job.RequestBudget(root/'requests',1,1,lambda *a,**k:response(json.loads(parts[0]['text'])))
            with self.assertRaises(OSError):b.editorial(None,'mock',parts,prompt,lambda raw:(_ for _ in ()).throw(OSError('simulated lock')))
            b=job.RequestBudget(root/'requests',1,1,lambda *a,**k:self.fail('Unexpected provider request'));rows=adaptive.screening(root,self.m,self.ledger,base,None,'mock',b,only_ids=ids,source_root=self.root);self.assertEqual(len(rows),20);self.assertEqual(b.used,0)
    def test_actual_old_decisions_unchanged(self):
        count=0
        for page in sorted(self.root.glob('page_*/editing')):
            path=page/'Proposed_Edits.json';before=path.read_bytes();count+=edit.finish(page)['proposed_clips'];self.assertEqual(path.read_bytes(),before)
        self.assertEqual(count,9)

if __name__=='__main__':unittest.main()
