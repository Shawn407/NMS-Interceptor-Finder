"""Pinned, private helper only. Never accept a filename or read a save.

Resolve the normal SentinelDistressSignal branch before height rejection.
The owner exclusively leases this emulator for one request. Only scalar
parameters and checked grid indices cross the worker boundary.
"""
from functools import lru_cache
from pathlib import Path
import runpy
import struct

BASE=0x140000000
LEVELS={'Low':1,'Mid':2,'Full':3,'HalfWeird':5}


def target_level(planet,body):
    level=planet.get('buildingLevel')
    if (planet['index']!=body or planet.get('dissonant') is not True
            or level not in LEVELS):
        raise ValueError('目标天体缺少可用的哨兵坠船建筑记录')
    return LEVELS[level]


def placement(data):
    # Class 52 has ten entries. For this build only entry 520 can be active.
    flags=list(struct.iter_unpack('<ifB3x',data))
    if (len(flags)!=10 or flags[0]!=(0,1.,1) or any(f[2] for f in flags[1:])):
        raise ValueError('哨兵坠船位置分配表与已核验构建不符')


# Size 4 also occurs on solid purple-system worlds. The native placement
# pass gives this exact radius/face division pair. Gas giants fail the
# building and ecology gates independently of the size code.
_TITAN = (523264, 2192)


def candidate_limit(p):
    return 40000 if (p.get('radius'), p.get('divisions')) == _TITAN else 20000


def _check_params(p):
    if (not isinstance(p,dict) or set(p)!={'radius','divisions','point','sector','wealth','craft'}
            or any(type(p[k]) is not int for k in ('radius','divisions','point','sector','wealth'))
            or not ((0<p['radius']<=262144 and 0<p['divisions']<=1100 and not p['divisions']%2)
                    or (p['radius'],p['divisions'])==_TITAN)
            or not 1<=p['point']<=10000 or not 1<=p['sector']<=10000
            or not 0<=p['wealth']<4 or not _hex(p['craft'])):
        raise ValueError('星球网格参数不完整')


def _hex(s):
    return type(s) is str and len(s)==16 and all(c in '0123456789abcdef' for c in s)


