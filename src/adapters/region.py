"""Validate the public CLI's route evidence before settlement."""
import os
_BIOMES=('Lush','Toxic','Scorched','Radioactive','Frozen','Barren','Dead','Weird',
         'Red','Green','Blue','Test','Swamp','Lava','Waterworld','GasGiant')
_LEVELS=('Dead','Low','Mid','Full','Weird','HalfWeird','Waterworld','GasGiant')


# Compatibility for this image only. The map enumerates (start, start+size]
# while the unlocked portal (in this build) tests [start, start+size).
# Structural decoding is not sufficient: the regional table and the target's
# system type are checked independently before accepting a destination.
PURPLE_START = 1000
PURPLE_SIZE = 65


def address_index(index):
    return 1 <= index <= 767 or PURPLE_START < index <= PURPLE_START + PURPLE_SIZE


def galaxy_index(value):
    if type(value) is not int or not 0<=value<=255:
        raise ValueError('请选择 1 至 256 维')
    return value


def classify(index,count,kind,anomaly,purple_count=None,*,locator=False):
    if (type(kind) is not int or kind not in range(5) or type(anomaly) is not int
            or anomaly not in range(4) or type(count) is not int or not 0<=count<=1000):
        raise ValueError('无法核对星区属性')
    if index>=PURPLE_START:
        if not count:
            return '该区域没有可用的紫色星系'
        if index==PURPLE_START+PURPLE_SIZE and purple_count==PURPLE_SIZE:
            return '该紫色星系在星图中，但传送门无法直达，请核对编号'
        if kind!=4:
            return '该编号不在本区的紫色星系表中'
        if type(purple_count) is not int or purple_count!=PURPLE_SIZE:
            raise ValueError('无法核对紫色星系表')
        last=PURPLE_START+purple_count
        if not PURPLE_START<index<=last:
            return '该编号不在本区的紫色星系表中'
        return '已跳过黑洞、阿特拉斯等特殊星系' if anomaly else ''
    if not count:
        return '该区域没有普通星系'
    # Portal checks the encoded, one-based number against the pre-purple
    # count using strict less-than. The map also lists the final shadow star.
    if not 1<=index<count:
        return f'该区有 {count} 个常规星系，普通传送门编号须在 1 至 {count-1} 之间'
    if kind==4:
        return '紫色星系需要额外解锁'
    # Only the manual locator may inspect the two confirmed special pairs.
    if anomaly and not (locator and (index,anomaly) in ((0x79,3),(0x7A,1))):
        return '已跳过黑洞、阿特拉斯等特殊星系'
    return ''


def validate_table(region,count,start,extra,addresses):
    if not (0<count<=start and start==PURPLE_START and extra==PURPLE_SIZE and len(addresses)==count+extra):
        raise ValueError('星表数量不一致')
    for pos,address in enumerate(addresses):
        index=pos+1 if pos<count else start+1+pos-count
        if address!=region|(index<<40):
            raise ValueError('星表编号或区域不一致')
    return count,extra


def system_flags(race,abandoned):
    # cGcAlienRace.None is 7. Abandoned systems can still have a named race.
    if (type(race) is not int or race not in range(9) or
            type(abandoned) is not int or abandoned not in (0,1)):
        raise ValueError('星系种族或废弃标记无效')
    return dict(abandoned=bool(abandoned),uncharted=race==7)


def native_planets(planets):
    # Match cGcBiomeType names for the two private helper aliases. Keep every
    # planet, including dissonant worlds with zero crash-site density.
    names={'Exotic':'Weird','Gas giant':'GasGiant'}
    return [dict(p,biome=names.get(p['biome'],p['biome'])) for p in planets]


def check_proof(key,row,*,galaxy=None):
    if galaxy is not None and galaxy_index(row.get('galaxy'))!=galaxy:
        raise ValueError('生成维度与所选维度不符')
    if row.get('valid') is not True:
        if row.get('valid') is not False or not row.get('reason') or row.get('seed') is not None:
            raise ValueError('缺少无效星系判定依据')
        return
    x,y,z,index=key
    if (not all(type(v) is int for v in key) or abs(x)>2047 or abs(y)>127
            or abs(z)>2047 or not address_index(index)
            or classify(index,row.get('normalCount'),row.get('starType'),row.get('anomaly'),
                        row.get('purpleCount'),locator=galaxy is not None)):
        raise ValueError('星系可达性证据不符')
    if (any(type(row.get(k)) is not bool for k in ('abandoned','uncharted','inhabited','hasInterceptor'))
            or row['inhabited']==row['uncharted']
            or (row['abandoned'] or row['uncharted']) and row['hasInterceptor']):
        raise ValueError('星系居民或废弃状态证据不符')


class Manifest:
    """Check the same verified file set in one directory read on Windows.

    DirEntry keeps size and mtime from FindFirstFile/FindNextFile. Never
    retain a DirEntry between requests or skip a change check on cache hits.
    """
    def __init__(self,worker):
        self.worker=worker
        self.expected={name:(size,mtime) for name,size,mtime in worker.stamp}
        self.image=worker.stat.st_size,worker.stat.st_mtime_ns

    def validate(self):
        info=self.worker.exe.stat()
        if (info.st_size,info.st_mtime_ns)!=self.image:
            raise ValueError('游戏构建已变化')
        with os.scandir(self.worker.banks.installed('GAMEDATA/PCBANKS')) as entries:
            current={}
            for entry in entries:
                if entry.name.lower().endswith('.pak'):
                    item=entry.stat()
                    current[entry.name]=(item.st_size,item.st_mtime_ns)
        if current!=self.expected:
            raise ValueError('游戏资源已变化')
