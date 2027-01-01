"""Living Ship operations. Only galaxy and site queries cross the CLI boundary."""
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
import secrets
import sqlite3
from threading import RLock
from time import monotonic
from uuid import uuid4

if __package__.startswith('src.'):
    from ..designer.living import LivingDesign
    from ..storage.living import LivingStore
else:
    from designer.living import LivingDesign
    from storage.living import LivingStore
from .jobs import Rates, _should_stop
from .sampler import Sampler
from .sites import sites, STRICT, KINDS, requested_shapes
from .verify import BIOMES, BUILDABLE, parse, portal, tier


def _shapes(name):
    if name=='all':
        return ()
    if name=='strict':
        return STRICT
    if name in KINDS:
        return (name,)
    raise ValueError('未知增压布局')


def _number(value,lo,hi):
    if type(value) is not int or not lo<=value<=hi:
        raise ValueError('数字超出允许范围')
    return value


def _site(record,code,dimension,meta):
    return dict(record,shipType='living',id=f"{dimension}-{code}-{record['siteSeed']}",
                portal=code,planet=int(code[0]),dimension=dimension,biomeName=BIOMES[meta['biome']],
                score=record.get('score'))


def _worlds(row):
    if not row['valid'] or not row['inhabited'] or row['abandoned'] or row['uncharted']:
        return []
    return [portal(row['address'],p['index']) for p in row['planets']
            if p['biome'] in BIOMES and p['buildingLevel'] in BUILDABLE]


def _header(row):
    out={k:v for k,v in row.items() if k not in ('items','cursor','startSeed','selected','progress')}
    if row.get('kind')=='search':
        # A goal can be met midway through the first system. Never advance
        # the durable system cursor just to display that visited system.
        out['visitedSystems']=row['systems']+int(bool(row.get('cursor')))
        out.setdefault('mode','fixed')
        out.setdefault('stopRule','none')
        out.setdefault('skipped',0)
        out.setdefault('speed',round(row['scanned']/max(.001,row['elapsed']),1))
        if row['status']!='running':
            out.update(threads=0,speed5=0)
    return out


def _checked_key(value):
    if not isinstance(value,str) or not 1<=len(value)<=100:
        raise ValueError('记录编号无效')
    return value


class Task:
    def __init__(self,state,provider):
        self.state=state
        self.client=provider
        now=monotonic()
        self.start=now-state['elapsed']
        self.rate=Rates(now,state.get('scanned',0),state['elapsed'])
        if state.get('kind')=='search':
            state.setdefault('mode','fixed')
            state.setdefault('stopRule','none')
            state.update(threads=0,speed5=0)
        state.update(status='running',error='')

    def time(self):
        if self.state['status']=='running':
            now=monotonic()
            self.state['elapsed']=round(now-self.start,3)
            if self.state['kind']=='search':
                _,self.state['speed'],self.state['speed5']=self.rate.read(now)
                info=getattr(self.client,'telemetry',None)
                if isinstance(info,dict):
                    self.state.update(info)

    def alive(self):
        if self.state['status']!='running':
            raise InterruptedError('已停止扫描')


