import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from npp_assistant.config import Settings
from npp_assistant.credentials import CredentialError, normalize_key


@unittest.skipUnless(sys.platform == 'win32', 'DPAPI requires Windows')
class CredentialTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder) / 'settings.json'
        self.enterContext(patch('npp_assistant.config.DATA_DIR', self.path.parent))
        self.settings = Settings(base_url='https://example.test/v1', model='demo-model')
        self.dummy = 'offline-test-credential-42'

    def test_opt_in_restores_key_and_keeps_it_out_of_plaintext(self):
        self.settings.save(remember_key=self.dummy)
        disk = self.path.read_text('utf-8')
        self.assertNotIn(self.dummy, disk)
        loaded = Settings.load()
        self.assertEqual(loaded, self.settings)
        self.assertEqual(loaded.load_remembered_key(), self.dummy)

    def test_unchecking_remember_removes_persisted_key(self):
        self.settings.save(remember_key=self.dummy)
        self.settings.save()
        self.assertNotIn('credential_dpapi_v1', json.loads(self.path.read_text('utf-8')))
        self.assertEqual(Settings.load().load_remembered_key(), '')

    def test_edited_endpoint_or_corrupt_blob_does_not_restore_key(self):
        self.settings.save(remember_key=self.dummy)
        payload = json.loads(self.path.read_text('utf-8'))
        payload['base_url'] = 'https://other.test/v1'
        self.path.write_text(json.dumps(payload), 'utf-8')
        self.assertEqual(Settings.load().load_remembered_key(), '')
        payload['credential_dpapi_v1'] = 'not-valid-base64!'
        self.path.write_text(json.dumps(payload), 'utf-8')
        self.assertEqual(Settings.load().load_remembered_key(), '')

    def test_protection_failure_leaves_existing_profile_intact(self):
        self.settings.save(remember_key=self.dummy)
        before = self.path.read_bytes()
        with patch('npp_assistant.config.protect_key', side_effect=CredentialError('test')):
            with self.assertRaises(CredentialError):
                self.settings.save(remember_key='another-test-token')
        self.assertEqual(self.path.read_bytes(), before)

    def test_clipboard_key_normalization(self):
        self.assertEqual(normalize_key(' \u200b\ufeff' + self.dummy + '\n'), self.dummy)
