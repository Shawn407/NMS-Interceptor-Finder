"""Offline tests and explicit native regressions for field records and galaxy selection."""
from itertools import combinations, product
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Lock
from time import monotonic, sleep
import unittest

from src.main import serve
from src.supercharge.geometry import SHAPES, classify, result
from src.supercharge.scan import Locator

L3='60A7997DFD2A'
LUSH='302FC6BB4403'


def wait(query, timeout=30):
    end=monotonic()+timeout
    while monotonic()<end:
        data=query()
        if data['state'] in ('done','failed','cancelled'):
            return data
        sleep(.015)
    raise AssertionError('定位未按时结束')


class Shapes(unittest.TestCase):
    # Independent oracle: stamp actual pieces on the board, with all eight
    # orientations. Four connected cells are classified by the shape they
    # cover here, without using the production graph/degree algorithm.
    pieces={
        'square':[(0,0),(0,1),(1,0),(1,1)],
        'T':[(0,0),(1,0),(2,0),(1,1)],
        'L':[(0,0),(1,0),(2,0),(2,1)],
        'Z':[(0,0),(0,1),(1,1),(1,2)],
        'I':[(0,0),(0,1),(0,2),(0,3)],
    }

    @staticmethod
    def placements(cells):
        for flip,x,y in product((True,False),(-1,1),(-1,1)):
            p=[(x*i,y*j) if flip else (x*j,y*i) for i,j in cells]
            (top,bottom),(left,right)=[(min(axis),max(axis)) for axis in zip(*p)]
            for r in range(1,4-(bottom-top)):
                for c in range(1,11-(right-left)):
                    yield frozenset((i-top+r,j-left+c) for i,j in p)

    def test_rotations_reflections_translations(self):
        cases=dict(self.pieces,trio=[(0,0),(0,1),(1,1),(2,2)])
        cases[None]=[(0,0),(0,1),(1,2),(2,2)]
        for kind,cells in cases.items():
            placements=set(self.placements(cells))
            self.assertTrue(placements)
            for p in placements:
                self.assertEqual(classify(sorted(p,reverse=True)),kind,p)

    def test_connected_triple_only_and_invalid(self):
        self.assertEqual(classify([[1,10],[2,10],[3,10],[2,1]]),'trio')
        self.assertEqual(classify([[3,1],[3,2],[3,3],[3,4]]),'I')
        self.assertIsNone(classify([[1,1],[1,2],[3,1],[3,2]]))
        self.assertIsNone(classify([[1,9],[1,10],[2,1],[2,2]]))
        for q in ([],[[1,1]]*4,[(1,1),(1,2),(2,1),(2,11)],[(0,1),(1,2),(1,1),(0,2)],
                  [(1,1),(2,1),(3,1),(4,1)]):
            with self.assertRaises(ValueError):
                classify(q)

    def test_all_grids(self):
        from collections import Counter
        self.assertEqual(SHAPES,tuple(self.pieces)+('trio',))
        board=set(product(range(1,4),range(1,11)))
        expected={}
        for kind,cells in self.pieces.items():
            for piece in set(self.placements(cells)):
                self.assertNotIn(piece,expected)
                expected[piece]=kind
        # A straight or bent triple plus one cell touching none of its
        # edges. The spare cell may still touch a corner.
        for triple in ([(0,0),(0,1),(0,2)],[(0,0),(0,1),(1,1)]):
            for piece in set(self.placements(triple)):
                for r,c in board-piece:
                    if all(abs(i-r)+abs(j-c)>1 for i,j in piece):
                        four=piece|{(r,c)}
                        self.assertNotIn(four,expected)
                        expected[four]='trio'
        tally=Counter()
        for cells in combinations(sorted(board),4):
            actual=classify(cells)
            self.assertEqual(actual,expected.get(frozenset(cells)),cells)
            tally[actual]+=1
        self.assertEqual(sum(tally.values()),27405)
        self.assertEqual(tally,{'square':18,'T':50,'L':100,'Z':50,'I':21,
                                'trio':2298,None:24868})

    def test_new_shapes_retain_initial_and_upgrade_positions(self):
        for kind in ('Z','I'):
            initial,extra=self.pieces[kind][:3],self.pieces[kind][-1]
            before=[[r+1,c+1] for r,c in initial]
            added=[extra[0]+1,extra[1]+1]
            item=result(dict(lat=0,lon=0,rank='A',initial=before,final=before+[added]))
            self.assertEqual((item['type'],item['initial'],item['added']),(kind,before,[added]))

    def test_field_layout_and_missing_inherited_slots(self):
        for col,new,kind in [(9,[2,10],'T'),(10,[2,1],'trio')]:
            init=[[i,col] for i in range(1,4)]
            item=dict(initial=init,rank='A',lat=-42.038,lon=-152.675,final=init+[new])
            self.assertEqual(result(item)['added'],[new])
            self.assertEqual(result(item)['type'],kind)
            for changes in (dict(rank='S'),dict(initial=[[1,1]]*3),dict(lat=float('nan')),
                            dict(lon=181),dict(initial=[[2,3],[2,4],[2,5]])):
                with self.assertRaises(ValueError):
                    result(item|changes)


