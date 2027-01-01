"""Session ownership and checked conversion from the public CLI protocol."""
from contextvars import ContextVar
import re
from threading import Event, Lock

from .cli import Connection, LoadChanged, MODES
from .private import Private, BUILD
from .region import check_proof, classify, galaxy_index, PURPLE_SIZE, PURPLE_START
from .source import Source
if __package__.startswith('src.'):
    from ..core.match import effective_rule, evidence, match, NAMES
    from ..search.verify import portal, scan_targets, BIOMES, SPECIAL, BUILDABLE, ZERO_DENSITY
else:
    from core.match import effective_rule, evidence, match, NAMES
    from search.verify import portal, scan_targets, BIOMES, SPECIAL, BUILDABLE, ZERO_DENSITY


def decode(key,item,galaxy):
    """Fail closed on contradictory route, eligibility and planet data."""
    if item['input']!=portal(key,1):
        raise ValueError('引擎地址与请求不符')
    status=item['status']
    if status not in ('outOfRange','special','abandoned','uncharted','empty','eligible'):
        raise ValueError('未知星系状态')
    row=dict(address=key,build=BUILD,normalCount=item['normalCount'],starType=item['starType'],
             anomaly=item['anomaly'],valid=status not in ('outOfRange','special'),galaxy=galaxy,
             abandoned=status=='abandoned',uncharted=status=='uncharted',planets=item['planets'],
             inhabited=status not in ('outOfRange','special','uncharted'),hasInterceptor=False,seed=None)
    if key[3]>PURPLE_START:
        row['purpleCount']=PURPLE_SIZE
    if not row['valid']:
        if min(key[0],key[2])<-2047 or key[1]<-127:
            reason='该区域超出普通传送门边界'
        else:
            reason=classify(key[3],row['normalCount'],max(0,row['starType']),max(0,row['anomaly']),
                            PURPLE_SIZE,locator=galaxy is not None)
        if not reason:
            raise ValueError('星区上限与状态不一致')
        row['reason']=reason
    check_proof(key,row,galaxy=galaxy)
    if status not in ('eligible','empty'):
        if item['seed'] is not None or item['portals'] or row['planets']:
            raise ValueError('无效星系包含飞船数据')
        return row
    worlds=row['planets']
    if not 1<=len(worlds)<=6:
        raise ValueError('天体数量不符')
    for i,world in enumerate(worlds,1):
        if (world['index']!=i or world['biome'] not in BIOMES|SPECIAL
                or world['buildingLevel'] not in BUILDABLE+ZERO_DENSITY):
            raise ValueError('天体数据不完整')
    targets,_,row['excluded']=scan_targets(key,worlds,True)
    seed=item['seed']
    if seed is not None and not re.fullmatch('0x[0-9A-F]{16}',seed):
        raise ValueError('外观种子不完整')
    expected=sorted(targets) if seed else []
    if (expected!=item['portals'] or bool(expected)!=(status=='eligible')
            or item.get('portal')!=(expected[0] if expected else None)):
        raise ValueError('目标星球与引擎判定不符')
    if expected:
        row.update(hasInterceptor=True,seed=seed)
    return row


class Pool:
    """Share one native team and region LRU across all tasks in this session."""
    def __init__(self,root,*,model,connection=None):
        self.root=root
        self.model=model
        self.connection=connection or Connection(root)
        self.lock=Lock()
        self.scan_order=Lock()

    def set_load(self,value):
        if value not in MODES:
            raise ValueError('请选择省资源、均衡或全速')
        self.connection.mode=value

    def client(self,owner):
        return _Client(self,owner)

    def source(self,owner,model):
        return Source(self.client(owner),BUILD,BUILD,True,model)

    def locator_source(self,model,galaxy,*,session=None):
        client=_Client(self,'locator',galaxy=galaxy_index(galaxy),session=session)
        return Source(client,BUILD,BUILD,True,model)

    def close(self):
        self.connection.close()


