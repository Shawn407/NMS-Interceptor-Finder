"""Run optional engine checks with python -B -m scripts.verify_local MODE."""
import json
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from time import monotonic,sleep
from src.adapters.private import Private,BUILD,BANKS
from tests.live import require_live,engine_root,optional_cli
from src.adapters.source import Source
from src.main import serve
from src.search.sampler import Sampler
from src.search.verify import ecology_proven,verify,parse,portal
from src.core.design import blank
from src.core.catalogue import invalid

SUPPORTED_LEVELS={'HalfWeird','Low','Mid','Full'}
EMPTY_LEVELS={'Dead','Weird','Waterworld','GasGiant'}
EXCLUDED_BIOMES={'Dead','Weird','Waterworld','GasGiant','Test'}


class _Query:
    """At most one native confirmation, shared only within this one address."""
    def __init__(self,source,key):
        self.source=source
        self.key=key
        self.provider=source.provider
        self.build=source.build
        self.identity=source.identity
        self.model=source.model
        self.calls=0
        self.full=None

    def confirm(self,key):
        assert key==self.key
        self.calls+=1
        if self.full is None:
            self.full=self.source.confirm(key)
        return self.full


def _checked_worlds(key,full,hit):
    assert ecology_proven(hit) and hit['biomeName']
    levels={}
    biomes={}
    for world in full['planets']:
        if not world['dissonant']:
            continue
        code=portal(key,world['index'])
        level=world['buildingLevel']
        assert level in SUPPORTED_LEVELS|EMPTY_LEVELS,(code,level)
        if level in SUPPORTED_LEVELS and world['biome'] not in EXCLUDED_BIOMES:
            levels[code]=level
            biomes[code]=world['biome']
    assert hit['buildingLevels']==levels and hit['biomes']==biomes,(key,levels,biomes)
    assert hit['portals']==sorted(levels)


def compute(source,key):
    base=source.base(key)
    if not (base['valid'] and base['inhabited'] and base['hasInterceptor']):
        return None
    if isinstance(source,Source):
        query=_Query(source,key)
        result=verify(query,key,base,blank()['filter'])
        assert result.kind in ('empty','matched'),(key,result)
        if not result.hit:
            return None
        full=query.full
        _checked_worlds(key,full,result.hit)
        targets=[p for p in full['planets'] if portal(key,p['index']) in result.hit['portals']]
    else:
        # Legacy property-only channel used by the eight original fixtures.
        full=source.confirm(key)
        targets=[p for p in full['planets'] if p['dissonant']]
    if not targets:
        return None
    assert full['seed']==base['seed'] and full['valid'] and full['inhabited'] and full['hasInterceptor']
    targets.sort(key=lambda p:p['index'])
    return dict(portal=portal(key,targets[0]['index']),planetIndex=targets[0]['index'],
        biome=targets[0]['biome'],dissonantPlanets=[p['index'] for p in targets],
        seed=full['seed'],parts=full['parts'],overlay=full['colours']['SENTINELPROC.OVERLAY'],
        jetCount=len(set(full['flightEmitters'])),selections=full['selections'])

def samples():
    return json.loads((Path(__file__).resolve().parents[1]/'tests/fixtures/euclid.json').read_bytes())['samples']

def check(actual,expected,rows):
    assert actual,expected['id']
    diff={k:(v,expected[k]) for k,v in actual.items() if k!='selections' and v!=expected[k]}
    errors=invalid(rows,{r['path']:r['optionId'] for r in actual['selections']})
    print(expected['id'],actual['portal'],actual['seed'],actual['jetCount'],len(actual['parts']),actual['overlay'],diff,errors,flush=True)
    assert not diff and not errors

