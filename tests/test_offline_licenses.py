"""Offline checks for the workshop dependencies in the portable desktop build."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import offline_licenses as notices


class OfflineNotices(TestCase):
    def test_must_match_reviewed_versions(self):
        with self.assertRaisesRegex(ValueError, '版本'):
            notices.materials({'numpy-0.0.0-cp314-cp314-win_amd64.whl': b''})

    def test_only_asset_readers_and_rendering_libraries_are_pinned(self):
        expected = {'hgpaktool', 'numpy', 'pillow', 'lz4', 'zstandard', 'pefile'}
        self.assertEqual(set(notices.REVIEWED), expected)
        pins = notices.specs()
        self.assertEqual({name.split('-')[0] for name in pins}, expected)
        requirements = Path('requirements.txt').read_text(encoding='utf8')
        for name, (url, size, checksum) in pins.items():
            self.assertTrue(url.startswith('https://') and url.endswith('/' + name))
            self.assertGreater(size, 0)
            self.assertIn(checksum, requirements)
        self.assertNotIn('unicorn', requirements.lower())

    def test_corrupt_cached_source_is_not_returned(self):
        with TemporaryDirectory() as folder:
            cache = Path(folder).resolve()
            entry = cache / 'source.tar.gz'
            entry.write_bytes(b'bad')
            with patch.object(notices, 'CACHE', cache), patch.object(notices, 'urlopen') as net:
                with self.assertRaisesRegex(ValueError, '校验'):
                    notices._material('source.tar.gz', ('https://example.org/source.tar.gz',),
                                      3, sha256(b'ok!').hexdigest())
                net.assert_not_called()
                self.assertEqual(entry.read_bytes(), b'bad')

    def test_incorrect_download_never_cached(self):
        with TemporaryDirectory() as folder:
            cache = Path(folder).resolve()
            with patch.object(notices, 'CACHE', cache), patch.object(notices, 'urlopen') as net:
                net.return_value.__enter__.return_value.read.return_value = b'bad'
                with self.assertRaisesRegex(ValueError, '校验'):
                    notices._material('source.tar.gz', ('https://example.org/source.tar.gz',),
                                      3, sha256(b'ok!').hexdigest())
                self.assertFalse(list(cache.iterdir()))
