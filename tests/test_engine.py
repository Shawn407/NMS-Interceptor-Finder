"""The reader must be installable from reviewed source without a local configuration."""
import os
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch

from src.adapters.private import source_digest, helper_digest, installed_source, PACKAGE_ID
from src.adapters.installation import verify_build


class EngineExport(TestCase):
    def test_allowlist_hash_and_portable_line_endings(self):
        from scripts.setup_engine import sources
        manifest = sources()
        self.assertEqual(source_digest(manifest), PACKAGE_ID)
        self.assertTrue(all(p.suffix == '.py' for p in manifest.values()))
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / 'portable.py'
            path.write_bytes(b'pass\r\n')
            digest = source_digest({'portable.py': path})
            path.write_bytes(b'pass\n')
            self.assertEqual(digest, source_digest({'portable.py': path}))

    def test_no_overwrite(self):
        from scripts.setup_engine import install
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            (folder / 'keep').write_text('unchanged')
            with self.assertRaises(FileExistsError):
                install(folder)
            self.assertEqual([p.name for p in folder.iterdir()], ['keep'])

    def test_modified_sources_or_launcher_refused(self):
        from scripts.setup_engine import sources, copy_sources
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name).resolve()
            exe = folder / 'env/Scripts/python.exe'
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b'test')
            copy_sources(folder, sources())
            self.assertEqual(helper_digest(folder), PACKAGE_ID)
            (folder / 'worker.py').write_bytes(b'pass')
            self.assertNotEqual(helper_digest(folder), PACKAGE_ID)
            exe.write_bytes(b'changed')
            with self.assertRaises(ValueError):
                helper_digest(folder)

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
