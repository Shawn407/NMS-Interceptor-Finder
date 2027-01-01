"""Install a versioned, authenticated standalone CLI without Python packages."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from . import mirrors, offline as bundle
from .offline import IntegrityError, SetupError, check, verified_executable

ROOT = Path(__file__).resolve().parents[2]


class DownloadError(SetupError):
    pass


def engine_root():
    override = os.environ.get('NMS_ENGINE_DIR')
    if override:
        return Path(override)
    folder = Path(os.environ['LOCALAPPDATA'])/'NMS-Engine-CLI'/bundle.VERSION
    # Preserve earlier preview builds even when the public version is unchanged.
    alternate = folder.with_name(folder.name+'-'+bundle.MANIFEST_SHA256[:10])
    if alternate.exists() or (folder.exists() and not verified_executable(folder)):
        return alternate
    return folder


def file_error(exc):
    code = getattr(exc,'winerror',None)
    if isinstance(exc,PermissionError) or code in (5,32,33):
        detail = f'WinError {code}' if code else 'PermissionError'
        return SetupError('文件被占用或没有读写权限。请关闭其他窗口，检查杀毒软件隔离区、解压目录和安装目录权限。',[detail])
    return SetupError('无法读写引擎，请确认文件存在、磁盘空间充足，且文件夹可写。')


def _download(progress,cancel,diagnostics):
    try:
        return mirrors.fetch(progress,cancel,diagnostics)
    except mirrors.MirrorError as exc:
        raise DownloadError(str(exc),diagnostics) from exc


def install_reader(root,progress,cancel,*,supplied=None,offline=False):
    """Stage on the target volume and publish only after a second disk check."""
    check(cancel)
    diagnostics = []
    progress(1,'正在准备独立寻船引擎')
    try:
        root = bundle.local(root,strict=False)
        if os.path.lexists(root):
            raise FileExistsError('已有独立引擎目录，未覆盖原有文件。')
        if supplied is not None or offline:
            if not isinstance(supplied,dict) or set(supplied)!={bundle.PACK_NAME}:
                raise IntegrityError(f'请选择完整的 {bundle.PACK_NAME}。')
            progress(15,'正在校验本地引擎包，无需联网')
            members = bundle.unpack(supplied[bundle.PACK_NAME],cancel)
        else:
            members = _download(progress,cancel,diagnostics)

        check(cancel)
        root.parent.mkdir(parents=True,exist_ok=True)
        with TemporaryDirectory(prefix='.finder-',dir=bundle.local(root.parent)) as work:
            stage = Path(work)/'engine'
            stage.mkdir()
            progress(85,'已核对引擎版本、协议与全部文件，正在安装')
            for name,data in members.items():
                check(cancel)
                dest = stage/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                with dest.open('xb') as f:
                    f.write(data)
            progress(93,'正在复核已安装的引擎文件')
            if verified_executable(stage) is None:
                raise IntegrityError('引擎文件未通过复核，请检查杀毒软件隔离区后重试。')
            check(cancel)
            if os.path.lexists(root):
                raise FileExistsError('已有独立引擎目录，未覆盖原有文件。')
            stage.rename(root)
    except (InterruptedError,FileExistsError):
        raise
    except OSError as exc:
        raise file_error(exc) from exc
    progress(100,'独立寻船引擎已配置')
    return tuple(diagnostics)
