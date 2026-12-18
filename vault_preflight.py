"""Verify the selected local notes without calling a provider or opening real jobs."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import edit_job
import editorial_batch_v78
import streamcut_vault_context as vault


def check():
    suite = unittest.defaultTestLoader.loadTestsFromNames(
        ['test_vault_context', 'test_vault_pipeline', 'test_streamcut_styles'])
    if not unittest.TextTestRunner().run(suite).wasSuccessful():
        raise SystemExit('Offline checks failed. Preview stopped.')
    notes = vault.configured_notes()
    if not notes:
        raise SystemExit('No readable editorial notes. Check the selected vault.')
    suffix = vault.render(notes)
    with TemporaryDirectory() as tmp:
        root = Path(tmp) / 'Jobs' / 'abcdefghijk' / 'page_001' / 'editing'
        root.mkdir(parents=True)
        fresh = edit_job.prompt_history(root, create=True)[-1]
        resumed = editorial_batch_v78.history(root)[-1]
        if not fresh.endswith(suffix) or not resumed.endswith(suffix):
            raise SystemExit('Vault changed or snapshot mismatch. Preview stopped.')
    print('Offline checks passed. Verified local notes in both review paths:',
          len(notes), 'notes,', sum(len(n['text']) for n in notes), 'characters.')


if __name__ == '__main__':
    check()
