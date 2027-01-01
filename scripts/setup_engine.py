"""Optional source checkout installer for the same verified CLI as desktop."""
from argparse import ArgumentParser
from pathlib import Path
from threading import Event

from src.adapters.bootstrap import SetupError, engine_root, install_reader
from src.adapters.offline import collect


def install(root, pack=None):
    cancel = Event()
    supplied = collect((Path(pack).absolute(),),cancel) if pack else None
    return install_reader(root,lambda pct,message:print(f'{pct}% {message}'),cancel,
                          supplied=supplied,offline=pack is not None)


if __name__=='__main__':
    parser = ArgumentParser(description='安装独立寻船引擎')
    parser.add_argument('--pack',type=Path,help='本地 NMS-Engine-CLI-win64.zip')
    options = parser.parse_args()
    try:
        install(engine_root(),options.pack)
    except SetupError as exc:
        raise SystemExit('\n'.join([str(exc),*exc.diagnostics])) from None
    except FileExistsError:
        raise SystemExit('独立引擎目录已存在，未覆盖原文件。') from None
    except OSError:
        raise SystemExit('无法读取文件，请检查文件位置和权限。') from None
