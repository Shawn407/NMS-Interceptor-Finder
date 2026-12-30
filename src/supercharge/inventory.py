"""Pinned inventory and ship class paths, private helper only.

Class 52 uses the building instance seed at +0xA0. The initial inventory
uses the same seed. Each subsequent upgrade keeps the existing TechBonus
entries and supplies the natural ship resource seed for the new entry.
"""
import struct


def read_bonus(raw,count,inherited):
    """Convert zero-based (column,row) to one-based (row,column)."""
    if not 1<=count<=4 or len(raw)!=count*12:
        raise ValueError('增压格数量不符')
    slots=[]
    for col,row,kind in struct.iter_unpack('<iii',raw):
        cell=[row+1,col+1]
        if kind!=4 or col not in range(10) or row not in range(3) or cell in slots:
            raise ValueError('科技栏增压格坐标无效')
        slots.append(cell)
    if slots[:len(inherited)]!=inherited:
        raise ValueError('升级前后的增压格未能对应')
    return slots


class Inventory:
    # Small isolated memory image. No aliasing with the search emulator.
    inv=0x200000
    pool=0x202000
    seed=0x204000
    game=0x206000
    table=0x208000
    stack=0x218008
    end=0x21c000
    owner=0x224000
    base=0x140000000

    def __init__(self,pe):
        import banks
        from unicorn import Uc,UC_ARCH_X86,UC_MODE_64,x86_const
        self.x=x86_const
        self.m=m=Uc(UC_ARCH_X86,UC_MODE_64)
        table=banks.read('metadata/reality/tables/inventorytable.mbin')[32:32+0x1ac0]
        if (struct.unpack_from('<4i',table,0x5e0+84*4+0x30)!=(9,2,0,4)
                or struct.unpack('<i',pe.get_data(0x4b367e0+5*4,4))[0]!=4):
            raise ValueError('科技栏配置与本机构建不符')
        m.mem_map(self.inv,0x30000)
        m.mem_map(self.game+0x72b000,4096)
        m.mem_map(self.base+0x6f76000,4096)
        m.mem_write(self.table,table)
        for addr,value in [(self.game+0x218,self.table),(self.game+0x72b6c0,self.owner),
                           (self.base+0x6f76958,self.game)]:
            m.mem_write(addr,struct.pack('<Q',value))
        for page in (0x4dd000,0x4df000,0x4e0000,0x4f5000,0x1a67000,
                     0x4b36000,0x4bfe000,0x4bff000):
            m.mem_map(self.base+page,4096)
            m.mem_write(self.base+page,pe.get_data(page,4096))
        m.mem_write(self.stack,struct.pack('<Q',self.end))

    def _run(self,rva):
        self.m.emu_start(self.base+rva,self.end,count=20000)
        if self.m.reg_read(self.x.UC_X86_REG_RIP)!=self.end:
            raise ValueError('库存计算未完成')

    def _class(self,wealth):
        # The valid 64-bit seed branch at 0x4dd9ca completely initializes
        # the two state words and samples ClassProbabilityData for wealth.
        m,x=self.m,self.x
        m.mem_write(self.owner+0x2524,struct.pack('<I',wealth))
        m.reg_write(x.UC_X86_REG_RSP,self.stack-0x28)
        m.reg_write(x.UC_X86_REG_RDI,self.inv)
        m.reg_write(x.UC_X86_REG_RBX,self.seed)
        self._run(0x4dd9ca)
        rank=struct.unpack('<I',m.mem_read(self.inv+0x100,4))[0]
        if rank>3:
            raise ValueError('初始等级无效')
        return rank

    def _bonus(self,rank,inherited):
        m,x=self.m,self.x
        m.mem_write(self.inv,bytes(0x248))
        m.mem_write(self.inv+0x100,struct.pack('<I',rank))
        m.mem_write(self.inv+0xc0,struct.pack('<IIQ',8,len(inherited),self.pool))
        # The pool retains the previous level's slots in native order.
        m.reg_write(x.UC_X86_REG_RSP,self.stack)
        m.reg_write(x.UC_X86_REG_RCX,self.inv)
        m.reg_write(x.UC_X86_REG_RDX,5)
        m.reg_write(x.UC_X86_REG_R8,self.seed)
        self._run(0x4dff60)
        count=struct.unpack('<I',m.mem_read(self.inv+0xc4,4))[0]
        if count!=rank+1:
            raise ValueError('科技栏数量与飞船等级不符')
        return read_bonus(m.mem_read(self.pool,count*12),count,inherited)

    def upgrade(self,key,wealth,craft):
        self.m.mem_write(self.seed,struct.pack('<QQ',key,1))
        rank=self._class(wealth)
        initial=slots=self._bonus(rank,[])
        self.m.mem_write(self.seed,struct.pack('<QQ',craft,1))
        for next_rank in range(rank+1,4):
            slots=self._bonus(next_rank,slots)
        return 'CBAS'[rank],initial,slots