class Batches:
    parallelism=3
    def __init__(self):
        self.hold=Event()
        self.joined=Event()
        self.guard=Lock()
        self.active=0
    def bind(self,fn):
        return fn
    def discard(self):
        pass
    def candidates(self,key,body,galaxy):
        self.grid_galaxy=galaxy
        return dict(craft='0x0123456789ABCDEF'),[[i,0,0,format(i,'016x'),520] for i in range(1,145)]
    def predict(self,params,cells):
        with self.guard:
            self.active+=1
            if self.active>=2:
                self.joined.set()
        self.hold.wait(4)
        return [dict(lat=0,lon=i,rank='S',initial=[[1,1],[2,1],[1,2],[2,2]],
                     final=[[1,1],[2,1],[1,2],[2,2]],key=key) for i,_,_,key,_ in cells]


class Session(unittest.TestCase):
    def test_manual_special_systems_still_require_real_star_and_matching_type(self):
        from src.adapters.region import classify as reason
        for index,flag in [(0x79,3),(0x7A,1)]:
            self.assertTrue(reason(index,507,0,flag))
            self.assertFalse(reason(index,507,0,flag,locator=True))
            self.assertTrue(reason(index,index,0,flag,locator=True))
            self.assertTrue(reason(index,507,0,2,locator=True))
            self.assertTrue(reason(index+2,507,0,flag,locator=True))
            self.assertTrue(reason(1022,507,4,flag,65,locator=True))

    def test_dimension_boundaries_cache_and_grid(self):
        source=Batches()
        source.hold.set()
        calls=[]
        def lookup(code,galaxy):
            calls.append(galaxy)
            return dict(portal=code,galaxy=galaxy,seed='0x0123456789ABCDEF')
        scan=Locator(source,lookup)
        self.addCleanup(scan.close)
        request=dict(action='scCheck',portal=L3)
        self.assertEqual(scan(request)['galaxy'],0)
        for i in (0,9,9,255,255,0):
            self.assertEqual(scan(dict(request,galaxy=i))['galaxy'],i)
        self.assertEqual(calls,[0,9,255,0])
        for verb in ('scCheck','scStart'):
            for bad in (-1,256,False,None,'9',0.0,[]):
                with self.assertRaises(ValueError):
                    scan(dict(request,action=verb,galaxy=bad))
        start=scan(dict(request,action='scStart',galaxy=9))
        result=wait(lambda:scan(dict(action='scStatus',ticket=start['ticket'])))
        self.assertEqual((result['state'],result['galaxy'],result['hit']['galaxy']),('done',9,9))
        self.assertEqual(source.grid_galaxy,9)

    def test_region_and_recheck_are_scoped_to_dimension(self):
        from src.adapters.pool import Pool
        from tests.test_pool import Worker
        class GalaxyWorker(Worker):
            mismatch=False
            def request(self,op,**kw):
                row=super().request(op,**kw)
                if op in ('scan','recheck'):
                    row['galaxy']=kw['galaxy']+int(self.mismatch)
                return row
        pool=Pool(None,count=1,factory=GalaxyWorker)
        self.addCleanup(pool.close)
        k=(1,2,3,1)
        for i in (0,9,0,255,9):
            src=pool.locator_source(None,i)
            self.assertEqual(src.base(k)['galaxy'],i)
            self.assertEqual(src.confirm(k)['galaxy'],i)
        self.assertEqual(pool.fleet.map.calls['map'],3)
        GalaxyWorker.mismatch=True
        with self.assertRaises(ValueError):
            src.confirm(k)

    def test_offline_and_strict_api(self):
        with TemporaryDirectory() as root, serve(lambda url:None,Path(root)) as app:
            run=app.dispatch
            self.assertFalse(run(dict(action='capabilities'))['scReady'])
            for action in ('scCheck','scStart','scStatus','scCancel'):
                with self.assertRaisesRegex(ValueError,'只读|离线'):
                    run(dict(action=action,portal=L3))
            self.assertFalse(list(Path(root).rglob('*.sqlite')))

    def test_uncertain_systems_and_wrong_body_do_not_reach_grid(self):
        from src.search.projects import locate
        from tests.test_pool import Worker
        from src.adapters.pool import Pool

        class Worlds(Worker):
            world={}
            sys={}
            def request(self,op,**kw):
                row=super().request(op,**kw)
                if op in ('scan','recheck'):
                    row.update(self.sys)
                    row['planets'][0].update(self.world)
                return row

        provider=Pool(None,count=1,factory=Worlds)
        self.addCleanup(provider.close)
        source=provider.source('sites',None)
        scan=Locator(source.provider,lambda code,galaxy:locate(source,code,specified=True))
        self.addCleanup(scan.close)
        for system,world,why in [
                ({'abandoned':True,'hasInterceptor':False,'seed':None},{},'废弃'),
                ({'uncharted':True,'inhabited':False,'hasInterceptor':False,'seed':None},{},'无人'),
                ({},{'dissonant':False},'不是不谐'),
                *[({},dict(biome=k,buildingLevel=k),v) for k,v in
                  [('Weird','奇异'),('Dead','死寂'),('Waterworld','水世界'),('GasGiant','气态巨行星')]]]:
            Worlds.sys,Worlds.world=system,world
            ticket=scan(dict(action='scStart',portal='100100000000'))['ticket']
            data=wait(lambda:scan(dict(action='scStatus',ticket=ticket)))
            self.assertEqual(data['state'],'failed')
            self.assertIn(why,data['reason'])
            self.assertEqual((data['items'],data['scanned'],data['total']),([],0,0))
        self.assertEqual(provider.fleet.workers[0].calls['siteGrid'],0)

    def test_one_system_worker_uses_idle_map_only_for_small_batches(self):
        from concurrent.futures import ThreadPoolExecutor
        from unittest.mock import patch
        from src.adapters.pool import Pool
        from threading import Barrier
        barrier=Barrier(2,timeout=2)
        class Helper:
            def __init__(self,role):
                self.role=role
            def request(self,op,**kw):
                if op=='siteGrid':
                    self_test.assertEqual(self.role,'system')
                    return dict(params={},cells=[],galaxy=kw['galaxy'])
                if kw['cells']:
                    barrier.wait()
                return dict(points=self.role)
            def close(self):
                pass
        self_test=self
        pool=Pool(None,count=1,factory=Helper)
        self.addCleanup(pool.close)
        with patch('os.process_cpu_count',return_value=6,create=True):
            client=pool.client('sites')
            self.assertEqual(client.parallelism,2)
        self.assertEqual(pool.client('jobs').parallelism,1)
        client.candidates((0,0,0,1),1)
        with ThreadPoolExecutor(2) as threads:
            roles=list(threads.map(lambda i:client.predict({},[i]),(1,2)))
        self.assertCountEqual(roles,['map','system'])
        with pool.fleet.map_lock:
            self.assertEqual(client.predict({},[]),'system')
        self.assertEqual(len(pool.fleet.workers),1)

    def test_error_does_not_report_partial_batch_as_complete(self):
        source=Batches()
        source.predict=lambda params,chunk:[]
        scan=Locator(source,lambda code,galaxy:dict(seed='0123456789abcdef',portal=code,galaxy=galaxy))
        self.addCleanup(scan.close)
        ticket=scan(dict(action='scStart',portal=LUSH))['ticket']
        data=wait(lambda:scan(dict(action='scStatus',ticket=ticket)))
        self.assertEqual(data['state'],'failed')
        self.assertEqual(data['scanned'],0)
        self.assertIn('缺失',data['reason'])

    def test_cancel_restart_stale_responses_and_no_parameter_injection(self):
        source=Batches()
        def check(code,galaxy):
            return dict(portal=code,galaxy=galaxy,seed='0x0123456789ABCDEF')
        scan=Locator(source,check)
        self.addCleanup(scan.close)
        self.addCleanup(source.hold.set)
        for payload in (dict(action='scStart',portal=L3,cells=[]),dict(action='scPredict'),
                        dict(action='scStart',portal=[]),dict(action='scStart',portal='XX')):
            with self.assertRaises(ValueError):
                scan(payload)
        start=lambda:scan(dict(action='scStart',portal=L3))
        a=start()['ticket']
        self.assertTrue(source.joined.wait(2))
        with self.assertRaises(ValueError):
            start()
        self.assertEqual(scan(dict(action='scCancel',ticket=a))['state'],'cancelled')
        b=start()['ticket']
        self.assertNotEqual(a,b)
        source.hold.set()
        with self.assertRaises(ValueError):
            scan(dict(action='scCancel',ticket=a))
        status=wait(lambda:scan(dict(action='scStatus',ticket=b)))
        self.assertEqual(status['state'],'done',status['reason'])
        self.assertEqual(status['counts'],dict(square=144,T=0,L=0,Z=0,I=0,trio=0))
        self.assertEqual(status['scanned'],status['total'])
        self.assertEqual([i['lon'] for i in status['items']],list(range(1,145)))


