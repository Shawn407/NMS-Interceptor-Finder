"""Isolated private local adapter. No persistent game content or address log."""
import sys, os, json, contextlib
from pathlib import Path
def guard(event,args):
    if (event=='open' and (args[2] or 0)&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)
        or event in ('os.system','os.mkdir','os.rmdir','os.rename','os.remove','os.startfile','subprocess.Popen','socket.connect','socket.bind')):
        raise PermissionError('read-only')
sys.addaudithook(guard)
import banks
from installation import verify_build, BUILD as build, BANKS as fingerprint
exe=Path(banks.EXE)
stat=exe.stat()
paks=verify_build(banks.ROOT)
def manifest():
    return [[p.name,p.stat().st_size,p.stat().st_mtime_ns] for p in paks]
stamp=manifest()
def validate():
    if len(list(banks.installed('GAMEDATA/PCBANKS').glob('*.pak')))!=len(paks) or exe.stat().st_mtime_ns!=stat.st_mtime_ns or exe.stat().st_size!=stat.st_size or manifest()!=stamp:
        raise ValueError('updated')
import preview
from region import Manifest
from shapes import generator as g
import appearance, emit, coating, native

def hierarchy(groups,depth=0):
    if depth>32: raise ValueError('cycle')
    nodes=[]
    for group in groups:
        options=[]
        for opt in group['opts']:
            children=[]
            for child in opt['kids']:
                children+=hierarchy(child,depth+1)
            for ref in opt['refs']:
                rel=g.ref_to_descriptor(ref,None)
                if rel: children+=hierarchy(g.load_descriptor(rel,None),depth+1)
            oid=opt['id']
            options.append(dict(optionId=oid,name=opt['name'] or oid,empty=(oid in native.empty_ids()),linked=(native.option_kinds()[oid]=='linked'),children=children))
        nodes.append(dict(id=group['type'],options=options))
    return nodes
descriptor=g.load_descriptor(g.resolve_root('sentinel'),None)
roots=hierarchy(descriptor)


def choices(seed):
    return g.describe(descriptor,seed)['selections']


def _seed(text):
    if not isinstance(text,str) or len(text)!=18 or not text.startswith('0x'):
        raise ValueError('seed')
    seed=int(text,16)
    if text != f'0x{seed:016X}':
        raise ValueError('seed')
    return seed


def serve(q):
    op=q['op']
    if op=='hello':return dict(build=build,manifest=fingerprint)
    if op=='catalogue':
        coating.prepare()
        return dict(roots=roots+coating.nodes())
    if op=='mesh' and set(q)=={'op','selections','colours','flying'}:
        return native.packet(q['selections'],q['colours'],q['flying'])
    if op=='appearance' and set(q)=={'op','seed'}:
        seed=_seed(q['seed'])
        return dict(g.describe(descriptor,seed),colours=coating.pick(seed))
    if op in ('structure','paint') and set(q)=={'op','seeds'}:
        seeds=q['seeds']
        if not isinstance(seeds,list) or not 1<=len(seeds)<=256:
            raise ValueError('batch size')
        resolve=coating.pick if op=='paint' else lambda seed:g.describe(descriptor,seed)
        return dict(items=[(value, resolve(_seed(value))) for value in seeds])
    if op in ('bioCatalogue','bioStructure','bioPaint','bioBatch','bioDesign','bioMesh'):
        import bioparts
        if op=='bioCatalogue' and set(q)=={'op'}:
            return bioparts.catalogue()
        if op in ('bioStructure','bioPaint','bioBatch') and set(q)=={'op','seeds'}:
            seeds=q['seeds']
            if not isinstance(seeds,list) or not 1<=len(seeds)<=256:
                raise ValueError('batch size')
            resolve={'bioStructure':bioparts.structure,'bioPaint':bioparts.paint,
                     'bioBatch':bioparts.appearance}[op]
            return dict(items=[(value,resolve(_seed(value))) for value in seeds])
        if op=='bioDesign' and set(q)=={'op','selections','colours'}:
            return bioparts.design(q['selections'],q['colours'])
        if op=='bioMesh' and set(q)-{'seed'}=={'op','selections','colours','flying'}:
            import biomesh
            if type(q['flying']) is not bool:
                raise ValueError('pose')
            seed=_seed(q['seed']) if q.get('seed') is not None else None
            return biomesh.packet(q['selections'],q['colours'],q['flying'],seed)
    raise ValueError('bad asset request')


def main():
    check=Manifest(sys.modules[__name__])
    for line in sys.stdin:
        try:
            with contextlib.redirect_stdout(sys.stderr):
                q=json.loads(line)
                if q.get('op') in ('mesh','bioMesh'):
                    preview.prepare_model(sys.modules[__name__])
                check.validate()
                out=json.dumps(serve(q),allow_nan=False,separators=(',',':'))
        except Exception as e:
            out=json.dumps(dict(error=type(e).__name__))
        print(out,flush=True)

if __name__=='__main__':
    main()
