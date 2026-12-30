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
from galaxy import generate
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
roots=hierarchy(g.load_descriptor(g.resolve_root('sentinel'),None))
def choices(seed):
    stack=['']
    result=[]
    for depth,group,oid,*_ in g.explain(seed,'sentinel'):
        path=stack[depth]+group
        stack[depth+1:]=[path+'/'+oid+'/']
        result.append(dict(path=path,optionId=oid))
    return result
def serve(q):
    validate()
    op=q['op']
    if op=='hello':return dict(build=build,manifest=fingerprint)
    if op=='catalogue': return dict(roots=roots+coating.nodes())
    if op=='mesh' and set(q)=={'op','selections','colours','flying'}:
        return native.packet(q['selections'],q['colours'],q['flying'])
    if op not in ('base','confirm') or set(q)!={'op','key'}: raise ValueError('bad request')
    key=tuple(q['key'])
    if not 1<=key[-1]<=767:raise ValueError('domain')
    row=generate(key,op=='confirm')
    if not row['inhabited'] or not row['hasInterceptor']:
        row.update(hasInterceptor=False,seed=None)
    if op=='base' and row['hasInterceptor']:
        seed=int(row['seed'],16)
        row.update(parts=g.part_ids(seed,'sentinel'),selections=choices(seed),deepCatalogue=True)
    if op=='confirm' and row['valid'] and row['inhabited'] and row['hasInterceptor'] and any(p['dissonant'] for p in row['planets']):
        seed=int(row['seed'],16)
        row.update(parts=g.part_ids(seed,'sentinel'),selections=choices(seed),deepCatalogue=True,
            colours=coating.pick(seed),
            flightEmitters=list(emit.flight(appearance.meshes(seed))))
    return dict(row,build=build,address=key)
if __name__=='__main__':
    for line in sys.stdin:
        try:
            with contextlib.redirect_stdout(sys.stderr):
                out=json.dumps(serve(json.loads(line)),allow_nan=False,separators=(',',':'))
        except Exception as e:
            out=json.dumps(dict(error=type(e).__name__))
        print(out,flush=True)
