"""Build-only pins and third-party notices for the offline workshop runtime."""
from hashlib import sha256
from http.client import HTTPException
from io import BytesIO
from pathlib import Path
import tarfile
from tempfile import NamedTemporaryFile
from urllib.request import urlopen
from zipfile import ZipFile

_PYPI = 'https://files.pythonhosted.org/packages/'
WHEELS = (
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


CACHE = Path(__file__).resolve().parents[1] / 'dist' / 'build-cache'
# A version change requires checking bundled libraries and source archives again.
REVIEWED = {
    'numpy': '2.6.0', 'pillow': '13.0.0', 'pefile': '2024.8.26',
    'zstandard': '0.26.0', 'lz4': '4.4.5', 'hgpaktool': '1.1.3',
}
SDISTS = {
    'lz4-4.4.5': (
        '57/51/f1b86d93029f418033dddf9b9f79c8d2641e7454080478ee2aab5123173e',
        172886, '5f0b9e53c1e82e88c10d7c180069363980136b9d7a8306c4dca4f760d60c39f0'),
    'zstandard-0.26.0': (
        'a9/ba/74dc874b4da1f85dd007ab39aa8e3d740638c7f23b771241b91dc55fbff9',
        730858, 'f8512a3ab00919f3a0352a02478b342bf33f6e71909a07e68a30a87b16c96471'),
}
NOTES = """工坊运行库许可与署名

主程序只随附本地资源解析、矩阵计算、纹理转换所需的运行库及其许可。
各组件按原许可提供，本项目的非商业限制不适用于这些组件。
NumPy 的自动生成配置中已移除上游构建机的临时路径，仅影响构建信息展示。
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
        raise ValueError('构建缓存位置异常')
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
    raise ValueError(f'构建材料下载或校验失败，未生成缺少材料的桌面包。请重试 {filename}。')


def _source(name):
    suffix, size, checksum = SDISTS[name]
    filename = name + '.tar.gz'
    urls = [base + suffix + '/' + filename for base in (
        'https://files.pythonhosted.org/packages/',
        'https://pypi.tuna.tsinghua.edu.cn/packages/',
        'https://mirrors.aliyun.com/pypi/packages/')]
    return _material(filename, urls, size, checksum)


def specs():
    return {s[0].rsplit('/', 1)[-1]: s for s in WHEELS}


def dependencies():
    """Fetch pinned build inputs only. No player-side pip or wheel installer."""
    results = {}
    for name, (url, size, digest) in specs().items():
        urls = [url, url.replace(_PYPI, 'https://pypi.tuna.tsinghua.edu.cn/packages/'),
                url.replace(_PYPI, 'https://mirrors.aliyun.com/pypi/packages/')]
        results[name] = _material(name, urls, size, digest)
    return results


def materials(wheels=None):
    """Copy original license documents, including dependencies of native extensions."""
    expected = specs()
    if wheels is None:
        wheels = dependencies()
    versions = dict(n.split('-')[:2] for n in wheels)
    if versions != REVIEWED or set(wheels) != set(expected):
        raise ValueError('请核对组件版本及对应许可材料')
    docs = {}
    for name, data in wheels.items():
        package = name.split('-')[0]
        _, length, digest = expected[name]
        if len(data) != length or sha256(data).hexdigest() != digest:
            raise ValueError('组件校验失败，无法核对许可')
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
    for package in REVIEWED:
        if not any(k.startswith('licenses/' + package + '/') for k in docs):
            raise ValueError('缺少运行库许可文件')
    refs = ''.join(f'https://pypi.org/project/{p}/{v}/\n' for p, v in REVIEWED.items())
    docs['licenses/README.txt'] = (NOTES + refs).encode('utf-8-sig')
    return docs
