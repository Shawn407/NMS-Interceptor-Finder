# In-memory adaptation of Shipwright 5b02525ce43e90ac3d16288b0f93e419cf4f4353.
# Copyright (c) 2026 Shikhar Tiwari. MIT, see third_party/NMS-Shipwright/LICENSE.
from .mbin import load_descriptor, ref_to_descriptor

M32 = 0xFFFFFFFF
M64 = (1 << 64) - 1
MWC_MULT = 0x5A76F899

_SC = "models/common/spacecraft/"
ROOTS = {"sentinel": _SC + "sentinelship/sentinelship_proc.descriptor.mbin",
         "living": _SC + "s-class/bioparts/bioship_proc.descriptor.mbin"}


def mix64(v):
    v = (v ^ (v >> 33)) * 0x64DD81482CBD31D7 & M64
    v = (v ^ (v >> 33)) * 0xE36AA5C613612997 & M64
    return v ^ (v >> 33)


class MWC:
    __slots__ = ("s0", "s1")

    def __init__(self, seed):
        lo, hi = seed & M32, (seed >> 32) & M32
        self.s0 = lo or 1   # WARN: lo==0 -> 1, game does this. dont drop it.
        self.s1 = (((lo << 16) | (lo >> 16)) & M32) ^ hi ^ lo

    def next(self):
        t = self.s0 * MWC_MULT + self.s1
        self.s0, self.s1 = t & M32, t >> 32
        return self.s0

    def child_seed(self):
        a = self.next()
        return mix64((self.next() << 32) | a)


def option_weight(opt):
    name = opt["name"]
    if "xRARE" in name:
        return 1
    if "xNEVER" in name:
        return 0
    return 20


def stored_id(part_id):
    """How the game records a chosen part: a trailing 'LOD<digit>' is cut and
    the rest upper-cased (_NOSEB_BASELOD0 -> _NOSEB_BASE)."""
    i = part_id.find("LOD")
    if i >= 0 and len(part_id) - i == 4 and part_id[i + 3].isdigit():
        return part_id[:i].upper()
    return part_id


_SIZES = {}  # id(option) -> options in its subtree incl. itself (trees are cached, ids stable)


def _opt_size(opt, gamedata):
    size = _SIZES.get(id(opt))
    if size is None:
        size = 1 + sum(_list_size(kid, gamedata) for kid in opt["kids"])
        for ref in opt["refs"]:
            path = ref_to_descriptor(ref, gamedata)
            if path:
                size += _list_size(load_descriptor(path, gamedata), gamedata)
        _SIZES[id(opt)] = size
    return size


def _list_size(groups, gamedata):
    return sum(_opt_size(o, gamedata) for g in groups for o in g["opts"])


def _select(groups, seed, out, seen, gamedata, depth=0, trace=None, pos=0, selections=None, prefix=""):
    # pos (trace only): options before this list in full-tree pre-order; nms.center
    # labels each option "<Name>_<1-based pre-order index>".
    rng = MWC(seed)
    for g in groups:
        start = pos
        if trace is not None:
            pos += sum(_opt_size(o, gamedata) for o in g["opts"])
        weights = [option_weight(o) for o in g["opts"]]
        total = sum(weights)
        # WARN: game skips (no RNG step, no recursion) a group w/ nothing to pick OR any
        # opt already chosen elsewhere. the "no RNG step" part is load-bearing, keep it.
        if not total or any(o["id"] in seen for o in g["opts"]):
            continue
        r = (rng.next() * total) >> 32
        for j, (opt, w) in enumerate(zip(g["opts"], weights)):
            if r < w:
                break
            r -= w
        sid = stored_id(opt["id"])
        if sid not in seen:
            seen.add(sid)
            out.append((g["type"], sid))
        child_prefix = ""
        if selections is not None:
            path = prefix + g["type"]
            selections.append({"path": path, "optionId": opt["id"]})
            child_prefix = path + "/" + opt["id"] + "/"
        child_pos = 0
        if trace is not None:
            child_pos = start + sum(_opt_size(o, gamedata) for o in g["opts"][:j]) + 1
            trace.append((depth, g["type"], opt["id"], [o["id"] for o in g["opts"] if o is not opt],
                          f"{opt['name']}_{child_pos}"))
        for kid in opt["kids"]:
            _select(kid, rng.child_seed(), out, seen, gamedata, depth + 1, trace, child_pos, selections, child_prefix)
            if trace is not None:
                child_pos += _list_size(kid, gamedata)
        for ref in opt["refs"]:
            child = rng.child_seed()
            path = ref_to_descriptor(ref, gamedata)
            if path:
                sub = load_descriptor(path, gamedata)
                _select(sub, child, out, seen, gamedata, depth + 1, trace, child_pos, selections, child_prefix)
                if trace is not None:
                    child_pos += _list_size(sub, gamedata)
    return out


def describe(root, seed):
    """Collect both evidence views from one walk of the preloaded descriptor."""
    selections = []
    chosen = _select(root, parse_seed(seed), [], set(), None, selections=selections)
    return dict(parts=[pid for _, pid in chosen], selections=selections, deepCatalogue=True)


def explain(seed, ship="sentinel", gamedata=None):
    """Every pick as (depth, group_type, part_id, [alternatives]); depth = nesting under parent part."""
    trace = []
    _select(load_descriptor(resolve_root(ship, gamedata), gamedata), parse_seed(seed), [], set(),
            gamedata, 0, trace)
    return trace


def parse_seed(seed):
    return (int(seed, 16) if isinstance(seed, str) else int(seed)) & M64


def resolve_root(ship, gamedata=None):
    """Ship alias (see ROOTS), a scene filename, or a descriptor path."""
    if ship.lower() in ROOTS:
        return ROOTS[ship.lower()]
    if ship.lower().endswith(".scene.mbin"):
        path = ref_to_descriptor(ship, gamedata)
        if not path:
            raise ValueError(f"{ship} has no procedural descriptor (fixed model)")
        return path
    return ship


def generate(seed, ship="sentinel", gamedata=None):
    """Parts the game picks for `seed`: [(group_type, part_id), ...] in walk order."""
    root = load_descriptor(resolve_root(ship, gamedata), gamedata)
    return _select(root, parse_seed(seed), [], set(), gamedata)


def part_ids(seed, ship="sentinel", gamedata=None):
    return [pid for _, pid in generate(seed, ship, gamedata)]


def all_parts(ship="sentinel", gamedata=None):
    """{group_type: [part_id, ...]} for every part reachable from the ship root."""
    found = {}

    def rec(groups):
        for g in groups:
            ids = found.setdefault(g["type"], [])
            for o in g["opts"]:
                if o["id"] not in ids:
                    ids.append(o["id"])
                    for kid in o["kids"]:
                        rec(kid)
                    for ref in o["refs"]:
                        path = ref_to_descriptor(ref, gamedata)
                        if path:
                            rec(load_descriptor(path, gamedata))

    rec(load_descriptor(resolve_root(ship, gamedata), gamedata))
    return found
