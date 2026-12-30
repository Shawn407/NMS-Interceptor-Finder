"""Offsets for one SHA-256-verified installation. Reject any other image.

The global-registration lookup and return format are adapted from
NMS Shipwright 5b02525ce43e90ac3d16288b0f93e419cf4f4353, nms_procgen/exeaddr.py.
Copyright (c) 2026 Shikhar Tiwari. MIT license, see third_party/NMS-Shipwright/LICENSE.
Only relative offsets are recorded. Global objects are resolved locally.
"""
from collections import Counter, defaultdict
from hashlib import sha256
from struct import unpack_from

from banks import names as entries


from installation import IMAGE as IMAGE_SHA256
_IMAGE_BASE = 0x140000000
_RVAS = {
    "gen": 0x1686180, "info": 0x135C2F0, "planet_sentinels": 0x16D1B30,
    "skip_a": 0x168C730, "skip_b": 0x168C5D0, "palette_table": 0x63F2C0,
    "planet_info": 0x16E39F0, "stop": 0x16877D8, "stop_planet": 0x16D2368,
    "app_ptr": 0x6F76958, "planet_flag": 0x6F76998,
}
_FIELDS = {
    "owner_slot": 0x72B6C0, "pg_off": 0x522B40,
    "info_off": 0x26C0, "gen_off": 0x523750,
}


class AddressError(RuntimeError):
    """The local executable or global configuration is not supported."""


def _registrations(data, pe):
    """Find named global instances via RIP-relative Win64 argument loads."""
    sections = {s.Name.rstrip(b"\0"): s for s in pe.sections}
    try:
        text, ro, rw = (sections[k] for k in (b".text", b".rdata", b".data"))
    except KeyError:
        raise AddressError("游戏程序区段不完整") from None
    names = sorted(p.split(".")[0] for p in entries()
                   if p.endswith(".global.mbin") and "/" not in p)
    if (len(names) != 30 or len(set(names)) != 30
            or not {"gcsolargenerationglobals", "gcgalaxyglobals"}.issubset(names)):
        raise AddressError("本机全局配置与支持的游戏版本不一致")

    raw = ro.PointerToRawData
    strings = data[raw:raw + ro.SizeOfRawData].lower()
    locations = {}
    for name in names:
        label = b"\0" + name.encode("ascii") + b"\0"
        pos = strings.find(label)
        while pos >= 0:
            locations[ro.VirtualAddress + pos + 1] = name
            pos = strings.find(label, pos + 1)

    # Decode standard x86-64 LEA operands. Keep only RIP-relative references
    # to the two argument registers used by this registration convention.
    start = text.PointerToRawData
    end = start + text.SizeOfRawData
    delta = text.VirtualAddress - start
    writable = range(rw.VirtualAddress, rw.VirtualAddress + rw.Misc_VirtualSize)
    uses = defaultdict(list)
    objects = {}
    lea = bytes([0x8D])
    pos = data.find(lea, start + 1, end - 5)
    while pos >= 0:
        modrm = data[pos + 1]
        reg = (modrm >> 3) & 7
        if data[pos - 1] == 0x48 and modrm & 0xC7 == 5 and reg in (1, 2):
            target = delta + pos + 6 + unpack_from("<i", data, pos + 2)[0]
            if reg == 1 and target in writable:
                objects[pos] = _IMAGE_BASE + target
            elif reg == 2 and target in locations:
                uses[locations[target]].append(pos)
        pos = data.find(lea, pos + 1, end - 5)

    candidates = {}
    for name in names:
        addresses = set()
        for use in uses[name]:
            if 0xE8 in data[use - 1:use + 39]:
                addresses.update(objects[p] for p in range(use - 40, use + 33)
                                 if p in objects)
        candidates[name] = addresses
    frequency = Counter(va for group in candidates.values() for va in group)
    result = {}
    for name, group in candidates.items():
        unique = [va for va in group if frequency[va] <= 2]
        if len(unique) != 1:
            raise AddressError("无法唯一确认本机全局配置")
        result[name] = unique[0]
    return result


def resolve(data, pe):
    if sha256(data).hexdigest() != IMAGE_SHA256 or pe.OPTIONAL_HEADER.ImageBase != _IMAGE_BASE:
        raise AddressError("游戏程序版本不受支持，已停止读取")
    result = {name: _IMAGE_BASE + value for name, value in _RVAS.items()}
    result.update(_FIELDS)
    result["globals"] = _registrations(data, pe)
    # Preserve Shipwright's advisory about how this build's field was located.
    result["drift"] = {"pg_off": "read from what adds it to the generator owner, not its own instruction"}
    return result
