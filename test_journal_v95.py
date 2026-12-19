"""Failure injection using disposable local jobs only."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch

import job_runner as runner
import analysis_journal as journal
import review_v73 as human
import web_app


class DurableAnalysis(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.page = self.root/'page_001'
        (self.page/'previews').mkdir(parents=True)
        self.provider = Mock(return_value='answer')

    def budget(self):
        return journal.RequestBudget(self.root/'requests', 1, 1, self.provider)

    def test_reconcile_exact_response_after_journal_failure(self):
        budget = self.budget()
        real_save = budget._save
        def fail(row):
            if row['status'] == 'received':
                raise PermissionError('simulated lock')
            real_save(row)
        with patch.object(budget, '_save', side_effect=fail):
            with self.assertRaises(PermissionError):
                budget.editorial(None,'model',[],'prompt',Mock())
        resumed = self.budget()
        self.assertEqual(resumed.remaining,0)
        self.assertTrue(resumed.has_pending('model',[],'prompt'))
        with self.assertRaises(journal.Pause):
            resumed.editorial(None,'model',[],'different',Mock())
        saved = []
        resumed.editorial(None,'model',[],'prompt',saved.append)
        self.assertEqual(saved,['answer'])
        self.assertEqual(self.provider.call_count,1)
        self.assertFalse(self.budget().recoverable)

    def test_commit_interrupted_at_receipt_cleanup(self):
        with patch.object(journal.cloud,'retry_file_lock', wraps=journal.cloud.retry_file_lock) as lock:
            def fail(fn,*args,**kwargs):
                if fn.__name__=='unlink':raise OSError('locked')
                return fn(*args,**kwargs)
            lock.side_effect=fail
            with self.assertRaises(OSError):
                self.budget().editorial(None,'model',[],'prompt',Mock())
        self.assertFalse(self.budget().recoverable)
        self.assertEqual(self.provider.call_count,1)

    def test_no_payload_hash_when_no_pending_responses(self):
        budget = self.budget()
        with patch.object(journal,'fingerprint',side_effect=AssertionError('redundant hash')):
            self.assertFalse(budget.has_pending('model',[],'prompt'))

    def test_reported_usage_same_in_app_and_runner(self):
        entries = [dict(stage='editing',usage=dict(input_tokens=20,output_tokens=10)),
                   dict(stage='planning',usage=dict(total_tokens=80)),
                   dict(usage=dict(total_tokens=50)),dict(stage='editing')]
        for i, row in enumerate(entries,1):
            runner.write(self.root/'requests'/f'{i:06}.json',dict(row,attempt=i,status='received'))
        live = web_app.journal_usage(self.root)
        self.assertEqual(live['reported_by_stage'],dict(previous=50,editing=30,planning=80))
        self.assertEqual(live['reported_tokens']['total_tokens'],160)
        self.assertEqual(live['usage_records'],3)
        self.assertEqual(live['reported_tokens'],self.budget().summary()['reported_tokens'])

    def test_studio_run_totals_and_actual_cap(self):
        app=web_app.Controller(self.root,account=Mock())
        app.account.status.return_value={'status':'connected'}
        job=app.path('abcdefghijk')
        job.mkdir(parents=True)
        runner.write(job/runner.autoconfig.NAME,dict(total=80))
        for n,amount in enumerate([80,120,200,None],1):
            runner.write(job/'requests'/f'{n:06}.json',dict(attempt=n,stage='editing',
                         usage={'total_tokens':amount} if amount else {}))
        app.run=dict(job_id=job.name,running=True,start_attempts=2,auto_config=True,total=32)
        view=app.snapshot(0)
        self.assertEqual(view['active']['total'],80)
        usage=view['jobs'][0]['usage']
        self.assertEqual(usage['run_reported_tokens'],200)
        self.assertEqual(usage['run_usage_records'],1)
        self.assertEqual(usage['reported_by_stage'],{'editing':400})
        self.assertEqual(usage['usage_records'],3)

    def test_retired_previews(self):
        folder = self.page/'previews'
        cuts = [dict(clip_id=f'c{i:03}',start=2,end=24,captions=['text']) for i in range(4)]
        decisions = dict(video_id='abcdefghijk',plan_sha256='c'*64,cuts=cuts)
        footage = self.page/'source.zip'
        footage.write_bytes(b'original')
        clips = [dict(c,file=c['clip_id']+'.mp4',sha256=runner.p.digest(footage)) for c in cuts]
        manifest = dict(schema=1,video_id='abcdefghijk',plan_sha256='c'*64,clips=clips)
        runner.write(folder/'manifest.json',manifest)
        for c in clips[2:]:
            (folder/c['file']).write_bytes(b'original')
        for c,status,fn in [(clips[0],'deleted',human.deleted_path),(clips[1],'rejected',human.review_path)]:
            runner.write(fn(self.page,c),dict(schema=1,identity=human.identity(c),status=status))
        with patch.object(runner.render,'prepare',side_effect=AssertionError('unexpected rerender')):
            runner.preview_page(self.page,decisions,footage)
        runner.review_html(self.root,dict(status='paused'))
        page = (self.root/'Review.html').read_text()
        self.assertNotIn('c000.mp4',page)
        self.assertNotIn('c001.mp4',page)
        self.assertEqual(page.count('<video'),2)
        (folder/'c002.mp4').unlink()
        with self.assertRaises(ValueError):
            runner.preview_page(self.page,decisions,footage)
        runner.write(human.deleted_path(self.page,clips[2]),dict(schema=1,identity=human.identity(clips[0]),status='deleted'))
        with self.assertRaises(ValueError):
            runner.preview_page(self.page,decisions,footage)

    def test_page_progress_before_interruption(self):
        summary=dict(status='in_progress',previews=5)
        budget=self.budget()
        with patch.object(runner,'process_page',side_effect=[3,KeyboardInterrupt()]):
            for i in (2,3):
                try:runner.process_saved_page(self.root,i,{},budget,None,'model',None,None,summary)
                except KeyboardInterrupt:break
        saved=runner.read(self.root/'status.json')
        self.assertEqual(saved['previews'],8)
        self.assertEqual(saved['last_completed_page'],2)
