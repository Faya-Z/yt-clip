"""Compare fresh paired pages with the existing one-at-a-time planner offline."""
import json
import random
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import adaptive_planner as a
import adaptive_rounds as rounds


def fixture(windows):
    m = dict(video_id='abcdefghijk', duration=7200)
    events = [dict(start=t, end=t+length, event_time=t+4) for t,length in windows]
    ledger = dict(ledger_id='offline',events=events)
    base = dict(video_id=m['video_id'],deferred=list(range(len(events))),chosen=[],
                duplicates=[],conservative_seconds=0,pages=[])
    rows = [dict(id=i,outcome='review',reason='distinct payoff',start=e['start'],end=e['end'])
            for i,e in enumerate(events)]
    return m,ledger,base,rows


def fill(root,args,cap,pair):
    records = []
    while True:
        page = a.save_next(root,*args,records,cap,pair=pair)
        if not page:
            break
        records.append(page)
    return a.load_records(root,*args,cap,pair=pair)


class Adaptive(unittest.TestCase):
    def test_single_and_paired_match(self):
        rand = random.Random(932)
        for n in range(40):
            windows = [(rand.randrange(60)*100,rand.randrange(8,91)) for _ in range(14)]
            windows[3] = windows[0]
            args = fixture(windows)
            cap = rand.choice([140,540,1200,2500])
            with tempfile.TemporaryDirectory() as tmp:
                old = fill(Path(tmp)/'old',args,cap,False)
                new = fill(Path(tmp)/'new',args,cap,True)
                self.assertEqual([r['chosen'] for r in old],[x for r in new for x in a.choices(r)])
                self.assertEqual(a.state(*args,new,cap),a.state(*args,old,cap))
                self.assertLessEqual(len(new),len(old))

    def test_keep_independent_windows_and_respect_cap(self):
        for windows,cap in [([(100,20),(152,20)],200), ([(500,78),(680,20)],200),
                            ([(100,20),(500,30)],105), ([(200,60),(500,60)],300)]:
            with tempfile.TemporaryDirectory() as tmp:
                records=fill(tmp,fixture(windows),cap,True)
                self.assertTrue(records)
                self.assertTrue(all(rec['schema']==1 for rec in records))

    def test_interruption_and_resume(self):
        m,ledger,base,rows=fixture([(t,25) for t in range(1500,200,-100)])
        seen = {}
        summary = {}
        def process(records):
            for rec in records:
                seen.setdefault(rec['page'],rec)
                self.assertEqual(seen[rec['page']],rec)
            if len(seen)==2:
                raise InterruptedError
            return sum(len(a.choices(r)) for r in records)
        with tempfile.TemporaryDirectory() as tmp:
            def run(callback):
                budget = SimpleNamespace(paused=False,remaining=30,recoverable=False)
                rounds.run(tmp,m,ledger,base,None,'mock',budget,1200,summary,callback,
                           lambda message:None,RuntimeError,initial_assessment=rows,pair=True)
            with self.assertRaises(InterruptedError):
                run(process)
            saved=Path(tmp)/'adaptive_pages/page_002.json'
            before=saved.read_bytes()
            self.assertEqual(2,len(seen))
            run(lambda records: sum(len(a.choices(r)) for r in records))
            self.assertEqual(before,saved.read_bytes())
            self.assertEqual(7,summary['media_pages'])
            self.assertEqual(13,summary['selected_events'])
            self.assertEqual(13,summary['previews'])
            self.assertTrue(summary['adaptive_complete'])
            with self.assertRaises(ValueError):
                a.load_records(tmp,m,ledger,base,rows,1200)
            doc=json.loads(before)
            doc['companion']['event_index']=1
            saved.write_text(json.dumps(doc))
            with self.assertRaises(ValueError):
                run(process)

    def test_clip_id_mapping_and_bad_feedback(self):
        args=fixture([(600,24),(100,20)])
        with tempfile.TemporaryDirectory() as tmp:
            records=fill(tmp,args,250,True)
            self.assertEqual(1,len(records))
            page=records[0]
            doc=dict(video_id=args[0]['video_id'],plan_sha256=a.fingerprint(page['plan']),
                     cuts=[dict(clip_id='c0001',event_anchor='first by time',start=100,end=120)],
                     rejected=[dict(clip_id='c0000',outcome='reject',reason='no payoff')])
            path=Path(tmp)/'edits.json'
            with patch.object(rounds.edit,'finish',return_value={'decisions':path}):
                path.write_text(json.dumps(doc))
                feedback=rounds.extended_feedback(tmp,args[2],records)
                self.assertEqual([(o['id'],o['outcome']) for o in feedback['outcomes']],
                                 [(0,'reject'),(1,'proposed')])
                doc['rejected'][0]['clip_id']='c0001'
                path.write_text(json.dumps(doc))
                with self.assertRaises(ValueError):
                    rounds.extended_feedback(tmp,args[2],records)
