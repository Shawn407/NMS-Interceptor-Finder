# In-memory adaptation of Shipwright 5b02525ce43e90ac3d16288b0f93e419cf4f4353.
# Copyright (c) 2026 Shikhar Tiwari. MIT, see third_party/NMS-Shipwright/LICENSE.
import struct
from banks import read,exists,norm

class GameFileError(RuntimeError):
    pass

def i32(b, o):
    return struct.unpack_from("<i", b, o)[0]


def f32(b, o):
    return struct.unpack_from("<f", b, o)[0]


def cstr(b, o, n):
    return b[o:o + n].split(b"\0", 1)[0].decode("ascii", "replace")


def array(b, o):
    """MBIN list/string header at o -> (absolute data offset, count)."""
    off, n = struct.unpack_from("<qi", b, o)
    return o + off, n


def vstr(b, o, encoding="ascii"):
    start, n = array(b, o)
    return b[start:start + n].split(b"\0", 1)[0].decode(encoding, "replace") if n else ""
