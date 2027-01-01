"""First-use behaviour. These tests never open a browser, native dialog or real installation."""
import http.client
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
import unittest
from unittest.mock import Mock, patch

from src.adapters.source import Source
from src.main import serve
from src.ui import setup


def settled(controller):
    limit = monotonic() + 5
    while monotonic() < limit:
        result = controller.status()
        if not result['busy']:
            return result
        sleep(.01)
    raise AssertionError('configuration did not finish')


class FirstUse(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.engine = self.home / 'reader'
        self.game = self.home / '目录 with spaces'
        (self.game / 'Binaries').mkdir(parents=True)
        (self.game / 'Binaries/NMS.exe').touch()
        (self.game / 'GAMEDATA/PCBANKS').mkdir(parents=True)
        env = patch.dict(os.environ, LOCALAPPDATA=temp.name, NMS_GAME_DIR=str(self.home / 'missing'))
        env.start()
        self.addCleanup(env.stop)
        self.activate = Mock()
        self.setup = setup.Configuration(self.engine, Source(), self.activate)
        self.addCleanup(self.setup.close)

    def test_only_fixed_url_allowed_and_cannot_be_placed_in_webview(self):
        with patch.object(os, 'startfile', create=True) as launch:
            with self.assertRaises(ValueError):
                self.setup({'action':'openGithub','url':'https://example.org'})
            launch.assert_not_called()
            self.assertTrue(self.setup({'action':'openGithub'})['opened'])
            launch.assert_called_once_with('https://github.com/Shawn407/NMS-Interceptor-Finder')
            launch.side_effect = OSError('internal error')
            self.assertFalse(self.setup({'action':'openGithub'})['opened'])

    def test_choice_is_persisted_without_disclosing_paths(self):
        with patch('src.adapters.installation._choose',return_value=str(self.game)), \
                patch.object(setup,'verify_build') as check:
            with self.assertRaises(ValueError):
                self.setup(dict(action='setupChoose',path=str(self.game)))
            self.setup({'action':'setupChoose'})
            state = settled(self.setup)
            self.assertTrue(state['game'])
            self.assertFalse(state['ready'])
            self.assertFalse(state['engine'])
            self.assertNotIn(str(self.home),str(state))
            check.assert_called_with(self.game)
            del os.environ['NMS_GAME_DIR']
            setup.restore_game()
            self.assertEqual(Path(os.environ['NMS_GAME_DIR']),self.game)
            self.activate.assert_not_called()

    def test_game_choice_can_enable_model_without_cli_or_download(self):
        resources = Mock(status='resources')
        with patch('src.adapters.installation._choose',return_value=str(self.game)), \
             patch.object(setup,'verify_build'), \
             patch.object(setup,'installed_source',return_value=resources), \
             patch.object(setup,'install_reader') as download:
            self.setup(dict(action='setupChoose'))
            state = settled(self.setup)
        self.assertTrue(state['game'])
        self.assertTrue(state['resources'])
        self.assertFalse(state['engine'])
        self.assertFalse(state['ready'])
        self.assertEqual(state['revision'],1)
        self.activate.assert_called_once_with(resources)
        download.assert_not_called()

    def test_browser_links_are_for_the_independent_engine_only(self):
        with patch.dict(os.environ,NMS_ENGINE_MIRRORS='https://gitee.com/release/NMS-Engine-CLI-win64.zip'):
            links = self.setup.status()['components']
        self.assertEqual([item['filename'] for item in links], ['NMS-Engine-CLI-win64.zip'])
        self.assertEqual(links[0]['url'],'https://github.com/Shawn407/NMS-Engine-CLI/releases/download/v0.3.0/NMS-Engine-CLI-win64.zip')
        self.assertTrue(links[-1]['url'].startswith('https://github.com/Shawn407/NMS-Engine-CLI/releases/'))

    def test_cancel_unrecognised_build_or_removed_path(self):
        settings = self.home / 'NMS-Interceptor-Finder-Public/settings.json'
        settings.parent.mkdir()
        settings.write_text('{"gameDirectory":"missing"}')
        for value in (None,str(self.home),str(self.game)):
            with patch('src.adapters.installation._choose',return_value=value):
                self.setup({'action':'setupChoose'})
                self.assertFalse(settled(self.setup)['game'])
                self.assertEqual(settings.read_text(),'{"gameDirectory":"missing"}')
        del os.environ['NMS_GAME_DIR']
        setup.restore_game()
        self.assertNotIn('NMS_GAME_DIR',os.environ)

    def test_single_download_retry_and_one_activation(self):
        started, proceed = Event(), Event()
        self.addCleanup(proceed.set)
        def delayed(root, report, cancel):
            report(22, '下载组件')
            started.set()
            proceed.wait(3)
            raise OSError('do not expose this path')

        with patch.object(setup,'install_reader',side_effect=delayed) as download:
            self.setup(dict(action='setupInstall'))
            self.assertTrue(started.wait(2))
            self.assertEqual(self.setup.status()['progress'],22)
            self.assertTrue(self.setup(dict(action='setupInstall'))['busy'])
            self.assertTrue(self.setup(dict(action='setupChoose'))['busy'])
            self.assertEqual(download.call_count,1)
            proceed.set()
            failed=settled(self.setup)
            self.assertTrue(failed['failed'])
            self.assertNotIn('expose',str(failed))
            self.assertFalse(failed['engine'])
        ready = Mock(status='ready')
        os.environ['NMS_GAME_DIR'] = str(self.game)
        with patch.object(setup,'install_reader') as download, patch.object(setup,'installed_source',return_value=ready):
            self.setup(dict(action='setupInstall'))
            success=settled(self.setup)
            self.assertTrue(success['ready'])
            self.assertEqual(success['revision'],1)
            self.assertEqual(success['progress'],100)
            self.setup(dict(action='setupInstall'))
            self.assertEqual(download.call_count,1)
            self.activate.assert_called_once_with(ready)

    def test_close_cancels_before_publish(self):
        started=Event()
        def wait(root, report, cancel):
            started.set()
            if cancel.wait(3):
                raise InterruptedError
        with patch.object(setup,'install_reader',side_effect=wait):
            self.setup(dict(action='setupInstall'))
            self.assertTrue(started.wait(2))
            self.setup.close()
            self.activate.assert_not_called()
            self.assertFalse(self.setup.status()['busy'])

    def test_loopback_protected_configuration(self):
        with serve(lambda _:None,self.home / 'test-data',engine_root=self.engine) as server:
            def post(action, valid=True, **args):
                headers={'Content-Type':'application/json','Origin':'http://'+server.host,
                         'X-Token':server.token if valid else 'wrong'}
                client=http.client.HTTPConnection(server.host,timeout=4)
                try:
                    client.request('POST','/api',json.dumps(dict(action=action,**args)),headers)
                    resp=client.getresponse()
                    return resp.status,json.loads(resp.read())
                finally:
                    client.close()
            self.assertTrue(post('init')[1]['setup']['available'])
            with patch.object(os,'startfile',create=True) as launch:
                for action in ('openGithub','setupChoose','setupInstall','setupImport','setupStatus'):
                    self.assertEqual(post(action,False)[0],403)
                    self.assertEqual(post(action,path='invalid')[0],400)
                launch.assert_not_called()
                self.assertEqual(post('openGithub'), (200, {'opened':True}))
                launch.assert_called_once_with(setup.REPOSITORY)
