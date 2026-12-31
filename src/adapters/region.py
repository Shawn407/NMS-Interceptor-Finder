"""Portal eligibility for the pinned installation.

The transport below runs only in the read-only helper. No map data or game
code is stored here. Addresses refer to the verified 89581640-1796725434-97
image, inside the private emulator, never to a live process.
"""
from functools import lru_cache
import os
import struct

_BIOMES=('Lush','Toxic','Scorched','Radioactive','Frozen','Barren','Dead','Weird',
         'Red','Green','Blue','Test','Swamp','Lava','Waterworld','GasGiant')
_LEVELS=('Dead','Low','Mid','Full','Weird','HalfWeird','Waterworld','GasGiant')


# Compatibility for this image only. The map enumerates (start, start+size]
# while the unlocked portal (0x1408231F3) tests [start, start+size).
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


def _address(key,index):
    from galaxy import pack
    # The installed reader packs a Euclid key. Bits 32..39 select the galaxy.
    return pack(key) | (galaxy_index(index)<<32)


def classify(index,count,kind,anomaly,purple_count=None,*,locator=False):
    if (type(kind) is not int or kind not in range(5) or type(anomaly) is not int
            or anomaly not in range(4) or type(count) is not int or not 0<=count<=1000):
        raise ValueError('无法核对星区属性')
    if index>=PURPLE_START:
        if not count:
            return '该区域没有可用的紫色星系'
        if kind!=4:
            return '该编号不在本区的紫色星系表中'
        if type(purple_count) is not int or purple_count!=PURPLE_SIZE:
            raise ValueError('无法核对紫色星系表')
        last=PURPLE_START+purple_count
        if not PURPLE_START<index<=last:
            return '该编号不在本区的紫色星系表中'
        if index==last:
            return '该紫色星系在星图中，但传送门无法直达，请核对编号'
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


def building_levels(ua,planets,slots,start,arena,abandoned,uncharted):
    """Read cGcPlanetData.BuildingLevel from the same call as Normal sentinels.

    The pinned SystemGen._planets allocates a 0x100 input followed by a
    0x100-aligned 0x4000 output. Allocations between planets vary. Identify
    each input by its full address, seed, biome and class and reject ambiguity.
    """
    if not 1<=len(planets)<=8 or len(slots)!=len(planets)*0x58:
        raise ValueError('天体生成记录数量不符')
    levels=[]
    end=0
    for j,planet in enumerate(planets):
        slot=j*0x58
        seed=struct.unpack_from('<Q',slots,slot+0x20)[0]
        biome,kind=struct.unpack_from('<i4xi',slots,slot+0x30)
        if (planet['index']!=j+1 or not 0<=biome<len(_BIOMES) or planet['biome']!=_BIOMES[biome]
                or tuple(slots[slot+0x4e:slot+0x50])!=(abandoned,uncharted)):
            raise ValueError('天体地貌或居民状态与生成记录冲突')
        signature=struct.pack('<QQQ',ua|((j+1)<<52),seed,biome|(kind<<16))
        pos=arena.find(signature)
        out=((start+pos+0x1ff)&~0xff)-start
        if (pos<end or (start+pos)%16 or out+0x4000>len(arena)
                or arena.find(signature,pos+1)>=0 or struct.unpack_from('<i',arena,pos+0x30)[0]!=2):
            raise ValueError('无法定位本次天体生成记录')
        sentinel=struct.unpack_from('<i',arena,out+0x34cc+24*2)[0]
        level=struct.unpack_from('<i',arena,out+0x3528)[0]
        if (sentinel not in range(4) or (sentinel==3) is not planet['dissonant']
                or level not in range(len(_LEVELS))):
            raise ValueError('天体哨兵或建筑密度证据不符')
        levels.append(_LEVELS[level])
        end=out+0x4000
    return levels


