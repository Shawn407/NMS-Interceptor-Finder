"""Install only the verified reader and its dependencies, outside the checkout."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys

from src.adapters.private import helper_digest, source_digest, PACKAGE_ID

ROOT = Path(__file__).resolve().parents[1]
MODULES = (
    'appearance.py', 'banks.py', 'coating.py', 'emit.py', 'galaxy.py', 'native.py', 'worker.py',
    'shapes/__init__.py', 'shapes/anim.py', 'shapes/gamefiles.py', 'shapes/gamemeta.py',
    'shapes/generator.py', 'shapes/mbin.py', 'shapes/model3d.py', 'shapes/skin.py', 'shapes/textures.py',
    'systems/__init__.py', 'systems/emu.py', 'systems/systemgen.py', 'systems/exeaddr.py',
)


def sources():
    files = {name: ROOT / 'src/engine' / name for name in MODULES}
    files['installation.py'] = ROOT / 'src/adapters/installation.py'
    if any(path.resolve(strict=True) != path for path in files.values()):
        raise ValueError('引擎源码路径不符')
    return files


def copy_sources(root, files):
    for name, path in files.items():
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
    notices = ROOT.parent if (ROOT / 'python314._pth').is_file() else ROOT
    for name in ('LICENSE', 'THIRD_PARTY_NOTICES.md', 'third_party/NMS-Shipwright/LICENSE'):
        dest = root / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(notices / name, dest)
    launcher = root / 'env/Scripts/python.exe'
    (root / 'launcher.sha256').write_text(sha256(launcher.read_bytes()).hexdigest(), encoding='ascii')


def install(root, wheels=None):
    if root.exists():
        raise FileExistsError('目标目录已存在。请先移走旧引擎目录，再重试。')
    if sys.version_info[:2] != (3, 12) or sys.platform != 'win32' or sys.maxsize < 2**32:
        raise SystemExit('需要 Windows x64 和 64 位 Python 3.12')
    files = sources()
    if source_digest(files) != PACKAGE_ID:
        raise ValueError('引擎源码校验失败')
    root.mkdir(parents=True, exist_ok=False)
    subprocess.run([sys.executable, '-I', '-B', '-m', 'venv', root / 'env'], check=True)
    launcher = root / 'env/Scripts/python.exe'
    source = ['--no-index', '--find-links', wheels] if wheels else []
    subprocess.run([launcher, '-I', '-B', '-m', 'pip', '--isolated', 'install',
                    '--disable-pip-version-check', '--only-binary=:all:', '--require-hashes',
                    '--no-cache-dir', *source, '-r', ROOT / 'requirements.txt'], check=True)
    copy_sources(root, files)
    if helper_digest(root) != PACKAGE_ID:
        raise RuntimeError('安装后校验失败')
    print('本机只读引擎已就绪。')


if __name__ == '__main__':
    parser = ArgumentParser(description='安装本机只读引擎')
    parser.add_argument('--wheels', type=Path, help='可选的离线依赖包目录')
    options = parser.parse_args()
    try:
        install(Path(os.environ['LOCALAPPDATA']) / 'NMS-Interceptor-Finder-Engine', options.wheels)
    except FileExistsError as exc:
        raise SystemExit(str(exc)) from None
