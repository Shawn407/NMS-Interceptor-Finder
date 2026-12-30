"""Euclid v1. One region permutation is shared by all scopes of a project."""
from bisect import bisect_right
from itertools import product
from math import gcd, prod


LOW = (-2048, -128, -2048)
HIGH = (2048, 128, 2048)  # Exclusive
NX, NY, NZ = 1366, 86, 1366
BLOCKS = NX * NY * NZ
COUNT = 767
TOTAL = 4096 * 256 * 4096 * COUNT


def budget(search):
    size = search.get('batchSize', 10_000)
    if type(size) is not int or size <= 0:
        raise ValueError('批次大小必须是正整数')
    mode = search['mode']
    if mode not in ('single', 'ten', 'continuous'):
        raise ValueError('抽取方式无效')
    return {'single': size, 'ten': size * 10, 'continuous': None}[mode]


def _mix(n):
    # Fixed integer mixing; independent of interpreter, Python hash seed and filters.
    mask = 0xffffffffffffffff
    n = (n + 0x9e3779b97f4a7c15) & mask
    n = ((n ^ (n >> 30)) * 0xbf58476d1ce4e5b9) & mask
    n = ((n ^ (n >> 27)) * 0x94d049bb133111eb) & mask
    return n ^ (n >> 31)


def _sequence(seed, count):
    a = _mix(seed)
    step = _mix(a) % count
    while gcd(count, step) != 1:
        step += 1
    return a % count, step


def _region(cell):
    x, y, z = cell
    return ((x + 2048) * 256 + y + 128) * 4096 + z + 2048


