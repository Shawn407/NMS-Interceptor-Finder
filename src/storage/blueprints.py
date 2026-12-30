"""Player-saved designs. Tasks and favorites have separate ownership and files."""
from contextlib import closing, contextmanager
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from .projects import _check


def _validate(key):
    if not isinstance(key, str) or not re.fullmatch('[0-9a-f]{32}', key):
        raise ValueError('蓝图编号无效')


class Blueprints:
    def __init__(self, root):
        self.root = Path(root).absolute()
        self.folder = self.root / 'blueprints'
        self.db = self.folder / 'blueprints.sqlite'

    def _exists(self, create):
        if create:
            self.root.mkdir(parents=True, exist_ok=True)
            _check(self.root)
            self.folder.mkdir(exist_ok=True)
        if not (_check(self.root, missing=True) and _check(self.folder, missing=True)):
            return False
        if self.folder.resolve(strict=True).parent != self.root.resolve(strict=True):
            raise ValueError('蓝图目录越界')
        for suffix in ('-journal', '-wal', '-shm'):
            _check(self.db.with_name(self.db.name + suffix), directory=False, missing=True)
        return _check(self.db, directory=False, missing=True)

    @contextmanager
    def _open(self, *, write=False, create=False):
        try:
            exists = self._exists(create)
            if not exists and not create:
                if write:
                    raise ValueError('蓝图已不存在，请刷新列表')
                yield None
                return
            mode = 'rwc' if create else 'rw'
            with closing(sqlite3.connect(self.db.as_uri()+'?mode='+mode, uri=True)) as cx, cx:
                if write:
                    cx.execute('BEGIN IMMEDIATE')
                version, = cx.execute('PRAGMA user_version').fetchone()
                if create and version == 0 and not cx.execute('SELECT 1 FROM sqlite_master').fetchone():
                    cx.execute('CREATE TABLE blueprints (id TEXT PRIMARY KEY, doc TEXT NOT NULL)')
                    cx.execute('PRAGMA user_version=1')
                elif version != 1:
                    raise ValueError('蓝图库版本不兼容，请保留原文件')
                yield cx
        except (sqlite3.Error, OSError):
            raise ValueError('无法读写蓝图库，请检查磁盘或文件占用') from None

    def list(self):
        with self._open() as cx:
            if cx is None:
                return []
            items = []
            for key, raw in cx.execute('SELECT id, doc FROM blueprints ORDER BY rowid'):
                _validate(key)
                doc = json.loads(raw)
                items.append(dict(id=key, name=doc['name'], doc=doc))
            return items

    def save(self, key, doc):
        create = key is None
        if create:
            key = uuid4().hex
        else:
            _validate(key)
        raw = json.dumps(doc, allow_nan=False, ensure_ascii=False, separators=(',', ':'))
        with self._open(write=True, create=create) as cx:
            if create:
                cx.execute('INSERT INTO blueprints (id, doc) VALUES (?, ?)', (key, raw))
            elif cx.execute('UPDATE blueprints SET doc=? WHERE id=?', (raw, key)).rowcount != 1:
                raise ValueError('蓝图已不存在，可另存为新蓝图')
        return key

    def delete(self, key):
        _validate(key)
        with self._open(write=True) as cx:
            if cx.execute('DELETE FROM blueprints WHERE id=?', (key,)).rowcount != 1:
                raise ValueError('蓝图已不存在，请刷新列表')