def live():
    from src.core.match import match,evidence
    src=require_live()
    assert src.info()['modelReady'] and src.status=='ready',src.info()
    try:
        with TemporaryDirectory() as tmp,serve(lambda url:None,data_root=tmp,source=src) as s:
            def api(action,**kw):return s.dispatch(dict(action=action,**kw))
            init=api('init')
            for preset in init['presets']:
                data=api('check',doc=preset)
                assert not data['errors'] and not data['invalid']
                mesh=api('mesh',doc=data['doc'])
                print(preset['name'],len(mesh['batches']),len(mesh['flightEmitters']),flush=True)
            hit=api('locate',portal='60A7997DFD2A')
            d=blank()
            d['design'].update(colours=hit['colours'],selections=hit['selections'],previewParts=hit['parts'])
            d=api('check',doc=d)['doc']
            for pose in ('flight','parked'):
                d['design']['pose']=pose
                mesh=api('mesh',doc=d)
                print(pose,len(mesh['batches']),len(mesh['flightEmitters']),flush=True)
                assert len(mesh['flightEmitters'])==hit['jetCount']==11
                if pose=='flight':
                    previous=mesh
                else:
                    assert mesh['batches']!=previous['batches']
                    assert mesh['flightEmitters']==previous['flightEmitters']
            lock=api('exact',doc=d)
            assert not lock['skipped'] and len(lock['locks'])==24
            d['filter'].update(must=lock['locks'],matchMode='exact')
            assert match(d['filter'],evidence(hit))[0]
            assert d==api('check',doc=api('export',doc=d))['doc']
            def wait(pid,minimum=None):
                end=monotonic()+100
                while monotonic()<end:
                    job=api('status',id=pid)
                    if job['status']!='running' or (minimum and job['done']>=minimum):
                        return job
                    sleep(.1)
                raise TimeoutError('search')
            for mode,size in [('single',6),('ten',2),('continuous',4)]:
                doc=blank()
                doc['search'].update(mode=mode,batchSize=size,stopOnMatch=mode=='continuous')
                pid=api('start',doc=doc)['id']
                if mode=='ten':
                    wait(pid,1)
                    api('pause',id=pid)
                    paused=api('status',id=pid)
                    assert paused['status']=='paused'
                    assert paused['remaining']+paused['done']==20
                    api('resume',id=pid)
                job=wait(pid)
                assert job['status']=='done',job
                if mode!='continuous':
                    assert job['done']==size*(10 if mode=='ten' else 1)
                else:
                    assert job['hits']==1
                    item=api('results',id=pid)['items'][0]
                    code=item['portal']
                    assert api('locate',portal=code)['seed']==item['seed']
                    api('collect',id=pid,portal=code)
                    api('delete',id=pid)
                    assert api('library')['items'][0]['portal']==code
                print(mode,job['done'],job['hits'],flush=True)
    finally:
        src.provider.close()
        src.model.close()


def rejected(source,api,code,count):
    key,_=parse(code)
    assert key[3]>=count
    for method in ('base','confirm'):
        # Both the public query and the underlying request must enforce the gate.
        for result in (getattr(source,method)(key),source.provider.request(method,key=key)):
            assert result['valid'] is False and result['normalCount']==count,(code,method,result)
            assert not result.get('seed') and not result.get('hasInterceptor'),code
    assert verify(source,key,source.base(key),blank()['filter']).kind=='empty'
    try:
        api('locate',portal=code)
    except ValueError as exc:
        print('新检查拒绝',code,key,'普通星数',count,'最大编号',count-1,str(exc),flush=True)
    else:
        raise AssertionError(('不应放行',code))


def eight(source,api,root,rows):
    # Isolated comparison of the previous property generator. It cannot supply
    # the application or validate a portal, and never receives expected values.
    fixtures=samples()
    assert len(fixtures)==8
    properties=Private(root,root/'env/Scripts/python.exe')
    try:
        assert properties.request('hello')==dict(build=BUILD,manifest=BANKS)
        print('第一层 · 仅复算属性，不判断可达性',flush=True)
        for sample in fixtures:
            key,_=parse(sample['portal'])
            result=compute(properties,key)
            check(result,sample,rows)
            if sample['id']=='L1':
                other,index=parse('1221997E2D2B')
                assert other==key and index not in result['dissonantPlanets']
    finally:
        properties.close()
    print('第二层 · 当期区域、普通门和坠船生态检查',flush=True)
    excluded={'L1':255,'L4':527}
    passed=[]
    unsuitable=[]
    for sample in fixtures:
        code=sample['portal']
        key,_=parse(code)
        base=source.base(key)
        print(sample['id'],'编号',key[3],'普通星数',base['normalCount'],flush=True)
        if sample['id'] in excluded:
            rejected(source,api,code,excluded[sample['id']])
            continue
        assert base['valid'] and 1<=key[3]<base['normalCount'] and base['starType'] in range(4)
        full=source.confirm(key)
        world=next(w for w in full['planets'] if w['index']==sample['planetIndex'])
        assert world['biome']==sample['biome'] and world['dissonant']
        print('生态和建筑等级',world['biome'],world['buildingLevel'],flush=True)
        if (base['abandoned'] or base['uncharted'] or world['buildingLevel'] in EMPTY_LEVELS
                or world['biome'] in EXCLUDED_BIOMES):
            assert verify(source,key,base,blank()['filter']).kind=='empty'
            try:
                api('locate',portal=code)
            except ValueError as exc:
                unsuitable.append(sample['id'])
                print('生态检查排除',code,str(exc),flush=True)
                continue
            raise AssertionError(('不应放行该天体',code))
        check(compute(source,key),sample,rows)
        hit=api('locate',portal=code)
        assert all(hit[k]==sample[k] for k in ('portal','seed','planetIndex','parts','jetCount'))
        assert all(hit[k]==base[k] for k in ('normalCount','starType'))
        _checked_worlds(key,full,hit)
        assert hit['biome']==sample['biome']
        print('合格天体',code,hit['biome'],hit['biomeName'],flush=True)
        passed.append(sample['id'])
    assert 'L3' in passed and set(passed+unsuitable)=={'L2','L3','C1','C2','C3','C4'}
    print('旧属性相符',len(fixtures),'新检查通过',passed,'区域拒绝',list(excluded),'生态排除',unsuitable)


