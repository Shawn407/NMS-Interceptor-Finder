"""Normal, pre-terrain SentinelDistressSignal candidates.

Enumerate six cube faces in single precision. The vectorized part is only
an index into the original CPU routine. Every reported direction, seed,
placement roll and HUD reading must pass an independent native evaluation.
"""
from ctypes import c_float
from math import hypot,isclose,isfinite
import struct

BASE=0x140000000


def bits(v):
    return struct.unpack('<I',struct.pack('<f',v))[0]


def _candidates(params,surface):
    import numpy as np
    u32,u64,f=np.uint32,np.uint64,np.float32
    a,b,j,d,slots=map(f,surface.coefficients)

    def jitter(v):
        # 0x19ca9c7. Bitwise mixing of the single precision input.
        t=v.view(u32)
        t=t^((t^u32(0x3d0000))>>u32(16))
        t=t*u32(9)
        t=(t^(t>>u32(4)))*u32(0x1b873593)
        return ((((t^(t>>u32(15)))&u32(0x7fffff))|u32(0x3f800000)).view(f)-f(1))*j

    def mix(v):
        # 0x19cae26. The perturbed coordinates, not the ideal face indices.
        w=(v.view(u32).astype(u64)<<u64(32))|(v*d).view(u32).astype(u64)
        w=(w^(w>>u64(33)))*u64(0x64dd81482cbd31d7)
        w=(w^(w>>u64(33)))*u64(0xe36aa5c613612997)
        return w^(w>>u64(33))

    def combine(x,y):
        m=u64(0x9ddfea08eb382d69)
        v=(x^y)*m
        v=(v^(v>>u64(47))^x)*m
        return (v^(v>>u64(47)))*m

    def active(keys):
        # 0x12bc6cd initializes per-sector state. The following two draws
        # select the building slot and apply its threshold (0x163b622).
        lo=keys.astype(u32)
        hi=(lo>>u32(16))^(lo<<u32(16))^(keys>>u64(32)).astype(u32)^lo
        mult=u64(0x5a76f899)
        r=(lo+(lo==0)).astype(u64)*mult+hi
        r=r.astype(u32).astype(u64)*mult+(r>>u64(32))
        draw=(r.astype(u32).astype(np.float64)*surface.factor).astype(f)
        indices=np.flatnonzero((draw*slots).astype(u32)==520)
        r=r[indices]
        r=r.astype(u32).astype(u64)*mult+(r>>u64(32))
        chance=(r.astype(u32).astype(np.float64)*surface.factor).astype(f)
        return indices[chance<1]

    h=params['divisions']//2
    t=np.arange(-h,h+1,dtype=f)
    bases=np.asarray(surface.bases,dtype=f).reshape(3,6,3)
    for u,v,n in zip(*bases):
        axis=u+v
        # Bands keep scratch memory bounded, including the largest planets.
        for offset in range(0,len(t),96):
            i,k=np.meshgrid(t,t[offset:offset+96])
            p=i.reshape(-1,1)*u+k.reshape(-1,1)*v+f(h)*n
            x,y,z=p.T
            xx=x+jitter(x+b*y+a*z)*axis[0]
            yy=y+jitter(b*x+a*y+z)*axis[1]
            zz=z+jitter(a*x+y+b*z)*axis[2]
            keys=combine(combine(combine(mix(xx),mix(yy)),mix(zz)),u64(params['sector']))
            for ix in active(keys):
                yield tuple(map(int,p[ix])),int(keys[ix])


