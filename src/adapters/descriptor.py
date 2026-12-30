"""Bounded byte reader adapted from NMS-Shipwright nms_procgen/mbin.py.
Copyright (c) 2026 Shikhar Tiwari. See third_party/NMS-Shipwright/LICENSE.
No game discovery, file extraction, runtime imports, or directory access.
"""
from struct import unpack_from


def descriptor(data,root_hash,references,empty=()):
    """Decode a reviewed layout. references maps scene IDs to bytes or explicit None."""
    remaining=100000
    stack=set()

    def check(buf,at,n):
        if at<0 or n<0 or at+n>len(buf):
            raise ValueError('描述树长度或偏移越界')

    def group(buf,at,stride):
        nonlocal remaining
        check(buf,at,12)
        offset,n=unpack_from('<qi',buf,at)
        if n<0 or n>remaining:
            raise ValueError('描述树计数越界')
        remaining-=n
        start=at+offset
        if n:
            check(buf,start,stride*n)
        return range(start,start+n*stride,stride)

    def text(buf,at,n):
        check(buf,at,n)
        return bytes(buf[at:at+n]).split(b'\0',1)[0].decode('utf8')

    def read(buf,pos):
        if not isinstance(buf,(bytes,bytearray)) or len(buf)<48 or unpack_from('<I',buf,12)[0]!=root_hash:
            raise ValueError('描述树类型或构建不符')
        key=(id(buf),pos)
        if len(stack)>=64 or key in stack:
            raise ValueError('描述树引用过深或循环')
        stack.add(key)
        roots=[]
        for g in group(buf,pos,32):
            slot=text(buf,g+16,16)
            choices=[]
            for d in group(buf,g,200):
                value=text(buf,d,32)
                children=[]
                refs=[]
                for p in group(buf,d+32,16):
                    delta,kind=unpack_from('<qI',buf,p)
                    if delta:
                        if kind!=root_hash:
                            raise ValueError('未识别的子描述类型')
                        children.extend(read(buf,p+delta))
                for p in group(buf,d+48,16):
                    delta,n=unpack_from('<qi',buf,p)
                    if n==0:
                        continue
                    if n>4096:
                        raise ValueError('引用标识过长')
                    ref=text(buf,p+delta,n)
                    if ref not in references:
                        raise ValueError('缺失描述树引用')
                    refs.append(ref)
                    if references[ref] is not None:
                        children.extend(read(references[ref],32))
                choices.append(dict(optionId=value,name=text(buf,d+68,128) or value,
                                    children=children,refs=refs,empty=(slot,value) in empty))
            roots.append(dict(id=slot,options=choices))
        stack.remove(key)
        return roots

    return dict(roots=read(data,32))
