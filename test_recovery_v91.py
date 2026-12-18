import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch,Mock
import zipfile
import replay_recovery_v91 as recovery
from Collector_V4 import collect
from Collector_V4.review_session_v91 import Metadata
import job_runner
import web_app


class Recovery(unittest.TestCase):
    def setUp(self):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root=Path(d.name).resolve()
        self.video='abcdefghijk'
        self.job=self.root/'Jobs'/self.video
        self.folder=self.job/'collection'/self.video
        self.folder.mkdir(parents=True)
        self.data=dict(video_id=self.video,stage='metadata',status='failed',provider_events={'warning:access_restricted':1})
        self.signal=collect.archive(self.folder,self.video,self.data,None,'_diagnostic')
        self.page=self.job/'page_004'
        self.plan=dict(schema=1,video_id=self.video,duration=11032,items=[dict(clip_id='c001',start=100,end=122.55)])

    def setup_page(self,**extra):
        (self.job/'source.zip').write_bytes(b'fixture')
        folder=self.page/'collection'/self.video
        folder.mkdir(parents=True,exist_ok=True)
        self.marker=self.page/'media_attempt.json'
        h=job_runner.fingerprint(self.plan)
        self.marker.write_text(json.dumps(dict(status='stopped',plan_sha256=h)))
        (self.page/'plan.json').write_text(json.dumps(self.plan))
        data=dict(status='failed',video_id=self.video,mode='network',plan_sha256=h,sections=[],
                  media_diagnostics={'stage':'metadata'},range_requests=0,media_bytes=0)
        self.diag=folder/f'StreamCut_Footage_{self.video}_diagnostic.zip'
        with zipfile.ZipFile(self.diag,'w') as z:z.writestr('footage.json',json.dumps(data|extra))

    def test_confirmed_only(self):
        before=self.signal.read_bytes()
        with recovery.recheck(self.job,None):self.assertTrue(self.signal.is_file())
        key,_=recovery.candidate(self.job)
        with recovery.recheck(self.job,key):self.assertFalse(self.signal.exists())
        self.assertEqual(self.signal.read_bytes(),before)
        with self.assertRaises(ValueError):
            with recovery.recheck(self.job,'stale'):self.fail()

    def test_footage(self):
        self.setup_page()
        with patch.object(job_runner,'call') as call:
            with self.assertRaises(job_runner.Pause):job_runner.collect_page(self.page,self.plan)
            call.assert_not_called()
            key,_=recovery.candidate(self.job)
            call.return_value=1
            with recovery.recheck(self.job,key):
                self.assertFalse(self.marker.exists())
                with self.assertRaises(job_runner.Pause):job_runner.collect_page(self.page,self.plan)
            call.assert_called_once()
            self.assertTrue(self.diag.is_file())
            self.assertTrue(self.marker.is_file())

    def test_exclusions(self):
        for args in [dict(range_requests=1),dict(media_bytes=12),dict(plan_sha256='different'),
                     dict(media_diagnostics=dict(stage='tracks_ready')),dict(status='partial')]:
            self.setup_page(**args)
            self.assertIsNone(recovery.candidate(self.job))

    def test_web_prompt(self):
        controller=web_app.Controller(self.root,account=Mock())
        body=dict(source='https://www.youtube.com/watch?v='+self.video,requests=10,total=40,
                  seconds=240,consent=True,auto_config=True)
        with patch.object(controller,'account_status',return_value={'status':'connected'}),patch('web_app.threading.Thread') as thread:
            result=controller.start(body)
            thread.assert_not_called()
            self.assertTrue(self.signal.exists())
            controller.start(body|dict(recheck=result['recheck']))
            args,temp=thread.call_args.kwargs['args']
            temp.cleanup()
            self.assertIn('--metadata-recheck',args)
            self.assertIn(result['recheck'],args)

    def test_cache(self):
        clock=Mock(return_value=0)
        metadata=Metadata(clock)
        fetch=Mock(side_effect=[1,2,3,ValueError('blocked')])
        self.assertEqual(metadata.get(self.plan,fetch),1)
        self.assertEqual(metadata.get(self.plan,fetch),1)
        clock.return_value=300
        self.assertEqual(metadata.get(self.plan,fetch),2)
        self.assertEqual(metadata.get(self.plan|{'duration':100},fetch),3)
        with self.assertRaises(ValueError):metadata.get(self.plan,fetch)
        self.assertIsNone(metadata.entry)
        self.assertEqual(fetch.call_count,4)

    def test_private_logs(self):
        log=collect.Logger()
        log.warning("Sign in to confirm you're not a bot https://example.invalid/private")
        self.assertEqual(log.hints,{'bot_check'})
        self.assertNotIn('private',str(log.events))