class Surface:
    sp=0x400c000
    bp=0x400d000
    bd=0x4013000
    direction=0x4014000
    scratch=0x4015000

    def __init__(self,pe):
        import ctypes
        from unicorn import Uc,UC_ARCH_X86,UC_MODE_64,UC_HOOK_CODE,x86_const
        self.x=x86_const
        self.cpu=cpu=Uc(UC_ARCH_X86,UC_MODE_64)
        if pe.FILE_HEADER.TimeDateStamp!=1796058426 or pe.OPTIONAL_HEADER.ImageBase!=BASE:
            raise ValueError('不支持当前游戏构建')
        self.bases=[struct.unpack('<18f',pe.get_data(q,72))
                    for q in (0x51945e0,0x5194630,0x5194680)]
        self.coefficients=[struct.unpack('<f',pe.get_data(q,4))[0]
                           for q in (0x4c00ed4,0x4c00e68,0x4bfe588,0x4c01278,0x4c01010)]
        self.factor=struct.unpack('<d',pe.get_data(0x4bff3e0,8))[0]
        for start,pages in ((0x12bc000,2),(0x12de000,2),(0x163a000,2),
                            (0x19c000,1),(0x19c9000,3),(0x2df1000,4),
                            (0x349b000,1),(0x4bfe000,13),(0x5194000,1)):
            cpu.mem_map(BASE+start,pages*4096)
            cpu.mem_write(BASE+start,pe.get_data(start,pages*4096))
        cpu.mem_map(BASE+0x5a0d000,4096)
        cpu.mem_map(0x4000000,0x20000)
        # Only these three float operations are needed at external imports.
        runtime=ctypes.CDLL('ucrtbase.dll')
        self.math={}
        for rva,name in ((0x349b290,'floorf'),(0x349b29c,'sqrtf'),(0x349b2c6,'ceilf')):
            op=getattr(runtime,name)
            op.argtypes=[c_float]
            op.restype=c_float
            self.math[BASE+rva]=op
            cpu.hook_add(UC_HOOK_CODE,self._math,begin=BASE+rva,end=BASE+rva)
        for start in (0x19cc60,0x19ccc0,0x19cd00):
            cpu.mem_write(self.sp-8,struct.pack('<Q',0x401ff00))
            self._run(start,0x401ff00-BASE,RSP=self.sp-8)
        axes=[self._vec(BASE+0x5a0d0f0+16*i) for i in range(6)]
        if set(axes)!=set(struct.iter_unpack('<3f',pe.get_data(0x5194680,72))):
            raise ValueError('星球坐标轴初始化失败')

    def _math(self,cpu,addr,size,_):
        x=self.x
        value=cpu.reg_read(x.UC_X86_REG_XMM0)&0xffffffff
        y=self.math[addr](struct.unpack('<f',struct.pack('<I',value))[0])
        cpu.reg_write(x.UC_X86_REG_XMM0,bits(y))
        stack=cpu.reg_read(x.UC_X86_REG_RSP)
        cpu.reg_write(x.UC_X86_REG_RSP,stack+8)
        cpu.reg_write(x.UC_X86_REG_RIP,struct.unpack('<Q',cpu.mem_read(stack,8))[0])

    def _vec(self,addr):
        return struct.unpack('<3f',self.cpu.mem_read(addr,12))

    def _run(self,start,end,**inputs):
        for name,value in inputs.items():
            self.cpu.reg_write(getattr(self.x,'UC_X86_REG_'+name),value)
        self.cpu.emu_start(BASE+start,BASE+end,count=75000)
        if self.cpu.reg_read(self.x.UC_X86_REG_RIP)!=BASE+end:
            raise ValueError('格点核验未完成')

    def _query(self,p,vector):
        cpu=self.cpu
        cpu.mem_write(self.bd+0x38,struct.pack('<fffII',p['radius'],250.,
                      p['divisions'],p['point'],p['sector']))
        cpu.mem_write(self.direction,struct.pack('<4f',*vector,1))
        self._run(0x12bc617,0x12bc674,RSP=self.sp,RBP=self.bp,RDI=0,RBX=self.bd,
                  RSI=self.direction,XMM9=bits(p['radius']))
        center=self._vec(self.sp+0x60)
        if not isclose(hypot(*center),p['radius'],rel_tol=1e-6):
            raise ValueError('球面向量长度不符')
        return self.cpu.reg_read(self.x.UC_X86_REG_R12),center

    def _project(self,p,ijk):
        scale=p['radius']/hypot(*ijk)
        return self._query(p,tuple(v*scale for v in ijk))

    def enumerate_cells(self,p):
        result=[]
        seen=set()
        for ijk,key in _candidates(p,self):
            # Equally valid face indices at a cube seam can resolve to a
            # different perturbed cell. Keep the native winner only.
            if sum(abs(i)==p['divisions']//2 for i in ijk)>1:
                if self._project(p,ijk)[0]!=key:
                    continue
            if key not in seen:
                seen.add(key)
                result.append([*ijk,f'{key:016x}',520])
        return result

    def site(self,p,ijk,key):
        actual,center=self._project(p,ijk)
        if not key or actual!=key or self._query(p,center)!=(key,center):
            raise ValueError('候选位置与原生网格不符')
        # Original normal-sector PRNG and slot lookup. Class 52 has one
        # enabled entry with probability 1, as verified in the placement pass.
        cpu,x=self.cpu,self.x
        self._run(0x12bc6cd,0x12bc73e)
        self._run(0x12bcc9f,0x163b681)
        chance=c_float(cpu.reg_read(x.UC_X86_REG_R8D)*self.factor).value
        if cpu.reg_read(x.UC_X86_REG_EAX)!=520 or not chance<1:
            raise ValueError('原生建筑类型与预筛不符')
        # Isolated single-site branch. No cluster layout, so no offset from
        # its own center. Follow the transfer to the instance's +0xA0 seed
        # conditional on eventual terrain acceptance. Never approve terrain.
        self._run(0x163b7e4,0x163b814)
        self._run(0x163b818,0x163b82a)
        if self._vec(self.bp+0x2c0)!=center:
            raise ValueError('主建筑中心位置不符')
        self._run(0x12bd22a,0x12bd248,RBP=self.bp,RDI=0,R15=self.scratch,RDX=self.bp+0x170)
        self._run(0x163a177,0x163a19d,R10=self.scratch,R8=0,R9=self.scratch+256,RSP=self.sp)
        if struct.unpack('<QB',cpu.mem_read(self.scratch+256+0xa0,9))!=(key,1):
            raise ValueError('现场种子未通过检查')
        # HUD: relative direction, latitude first, longitude second.
        vec=int.from_bytes(struct.pack('<4f',*center,0),'little')
        self._run(0x12dece2,0x12df2f8,RSP=self.sp,XMM3=vec,XMM6=bits(1.))
        lat,lon=[struct.unpack('<f',struct.pack('<I',cpu.reg_read(r)&0xffffffff))[0]
                 for r in (x.UC_X86_REG_XMM2,x.UC_X86_REG_XMM1)]
        if not (isfinite(lat) and isfinite(lon) and abs(lat)<=90 and abs(lon)<=180):
            raise ValueError('经纬度超出范围')
        return lat,lon