def _confirm_planets(address,row,proof):
    import galaxy
    # Single-request worker. Inspect only its transient generation arena,
    # before the next system resets it. Do not re-run or patch the helper.
    gen=galaxy._instance
    e=gen.e
    planets=native_planets(row['planets'])
    slots=e.mu.mem_read(gen.owner+0x2180,0x58*len(planets))
    arena=e.mu.mem_read(gen.mark,e.heap-gen.mark)
    levels=building_levels(address,planets,slots,gen.mark,arena,
                           proof['abandoned'],proof['uncharted'])
    return [dict(p,buildingLevel=level) for p,level in zip(planets,levels,strict=True)]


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


def _key(q):
    key=tuple(q['key'])
    if (len(key)!=4 or any(type(v) is not int for v in key) or
            not -2048<=key[0]<=2047 or not -128<=key[1]<=127 or
            not -2048<=key[2]<=2047 or not address_index(key[3])):
        raise ValueError('超出候选域')
    return key


def _proof(e,p,count,index,purple_count=None,*,locator=False):
    kind,anomaly=e.ri(p+0x750),e.ri(p+0x738)
    # Pinned map info embeds Race, StarType and AbandonedSystem at
    # +0xb0 plus 0x69c, 0x6a0 and 0x6a4 respectively.
    flags=system_flags(e.ri(p+0x74c),e.mu.mem_read(p+0x754,1)[0])
    if index>PURPLE_START:
        if (e.ri(p+0x7c),e.ri(p+0x78))!=(PURPLE_START,purple_count) and count:
            raise ValueError('目标星系的紫星区间与星图不一致')
        flags['purpleCount']=purple_count
    return dict(normalCount=count,starType=kind,anomaly=anomaly,
                reason=classify(index,count,kind,anomaly,purple_count,locator=locator),**flags)