def field_check(run):
    """Caller owns a real session, isolated data root and process cleanup."""
    for code,why in [('326CCE544238','普通传送门'),('1158C5BB6403','奇异')]:
        try:
            run(dict(action='scCheck',portal=code))
        except ValueError as e:
            assert why in str(e),e
            print(code,str(e),flush=True)
        else:
            raise AssertionError(code)
    for code,name,total,counts in [(L3,'熔岩',1747,(0,2,1,1,0,44)),(LUSH,'繁茂',1015,(0,0,0,0,0,8))]:
        hit=run(dict(action='scCheck',portal=code))
        assert hit['biomeName']==name and hit['planetIndex']==int(code[0])
        assert hit['selections'] and hit['colours']
        ticket=run(dict(action='scStart',portal=code))['ticket']
        status=wait(lambda:run(dict(action='scStatus',ticket=ticket)),90)
        print(code,status['state'],status['reason'],status['total'],status['counts'],status['elapsed'],flush=True)
        assert status['state']=='done' and status['scanned']==status['total']==total
        assert tuple(status['counts'][k] for k in SHAPES)==counts
        if code==L3:
            for lat,lon,col,new,typ in [(-42.038,-152.675,9,[2,10],'T'),(-45.551,-158.995,10,[2,1],'trio')]:
                point,=[x for x in status['items'] if (round(x['lat'],3),round(x['lon'],3))==(lat,lon)]
                assert (point['rank'],point['type'])==('A',typ)
                start=[[i,col] for i in (1,2,3)]
                assert sorted(point['initial'])==start and point['added']==[new]
                assert sorted(point['final'])==sorted(start+[new])
                print('定位回归通过',point,flush=True)
        assert run(dict(action='locate',portal=code))==hit
    return True