def checked_cell(row,divisions):
    if (not isinstance(row,list) or len(row)!=5 or row[-1]!=520
            or not _hex(row[3]) or any(type(v) is not int for v in row[:3])
            or max(map(abs,row[:3]))!=divisions//2):
        raise ValueError('候选格点无效')
    return tuple(row[:3]),int(row[3],16)


def prepare(key,body,confirm_planets):
    import worker
    import galaxy
    from systems.emu import STACK,STACK_SIZE
    key=tuple(key)
    if type(body) is not int or not 1<=body<=6:
        raise ValueError('天体编号无效')
    row=worker.generate(key,True)
    if not (row['valid'] and row['inhabited'] and row['hasInterceptor']
            and body<=len(row['planets'])):
        raise ValueError('无法核对目标星球')
    worlds=confirm_planets(key,row,dict(abandoned=False,uncharted=False))
    level=target_level(worlds[body-1],body)
    g=galaxy._instance
    e=g.e
    slot=g.owner+0x2180+(body-1)*0x58
    race=e.ri(g.owner+g.a['info_off']+0x74c)
    if (e.mu.mem_read(slot+0x28,1)!=b'\x01' or e.ri(slot+0x40) not in range(5)
            or race not in (0,1,2) or e.ri(g.owner+0x2e0c)!=race
            or any(e.mu.mem_read(slot+0x4e,2))):
        raise ValueError('无法核对居民和星球尺寸')
    # Match the transient record located by confirm_planets. Read Normal
    # sentinels before the generation arena is reused.
    signature=struct.pack('<QQ',galaxy.pack(key)|(body<<52),e.rq(slot+0x20))
    arena=e.mu.mem_read(g.mark,e.heap-g.mark)
    if arena.count(signature)!=1:
        raise ValueError('天体记录不唯一')
    record=(g.mark+arena.index(signature)+0x1ff)&~255
    properties=bytes(e.mu.mem_read(record+0x34cc,4*24))
    if e.ri(record+0x3528)!=level or e.ri(record+0x34fc)!=3:
        raise ValueError('目标天体属性不符')
    # Only the planet placement pass borrows the system emulator. Restore
    # scratch pointers, the separate RNG and Normal-mode switch afterwards.
    stack=((STACK+STACK_SIZE-0x20000)&~15)-0x700
    saved=[(a,bytes(e.mu.mem_read(a,n))) for a,n in (
        (g.pg,8),(g.pg+0xba4,8),(g.owner+0x522b40,8),(BASE+0x52fc040,4),
        (stack-0x1000,0x1700))]
    context=e.mu.context_save()
    heap=e.heap
    try:
        e.mu.mem_write(stack,bytes(0x700))
        p=_parameters(g,slot,race,level,properties,stack)
    finally:
        e.heap=heap
        for addr,data in saved:
            e.mu.mem_write(addr,data)
        e.mu.context_restore(context)
    p.update(craft=f"{int(row['seed'],16):016x}",wealth=e.ri(g.owner+0x2524))
    _check_params(p)
    return p


def _parameters(g,slot,race,level,properties,stack):
    from unicorn import x86_const as x
    e=g.e
    cpu=e.mu
    def run(a,z,**registers):
        for name,v in registers.items():
            cpu.reg_write(getattr(x,'UC_X86_REG_'+name),v)
        cpu.emu_start(BASE+a,BASE+z,count=100000)
        if cpu.reg_read(x.UC_X86_REG_RIP)!=BASE+z:
            raise ValueError('无法完成星球网格推算')

    building=e.alloc(0x5000,256)
    cpu.mem_write(building,bytes(0x5000))
    rng=g.pg+0xba4
    # Planet seed -> subsystem seeds. The independent building stream
    # starts at stack+0x80. No terrain, water or slope call is made.
    run(0x16cb397,0x16cb4f0,RSP=stack,RBP=stack+0x100,R15=slot,R14=g.pg,RBX=0)
    run(0x16cb68f,0x16cb6c6)
    e.wi(building+0x3b80,e.ri(slot+0x40))
    run(0x163ed90,0x163ee16,RSP=stack,R15=building,RDI=rng,R14=g.pg)
    radius=struct.unpack('<f',cpu.mem_read(stack+0x28,4))[0]
    e.wq(stack+0x148,rng)
    cpu.mem_write(stack+0x158,struct.pack('<f',radius))
    run(0x16416d0,0x1641754,RSP=stack,R12=building)
    # Normal placement spacing is 250, set by 0x16cb6d2.
    cpu.mem_write(building+0x33d4,struct.pack('<f',250.))
    run(0x163ef1c,0x163ef62,R15=building)
    divisions=struct.unpack('<f',cpu.mem_read(building+0x33d8,4))[0]
    if not radius.is_integer() or not divisions.is_integer():
        raise ValueError('星球网格尺寸不符')
    result=dict(radius=int(radius),divisions=int(divisions),
                point=e.ri(building+0x33dc),sector=e.ri(building+0x33e0))

    # Evaluate the actual placement-table row with class-local index 0.
    # The ordinal among unrelated scene models is immaterial here.
    sol=e.rq(BASE+0x6f76958)
    bank=e.load_mbin('metadata/simulation/environment/planetbuildingtable.mbin')
    entry=bank+52*160
    if (e.rq(sol+0x72b6c0)!=g.owner or any(cpu.mem_read(entry+0x40,16))
            or cpu.mem_read(entry+0x94,4)!=bytes((1,0,0,0))
            or e.ri(entry+0x84)!=1 or e.ri(entry+0x88)!=0
            or cpu.mem_read(entry+0x98,1)!=b'\x01'
            or e.ri(entry+0x50+4*level)!=0x3f800000):
        raise ValueError('哨兵建筑类型或密度未通过检查')
    e.wq(g.pg,bank)
    e.wq(g.owner+0x522b40,bank)
    e.wi(building+0x3318,e.ri(slot+0x30))
    e.wi(building+0x331c,e.ri(slot+0x34))
    cpu.mem_write(building+0x352c,properties)
    e.wi(BASE+0x52fc040,2)
    e.wi(stack+0x138,race)
    e.wi(stack+0x140,level)
    e.wi(stack+0x158,52)
    e.wi(stack+0x50,0)
    e.wq(stack+0x150,building)
    e.wq(stack+0x160,int(level in (1,2,3)))
    e.wq(stack+0x70,building+0x33a8)
    table=e.alloc(12000)
    cpu.mem_write(table,bytes(12000))
    e.wq(building+0x33a8,table)
    run(0x1641790,0x1641946,RBX=52,RSP=stack,R12=building,R14=g.pg,
        R11=sol,XMM7=0x3f800000,XMM8=0)
    path=bytes(cpu.mem_read(cpu.reg_read(x.UC_X86_REG_R9),110)).split(b'\0')[0]
    # With no WFC reference both settings branches converge at 0x164197c.
    if (not path.endswith(b'SENTINELCRASHSCENE.SCENE.MBIN')
            or cpu.mem_read(cpu.reg_read(x.UC_X86_REG_RDI),1)!=b'\0'):
        raise ValueError('未找到标准哨兵坠船场景')
    run(0x1641972,0x1641c72)
    placement(cpu.mem_read(table+520*12,120))
    return result


@lru_cache(maxsize=1)
def _engine():
    # Fixed adjacent modules only. No sys.path changes or dependency on the
    # developer checkout. The private helper already verified the image hash.
    import worker
    import pefile
    grid=runpy.run_path(str(Path(__file__).with_name('grid.py')))
    inventory=runpy.run_path(str(Path(__file__).with_name('inventory.py')))
    with pefile.PE(str(worker.exe),fast_load=True) as pe:
        surface=grid['Surface'](pe)
        slots=inventory['Inventory'](pe)
    return surface,slots


def enumerate_cells(params):
    _check_params(params)
    surface,_=_engine()
    return surface.enumerate_cells(params)


def predict(params,cells):
    _check_params(params)
    surface,slots=_engine()
    results=[]
    craft=int(params['craft'],16)
    for row in cells:
        ijk,key=checked_cell(row,params['divisions'])
        lat,lon=surface.site(params,ijk,key)
        rank,initial,final=slots.upgrade(key,params['wealth'],craft)
        results.append(dict(key=row[3],lat=lat,lon=lon,rank=rank,
                            initial=initial,final=final))
    return results
