"""In-memory scope and storage checks. No game, save, database or project I/O."""

import json
import math
import random
from itertools import product
from pathlib import Path


def _cells(bounds, center, r):
    axes = [range(max(lo, c - r), min(hi, c + r) + 1)
            for (lo, hi), c in zip(bounds, center)]
    return list(product(*axes))


def _block_sample(bounds, options):
    # A tiny stand-in for the galaxy. Include a clipped block at the far corner.
    r = options["radius"]
    side = 2 * r + 1
    x, y, z = (lo + r for lo, _ in bounds)
    centers = [(x + i * side, y, z) for i in range(options["sampleBlocks"] - 1)]
    centers.append(tuple(lo + ((hi - lo) // side) * side + r for lo, hi in bounds))
    blocks = [_cells(bounds, c, r) for c in centers]
    random.Random(options["seed"]).shuffle(blocks)
    flat = [cell for block in blocks for cell in block]
    assert len(set(flat)) == len(flat) and min(map(len, blocks)) < side ** 3
    return blocks


class _ToyProgress:
    """The only mutable search state is a block prefix and sparse cell counts."""

    def __init__(self, count, blocks, snapshot=None):
        self.count = count
        self.blocks = blocks
        self.prefix, self.marks = 0, {}
        if snapshot:
            self.prefix, pairs = json.loads(snapshot)
            self.marks = {tuple(cell): k for cell, k in pairs}

    def snapshot(self):
        return json.dumps([self.prefix, list(self.marks.items())], separators=(",", ":")).encode()

    def draw(self, limit, scope=None):
        # Keep the example simple: finish one cell at a time in a fixed permutation.
        left = limit
        done = set() if scope is None else {
            cell for block in self.blocks[:self.prefix] for cell in block
        }
        while scope is not None or self.prefix < len(self.blocks):
            cells = self.blocks[self.prefix] if scope is None else scope
            for cell in cells:
                if cell in done:
                    continue
                start = self.marks.get(cell, 0)
                stop = min(self.count, start + left)
                x, y, z = cell
                offset = (x * 31 + y * 13 + z) % self.count
                for i in range(start, stop):
                    self.marks[cell] = i + 1
                    left -= 1
                    yield cell, 1 + (offset + 17 * i) % self.count
                if not left:
                    break
            if scope is not None:
                return
            if all(self.marks.get(c) == self.count for c in cells):
                for c in cells:
                    del self.marks[c]
                self.prefix += 1
            if not left:
                return


def check():
    """Check the synthetic contract, returning summary counters on success."""
    path = Path(__file__).parent / "fixtures" / "scope-storage.json"
    data = json.loads(path.read_bytes())
    cfg, bounds, count = data["randomCenters"], data["axisBounds"], data["indicesPerRegion"]
    assert math.gcd(17, count) == 1
    blocks = _block_sample(bounds, cfg)

    def fresh(snapshot=None):
        # On restart the block order must be recoverable from the fixed seed.
        return _ToyProgress(count, _block_sample(bounds, cfg), snapshot)

    summary = {}
    for case in data["scenarios"]:
        progress = fresh()
        observed = set()  # Test oracle only. Never provided to the progress model.
        touched = set()
        for step in case["steps"]:
            if step == "drop-memory":
                saved = progress.snapshot()
                del progress
                continue
            if step == "restart":
                progress = fresh(saved)
                continue
            scope, budget, expected = step
            cells = _cells(bounds, **data["scopes"][scope])
            touched.update(cells)
            before = len(observed)
            for address in progress.draw(budget if budget is not None else count * len(cells), cells):
                assert address not in observed and 1 <= address[1] <= count, case["id"]
                observed.add(address)
            assert expected is None or len(observed) - before == expected, case["id"]
        assert len(observed) == case["unique"] == len(touched) * count
        summary[case["id"]] = len(observed)

    batch, total = cfg["batchSize"], cfg["tenDraws"]
    ten = list(fresh().draw(total))
    singles = fresh()
    assert len(ten) == len(set(ten)) == total == 10 * batch
    for i in range(10):
        assert list(singles.draw(batch)) == ten[i * batch:(i + 1) * batch]
        singles = fresh(singles.snapshot())
    summary["ten-draws"] = total

    # Search part of a later cell by hand. After restart an automatic draw
    # must skip exactly that slice, fold the first block and start the next.
    progress = fresh()
    middle = len(blocks[0]) // 2
    selected = [blocks[0][middle]]
    start, partial = middle * count, count // 2
    boundary = len(blocks[0]) * count
    assert list(progress.draw(partial, selected)) == ten[start:start + partial]
    progress = fresh(progress.snapshot())
    expected = ten[:start] + ten[start + partial:boundary + partial]
    assert list(progress.draw(boundary)) == expected
    assert progress.prefix == 1

    # Revisit the folded cell, finish the new cell manually and switch back.
    progress = fresh(progress.snapshot())
    assert not list(progress.draw(count, selected))
    rest = progress.draw(count, [blocks[1][0]])
    assert list(rest) == ten[boundary + partial:boundary + count]
    progress = fresh(progress.snapshot())
    assert list(progress.draw(count)) == ten[boundary + count:boundary + 2 * count]
    summary["mixed-scope-resume"] = boundary + 2 * count

    # Interrupted iterator models the user stopping mid-batch or a first-hit stop.
    for label in ("continuousStopAt", "optionalFirstHitAt"):
        progress = fresh()
        for index, item in enumerate(progress.draw(total), 1):
            assert item == ten[index - 1]
            if index == cfg[label]:
                break
        assert index == cfg[label]
        assert list(fresh(progress.snapshot()).draw(total - index)) == ten[index:]
        summary[label] = index
    del ten

    # No per-address oracle for the million-address case. Count the stream once.
    progress = fresh()
    scanned = sum(1 for _ in progress.draw(cfg["zeroHitCount"]))
    completed = count * sum(map(len, blocks[:progress.prefix]))
    assert completed + sum(progress.marks.values()) == scanned == cfg["zeroHitCount"]
    assert progress.prefix > 0 and len(progress.marks) <= cfg["maxOpenCells"]
    assert len(progress.snapshot()) <= cfg["maxProgressBytes"]
    assert not list(progress.draw(batch, blocks[0]))  # Moving back into a folded block
    summary.update(zero_hits_scanned=scanned, folded_blocks=progress.prefix,
                   active_cells=len(progress.marks), progress_bytes=len(progress.snapshot()))

    storage = data["storage"]
    files = {row["name"]: row for row in storage["files"]}
    for op in storage["sequence"]:
        removed = [name for name, row in files.items() if row["owner"] == op["deleteProject"]]
        size = sum(files.pop(name)["size"] for name in removed)
        assert size == op["removed"] and sorted(files) == sorted(op["remaining"])
        assert files["library"]["owner"] == "global"
        summary["delete_" + op["deleteProject"] + "_MiB"] = size
    return summary


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O to enable checks.")
    print("Synthetic scope checks passed", json.dumps(check(), sort_keys=True))
