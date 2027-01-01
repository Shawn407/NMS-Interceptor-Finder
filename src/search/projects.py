import re
from threading import RLock

from .sampler import Sampler
from .verify import BIOMES, SPECIAL, ecology_proven, parse, reward, stale_hit, tier, verify
if __package__.startswith('src.'):
    from ..core.guidance import hard_count
    from ..core.match import ranked, evidence, match, effective_rule
else:
    from core.guidance import hard_count
    from core.match import ranked, evidence, match, effective_rule


def _display_hit(hit,stale):
    # Older favorites contain a score but no preference breakdown. Keep the
    # saved score without inventing which individual preferences were met.
    result=dict(hit,stale=stale,buildStale=stale,tier=tier(hit.get('score')))
    previous=result.setdefault('preferences',[])
    if previous:
        # A favourite is a snapshot. Strip retired criteria from the view
        # and recalculate the available breakdown without rewriting the DB.
        prefs=effective_rule(dict(prefer=previous))['prefer']
        if len(prefs)!=len(previous):
            total=sum(p['weight'] for p in prefs)
            met=sum(p['weight'] for p in prefs if p.get('met') is True)
            score=met/total if total else None
            result.update(preferences=prefs,score=score,tier=tier(score))
    if not stale and ecology_proven(hit):
        result['biomeNames']={k:BIOMES[v] for k,v in hit['biomes'].items()}
        result['biomeName']=BIOMES[hit['biome']]
    return result


def locate(source,value,*,specified=False):
    source.require()
    key,index=parse(value)
    base=source.base(key)
    if base.get('valid') is False and base.get('reason'):
        raise ValueError(base['reason'])
    result=verify(source,key,base,
                  dict(must=[],absentGroups=[],exclude=[],prefer=[]))
    requested=value.strip().upper().replace(' ','')
    if result.excluded and requested in result.excluded:
        raise ValueError(result.excluded[requested])
    if (specified or base.get('starType')==4) and base.get('inhabited') and not base.get('abandoned') and base.get('planets'):
        planet=next((p for p in base['planets'] if p['index']==index),None)
        if not planet:
            raise ValueError(f'该星系没有第 {index} 颗天体，请核对门码首位')
        if planet['dissonant'] is False:
            special=SPECIAL.get(planet.get('biome'))
            if special:
                raise ValueError(f'第 {index} 颗天体属于{special}生态，也不是不谐星球，不刷坠毁拦截机')
            raise ValueError(f'第 {index} 颗天体不是不谐星球，请核对门码首位')
    if result.kind=='empty':
        raise ValueError(result.reason or '这个星系没有可确认的不谐拦截机')
    if not result.hit:
        raise ValueError('当前来源未能完成核验')
    code=str(index)+result.hit['portal'][1:]
    if code not in result.hit['portals']:
        raise ValueError('天体位不符，可用门码为 '+'、'.join(result.hit['portals']))
    hit=dict(result.hit,portal=code,planetIndex=index)
    if hit.get('biomes'):
        biome=hit['biomes'][code]
        hit.update(biome=biome,biomeName=BIOMES[biome])
    return hit


