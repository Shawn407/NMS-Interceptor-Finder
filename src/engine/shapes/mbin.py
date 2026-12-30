# In-memory adaptation of Shipwright 5b02525ce43e90ac3d16288b0f93e419cf4f4353.
# Copyright (c) 2026 Shikhar Tiwari. MIT, see third_party/NMS-Shipwright/LICENSE.
import struct, functools
from . import gamefiles

def _i64(b, p): return struct.unpack_from("<q", b, p)[0]
def _i32(b, p): return struct.unpack_from("<i", b, p)[0]
def _u32(b, p): return struct.unpack_from("<I", b, p)[0]
def _cstr(b, p, n): return b[p:p + n].split(b"\0", 1)[0].decode("ascii", "replace")


def _model_list(b, pos, root_hash):
    """cTkModelDescriptorList at pos -> [{"type", "opts": [{"id", "name", "refs", "kids"}]}]."""
    off, cnt = _i64(b, pos), _i32(b, pos + 8)
    groups = []
    for i in range(cnt):
        g = pos + off + i * 0x20                      # cTkResourceDescriptorList
        doff, dcnt = _i64(b, g), _i32(b, g + 8)
        opts = []
        for j in range(dcnt):
            d = g + doff + j * 0xC8                   # cTkResourceDescriptorData
            roff, rcnt = _i64(b, d + 0x30), _i32(b, d + 0x38)
            refs = []
            for k in range(rcnt):
                vp = d + 0x30 + roff + k * 0x10
                so, sl = _i64(b, vp), _i32(b, vp + 8)
                refs.append(b[vp + so:vp + so + sl].split(b"\0", 1)[0].decode() if sl else "")
            coff, ccnt = _i64(b, d + 0x20), _i32(b, d + 0x28)
            kids = []
            for c in range(ccnt):
                e = d + 0x20 + coff + c * 0x10
                toff, name_hash = _i64(b, e), _u32(b, e + 8)
                if toff and name_hash == root_hash:   # only nested cTkModelDescriptorLists
                    kids.append(_model_list(b, e + toff, root_hash))
            opts.append({"id": _cstr(b, d, 0x20), "name": _cstr(b, d + 0x44, 0x80),
                         "refs": refs, "kids": kids})
        groups.append({"type": _cstr(b, g + 0x10, 0x10), "opts": opts})
    return groups


@functools.lru_cache(maxsize=None)
def ref_to_descriptor(ref,gamedata=None):
    path=gamefiles.norm(ref)
    if not path.endswith(".scene.mbin"):
        return None
    descriptor=path.removesuffix(".scene.mbin")+".descriptor.mbin"
    return descriptor if gamefiles.exists(descriptor) else None

@functools.lru_cache(maxsize=None)
def load_descriptor(path,gamedata=None):
    b=gamefiles.read(path)
    return _model_list(b,0x20,_u32(b,12))
