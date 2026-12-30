"""Isolated SQLite tests using a synthetic provider and existing design presets."""
from contextlib import closing
from copy import deepcopy
import os
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, sleep
import unittest

from src.adapters.source import Source
from src.core.design import blank
from src.main import serve
from tests.test_jobs import Provider


class Blueprints(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.root = Path(folder, '测试 蓝图')
        self.provider = Provider()
        self.source = Source(self.provider, 'test', 'test', True)

    def server(self):
        return serve(lambda _: None, self.root, self.source)

    def wait_done(self, api, pid):
        deadline = monotonic()+5
        while api(dict(action='status', id=pid))['status'] == 'running':
            self.assertLess(monotonic(), deadline)
            sleep(.01)
        self.assertEqual(api(dict(action='status', id=pid))['status'], 'done')

    def test_design_roundtrip_and_same_name(self):
        with self.server() as s:
            api = s.dispatch
            self.assertEqual(api(dict(action='blueprints')), {'items': []})
            self.assertFalse(self.root.exists())
            preset = api(dict(action='init'))['presets'][0]
            doc = api(dict(action='check', doc=preset))['doc']
            doc['search']['scope'] = dict(kind='manualCenter', center=[4, 10, 2], radius=0)
            dirty = dict(doc, job={'done': 42}, seed=99, progress={'count': 88}, hits=['ignore'])
            item = api(dict(action='saveBlueprint', id=None, doc=dirty))
            self.assertRegex(item['id'], '^[a-f0-9]{32}$')
            self.assertEqual(item['doc'], doc)
            duplicate = api(dict(action='saveBlueprint', id=None, doc=doc))
            self.assertNotEqual(duplicate['id'], item['id'])
            edit = deepcopy(doc)
            edit['name'] = '只修改第二份'
            edit['design']['pose'] = 'parked'
            updated = api(dict(action='saveBlueprint', id=duplicate['id'], doc=edit))
            self.assertEqual(updated, dict(id=duplicate['id'], doc=edit))
            self.assertEqual({p.name for p in self.root.iterdir()}, {'blueprints'})
        with self.server() as s:
            api = s.dispatch
            self.assertEqual(api(dict(action='blueprints'))['items'],
                             [dict(item, name=doc['name']), dict(updated, name=edit['name'])])
            api(dict(action='deleteBlueprint', id=item['id']))
            self.assertEqual(api(dict(action='blueprints'))['items'], [dict(updated, name=edit['name'])])
            with self.assertRaises(ValueError):
                api(dict(action='saveBlueprint', id=item['id'], doc=doc))

    def test_concurrent_tasks_are_snapshots(self):
        self.provider.gate.clear()
        with self.server() as s:
            api = s.dispatch
            design = blank()
            design['search']['batchSize'] = 6
            bp = api(dict(action='saveBlueprint', id=None, doc=design))
            ids = [api(dict(action='start', doc=bp['doc']))['id'] for _ in range(2)]
            self.assertEqual(len(set([*ids, bp['id']])), 3)
            initial = [api.store.get(pid) for pid in ids]
            changed = deepcopy(bp['doc'])
            changed['name'] = '下一艘'
            changed['filter']['must'] = ['jets.3']
            changed['search']['batchSize'] = 1
            api(dict(action='saveBlueprint', id=bp['id'], doc=changed))
            api(dict(action='deleteBlueprint', id=bp['id']))
            self.assertFalse(self.provider.gate.is_set())
            for pid, before in zip(ids, initial):
                self.assertEqual(api.store.get(pid), before)
                self.assertEqual(api.jobs.status(pid)['status'], 'running')
            self.provider.gate.set()
            for pid in ids:
                self.wait_done(api, pid)
                saved = api(dict(action='open', id=pid))
                self.assertEqual(saved['doc'], bp['doc'])
                self.assertEqual(saved['count'], 6)

    def test_legacy_task_and_library_untouched(self):
        with self.server() as s:
            api = s.dispatch
            self.provider.valid = True
            doc = blank()
            doc['search']['batchSize'] = 2
            pid = api(dict(action='start', doc=doc))['id']
            self.wait_done(api, pid)
            first = api.store.get(pid)['hits'][0]
            api(dict(action='collect', id=pid, portal=first['portal']))
            self.provider.gate.clear()
            api(dict(action='start', id=pid, doc=doc))
            api(dict(action='pause', id=pid))
            self.assertFalse((self.root/'blueprints').exists())
            files = [self.root/'projects'/pid/'state.sqlite', api.library.db]
            before = [p.read_bytes() for p in files]
        with self.server() as s:
            api = s.dispatch
            self.assertEqual(api(dict(action='blueprints'))['items'], [])
            old = api(dict(action='open', id=pid))
            self.assertEqual(old['job']['status'], 'paused')
            bp = api(dict(action='saveBlueprint', id=None, doc=old['doc']))
            api(dict(action='saveBlueprint', id=bp['id'], doc=dict(bp['doc'], name='另存')))
            api(dict(action='deleteBlueprint', id=bp['id']))
            self.assertEqual([p.read_bytes() for p in files], before)
            self.assertEqual(api(dict(action='library'))['items'][0]['portal'], first['portal'])
            api(dict(action='resume', id=pid))
            self.wait_done(api, pid)
            self.assertEqual(api(dict(action='open', id=pid))['count'], 4)

    def test_bad_requests_and_failed_write(self):
        with self.server() as s:
            api = s.dispatch
            saved = api(dict(action='saveBlueprint', id=None, doc=blank()))
            key = saved['id']
            for bad in ('', 0, False, [], '../', key+'/', 'Z'*32, '0'*32):
                with self.assertRaises(ValueError):
                    api(dict(action='saveBlueprint', id=bad, doc=blank()))
                with self.assertRaises(ValueError):
                    api(dict(action='deleteBlueprint', id=bad))
            for request in (dict(action='deleteBlueprint', id=None), dict(action='saveBlueprint', id=key),
                            dict(action='saveBlueprint', id=key, doc=dict(blank(), schemaVersion=10)),
                            dict(action='blueprints', path='other')):
                with self.assertRaises(ValueError):
                    api(request)
            db = self.root/'blueprints'/'blueprints.sqlite'
            with closing(sqlite3.connect(db)) as cx:
                cx.execute("CREATE TRIGGER fail AFTER UPDATE ON blueprints BEGIN SELECT RAISE(ABORT, 'test'); END")
            with self.assertRaises(ValueError):
                api(dict(action='saveBlueprint', id=key, doc=dict(blank(), name='未成功的修改')))
            self.assertEqual(api(dict(action='blueprints'))['items'], [dict(saved, name=saved['doc']['name'])])

    def test_link_protection(self):
        with self.server() as s:
            api = s.dispatch
            key = api(dict(action='saveBlueprint', id=None, doc=blank()))['id']
            db = self.root/'blueprints'/'blueprints.sqlite'
            outside = self.root/'other'
            os.link(db, outside)
            original = outside.read_bytes()
            with self.assertRaises(ValueError):
                api(dict(action='deleteBlueprint', id=key))
            outside.unlink()
            outside.write_bytes(b'untouched')
            for suffix in ('-journal', '-shm', '-wal'):
                side = db.with_name(db.name+suffix)
                os.link(outside, side)
                with self.assertRaises(ValueError):
                    api(dict(action='saveBlueprint', id=key, doc=blank()))
                side.unlink()
            self.assertEqual(outside.read_bytes(), b'untouched')
            self.assertEqual(db.read_bytes(), original)

    def test_linked_folder(self):
        self.root.mkdir()
        outside = self.root/'other'
        outside.mkdir()
        if os.name == 'nt':
            subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                            'New-Item -ItemType Junction -Path blueprints -Target (Resolve-Path other).Path'],
                           check=True, cwd=self.root, capture_output=True)
        else:
            (self.root/'blueprints').symlink_to(outside, target_is_directory=True)
        with self.server() as s:
            with self.assertRaises(ValueError):
                s.dispatch(dict(action='saveBlueprint', id=None, doc=blank()))
        self.assertEqual(list(outside.iterdir()), [])
