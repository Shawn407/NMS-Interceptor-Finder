"""One bounded, in-memory draw, using a provider dedicated to this session."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from itertools import islice
import secrets
from threading import RLock
from time import monotonic

from .sampler import Sampler
from .verify import verify, scan_targets, BIOMES
from .sites import sites, requested_shapes


class Lucky:
    LIMIT = 256
    TIMEOUT = 120

    def __init__(self, source):
        self.source = source
        self.lock = RLock()
        self.executor = ThreadPoolExecutor(1)
        self.width = getattr(getattr(source,'provider',None),'parallelism',1)
        self.probes = ThreadPoolExecutor(self.width) if self.width>1 else None
        self.ticket = None
        self.first_seed = None
        self.report = {}
        self.closed = False

    def start(self, shapes=None):
        chosen=requested_shapes([] if shapes is None else shapes)
        with self.lock:
            if self.closed or not self.source:
                raise ValueError('本机只读来源不可用，无法开启盲盒')
            self.source.require()
            if self.report.get('status') == 'running':
                raise ValueError('正在寻找，请先取消本次盲盒')
            self.ticket = secrets.token_hex(16)
            self.report = dict(status='running', done=0)
            if chosen:
                self.report.update(shapes=list(chosen),planets=0,scanned=0)
                self.future = self.executor.submit(self.source.provider.bind(self._filtered), self.ticket, chosen)
            else:
                self.future = self.executor.submit(self._run, self.ticket)
            return dict(ticket=self.ticket)

    def _require(self, ticket):
        if self.closed or not self.ticket or ticket != self.ticket:
            raise ValueError('盲盒已失效，请重新抽取')

    def status(self, ticket):
        with self.lock:
            self._require(ticket)
            return deepcopy(self.report)

    def result(self, ticket):
        row = self.status(ticket)
        if row['status'] != 'done':
            raise ValueError('暂无已核验的盲盒结果')
        return row['hit']

    def _active(self, ticket):
        return not self.closed and self.ticket == ticket and self.report['status'] == 'running'

    def prime(self):
        prepare=getattr(getattr(self.source,'provider',None),'prime_region',None)
        if prepare and self.first_seed is None:
            self.first_seed=secrets.randbits(53)
            key=next(Sampler(self.first_seed).keys(dict(kind='randomCenter', radius=1)))
            return prepare(key)

    def _keys(self):
        # A blank or inaccessible map cell should not consume the entire draw.
        for offset in range(0, self.LIMIT, 32):
            seed,self.first_seed=self.first_seed,None
            sampler = Sampler(seed if seed is not None else secrets.randbits(53))
            keys = sampler.keys(dict(kind='randomCenter', radius=1))
            yield from islice(keys, min(32, self.LIMIT-offset))

    def _ordered(self,ticket,deadline):
        keys=iter(self._keys())
        if callable(getattr(self.source.provider,'scan',None)):
            while self._active(ticket) and monotonic()<deadline:
                chunk=list(islice(keys,32))
                if not chunk:
                    return
                rows=[]
                self.source.provider.scan(chunk,lambda i,row:rows.append(row))
                for key,row in zip(chunk,rows,strict=True):
                    if not self._active(ticket):
                        return
                    yield key,self.source.provider.resolve(row)
            return
        pending=deque()
        try:
            while True:
                with self.lock:
                    if not self._active(ticket):
                        return
                    while len(pending)<self.width and monotonic()<deadline:
                        key=next(keys,None)
                        if key is None:
                            break
                        future=None
                        if self.probes:
                            future=self.probes.submit(self.source.provider.bind(self.source.base),key)
                        pending.append((key,future))
                if not pending:
                    return
                key,future=pending.popleft()
                yield key,future.result() if future else self.source.base(key)
        finally:
            for _,future in pending:
                if future:
                    future.cancel()
            if self.probes:
                self.source.provider.discard()

    def _filtered(self, ticket, shapes):
        """No finite draw quota. Only resolve the winner's appearance."""
        reader=self.source.provider
        try:
            while self._active(ticket):
                keys=iter(self._keys())
                while self._active(ticket) and (chunk:=list(islice(keys,32))):
                    rows=[]
                    reader.scan(chunk,lambda i,row:rows.append(row))
                    for key,base in zip(chunk,rows,strict=True):
                        with self.lock:
                            if not self._active(ticket):
                                return
                            self.report['done']+=1
                        if not base['hasInterceptor']:
                            continue
                        targets,_,_=scan_targets(key,base['planets'],True)
                        for code in sorted(targets):
                            if not self._active(ticket):
                                return
                            items,done=sites(reader,code,1,kind='sentinel',shapes=shapes,seed=base['seed'])
                            if done['planet']['biome']!=targets[code]:
                                raise ValueError('目标天体生态与星系核验不一致')
                            with self.lock:
                                if not self._active(ticket):
                                    return
                                self.report['planets']+=1
                                self.report['scanned']+=done['scanned']
                                if not done['total']:
                                    self.report['skipped']=self.report.get('skipped',0)+1
                            if not items:
                                continue
                            rule=dict(must=[],absentGroups=[],exclude=[],prefer=[])
                            verdict=verify(self.source,key,reader.resolve(base),rule)
                            if verdict.kind!='matched' or code not in verdict.hit['portals']:
                                raise ValueError('未能核实目标飞船')
                            hit=dict(verdict.hit,site=secrets.choice(items),portal=code,
                                     planetIndex=int(code[0]),biome=targets[code],biomeName=BIOMES[targets[code]])
                            with self.lock:
                                if self._active(ticket):
                                    self.report.update(status='done',hit=hit)
                            return
        except Exception:
            with self.lock:
                if self._active(ticket):
                    self.report.update(status='error',error='四联定位中断，请检查配套引擎及本机游戏版本')

    def _run(self, ticket):
        rule = dict(must=[], absentGroups=[], exclude=[], prefer=[])
        deadline = monotonic()+self.TIMEOUT
        error = '本次查找未遇到合格拦截机，请再试一次'
        try:
            for key,base in self._ordered(ticket,deadline):
                with self.lock:
                    if not self._active(ticket):
                        return
                if monotonic() >= deadline:
                    error = '本次查找超时，请重试'
                    break
                verdict = verify(self.source, key, base, rule)
                if verdict.kind not in ('empty', 'matched'):
                    error = '本机来源无法完整核验此次盲盒，请重试'
                    break
                with self.lock:
                    if not self._active(ticket):
                        return
                    self.report['done'] += 1
                    if verdict.hit:
                        self.report.update(status='done', hit=verdict.hit)
                        self.prime()
                        return
        except Exception:
            error = '本机来源读取失败，请检查游戏构建后重试'
        with self.lock:
            if self._active(ticket):
                if monotonic()>=deadline:
                    error='本次查找超时，请重试'
                self.report.update(status='error', error=error)

    def cancel(self, ticket):
        with self.lock:
            self._require(ticket)
            if self._active(ticket):
                self.report.update(status='cancelled')
                self.future.cancel()
                self.source.provider.cancel()
            return deepcopy(self.report)

    def close(self):
        with self.lock:
            if self.closed:
                return
            if self.ticket and self._active(self.ticket):
                self.cancel(self.ticket)
            self.closed = True
            self.ticket = None
            self.report.clear()
        self.executor.shutdown(wait=False, cancel_futures=True)
        if self.probes:
            self.probes.shutdown(wait=False,cancel_futures=True)
        # Standalone providers own their worker. A shared fleet is closed by serve().
        close = getattr(getattr(self.source, 'provider', None), 'close', None)
        if close:
            close()
