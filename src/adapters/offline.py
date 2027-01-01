"""Authenticate a companion CLI release before touching executable files."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
from zipfile import BadZipFile, ZipFile, ZIP_DEFLATED, ZIP_STORED
from zlib import error as ZlibError

PACK_NAME = 'NMS-Engine-CLI-win64.zip'
VERSION = '0.3.0'
PROTOCOL = 1
EXE = 'nms-engine-cli.exe'
# Generated from the verified independent build by scripts.pin_engine.
RELEASE_URL = 'https://github.com/Shawn407/NMS-Engine-CLI/releases/download/v0.3.0/NMS-Engine-CLI-win64.zip'
PACK_SHA256 = '75d1032f2d9f72bbce28907fb20ba16fb72cb0af79b41b25f9e326df9b32c36a'
MANIFEST_SHA256 = '514f269d77846d238559579f624bb56e4874bd1a2dc4a7429ba0775eff43ef26'
MAX_PACK = 16 * 1024 * 1024
_MAX_MANIFEST = 65536
_REQUIRED = {EXE, 'unicorn.dll', 'LICENSE', 'PROTOCOL.md', 'THIRD_PARTY_NOTICES.md', '使用说明.txt'}
_WRONG = f'请使用配套的 Windows 64 位独立引擎 {PACK_NAME}，不要选择主程序或源码压缩包。'


class SetupError(RuntimeError):
    """Safe, player-facing failure message."""
    def __init__(self, message, diagnostics=()):
        super().__init__(message)
        self.diagnostics = tuple(diagnostics)


class IntegrityError(SetupError):
    pass


def check(cancel):
    if cancel.is_set():
        raise InterruptedError('已取消配置')


def specs():
    return {PACK_NAME: PACK_SHA256}


def local(path, *, strict=True):
    path = Path(path)
    if (not path.is_absolute() or '..' in path.parts or
            (os.name == 'nt' and (not re.fullmatch('[A-Za-z]:', path.drive)
                                  or any(':' in part for part in path.parts[1:]))) or
            path.resolve(strict=strict) != path):
        raise IntegrityError('请选择本机磁盘上的原始文件，不能使用链接或网络路径。')
    if strict and (path.is_symlink() or getattr(path.lstat(),'st_file_attributes',0)
                   & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise IntegrityError('不支持链接或重定向文件。')
    return path


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise IntegrityError(_WRONG)
    return result


def _manifest(raw):
    if len(raw)>_MAX_MANIFEST or sha256(raw).hexdigest()!=MANIFEST_SHA256:
        raise IntegrityError(f'引擎校验清单 SHA-256 不符，请重新下载 v{VERSION} 配套引擎。')
    m = json.loads(raw, object_pairs_hook=_unique)
    if not isinstance(m,dict) or m.get('name')!='NMS-Engine-CLI' or m.get('platform')!='win64':
        raise IntegrityError(_WRONG)
    if m.get('version')!=VERSION or type(m.get('protocol')) is not int or m['protocol']!=PROTOCOL:
        raise IntegrityError(f'引擎版本或通信协议不兼容，请使用 v{VERSION} 的 Windows 64 位引擎。')
    files = m.get('files')
    if not isinstance(files,dict) or not _REQUIRED.issubset(files):
        raise IntegrityError(_WRONG)
    for name,digest in files.items():
        if (not isinstance(digest,str) or not re.fullmatch('[a-f0-9]{64}',digest)
                or name not in _REQUIRED and not re.fullmatch(
                    r'third_party/[A-Za-z0-9_-]+/[A-Za-z0-9_][A-Za-z0-9_.-]*',name)):
            raise IntegrityError(_WRONG)
    return files


def _checked(data,digest):
    if sha256(data).hexdigest()!=digest:
        raise IntegrityError('引擎文件 SHA-256 校验失败，请重新下载完整的引擎包。')
    return data


def unpack(data,cancel):
    """Return only authenticated members, never extract paths supplied by a ZIP."""
    check(cancel)
    if not isinstance(data,bytes) or len(data)>MAX_PACK:
        raise IntegrityError(_WRONG)
    if sha256(data).hexdigest()!=PACK_SHA256:
        raise IntegrityError(f'引擎 ZIP 的 SHA-256 不符。请使用 v{VERSION} 对应的原始 {PACK_NAME}，不要重新压缩。')
    try:
        with ZipFile(BytesIO(data)) as z:
            infos = z.infolist()
            if (len(infos)>128 or len({i.filename.casefold() for i in infos})!=len(infos)
                    or sum(i.file_size for i in infos)>MAX_PACK
                    or any(i.orig_filename!=i.filename or i.is_dir() or i.flag_bits & 1
                           or i.compress_type not in (ZIP_DEFLATED,ZIP_STORED)
                           or stat.S_ISLNK(i.external_attr>>16)
                           or i.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT for i in infos)
                    or z.getinfo('manifest.json').file_size>_MAX_MANIFEST):
                raise IntegrityError(_WRONG)
            raw = z.read('manifest.json')
            files = _manifest(raw)
            if set(z.namelist())!={'manifest.json',*files}:
                raise IntegrityError(_WRONG)
            verified = {'manifest.json':raw}
            for name,digest in files.items():
                check(cancel)
                verified[name] = _checked(z.read(name),digest)
            return verified
    except (BadZipFile,ZlibError,KeyError,ValueError,UnicodeError,EOFError,RecursionError,
            NotImplementedError,OverflowError) as exc:
        raise IntegrityError('离线包损坏或缺少校验清单。'+_WRONG) from exc


def _bounded_file(path,limit):
    if not local(path).is_file() or path.stat().st_size>limit:
        raise IntegrityError(_WRONG)
    with path.open('rb') as stream:
        data = stream.read(limit+1)
    if len(data)>limit:
        raise IntegrityError(_WRONG)
    return data


def verified_executable(root):
    """Recheck the published tree before launching a new process."""
    try:
        root = local(root)
        files = _manifest(_bounded_file(root/'manifest.json',_MAX_MANIFEST))
        # Do not permit unlisted sibling DLLs to affect the loader.
        allowed = {'manifest.json',*(name.split('/')[0] for name in files)}
        if {p.name for p in root.iterdir()}!=allowed:
            return None
        remaining = MAX_PACK
        for name,digest in files.items():
            data = _bounded_file(root/name,remaining)
            _checked(data,digest)
            remaining -= len(data)
        return root/EXE
    except (OSError,ValueError,RuntimeError):
        return None


def load_pack(path,cancel):
    check(cancel)
    data = _bounded_file(path,MAX_PACK)
    unpack(data,cancel)
    return {PACK_NAME:data}


def discover(folder):
    """Inspect exactly two known local filenames. Ignore legacy packages."""
    result = []
    for location in (folder, folder/'offline_engine'):
        if location.is_symlink() or (hasattr(location,'is_junction') and location.is_junction()):
            continue
        if location.is_dir():
            path = local(location)/PACK_NAME
            if path.is_file():
                result.append(path)
    return tuple(result)


def collect(paths,cancel,*,automatic=False):
    if not automatic and len(paths)!=1:
        raise IntegrityError('请单独选择一个独立引擎 ZIP。')
    problem = None
    for path in paths:
        try:
            if path.suffix.lower()!='.zip':
                raise IntegrityError(_WRONG)
            return load_pack(path,cancel)
        except InterruptedError:
            raise
        except (OSError, IntegrityError) as exc:
            if not automatic:
                raise
            problem = exc
    raise problem or IntegrityError(_WRONG)
