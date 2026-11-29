import json
from pathlib import Path
import shutil
import tempfile
import unittest
from npp_assistant.config import Settings
from npp_assistant.demo_profile import DemoProfile, MAX_PROFILE_BYTES, PROFILE_NAME


class DemoProfileTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(folder) / PROFILE_NAME
        self.settings = Settings('https://example.test/v1', 'demo-model')
        self.dummy = 'offline-fake-demo-key'

    def test_exported_credentials_load_after_transfer(self):
        profile = DemoProfile(self.settings, self.dummy)
        profile.export(self.path)
        moved = self.path.parent / 'other-computer' / PROFILE_NAME
        moved.parent.mkdir()
        shutil.copy2(self.path, moved)
        self.assertEqual(DemoProfile.load(moved), profile)
        self.assertNotIn(self.dummy, repr(profile))

    def test_missing_profile_allows_normal_startup(self):
        self.assertIsNone(DemoProfile.load(self.path))

    def test_invalid_profiles_return_generic_error(self):
        for content in (
            b'not-json',
            json.dumps({'schema': True, 'api_key': self.dummy, 'settings': {}}).encode(),
            json.dumps({'schema': 1, 'api_key': self.dummy, 'settings': {}}).encode(),
            json.dumps({'schema': 1, 'api_key': self.dummy,
                        'settings': {'base_url': 'http://example.test'}}).encode(),
            b' ' * (MAX_PROFILE_BYTES + 1),
        ):
            with self.subTest(size=len(content)):
                self.path.write_bytes(content)
                with self.assertRaisesRegex(ValueError, '演示配置无法读取') as error:
                    DemoProfile.load(self.path)
                self.assertNotIn(self.dummy, str(error.exception))

    def test_invalid_key_cannot_overwrite_profile(self):
        DemoProfile(self.settings, self.dummy).export(self.path)
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            DemoProfile(self.settings, 'not a token').export(self.path)
        self.assertEqual(self.path.read_bytes(), before)
