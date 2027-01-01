"""Portable Windows x64 package, using pinned official distributions."""
from hashlib import sha256
from io import BytesIO
import os
import re
from pathlib import Path
import shutil
from struct import pack
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZipFile

ROOT=Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0,str(ROOT))
from src.release import VERSION
from scripts import offline_licenses

NAME='无人深空拦截机寻找器'
ARCHIVE=f'NMS-Interceptor-Finder-v{VERSION}.zip'
PYTHON=('python-3.14.4-embed-amd64.zip',
        'https://www.python.org/ftp/python/3.14.4/python-3.14.4-embed-amd64.zip',
        'cda80a9b1e75c0f1b4f9872ca1b417f0d19bce32facc811aea9180e70fad5fb9')
WEBVIEW=('webview.nupkg',
         'https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/1.0.4402.50/microsoft.web.webview2.1.0.4402.50.nupkg',
         'ce932a5fc2e49a050839434eec3d31f8ff0b7cb8e2ffcc79cb541b256f4b1f2b')


def files():
    return ['src/'+s for s in (
        'release.py','ui/setup.py','adapters/bootstrap.py','adapters/offline.py','adapters/mirrors.py','adapters/winhttp.py',
        'adapters/cli.py','engine/bioparts.py','engine/biomesh.py','ui/static/living.js','ui/static/living.css',
        'search/living.py','search/sites.py','storage/living.py','designer/living.py',
        'supercharge/geometry.py','supercharge/scan.py','ui/static/supercharge.js','ui/static/supercharge.css',
        'main.py','adapters/installation.py','adapters/private.py','adapters/region.py','adapters/pool.py','adapters/process.py',
        'adapters/preview.py','adapters/glyphs.py','adapters/source.py','adapters/descriptor.py','designer/workshop.py',
        'core/catalogue.py','core/design.py','core/guidance.py','core/match.py','core/paint.py','search/jobs.py',
        'search/projects.py','search/lucky.py','search/sampler.py','search/verify.py','storage/library.py',
        'storage/projects.py','storage/blueprints.py','renderer/geometry.js','renderer/scene.js','ui/server.py',
        'ui/static/index.html','ui/static/github.svg','ui/static/app.js','ui/static/style.css','ui/static/cards.js','ui/static/cards.css',
        'engine/appearance.py','engine/banks.py','engine/coating.py','engine/emit.py',
        'engine/native.py','engine/worker.py','engine/shapes/__init__.py','engine/shapes/anim.py',
        'engine/shapes/gamefiles.py','engine/shapes/gamemeta.py','engine/shapes/generator.py',
        'engine/shapes/mbin.py','engine/shapes/model3d.py','engine/shapes/skin.py','engine/shapes/textures.py'
    )]+['examples/'+p+'.json' for p in ('compact-basic','compact-tank','workshop-heavy','long-flip')]


def get(spec,cache):
    name,url,digest=spec
    target=cache/name
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.resolve()!=target:
        raise ValueError("构建依赖路径异常")
    if not target.exists():
        with urlopen(url,timeout=45) as response:
            data=response.read()
        if sha256(data).hexdigest()!=digest:
            raise ValueError('下载校验失败')
        target.write_bytes(data)
    if sha256(target.read_bytes()).hexdigest()!=digest:
        raise ValueError('本地构建依赖校验失败')
    return ZipFile(target)


def _runtime_member(name):
    """Take only runtime modules from hash-pinned workshop library distributions."""
    parts=name.split('/')
    if (not all(parts) or any(part in ('.','..','tests','_examples','__pycache__') for part in parts)
            or ':' in name or '\\' in name or name.startswith('numpy/f2py/')):
        return False
    if parts[0].endswith('.dist-info'):
        return len(parts)==2 and parts[1]=='METADATA'
    return name.endswith(('.py','.dll','.pyd'))


def workshop(runtime):
    """Keep the asset libraries in an isolated, relative import path.

    No wheel, installer script, build tool or external computation engine is
    distributed with the application. Only approved archives reach this step.
    """
    wheels=offline_licenses.dependencies()
    notices=offline_licenses.materials(wheels)
    for rel,data in notices.items():
        dest=runtime.parent/'third_party'/rel
        dest.parent.mkdir(parents=True,exist_ok=True)
        dest.write_bytes(data)
    packages=runtime/'Lib/site-packages'
    packages.mkdir(parents=True,exist_ok=False)
    for data in wheels.values():
        with ZipFile(BytesIO(data)) as z:
            for entry in z.infolist():
                name=entry.filename
                if not _runtime_member(name):
                    continue
                target=packages/name
                target.parent.mkdir(parents=True,exist_ok=True)
                raw=z.read(entry)
                if name=='numpy/__config__.py':
                    # The official wheel records the build host's include,
                    # library and Python paths in informational fields.
                    raw=re.sub(br'r"[A-Za-z]:[\\/][^"\r\n]*"', b'r""', raw)
                with target.open('xb') as out:
                    out.write(raw)
    (runtime/'python314._pth').write_bytes(b'python314.zip\n.\nLib/site-packages\n')
    # Embedded Python must resolve all libraries even if the computer has
    # neither a system interpreter nor any configured engine directory.
    check=('import numpy, hgpaktool, pefile, lz4.block, zstandard; '
           'from PIL import Image, DdsImagePlugin; '
           'assert numpy.array([2,3]) @ numpy.array([2,3]) == 13')
    subprocess.run([runtime/'python.exe','-B','-c',check],cwd=runtime,
                   env=dict(os.environ,PATH=str(Path(os.environ['SystemRoot'])/'System32')),
                   check=True,timeout=45)


