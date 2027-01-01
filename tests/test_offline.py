"""Only synthetic, temporary wheels. Real portable checks are opt-in."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch
from zipfile import ZipFile

from src.adapters import bootstrap, offline
from src.ui import setup
from src.adapters.source import Source
from tests.test_configuration import settled


class OfflineTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.engine = self.home / 'installed'
        self.cancel = Event()
        self.wheels = {}
        self.specs = []
        for index, tag in enumerate(('cp314-cp314-win_amd64', 'cp37-abi3-win_amd64', 'py3-none-any')):
            name = f'test{index}-1.0-{tag}.whl'
            data = BytesIO()
            with ZipFile(data, 'w') as z:
                z.writestr(f'test{index}/__init__.py', b'')
            wheel = data.getvalue()
            self.wheels[name] = wheel
            self.specs.append(('https://files.pythonhosted.org/packages/'+name,len(wheel),sha256(wheel).hexdigest()))
        self.enterContext(patch.object(bootstrap,'WHEELS',self.specs))
        self.enterContext(patch.dict(os.environ, LOCALAPPDATA=str(self.home), NMS_GAME_DIR=str(self.home/'missing')))
        self.network = self.enterContext(patch.object(bootstrap, '_download', side_effect=AssertionError('network')))
        self.smoke = self.enterContext(patch.object(bootstrap, '_check_imports'))
        def runtime(path,*args,**kwargs):
            path.mkdir(parents=True)
            (path/'python.exe').write_bytes(b'test')
        self.enterContext(patch.object(bootstrap,'_runtime',side_effect=runtime))
        self.box = self.home / 'NMS-Engine-Offline-Pack-win64.zip'

    def pack(self, mutate=lambda m:None, extra=None):
        docs={'使用说明.txt':b'readme','licenses/notice.txt':b'license'}
        manifest=offline.manifest(docs)
        mutate(manifest)
        with ZipFile(self.box,'w') as z:
            z.writestr('manifest.json',json.dumps(manifest))
            for name,data in self.wheels.items():
                z.writestr('wheels/'+name,data)
            for name,data in docs.items():
                z.writestr(name,data)
            if extra:
                z.writestr(extra,b'junk')
        return self.box

    def controller(self, auto=None):
        controller=setup.Configuration(self.engine,Source(),self.fail,desktop=auto)
        self.addCleanup(controller.close)
        return controller

    def select(self, controller, *paths):
        with patch.object(setup,'choose_components',return_value=paths):
            controller({'action':'setupImport'})
            return settled(controller)

    def test_valid_pack_is_installed_without_network_or_extracting_docs(self):
        controller=self.controller()
        state=self.select(controller,self.pack())
        self.assertTrue(state['engine'],state)
        self.assertFalse(state['failed'])
        self.assertEqual(len(list(self.engine.rglob('__init__.py'))),5)
        self.assertFalse(list(self.engine.rglob('notice.txt')))
        self.smoke.assert_called_once()
        self.network.assert_not_called()

    def test_auto_exe_directory_and_invalid_decoy(self):
        self.pack()
        (self.home/'NMS-Engine-Offline-Pack-0.zip').write_bytes(b'broken')
        state=settled(self.controller(self.home))
        self.assertTrue(state['engine'],state)
        self.network.assert_not_called()

    def test_wheels_split_between_two_auto_directories(self):
        folder=self.home/'offline_engine'
        folder.mkdir()
        for i,(name,data) in enumerate(self.wheels.items()):
            ((self.home if i else folder)/name).write_bytes(data)
        state=settled(self.controller(self.home))
        self.assertTrue(state['engine'],state)
        self.network.assert_not_called()

    def test_individual_files_remain_in_memory_until_complete(self):
        controller=self.controller()
        for index,(name,data) in enumerate(self.wheels.items()):
            file=self.home/str(index)/name
            file.parent.mkdir()
            file.write_bytes(data)
            state=self.select(controller,file)
            self.assertFalse(state['failed'],state)
            self.assertEqual(len(state['missing']),len(self.wheels)-1-index)
            self.assertEqual(self.engine.exists(),index==2)
        self.assertTrue(state['engine'])
        self.network.assert_not_called()

    def test_auto_pack_in_subfolder(self):
        folder=self.home/'offline_engine'
        folder.mkdir()
        self.pack().rename(folder/self.box.name)
        self.assertTrue(settled(self.controller(self.home))['engine'])
        self.network.assert_not_called()

    def test_partial_import_then_only_download_missing(self):
        controller=self.controller()
        files=[]
        for i,(name,data) in enumerate(self.wheels.items()):
            folder=self.home/str(i)
            folder.mkdir()
            file=folder/name
            file.write_bytes(data)
            files.append(file)
        state=self.select(controller,*files[:2])
        self.assertEqual(state['missing'],[files[2].name])
        self.assertFalse(self.engine.exists())
        self.network.side_effect=None
        self.network.return_value=self.wheels[files[2].name]
        controller(dict(action='setupInstall'))
        self.assertTrue(settled(controller)['engine'])
        self.network.assert_called_once()
        self.assertEqual(self.network.call_args.args[0],self.specs[2])

    def test_native_picker_permission_error_is_actionable(self):
        controller=self.controller()
        with patch.object(setup,'choose_components',side_effect=PermissionError('private')):
            controller(dict(action='setupImport'))
            state=settled(controller)
        self.assertTrue(state['failed'])
        self.assertIn('杀毒软件',state['message'])
        self.assertIn('PermissionError',state['diagnostics'])
        self.assertNotIn('private',str(state))
        self.assertFalse(self.engine.exists())

    def test_single_wheel_picks_up_known_siblings_only(self):
        controller=self.controller()
        for name,data in self.wheels.items():
            file=self.home/name
            file.write_bytes(data)
        (self.home/'unrelated.whl').write_bytes(b'ignore')
        self.assertTrue(self.select(controller,file)['engine'])
        self.network.assert_not_called()

    def test_reject_malformed_tampered_wrong_platform_and_traversal(self):
        controller=self.controller()
        for mutate,extra in [(lambda m:m.update(platform='linux'),None),
                             (lambda m:m.update(python='cp313'),None),
                             (lambda m:m['components'][0].update(sha256='f'*64),None),
                             (lambda m:m['components'].pop(),None),
                             (lambda m:None,'../escape'),
                             (lambda m:None,'licenses/../escape')]:
            state=self.select(controller,self.pack(mutate,extra))
            self.assertTrue(state['failed'],state)
            self.assertFalse(self.engine.exists())
        self.box.write_bytes(b'not a zip')
        self.assertTrue(self.select(controller,self.box)['failed'])
        name=next(iter(self.wheels))
        self.wheels[name]=b'x'*len(self.wheels[name])
        self.assertTrue(self.select(controller,self.pack())['failed'])
        self.assertFalse((self.home/'escape').exists())
        self.network.assert_not_called()
        self.smoke.assert_not_called()

    def test_invalid_wheel_and_host_only_action(self):
        controller=self.controller()
        with self.assertRaises(ValueError):
            controller(dict(action='setupImport',path='bad'))
        self.assertFalse(self.select(controller)['failed'])
        name=next(iter(self.wheels))
        for wrong in ('file.txt','bad.whl',name.replace('amd64','arm64'),name.replace('314','313'),name):
            file=self.home/wrong
            file.write_bytes(b'invalid')
            state=self.select(controller,file)
            self.assertTrue(state['failed'],state)
            self.assertNotIn(str(self.home),str(state))
        self.assertFalse(self.engine.exists())

    def test_permission_and_busy_files_have_guidance(self):
        for code in (5,32):
            error=OSError('sensitive')
            error.winerror=code
            with patch.object(bootstrap,'_prepare',side_effect=error):
                with self.assertRaisesRegex(bootstrap.SetupError,'杀毒软件') as caught:
                    bootstrap.install_reader(self.engine,lambda *args:None,self.cancel)
            self.assertNotIn('sensitive',str(caught.exception))
            self.assertFalse(self.engine.exists())

    def test_no_engine_published_when_import_probe_fails(self):
        self.smoke.side_effect=bootstrap.IntegrityError('组件不能启动')
        state=self.select(self.controller(),self.pack())
        self.assertTrue(state['failed'])
        self.assertFalse(self.engine.exists())
        self.assertFalse(list(self.home.glob('.finder-*')))

    def test_installed_engine_is_never_replaced(self):
        self.engine.mkdir()
        (self.engine/'worker.py').write_bytes(b'old')
        self.pack()
        state=settled(self.controller(self.home))
        self.assertTrue(state['engine'])
        self.assertEqual((self.engine/'worker.py').read_bytes(),b'old')
        self.smoke.assert_not_called()
