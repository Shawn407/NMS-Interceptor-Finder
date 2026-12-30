"""Synthetic hits, independent on-disk library."""
from pathlib import Path
import os
import tempfile
import unittest

from src.storage.library import Library


class Favourites(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / '收藏 测试'
        self.lib = Library(self.root)
        self.hit = dict(status='离线已核验', source='test', build=1, environment='test',
                        portal='100100000000', seed='0x0000000000000001', parts=['test'])

    def test_independent(self):
        self.assertEqual(self.lib.list(), [])
        self.assertFalse(self.root.exists())
        self.lib.add(self.hit)
        self.hit['parts'].clear()
        saved, = Library(self.root).list()
        self.assertEqual(saved['parts'], ['test'])
        self.assertNotIn('uid', self.hit)
        uid = saved['uid']
        for state in ('玩家已到访', '报告异常', '离线已核验'):
            self.lib.mark(uid, state)
            self.lib.add(self.hit)
            self.assertEqual(self.lib.list(), [dict(saved, status=state)])
        with self.assertRaises(ValueError):
            self.lib.mark(uid, '待核验')
        self.lib.remove(uid)
        self.assertEqual(self.lib.list(), [])
        with self.assertRaises(ValueError):
            self.lib.mark(uid, '报告异常')

    def test_identity(self):
        self.lib.add(self.hit)
        for field in ('source', 'build', 'environment', 'portal', 'seed'):
            self.lib.add(dict(self.hit, **{field: 'other'}))
        self.assertEqual(len({h['uid'] for h in self.lib.list()}), 6)

    def test_reject_link(self):
        self.lib.add(self.hit)
        path, = (self.root / 'library').iterdir()
        os.link(path, self.root / 'outside')
        with self.assertRaises(ValueError):
            self.lib.list()