class RegionTable:
    """Derive the full table once per voxel. Cache both verified segment lengths."""
    def __init__(self):
        from systems.emu import Emu,X
        from time import monotonic_ns

        class MapEmu(Emu):
            def _on_stub(self,mu,addr,size,data):
                # The atlas generator times work using the Windows tick clock.
                if self.imports.get(addr)=='GetTickCount64':
                    mu.reg_write(X.UC_X86_REG_RAX,monotonic_ns()//1_000_000)
                    return
                super()._on_stub(mu,addr,size,data)

        self.e=e=MapEmu()
        if e.addr['info']!=0x14135c2f0:
            raise ValueError('星图构建不符')
        # Initialize the unit vector, grid centre, cell offset and gradient
        # tables. Without gradients only guide stars and anomalies appear.
        for init in (0x1400334c0,0x14003c220,0x14003c230,0x14019cad0):
            e.call(init)
        self.voxel=e.alloc(0x400,0x100)
        self.info=e.alloc(0x1000,0x100)
        self.mark=e.heap
        self.count=lru_cache(maxsize=128)(self._count)

    def _count(self,region):
        e,p=self.e,self.voxel
        e.heap=self.mark
        e.sizes.clear()
        e.mu.mem_write(p,bytes(0x400))
        e.call(0x1404d3110,p)  # construct a fresh map cell
        # Map origin and arguments identical to the portal destination check.
        # The outer worker enforces a time limit, also on this long call.
        e.call(0x141396b00,region,p,0x144c09380,count=0)
        count=e.ri(p)
        total=e.ri(p+0xc)
        if total!=e.ri(p+0x214) or total!=e.ri(p+0x254) or not 0<=total<=1065:
            raise ValueError('星图位置、属性、地址数量不符')
        if total==0 and count==0:
            if e.mu.mem_read(self.info+0x8c,1)!=b'\x01':
                raise ValueError('空星区缺少中心空洞证据')
            return 0,0
        raw=e.mu.mem_read(e.rq(p+0x258),8*total)
        return validate_table(region,count,e.ri(self.info+0x7c),e.ri(self.info+0x78),
                              struct.unpack('<%dQ'%total,raw))

    def inspect(self,key,*,counts_only=False,galaxy=0):
        address=_address(key,galaxy)
        if not address_index(key[3]):
            raise ValueError('超出候选域')
        if min(key[0],key[2])<-2047 or key[1]<-127:
            return dict(reason='该区域超出普通传送门边界')
        e,p=self.e,self.info
        e.heap=self.mark
        e.sizes.clear()
        e.mu.mem_write(p,bytes(0x1000))
        e.call(e.addr['info'],p,address)
        count,extra=self.count(address&0xffffffffff)
        if counts_only:
            return dict(normalCount=count,purpleCount=extra)
        return _proof(e,p,count,key[3],extra)


class Stages:
    """One process owns one simulator, and at most one unresolved seed.

    The map service is the only source of normalCount. Direct queries still
    use the original complete evidence, including excluded planets.
    """
    def __init__(self,worker):
        self.worker=worker
        self.table=None
        self.pending=None

    @staticmethod
    def warm():
        import galaxy
        from systems.systemgen import SystemGen
        if galaxy._instance is None:
            # This worker is single-threaded. Keep the original constructor,
            # planet generator, stop addresses and per-request process timeout.
            galaxy._instance=SystemGen()
        return galaxy._instance

    def mapping(self):
        if self.table is None:
            self.table=RegionTable()
        return self.table

    def resolve(self,seed):
        w=self.worker
        return dict(parts=w.g.part_ids(seed,'sentinel'),selections=w.choices(seed),
                    deepCatalogue=True,colours=w.coating.pick(seed))

    def scan(self,key,count,purple_count=None,*,dimension=None):
        base=dict(build=self.worker.build,address=key,valid=False,inhabited=False,
                  hasInterceptor=False,seed=None,planets=[],normalCount=count)
        if dimension is not None:
            base['galaxy']=galaxy_index(dimension)
        if min(key[0],key[2])<-2047 or key[1]<-127:
            return dict(base,reason='该区域超出普通传送门边界')
        if key[3]<=767 and key[3]>=count:
            return dict(base,reason=classify(key[3],count,0,0))
        address=_address(key,dimension if dimension is not None else 0)
        gen=self.warm()
        e,p=gen.e,gen.owner+gen.a['info_off']
        gen._reset()
        e.sizes.clear()
        e.call(gen.a['info'],p,address)
        proof=_proof(e,p,count,key[3],purple_count,locator=dimension is not None)
        base.update(proof)
        if proof['reason']:
            return base
        if e.ri(p)==-1:
            raise ValueError('星图与生成属性冲突')
        base.update(valid=True,inhabited=not proof['uncharted'])
        if proof['uncharted'] or proof['abandoned']:
            return base
        row=gen.system(address,True) if dimension is not None else self.worker.generate(key,True)
        if not row['valid'] or not row['inhabited']:
            raise ValueError('星图与生成属性冲突')
        row['planets']=_confirm_planets(address,row,proof)
        if not row['hasInterceptor']:
            row['seed']=None
        base.update(row)
        return base

    def dispatch(self,q):
        pending,self.pending=self.pending,None
        op=q['op']
        if op in ('warm','warmMap') and set(q)=={'op'}:
            self.warm() if op=='warm' else self.mapping()
            return dict(build=self.worker.build)
        dimension=None
        if 'galaxy' in q:
            dimension=galaxy_index(q['galaxy'])
            q={k:v for k,v in q.items() if k!='galaxy'}
        if op in ('map','resolve') and set(q)=={'op','key'}:
            key=_key(q)
            if op=='map':
                proof=self.mapping().inspect(key,counts_only=True,galaxy=dimension or 0)
                return dict(normalCount=proof.get('normalCount',0),purpleCount=proof.get('purpleCount',0))
            if pending is None or pending[0]!=(key,dimension):
                raise ValueError('部件请求与当前星系不符')
            return self.resolve(pending[1])
        if op not in ('scan','recheck') or 'key' not in q:
            raise ValueError('无效的星系请求')
        key=_key(q)
        high=key[3]>PURPLE_START
        required={'op','key','normalCount'}
        if high:
            required.add('purpleCount')
        if set(q)!=required or (high and q.get('purpleCount')!=PURPLE_SIZE):
            raise ValueError('星表分段证据不完整')
        count=q['normalCount']
        if type(count) is not int or not 0<=count<=1000:
            raise ValueError('星系上限无效')
        # Recheck starts from an independent system generation, never from
        # pending. It is requested only after ecology and hard prefilters.
        row=self.scan(key,count,q.get('purpleCount'),dimension=dimension)
        if row['hasInterceptor'] and any(p['dissonant'] for p in row['planets']):
            seed=int(row['seed'],16)
            if op=='scan':
                self.pending=(key,dimension),seed
            else:
                row.update(self.resolve(seed))
                w=self.worker
                row['flightEmitters']=list(w.emit.flight(w.appearance.meshes(seed)))
        return row


def main():
    import contextlib
    import json
    from pathlib import Path
    import runpy
    import sys
    import worker  # installs the no-write guard and checks image/asset digests
    manifest=Manifest(worker)
    worker.validate=manifest.validate
    stages=Stages(worker)
    prepare={}
    sites={}

    def dispatch(q):
        # Only a preview worker gets a texture cache. Search never calls a
        # texture decoder, and still runs the original exact flight test.
        action={'mesh':'prepare_model','recheck':'prepare_geometry'}.get(q['op'])
        if action:
            if not prepare:
                prepare.update(runpy.run_path(str(Path(__file__).with_name('preview.py'))))
            prepare[action](worker)
        if q['op'] in ('warm','warmMap','map','scan','resolve','recheck'):
            manifest.validate()
            return stages.dispatch(q)
        stages.pending=None
        if q['op'] in ('siteGrid','siteBatch'):
            # Private pipe only. The UI can submit a portal, never a seed,
            # grid, path, classification or a list of candidate coordinates.
            manifest.validate()
            if not sites:
                path=Path(__file__).resolve().parents[1]/'supercharge'/'locator.py'
                sites.update(runpy.run_path(str(path)))
            if q['op']=='siteGrid' and set(q)=={'op','key','body','galaxy'}:
                if type(q['body']) is not int or not 1<=q['body']<=6:
                    raise ValueError('天体编号无效')
                address=_address(_key(q),q['galaxy'])
                row=stages.warm().system(address,True)
                params=sites['prepare'](address,q['body'],row,_confirm_planets)
                return dict(params=params,cells=sites['enumerate_cells'](params),galaxy=q['galaxy'])
            if (q['op']=='siteBatch' and set(q)=={'op','params','cells'} and
                    isinstance(q['cells'],list) and 1<=len(q['cells'])<=32):
                return dict(points=sites['predict'](q['params'],q['cells']))
            raise ValueError('定位参数错误')
        if q['op'] not in ('base','confirm'):
            return worker.serve(q)
        if set(q)!={'op','key'}:
            raise ValueError('无效星系请求')
        manifest.validate()
        key=_key(q)
        proof=stages.mapping().inspect(key)
        if proof['reason']:
            return dict(proof,valid=False,address=key,build=worker.build,inhabited=False,
                        hasInterceptor=False,seed=None,planets=[])
        if key[3]>PURPLE_START:
            # Installed readers restrict their legacy 'serve' entry to the
            # ordinary sampler. Reuse the same checked staged generation as
            # the pool, including the independent recheck and flight meshes.
            request=dict(key=key,normalCount=proof['normalCount'],purpleCount=proof['purpleCount'])
            row=stages.dispatch(dict(op='scan' if q['op']=='base' else 'recheck',**request))
            if any(row.get(k)!=v for k,v in proof.items()):
                raise ValueError('星图与生成的紫色星系属性冲突')
            if q['op']=='base' and stages.pending:
                row.update(stages.dispatch(dict(op='resolve',key=key)))
            return row
        row=worker.serve(q)
        if row['valid'] is not True:
            raise ValueError('星图与生成属性冲突')
        if q['op']=='confirm':
            row['planets']=_confirm_planets(_address(key,0),row,proof)
        return dict(row,**proof)

    for line in sys.stdin:
        try:
            with contextlib.redirect_stdout(sys.stderr):
                out=json.dumps(dispatch(json.loads(line)),allow_nan=False,separators=(',',':'))
        except Exception as exc:
            out=json.dumps(dict(error=type(exc).__name__))
        print(out,flush=True)


if __name__=='__main__':
    main()
