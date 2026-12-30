# Adapted locally from S-T-0-7/NMS-Shipwright 5b02525ce43e90ac3d16288b0f93e419cf4f4353.
# Copyright (c) 2026 Shikhar Tiwari. MIT license, see third_party/NMS-Shipwright/LICENSE.
from __future__ import annotations

from .emu import APP, Emu

OWNER_SIZE = 0x530000  # the solar-system object; the offsets inside it come from exeaddr
NORMAL = 2                 # sentinel preset used for dissonance (0 none, 1 low, 2 normal, 3 high)

BIOMES = ["Lush", "Toxic", "Scorched", "Radioactive", "Frozen", "Barren", "Dead", "Exotic", "Red", "Green",
          "Blue", "Test", "Swamp", "Lava", "Waterworld", "Gas giant"]
SENTINEL_LEVELS = ["none", "low", "aggressive", "corrupted"]
RACES = {0: "Gek", 1: "Vy'keen", 2: "Korvax", 3: "Robots", 4: "Atlas", 5: "Diplomats", 6: "Exotics", 7: "none", 8: "Autophage"}


class SystemGen:
    def __init__(self):
        self.e = e = Emu()
        self.a = a = e.addr  # found per game build (exeaddr)
        for k in ("skip_a", "skip_b", "palette_table"):
            e.patch_return(a[k])
        meta = "metadata/simulation/solarsystem/biomes/"
        self.biome_list = e.load_mbin(meta + "biomelistperstartype.mbin")
        self.biome_files = e.load_mbin(meta + "biomefilenames.mbin")
        self.weather = e.alloc(0x2000)
        blank = e.alloc(0x1000)
        self.biome_arr = e.alloc(8 * 64)   # stand-in per-biome file lists (only feed cosmetic fields)
        for k in range(64):
            e.wq(self.biome_arr + 8 * k, blank)
        self.owner = e.alloc(OWNER_SIZE, 0x1000)
        self.gen, self.pg = self.owner + a["gen_off"], self.owner + a["pg_off"]
        e.wq(APP + a["owner_slot"], self.owner)          # the game's current solar system == generator owner
        e.wi(a["planet_flag"], 1)
        self.seed = e.alloc(16)
        self.ctx = e.alloc(0x20)
        self.lst = e.alloc(0x40)
        e.wq(self.lst, e.alloc(0x4000))
        e.wi(self.lst + 8, 1)
        self.mark = e.heap

    def _reset(self):
        e, o, pg = self.e, self.owner, self.pg
        e.heap = self.mark
        e.mu.mem_write(o, bytes(0x3000))
        e.mu.mem_write(o + 0x520000, bytes(0x10000))
        for i in range(32):                        # stand-in sky/weather lists the system generator indexes
            e.wq(self.gen + 0x6C0 + 8 * i, self.lst)
        e.wq(pg + 0x50, self.weather)              # planet generator tables
        e.wq(pg + 0x70, self.biome_files)
        e.wq(pg + 0x80, self.biome_list)
        for b in range(18):
            e.wq(pg + (b + 9) * 16, self.biome_arr)
            e.wi(pg + (b + 9) * 16 + 8, 64)

    def system(self, ua: int, planets: bool) -> dict:
        self._reset()
        self.e.sizes.clear()
        e, info = self.e, self.owner + self.a["info_off"]
        e.call(self.a["info"], info, ua)
        if e.ri(info) == -1:
            return dict(valid=False, inhabited=False, hasInterceptor=False, seed=None, planets=[])
        race = e.ri(info + 0x74C)
        if race not in RACES:
            raise RuntimeError(f"Unknown system race {race}")
        flag = e.mu.mem_read(info + 0x754, 1)[0]
        e, o = self.e, self.owner
        e.wq(self.seed, ua)
        e.mu.mem_write(self.seed + 8, b"\x01")
        e.wq(self.ctx, o)
        e.wq(self.ctx + 8, o)
        e.wq(self.ctx + 0x10, o + 0x25E0)
        e.call(self.a["gen"], self.gen, self.seed, info, self.ctx, until=self.a["stop"])
        seed = e.rq(o + 0x2490)
        usable = e.mu.mem_read(o + 0x2498, 1)[0]
        if usable not in (0, 1):
            raise RuntimeError("Unexpected SentinelCrashSiteShipSeed validity flag")
        return dict(valid=True, inhabited=race != 7, hasInterceptor=bool(usable and not flag),
                    seed=f"0x{seed:016X}" if usable else None,
                    planets=self._planets(ua) if planets else [])

    def _planets(self, ua: int) -> list[dict]:
        e, o = self.e, self.owner
        rows = []
        count = e.ri(o + 0x2544) + e.ri(o + 0x2548)
        if not 1 <= count <= 8:
            raise RuntimeError(f"Invalid planet count: {count}")
        for i in range(count):
            base = o + 0x21A0 + 0x58 * i
            seed, biome, flag = e.rq(base), e.ri(base + 0x10), e.ri(base + 0x18)
            inp = e.alloc(0x100)
            e.wq(inp, ua | (i + 1) << 52)
            e.wq(inp + 8, seed)
            e.wq(inp + 0x10, biome | flag << 16)
            e.wi(inp + 0x30, 2)
            out = e.alloc(0x4000, 0x100)
            e.call(self.a["planet_info"], self.pg, out, inp, until=self.a["stop_planet"])
            level = e.ri(out + 0x34CC + 24 * NORMAL)
            if not (0 <= level < len(SENTINEL_LEVELS) and 0 <= biome < len(BIOMES)):
                raise RuntimeError(f"Unexpected planet metadata: {biome}/{level}")
            rows.append(dict(index=i + 1, biome=BIOMES[biome], dissonant=level == 3))
        return rows
