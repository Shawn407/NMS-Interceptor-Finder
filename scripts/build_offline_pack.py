"""Build a standalone, verified dependency archive outside the desktop file tree."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))
from src.adapters import mirrors, offline
from src.release import VERSION
from scripts.offline_licenses import materials


def _instructions():
    return f"""无人深空拦截机寻找器 v{VERSION} · Windows 64 位离线组件

请先完整解压主程序 NMS-Interceptor-Finder-v{VERSION}.zip。这个组件包保持 ZIP 原样。
把组件包放到软件 EXE 同目录，打开即自动安装。也可以在软件内点击「导入离线组件包」，选中这个 ZIP。
安装时无需联网，不必安装 Python。已装好引擎的电脑不需要重复操作。

本包只收录第三方组件与对应资料。转发时请完整保留 wheels、licenses、sources 及校验清单。
各组件按各自的许可提供，详见 licenses。主程序的非商业许可不适用于这些第三方组件。
""".encode('utf-8-sig')


def _wheels(cache, cancel):
    result = {}
    diagnostics = []
    for name, spec in offline.specs().items():
        path = cache / name
        if path.exists():
            data = offline.wheel(path, cancel)
        else:
            data = mirrors.fetch(spec, lambda _: None, cancel, print, diagnostics)
            with path.open('xb') as file:
                file.write(data)
        result[name] = data
    return result


def build():
    out = ROOT / 'dist/offline_pack'
    cache = out / '.cache'
    if cache.resolve() != cache:
        raise ValueError('请使用独立的本地输出目录。')
    cache.mkdir(parents=True, exist_ok=True)
    cancel = Event()
    wheels = _wheels(cache, cancel)
    docs = {'使用说明.txt': _instructions(), **materials(wheels)}
    manifest = json.dumps(offline.manifest(docs), indent=2, ensure_ascii=False, sort_keys=True)
    target = out / offline.PACK_NAME
    with TemporaryDirectory(dir=out) as temp:
        stage = Path(temp) / target.name
        with ZipFile(stage, 'x') as z:
            z.writestr(ZipInfo('manifest.json'), manifest.encode('utf8'))
            for name, data in sorted(wheels.items()):
                z.writestr(ZipInfo('wheels/' + name), data)
            for name, data in sorted(docs.items()):
                z.writestr(ZipInfo(name), data)
        if offline.load_pack(stage, cancel) != wheels:
            raise ValueError('回读校验失败，未发布组件包。')
        stage.replace(target)
    return target


if __name__ == '__main__':
    archive = build()
    print(archive, archive.stat().st_size, sha256(archive.read_bytes()).hexdigest())
