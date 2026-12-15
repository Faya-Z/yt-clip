"""Staged screening with durable feedback, cap and resume checks."""
import tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
import adaptive_rounds as r
import adaptive_planner as a
import job_runner as j
from test_adaptive_planner import fixture,response

class RoundTests(unittest.TestCase):
    @patch.object(r,'GROUP',2)
    def test_outcome_between_groups_and_resume(self):
        m,l,b=fixture(6);ids=b['deferred'];calls=[];processed=[]
        def feedback(root,base,records):
            return dict(schema=1,base_sha256=a.fingerprint(base),outcomes=[dict(id=rec['chosen']['event_index'],outcome='reject',reason='Synthetic result') for rec in records])
        def model(s,mod,parts,prompt,**kw):
            x=json.loads(parts[0]['text']);calls.append((x['expected_ids'],x['footage_review']))
            i=x['expected_ids'][0];e=l['events'][i];return response(x,{i:(e['event_time']-5,e['event_time']+5)})
        def process(records):
            for rec in records:
                i=rec['chosen']['event_index']
                if i not in processed:processed.append(i)
            return len(processed)
        with tempfile.TemporaryDirectory() as d, patch.object(r,'extended_feedback',side_effect=feedback):
            root=Path(d);summary={};budget=j.RequestBudget(root/'requests',1,8,model)
            with self.assertRaises(j.Pause):r.run(root,m,l,b,None,'mock',budget,200,summary,process,lambda s:None,j.Pause)
            self.assertEqual(summary['adaptive_unassessed'],3);self.assertEqual(processed,[])
            budget=j.RequestBudget(root/'requests',5,8,model)
            r.run(root,m,l,b,None,'mock',budget,200,summary,process,lambda s:None,j.Pause)
            self.assertEqual([c[0] for c in calls],[ids[:2],ids[2:4],ids[4:]])
            self.assertEqual(calls[0][1],[]);self.assertEqual([x['id'] for x in calls[1][1]],[ids[0]])
            self.assertEqual([x['id'] for x in calls[2][1]],[ids[0],ids[2]])
            self.assertEqual(summary['adaptive_unassessed'],0);self.assertTrue(summary['adaptive_complete']);self.assertEqual(summary['adaptive_seconds_committed'],126)
            budget=j.RequestBudget(root/'requests',1,8,lambda *a,**k:self.fail('Repeated request'))
            r.run(root,m,l,b,None,'mock',budget,200,summary,process,lambda s:None,j.Pause);self.assertEqual(budget.used,0)
    @patch.object(r,'GROUP',2)
    def test_cap_leaves_unscreened(self):
        m,l,b=fixture(6);ids=b['deferred']
        def model(s,mod,parts,prompt,**kw):
            x=json.loads(parts[0]['text']);i=x['expected_ids'][0];e=l['events'][i];return response(x,{i:(e['event_time']-5,e['event_time']+5)})
        with tempfile.TemporaryDirectory() as d, patch.object(r,'extended_feedback',return_value=dict(schema=1,base_sha256=a.fingerprint(b),outcomes=[])):
            root=Path(d);summary={};budget=j.RequestBudget(root/'requests',5,10,model)
            r.run(root,m,l,b,None,'mock',budget,60,summary,lambda records:len(records),lambda s:None,j.Pause)
            # 18s remain, enough to screen but not to admit another 42s candidate.
            self.assertEqual(summary['adaptive_seconds_committed'],42);self.assertEqual(summary['adaptive_over_budget'],2);self.assertFalse(summary['adaptive_complete'])
            budget=j.RequestBudget(root/'requests',5,10,lambda *a,**k:self.fail('Repeated screening'))
            r.run(root,m,l,b,None,'mock',budget,150,summary,lambda records:len(records),lambda s:None,j.Pause)
            self.assertEqual(summary['adaptive_seconds_committed'],126);self.assertTrue(summary['adaptive_complete'])