class Living:
    """One restartable search plus independent one-planet and lucky sessions."""
    def __init__(self,root,source,pool):
        self.design=LivingDesign(source.model if source.info()['modelReady'] else None)
        self.pool=pool
        self.store=LivingStore(root)
        self.lock=RLock()
        self.executor=ThreadPoolExecutor(3,thread_name_prefix='living')
        self.tasks={}
        self.delivered={}
        self.closed=False

    def _saved(self,key):
        records=self.store.records('project',key)
        if not records:
            raise ValueError('找不到任务，请重新选择')
        state=records[0]
        if state['status']=='running':
            state.update(status='paused')
        return state

    def _current(self,key):
        for task in self.tasks.values():
            if task.state['id']==key:
                task.time()
                return task.state
        return self._saved(key)

    def _list(self):
        with self.lock:
            current=self.tasks.get('search')
            projects=[]
            for row in self.store.records('project'):
                if current and current.state['id']==row['id']:
                    current.time()
                    row=current.state
                elif row['status']=='running':
                    row['status']='paused'
                projects.append(_header(row))
            return dict(blueprints=self.store.records('blueprint'),projects=projects,
                        favorites=self.store.records('favorite'))

    def __call__(self,p):
        try:
            return self._handle(p)
        except (sqlite3.Error,OSError) as exc:
            raise ValueError('生物船记录读写失败，请检查数据目录和磁盘空间') from exc
        except (KeyError,TypeError) as exc:
            raise ValueError('生物飞船请求字段不完整') from exc

    def _handle(self,p):
        action=p['action']
        if action=='bioInit':
            return self.design.catalogue
        if action=='bioDesign':
            return self.design.design(p['doc'])
        if action=='bioMesh':
            return self.design.mesh(p['doc'],p['flying'])
        if action=='bioList':
            return self._list()
        if action=='bioSave':
            doc=self.design.design(p['doc'])
            key=p.get('id')
            with self.lock:
                if key and not self.store.records('blueprint',_checked_key(key)):
                    raise ValueError('原蓝图已不存在，请另存')
                row=dict(id=key or uuid4().hex,doc=doc)
                self.store.save('blueprint',row)
                return row
        if action=='bioFavorite':
            key=_checked_key(p['hit']['id'])
            with self.lock:
                hit=self.delivered.get(key)
                if hit is None:
                    raise ValueError('请重新打开候选船再收藏')
                self.store.save('favorite',hit)
                return dict(id=key)
        if action=='bioDelete':
            key,kind=_checked_key(p['id']),p['kind']
            if kind not in ('blueprint','project','favorite'):
                raise ValueError('未知记录类型')
            with self.lock:
                active=self.tasks.get('search')
                if kind=='project' and active and active.state['id']==key:
                    self._stop(active,'cancelled')
                    self.tasks.pop('search')
                self.store.delete(kind,key)
            return dict(id=key)
        if action=='bioStatus':
            return self._status(p)
        if action in ('bioPause','bioCancel'):
            key=_checked_key(p['id'])
            with self.lock:
                for kind,task in self.tasks.items():
                    if task.state['id']==key:
                        if action=='bioCancel' and task.state['status']=='paused':
                            task.state.update(status='cancelled')
                            self.store.save('project',task.state)
                        else:
                            self._stop(task,'paused' if action=='bioPause' and kind=='search' else 'cancelled')
                        return dict(id=key)
                if action=='bioCancel':
                    state=self._saved(key)
                    if state['status']=='paused':
                        state.update(status='cancelled')
                        self.store.save('project',state)
                        return dict(id=key)
            raise ValueError('本轮扫描已结束')
        if action not in ('bioSearch','bioLucky','bioLocate','bioResume'):
            raise ValueError('未知生物飞船请求')
        if not self.pool:
            raise ValueError('请先配置独立计算引擎')
        if action=='bioResume':
            with self.lock:
                row=self._saved(_checked_key(p['id']))
                if row['status'] not in ('paused','error'):
                    raise ValueError('任务不可恢复')
                return self._launch(row)
        dim=_number(p.get('dimension',1),1,256)
        kind={'bioSearch':'search','bioLucky':'lucky','bioLocate':'locate'}[action]
        row=dict(id=uuid4().hex,kind=kind,dimension=dim,doc=None,portal='',shape='all',
                 selected=[],items=[],elapsed=0,addresses=0,systems=0,planets=0,scanned=0,total=0,hits=0,
                 counts=dict.fromkeys(KINDS,0),biomeName='',limit=0,cursor=0)
        if kind=='locate':
            if not isinstance(p['portal'],str):
                raise ValueError('请输入星球门码')
            row['portal']=portal(*parse(p['portal']))
        elif kind=='lucky':
            row['selected']=list(requested_shapes(p.get('shapes',[])))
        else:
            shape=p.get('shape','all')
            doc=self.design.design(p['doc'])
            if not doc['cockpitVisible'] and doc['rules'].get('BioShip_Cockpit')=='must':
                raise ValueError('该纹理不显示驾驶舱漆色，请先取消驾驶舱颜色限制')
            mode=p.get('mode','fixed')
            stop=p.get('stopRule','none')
            if mode not in ('fixed','continuous') or stop not in ('none','any','gold','rainbow'):
                raise ValueError('请选择有效的抽取方式和停止条件')
            if mode=='continuous' and stop=='rainbow' and 'prefer' not in doc['rules'].values():
                raise ValueError('请先设置至少一项偏好，再选择炫彩停机')
            row.update(shape=shape,selected=list(_shapes(shape)),doc=doc,startSeed=secrets.randbits(53),
                       mode=mode,stopRule=stop if mode=='continuous' else 'none',skipped=0,
                       limit=0 if mode=='continuous' else _number(p.get('limit',10),1,10000))
        with self.lock:
            return self._launch(row)

    def _launch(self,row):
        kind=row['kind']
        if self.closed or (kind in self.tasks and self.tasks[kind].state['status']=='running'):
            raise ValueError('请先暂停或取消正在运行的同类扫描')
        task=Task(row,self.pool.client('living-'+kind))
        if kind=='search':
            self.store.save('project',row)
        self.tasks[kind]=task
        self.executor.submit(self._run,task)
        return dict(id=row['id'])

    def _stop(self,task,state,error=''):
        row=task.state
        if row['status']!='running':
            return
        task.time()
        row.update(status=state,error=error)
        if state!='done' or row['kind']=='search':
            task.client.cancel()
        if row['kind']=='search':
            self.store.save('project',row)

    def close(self):
        with self.lock:
            self.closed=True
            for kind,task in self.tasks.items():
                self._stop(task,'paused' if kind=='search' else 'cancelled')
        self.executor.shutdown(wait=True,cancel_futures=True)

    def _status(self,p):
        key=_checked_key(p['id'])
        allowed=_shapes(p.get('shape','all'))
        start=_number(p.get('offset',0),0,40000)
        size=_number(p.get('limit',24),1,128)
        with self.lock:
            row=self._current(key)
            items=row['items']
            if allowed:
                items=[h for h in items if h['shape'] in allowed]
            page=items[start:start+size]
            response=dict(_header(row),processed=row['systems'],counts=row['counts'].copy(),filtered=len(items))
        # Keep whole planets in memory as slots and seeds only. Resolve just
        # the requested cards, never hydrate thousands of hidden previews.
        if page and 'selections' not in page[0]:
            page=self.design.resolve(page)
        with self.lock:
            for hit in page:
                self.delivered[hit['id']]=hit
            while len(self.delivered)>512:
                del self.delivered[next(iter(self.delivered))]
        return dict(response,items=page)

    def _run(self,task):
        try:
            task.client.bind(self._compute)(task)
            with self.lock:
                self._stop(task,'done')
        except Exception as exc:
            error=str(exc) if isinstance(exc,ValueError) else '计算中断，请检查游戏版本、配套引擎和本地存储'
            with self.lock:
                if task.state['status'] in ('done','running'):
                    task.state.update(status='running')
                    self._stop(task,'error',error)

    def _compute(self,task):
        row=task.state
        if row['kind']=='locate':
            code=row['portal']
            def update(event):
                with self.lock:
                    task.alive()
                    row.update(scanned=event['scanned'],total=event['total'],counts=event['counts'],
                               biomeName=BIOMES[event['planet']['biome']])
            data,done=sites(task.client,code,row['dimension'],kind='living',progress=update)
            order={k:i for i,k in enumerate(KINDS)}
            data.sort(key=lambda r:order[r['shape']])
            with self.lock:
                task.alive()
                if not done['total']:
                    row['note']='该星球暂未检测到可定位的常规失事点，请换一颗星球。'
                row.update(items=[_site(s,code,row['dimension'],done['planet']) for s in data],
                           systems=1,planets=1,hits=len(data))
        elif row['kind']=='lucky':
            self._random(task)
        else:
            self._search(task)

    @staticmethod
    def _regions(task,keys):
        task.alive()
        rows=[]
        task.client.scan(keys,lambda i,r:rows.append(r),dimension=task.state['dimension'])
        task.alive()
        return rows

    def _random(self,task):
        row=task.state
        rng=secrets.SystemRandom()
        while True:
            stream=Sampler(secrets.randbits(53)).keys(dict(kind='randomCenter',radius=1))
            worlds=[_worlds(r) for r in self._regions(task,list(islice(stream,24)))]
            rng.shuffle(worlds)
            for codes in worlds:
                with self.lock:
                    task.alive()
                    row['systems']+=1
                rng.shuffle(codes)
                for code in codes:
                    task.alive()
                    items,done=sites(task.client,code,row['dimension'],kind='living',shapes=row['selected'])
                    with self.lock:
                        task.alive()
                        row.update(portal=code,biomeName=BIOMES[done['planet']['biome']])
                        self._add_counts(row,done)
                    if items:
                        item=_site(rng.choice(items),code,row['dimension'],done['planet'])
                        result=self.design.resolve([item])
                        with self.lock:
                            task.alive()
                            row.update(items=result,hits=1)
                        return

    @staticmethod
    def _add_counts(row,done):
        row['planets']+=1
        if not done['total']:
            row['skipped']=row.get('skipped',0)+1
        row['scanned']+=done['total']
        row['total']=row['scanned']
        for shape,value in done['counts'].items():
            row['counts'][shape]+=value

    def _planets(self,task,sampler):
        """Yield in sampler order. The producer never touches the committed cursor."""
        row=task.state
        start=row['cursor']
        left=row['limit']-row['systems'] if row['mode']=='fixed' else None
        scope=dict(kind='randomCenter',radius=1)
        keys=sampler.keys(scope)
        while left is None or left>0:
            task.alive()
            # These are *systems*. One batch can feed hundreds of planetary
            # scans. Keep interactive requests able to use the same pipe.
            chunk=list(islice(keys,128 if left is None else min(128,max(16,2*left))))
            if not chunk:
                return
            for system in self._regions(task,chunk):
                task.alive()
                key=system['address']
                worlds=_worlds(system)
                if start and not 0<=start<len(worlds):
                    raise ValueError('该星系的可查星球已变化，请重新建立寻船任务')
                if not worlds:
                    yield key,0,True,None
                    continue
                for i in range(start,len(worlds)):
                    code=worlds[i]
                    task.alive()
                    items,done=sites(task.client,code,row['dimension'],kind='living',shapes=row['selected'])
                    yield key,i+1,i+1==len(worlds),(code,items,done)
                start=0
                if left is not None:
                    left-=1
                    if not left:
                        return

    def _search(self,task):
        row=task.state
        settled=Sampler(row['startSeed'],row.get('progress'))
        # Upgrade an old fixed-count checkpoint once, without touching the CLI.
        if 'progress' not in row and row['addresses']:
            for key in islice(settled.keys(dict(kind='randomCenter',radius=1)),row['addresses']):
                task.alive()
                settled.settle(key)
        if settled.count!=row['addresses']:
            raise ValueError('已查地址与任务断点不符')
        future_rows=self._planets(task,Sampler(row['startSeed'],settled.dump()))
        advance=task.client.bind(lambda:next(future_rows,None))
        # Exactly one planet of lookahead. C++ computes its sites while the
        # independent model process filters the preceding planet's appearance.
        with ThreadPoolExecutor(1,thread_name_prefix='living-prefetch') as producer:
            pending=producer.submit(advance)
            try:
                while (entry:=pending.result()) is not None:
                    task.alive()
                    key,cursor,last,planet=entry
                    pending=producer.submit(advance)
                    best=[]
                    matches=0
                    if planet:
                        code,candidates,done=planet
                        for item in self.design.filter(candidates,row['doc'],task.alive):
                            best.append(_site(item,code,row['dimension'],done['planet']))
                            matches+=1
                            if len(best)==256:
                                best=sorted(best,key=lambda h:h['score'] or 0)[-100:]
                    with self.lock:
                        task.alive()
                        if planet:
                            self._add_counts(row,done)
                            task.rate.add(monotonic(),done['total'])
                            items=sorted(row['items'][::-1]+best,key=lambda h:h['score'] or 0)
                            row.update(hits=row['hits']+matches,items=items[:-101:-1],
                                       portal=code,biomeName=BIOMES[done['planet']['biome']])
                        if last:
                            settled.settle(key)
                            row['progress']=settled.dump()
                            row.update(systems=row['systems']+int(bool(planet)),
                                       addresses=settled.count,cursor=0)
                        else:
                            row['cursor']=cursor
                        if planet or row['addresses']%128==0:
                            task.time()
                            self.store.save('project',row)
                        if best and row['stopRule']!='none':
                            score=max(best,key=lambda h:h['score'] or 0)['score']
                            if _should_stop(row,dict(tier=tier(score))):
                                return
            finally:
                if not pending.done():
                    task.client.cancel()
