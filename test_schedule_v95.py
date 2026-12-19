import contextlib
import io
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import job_runner as runner
import discovery_schedule as ds
import discovery_v69 as d
import pipeline as p


def scenario(n=64,frame_count=252,seed=7):
    duration = n*45
    words = [[i,i+.7,'sample dialogue '+str(i)] for i in range(0,duration,2)]
    saved=dict(id='abcdefghijk',duration=duration,words=words,heat=[],chat={},chapters=[])
    times=[round(i*duration/frame_count,3) for i in range(frame_count)]
    story=dict(video_id=saved['id'],duration=duration,sheets=[dict(file='s.jpg',timestamps=times)])
    m=p.v46.v44.fresh_manifest(saved,story)
    order=[b['id'] for b in m['blocks']]
    random.Random(seed).shuffle(order)
    return m,order


class Schedule(unittest.TestCase):
    def test_same_coverage(self):
        m,order=scenario()
        packets,stats=ds.schedule(m,order,p.v46.priority_batches)
        self.assertIsNotNone(stats)
        self.assertEqual(packets[0]['blocks'][0]['id'],order[0])
        self.assertEqual(sorted([b['id'] for q in packets for b in q['blocks']]),sorted(order))
        for q in packets:
            self.assertEqual(q,p.v43.packet(m,q['blocks']))
            self.assertLessEqual(len(q['blocks']),8)
        for k in stats['original']:
            self.assertLessEqual(stats['planned'][k],stats['original'][k])
        self.assertLess(stats['planned']['frame_appearances'],stats['original']['frame_appearances'])

    def test_skip_unhelpful_changes(self):
        m,order=scenario()
        order.sort()
        original=p.v46.priority_batches(m,order)
        self.assertEqual(ds.schedule(m,order,p.v46.priority_batches),(original,None))
        self.assertFalse(ds.Cost(3,10).improves(ds.Cost(2,500)))
        self.assertFalse(ds.Cost(2,10,200).improves(ds.Cost(2,500,100)))

    def test_manifest_checked_once_per_ledger_with_all_decisions_revalidated(self):
        m,order=scenario(26,102)
        pairs=[]
        for q in p.v46.priority_batches(m,order):
            rows=[dict(block_id=b['id'],outcome='reject',reason='No supported payoff.',events=[])
                  for b in q['blocks']]
            pairs.append((q,d.envelope(m,q,rows)))
        with patch.object(p.v43,'assert_identity',wraps=p.v43.assert_identity) as check:
            self.assertTrue(p.v43.ledger(m,pairs)['review_complete'])
            self.assertEqual(sum(c.args[1]=='package_id' for c in check.call_args_list),1)
            self.assertEqual(sum(c.args[1]=='batch_id' for c in check.call_args_list),len(pairs))
        pairs[-1][1]['decisions'][-1]['reason']=''
        with self.assertRaises(ValueError):
            p.v43.ledger(m,pairs)
        pairs[-1][1]['decisions'][-1]['reason']='No supported payoff.'
        m['duration']+=1
        with self.assertRaises(ValueError):
            p.v43.ledger(m,pairs)

    def test_single_block_repair(self):
        m,order=scenario(37,0)
        packets,_=ds.schedule(m,order,p.v46.priority_batches)
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            calls=[]
            def request(session,model,parts,prompt,usage_observer):
                import json
                ids=json.loads(parts[0]['text'])['expected_block_ids']
                calls.append(ids)
                if len(calls)==1:ids=ids[1:]
                return json.dumps(dict(decisions=[dict(block_id=i,outcome='reject',
                    reason='No supported payoff.',events=[]) for i in ids]))
            job=root/'discovery';review=job/'review'
            index=[];hashes={}
            def save(path,data):
                path.parent.mkdir(parents=True,exist_ok=True)
                p.cr.write(path,data)
            save(review/'manifest.json',m)
            for i,q in enumerate(packets,1):
                key=f'queue/batch_{i:03}'
                file=review/key/'evidence.json'
                save(file,q);hashes[key+'/evidence.json']=p.digest(file)
                index.append(dict(directory=key,batch_id=q['batch_id'],images=[],blocks=[b['id'] for b in q['blocks']]))
            save(review/'queue_index.json',index)
            save(job/'job.json',dict(schema=1,video_id=m['video_id'],package_id=m['package_id'],
                                    index_sha256=p.digest(review/'queue_index.json'),evidence_hashes=hashes))
            budget=runner.RequestBudget(root/'requests',10,10,request)
            with contextlib.redirect_stdout(io.StringIO()):
                with self.assertRaises(runner.EditorialRejected):
                    d.review(job,None,'offline',1,request=budget)
                resumed=runner.RequestBudget(root/'requests',10,10,request)
                result=d.review(job,None,'offline',8,request=resumed)
            self.assertEqual(result['reviewed_blocks'],37)
            self.assertTrue(result['review_complete'])
            self.assertEqual(calls[1],calls[0][:1])
            self.assertEqual(sum(map(len,calls)),38)
