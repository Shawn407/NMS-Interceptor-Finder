"""Install a standalone, pinned x64 reader without pip or a system interpreter."""
from hashlib import sha256
from http.client import HTTPException
from io import BytesIO
import os
from pathlib import Path, PureWindowsPath
import stat
from tempfile import TemporaryDirectory
from time import monotonic
from urllib.request import HTTPRedirectHandler, build_opener
from zipfile import BadZipFile, ZipFile

from scripts.setup_engine import ROOT, copy_sources, sources
from . import process
from .private import PACKAGE_ID, helper_digest, source_digest


class SetupError(RuntimeError):
    """Safe, player-facing failure message."""


class DownloadError(SetupError):
    pass


class IntegrityError(SetupError):
    pass


# Published PyPI wheel URLs, byte lengths and SHA-256 digests for CPython 3.14.
# These are the same releases as the developer's 3.12 environment, with the
# appropriate ABI. No package index, dependency resolution or install hooks.
_PYPI = 'https://files.pythonhosted.org/packages/'
WHEELS = (
    (_PYPI + '70/3d/de7be9bd1addabe6d8a1369381f8a080400c349850e978689c5e18287957/'
     'unicorn-2.1.4-cp37-abi3-win_amd64.whl', 15943079,
     'd7107500c64ce5c168fbff6bef9485b5db1350050036f4cea568650cf8bdbdf5'),
    (_PYPI + '48/1d/aeee1f52708337ff427aefb5b69e9eb32f78c03cae4bfdaa6c3740fe0d0a/'
     'numpy-2.6.0-cp314-cp314-win_amd64.whl', 14277821,
     '5b527e3b2b601d6c9cd38ff18bdc06c8a78f22d79f2c691044d0e21302c57774'),
    (_PYPI + '50/e2/7ad17747517e4c813dca78257d6bb593466f8231baf1384bc98d92745edb/'
     'pillow-13.0.0-cp314-cp314-win_amd64.whl', 7281830,
     'f7cbb7a64e7ec664775195e4f81923bc8a93d9451b963f844e59118f63147a7a'),
    (_PYPI + '54/16/12b82f791c7f50ddec566873d5bdd245baa1491bac11d15ffb98aecc8f8b/'
     'pefile-2024.8.26-py3-none-any.whl', 74766,
     '76f8b485dcd3b1bb8166f1128d395fa3d87af26360c2358fb75b80019b957c6f'),
    (_PYPI + 'd2/44/bccca4a906866d880cb4adb0b5e7c1c3e40bf20a217138563f76a4b9455c/'
     'zstandard-0.26.0-cp314-cp314-win_amd64.whl', 554059,
     'df8111f0f6c215fd9adc7dca90249d72a6e01d34b190f0ee0f49d04cdab23e8e'),
    (_PYPI + '18/2c/8332080fd293f8337779a440b3a143f85e374311705d243439a3349b81ad/'
     'lz4-4.4.5-cp314-cp314-win_amd64.whl', 101497,
     '92159782a4502858a21e0079d77cdcaade23e8a5d252ddf46b0652604300d7be'),
    (_PYPI + 'b7/27/d7083386d8c91ca250e8f29b7c3dc82bac37f8a0bf8f836e197514148f3f/'
     'hgpaktool-1.1.3-py3-none-any.whl', 24212,
     '9b628ab7117ddb31941fbaccc3bfc0808a93e696359fb05d47d3cea2736feba4'),
)

_EMBED = ('https://www.python.org/ftp/python/3.14.4/python-3.14.4-embed-amd64.zip',
          12034740, 'cda80a9b1e75c0f1b4f9872ca1b417f0d19bce32facc811aea9180e70fad5fb9')
_RUNTIME_FILES = """
LICENSE.txt _asyncio.pyd _bz2.pyd _ctypes.pyd _decimal.pyd _elementtree.pyd
_hashlib.pyd _lzma.pyd _multiprocessing.pyd _overlapped.pyd _queue.pyd
_remote_debugging.pyd _socket.pyd _sqlite3.pyd _ssl.pyd _uuid.pyd _wmi.pyd
_zoneinfo.pyd _zstd.pyd libcrypto-3.dll libffi-8.dll libssl-3.dll pyexpat.pyd
python.cat python.exe python3.dll python314._pth python314.dll python314.zip
pythonw.exe select.pyd sqlite3.dll unicodedata.pyd vcruntime140.dll
vcruntime140_1.dll winsound.pyd
""".split()
_RUNTIME_DIGEST = '1506870280841321d4b6a68269dd7a298b242f7c412815af34e035500e5bb86c'

# The last slash is required for embedded Python to resolve the parent twice.
PATHS = b'python314.zip\n.\n../Lib/site-packages\n../../\n'
_MISMATCH = '组件校验没有通过，请检查网络后重试。'


def _check(cancel):
    if cancel.is_set():
        raise InterruptedError('已取消配置')


