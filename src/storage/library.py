"""Player-selected copies, stored independently of project lifetimes."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from uuid import uuid4

from .projects import _check


class Library:
    def __init__(self, root):
        self.root = Path(root).absolute()
        self.folder = self.root / 'library'
        self.db = self.folder / 'library.sqlite'

    def _exists(self):
        return (_check(self.root, missing=True) and _check(self.folder, missing=True)
                and _check(self.db, directory=False, missing=True))

    def _connect(self, create=False):
        if create:
            self.root.mkdir(parents=True, exist_ok=True)
            _check(self.root)
            self.folder.mkdir(exist_ok=True)
        if not self._exists() and not create:
            raise ValueError('收藏不存在')
        for suffix in ('-journal', '-shm', '-wal'):
            _check(self.db.with_name(self.db.name + suffix), directory=False, missing=True)
        return sqlite3.connect(self.db)

    def list(self):
        if not self._exists():
            return []
        with closing(self._connect()) as cx:
            return [dict(json.loads(data), uid=uid, status=status)
                    for uid, status, data in cx.execute(
                        'SELECT uid,status,data FROM favorites ORDER BY rowid DESC')]

    def add(self, hit):
        key = [hit.get('source'), hit['build'], hit['environment'], hit['portal'], hit['seed']]
        if hit.get('site'):
            key.append(hit['site']['siteSeed'])
        identity = json.dumps(key, sort_keys=True, allow_nan=False)
        data = json.dumps({k: v for k, v in hit.items() if k not in ('uid', 'status')},
                          ensure_ascii=False, allow_nan=False)
        with closing(self._connect(True)) as cx, cx:
            cx.execute('CREATE TABLE IF NOT EXISTS favorites (uid TEXT PRIMARY KEY, '
                       'identity TEXT UNIQUE, status TEXT NOT NULL, data TEXT NOT NULL)')
            cx.execute('INSERT INTO favorites VALUES (?,?,?,?) ON CONFLICT(identity) DO NOTHING',
                       (uuid4().hex, identity, '离线已核验', data))
            return cx.execute('SELECT uid FROM favorites WHERE identity=?', (identity,)).fetchone()[0]

    def mark(self, uid, status):
        if status not in ('玩家已到访', '报告异常', '离线已核验'):
            raise ValueError('不支持的收藏状态')
        with closing(self._connect()) as cx, cx:
            if not cx.execute('UPDATE favorites SET status=? WHERE uid=?', (status, uid)).rowcount:
                raise ValueError('收藏不存在')

    def remove(self, uid):
        with closing(self._connect()) as cx, cx:
            if not cx.execute('DELETE FROM favorites WHERE uid=?', (uid,)).rowcount:
                raise ValueError('收藏不存在')