class _Client:
    # Same generation rules and evidence as the previous reader. Keep existing
    # progress, bookmarks and SQLite identities usable without a migration.
    name=Private.name
    environment=Private.environment
    version=Private.version
    previous_version=Private.previous_version
    predecessors=Private.predecessors
    domain=Private.domain
    unsupported=Private.unsupported
    timeout=300
    portal_check=encounter_check=stream_verified=True
    parallelism=1

    def __init__(self,pool,owner,galaxy=None,session=None):
        self.galaxy=galaxy
        self.session=session
        if galaxy:
            self.environment=f'Galaxy-{galaxy+1}-normal'
        self.pool=pool
        self.root=pool.root
        self.owner=owner
        self.living_load={}
        self.epoch=Event()
        self.bound=ContextVar('submitted_epoch',default=None)

    def bind(self,fn):
        epoch=self.bound.get() or self.epoch
        def run(*args):
            token=self.bound.set(epoch)
            try:
                if epoch.is_set():
                    raise InterruptedError
                return fn(*args)
            finally:
                self.bound.reset(token)
        return run

    def cancel(self):
        with self.pool.lock:
            self.epoch.set()
            self.epoch=Event()
            self.pool.connection.interrupt(self)

    def discard(self):
        self.cancel()

    def close(self):
        if self.owner=='lookup':
            self.pool.close()

    def _request(self,job,consume):
        if self.session is not None:
            # The locator's preflight and its site stream share cancellation.
            return self.session._request(job,consume)
        epoch=self.bound.get() or self.epoch
        return self.pool.connection.execute(self,epoch,job,consume)

    @property
    def telemetry(self):
        if self.owner=='living-search':
            return self.living_load.copy()
        return self.pool.connection.telemetry.copy()

    def scan(self,keys,receive,*,dimension=None):
        if not 1<=len(keys)<=10000:
            raise ValueError('门码数量无效')
        if self.owner not in ('lookup','locator') and any(k[3]>PURPLE_START for k in keys):
            raise ValueError('紫色星系仅支持指定门码核验与增压定位')
        if dimension is not None and (self.galaxy is not None or type(dimension) is not int or not 1<=dimension<=256):
            raise ValueError('星系维度错误')
        request=dict(op='scan-sentinel',portals=[portal(k,1) for k in keys],
                     dimension=dimension or (self.galaxy or 0)+1,all=True)
        if self.galaxy is not None:
            request['manual']=True
        if self.owner!='jobs':
            return self._scan(keys, receive, request)
        # Prepare the complete portal array *before* waiting for the previous
        # request. Keep the same place in the queue across a mode change.
        offset=0
        def deliver(i,row):
            nonlocal offset
            receive(offset,row)
            offset+=1
        codes=request['portals']
        with self.pool.scan_order:
            while offset<len(keys):
                try:
                    request['portals']=codes[offset:]
                    return self._scan(keys[offset:],deliver,request)
                except LoadChanged:
                    continue  # only the unreported suffix is retried

    def _scan(self,keys,receive,request):
        # A truncated stream must never settle the last address of a batch.
        # Earlier fully verified rows can still be checkpointed as they arrive.
        last=None
        def consume(event):
            nonlocal last
            if event['event']=='started' and event['total']!=len(keys):
                raise ValueError('引擎批次大小不一致')
            if event['event']=='item':
                i=event['ordinal']-1
                row=decode(keys[i],event,self.galaxy)
                if i==len(keys)-1:
                    last=row
                else:
                    receive(i,row)
        done=self._request(request,consume)
        if done['scanned']!=len(keys) or last is None:
            raise ValueError('缺少候选地址')
        receive(len(keys)-1,last)

    def resolve(self,row):
        if row['hasInterceptor']:
            return dict(row,**self.pool.model.resolve(row['seed']))
        return row

    def candidates(self, rows, rule):
        """Structural rejection is final only on explicit descriptor evidence.

        Preserve order. None means a proven mismatch, never a missing field.
        No colour or mesh work runs for the rejected seeds.
        """
        reader=self.pool.model
        rule=effective_rule(rule)
        structure={name:[k for k in rule[name] if k in NAMES or
                         k.startswith(('slot:', 'empty:', 'part:'))]
                   for name in ('must','exclude','absentGroups')}
        constrained=any(structure.values())
        structure['prefer']=[]
        details=reader.batch('structure',[row['seed'] for row in rows])
        keep=[]
        for i,item in enumerate(details):
            if not item['parts'] or item['parts']!=[s['optionId'] for s in item['selections']]:
                raise ValueError('部件索引与路径不一致')
            if constrained and match(structure,evidence(item,reader.catalogue_index))[0] is False:
                continue
            keep.append(i)
        result=[None]*len(rows)
        if keep:
            colours=reader.batch('paint',[rows[i]['seed'] for i in keep])
            for i,paint in zip(keep,colours,strict=True):
                result[i]=dict(rows[i],**details[i],colours=paint)
        return result

    def base(self,key):
        rows=[]
        self.scan([key],lambda i,row:rows.append(row))
        return self.resolve(rows[0])

    # Explicit re-reads of a single address remain available to old callers.
    confirm=base

    def locate(self,code,galaxy,receive,*,kind='sentinel',shapes=()):
        job=dict(op='locate',kind=kind,portal=code,dimension=galaxy_index(galaxy)+1)
        if shapes:
            job['shapes']=list(shapes)
        return self._request(job,receive)
