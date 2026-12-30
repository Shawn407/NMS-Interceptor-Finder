"""One transactional checkpoint per project. Connections live for one call."""
from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import re
import secrets
import sqlite3
import stat
from uuid import uuid4


def _check(path, *, directory=True, missing=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        if missing:
            return False
        raise ValueError('找不到项目或进度文件') from None
    linked = getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    correct = (stat.S_ISDIR(info.st_mode) if directory else
               stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    if linked or not correct:
        raise ValueError('项目路径含链接、联接点或非预期文件')
    return True


def _encode(record):
    data = {k: record[k] for k in ('doc', 'seed', 'progress', 'job', 'hits')}
    data.update({k: record[k] for k in ('identity', 'stats') if k in record})
    data['hits'] = data['hits'][-100:]
    return json.dumps(data, allow_nan=False, ensure_ascii=False, separators=(',', ':'))


class Store:
    def __init__(self, root):
        self.root = Path(root).absolute()
        self.projects = self.root / 'projects'

    def _base(self, create=False):
        if create:
            self.root.mkdir(parents=True, exist_ok=True)
        if not _check(self.root, missing=True):
            return False
        if create:
            self.projects.mkdir(exist_ok=True)
        return _check(self.projects, missing=True)

    def _folder(self, key):
        if not isinstance(key, str) or not re.fullmatch('[0-9a-f]{32}', key):
            raise ValueError('项目编号无效')
        if not self._base():
            raise ValueError('未找到项目')
        folder = self.projects / key
        _check(folder)
        if folder.resolve(strict=True).parent != self.projects.resolve(strict=True):
            raise ValueError('项目目录越界')
        return folder

    def _connect(self, key):
        path = self._folder(key) / 'state.sqlite'
        _check(path, directory=False)
        for suffix in ('-journal', '-wal', '-shm'):
            _check(path.with_name(path.name + suffix), directory=False, missing=True)
        # Never recreate a removed database when a delayed write arrives.
        return sqlite3.connect(path.as_uri() + '?mode=rw', uri=True)

    def create(self, doc, seed=None):
        if seed is None:
            seed = secrets.randbits(53)
        if type(seed) is not int:
            raise ValueError('项目种子必须是整数')
        key = uuid4().hex
        record = dict(id=key, doc=deepcopy(doc), seed=seed, progress=None, job={},
                      generation=0, hits=[], revision=0)
        payload = _encode(record)
        self._base(create=True)
        (self.projects / key).mkdir()
        db = self._folder(key) / 'state.sqlite'
        with closing(sqlite3.connect(db)) as cx, cx:
            cx.execute('BEGIN IMMEDIATE')
            cx.execute('CREATE TABLE state (singleton INTEGER PRIMARY KEY CHECK(singleton=1), '
                       'revision INTEGER NOT NULL, generation INTEGER NOT NULL, payload TEXT NOT NULL)')
            cx.execute('INSERT INTO state VALUES(1,0,0,?)', (payload,))
            cx.execute('PRAGMA user_version=1')
        return record

    def get(self, key):
        with closing(self._connect(key)) as cx:
            if cx.execute('PRAGMA user_version').fetchone() != (1,):
                raise ValueError('进度版本不兼容，请保留原项目并另建项目')
            row = cx.execute('SELECT revision,generation,payload FROM state WHERE singleton=1').fetchone()
            if row is None:
                raise ValueError('项目检查点缺失')
            revision, generation, data = row
            return dict(json.loads(data), id=key, revision=revision, generation=generation)

    def list(self):
        if not self._base():
            return []
        return [self.get(p.name) for p in sorted(self.projects.iterdir())
                if re.fullmatch('[0-9a-f]{32}', p.name)]

    def _owned_files(self,key):
        folder=self._folder(key)
        names={'state.sqlite','state.sqlite-journal','state.sqlite-shm','state.sqlite-wal'}
        paths=list(folder.iterdir())
        for path in paths:
            if path.name not in names:
                raise ValueError('发现其他文件，未执行删除')
            _check(path,directory=False)
            if path.resolve(strict=True).parent!=folder.resolve(strict=True):
                raise ValueError('文件路径越界')
        return sorted(paths,key=lambda f:f.name=='state.sqlite')

    def size(self,key):
        try:
            return sum(f.stat().st_size for f in self._owned_files(key))
        except OSError:
            raise ValueError('项目正在写入，请稍后重试') from None

    def delete(self,key):
        try:
            folder=self._folder(key)
            paths=self._owned_files(key)
            if paths:
                # The checkpoint must be readable as one of our databases.
                self.get(key)
            for path in self._owned_files(key):
                if self._folder(key)!=path.parent:
                    raise ValueError('项目路径变化')
                _check(path,directory=False)
                path.unlink()
            self._folder(key).rmdir()
        except (sqlite3.Error,OSError):
            raise ValueError('项目待清理。请关闭占用文件的程序后重试') from None

    def save(self, record):
        rev, gen = record['revision'], record['generation']
        if type(rev) is not int or type(gen) is not int:
            raise ValueError('项目版本或任务代次无效')
        payload = _encode(record)
        with closing(self._connect(record['id'])) as cx, cx:
            cx.execute('BEGIN IMMEDIATE')
            if cx.execute('PRAGMA user_version').fetchone() != (1,):
                raise ValueError('进度版本不兼容')
            current = cx.execute('SELECT payload FROM state WHERE singleton=1 AND revision=? '
                                 'AND generation IN (?,?)', (rev, gen, gen - 1)).fetchone()
            if not current or json.loads(current[0])['seed'] != record['seed']:
                raise ValueError('项目已变更或任务已过期，请重新打开')
            cx.execute('UPDATE state SET revision=?, generation=?, payload=? WHERE singleton=1',
                       (rev + 1, gen, payload))
        record['revision'] = rev + 1
        record['hits'] = record['hits'][-100:]
