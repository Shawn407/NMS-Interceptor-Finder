"""Small, session-scoped fleet of checked, read-only Windows helpers.

Map counts are single-flight. A lease stays with the same single-threaded
emulator through scan/resolve. Only the caller performs matching and settlement.
"""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import ContextVar
import os
from threading import Condition, Event, Lock

from .private import Private, BUILD
from .region import check_proof, classify, galaxy_index, PURPLE_SIZE, PURPLE_START
from .source import Source
if __package__.startswith('src.'):
    from ..search.verify import scan_targets
else:
    from search.verify import scan_targets


def worker_count(cores,free_mb,commit_mb):
    # Each interpreter owns its own emulator. Bound working set *and* private
    # commit, leaving room for the renderer, map service and Windows.
    return max(1,min(5,(cores-2)//3,(free_mb-1550)//550,(commit_mb-2400)//1250))


def capacity():
    if os.name!='nt':
        return 1
    import ctypes as c
    class Memory(c.Structure):
        _fields_=[('size',c.c_uint32),('load',c.c_uint32),('total',c.c_uint64),
                  ('free',c.c_uint64),('commit',c.c_uint64),('available',c.c_uint64),
                  ('virtual',c.c_uint64*3)]
    data=Memory(size=c.sizeof(Memory))
    if not c.windll.kernel32.GlobalMemoryStatusEx(c.byref(data)):
        return 1
    cores=getattr(os,'process_cpu_count',os.cpu_count)() or 1
    return worker_count(cores,data.free>>20,data.available>>20)


class _Fleet:
    def __init__(self,factory,count):
        self.condition=Condition()
        self.closed=False
        self.map_lock=Lock()
        self.count_lock=Lock()
        self.counts=OrderedDict()
        self.map=factory('map')
        self.workers=[factory('system') for _ in range(count)]
        self.free=self.workers.copy()
        self.waiting=0
        self.rechecks=0
        self.startup=ThreadPoolExecutor(min(count+1,3),thread_name_prefix='prepare')

    def preheat(self):
        # A slow read must not hold up the UI. Failed reads are retried by
        # Private on demand, with the same manifest and build checks.
        with self.condition:
            if not self.closed:
                self.startup.submit(self.map.request,'warmMap')
                for w in self.workers:
                    self.startup.submit(w.request,'warm')

    def close(self):
        with self.condition:
            self.closed=True
            self.condition.notify_all()
        self.startup.shutdown(wait=False,cancel_futures=True)
        for w in [self.map,*self.workers]:
            w.close()

    def region(self,key,cancelled,galaxy=0):
        region=(galaxy,*key[:3])
        def cached():
            with self.count_lock:
                if self.closed or cancelled.is_set():
                    raise InterruptedError
                if region in self.counts:
                    self.counts.move_to_end(region)
                    return self.counts[region]
        count=cached()
        if count is not None:
            return count
        with self.map_lock:
            count=cached()
            if count is not None:
                return count
            data=self.map.request('map',key=key,galaxy=galaxy) if galaxy else self.map.request('map',key=key)
            normal,extra=data['normalCount'],data.get('purpleCount',0)
            if (type(normal) is not int or not 0<=normal<=PURPLE_START or type(extra) is not int
                    or extra not in (0,PURPLE_SIZE) or (extra and not normal)):
                raise ValueError('区域星表无效')
            count=(normal,extra)
            with self.count_lock:
                self.counts[region]=count
                if len(self.counts)>128:
                    self.counts.popitem(last=False)
            return count

    @contextmanager
    def lease(self,priority,confirm,cancelled):
        # Route rechecks through one warm geometry cache. Let it run scans
        # between confirmations without loading full meshes in every process.
        with self.condition:
            self.waiting+=int(priority)
            self.rechecks+=int(confirm)
            try:
                while True:
                    if self.closed or cancelled.is_set():
                        raise InterruptedError
                    if confirm and self.workers[0] in self.free:
                        w=self.workers[0]
                        self.free.remove(w)
                        break
                    if not confirm and (priority or not self.waiting):
                        available=next((worker for worker in reversed(self.free)
                                        if not self.rechecks or worker is not self.workers[0]),None)
                        if available is not None:
                            w=available
                            self.free.remove(w)
                            break
                    self.condition.wait()
            finally:
                self.waiting-=int(priority)
                self.rechecks-=int(confirm)
                self.condition.notify_all()
        try:
            yield w
        finally:
            with self.condition:
                self.free.append(w)
                self.condition.notify_all()


class Pool:
    def __init__(self,root,*,count=None,factory=None):
        self.count=count or capacity()
        self.factory=factory or (lambda role:Private(root,role=role))
        self.lock=Lock()
        self.fleet=None
        self.closed=False
        self.active={}
        self.retiring=False

    def _get(self):
        if self.closed:
            raise InterruptedError
        if self.fleet is None:
            self.fleet=_Fleet(self.factory,self.count)
        return self.fleet

    def preheat(self):
        with self.lock:
            self._get().preheat()

    def client(self,owner):
        return _Client(self,owner)

    def source(self,owner,model):
        return Source(self.client(owner),BUILD,BUILD,True,model)

    def locator_source(self,model,galaxy):
        # An immutable scope per lookup keeps preview, search and grid requests independent.
        return Source(_Client(self,'locator',galaxy=galaxy_index(galaxy)),BUILD,BUILD,True,model)

    def cancel(self,client,*,retire=True):
        with self.lock:
            client.epoch.set()
            client.epoch=Event()
            other=any(c is not client and n for c,n in self.active.items())
            fleet=self.fleet
            if fleet is None:
                return
            if retire and other:
                self.retiring=True
            if other or not retire:
                with fleet.condition:
                    fleet.condition.notify_all()
                return
            self.fleet=None
            self.retiring=False
        fleet.close()

    def close(self):
        with self.lock:
            self.closed=True
            fleet,self.fleet=self.fleet,None
        if fleet:
            fleet.close()

    @contextmanager
    def session(self,client):
        with self.lock:
            epoch=client.bound.get() or client.epoch
            if epoch.is_set():
                raise InterruptedError
            if client.owner=='jobs':
                self.retiring=False
            fleet=self._get()
            self.active[client]=self.active.get(client,0)+1
        try:
            yield fleet,epoch
            if epoch.is_set():
                raise InterruptedError
        finally:
            with self.lock:
                self.active[client]-=1
                if not self.active[client]:
                    del self.active[client]
                close=self.retiring and not any(self.active.values()) and self.fleet is fleet
                if close:
                    self.fleet=None
                    self.retiring=False
            if close:
                fleet.close()


class _Client:
    name=Private.name
    environment=Private.environment
    version=Private.version
    previous_version=Private.previous_version
    predecessors=Private.predecessors
    domain=Private.domain
    unsupported=Private.unsupported
    timeout=Private.timeout
    portal_check=True
    encounter_check=True
    staged=True

    def __init__(self,pool,owner,*,galaxy=None):
        self.galaxy=galaxy
        if galaxy:
            self.environment=f'Galaxy-{galaxy+1}-normal'
        self.pool=pool
        self.owner=owner
        # On a multi-core PC with little free RAM, borrow the existing
        # map process for short site batches. Never allocate a second
        # SystemGen to achieve this, or change the search capacity.
        cores=getattr(os,'process_cpu_count',os.cpu_count)() or 1
        self.borrow_map=owner=='sites' and pool.count==1 and cores>=3
        self.parallelism=pool.count+int(self.borrow_map)
        self.epoch=Event()
        self.bound=ContextVar('submitted_epoch',default=None)

    def prime_region(self,key):
        # Warm one table in an already running fleet. Never restart after
        # stop, probe an address, advance a sampler or persist anything.
        with self.pool.lock:
            fleet=self.pool.fleet
            if fleet and not self.pool.retiring:
                return fleet.startup.submit(fleet.region,key,Event())

    def bind(self,fn):
        # Capture before submitting. A stale retry after pause must not start
        # more processes, even if a new job has already resumed.
        epoch=self.epoch
        def run(*args):
            token=self.bound.set(epoch)
            try:
                return fn(*args)
            finally:
                self.bound.reset(token)
        return run

    def cancel(self):
        self.pool.cancel(self,retire=self.owner=='jobs')

    def discard(self):
        self.pool.cancel(self,retire=False)

    def _query(self,key,confirm):
        with self.pool.session(self) as (fleet,epoch):
            high=key[3]>PURPLE_START
            if high and self.owner not in ('lookup','locator'):
                raise ValueError('紫色星系仅支持指定门码核验与增压定位')
            scope={} if self.galaxy is None else dict(galaxy=self.galaxy)
            count,extra=fleet.region(key,epoch,self.galaxy or 0)
            if not count or (not high and key[3]>=count):
                return dict(address=key,build=BUILD,normalCount=count,valid=False,inhabited=False,
                            reason=classify(key[3],count,0,0,extra),seed=None,hasInterceptor=False,planets=[])
            with fleet.lease(self.owner!='jobs',confirm,epoch) as w:
                op='recheck' if confirm else 'scan'
                if high:
                    if extra!=PURPLE_SIZE:
                        raise ValueError('缺少紫色星系表，无法核验此门码')
                    row=w.request(op,key=key,normalCount=count,purpleCount=extra,**scope)
                else:
                    row=w.request(op,key=key,normalCount=count,**scope)
                row['address']=tuple(row['address'])
                if row['address']!=key or row['build']!=BUILD or row['normalCount']!=count:
                    raise ValueError('生成地址、版本或星区不符')
                check_proof(key,row,galaxy=self.galaxy)
                if not confirm and row['hasInterceptor']:
                    if epoch.is_set():
                        raise InterruptedError
                    targets,_,excluded=scan_targets(key,row['planets'],True)
                    if not targets:
                        row.update(hasInterceptor=False,seed=None,excluded=excluded)
                    else:
                        data=w.request('resolve',key=key,**scope)
                        if set(data)!={'parts','selections','colours','deepCatalogue'} or not all(data.values()):
                            raise ValueError('部件或涂装解析不完整')
                        row.update(data)
                return row

    def _sites(self,op,**payload):
        if self.owner!='sites':
            raise ValueError('定位请求来源无效')
        with self.pool.session(self) as (fleet,epoch):
            # Only the small, self-contained surface and inventory routines
            # can share this process. Leave a busy atlas query undisturbed.
            if self.borrow_map and op=='siteBatch' and fleet.map_lock.acquire(blocking=False):
                try:
                    if epoch.is_set() or fleet.closed:
                        raise InterruptedError
                    return fleet.map.request(op,**payload)
                finally:
                    fleet.map_lock.release()
            with fleet.lease(True,False,epoch) as worker:
                return worker.request(op,**payload)

    def candidates(self,key,body,galaxy=0):
        data=self._sites('siteGrid',key=key,body=body,galaxy=galaxy_index(galaxy))
        if galaxy_index(data.get('galaxy'))!=galaxy:
            raise ValueError('候选网格维度与所选维度不符')
        return data['params'],data['cells']

    def predict(self,params,cells):
        return self._sites('siteBatch',params=params,cells=cells)['points']

    def base(self,key):
        return self._query(key,False)

    def confirm(self,key):
        return self._query(key,True)
