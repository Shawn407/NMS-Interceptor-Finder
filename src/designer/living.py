"""Living Ship designs are independent of both Sentinel v3 and the CLI."""
from functools import cached_property
import re


def chosen(doc):
    return {s['path']:s['optionId'] for s in doc['selections']}


def constraints(doc):
    values = {**chosen(doc), **doc['colours']}
    return {k:values[k] for k,v in doc['rules'].items() if v=='must'}


def matches(targets, values):
    return all(values.get(k)==v for k,v in targets.items())


class LivingDesign:
    def __init__(self,model):
        self.reader=model

    def request(self,op,**payload):
        if self.reader is None:
            raise ValueError('生物飞船预览需要可识别的本机游戏安装目录')
        try:
            return self.reader.request(op,**payload)
        except (RuntimeError,OSError) as exc:
            raise ValueError('无法解析生物飞船，请核对部件组合和本机游戏版本') from exc

    @cached_property
    def catalogue(self):
        data=self.request('bioCatalogue')
        for item in data['presets']:
            item.update(rules={},shipType='living')
        return data

    @cached_property
    def paths(self):
        return {r['path']:r for r in self.catalogue['rows']}

    def design(self,doc):
        if not isinstance(doc,dict) or doc.get('shipType','living')!='living':
            raise ValueError('请选择生物飞船蓝图')
        title=doc.get('name','')
        rules=doc.get('rules',{})
        seed=doc.get('seed')
        if (not isinstance(title,str) or len(title)>80 or not isinstance(rules,dict)
                or any(k not in self.paths or mode not in ('must','prefer','any') for k,mode in rules.items())
                or (seed is not None and (not isinstance(seed,str) or not re.fullmatch('0x[0-9A-F]{16}',seed)))):
            raise ValueError('生物飞船名称、种子或匹配条件无效')
        body=self.request('bioDesign',selections=doc.get('selections',[]),colours=doc.get('colours',{}))
        values={**chosen(body),**body['colours']}
        opts={k:v for k,v in rules.items() if k in values and v!='any'}
        visible=True
        if seed is not None:
            visible=self.reader.batch('bioPaint',[seed])[0]['cockpitVisible']
            body['seed']=seed
        return dict(body,name=title.strip() or '生物飞船',shipType='living',rules=opts,cockpitVisible=visible)

    def mesh(self,doc,flying):
        if type(flying) is not bool:
            raise ValueError('请指定飞行或停泊')
        d=self.design(doc)
        return self.request('bioMesh',selections=d['selections'],colours=d['colours'],
                            seed=d.get('seed'),flying=flying)

    def resolve(self,sites):
        if not sites:
            return []
        rows=self.reader.batch('bioBatch',[s['seed'] for s in sites])
        return [dict(s,**info) for s,info in zip(sites,rows,strict=True)]

    def filter(self,sites,doc,alive):
        """Only receive sites selected by the native geometry filter.

        Check structures in bounded chunks, then sample paint for survivors.
        """
        targets=constraints(doc)
        values={**chosen(doc),**doc['colours']}
        hard={p:v for p,v in targets.items() if p not in doc['colours']}
        paint={p:v for p,v in targets.items() if p in doc['colours']}
        preferred=[p for p,v in doc['rules'].items() if v=='prefer']
        for start in range(0,len(sites),128):
            alive()
            batch=sites[start:start+128]
            shapes=self.reader.batch('bioStructure',[s['seed'] for s in batch])
            passed=[(s,b) for s,b in zip(batch,shapes,strict=True) if matches(hard,chosen(b))]
            if not passed:
                continue
            alive()
            colours=self.reader.batch('bioPaint',[s['seed'] for s,_ in passed])
            for (site,parts),coat in zip(passed,colours,strict=True):
                available=coat['colours'].copy()
                if not coat['cockpitVisible']:
                    available.pop('BioShip_Cockpit',None)
                if not matches(paint,available):
                    continue
                actual={**chosen(parts),**available}
                details=[dict(path=k,met=actual.get(k)==values[k]) for k in preferred]
                score=sum(d['met'] for d in details)/len(details) if details else None
                yield dict(site,**parts,**coat,score=score,preferences=details)
