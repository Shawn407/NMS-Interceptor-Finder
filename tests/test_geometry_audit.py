"""Only native_check() opts into the verified read-only local model.

Run explicitly with python -B -X utf8 -m tests.test_geometry_audit.
The regular suite exercises the detector with synthetic bounds only.
"""
from base64 import b64decode
from collections import Counter,defaultdict
from math import dist,isfinite
from pathlib import Path
from tempfile import TemporaryDirectory
import inspect
import json
import subprocess
import unittest


class GeometryAudit(unittest.TestCase):
    # A unit here represents one indexed batch, not a whole aircraft's AABB.
    path='wing/fold/extra'
    reference_mesh=(1800,900,(-5,1,-4),(5,2,0))

    def check_parts(self,batches):
        _audit({self.path:'wing'},batches)

    def test_valid(self):
        self.check_parts([(self.path,*self.reference_mesh)])

    def test_missing(self):
        with self.assertRaisesRegex(AssertionError,'缺件'):
            self.check_parts([('body',*self.reference_mesh)])

    def test_collapsed(self):
        with self.assertRaisesRegex(AssertionError,'缩成点'):
            self.check_parts([(self.path,1800,900,(2,1,0),(2.000001,1,0))])

    def test_lights_alone_are_not_wings(self):
        with self.assertRaisesRegex(AssertionError,'实体'):
            self.check_parts([(self.path,8,4,(-6,2,-9),(6,2.1,-8.9))])

    def test_displaced_batch(self):
        with self.assertRaisesRegex(AssertionError,'远离'):
            self.check_parts([(self.path,*self.reference_mesh),(self.path,1800,900,(60,1,0),(68,2,4))])

    def test_displaced_tip_within_ship_bounds(self):
        with self.assertRaisesRegex(AssertionError,'翼尖灯'):
            _gap([(3,2,-7),(-3,2,-7)],[(3,2,-7),(-6,2,-10)])


def _audit(expected,batches):
    for path,n,faces,lo,hi in batches:
        assert n>=3 and faces and all(map(isfinite,(*lo,*hi))),('无效网格',path)
        # The largest wing reaches about 11 units from the origin in this build.
        assert max(map(abs,(*lo,*hi)))<16,('远离机身',path,lo,hi)
        span=sorted(b-a for a,b in zip(lo,hi))
        assert span[-2]>.0001 and span[-1]>.001,('缩成点或线',path,span)
    for path,role in expected.items():
        direct=[b for b in batches if b[0]==path]
        assert direct,('缺件',path)
        if role=='wing':
            tree=direct+[b for b in batches if b[0].startswith(path+'/')]
            assert any(n>=64 and f>=30 and sorted(b-a for a,b in zip(lo,hi))[-2]>.25
                       for _,n,f,lo,hi in tree),('未找到实体翼面',path)


def _gap(lamps,fin):
    assert lamps and fin,'翼尖灯或对应翼鳍缺失'
    gap=max(min(dist(p,q) for q in fin) for p in lamps)
    assert gap<.1,('翼尖灯悬空',gap)
    return gap


