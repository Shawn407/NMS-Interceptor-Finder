"""Private, read-only, in-memory access to approved archives."""
from pathlib import Path
from contextlib import ExitStack
import atexit,functools
from installation import find_game
from hgpaktool import HGPAKFile

ROOT=find_game()
if ROOT is None:
    raise RuntimeError('未找到游戏安装目录')
def installed(rel):
    p=(ROOT/rel).resolve(strict=True)
    if not p.is_relative_to(ROOT): raise ValueError('outside installation')
    return p
EXE=str(installed('Binaries/NMS.exe'))
stack=ExitStack()
atexit.register(stack.close)
def norm(s): return str(s).lower().replace(chr(92),'/').strip('/')
@functools.lru_cache(1)
def index():
    mapping={}
    for name in ('globals','Precache','MetadataEtc','EntitySceneMBIN','MeshCommon','AnimMBIN'):
        pack=stack.enter_context(HGPAKFile(installed('GAMEDATA/PCBANKS/NMSARC.'+name+'.pak')))
        for key in pack.filenames:
            mapping[norm(key)]=(pack,key)
    return mapping
def names():return list(index())
def exists(rel):return norm(rel) in index()
def read(rel):
    if not exists(rel):raise FileNotFoundError(str(rel))
    f,k=index()[norm(rel)]
    data=next(f.extract(filters=[k]),None)
    if not data or data[0]!=k: raise ValueError('archive entry missing')
    return data[1]