class _DirectOnly(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _open(url):
    return build_opener(_DirectOnly()).open(url, timeout=10)


def _download(spec, advance, cancel):
    url, size, digest = spec
    if url not in {item[0] for item in (*WHEELS, _EMBED)}:
        raise IntegrityError(_MISMATCH)
    data = bytearray()
    _check(cancel)
    try:
        with _open(url) as response:
            while len(data) <= size:
                _check(cancel)
                chunk = response.read1(min(131072, size + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
                advance(len(chunk))
    except (OSError, HTTPException) as exc:
        _check(cancel)
        raise DownloadError('组件下载中断了，请检查网络后重试。') from exc
    _check(cancel)
    if len(data) != size or sha256(data).hexdigest() != digest:
        raise IntegrityError(_MISMATCH)
    return data


def _reserved(name):
    if hasattr(os.path, 'isreserved'):
        return os.path.isreserved(name)
    return PureWindowsPath(name).is_reserved()


def _extract(data, folder, cancel):
    """Extract the fixed purelib/platlib layouts, including the licence files."""
    with ZipFile(BytesIO(data)) as archive:
        if sum(info.file_size for info in archive.infolist()) > 96 * 1024 * 1024:
            raise IntegrityError(_MISMATCH)
        for info in archive.infolist():
            _check(cancel)
            name = info.orig_filename.rstrip('/')
            parts = name.split('/')
            if (stat.S_ISLNK(info.external_attr >> 16) or '\\' in name or ':' in name
                    or name.lower().endswith('.pth') or any(
                        not p or p.endswith(('.', ' ')) or _reserved(p)
                        for p in parts)):
                raise IntegrityError(_MISMATCH)
            if info.is_dir():
                continue
            dest = folder.joinpath(*parts)
            if (not dest.resolve().is_relative_to(folder.resolve())
                    or os.path.lexists(dest)):
                raise IntegrityError(_MISMATCH)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as src, dest.open('xb') as dst:
                while chunk := src.read(256 * 1024):
                    _check(cancel)
                    dst.write(chunk)


def _runtime(base, progress, cancel):
    base.mkdir(parents=True)
    packaged = (ROOT / 'python314._pth').is_file()
    if not packaged:
        # Source checkout. Only the desktop package already has the interpreter.
        progress(3, '正在下载运行环境')
        data = _download(_EMBED, lambda n: None, cancel)
        _extract(data, base, cancel)
    digest = sha256()
    for name in sorted(_RUNTIME_FILES):
        _check(cancel)
        path = base / name
        if packaged:
            source = ROOT / name
            if source.resolve(strict=True) != source:
                raise IntegrityError('程序文件不完整，请重新完整解压后重试。')
            path.write_bytes(source.read_bytes())
        digest.update(name.encode())
        digest.update(sha256(path.read_bytes()).digest())
    if digest.hexdigest() != _RUNTIME_DIGEST:
        raise IntegrityError('运行环境校验失败，请重新完整解压后重试。')
    (base / 'python314._pth').write_bytes(PATHS)


def _check_imports(root, cancel):
    """Import only local dependencies. Never open the game or scan for it here."""
    probe = ('import installation, hgpaktool, lz4.block, numpy, pefile, unicorn, zstandard; '
             'from PIL.DdsImagePlugin import DdsImageFile; '
             'unicorn.Uc(unicorn.UC_ARCH_X86, unicorn.UC_MODE_64)')
    child = process.start([root / 'env/Scripts/python.exe', '-I', '-B', '-X', 'utf8',
                           '-c', probe], root)
    try:
        deadline = monotonic() + 35
        while child.poll() is None:
            if cancel.wait(0.05):
                _check(cancel)
            if monotonic() > deadline:
                raise IntegrityError('组件启动时间过长，请稍后重试。')
        if child.returncode:
            raise IntegrityError('部分组件未能启动，请检查系统是否为 64 位 Windows。')
    finally:
        process.stop(child)


def _prepare(root, progress, cancel):
    files = sources()
    if source_digest(files) != PACKAGE_ID:
        raise IntegrityError('程序文件校验失败，请重新完整解压后重试。')
    _runtime(root / 'env/Scripts', progress, cancel)
    copy_sources(root, files)

    total = sum(spec[1] for spec in WHEELS)
    received = 0
    last = 0

    def advance(count):
        nonlocal received, last
        received += count
        percent = 8 + int(received * 81 / total)
        if percent > last:
            last = percent
            progress(percent, f'正在下载组件 · {received / 1e6:.1f} / {total / 1e6:.1f} MB')

    advance(0)
    for spec in WHEELS:
        data = _download(spec, advance, cancel)
        _extract(data, root / 'env/Lib/site-packages', cancel)
    progress(92, '正在校验寻船引擎')
    if helper_digest(root) != PACKAGE_ID:
        raise IntegrityError(_MISMATCH)
    _check(cancel)
    _check_imports(root, cancel)


def install_reader(root, progress, cancel):
    """Publish only a complete, smoke-tested directory on the same volume."""
    root = Path(root)
    if os.path.lexists(root):
        raise FileExistsError('已有引擎目录，未覆盖原有文件。')
    _check(cancel)
    progress(1, '正在准备运行环境')
    try:
        root.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix='.finder-', dir=root.parent) as work:
            stage = Path(work).resolve() / 'reader'
            _prepare(stage, progress, cancel)
            _check(cancel)
            if os.path.lexists(root):
                raise FileExistsError('已有引擎目录，未覆盖原有文件。')
            stage.rename(root)  # Windows refuses to replace an existing directory.
    except (InterruptedError, FileExistsError):
        raise
    except (BadZipFile, ValueError) as exc:
        raise IntegrityError(_MISMATCH) from exc
    except OSError as exc:
        raise SetupError('无法保存引擎，请检查磁盘空间和文件夹写入权限后重试。') from exc
    progress(100, '寻船引擎已配置')
