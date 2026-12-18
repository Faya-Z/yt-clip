import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from Collector_V4 import collect


class Diagnostics(unittest.TestCase):
    def test_old_archive(self):
        vid='abcdefghijk'
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            data=dict(video_id=vid,status='failed',stage='metadata',error_category='other',
                      provider_events={'warning:access_restricted':1,'warning:format':1,'warning:unavailable':1})
            collect.archive(root,vid,data,None,'_diagnostic')
            self.assertIn('access warning',collect.saved_failure(root,vid))
            data['video_id']='other'
            collect.archive(root,vid,data,None,'_diagnostic')
            self.assertIsNone(collect.saved_failure(root,vid))

    def test_metadata(self):
        for msg,category in [('provider access restricted','access_restricted'),
                             ('This replay is restricted.','access_restricted'),
                             ('Wait for the stream to finish and its replay to be processed.','replay_processing'),
                             ('No usable duration was found for this replay.','missing_duration'),
                             ('Could not read this single YouTube video.','invalid_metadata')]:
            self.assertEqual(collect.classify(ValueError(msg)),category)
        self.assertEqual(collect.failure_category('other',{'warning:format':1}),'other')
        self.assertEqual(collect.failure_category('access_restricted',{'warning:rate_limited':1}),'rate_limited')