def encounters(source,api):
    rules=next(d['filter'] for d in api('init')['presets'] if d['name']=='细腿单喷')
    for code in ('1158C5BB6403','302FC6BB4403'):
        key,index=parse(code)
        base=source.base(key)
        assert base['valid'] and base['inhabited'] and base['hasInterceptor'],(key,base)
        query=_Query(source,key)
        full=query.confirm(key)
        planet=next(p for p in full['planets'] if p['index']==index)
        assert planet['dissonant'] and full['seed']==base['seed']
        result=verify(query,key,base,blank()['filter'])
        print('门码复算',code,key,full['seed'],planet['biome'],planet['buildingLevel'],result.kind,flush=True)
        if code=='1158C5BB6403':
            # The pinned adapter normalizes its old "Exotic" alias to Weird.
            assert planet['biome']=='Weird' and planet['buildingLevel']=='Weird'
            assert result.kind=='empty' and not result.hit,result
            assert code in result.excluded
            try:
                api('locate',portal=code)
            except ValueError as exc:
                assert '该不谐天体属于奇异/死寂生态，游戏内不刷坠毁拦截机' in str(exc),str(exc)
                print(str(exc),flush=True)
            else:
                raise AssertionError('奇异生态不应成为坠船结果')
        else:
            assert planet['biome']=='Lush' and result.kind=='matched',result
            hit=api('locate',portal=code)
            assert hit['portal']==code and hit['planetIndex']==index and hit['biome']=='Lush'
            assert hit['biomeName'] and hit['seed']==full['seed'] and hit['jetCount']==1
            assert {'_PIT_B','_LIGHTS_C1'}<=set(hit['parts']) and 'planets' not in hit
            _checked_worlds(key,full,hit)
            assert verify(query,key,base,rules).kind=='matched'
            print('细腿单喷',hit['biomeName'],hit['jetCount'],hit['parts'],flush=True)
    # Same real system: the second world is dissonant but has zero
    # distress-signal density. Only the fifth world is an eligible target.
    bad,eligible_portal='203EDDB6B064','503EDDB6B064'
    key,_=parse(eligible_portal)
    query=_Query(source,key)
    v=verify(query,key,source.base(key),blank()['filter'])
    assert v.kind=='matched' and v.hit['portals']==[eligible_portal] and bad in v.excluded,v
    assert v.hit['biomes']=={eligible_portal:'Lush'} and v.hit['buildingLevels']=={eligible_portal:'Mid'}
    try:
        api('locate',portal=bad)
    except ValueError as exc:
        assert '奇异/死寂生态' in str(exc),exc
    else:
        raise AssertionError('不应自动替换手动核验的门码')
    assert api('locate',portal=eligible_portal)['portal']==eligible_portal
    print('混合天体',bad,'拒绝，只保留',eligible_portal,flush=True)
    key=(1027,-58,-1100,483)
    base=source.base(key)
    assert base['seed']=='0x16C3882FA05012E9',base
    verdict=verify(source,key,base,rules)
    print('第 3003 次后的断点',key,base['seed'],verdict.kind,flush=True)
    assert verdict.kind in ('matched','rejected'),verdict


