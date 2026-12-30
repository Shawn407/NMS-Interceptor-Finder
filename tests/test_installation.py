"""Installation discovery with temporary markers only."""
import os
from pathlib import Path
import sys
import tempfile
from contextlib import nullcontext
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.adapters import installation


class Discovery(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, clear=False))
        for key in ('NMS_GAME_DIR', 'ProgramFiles', 'ProgramFiles(x86)'):
            os.environ.pop(key, None)
        self.registry = self.enterContext(patch.object(installation, '_registry', return_value=[]))

    @staticmethod
    def mark(folder):
        (folder / 'Binaries').mkdir(parents=True)
        (folder / 'Binaries' / 'NMS.exe').touch()
        (folder / 'GAMEDATA' / 'PCBANKS').mkdir(parents=True)
        return folder

    def test_explicit_root_and_override(self):
        game = self.mark(self.root / '测试 目录')
        os.environ['NMS_GAME_DIR'] = str(game)
        self.assertEqual(installation.find_game(), game)
        self.assertIsNone(installation.find_game(self.root))
        self.assertEqual(installation.find_game(str(game)), game)
        self.assertIsNone(installation.find_game(''))
        os.environ['NMS_GAME_DIR'] = str(self.root)
        self.assertIsNone(installation.find_game())
        self.registry.assert_not_called()

    def test_choose_or_cancel_without_fallback(self):
        game = self.mark(self.root / 'game')
        os.environ['NMS_GAME_DIR'] = str(game)
        for picked, expected in ((game, game), (self.root, None), (None, None)):
            with patch.object(installation, '_choose', return_value=picked):
                self.assertEqual(installation.find_game(choose=True), expected)
        self.registry.assert_not_called()

    def test_invalid_markers_and_no_game(self):
        self.assertIsNone(installation.find_game())
        self.assertIsNone(installation.find_game('bad\x00name'))
        game = self.mark(self.root / 'game')
        (game / 'Binaries' / 'NMS.exe').unlink()
        self.assertIsNone(installation.find_game(game))
        (game / 'Binaries' / 'NMS.exe').touch()
        (game / 'GAMEDATA' / 'PCBANKS').rmdir()
        self.assertIsNone(installation.find_game(game))

    def test_gog_and_steam_root(self):
        gog = self.mark(self.root / 'GOG' / "No Man's Sky")
        steam = self.root / 'Steam'
        default = self.mark(steam / 'steamapps' / 'common' / "No Man's Sky")
        self.registry.return_value = [('game', self.root), ('game', gog)]
        self.assertEqual(installation.find_game(), gog)
        self.registry.return_value = [('steam', steam)]
        self.assertEqual(installation.find_game(), default)

    def test_multiple_steam_libraries_and_manifest(self):
        steam = self.root / 'Steam'
        apps = steam / 'steamapps'
        apps.mkdir(parents=True)
        library = self.root / 'Second library'
        other = library / 'steamapps'
        target = self.mark(other / 'common' / 'NMS')
        escaped = str(library).replace('\\', '\\\\')
        self.registry.return_value = [('steam', steam)]
        for key in ('path', '2'):
            (apps / 'libraryfolders.vdf').write_text(
                f'"libraryfolders"\n{{\n\t"{key}"  "{escaped}"\n}}\n', encoding='utf-8-sig')
            (other / 'appmanifest_275850.acf').write_text(
                '"AppState"\n{\n"installdir"\t"NMS"\n}', encoding='utf8')
            self.assertEqual(installation.find_game(), target)

    def test_reject_manifest_escape(self):
        steam = self.root / 'Steam'
        apps = steam / 'steamapps'
        (apps / 'common').mkdir(parents=True)
        game = self.mark(apps / 'escaped')
        self.registry.return_value = [('steam', steam)]
        for bad in ('../escaped', '..\\escaped', str(game), 'nested/dir', '..'):
            (apps / 'appmanifest_275850.acf').write_text(
                f'"installdir" "{bad}"', encoding='utf8')
            self.assertIsNone(installation.find_game())

    def test_reject_external_child(self):
        game = self.mark(self.root / 'game')
        with patch.object(Path, 'resolve', autospec=True,
                          side_effect=lambda p, **_: self.root if p.name == 'NMS.exe' else p):
            self.assertIsNone(installation.find_game(game))


class Registry(unittest.TestCase):
    def test_registry_enumeration_without_accessing_machine(self):
        gog = r'SOFTWARE\GOG.com\Games'
        steam = r'SOFTWARE\Valve\Steam'
        keys = {(gog, '1'): {'gameName': 'Unrelated', 'path': 'other'},
                (gog, '2'): {'gameName': "No Man's Sky", 'path': 'gog'},
                ('local', steam): {'InstallPath': 'steam'}}

        def open_key(hive, key, reserved, access):
            if hive == 'local' and key == gog and access == 3:
                return nullcontext(gog)
            if (hive, key) not in keys or access != 3:
                raise FileNotFoundError
            return nullcontext(keys[hive, key])

        registry = SimpleNamespace(
            HKEY_CURRENT_USER='current', HKEY_LOCAL_MACHINE='local',
            KEY_READ=1, KEY_WOW64_32KEY=2, KEY_WOW64_64KEY=4,
            REG_SZ=1, REG_EXPAND_SZ=2, OpenKey=open_key,
            QueryInfoKey=lambda _: (2, 0, 0), EnumKey=lambda _, i: str(i+1),
            QueryValueEx=lambda entry, name: (entry.get(name, ''), 1))
        with patch.object(installation, 'os', SimpleNamespace(name='nt')), \
                patch.dict(sys.modules, winreg=registry):
            self.assertEqual(list(installation._registry()), [('steam', 'steam'), ('game', 'gog')])
