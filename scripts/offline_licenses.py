"""Source and licence materials for the separate dependency bundle only."""
from hashlib import sha256
from http.client import HTTPException
from io import BytesIO
from pathlib import Path
import tarfile
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from zipfile import ZipFile

from src.adapters.offline import specs


CACHE = Path(__file__).resolve().parents[1] / 'dist' / 'offline_pack' / '.cache'
# A version change requires checking bundled libraries and source archives again.
REVIEWED = {
    'unicorn': '2.1.4', 'numpy': '2.6.0', 'pillow': '13.0.0', 'pefile': '2024.8.26',
    'zstandard': '0.26.0', 'lz4': '4.4.5', 'hgpaktool': '1.1.3',
}
SDISTS = {
    'unicorn-2.1.4': (
        'b2/1b/b4248aa8422e86de690cf8e85cf8feae4c33405a097d1ebe71570bdaa6f5',
        2900334, '00567a70e323f749b419cd86bee4f9115beab7ebba32194581c090cbb7c59cff'),
    'lz4-4.4.5': (
        '57/51/f1b86d93029f418033dddf9b9f79c8d2641e7454080478ee2aab5123173e',
        172886, '5f0b9e53c1e82e88c10d7c180069363980136b9d7a8306c4dca4f760d60c39f0'),
    'zstandard-0.26.0': (
        'a9/ba/74dc874b4da1f85dd007ab39aa8e3d740638c7f23b771241b91dc55fbff9',
        730858, 'f8512a3ab00919f3a0352a02478b342bf33f6e71909a07e68a30a87b16c96471'),
}
# Files from the matching source tag omitted from the Python source distribution.
UPSTREAM = {
    'licenses/unicorn/COPYING.LGPL2': (
        'COPYING.LGPL2', 25383, 'b7993225104d90ddd8024fd838faf300bea5e83d91203eab98e29512acebd69c'),
    'sources/unicorn/COMPILE.md': (
        'docs/COMPILE.md', 4371, '3a38d397d8dbd8ac5e3d44ed007c97aafc48998e3b32a1b08409ad3cd33a621d'),
    'sources/unicorn/const_generator.py.txt': (
        'bindings/const_generator.py', 12117, '875ec5387b60409416ac54bdd4a630fed338dd69a0d51e7463733652df18b36d'),
}
NOTES = """独立第三方组件与许可

本包只汇集各上游发布的原始轮包和相关材料。各项权利及责任以其各自许可为准。
本项目原创部分的非商业限制不适用于这些第三方组件。转载时请一并保留完整的
licenses、sources、wheels 目录及校验清单。安装器仅加载与内置清单相符的轮包。

Unicorn 核心采用 GPLv2。Python 包的 BSD 元数据不替代核心许可。接口头文件
另有 LGPL2 标识。许可、上游署名与 QEMU 声明位于 licenses/unicorn。
保留未经修改的 PyPI 同版完整源码归档 sources/unicorn-2.1.4.tar.gz。
其中 src 包含核心、QEMU、接口头文件、CMakeLists.txt 及 MSVC 构建配置。
Python 绑定和打包脚本位于 unicorn、setup.py 和 pyproject.toml。
原生库构建说明见 sources/unicorn/COMPILE.md。以解压后的 src 目录为工作目录，
在装有 CMake 和 Visual Studio 的 x64 开发者终端中可以使用以下命令。
cmake -S . -B build -A x64 -DUNICORN_BUILD_TESTS=off
cmake --build build --config Release
附带的常量生成器原文为 bindings/const_generator.py，存放时追加了 .txt。
提供的是上游同版本源码和构建材料，未验证编译产物逐字节相同。
https://github.com/unicorn-engine/unicorn/tree/2.1.4
https://opensource.org/license/gpl-2-0

其余组件的许可原文保留在各自轮包中，并另列在 licenses 下。
NumPy 的 OpenBLAS、LAPACK、GCC 运行库例外和微软运行库条款见其 LICENSE.txt。
另附 Python lz4、zstandard 源码包所载原生库许可。Zstandard 选用 BSD 许可。
Pillow 的附带库声明见其 LICENSE。感谢 FreeType 项目与独立 JPEG 小组。
Portions of this software are copyright The FreeType Project (https://freetype.org/).
All rights reserved. This software is based in part on the work of the Independent JPEG Group.

上游版本
"""