def _block(cell):
    x, y, z = cell
    return (((x + 2048)//3 * NY + (y + 128)//3) * NZ + (z + 2048)//3)


def _axes(block):
    xy, z = divmod(block, NZ)
    x, y = divmod(xy, NY)
    return tuple(range(lo + 3*i, min(lo + 3*i + 3, hi))
                 for i, lo, hi in zip((x, y, z), LOW, HIGH))


def _bounds(scope):
    if scope.get('kind') == 'randomCenter' and scope.get('radius') == 1:
        return None
    r = scope.get('radius')
    c = scope.get('center')
    if (scope.get('kind') != 'manualCenter' or type(r) is not int or r < 0
            or not isinstance(c, (list, tuple)) or len(c) != 3
            or any(type(v) is not int or not lo <= v < hi for v, lo, hi in zip(c, LOW, HIGH))):
        raise ValueError('搜索范围超出欧几里得边界')
    return tuple(range(max(v-r, lo), min(v+r+1, hi)) for v, lo, hi in zip(c, LOW, HIGH))


class Sampler:
    """keys() only issues work. The caller settles one continuous prefix in order."""

    def __init__(self, seed, progress=None):
        if type(seed) is not int:
            raise ValueError('项目种子必须为整数')
        self.seed = seed
        self.offset, self.step = _sequence(seed, BLOCKS)
        self.inverse = pow(self.step, -1, BLOCKS)
        self.prefix = self.count = 0
        self.ranges = []  # Disjoint half-open intervals of completed block ranks.
        self.cells = {}
        self._last = None
        if progress is not None:
            if (progress.get('seed') != seed or progress.get('galaxy') != 0
                    or progress.get('algorithm') != 1 or progress.get('domain') != 1):
                raise ValueError('项目种子、银河、地址域或算法不兼容，请另建项目')
            self.prefix = progress['prefix']
            self.count = progress['count']
            if not 0 <= self.prefix <= BLOCKS or not 0 <= self.count <= TOTAL:
                raise ValueError('项目进度无效')
            end = self.prefix
            for a, b in progress['ranges']:
                if not end < a < b <= BLOCKS:
                    raise ValueError('已完成区间无效')
                self.ranges.append((a, b))
                end = b
            for x, y, z, n in progress['cells']:
                cell = (x, y, z)
                if (not 1 <= n <= COUNT or cell in self.cells or self._done(self._rank(cell))
                        or not all(lo <= v < hi for v, lo, hi in zip(cell, LOW, HIGH))):
                    raise ValueError('区域进度无效')
                self.cells[cell] = n

    def dump(self):
        return dict(seed=self.seed, galaxy=0, algorithm=1, domain=1,
                    prefix=self.prefix, count=self.count, ranges=[list(r) for r in self.ranges],
                    cells=[[*c, n] for c, n in self.cells.items()])

    def _rank(self, cell):
        return ((_block(cell) - self.offset) * self.inverse) % BLOCKS

    def _number(self, rank):
        return (self.offset + rank * self.step) % BLOCKS

    def _done(self, rank):
        if rank < self.prefix:
            return True
        i = bisect_right(self.ranges, (rank, BLOCKS)) - 1
        return i >= 0 and rank < self.ranges[i][1]

    def _fold(self, cell):
        cells = list(product(*_axes(_block(cell))))
        if not all(self.cells.get(c) == COUNT for c in cells):
            return
        for c in cells:
            del self.cells[c]
        a = self._rank(cell)
        b = a + 1
        i = bisect_right(self.ranges, (a, BLOCKS))
        if i < len(self.ranges) and self.ranges[i][0] == b:
            b = self.ranges.pop(i)[1]
        if i and self.ranges[i - 1][1] == a:
            i -= 1
            a = self.ranges.pop(i)[0]
        if a == self.prefix:
            self.prefix = b
        else:
            self.ranges.insert(i, (a, b))

    def _open(self, axes):
        if axes is not None:
            for cell in product(*axes):
                if not self._done(self._rank(cell)):
                    yield cell
            return
        rank = self.prefix
        while rank < BLOCKS:
            rank = max(rank, self.prefix)
            if rank == BLOCKS:
                return
            i = bisect_right(self.ranges, (rank, BLOCKS)) - 1
            if i >= 0 and rank < self.ranges[i][1]:
                rank = self.ranges[i][1]
                continue
            for cell in product(*_axes(self._number(rank))):
                # A manually finished tail disappears from cells when the
                # preceding cell completes the whole block mid-iteration.
                if rank < self.prefix:
                    break
                yield cell
            rank += 1

    def keys(self, scope):
        for cell in self._open(_bounds(scope)):
            start, step = _sequence(self.seed ^ _region(cell), COUNT)
            for i in range(self.cells.get(cell, 0), COUNT):
                yield (*cell, 1 + (start + i * step) % COUNT)

    def settle(self, key):
        cell = key[:3]
        if cell != self._last:
            if (self._done(self._rank(cell))
                    or not all(lo <= v < hi for v, lo, hi in zip(cell, LOW, HIGH))):
                raise ValueError('地址已完成或越界')
            self._start, self._step = _sequence(self.seed ^ _region(cell), COUNT)
            self._last = cell
        n = self.cells.get(cell, 0)
        if n == COUNT or key[3] != 1 + (self._start + n*self._step) % COUNT:
            raise ValueError('区域地址未按顺序结算')
        self.cells[cell] = n + 1
        self.count += 1
        if n + 1 == COUNT:
            self._last = None
            self._fold(cell)

    def remaining(self, scope):
        axes = _bounds(scope)
        if axes is None:
            return TOTAL - self.count
        size = prod(map(len, axes)) * COUNT
        if size == TOTAL:
            return TOTAL - self.count
        # Choose the smaller side: requested cells vs completed blocks + sparse marks.
        if size <= self.count:
            return sum(COUNT - self.cells.get(c, 0) for c in self._open(axes))
        for c, n in self.cells.items():
            if all(v in axis for v, axis in zip(c, axes)):
                size -= n
        for a, b in [(0, self.prefix), *self.ranges]:
            for rank in range(a, b):
                block_axes = _axes(self._number(rank))
                size -= COUNT * prod(max(0, min(p.stop, q.stop)-max(p.start, q.start))
                                     for p, q in zip(axes, block_axes))
        return size
