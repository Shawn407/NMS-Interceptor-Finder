"""Portal encoding, habitat proof and appearance verification."""
import re
from typing import NamedTuple

if __package__.startswith('src.'):
    from ..adapters.region import address_index, classify, PURPLE_START
    from ..core.match import NAMES, evidence, match, missing_hard, preference_details
else:
    from adapters.region import address_index, classify, PURPLE_START
    from core.match import NAMES, evidence, match, missing_hard, preference_details


def tier(score):
    if score is None:
        return 'gold'
    if score==1:
        return 'rainbow'
    return 'gold' if score>0 else 'purple'


def reward(rule,facts,score):
    """Only call after the hard conditions have been confirmed."""
    return dict(score=score,tier=tier(score),preferences=preference_details(rule,facts))


def parse(code):
    value=code.strip().upper().replace(' ','')
    if not re.fullmatch('[1-6][0-9A-F]{11}',value):
        raise ValueError('需要 12 位门码，天体位为 1 至 6')
    def signed(text):
        mid=16**len(text)//2
        return (int(text,16)+mid)%(mid*2)-mid
    i=int(value[1:4],16)
    if not address_index(i):
        if i>=PURPLE_START:
            raise ValueError(f'编号 {i} 不在本版本的紫色星系表中，请核对门码')
        raise ValueError('星系编号不在普通或紫色星系范围内')
    return (signed(value[9:]),signed(value[4:6]),signed(value[6:9]),i),int(value[0])


def portal(key,planet):
    x,y,z,i=key
    if type(planet) is not int or not 1<=planet<=6:
        raise ValueError('天体未经确认')
    code=f'{planet}{i:03X}{y%256:02X}{z%4096:03X}{x%4096:03X}'
    if parse(code)!=(tuple(key),planet):
        raise ValueError('星系地址无效')
    return code


# The pinned GcBiomeType uses Weird and GasGiant. Older adapters used
# Exotic and "Gas giant". Only confirmed building-supporting types qualify.
BIOMES = {
    'Lush':'繁茂', 'Toxic':'有毒', 'Scorched':'灼热', 'Radioactive':'辐射',
    'Frozen':'冰冻', 'Barren':'荒芜', 'Swamp':'沼泽', 'Lava':'熔岩',
    'Red':'红色大型异象', 'Green':'绿色大型异象', 'Blue':'蓝色大型异象',
}
SPECIAL = {'Dead':'死寂', 'Weird':'奇异', 'Waterworld':'水世界', 'GasGiant':'气态巨行星',
           'Test':'测试'}
# BuildingPlacement.SentinelDistressSignal uses these four non-zero densities.
BUILDABLE = ('Low','Mid','Full','HalfWeird')
ZERO_DENSITY = ('Dead','Weird','Waterworld','GasGiant')
ALIASES = {'Exotic':'Weird','Glitch':'Weird','Airless':'Dead','Gas giant':'GasGiant',
           'WaterWorld':'Waterworld'}


def _system_reason(row,strict):
    for flag in ('abandoned','uncharted'):
        if (strict or flag in row) and type(row.get(flag)) is not bool:
            raise ValueError('缺少星系居住状态')
    if row.get('abandoned'):
        return '这是废弃星系，已排除'
    if row.get('uncharted') or row.get('inhabited') is False:
        return '这是无人星系，已排除'
    return ''


def _world(item,strict):
    raw=item.get('biome')
    if not strict and 'biome' not in item:
        return None,''
    name=ALIASES.get(raw,raw)
    level=item.get('buildingLevel')
    if strict or 'buildingLevel' in item:
        if level not in BUILDABLE+ZERO_DENSITY:
            raise ValueError('缺少或无法识别建筑密度类别')
    if name in BIOMES:
        if level in ZERO_DENSITY:
            return name,'该不谐天体为'+BIOMES[name]+'生态，建筑密度类别为'+SPECIAL[level]+'，游戏内不刷坠毁拦截机'
        return name,''
    if name not in SPECIAL:
        raise ValueError('缺少或无法识别天体生态')
    if name in ('Dead','Weird'):
        return name,'该不谐天体属于奇异/死寂生态，游戏内不刷坠毁拦截机（'+SPECIAL[name]+'）'
    return name,'该不谐天体属于'+SPECIAL[name]+'生态，游戏内不刷坠毁拦截机'


