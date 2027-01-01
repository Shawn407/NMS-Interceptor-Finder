"""Installer tests use in-memory payloads and an isolated temporary folder."""
from hashlib import sha256
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from src.adapters import bootstrap as setup, mirrors, offline


def fixture(test, *, mutate=None, extra=None, alter=None, pin=True):
    members = {name: name.encode() for name in
               ('nms-engine-cli.exe','unicorn.dll','LICENSE','THIRD_PARTY_NOTICES.md',
                'PROTOCOL.md','使用说明.txt','third_party/json/LICENSE')}
    if extra:
        members[extra] = b'unknown'
    manifest = dict(name='NMS-Engine-CLI', version='0.3.0', protocol=1, platform='win64',
                    files={n:sha256(b).hexdigest() for n,b in members.items()})
    if mutate:
        mutate(manifest)
    raw = json.dumps(manifest).encode()
    if pin:
        test.enterContext(patch.object(offline,'MANIFEST_SHA256',sha256(raw).hexdigest()))
    if alter:
        alter(members)
    archive = io.BytesIO()
    with ZipFile(archive, 'w') as z:
        z.writestr('manifest.json', raw)
        for name, data in members.items():
            z.writestr(name, data)
    if pin:
        test.enterContext(patch.object(offline,'PACK_SHA256',sha256(archive.getvalue()).hexdigest()))
    return archive.getvalue()


class BootstrapTests(TestCase):
    def setUp(self):
        self.parent = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.parent / 'reader'
        self.cancel = Event()
        self.messages = []
        self.enterContext(patch.dict(os.environ, NMS_ENGINE_MIRRORS=''))
        self.enterContext(patch.object(mirrors,'getproxies',return_value={}))

    def install(self, **opts):
        return setup.install_reader(self.root, lambda *args: self.messages.append(args), self.cancel, **opts)

    def test_whole_archive_pin_is_required_even_if_members_are_identical(self):
        data=fixture(self)
        with self.assertRaisesRegex(offline.IntegrityError,'SHA-256'):
            offline.unpack(data+b'untrusted ZIP suffix',self.cancel)
        self.assertIn(offline.EXE,offline.unpack(data,self.cancel))
        self.assertEqual(offline.specs(),{offline.PACK_NAME:sha256(data).hexdigest()})

    def test_no_overwrite_or_download(self):
        self.root.mkdir()
        existing = self.root / 'settings'
        existing.write_bytes(b'keep')
        with patch.object(mirrors, '_open') as request, self.assertRaises(FileExistsError):
            self.install()
        request.assert_not_called()
        self.assertEqual(existing.read_bytes(), b'keep')

    def test_cancel_before_first_request(self):
        self.cancel.set()
        with patch.object(mirrors, '_open') as request, self.assertRaises(InterruptedError):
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

    def test_wrong_payload_never_published(self):
        for data in (b'broken', fixture(self,alter=lambda parts:parts.update({'unicorn.dll':b'foreign'}))):
            with patch.object(mirrors,'_open',return_value=io.BytesIO(data)), self.assertRaises(setup.DownloadError):
                self.install()
            self.assertFalse(self.root.exists())

    def test_untrusted_archive_members_rejected(self):
        for name in ('../escape','/abs','sub/../../escape','x:alternate','CON','x/foo.','third_party/../evil'):
            supplied = {offline.PACK_NAME:fixture(self,extra=name)}
            with self.subTest(name=name), self.assertRaises(setup.IntegrityError):
                self.install(offline=True,supplied=supplied)
        self.assertFalse((self.parent/'escape').exists())

    def test_staging_error_does_not_publish(self):
        with patch.object(mirrors,'_open',return_value=io.BytesIO(fixture(self))), \
                patch.object(setup,'verified_executable',return_value=None):
            with self.assertRaises(setup.IntegrityError):
                self.install()
        self.assertEqual(list(self.parent.iterdir()), [])
        self.assertTrue(all(n<100 for n,_ in self.messages))

    def test_single_download_installs_checked_cli_and_notices(self):
        with patch.object(mirrors,'_open',return_value=io.BytesIO(fixture(self))) as request:
            log = self.install()
        self.assertEqual(request.call_count,1)
        self.assertIn('校验通过',log[-1])
        self.assertEqual(self.messages[-1][0],100)
        self.assertEqual(setup.verified_executable(self.root), self.root/'nms-engine-cli.exe')
        self.assertTrue((self.root/'third_party/json/LICENSE').is_file())
        self.assertFalse((self.root/'env').exists())

    def test_engine_root_is_separate_and_overridable(self):
        with patch.dict(os.environ, LOCALAPPDATA=str(self.parent)):
            os.environ.pop('NMS_ENGINE_DIR',None)
            self.assertEqual(setup.engine_root(), self.parent/'NMS-Engine-CLI/0.3.0')
            os.environ['NMS_ENGINE_DIR']=str(self.root)
            self.assertEqual(setup.engine_root(), self.root)