def icon():
    pixels=bytearray()
    for y in reversed(range(64)):
        for x in range(64):
            a=abs(x-31.5)
            wing=a>=2+(y-16)*.1 and 31-a*.82<=y<=60-a*1.35
            pixels.extend((57,123,224,255) if a+abs(y-15)<8 else
                          (245,241,238,255) if wing else (21,17,15,255))
    body=pack('<IiiHH6I',40,64,128,1,32,0,len(pixels),0,0,0,0)+pixels+bytes(512)
    return pack('<HHH4BHHII',0,1,1,64,64,0,0,1,32,len(body),22)+body


def player_guide():
    """Produce an offline guide from the two player sections without repository-only links."""
    sections = []
    for name, divider in (('README.md', '## 开发者专区'), ('README_EN.md', '## For developers')):
        body, marker, _ = (ROOT/name).read_text(encoding='utf8').partition('\n'+divider+'\n')
        if not marker:
            raise ValueError('Missing developer section in '+name)
        body = body.partition('\n')[2]
        body = re.sub(r'(?m)^#{1,6} +', '', body)
        body = re.sub(r'\[([^\]]+)\]\((https://[^)]+)\)', r'\1  \2', body)
        body = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', body)
        sections.append(body.replace('**','').replace(chr(96),'').strip())
    return '简体中文  /  English below\n\n' + '\n\n'.join(sections) + '\n'


def build(out):
    # Build-only downloads stay in the ignored cache, never in the archive.
    with TemporaryDirectory(prefix='Finder-Build-') as temp:
        return _build(out, Path(temp))


def _build(out, cache):
    out=out.absolute()
    out.mkdir(parents=True,exist_ok=False)
    runtime=out/'runtime'
    with get(PYTHON,offline_licenses.CACHE) as z:
        z.extractall(runtime)
    workshop(runtime)
    with get(WEBVIEW,offline_licenses.CACHE) as z:
        for member in ('lib/net462/Microsoft.Web.WebView2.Core.dll',
                       'lib/net462/Microsoft.Web.WebView2.WinForms.dll',
                       'runtimes/win-x64/native/WebView2Loader.dll','LICENSE.txt','NOTICE.txt'):
            name=Path(member).name
            if name.endswith('.txt'):
                name='WebView2-'+name
            (out/name).write_bytes(z.read(member))
    for item in files():
        if (ROOT/item).resolve(strict=True)!=ROOT/item:
            raise ValueError('项目文件位置异常')
        dest=runtime/item
        dest.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/item,dest)
    for rel in ['LICENSE','THIRD_PARTY_NOTICES.md','third_party/NMS-Shipwright/LICENSE']:
        (out/rel).parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(ROOT/rel,out/rel)
    (out/'使用说明.txt').write_text(player_guide(),encoding='utf-8-sig')
    ico=cache/'Finder.ico'
    ico.write_bytes(icon())
    csc=Path(os.environ['SystemRoot'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    target=out/(NAME+'.exe')
    version=cache/'Version.cs'
    version.write_text(f'[assembly: System.Reflection.AssemblyVersion("{VERSION}.0")]\n'
                       f'[assembly: System.Reflection.AssemblyInformationalVersion("{VERSION}")]\n',
                       encoding='utf8')
    subprocess.run([str(csc),'/nologo','/target:winexe','/platform:x64','/optimize+','/codepage:65001',
                    '/win32icon:'+str(ico),'/out:'+str(target),'/r:System.Windows.Forms.dll',
                    '/r:System.Drawing.dll','/r:Microsoft.Web.WebView2.Core.dll',
                    '/r:Microsoft.Web.WebView2.WinForms.dll',str(ROOT/'scripts/Launcher.cs'),str(version)],cwd=out,check=True)
    return target


if __name__=='__main__':
    base=ROOT/'dist'/(NAME+' '+VERSION)
    i=1
    out=base
    archive=base.with_name(ARCHIVE)
    while out.exists() or archive.exists():
        i+=1
        out=base.with_name(base.name+'-'+str(i))
        archive=base.with_name(Path(ARCHIVE).stem+'-'+str(i)+'.zip')
    target=build(out)
    shutil.make_archive(str(archive.with_suffix('')),'zip',out.parent,out.name)
    print(target)
    print(archive,sha256(archive.read_bytes()).hexdigest())