def ecology_proven(hit):
    """Validate saved targets independently of their UI labels."""
    worlds=hit.get('biomes')
    codes=hit.get('portals')
    levels=hit.get('buildingLevels')
    return (hit.get('abandoned') is False and hit.get('uncharted') is False
            and isinstance(worlds,dict) and isinstance(codes,list) and bool(codes)
            and isinstance(hit.get('portal'),str) and hit['portal'] in codes
            and all(isinstance(code,str) and re.fullmatch('[1-6][0-9A-F]{11}',code)
                    and code[1:]==hit['portal'][1:] for code in codes)
            and len(codes)==len(worlds) and set(codes)==set(worlds)
            and all(isinstance(v,str) and v in BIOMES for v in worlds.values())
            and isinstance(levels,dict) and levels.keys()==worlds.keys()
            and all(v in BUILDABLE for v in levels.values())
            and hit.get('biome')==worlds[hit['portal']])


def stale_hit(source,h,identity=()):
    """Use the same source and route checks for presentation and retention."""
    fallback=identity if identity and len(identity)==4 else [None]*4
    actual=tuple(h.get(k,fallback[i]) for i,k in enumerate(('source','build','version','environment')))
    if not source.identity or source.identity!=actual:
        return True
    if getattr(source.provider,'encounter_check',False) and not ecology_proven(h):
        return True
    if getattr(source.provider,'previous_version',None):
        code=h.get('portal')
        if not isinstance(code,str) or len(code)!=12:
            return True
        try:
            (x,y,z,index),_=parse(code)
        except ValueError:
            return True
        count,colour,anomaly=h.get('normalCount'),h.get('starType'),h.get('anomaly')
        if h.get('version')!=source.identity[2] or min(x,z)<-2047 or y<-127:
            return True
        try:
            return bool(classify(index,count,colour,anomaly,h.get('purpleCount')))
        except ValueError:
            return True
    return False


class Verdict(NamedTuple):
    kind: str
    hit: dict | None = None
    missing: tuple = ()
    reason: str = ''
    excluded: dict | None = None


def _missing(rule,facts):
    keys=tuple(missing_hard(rule,facts))
    def describe(key):
        if key in NAMES:
            return f'{NAMES[key]}（{key}）'
        return key
    return Verdict('unknown_evidence',missing=keys,
                   reason='硬条件证据不足 · '+'、'.join(map(describe,keys)))


def verify(source,key,base,rule):
    try:
        return _verify(source,key,base,rule)
    except (KeyError,ValueError,TypeError,AttributeError,OSError,RuntimeError):
        return Verdict('provider_error')


def scan_targets(key,planets,strict):
    if not isinstance(planets,list) or not planets:
        raise ValueError('缺少天体数据')
    targets={}
    levels={}
    excluded={}
    seen=set()
    for item in planets:
        number=item['index']
        code=portal(key,number)
        if number in seen or type(item.get('dissonant')) is not bool:
            raise ValueError('天体证据冲突或不完整')
        seen.add(number)
        if item['dissonant']:
            biome,why=_world(item,strict)
            if why:
                excluded[code]=why
            else:
                targets[code]=biome
                if strict:
                    levels[code]=item['buildingLevel']
    return targets,levels,excluded


