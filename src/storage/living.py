"""Independent, bounded project snapshots. Volatile draws never enter SQLite."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from .projects import _check


class LivingStore:
    def __init__(self,root):
        self.root=Path(root).absolute()
        self.db=self.root/'living.sqlite'

    def _connect(self,write=False):
        if write:
            self.root.mkdir(parents=True,exist_ok=True)
        _check(self.root)
        _check(self.db,directory=False,missing=write)
        for suffix in ('-journal','-wal','-shm'):
            _check(self.db.with_name(self.db.name+suffix),directory=False,missing=True)
        return sqlite3.connect(self.db)

    def records(self,kind,uid=None):
        if not _check(self.root,missing=True) or not _check(self.db,directory=False,missing=True):
            return []
        sql='SELECT data FROM records WHERE kind=?'
        args=[kind]
        if uid is not None:
            sql+=' AND uid=?'
            args.append(uid)
        with closing(self._connect()) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='records'").fetchone():
                return []
            return [json.loads(r[0]) for r in db.execute(sql+' ORDER BY rowid DESC',args)]

    def save(self,kind,item):
        value=json.dumps(item,ensure_ascii=False,allow_nan=False,separators=(',',':'))
        with closing(self._connect(True)) as db, db:
            db.execute('CREATE TABLE IF NOT EXISTS records(kind TEXT,uid TEXT,data TEXT,PRIMARY KEY(kind,uid))')
            db.execute('INSERT INTO records VALUES(?,?,?) ON CONFLICT(kind,uid) DO UPDATE SET data=excluded.data',
                       (kind,item['id'],value))

    def delete(self,kind,uid):
        with closing(self._connect()) as db, db:
            if not db.execute('DELETE FROM records WHERE kind=? AND uid=?',(kind,uid)).rowcount:
                raise ValueError('没有找到该记录')
