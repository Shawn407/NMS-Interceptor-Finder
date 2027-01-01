"""Import components from local files. Never run an installer or unpack a user archive to disk."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED
from zlib import error as ZlibError

from . import bootstrap
from .bootstrap import IntegrityError, _check
if __package__.startswith('src.'):
    from ..release import VERSION
else:
    from release import VERSION


PACK_NAME = 'NMS-Engine-Offline-Pack-win64.zip'
_MAX_PACK = 128 * 1024 * 1024
_WRONG = '离线包内容与当前桌面版不符，请下载配套的 Windows 64 位离线组件包。'


def specs():
    return {s[0].rsplit('/', 1)[-1]: s for s in bootstrap.WHEELS}


def _component(name, spec):
    package, version, python, abi, platform = name[:-4].split('-')
    return dict(name=package, version=version, filename=name, python=python, abi=abi,
                platform=platform, size=spec[1], sha256=spec[2])


def manifest(documents):
    return dict(format=1, appVersion=VERSION, platform='win_amd64', python='cp314',
                components=[_component(name, spec) for name, spec in specs().items()],
                documents={name: dict(size=len(data), sha256=sha256(data).hexdigest())
                           for name, data in documents.items()})


def _local(path):
    if (not path.is_absolute() or '..' in path.parts or
            (os.name == 'nt' and not re.fullmatch('[A-Za-z]:', path.drive)) or
            path.resolve(strict=True) != path or path.is_symlink()):
        raise IntegrityError('请选择本机磁盘上的原始文件，不能使用快捷方式、链接或网络路径。')
    return path


def _read(file, length, cancel):
    contents = bytearray()
    while len(contents) <= length:
        _check(cancel)
        piece = file.read(min(256 * 1024, length + 1 - len(contents)))
        if not piece:
            break
        contents.extend(piece)
    if len(contents) != length:
        raise IntegrityError('组件大小不符，请确认文件已完整下载。')
    return bytes(contents)


def _checked(data, digest):
    if sha256(data).hexdigest() != digest:
        raise IntegrityError('离线文件 SHA-256 校验失败，请重新下载原始文件。')
    return data


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise IntegrityError(_WRONG)
    return result


def _bundle(path, cancel):
    if _local(path).stat().st_size > _MAX_PACK:
        raise IntegrityError('离线包过大，请核对下载的文件。')
    known = specs()
    with ZipFile(path) as z:
        infos = z.infolist()
        if (len(infos) > 128 or len({p.filename.casefold() for p in infos}) != len(infos)
                or sum(p.file_size for p in infos) > _MAX_PACK
                or any(p.orig_filename != p.filename or p.is_dir() or p.flag_bits & 1
                       or p.compress_type not in (ZIP_DEFLATED, ZIP_STORED)
                       or stat.S_ISLNK(p.external_attr >> 16) for p in infos)):
            raise IntegrityError(_WRONG)
        def member(name, size):
            info = z.getinfo(name)
            if info.file_size != size:
                raise IntegrityError(_WRONG)
            with z.open(info) as stream:
                return _read(stream, size, cancel)

        size = z.getinfo('manifest.json').file_size
        if size > 65536:
            raise IntegrityError(_WRONG)
        m = json.loads(member('manifest.json', size), object_pairs_hook=_unique)
        if not isinstance(m, dict) or m.get('platform') != 'win_amd64' or m.get('python') != 'cp314':
            raise IntegrityError('需要 Windows x64、Python 3.14 的配套组件包。')
        # The application pins every executable byte. A replacement manifest
        # cannot change the accepted filename, ABI, length or hash.
        docs = m.get('documents')
        if not isinstance(docs, dict) or '使用说明.txt' not in docs:
            raise IntegrityError(_WRONG)
        expected = manifest({})
        if dict(m, documents={}) != expected:
            raise IntegrityError(_WRONG)
        allowed = {'manifest.json', *docs, *('wheels/' + n for n in known)}
        if set(z.namelist()) != allowed:
            raise IntegrityError(_WRONG)
        # Licence and source materials are checksummed only, never installed.
        for name, item in docs.items():
            if name != '使用说明.txt' and not re.fullmatch(
                    r'(?:licenses|sources)/(?:[A-Za-z0-9_][A-Za-z0-9_.-]*/)*[A-Za-z0-9_][A-Za-z0-9_.-]*', name):
                raise IntegrityError(_WRONG)
            if not isinstance(item, dict) or type(item.get('size')) is not int or not 0 <= item['size'] <= _MAX_PACK:
                raise IntegrityError(_WRONG)
            _checked(member(name, item['size']), item['sha256'])
        return {n: _checked(member('wheels/' + n, s[1]), s[2]) for n, s in known.items()}


def load_pack(path, cancel):
    try:
        return _bundle(path, cancel)
    except (BadZipFile, ZlibError, KeyError, ValueError, UnicodeError, EOFError, RecursionError,
            NotImplementedError, OverflowError) as exc:
        raise IntegrityError('离线包损坏或缺少校验清单，请选择完整的组件 ZIP，不要选择主程序包。') from exc


def wheel(path, cancel):
    name = path.name
    known = specs()
    if name not in known:
        if name.split('-')[0].lower() not in {n.split('-')[0] for n in known}:
            raise IntegrityError('不支持这个组件，请选择下载列表中的原始 .whl 文件。')
        raise IntegrityError('组件版本、架构或 Python 接口不匹配。请按列表下载 Windows x64 对应的原始文件，不要改名。')
    _, size, digest = known[name]
    if _local(path).stat().st_size != size:
        raise IntegrityError('组件大小不符，请确认文件已完整下载。')
    with path.open('rb') as stream:
        return _checked(_read(stream, size, cancel), digest)


def discover(folder):
    """Only look beside the desktop launcher and one designated subdirectory."""
    paths = []
    names = specs()
    for location in (folder, folder / 'offline_engine'):
        if location.is_symlink() or (hasattr(location,'is_junction') and location.is_junction()):
            continue
        if not location.is_dir():
            continue
        for path in _local(location).iterdir():
            label = path.name.casefold()
            if (path.name in names or (label.startswith('nms-engine-offline-pack') and label.endswith('.zip'))):
                paths.append(path)
    return tuple(sorted(paths, key=lambda p:(p.name != PACK_NAME, p.name)))


def collect(paths, cancel, *, automatic=False):
    """Explicit imports fail closed. An invalid adjacent archive cannot hide a valid one."""
    packs = [p for p in paths if p.suffix.lower() == '.zip']
    if not automatic and packs and len(paths) != 1:
        raise IntegrityError('请单独选择一个组件 ZIP，或同时选中多个 .whl 文件。')
    problem = None
    for path in packs:
        try:
            return load_pack(path, cancel)
        except InterruptedError:
            raise
        except (OSError, IntegrityError) as exc:
            if not automatic:
                raise
            problem = exc
    result = {}
    for path in paths:
        if path in packs:
            continue
        try:
            result[path.name] = wheel(path, cancel)
        except InterruptedError:
            raise
        except (OSError, IntegrityError) as exc:
            if not automatic:
                raise
            problem = exc
    if not automatic and len(paths) == 1 and result:
        for name in specs().keys() - result.keys():
            sibling = paths[0].with_name(name)
            if sibling.is_file():
                result[name] = wheel(sibling, cancel)
    if problem and len(result) != len(specs()):
        raise problem
    return result