def _verify(source,key,base,rule):
    if base.get('build',source.build)!=source.build or type(base.get('hasInterceptor',True)) is not bool:
        return Verdict('provider_error')
    if base.get('hasInterceptor') is False and base.get('seed') is not None:
        return Verdict('provider_error')
    if base.get('valid') is False:
        return Verdict('empty')
    if base.get('valid') is not True or type(base.get('inhabited')) is not bool:
        return Verdict('provider_error')
    provider=getattr(source,'provider',None)
    strict=getattr(provider,'encounter_check',False)
    reason=_system_reason(base,strict)
    if reason or base.get('hasInterceptor') is False:
        return Verdict('empty',reason=reason,excluded=base.get('excluded'))
    if not re.fullmatch('0x[0-9A-F]{16}',base.get('seed','')):
        raise ValueError('缺少完整的拦截机种子')
    model=getattr(source,'model',None)
    rows=getattr(model,'catalogue_index',None) or getattr(model,'rows',None)
    streamed=getattr(provider,'stream_verified',False) is True
    if streamed:
        # The CLI has supplied the region and all planets in one checked row.
        # Appearance comes from the local descriptor reader, without a mesh.
        if base.get('address')!=key or base.get('build')!=source.build:
            raise ValueError('星系地址或构建不一致')
        full=base
    else:
        # Retain the partial-record adapter contract for callers that need it.
        if match(rule,evidence(base,rows))[0] is False:
            return Verdict('rejected')
        full=source.confirm(key)
        reason=_system_reason(full,strict)
        if reason:
            return Verdict('empty',reason=reason)
        if (full.get('build',source.build)!=source.build or full.get('hasInterceptor',True) is not True or
                full.get('seed')!=base['seed'] or full.get('valid') is not True or
                full.get('inhabited') is not True):
            raise ValueError('种子或星系信息不一致')
    route=dict(abandoned=False,uncharted=False) if strict else {}
    if getattr(provider,'previous_version',None):
        fields=('normalCount','starType','anomaly')
        if key[3]>PURPLE_START:
            fields+=('purpleCount',)
        for field in fields:
            if field not in base or full.get(field)!=base[field]:
                raise ValueError('复核星图区间或星系类型不一致')
            route[field]=base[field]
    planets=full.get('planets')
    if getattr(provider,'staged',False) and (base.get('planets')!=planets or
            base.get('colours')!=full.get('colours') or base.get('selections')!=full.get('selections')):
        raise ValueError('复核天体、部件或涂装与初次生成不符')
    targets,levels,excluded=scan_targets(key,planets,strict)
    if not targets:
        return Verdict('empty',excluded=excluded)
    if base.get('parts') and full.get('parts')!=base['parts']:
        raise ValueError('复核部件与初次生成不符')
    facts=evidence(full,rows)
    if not full.get('parts') or not full.get('selections') or not full.get('colours'):
        incomplete=_missing(rule,facts)
        if incomplete.missing:
            return incomplete
        return Verdict('provider_error',reason='缺少部件或材质证据')
    if streamed and full['parts']!=[s['optionId'] for s in full['selections']]:
        raise ValueError('部件与描述树路径不一致')
    ok,score=match(rule,facts)
    if ok is False:
        return Verdict('rejected')
    if ok is None:
        return _missing(rule,facts)
    code=min(targets)
    if levels:
        route['buildingLevels']=levels
    if targets[code] is not None:
        route.update(biome=targets[code],biomeName=BIOMES[targets[code]],biomes=targets)
    return Verdict('matched',dict(status='离线已核验',portal=code,portals=sorted(targets),planetIndex=int(code[0]),
                seed=full['seed'],galaxy=getattr(provider,'galaxy',None) or 0,build=source.build,environment=source.identity[-1],
                parts=full['parts'],selections=full['selections'],
                colours=full['colours'],deepCatalogue=full.get('deepCatalogue') is True,
                facts=full.get('facts',{}),source=source.identity[0],version=source.identity[2],
                **reward(rule,facts,score),**route),excluded=excluded)
