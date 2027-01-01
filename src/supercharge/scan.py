"""One volatile locator ticket. No storage, search budget or player data."""
from collections import Counter
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from secrets import token_hex
from threading import Lock
from time import monotonic

from .geometry import SHAPES, result
if __package__.startswith('src.'):
    from ..adapters.region import galaxy_index
    from ..search.verify import parse, portal
else:
    from adapters.region import galaxy_index
    from search.verify import parse, portal


@dataclass
class _Scan:
    portal: str
    galaxy: int
    ticket: str = field(default_factory=lambda:token_hex(16))
    started: float = field(default_factory=monotonic)
    ended: float = 0
    state: str = 'checking'
    reason: str = ''
    hit: dict | None = None
    total: int = 0
    scanned: int = 0
    items: list = field(default_factory=list)
    counts: dict = field(default_factory=lambda:dict.fromkeys(SHAPES,0))

    def snapshot(self):
        return dict(ticket=self.ticket,portal=self.portal,galaxy=self.galaxy,state=self.state,reason=self.reason,
                    hit=self.hit,total=self.total,scanned=self.scanned,counts=self.counts.copy(),
                    items=self.items.copy(),elapsed=round((self.ended or monotonic())-self.started,3))

    def finish(self,state,reason=''):
        self.ended=monotonic()
        self.state=state
        self.reason=reason


class Locator:
    """Stream one checked planet at a time from the external calculator.

    Portal checks share the last confirmation briefly, so entering a code and
    immediately pressing Start only pay once. Every scan still regenerates
    the selected planet and compares the ship seed under the build guard.
    """

    def __init__(self,provider,lookup):
        self.provider=provider
        self.lookup=lookup
        self.lock=Lock()
        self.check_lock=Lock()
        self.cached=None
        self.current=None
        self.closed=False
        self.executor=ThreadPoolExecutor(1,thread_name_prefix='locator')

    def __call__(self,payload):
        action=payload['action']
        if action in ('scCheck','scStart'):
            if set(payload)-{'galaxy'}!={'action','portal'} or not isinstance(payload['portal'],str):
                raise ValueError('请提供 12 位门码')
            galaxy=galaxy_index(payload.get('galaxy',0))
            code=portal(*parse(payload['portal']))
            with self.lock:
                if self.closed:
                    raise ValueError('定位服务已关闭')
                if action=='scStart':
                    if self.current and not self.current.ended:
                        raise ValueError('请先停止当前定位')
                    scan=self.current=_Scan(code,galaxy)
                    self.executor.submit(self.provider.bind(self._run),scan)
                    return scan.snapshot()
            return self._check(code,galaxy)
        if action not in ('scCancel','scStatus') or set(payload)!={'action','ticket'}:
            raise ValueError('定位请求无效')
        with self.lock:
            scan=self.current
            if not scan or self.closed or payload['ticket']!=scan.ticket:
                raise ValueError('这轮定位已失效，请重新开始')
            if action=='scCancel' and not scan.ended:
                scan.finish('cancelled')
                self.provider.discard()
            return scan.snapshot()

    def _check(self,code,galaxy,scan=None):
        with self.check_lock:
            with self.lock:
                if self.closed or (scan and scan.ended):
                    raise ValueError('已停止定位')
            if self.cached:
                when,hit=self.cached
                if code==hit['portal'] and galaxy==hit['galaxy'] and monotonic()-when<20:
                    return hit
            try:
                hit=self.lookup(code,galaxy)
                if hit['portal']!=code or galaxy_index(hit.get('galaxy'))!=galaxy:
                    raise ValueError('返回的星球与输入的维度或门码不一致')
            except ValueError:
                raise
            except (OSError,RuntimeError,TimeoutError):
                raise ValueError('未能读取本机星图，请检查游戏资源和版本后重试') from None
            self.cached=monotonic(),hit
            return hit

    def _run(self,scan):
        try:
            with self.lock:
                if scan.ended:
                    return
            hit=self._check(scan.portal,scan.galaxy,scan)
            with self.lock:
                if scan.ended:
                    return
                scan.hit=hit
                scan.state='preparing'
            seen=set()
            tally=Counter()
            def accept(message):
                event=message['event']
                if event=='started':
                    return
                with self.lock:
                    if scan.ended:
                        raise InterruptedError
                    if event in ('progress','done'):
                        planet=message['planet']
                        if (planet['seed']!=hit['seed'] or planet['index']!=hit['planetIndex']
                                or planet['biome']!=hit['biome'] or planet['dissonant'] is not True
                                or planet['buildingLevel']!=hit['buildingLevels'][scan.portal]):
                            raise ValueError('定位与门码核验的星球或飞船不一致，请重新核验')
                        total=message['total']
                        if (type(total) is not int or not 0<=total<=40000
                                or (scan.state=='running' and total!=scan.total)
                                or message['scanned']!=scan.scanned or scan.scanned>total
                                or message['counts']!={k:tally[k] for k in (*SHAPES,'other')}):
                            raise ValueError('引擎定位进度或分类不一致')
                        scan.total=total
                        scan.state='running'
                        return
                    key=message['siteSeed']
                    if (event!='item' or message['seed']!=hit['seed'] or key in seen
                            or not re.fullmatch('[0-9A-F]{16}',key) or scan.scanned>=scan.total):
                        raise ValueError('候选站点重复或无效')
                    seen.add(key)
                    item=result(message)
                    shape=item['type'] if item else 'other'
                    if shape!=message['shape']:
                        raise ValueError('候选槽位与分类不一致')
                    tally[shape]+=1
                    if item:
                        scan.counts[shape]+=1
                        scan.items.append(item)
                    scan.scanned+=1
            done=self.provider.locate(scan.portal,scan.galaxy,accept)
            accept(done)
            with self.lock:
                if not scan.ended:
                    if scan.scanned!=scan.total:
                        raise ValueError('部分候选点未能核对')
                    scan.finish('done')
        except Exception as exc:
            with self.lock:
                if not scan.ended:
                    reason=str(exc) if isinstance(exc,ValueError) else '本机定位计算中断，请核对游戏版本后重试'
                    scan.finish('failed',reason)

    def stop(self):
        with self.lock:
            if self.closed:
                return
            self.closed=True
            if self.current and not self.current.ended:
                self.current.finish('cancelled')
            self.provider.discard()

    def close(self):
        self.stop()
        self.executor.shutdown(wait=True,cancel_futures=True)