class Projects:
    def __init__(self,workshop,source,store,jobs,library,blueprints=None,lucky=None,locator=None):
        self.locator=locator
        self.lucky=lucky
        self.blueprints=blueprints
        self.library=library
        self.workshop=workshop
        self.source=source
        self.catalogue=(getattr(source.model,'catalogue_index',None)
                        or getattr(source.model,'rows',None))
        self.store=store
        self.jobs=jobs
        self.lock=RLock()

    def stale(self,h,identity=()):
        return stale_hit(self.source,h,identity)

    def results(self,record,doc):
        current=[]
        history=[]
        for hit in record['hits'][-100:]:
            facts=evidence(hit,self.catalogue)
            ok,score=match(doc['filter'],facts)
            stale=self.stale(hit,record.get('identity'))
            status={True:'matched',False:'rejected',None:'unknown_evidence'}[ok]
            dest=current if ok and not stale else history
            item=dict(_display_hit(hit,stale),filterStatus=status)
            if ok and not stale:
                item.update(reward(doc['filter'],facts,score))
            dest.append(item)
        return dict(items=ranked(current),history=history,
                    latestPortal=current[-1].get('portal') if current else None)

    def summary(self,record):
        return dict(id=record['id'],name=record['doc']['name'],
                    hardCount=hard_count(record['doc']['filter']),
                    count=(record['progress'] or {}).get('count',0),
                    job=self.jobs.status(record['id']),hits=len(self.results(record,record['doc'])['items']))

    def checked(self,doc):
        data=self.workshop(dict(action='check',doc=doc))
        if data['errors'] or data['invalid']:
            raise ValueError('请先处理设计中的冲突和失效项')
        self.source.require()
        rules=effective_rule(data['doc']['filter'])
        hard=set(rules['must']+rules['exclude']+rules['absentGroups'])
        missing=hard.intersection(getattr(self.source.provider,'unsupported',()))
        if missing:
            raise ValueError('当前来源无法核验这些条件：'+'、'.join(sorted(missing)))
        return data['doc']

    def __call__(self,payload):
        action=payload['action']
        pid=payload.get('id')
        if action.startswith('bio') and getattr(self,'living',None):
            return self.living(payload)
        if action=='capabilities':
            pool=getattr(self.source.provider,'pool',None)
            return dict(self.source.info(),scReady=self.locator is not None,
                        load=pool.connection.mode if pool else 'balanced')
        if action=='setLoad':
            pool=getattr(self.source.provider,'pool',None)
            if not pool or set(payload)!={'action','load'}:
                raise ValueError('需要先配置寻船引擎')
            self.jobs.set_load(pool, payload['load'])
            return dict(load=pool.connection.mode)
        if action in ('scCheck','scStart','scStatus','scCancel'):
            if self.locator is None:
                raise ValueError('离线模式无法定位，请先接入匹配的本机只读资源')
            return self.locator(payload)
        if action in ('lucky','luckyStatus','luckyCancel','luckyCollect'):
            expected={'action','shapes'} if action=='lucky' and 'shapes' in payload else (
                {'action'} if action=='lucky' else {'action','ticket'})
            if not self.lucky or set(payload)!=expected:
                raise ValueError('盲盒请求无效')
            if action=='lucky':
                return self.lucky.start(payload['shapes']) if 'shapes' in payload else self.lucky.start()
            ticket=payload['ticket']
            if action=='luckyStatus':
                return self.lucky.status(ticket)
            if action=='luckyCancel':
                return self.lucky.cancel(ticket)
            with self.lock:
                return dict(uid=self.library.add(self.lucky.result(ticket)))
        if action=='mesh':
            if set(payload)!={'action','doc'} or not self.source.info()['modelReady']:
                raise ValueError('原生模型不可用或请求不正确')
            state=self.workshop(dict(action='check',doc=payload['doc']))
            if state['invalid']:
                raise ValueError('所选部件或材质与当前构建不符')
            d=state['doc']['design']
            return self.source.mesh(d['selections'],d['colours'],d['pose']=='flight')
        if action=='export':
            result=self.workshop(payload)
            result['previewSource']='原生模型' if self.source.info()['modelReady'] else '离线草图'
            return result
        if action=='locate':
            return locate(self.source,payload['portal'])
        if action=='parse':
            return dict(center=list(parse(payload['portal'])[0][:3]))
        if action=='estimate':
            data=self.workshop(dict(action='check',doc=payload['doc']))
            rec=self.store.get(pid) if pid else dict(seed=0,progress=None)
            sampler=Sampler(rec['seed'],rec['progress'])
            return dict(count=sampler.remaining(data['doc']['search']['scope']))
        if action=='status':
            return self.jobs.status(pid)
        if action=='reveals':
            if (set(payload)!={'action','since','wait'} or type(payload['since']) is not int
                    or payload['since']<0 or type(payload['wait']) is not bool):
                raise ValueError('请提供非负整数通知序号和是否等待')
            return self.jobs.reveals(payload['since'],payload['wait'])
        if action=='watch':
            ids=payload.get('ids')
            if (set(payload)!={'action','ids'} or not isinstance(ids,list) or len(ids)>self.jobs.LIMIT
                    or not all(isinstance(k,str) and re.fullmatch('[0-9a-f]{32}',k) for k in ids)
                    or len(set(ids))!=len(ids)):
                raise ValueError('请提供最多八个不重复的项目编号')
            items=[]
            # Serialize inactive database reads with deletion on Windows.
            with self.lock:
                for key in ids:
                    try:
                        items.append(self.jobs.watch(key))
                    except ValueError:
                        # A project may have been removed since the last refresh.
                        continue
            return dict(items=items)
        with self.lock:
            if action=='blueprints':
                if set(payload)!={'action'}:
                    raise ValueError('蓝图列表请求不正确')
                return dict(items=self.blueprints.list())
            if action=='saveBlueprint':
                if set(payload)!={'action','id','doc'}:
                    raise ValueError('蓝图保存请求不正确')
                doc=self.workshop(dict(action='check',doc=payload['doc']))['doc']
                return dict(id=self.blueprints.save(pid,doc),doc=doc)
            if action=='deleteBlueprint':
                if set(payload)!={'action','id'}:
                    raise ValueError('蓝图删除请求不正确')
                self.blueprints.delete(pid)
                return {}
            if action=='list':
                return dict(items=[self.summary(item) for item in self.store.list()])
            if action=='open':
                record=self.store.get(pid)
                return dict(self.summary(record),doc=record['doc'])
            if action=='size':
                return dict(bytes=self.store.size(pid))
            if action=='delete':
                self.store.size(pid)
                self.jobs.stop(pid)
                self.store.delete(pid)
                return {}
            if action=='library':
                return dict(items=[_display_hit(hit,self.stale(hit))
                                   for hit in self.library.list()])
            if action=='mark':
                self.library.mark(payload['uid'],payload['status'])
                return {}
            if action=='forget':
                self.library.remove(payload['uid'])
                return {}
            if action in ('results','collect','clearHits'):
                if action=='results':
                    row=self.jobs.watch(pid,results=True)
                    doc=row['doc']
                    if 'doc' in payload:
                        doc=self.workshop(dict(action='check',doc=payload['doc']))['doc']
                    return dict(self.results(row,doc),signature=row['signature'])
                row=self.store.get(pid)
                if action=='collect':
                    for hit in row['hits']:
                        if hit['portal']==payload['portal'] and hit['status']=='离线已核验':
                            saved=dict(hit)
                            saved.setdefault('source',(row.get('identity') or [''])[0])
                            if not self.stale(hit,row.get('identity')):
                                facts=evidence(hit,self.catalogue)
                                rule=row['doc']['filter']
                                ok,score=match(rule,facts)
                                if ok:
                                    saved.update(reward(rule,facts,score))
                            self.library.add(saved)
                            return {}
                    raise ValueError('没有对应的核验结果')
                if self.jobs.status(pid).get('status')=='running':
                    raise ValueError('请先暂停搜索')
                row['hits']=[]
                self.store.save(row)
                return {}
            if action in ('save','create','start'):
                doc=(self.checked(payload['doc']) if action=='start' else
                     self.workshop(dict(action='check',doc=payload['doc']))['doc'])
                expected=payload.get('replaceGeneration')
                if action=='create' or (action=='start' and not pid):
                    if expected is not None:
                        raise ValueError('替换任务需要指定原项目')
                    pid=self.store.create(doc)['id']
                if action=='save':
                    self.jobs.save_design(pid,doc,expected)
                if action=='start':
                    self.jobs.start(pid,doc,expected)
                return dict(id=pid)
            if action in ('pause','resume','stop'):
                if action=='resume':
                    self.checked(self.store.get(pid)['doc'])
                getattr(self.jobs,action)(pid)
                return self.jobs.status(pid)
        return self.workshop(payload)
