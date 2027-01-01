"""Portal table membership and independent generation on the pinned PC build."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.adapters.region import classify, check_proof, validate_table
from src.search.verify import parse, portal, stale_hit
from src.search.projects import locate


# Results of the native generation and pre-terrain scan. Coordinates are
# predictions for a reproducible offline regression, not field observations.
PURPLE = {
    '23FEFE942472': ('红色大型异象', '0x1403CD9BE4CB2ABF', 29, 3,
                     (35.394, 36.022, 'B', [[2, 8], [2, 10]], [[1, 3], [2, 9]])),
    '23F7FE942471': ('冰冻', '0xF9A485D41C3747D6', 416, 49,
                     (-15.901, 14.428, 'A', [[2, 4], [2, 8], [2, 9]], [[1, 9]])),
}
REJECTED = {
    '23E8FE942472': '紫色星系', '242AFE942472': '紫色星系',
    '2429FE942472': '无法直达', '23F7FE942472': '死寂', '2414FE942472': '奇异',
    '2406FE942471': '水世界', '13F4FE942472': '气态巨行星',
    '13E9FE942472': '废弃', '13EEFE942472': '无人', '13FEFE942472': '不是不谐',
}


class Purple(unittest.TestCase):
    def test_round_trip_and_invalid_numbers(self):
        for code, x, index in [('23FEFE942472', 1138, 1022), ('23F7FE942471', 1137, 1015)]:
            key, world = parse(code.lower())
            self.assertEqual((key, world), ((x, -2, -1726, index), 2))
            self.assertEqual(portal(key, world), code)
        for number in (0, 768, 999, 1000, 1066, 4095):
            with self.assertRaises(ValueError):
                parse(f'2{number:03X}FE942472')

    def test_only_intersection_of_address_table_and_portal_gate(self):
        region = 0xFE942472
        addresses = [region | i << 40 for i in [1, 2, *range(1001, 1066)]]
        self.assertEqual(validate_table(region, 2, 1000, 65, addresses), (2, 65))
        addresses[23] ^= 1 << 40
        with self.assertRaises(ValueError):
            validate_table(region, 2, 1000, 65, addresses)
        for index in (1001, 1015, 1022, 1064):
            self.assertFalse(classify(index, 516, 4, 0, 65))
        for index in (1000, 1065, 1066):
            self.assertTrue(classify(index, 516, 4, 0, 65))
        self.assertIn('无法直达', classify(1065, 516, 4, 0, 65))
        self.assertTrue(classify(1015, 0, 4, 0, 0))
        self.assertTrue(classify(1015, 516, 0, 0, 65))
        self.assertTrue(classify(1015, 516, 4, 1, 65))

    def test_high_number_needs_both_table_and_independent_star_type(self):
        key, _ = parse('23FEFE942472')
        row = dict(valid=True, normalCount=516, purpleCount=65, starType=4, anomaly=0,
                   inhabited=True, abandoned=False, uncharted=False, hasInterceptor=True)
        check_proof(key, row)
        for change in (dict(purpleCount=None), dict(purpleCount=64), dict(starType=0),
                       dict(anomaly=1), dict(normalCount=0), dict(purpleCount=True)):
            with self.assertRaises(ValueError):
                check_proof(key, dict(row, **change))

    def test_locator_accepts_titan_totals_and_enforces_stream_ceiling(self):
        # Grid geometry is private to the calculator. Only the public total
        # crosses the pipe. Do not allocate thousands of simulated points.
        from tests.test_sc_scan import finish, records, session
        for total in (20000,28869,40000,40001,False,0.5,-1):
            with self.subTest(total=total):
                def respond(job):
                    start,progress,*_=records(job)
                    return [start,dict(progress,total=total),
                            dict(event='error',message='终止测试流')]
                scan,_=session(self,respond)
                data=finish(scan,'23FEFE942472')
                self.assertEqual(data['state'],'failed')
                self.assertEqual((data['items'],data['scanned']),([],0))
                if type(total) is int and 0<=total<=40000:
                    self.assertEqual(data['total'],total)
                    self.assertEqual(data['reason'],'终止测试流')
                else:
                    self.assertEqual(data['total'],0)
                    self.assertIn('进度',data['reason'])

    def test_cli_shadow_purple_star_without_an_inspected_type(self):
        from src.adapters.pool import decode
        code='2429FE942472'
        key,_=parse(code)
        item=dict(input=portal(key,1),status='outOfRange',normalCount=516,starType=-1,
                  anomaly=-1,planets=[],portals=[],seed=None)
        row=decode(key,item,0)
        self.assertFalse(row['valid'])
        self.assertIn(REJECTED[code],row['reason'])

    def test_sampler_domain_is_unchanged(self):
        from src.search.sampler import COUNT
        self.assertEqual(COUNT, 767)
        self.assertEqual(portal((568, -50, 1348, 620), 3), '326CCE544238')
        self.assertTrue(classify(620, 523, 0, 0))
        self.assertTrue(classify(167, 525, 4, 0))


def verify_scan(code, packet):
    _, _, total, trios, reference = PURPLE[code]
    assert packet['state'] == 'done', packet['reason']
    assert packet['total'] == packet['scanned'] == total
    assert packet['counts'] == dict(square=0, T=0, L=0, Z=0, I=0, trio=trios)
    lat, lon, rank, initial, added = reference
    point, = [p for p in packet['items'] if (round(p['lat'], 3), round(p['lon'], 3)) == (lat, lon)]
    assert point['rank'] == rank and point['type'] == 'trio'
    assert sorted(point['initial']) == initial and sorted(point['added']) == added
    print(code, packet['total'], packet['counts'], point, flush=True)


def live_check():
    from src.main import serve
    from tests.live import require_live
    from tests.test_sc_scan import wait
    source = require_live()
    try:
        with TemporaryDirectory() as home, serve(lambda _: None, Path(home), source) as server:
            run = server.dispatch
            # Ordinary first: a warm region entry must also retain its purple segment.
            normal = parse('2001FE942472')[0]
            before = run.source.base(normal)
            for code, (name, seed, *_) in PURPLE.items():
                hit = run(dict(action='locate', portal=code))
                assert hit == run(dict(action='scCheck', portal=code)) == locate(source, code, specified=True)
                assert hit['biomeName'] == name and hit['seed'] == seed and hit['planetIndex'] == 2
                assert hit['normalCount'] == 516 and hit['purpleCount'] == 65 and hit['starType'] == 4
                assert hit['selections'] and hit['colours'] and 'jetCount' not in hit
                assert not stale_hit(run.source, hit) and stale_hit(run.source, dict(hit, purpleCount=0))
                ticket = run(dict(action='scStart', portal=code))['ticket']
                packet = wait(lambda: run(dict(action='scStatus', ticket=ticket)), 90)
                verify_scan(code, packet)
            for code, why in REJECTED.items():
                for action in ('scCheck', 'locate'):
                    try:
                        run(dict(action=action, portal=code))
                    except ValueError as exc:
                        assert why in str(exc), (code, exc)
                    else:
                        raise AssertionError(code)
                print(code, why, flush=True)
            assert before == run.source.base(normal)
            assert not list(Path(home).rglob('*.sqlite'))
    finally:
        for worker in (source.provider, source.model):
            worker.close()


if __name__ == '__main__':
    from tests.live import optional_cli
    optional_cli(live_check)