def _segment(source,keys,rules):
    counts=[Counter() for _ in rules]
    native=Counter()
    for key in keys:
        base=source.base(key)
        native['base']+=1
        native['valid']+=int(base['valid'])
        query=_Query(source,key)
        for (name,rule),stats in zip(rules,counts):
            before=query.calls
            verdict=verify(query,key,base,rule)
            stats['done']+=1
            stats['checks']+=query.calls-before
            stats[verdict.kind]+=1
            if verdict.kind not in ('matched','empty','rejected'):
                raise AssertionError((name,key,base.get('seed'),verdict))
            if verdict.hit:
                hit=verdict.hit
                assert parse(hit['portal'])[0]==key and hit['seed']==base['seed']
                _checked_worlds(key,query.full,hit)
                assert hit['jetCount']>0
                print('命中',name,key,hit['portal'],hit['biomeName'],hit['jetCount'],flush=True)
        native['confirm']+=int(query.full is not None)
        if native['base']%500==0:
            print('区段进度',keys[0],native['base'],len(keys),flush=True)
    return native,counts


def four(source,dispatch,root,workers):
    if workers not in range(1,5):
        raise ValueError('只读进程数范围为 1 至 4')
    seed=secrets.randbits(53)
    rules=[]
    projects=set()
    scope=dict(kind='randomCenter',radius=1)
    for preset in dispatch(dict(action='init'))['presets']:
        doc=dispatch.checked(preset)
        doc['search'].update(mode='single',batchSize=5000,scope=scope,stopOnMatch=False)
        record=dispatch.store.create(doc,seed=seed)
        projects.add(record['id'])
        saved=dispatch.store.get(record['id'])
        assert saved['seed']==seed and saved['doc']==doc
        rules.append((doc['name'],saved['doc']['filter']))
    assert len(projects)==len(rules)==4
    keys=list(islice(Sampler(seed).keys(scope),5000))
    assert len(set(keys))==len(keys)==5000
    print('共同起点',seed,keys[0],'独立临时项目',len(projects),'只读进程',workers,flush=True)
    # Only the sources are parallel. Every key belongs to a single contiguous
    # segment, where all four production rules inspect the same base response.
    def segment(number):
        section=keys[5000*number//workers:5000*(number+1)//workers]
        if number==0:
            return _segment(source,section,rules)
        engine=Private(root)
        try:
            assert engine.request('hello')==dict(build=BUILD,manifest=BANKS)
            local=Source(engine,source.resources,source.build,True,source.model)
            assert local.identity==source.identity
            return _segment(local,section,rules)
        finally:
            engine.close()
    total=Counter()
    stats=[Counter() for _ in rules]
    with ThreadPoolExecutor(workers) as pool:
        for native,counts in pool.map(segment,range(workers)):
            total.update(native)
            for current,part in zip(stats,counts):
                current.update(part)
    assert total['base']==5000
    print('共同实查',dict(total),flush=True)
    for (name,_),row in zip(rules,stats):
        assert row['done']==row['matched']+row['rejected']+row['empty']==5000
        print(name,{k:row[k] for k in ('done','checks','matched','rejected','empty',
                                       'unknown_evidence','provider_error')},flush=True)


def tenk(source,api,rows):
    doc=blank()
    doc['search'].update(mode='single',batchSize=10000,scope=dict(kind='randomCenter',radius=1),
                         stopOnMatch=False)
    assert not any(doc['filter'][k] for k in ('must','exclude','absentGroups','prefer'))
    pid=api('start',doc=doc)['id']
    seen=set()
    best=None
    last=-1
    def priority(hit):
        return (hit['starType']!=0,len(hit['portals'])!=1,parse(hit['portal'])[0][3],hit['portal'])
    while True:
        job=api('status',id=pid)
        if last!=job['done']:
            if job['done']//1000!=last//1000:
                print('随机实查',job['done'],job['valid'],job['checks'],job['hits'],flush=True)
            last=job['done']
            deadline=monotonic()+180
        if monotonic()>deadline:
            raise TimeoutError(job)
        # The app retains only the most recent 100. Review overlapping windows
        # during settlement and retain just one candidate for the second query.
        if job['hits']-len(seen)>=50 or job['status']!='running':
            results=api('results',id=pid)
            assert not results['history']
            for hit in results['items']:
                key,_=parse(hit['portal'])
                assert hit['version']==source.identity[2] and 1<=key[3]<hit['normalCount']
                assert hit['starType'] in range(4) and hit['portal'] in hit['portals']
                seen.add(key)
                if best is None or priority(hit)<priority(best):
                    best=hit
        if job['status']!='running':
            break
        sleep(.25)
    print('tenk',{k:job[k] for k in ('done','valid','checks','hits')},flush=True)
    assert job['status']=='done' and job['done']==10000 and not job['remaining'],job
    assert job['hits']==len(seen) and 0<job['hits']<=job['checks'] and job['hits']<=job['valid']<10000,job
    assert best
    code=best['portal']
    key,planet=parse(code)
    hit=api('locate',portal=code)
    for field in ('portal','portals','normalCount','starType','seed','planetIndex','parts','biome','biomeName',
                  'selections','colours','jetCount','build','version'):
        assert hit[field]==best[field],field
    again=compute(source,key)
    assert all(again[k]==hit[k] for k in ('portal','seed','jetCount','parts'))
    assert [portal(key,i) for i in again['dissonantPlanets']]==hit['portals']
    labels={(r['path'],o['optionId']):o['name'] for r in rows if r['kind']=='part'
            for o in r['options'] if not o.get('empty')}
    parts=[labels[s['path'],s['optionId']] for s in hit['selections']
           if (s['path'],s['optionId']) in labels]
    print('欧几里得普通模式 · 离线复核通过，待到访',code,key,'普通星数',hit['normalCount'],
          '星色','黄绿蓝红'[hit['starType']],'天体',planet,again['biome'],
          '不谐天体序号',again['dissonantPlanets'],'种子',hit['seed'])
    print('外观','、'.join(parts),'覆盖层',again['overlay'],'飞行喷口',hit['jetCount'])


def run(mode,workers=1):
    if not __debug__:
        raise RuntimeError('此脚本需要启用断言')
    if mode=='live':
        return live()
    root=engine_root()
    source=require_live(root)
    try:
        source.require()
        assert source.identity[2]=='5b02525-readonly-3',source.identity
        print(source.identity,flush=True)
        rows=source.model.rows
        print('directory',len(rows),sum(len(r['options']) for r in rows))
        if mode in ('negative','eight','tenk','encounters','four'):
            with TemporaryDirectory() as tmp,serve(lambda _:None,data_root=tmp,source=source) as server:
                def api(action,**kw):return server.dispatch(dict(action=action,**kw))
                if mode=='four':
                    return four(source,server.dispatch,root,workers)
                if mode=='encounters':
                    return encounters(source,api)
                if mode=='eight':
                    return eight(source,api,root,rows)
                if mode=='tenk':
                    return tenk(source,api,rows)
                code='326CCE544238'
                assert parse(code)==((568,-50,1348,620),3)
                return rejected(source,api,code,523)
        if mode=='first':
            actual=compute(source,(-726,-103,2015,167))
            check(actual,next(row for row in samples() if row['id']=='L3'),rows)
        elif mode=='new':
            known={parse(row['portal'])[0] for row in samples()}
            for i in range(1,768):
                key=(417,37,-162,i)
                if key in known:continue
                result=verify(source,key,source.base(key),blank()['filter'])
                assert result.kind in ('empty','matched'),(key,result.kind)
                if result.hit:
                    hit=result.hit
                    again=compute(source,key)
                    assert all(again[k]==hit[k] for k in ('portal','seed','parts','jetCount'))
                    print('new',key,hit['portal'],hit['seed'],hit['jetCount'],len(hit['parts']))
                    return
            raise ValueError('no new result in region')
        else:raise ValueError('first / negative / eight / new / live / tenk / encounters / four [1..4]')
    finally:
        for engine in (source.provider,source.model):
            if engine:
                engine.close()

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description="核对本机引擎和游戏构建")
    parser.add_argument("mode",nargs="?",default="eight",
                        choices=("first","negative","eight","new","live","tenk","encounters","four"))
    parser.add_argument("workers",nargs="?",default=1,type=int,choices=range(1,5))
    args=parser.parse_args()
    optional_cli(run,args.mode,args.workers)
