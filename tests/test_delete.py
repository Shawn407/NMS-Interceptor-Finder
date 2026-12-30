"""Only exercise temporary projects, copies and exports. All values are synthetic."""
from itertools import islice
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from src.search.sampler import Sampler
from src.storage.projects import Store
from src.storage.library import Library
if __package__:
    from .test_projects import allocated
else:
    from test_projects import allocated


class Delete(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.top = Path(temp.name)
        self.root = self.top / '测试 根'
        self.store = Store(self.root)
        self.a = self.store.create({'name': '同名'}, seed=64)
        self.key = self.a['id']
        self.folder = self.root / 'projects' / self.key
        self.db = self.folder / 'state.sqlite'

    def test_extra_files(self):
        extra = self.folder / 'user.txt'
        extra.write_bytes(b'keep')
        with self.assertRaises(ValueError):
            self.store.delete(self.key)
        self.assertTrue(self.db.is_file())
        self.assertEqual(extra.read_bytes(), b'keep')

    def test_paths_and_hardlink(self):
        for key in ('..', '../library', self.key + '/..', self.folder, 'x' * 32):
            with self.assertRaises(ValueError):
                self.store.delete(key)
        self.assertEqual(self.a, self.store.get(self.key))
        other = self.root / 'protected'
        os.link(self.db, other)
        original = other.read_bytes()
        with self.assertRaises(ValueError):
            self.store.delete(self.key)
        self.assertTrue(self.db.samefile(other))
        self.assertEqual(other.read_bytes(), original)

    def test_project_junction(self):
        key = '0' * 32
        projects = self.folder.parent
        if os.name == 'nt':
            subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                            f'New-Item -ItemType Junction -Path "{key}" '
                            f'-Target (Resolve-Path "{self.key}").Path'],
                           check=True, cwd=projects, capture_output=True)
        else:
            (projects / key).symlink_to(self.folder, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.store.delete(key)
        self.assertTrue((projects / key).samefile(self.folder))
        self.assertEqual(self.a, self.store.get(self.key))

    def test_busy_then_retry(self):
        if os.name == 'nt':
            with self.db.open('rb'):
                with self.assertRaises(ValueError):
                    self.store.delete(self.key)
                self.assertTrue(self.db.is_file())
        self.store.delete(self.key)
        self.assertFalse(self.folder.exists())

    def test_ownership_and_space(self):
        b = self.store.create({'name': '保留'}, seed=5)
        scope = {'kind': 'randomCenter', 'radius': 1}
        sampler = Sampler(b['seed'])
        for key in islice(sampler.keys(scope), 200):
            sampler.settle(key)
        b['progress'] = sampler.dump()
        self.store.save(b)
        hit = dict(source='test', environment='test', build='test',
                   seed='0x0000000000000001', portal='100100000000', status='离线已核验')
        self.a.update(progress={'count': 100}, hits=[hit])
        self.store.save(self.a)
        library = Library(self.root)
        library.add(hit)
        saved = library.list()
        export = self.top / 'test-export.json'
        export.write_bytes(b'{"keep": true}')

        def total():
            return sum(allocated(p) for p in self.top.rglob('*') if p.is_file())

        expected = allocated(self.db)
        self.assertGreater(expected, 0)
        self.assertEqual(self.store.size(self.key), self.db.stat().st_size)
        before = total()
        self.store.delete(self.key)
        with self.assertRaises(ValueError):
            self.store.save(self.a)
        self.assertFalse(self.folder.exists())
        after = total()
        self.assertEqual(before - after, expected)
        print('Delete allocated bytes:', before, '->', after, 'released', expected)
        self.assertEqual(library.list(), saved)
        self.assertEqual(export.read_bytes(), b'{"keep": true}')
        self.assertEqual(self.store.list(), [b])
        other = self.store.get(b['id'])
        resumed = Sampler(other['seed'], other['progress'])
        address = next(resumed.keys(scope))
        self.assertEqual(address, next(sampler.keys(scope)))
        resumed.settle(address)
        other['progress'] = resumed.dump()
        self.store.save(other)
        self.assertEqual(self.store.get(b['id'])['progress']['count'], 201)
        new = self.store.create(self.a['doc'])
        self.assertNotEqual(new['id'], self.key)
        self.assertEqual(Sampler(new['seed'], new['progress']).count, 0)
        self.assertEqual(new['hits'], [])