# Native regression observations for this build, independent of field verification.
# Index is zero-based here and in the protocol. The player selects index + 1.
DESTINATIONS = (
    (0,'207A0292EFB6','冰冻',1,35,(0,0,6,0,0,1)),
    (0,'10790292EFB6','繁茂',3,1761,(0,1,0,0,0,355)),
    (0,'10210292EFB6','繁茂',0,439,(0,0,0,0,0,16)),
    (9,'10210292EFB6','有毒',0,1020,(0,0,0,0,0,140)),
    (255,'607A0292EFB6','熔岩',1,1784,(0,2,0,0,2,24)),
)


def dimension_check(run):
    from src.search.verify import parse
    pair=[]
    for index,code,name,special,total,counts in DESTINATIONS:
        args=dict(portal=code,galaxy=index)
        hit=run(dict(action='scCheck',**args))
        assert (hit['galaxy'],hit['biomeName'],hit['anomaly'])==(index,name,special)
        assert hit['planetIndex']==int(code[0]) and hit['selections'] and hit['colours']
        ticket=run(dict(action='scStart',**args))['ticket']
        result=wait(lambda:run(dict(action='scStatus',ticket=ticket)),90)
        assert result['state']=='done' and result['galaxy']==index and result['hit']==hit
        assert result['scanned']==result['total']==total
        assert tuple(result['counts'][s] for s in SHAPES)==counts
        assert len(result['items'])==sum(counts)
        print(index+1,code,name,hit['seed'],total,result['counts'],result['elapsed'],flush=True)
        if code=='10210292EFB6':
            natural=next(p for p in result['items'] if p['rank']=='S')
            pair.append((hit['seed'],natural['final']))
        if special and index==0:
            key,_=parse(code)
            for source in (run.jobs.source,run.source):
                rejected=source.base(key)
                assert rejected['valid'] is False and '特殊星系' in rejected['reason']
    assert pair==[('0xD6B4FE0BE923834B',[[1,7],[2,8],[2,9],[2,10]]),
                  ('0xBC95F0454C53B2A2',[[2,6],[2,7],[2,8],[2,10]])]
    try:
        run(dict(action='scCheck',portal='207A0292EFB6',galaxy=9))
    except ValueError as exc:
        assert '不是不谐' in str(exc)
    else:
        raise AssertionError('未拦截其他维度的非不谐天体')


def live_check():
    from tests.live import require_live
    local=require_live()
    try:
        with TemporaryDirectory() as d, serve(lambda url:None,Path(d),local) as server:
            assert field_check(server.dispatch)
            dimension_check(server.dispatch)
            assert not list(Path(d).rglob('*.sqlite'))
    finally:
        for w in (local.provider,local.model):
            if w:
                w.close()


if __name__=='__main__':
    from tests.live import optional_cli
    optional_cli(live_check)