def _material(filename, urls, size, digest):
    """Use only pinned bytes. An interrupted download cannot seed the cache."""
    if CACHE.resolve() != CACHE:
        raise ValueError('组件构建缓存位置异常')
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / filename
    if path.exists():
        cached = (path.read_bytes() if path.resolve() == path and path.is_file()
                  and path.stat().st_size == size else b'')
        if len(cached) != size or sha256(cached).hexdigest() != digest:
            raise ValueError(f'构建材料校验失败，请移走缓存中的 {filename} 后重试。')
        return cached
    for url in urls:
        try:
            with urlopen(url, timeout=15) as stream:
                data = stream.read(size + 1)
        except (OSError, HTTPException):
            continue
        if len(data) != size or sha256(data).hexdigest() != digest:
            continue
        with NamedTemporaryFile(dir=CACHE, delete=False) as out:
            temp = Path(out.name)
        try:
            temp.write_bytes(data)
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)
        return data
    raise ValueError(f'构建材料下载或校验失败，未生成缺少材料的组件包。请重试 {filename}。')


def _source(name):
    suffix, size, checksum = SDISTS[name]
    filename = name + '.tar.gz'
    urls = [base + suffix + '/' + filename for base in (
        'https://files.pythonhosted.org/packages/',
        'https://pypi.tuna.tsinghua.edu.cn/packages/',
        'https://mirrors.aliyun.com/pypi/packages/')]
    return _material(filename, urls, size, checksum)


def _unicorn(docs, wheel):
    name = 'unicorn-2.1.4'
    data = _source(name)
    docs['sources/' + name + '.tar.gz'] = data
    with tarfile.open(fileobj=BytesIO(data), mode='r:gz') as source:
        def read(path):
            return source.extractfile(name + '/' + path).read()
        for path in ('setup.py', 'pyproject.toml', 'src/uc.c', 'src/CMakeLists.txt',
                     'src/msvc/config-host.h', 'src/qemu/target/i386/translate.c'):
            if not read(path):
                raise ValueError('Unicorn 构建材料不完整')
        # Check binding sources and public interfaces against this Windows wheel.
        with ZipFile(BytesIO(wheel)) as archive:
            for n in archive.namelist():
                if n.endswith(('.py', '.h')):
                    src = read(n.replace('unicorn/include/', 'src/include/'))
                    if src.replace(b'\r\n', b'\n') != archive.read(n).replace(b'\r\n', b'\n'):
                        raise ValueError('Unicorn 绑定或接口与源码不一致')
        for path in ('AUTHORS.TXT', 'CREDITS.TXT', 'qemu/LICENSE', 'qemu/COPYING.LIB'):
            docs['licenses/unicorn/' + path] = read('src/' + path)
        # Identical to COPYING at the root of the upstream 2.1.4 tag.
        docs['licenses/unicorn/COPYING'] = read('src/qemu/COPYING')
    for key, (path, size, digest) in UPSTREAM.items():
        urls = ('https://raw.githubusercontent.com/unicorn-engine/unicorn/2.1.4/' + path,
                'https://cdn.jsdelivr.net/gh/unicorn-engine/unicorn@2.1.4/' + path)
        docs[key] = _material(path.rsplit('/', 1)[-1], urls, size, digest)


def materials(wheels=None):
    """Return additional distribution documents. None go into the app or engine."""
    expected = specs()
    if wheels is None:
        wheels = {n: (CACHE / n).read_bytes() for n in expected}
    versions = dict(n.split('-')[:2] for n in wheels)
    if versions != REVIEWED or set(wheels) != set(expected):
        raise ValueError('请核对组件版本及对应许可材料')
    docs = {}
    for name, data in wheels.items():
        package = name.split('-')[0]
        _, length, digest = expected[name]
        if len(data) != length or sha256(data).hexdigest() != digest:
            raise ValueError('组件校验失败，无法核对许可')
        if package == 'unicorn':
            _unicorn(docs, data)
            continue
        with ZipFile(BytesIO(data)) as z:
            prefix = f'{package}-{versions[package]}.dist-info/'
            for entry in z.namelist():
                if entry.endswith('/'):
                    continue
                if entry == prefix + 'LICENSE' or entry.startswith(prefix + 'licenses/'):
                    path = entry.removeprefix(prefix).removeprefix('licenses/')
                    docs[f'licenses/{package}/{path}'] = z.read(entry)
    with tarfile.open(fileobj=BytesIO(_source('lz4-4.4.5')), mode='r:gz') as t:
        for part in ('lz4', 'lz4frame', 'lz4hc', 'xxhash'):
            source = t.extractfile(f'lz4-4.4.5/lz4libs/{part}.c').read()
            docs[f'licenses/lz4/{part}.txt'] = source[:source.index(b'*/')+2]
    with tarfile.open(fileobj=BytesIO(_source('zstandard-0.26.0')), mode='r:gz') as t:
        docs['licenses/zstandard/zstd.txt'] = t.extractfile('zstandard-0.26.0/zstd/LICENSE').read()
    refs = ''.join(f'https://pypi.org/project/{p}/{v}/\n' for p, v in REVIEWED.items())
    docs['licenses/README.txt'] = (NOTES + refs).encode('utf-8-sig')
    return docs
