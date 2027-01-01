"""Validate location streams before exposing any candidate to a draw."""
from collections import Counter
import re

if __package__.startswith('src.'):
    from ..supercharge.geometry import result, SHAPES
else:
    from supercharge.geometry import result, SHAPES
from .verify import BIOMES, BUILDABLE

STRICT = SHAPES[:5]
KINDS = SHAPES + ('other',)


def requested_shapes(values):
    if (not isinstance(values,list) or len(values)>5 or any(x not in STRICT for x in values)
            or len(set(values))!=len(values)):
        raise ValueError('请选择有效且不重复的四联形状')
    return tuple(values)


def sites(provider, code, dimension, *, kind, shapes=(), seed=None, progress=None):
    """Counts cover the entire planet, even when the CLI omits unrequested items."""
    living = kind == 'living'
    kept, seen, counts = [], set(), Counter()
    planet = total = None

    def receive(event):
        nonlocal planet, total
        if event['event']=='started':
            return
        if event['event']=='item':
            key = event['siteSeed']
            if (total is None or event['ordinal']>total or key in seen
                    or not re.fullmatch('[0-9A-F]{16}',key)
                    or event['seed']!=('0x'+key if living else seed)
                    or (living and event['rank']!='S')):
                raise ValueError('候选点种子、顺序或初始等级异常')
            seen.add(key)
            row = result(event)
            shape = row['type'] if row else 'other'
            if shape!=event['shape'] or (shapes and shape not in shapes):
                raise ValueError('候选点增压布局不符')
            counts[shape]+=1
            if row is None:
                row = {k:event[k] for k in ('lat','lon','initial','final','rank')}
                row.update(type=shape,added=[p for p in event['final'] if p not in event['initial']])
            kept.append(dict(row,shape=shape,siteSeed=key,seed=event['seed']))
            return
        meta, n, tally = event['planet'], event['total'], event['counts']
        if (type(n) is not int or not 0<=n<=40000 or total not in (None,n)
                or planet not in (None,meta) or meta['index']!=int(code[0])
                or meta['biome'] not in BIOMES or meta['buildingLevel'] not in BUILDABLE
                or (not living and (meta['seed']!=seed or meta['dissonant'] is not True))
                or set(tally)!=set(KINDS) or any(type(v) is not int or v<0 for v in tally.values())
                or sum(tally.values())!=event['scanned']
                or any(counts[k]!=tally[k] for k in shapes or KINDS)):
            raise ValueError('星球信息、定位进度或布局数量有误')
        total, planet = n, meta
        if progress:
            progress(event)

    done = provider.locate(code, dimension-1, receive, kind=kind, shapes=shapes)
    receive(done)
    if done['scanned']!=total:
        raise ValueError('定位结果不完整')
    return kept, done
