"""The reader must be installable from reviewed source without a local configuration."""
import os
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from src.adapters.private import installed_source
from src.adapters.installation import verify_build


class EngineExport(TestCase):
    def test_no_in_process_emulator(self):
        import ast
        root = Path(__file__).resolve().parents[1]
        for path in (root/'src').rglob('*.py'):
            for node in ast.walk(ast.parse(path.read_bytes())):
                if isinstance(node, ast.Import):
                    names = [item.name for item in node.names]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or '']
                else:
                    continue
                self.assertFalse(any(n.split('.')[0]=='unicorn' for n in names), path)
        self.assertFalse(any(p.suffix.lower() in ('.exe','.dll','.whl') for p in (root/'src').rglob('*')))

    def test_no_overwrite(self):
        from scripts.setup_engine import install
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            (folder / 'keep').write_text('unchanged')
            with self.assertRaises(FileExistsError):
                install(folder)
            self.assertEqual([p.name for p in folder.iterdir()], ['keep'])

    def test_unverified_engine_cannot_disable_workshop(self):
        from src.adapters import private
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root/'nms-engine-cli.exe').write_bytes(b'bad')
            model = Mock()
            model.request.return_value = dict(build=private.BUILD,manifest=private.BANKS)
            model.rows = [dict(options=range(4)) for _ in range(99)]+[dict(options=range(11))]
            with patch('src.adapters.glyphs.load',return_value={}), \
                 patch.object(private,'find_game',return_value=root), patch.object(private,'verify_build'), \
                 patch.object(private,'LocalModel',return_value=model):
                source = installed_source(root)
            self.assertEqual(source.status,'resources')
            self.assertIs(source.model, model)
            self.assertIsNone(source.provider)

    def test_missing_and_unrecognised_build(self):
        with tempfile.TemporaryDirectory() as name, patch.dict(os.environ, NMS_GAME_DIR=name):
            root = Path(name)
            self.assertEqual(installed_source(root).status, 'offline')
            (root / 'worker.py').touch()
            self.assertEqual(installed_source(root).status, 'offline')
            (root / 'Binaries').mkdir()
            (root / 'Binaries/NMS.exe').touch()
            (root / 'GAMEDATA/PCBANKS').mkdir(parents=True)
            with self.assertRaises(ValueError):
                verify_build(root)
            self.assertEqual(installed_source(root).status, 'incompatible')