def _scene_index():
    """Runs in the checked helper under its read-only hook, returning only counts."""
    import worker
    from shapes import generator as g,model3d as m
    import json
    worker.validate()
    options={oid for ids in g.all_parts('sentinel').values() for oid in ids}
    trunc=sorted((o for o in options if len(o)>=m._TRUNC_LEN),key=len,reverse=True)
    mounts={'':[]}
    refs=[]

    def visit(geom,node,chain,scenes,stages):
        typ,name,_,attrs,children=node
        if typ in ('COLLISION','LIGHT','EMITTER') or m._hidden(typ,name,attrs):
            return
        owner=m._canon(name.upper(),options,trunc)
        if owner in options:
            chain=(*chain,owner)
            mounts.setdefault('/'.join(chain),[])
        stages=stages|{name.upper()}
        if typ=='REFERENCE' and attrs.get('SCENEGRAPH'):
            target=m._scene_path(attrs['SCENEGRAPH'])
            assert target not in scenes and len(scenes)<=12,('循环引用',chain)
            sub=m._parsed(target)
            assert sub,('挂载引用失效',chain)
            refs.append(target)
            visit(*sub,chain,(*scenes,target),stages)
        if typ=='MESH':
            suffix=m.LOD_SUFFIX.search(name)
            if attrs.get('LODLEVEL','0')!='0' or (suffix and suffix.group(1)!='0'):
                return
            mat=attrs.get('MATERIAL','')
            kind=m._material_class(mat)[0]
            jet=kind==m.MAT_JET
            if (attrs.get('HASH') and m.mat_class(mat)!='skip' and kind not in m.MAT_SKIP
                    and kind is not None and 'STAGE2' not in stages and (not jet or 'STAGE1' in stages)):
                p,_,_,idx=m._meshset(geom)[int(attrs['HASH'])]
                assert len(p)>=3 and len(idx)%3==0 and int(idx.max())<len(p),chain
                mounts['/'.join(chain)].append((len(p),len(idx)//3,jet))
        for child in children:
            visit(geom,child,chain,scenes,stages)

    root=g.ROOTS['sentinel'].upper().replace('.DESCRIPTOR.MBIN','.SCENE.MBIN')
    visit(*m._parsed(root),(),(root,),set())
    worker.validate()
    print(json.dumps([len(refs),mounts]))


def _mounts(root):
    from src.adapters.private import PACKAGE_ID,helper_digest
    if helper_digest(root)!=PACKAGE_ID:
        raise RuntimeError('只读组件已变更')
    code=inspect.getsource(_scene_index)+'\n_scene_index()'
    data=subprocess.check_output([root/'env/Scripts/python.exe','-E','-s','-B','-X','utf8','-c',code],
                                 cwd=root,timeout=90)
    refs,mounts=json.loads(data)
    assert refs==31 and len(mounts)==273,(refs,len(mounts))
    print('场景引用',refs,'部件挂载',len(mounts)-1,flush=True)
    return mounts


def _cases(api,init,rows):
    yield '骨架',init['skeleton']
    for i,doc in enumerate(init['presets']):
        yield '预设'+str(i+1),doc
    combinations={
        '折叠黑鳍下喷口长鼻双牙':('_TYPE_BLACK1Q','_JETBOT_A','_TEETH_A'),
        '折叠白鳍坦克腿短鼻':('_TYPE_WHITE1Q','_WINGSU_LEGS','_AFRONT_SNOUT1'),
        '支架折叠黑鳍':('_TYPE_BLACK1QZ','_NWBOT_FULL'),
        '支架折叠白鳍':('_TYPE_WHITE1QZ','_NWBOT_HALF'),
        '开放上下翼轻裙背脊':('_WINGSO_OTOP','_JETBOTS_A','_ASKIRTING_A7','_BODYA_1N','_TOPFLAP_A'),
        '闭合上下翼重裙':('_WINGSO_CTOP','_JETBOT_A','_SKIRT_A','_AFRONT_SNOUT1'),
    }
    for label,ids in [*combinations.items(),*((oid,(oid,)) for oid in rows)]:
        doc=init['skeleton']
        for oid in ids:
            row=rows[oid]
            for path,value in [*row['requires'].items(),(row['path'],oid)]:
                doc=api(dict(action='choose',assembly=True,doc=doc,path=path,optionId=value))['doc']
        assert set(ids)<={s['optionId'] for s in doc['design']['selections']},label
        yield label,doc


def _measure(packet,selected,mounts,flying):
    parts={'':''}
    for path,oid in selected.items():
        parts[path]='/'.join([*path.split('/')[1::2],oid])
    counts=Counter((path,n,f) for path,key in parts.items() for n,f,jet in mounts[key] if flying or not jet)
    lamps={p for p,key in parts.items() if 0<sum(n for n,_,_ in mounts[key])<=12}
    fins={p:p+'/'+selected[p]+'/_TYPE_' for p in lamps}
    expected={p:'wing' if p in lamps else 'direct' for p,_,_ in counts}
    batches=[]
    points=defaultdict(list)
    for b in packet['batches']:
        path=b['path']
        xyz=memoryview(b64decode(b['positions'],validate=True)).cast('f')
        idx=memoryview(b64decode(b['indices'],validate=True)).cast('I')
        n=len(xyz)//3
        assert n*3==len(xyz) and len(idx)%3==0 and max(idx)<n
        assert all(map(isfinite,xyz)),path
        used=set(idx)
        assert len(used)>=3,path
        vertices=zip(*[xyz[a::3] for a in range(3)])
        positions=[p for i,p in enumerate(vertices) if i in used]
        axes=list(zip(*positions))
        batches.append((path,n,len(idx)//3,tuple(map(min,axes)),tuple(map(max,axes))))
        if path in lamps or path in fins.values():
            points[path].extend(positions)
    _audit(expected,batches)
    actual=Counter((p,n,f) for p,n,f,_,_ in batches)
    assert counts==actual,('场景挂载与渲染批次不符',counts-actual,actual-counts)
    gaps={selected[fin]:_gap(points[p],points[fin]) for p,fin in fins.items()}
    return batches,gaps


def native_check():
    from tests.live import require_live, engine_root
    from src.main import serve
    root=engine_root()
    source=require_live(root)
    failures=[]
    total=Counter()
    measured={}
    try:
        mounts=_mounts(root)
        assert source.info()['modelReady'],'本机构建未就绪'
        with TemporaryDirectory() as directory,serve(lambda _:None,Path(directory),source) as server:
            api=server.dispatch
            init=api(dict(action='init'))
            rows={o['optionId']:r for r in init['rows'] if r['kind']=='part' for o in r['options']}
            assert len(rows)==272
            for label,doc in _cases(api,init,rows):
                state=api(dict(action='check',doc=doc))
                assert not state['invalid'],label
                design=state['doc']['design']
                selected={s['path']:s['optionId'] for s in design['selections']}
                for pose in ('flight','parked'):
                    design['pose']=pose
                    packet=api(dict(action='mesh',doc=state['doc']))
                    try:
                        batches,gaps=_measure(packet,selected,mounts,pose=='flight')
                    except AssertionError as e:
                        failures.append((label,pose,str(e)))
                        print('未通过',label,pose,str(e)[:240],flush=True)
                        continue
                    measured.update({(p,pose):v for p,v in gaps.items()})
                    count=sum(b[1] for b in batches)
                    total.update(cases=1,batches=len(batches),vertices=count)
                    if label not in rows:
                        print(label,pose,len(batches),count,flush=True)
    finally:
        for worker in (source.model,source.provider):
            if worker:
                worker.close()
    print(total,'灯鳍配对',len(measured),'最大间隙',max(measured.values(),default=None))
    assert not failures,(len(failures),failures[:3])
    assert len(measured)==48


if __name__=='__main__':
    from tests.live import optional_cli
    optional_cli(native_check)
