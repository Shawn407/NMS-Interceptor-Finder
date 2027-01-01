"""Offline CLI imports. Unit fixtures are never executed."""
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from src.adapters import bootstrap, mirrors, offline
from src.ui import setup
from src.adapters.source import Source
from tests.test_bootstrap import fixture
from tests.test_configuration import settled


class OfflineTests(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.engine = self.home/'installed'
        self.cancel = Event()
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.home),
                                     NMS_ENGINE_MIRRORS='', NMS_GAME_DIR=str(self.home/'missing')))
        self.network = self.enterContext(patch.object(mirrors,'_open',side_effect=AssertionError('network')))
        self.box = self.home/offline.PACK_NAME

    def pack(self, **opts):
        self.box.write_bytes(fixture(self,**opts))
        return self.box

    def controller(self, auto=None):
        controller = setup.Configuration(self.engine,Source(),self.fail,desktop=auto)
        self.addCleanup(controller.close)
        return controller

    def select(self, controller, *paths):
        with patch.object(setup,'choose_components',return_value=paths):
            controller({'action':'setupImport'})
            return settled(controller)

    def install(self):
        members = offline.collect((self.pack(),),self.cancel)
        bootstrap.install_reader(self.engine,lambda *_:None,self.cancel,supplied=members,offline=True)

    def test_valid_pack_installed_with_licence_without_network(self):
        state = self.select(self.controller(),self.pack())
        self.assertTrue(state['engine'],state)
        self.assertFalse(state['failed'])
        self.assertTrue((self.engine/'LICENSE').is_file())
        self.assertTrue((self.engine/'PROTOCOL.md').is_file())
        self.assertFalse(list(self.engine.rglob('*.py')))
        self.network.assert_not_called()

    def test_auto_exe_directory_and_invalid_decoy(self):
        self.pack()
        (self.home/'similar.zip').write_bytes(b'broken')
        state = settled(self.controller(self.home))
        self.assertTrue(state['engine'],state)
        self.network.assert_not_called()

    def test_valid_subfolder_after_invalid_adjacent_zip(self):
        folder = self.home/'offline_engine'
        folder.mkdir()
        self.pack().rename(folder/self.box.name)
        self.box.write_bytes(b'broken')
        self.assertTrue(settled(self.controller(self.home))['engine'])
        self.network.assert_not_called()

    def test_auto_pack_in_subfolder(self):
        folder = self.home/'offline_engine'
        folder.mkdir()
        self.pack().rename(folder/self.box.name)
        self.assertTrue(settled(self.controller(self.home))['engine'])
        self.network.assert_not_called()

    def test_missing_package_does_not_initiate_download(self):
        (self.home/'archive.zip').write_bytes(b'other')
        (self.home/'offline_engine').mkdir()
        (self.home/'offline_engine'/'archive.zip').write_bytes(b'other')
        self.assertEqual(offline.discover(self.home),())
        state = settled(self.controller(self.home))
        self.assertFalse(state['engine'])
        self.assertFalse(state['busy'])
        self.network.assert_not_called()

    def test_all_sources_failed_can_import_without_contacting_source_again(self):
        with patch.object(mirrors,'getproxies',return_value={}), \
             patch.dict(os.environ,NMS_ENGINE_MIRRORS='https://gitee.com/release/'+offline.PACK_NAME):
            self.network.side_effect = TimeoutError('sensitive detail')
            controller = self.controller()
            controller(dict(action='setupInstall'))
            state = settled(controller)
            self.assertTrue(state['failed'])
            self.assertFalse(state['engine'])
            self.assertEqual(len(state['diagnostics']),3)
            self.assertTrue(all('gitee' not in item.lower() for item in state['diagnostics']))
            self.assertIn('直连',state['diagnostics'][-1])
            self.assertNotIn('sensitive',str(state))
            self.assertFalse(self.engine.exists())
            self.assertTrue(self.select(controller,self.pack())['engine'])
            self.assertEqual(self.network.call_count,2)

    def test_native_picker_permission_error_is_actionable(self):
        controller = self.controller()
        with patch.object(setup,'choose_components',side_effect=PermissionError('private')):
            controller(dict(action='setupImport'))
            state = settled(controller)
        self.assertTrue(state['failed'])
        self.assertIn('杀毒软件',state['message'])
        self.assertIn('PermissionError',state['diagnostics'])
        self.assertNotIn('private',str(state))
        self.assertFalse(self.engine.exists())

    def test_protocol_and_platform_checked_even_under_a_trusted_pin(self):
        for change in ({'protocol':True},{'protocol':2},{'name':'other'},
                       {'platform':'arm64'},{'version':'0.2.4'}):
            with self.subTest(change=change), self.assertRaises(offline.IntegrityError):
                offline.unpack(fixture(self,mutate=lambda m:m.update(change)),self.cancel)

    def test_reject_malformed_tampered_and_traversal(self):
        controller = self.controller()
        cases = (
            fixture(self,alter=lambda d:d.pop('LICENSE')),
            fixture(self,alter=lambda d:d.update({'unicorn.dll':b'foreign'})),
            fixture(self,alter=lambda d:d.update({'../escape':b'foreign'})),
            fixture(self,alter=lambda d:d.update({'extra.exe':b'foreign'})),
            fixture(self,alter=lambda d:d.update({'Unicorn.dll':b'foreign'})),
            fixture(self,mutate=lambda m:m['files'].update({'unicorn.dll':'a'*64}),pin=False),
            b'not a zip')
        for data in cases:
            self.box.write_bytes(data)
            state = self.select(controller,self.box)
            self.assertTrue(state['failed'],state)
            self.assertFalse(self.engine.exists())
        self.assertFalse((self.home/'escape').exists())
        self.network.assert_not_called()

    def test_zip_symlink_and_ntfs_reparse_point_rejected(self):
        for attr in (0o120777<<16,0x400):
            out = BytesIO()
            with ZipFile(out,'w') as z:
                member = ZipInfo('manifest.json')
                member.external_attr = attr
                z.writestr(member,b'{}')
            with self.assertRaises(offline.IntegrityError):
                offline.unpack(out.getvalue(),self.cancel)

    def test_manual_single_file_and_host_only_action(self):
        controller = self.controller()
        with self.assertRaises(ValueError):
            controller(dict(action='setupImport',path='bad'))
        self.assertFalse(self.select(controller)['failed'])
        for wrong in ('file.txt','bad.zip','archive.bin'):
            file = self.home/wrong
            file.write_bytes(b'invalid')
            state = self.select(controller,file)
            self.assertTrue(state['failed'],state)
            self.assertNotIn(str(self.home),str(state))
        self.assertTrue(self.select(controller,self.pack(),self.box)['failed'])
        self.assertFalse(self.engine.exists())

    def test_permission_and_busy_files_have_guidance(self):
        for code in (5,32,33):
            error = OSError('sensitive')
            error.winerror = code
            with patch.object(bootstrap,'_download',side_effect=error):
                with self.assertRaisesRegex(bootstrap.SetupError,'杀毒软件') as caught:
                    bootstrap.install_reader(self.engine,lambda *_:None,self.cancel)
            self.assertNotIn('sensitive',str(caught.exception))
            self.assertFalse(self.engine.exists())

    def test_published_files_verified_before_reuse(self):
        self.install()
        self.assertTrue(bootstrap.verified_executable(self.engine))
        for name in ('manifest.json','unicorn.dll','nms-engine-cli.exe','third_party/json/LICENSE'):
            file = self.engine/name
            original = file.read_bytes()
            file.write_bytes(original+b'changed')
            self.assertIsNone(bootstrap.verified_executable(self.engine))
            file.write_bytes(original)
        (self.engine/'extra.dll').write_bytes(b'bad')
        self.assertIsNone(bootstrap.verified_executable(self.engine))

    def test_installed_engine_is_never_replaced(self):
        self.install()
        stamp = (self.engine/offline.EXE).stat().st_mtime_ns
        state = settled(self.controller(self.home))
        self.assertTrue(state['engine'],state)
        self.assertFalse(state['failed'],state)
        self.assertEqual((self.engine/offline.EXE).stat().st_mtime_ns,stamp)
        self.network.assert_not_called()

    def test_cancel_during_staging_leaves_nothing(self):
        data = offline.collect((self.pack(),),self.cancel)
        with self.assertRaises(InterruptedError):
            bootstrap.install_reader(self.engine,lambda n,_:self.cancel.set() if n>=85 else None,
                                     self.cancel,supplied=data,offline=True)
        self.assertFalse(self.engine.exists())
        self.assertFalse(list(self.home.glob('.finder-*')))


class RealPack(TestCase):
    def test_release_import(self):
        from tests.live import release_packages
        _, pack = release_packages()
        if os.name!='nt' or not os.environ.get('NMS_ENGINE_PACK') and not pack.is_file():
            self.skipTest('需要 Windows 和已构建的独立引擎包，可设置 NMS_ENGINE_PACK')
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        shutil.copyfile(pack,home/offline.PACK_NAME)
        root = home/'test-cli'
        token = Event()
        payload = offline.collect(offline.discover(home),token,automatic=True)
        with patch.object(mirrors,'_open',side_effect=AssertionError('network')):
            bootstrap.install_reader(root,lambda *_:None,token,supplied=payload,offline=True)
        exe = bootstrap.verified_executable(root)
        self.assertEqual(exe,root/offline.EXE)
        p = subprocess.run([str(exe),'serve'],cwd=root,input=b'{"id":"hello","op":"hello","protocol":1}\n',
                           capture_output=True,timeout=10,check=True)
        report = json.loads(p.stdout)
        self.assertEqual((report['event'],report['version'],report['protocol']),('done',offline.VERSION,1))
