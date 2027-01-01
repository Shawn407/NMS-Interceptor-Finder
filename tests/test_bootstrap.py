"""First-run setup. All unit fixtures are temporary and contain no game data."""
from hashlib import sha256
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from src.adapters import bootstrap as setup, mirrors


def archive(name, body=b'example'):
    buffer = io.BytesIO()
    with ZipFile(buffer, 'w') as z:
        z.writestr(name.replace('\\', '/'), body)
    data = buffer.getvalue()
    return data.replace(name.replace('\\', '/').encode(), name.encode())


class BootstrapTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.parent = Path(tmp.name).resolve()
        self.root = self.parent / 'reader'
        self.cancel = Event()
        self.messages = []

    def install(self):
        setup.install_reader(self.root, lambda *args: self.messages.append(args), self.cancel)

    def test_no_overwrite_or_download(self):
        self.root.mkdir()
        existing = self.root / 'settings'
        existing.write_bytes(b'keep')
        with patch.object(setup, '_download') as request, self.assertRaises(FileExistsError):
            self.install()
        request.assert_not_called()
        self.assertEqual(existing.read_bytes(), b'keep')

    def test_cancel_before_first_request(self):
        self.cancel.set()
        with patch.object(setup, '_download') as request, self.assertRaises(InterruptedError):
            self.install()
        request.assert_not_called()
        self.assertEqual(list(self.parent.iterdir()), [])

    def test_network_failure_can_retry_without_partial_install(self):
        for _ in range(2):
            with patch.object(mirrors, '_open', side_effect=TimeoutError('private detail')):
                with self.assertRaises(setup.DownloadError) as failure:
                    self.install()
            self.assertIn('网络', str(failure.exception))
            self.assertNotIn('private', str(failure.exception))
            self.assertEqual(list(self.parent.iterdir()), [])

    def test_digest_and_length_required_before_using_bytes(self):
        body = b'abc'
        valid = sha256(body).hexdigest()
        url = setup.WHEELS[0][0]
        for digest, size in [('0' * 64, 3), (valid, 2), (valid, 4)]:
            spec = (url, size, digest)
            with patch.object(mirrors, '_open', side_effect=lambda *args:io.BytesIO(body)), \
                    patch.object(setup, 'WHEELS', (spec,)):
                with self.assertRaises(setup.DownloadError) as error:
                    setup._download(spec, lambda n: None, self.cancel)
                self.assertEqual(len(error.exception.diagnostics), 5)
        with patch.object(mirrors, '_open', return_value=io.BytesIO(body)), \
                patch.object(setup, 'WHEELS', ((url,3,valid),)):
            self.assertEqual(setup._download((url, 3, valid), lambda n: None, self.cancel), body)
        with self.assertRaises(setup.IntegrityError):
            setup._download(('https://example.org/other', 3, valid), lambda n: None, self.cancel)

    def test_untrusted_archive_members_rejected(self):
        self.root.mkdir()
        for name in ('../escape', '/abs', 'sub/../../escape', 'x\\y', 'x:alternate',
                     'CON', 'x/foo.', 'sitecustomize.pth'):
            with self.subTest(name=name), self.assertRaises(setup.IntegrityError):
                setup._extract(archive(name), self.root, self.cancel)
        self.assertFalse((self.parent / 'escape').exists())
        setup._extract(archive('lib/data'), self.root, self.cancel)
        self.assertEqual((self.root / 'lib/data').read_bytes(), b'example')
        with self.assertRaises(setup.IntegrityError):
            setup._extract(archive('lib/data'), self.root, self.cancel)

    def test_failed_smoke_check_does_not_publish(self):
        def fake_runtime(base, *args):
            base.mkdir(parents=True, exist_ok=True)
            (base / 'python.exe').write_bytes(b'test')
        with patch.object(setup, '_runtime', side_effect=fake_runtime), \
             patch.object(setup, '_download', return_value=b''), \
             patch.object(setup, '_extract'), \
             patch.object(setup, '_check_imports', side_effect=setup.IntegrityError('校验失败')):
            with self.assertRaises(setup.IntegrityError):
                self.install()
        self.assertEqual(list(self.parent.iterdir()), [])
        self.assertTrue(all(n < 100 for n, _ in self.messages))

    def test_embedded_layout_keeps_site_and_worker_isolated(self):
        lines = setup.PATHS.decode('ascii').splitlines()
        self.assertEqual(lines, ['python314.zip', '.', '../Lib/site-packages', '../../'])
        self.assertNotIn('import site', lines)
        self.assertEqual(len(setup.WHEELS), 7)
        self.assertTrue(all(url.startswith('https://files.pythonhosted.org/packages/')
                            for url, _, _ in setup.WHEELS))
