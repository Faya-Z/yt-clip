import json,tempfile,unittest,os
from pathlib import Path
from unittest.mock import patch
import cloud_editor as c
import job_runner as j

def denied(code):
    e=PermissionError(13,'denied','private/path/source.json',None,'private/path/target.json');e.winerror=code;return e

class FileLockTests(unittest.TestCase):
    def test_replace_recovers_after_transient_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'record.json';p.write_text('{"old":true}')
            replace=os.replace;calls=[]
            def flaky(a,b):
                calls.append(1)
                if len(calls)<3:raise denied(32)
                replace(a,b)
            with patch.object(c.os,'replace',side_effect=flaky),patch.object(c.time,'sleep') as sleep:
                c.atomic_json(p,{'new':True})
            self.assertEqual(json.loads(p.read_text()),{'new':True});self.assertEqual(len(calls),3);self.assertEqual(sleep.call_count,2)
    def test_permanent_error_preserves_old_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'record.json';p.write_text('{"old":true}')
            with patch.object(c.os,'replace',side_effect=denied(5)) as replace,patch.object(c.time,'sleep'):
                with self.assertRaises(PermissionError):c.atomic_json(p,{'new':True})
            self.assertEqual(replace.call_count,7);self.assertEqual(json.loads(p.read_text()),{'old':True});self.assertEqual(list(Path(tmp).iterdir()),[p])
    def test_other_permission_error_not_retried(self):
        with patch.object(c.time,'sleep') as sleep:
            with self.assertRaises(PermissionError):c.retry_file_lock(lambda:(_ for _ in ()).throw(PermissionError('denied')))
            sleep.assert_not_called()
    def test_diagnostic_no_full_path(self):
        err=denied(32);detail=j.permission_detail(err);self.assertIn('target.json',detail);self.assertIn('32',detail);self.assertNotIn('private/path',detail)

if __name__=='__main__':unittest.main()
