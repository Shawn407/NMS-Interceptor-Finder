"""Synthetic address-domain checks. No sources or player files."""
from itertools import islice
import json
from pathlib import Path
import unittest

from src.search.sampler import Sampler, budget

DATA = json.loads(Path(__file__).with_name('fixtures').joinpath('scope-storage.json').read_bytes())
CFG = DATA['randomCenters']
AUTO = dict(kind='randomCenter', radius=1)
FULL = 4096 * 256 * 4096 * 767


def manual(center, radius=0):
    return dict(kind='manualCenter', center=list(center), radius=radius)


def draw(s, limit=None, scope=AUTO):
    for key in islice(s.keys(scope), limit):
        s.settle(key)
        yield key


def restart(s):
    return Sampler(CFG['seed'], json.loads(json.dumps(s.dump())))


class Sequences(unittest.TestCase):
    def fresh(self):
        return Sampler(CFG['seed'])

    def test_all_manual(self):
        for case in DATA['scenarios']:
            s = self.fresh()
            observed = set()
            for step in case['steps']:
                if step == 'drop-memory':
                    snapshot = json.dumps(s.dump())
                    del s
                elif step == 'restart':
                    s = Sampler(CFG['seed'], json.loads(snapshot))
                else:
                    name, limit, expected = step
                    raw = DATA['scopes'][name]
                    scope = manual(raw['center'], raw['r'])
                    before = s.remaining(scope)
                    result = list(draw(s, limit, scope))
                    if expected is not None:
                        self.assertEqual(len(result), expected, case['id'])
                    self.assertEqual(s.remaining(scope), before - len(result))
                    self.assertEqual(len(result), len(set(result)))
                    self.assertTrue(observed.isdisjoint(result))
                    self.assertTrue(all(1 <= k[3] <= 767 for k in result))
                    observed.update(result)
            self.assertEqual(len(observed), case['unique'])
            self.assertEqual(s.remaining(AUTO), FULL-len(observed))

    def test_modes_and_interruptions(self):
        single, ten, continuous = [budget(dict(mode=m, batchSize=CFG['batchSize']))
                                   for m in ('single', 'ten', 'continuous')]
        self.assertEqual(ten, CFG['tenDraws'])
        self.assertIsNone(continuous)
        order = list(draw(self.fresh(), ten))
        self.assertEqual(len(set(order)), ten)
        s = self.fresh()
        for i in range(10):
            self.assertEqual(list(draw(s, single)), order[i*single:(i+1)*single])
            s = restart(s)
        for limit in (CFG['continuousStopAt'], CFG['optionalFirstHitAt']):
            s = self.fresh()
            self.assertEqual(list(islice(draw(s), limit)), order[:limit])
            self.assertEqual(list(draw(restart(s), ten-limit)), order[limit:])

    def test_manual_auto(self):
        s = self.fresh()
        order = list(islice(s.keys(AUTO), 50_000))
        self.assertEqual(s.remaining(AUTO), FULL)
        pos, n = 3*767, 395
        one = manual(order[pos][:3])
        self.assertEqual(list(draw(s, n, one)), order[pos:pos+n])
        s = restart(s)
        self.assertEqual(list(draw(s, 25000-n)), order[:pos] + order[pos+n:25000])
        self.assertEqual(s.remaining(one), 0)
        self.assertEqual(next(restart(s).keys(AUTO)), order[25000])
        self.assertEqual(s.remaining(manual([0,0,0], 5000)), FULL - 25000)

    def test_fold_disconnected(self):
        s = self.fresh()
        # The third block for seed 107 clips at x=2047 (only nine cells).
        order = list(islice(s.keys(AUTO), 2*20709 + 9*767))
        self.assertEqual(order[2*20709][0], 2047)
        for i in [2, 1, 0]:
            block = order[i*20709:(i+1)*20709]
            scopes = ([manual(key[:3]) for key in block[::767]] if i == 2 else
                      [manual([v+1 for v in block[0][:3]], 1)])
            self.assertEqual({k for scope in scopes for k in draw(s, None, scope)}, set(block))
            s = restart(s)
            self.assertEqual(s.dump()['ranges'], [[i, 3]] if i else [])
        self.assertEqual(s.dump()['prefix'], 3)

    def test_precompleted_last_cell(self):
        s = self.fresh()
        order = list(islice(s.keys(AUTO), 20709+1))
        list(draw(s, None, manual(order[-2][:3])))
        self.assertEqual(list(draw(s, 20709-767+1)), order[:20709-767]+[order[-1]])

    def test_million(self):
        s = self.fresh()
        n = CFG['zeroHitCount']
        self.assertEqual(sum(1 for _ in draw(s, n)), n)
        self.assertEqual(restart(s).remaining(AUTO), FULL-n)
        state = s.dump()
        self.assertGreater(state['prefix'], 0)
        self.assertLessEqual(len(state['cells']), CFG['maxOpenCells'])
        self.assertLessEqual(len(json.dumps(state)), CFG['maxProgressBytes'])

    def test_unsettled_and_versions(self):
        s = self.fresh()
        first, second = islice(s.keys(AUTO), 2)
        with self.assertRaises(ValueError):
            s.settle(second)
        s.settle(first)
        self.assertEqual(next(restart(s).keys(AUTO)), second)
        for k in ['algorithm', 'domain', 'seed']:
            with self.assertRaises(ValueError):
                Sampler(CFG['seed'], s.dump() | {k: -1})
