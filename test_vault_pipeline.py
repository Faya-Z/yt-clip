"""Offline integration checks. All jobs and images are temporary."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image
import edit_job as single
import editorial_batch_v78 as grouped
import streamcut_vault_context as vault


class OfflineRequest:
    recoverable = False

    def __init__(self):
        self.calls = []

    def has_pending(self, model, parts, prompt):
        return self.recoverable and (model, parts, prompt) in self.calls

    def editorial(self, session, model, parts, prompt, commit):
        self.calls.append((model, parts, prompt))
        sections = []
        for part in parts[1:]:
            if part['type'] == 'input_text':
                item = json.loads(part['text'])
                decisions = [dict(clip_id=c['clip_id'], outcome='reject',
                                  reason='No visible payoff in synthetic test footage.')
                             for c in item['items']]
                sections.append(dict(section=item['name'], decisions=decisions))
        reply = (dict(sections=sections) if 'expected_sections' in json.loads(parts[0]['text'])
                 else dict(decisions=sections[0]['decisions']))
        commit(json.dumps(reply))


class Pipeline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.project = self.base / 'Projects' / 'StreamCut'
        self.project.mkdir(parents=True)
        self.rule = self.project / 'Editorial Rules.md'
        self.rule.write_text('fixture-rule-19', encoding='utf8')
        (self.project / 'Feedback.md').write_text('fixture-feedback-17')
        (self.project / 'Current State.md').write_text('excluded-101')
        env = patch.dict(os.environ, STREAMCUT_SHARE_EDITORIAL_VAULT=str(self.base))
        env.start()
        self.addCleanup(env.stop)
        guard = patch('socket.socket.connect', side_effect=AssertionError('Network access'))
        guard.start()
        self.addCleanup(guard.stop)
        self.request = OfflineRequest()

    def build(self, count=1, page=1):
        root = self.base / 'Jobs' / 'abcdefghijk' / f'page_{page:03}' / 'editing'
        sections = []
        for i in range(1, count+1):
            name = f'section_{i:02}'
            folder = root / name
            folder.mkdir(parents=True)
            image = 'frames_01.jpg'
            Image.new('RGB', (48, 32), (i, 20, 40)).save(folder / image)
            cid = f'c{i:03}'
            data = dict(name=name, items=[dict(clip_id=cid)], images=[image],
                        frames=[dict(id=1, time=5)])
            file = folder / 'evidence.json'
            file.write_text(json.dumps(data))
            sections.append(dict(name=name, evidence=single.render.sha(file),
                                 items=[cid], frames=1, sheets=1))
        manifest = dict(schema=1, status='complete', video_id='abcdefghijk',
                        plan_sha256='a'*64, sections=sections)
        (root / 'manifest.json').write_text(json.dumps(manifest))
        return root

    def exercise(self, module, count):
        root = self.build(count)
        if module is grouped:
            self.assertTrue(grouped.enable(root))
        args = (root, None, 'offline', 1, self.request)
        result = module.review(*args)
        self.assertEqual(result['reviewed_sections'], count)
        self.assertEqual(len(single.load(result['decisions'])['rejected']), count)
        self.assertEqual(len(self.request.calls), 1)
        _, parts, prompt = self.request.calls[0]
        self.assertEqual(sum(p['type']=='input_image' for p in parts), count)
        self.assertEqual(prompt.count('fixture-rule-19'), 1)
        self.assertEqual(prompt.count('fixture-feedback-17'), 1)
        self.assertNotIn('excluded-101', prompt)
        self.rule.write_text('changed')
        self.request.recoverable = True
        self.assertTrue(module.has_pending(root, 'offline', self.request))
        self.request.recoverable = False
        module.review(*args)
        self.assertEqual(len(self.request.calls), 1)

    def test_single(self):
        self.exercise(single, 1)

    def test_group(self):
        self.exercise(grouped, 2)

    def test_across_pages(self):
        single.review(self.build(), None, 'offline', 1, self.request)
        self.rule.write_text('changed')
        root = self.build(2, 2)
        self.assertTrue(grouped.enable(root))
        grouped.review(root, None, 'offline', 1, self.request)
        self.assertIn('fixture-rule-19', self.request.calls[-1][2])

    def test_disabled(self):
        del os.environ['STREAMCUT_SHARE_EDITORIAL_VAULT']
        single.review(self.build(), None, 'offline', 1, self.request)
        self.assertEqual(self.request.calls[0][2], single.V90_TRANSLATION_PROMPT)

    def test_changed_evidence(self):
        root = self.build(2)
        self.assertTrue(grouped.enable(root))
        Image.new('RGB', (16, 16)).save(root / 'section_01' / 'frames_01.jpg')
        with self.assertRaises(ValueError):
            grouped.review(root, None, 'offline', 1, self.request)
        self.assertFalse(self.request.calls)

    def test_request_cap(self):
        result = single.review(self.build(2), None, 'offline', 1, self.request)
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(len(self.request.calls), 1)


if __name__ == '__main__':
    unittest.main()
