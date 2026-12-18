import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock
import streamcut_vault_context as vault


class VaultTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.project = self.base / 'Projects' / 'StreamCut'
        self.project.mkdir(parents=True)
        self.note = self.project / 'Editorial Rules.md'
        self.note.write_text('first', encoding='utf-8-sig')
        (self.project / 'Feedback.md').write_text('second')
        (self.project / 'Current State.md').write_text('private')
        self.job = self.base / 'Jobs' / 'abcdefghijk'
        self.root = self.job / 'page_001' / 'editing'
        self.root.mkdir(parents=True)
        spec = importlib.util.spec_from_file_location('cal', Path(__file__).with_name('caption_calibration_v80.py'))
        self.cal = importlib.util.module_from_spec(spec)
        cloud = Mock()
        cloud.atomic_json.side_effect = lambda path, data: path.write_text(json.dumps(data))
        with patch.dict(sys.modules, cloud_editor=cloud):
            spec.loader.exec_module(self.cal)
        self.cal.collect = lambda job: []
        env = patch.dict(os.environ, STREAMCUT_SHARE_EDITORIAL_VAULT=str(self.base))
        env.start()
        self.addCleanup(env.stop)

    def test_resume(self):
        self.assertEqual(self.cal.suffix(self.root), '')
        original = self.cal.suffix(self.root, create=True)
        self.assertIn('first', original)
        self.assertIn('second', original)
        self.assertNotIn('private', original)
        self.note.write_text('changed')
        del os.environ['STREAMCUT_SHARE_EDITORIAL_VAULT']
        self.assertEqual(self.cal.suffix(self.root), original)

    def test_old_job(self):
        (self.job / self.cal.NAME).write_text('{"schema":1,"examples":[]}')
        self.assertEqual(self.cal.suffix(self.root, create=True), '')

    def test_disabled(self):
        del os.environ['STREAMCUT_SHARE_EDITORIAL_VAULT']
        self.assertEqual(self.cal.suffix(self.root, create=True), '')

    def test_budget(self):
        self.assertEqual(len(vault.load_context(self.base, budget=5)['notes']), 1)
        self.note.write_text('x'*4001)
        self.assertEqual([n['text'] for n in vault.configured_notes()], ['second'])

    def test_link(self):
        self.note.unlink()
        try:
            self.note.symlink_to(self.project / 'Current State.md')
        except OSError:
            self.skipTest('Symlink permissions')
        self.assertEqual([n['text'] for n in vault.configured_notes()], ['second'])

    def test_missing(self):
        os.environ['STREAMCUT_SHARE_EDITORIAL_VAULT'] = str(self.base / 'absent')
        self.assertEqual(vault.configured_notes(), [])

    def test_zip_wrapper(self):
        inner = self.base / 'AI-Vault'
        inner.mkdir()
        (self.base / 'Projects').rename(inner / 'Projects')
        self.assertEqual(len(vault.configured_notes()), 2)
        self.project.mkdir(parents=True)
        self.assertEqual(vault.configured_notes(), [])

    def test_invalid_snapshot(self):
        with self.assertRaises(ValueError):
            vault.render([dict(name='Current State.md', text='private')])


if __name__ == '__main__':
    unittest.main()

