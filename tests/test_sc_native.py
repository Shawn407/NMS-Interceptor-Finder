"""Storage-free, offline contracts for the native locator's public event stream."""
import unittest

from tests.test_sc_scan import LUSH, checked, finish, point, records, session


class NativeLocatorTests(unittest.TestCase):
    def assert_rejected(self,change,expected_scanned=0):
        def respond(job):
            events=records(job,[point(1),point(2)])
            change(events)
            return events
        scan,_=session(self,respond)
        packet=finish(scan)
        scan.close()
        self.assertEqual((packet['state'],packet['scanned']),('failed',expected_scanned))
        self.assertTrue(packet['reason'])

    def test_target_requires_exact_dissonant_body_with_buildings(self):
        for level in ('Low','Mid','Full','HalfWeird'):
            def respond(job):
                events=records(job)
                for msg in events:
                    if 'planet' in msg:
                        msg['planet']['buildingLevel']=level
                return events
            def lookup(code,index):
                return dict(checked(code,index),buildingLevels={code:level})
            scan,_=session(self,respond,lookup)
            self.assertEqual(finish(scan)['state'],'done')
        for change in (dict(index=2),dict(dissonant=False),dict(dissonant=1),
                       dict(seed='0x1111111111111111'),dict(biome='Frozen'),
                       *[dict(buildingLevel=k) for k in ('Dead','Weird','Waterworld','GasGiant')]):
            with self.subTest(change=change):
                self.assert_rejected(lambda rows:rows[1]['planet'].update(change))

    def test_reject_malformed_station_seed_and_out_of_bounds_records(self):
        for change in (dict(lat=True),dict(lat=90.01),dict(lat=-91),dict(lon=180.01),
                       dict(lon=-181),dict(rank='X'),dict(seed='0x1111111111111111'),
                       dict(siteSeed='bad'),dict(siteSeed='not-a-hex-number'),dict(siteSeed=None)):
            with self.subTest(change=change):
                self.assert_rejected(lambda rows:rows[2].update(change))
        self.assert_rejected(lambda rows:rows[3].update(siteSeed=rows[2]['siteSeed']),1)

    def test_bad_scan_parameters_stop_before_cli_calls(self):
        scan,wire=session(self)
        for bad in ({'params':{}},{'sector':0},{'load':'max'},{'threads':8},
                    {'cells':[]},{'point':1},{'kind':'living'},{'divisions':10**8}):
            with self.assertRaises(ValueError):
                scan(dict(action='scStart',portal=LUSH,**bad))
        self.assertFalse(wire.requests)

    def test_tech_bonus_is_one_based_row_then_column(self):
        initial=[[1,10],[2,10],[3,10]]
        row=dict(point(1),rank='A',initial=initial,final=initial+[[2,1]],shape='trio')
        scan,_=session(self,lambda job:records(job,[row]))
        packet=finish(scan)
        self.assertEqual(packet['state'],'done')
        item,=packet['items']
        self.assertEqual(item['initial'],initial)
        self.assertEqual(item['added'],[[2,1]])
        self.assertEqual(item['type'],'trio')
        for bad in ([1,11],[4,1],[1,10],[0,1],[True,1]):
            with self.subTest(cell=bad):
                self.assert_rejected(lambda rows:rows[2].update(row,final=initial+[bad]))
        self.assert_rejected(lambda rows:rows[2].update(row,initial=initial[:2]))
        self.assert_rejected(lambda rows:rows[2].update(row,initial=[[1,1],*initial[1:]]))

    def test_reject_wrong_ship_identity_or_event_order(self):
        for change in (dict(dimension=2),dict(kind='living'),dict(portal='202FC6BB4403'),
                       dict(id='someone-else'),dict(load='max'),dict(threads=0),dict(threads=65)):
            with self.subTest(change=change):
                self.assert_rejected(lambda rows:rows[0].update(change))
        self.assert_rejected(lambda rows:rows[2].update(ordinal=2))
        self.assert_rejected(lambda rows:rows[3].update(ordinal=1),1)
        self.assert_rejected(lambda rows:rows.pop(1))
        self.assert_rejected(lambda rows:rows.pop(0))
        self.assert_rejected(lambda rows:rows[-1].update(cancelled=True),2)

    def test_validate_totals_and_keep_unclassified_points_out_of_cards(self):
        other=[[1,1],[1,3],[3,10],[3,5]]
        unlisted=dict(point(2),initial=other,final=other,shape='other')
        scan,_=session(self,lambda job:records(job,[point(1),unlisted]))
        packet=finish(scan)
        self.assertEqual((packet['state'],packet['scanned'],packet['total']),('done',2,2))
        self.assertEqual((len(packet['items']),sum(packet['counts'].values())),(1,1))
        self.assert_rejected(lambda rows:rows[2].update(shape='other'))
        self.assert_rejected(lambda rows:rows[1].update(total=1),1)
        self.assert_rejected(lambda rows:rows[1].update(total=3),2)
        self.assert_rejected(lambda rows:rows[-1]['counts'].update(square=1),2)
        self.assert_rejected(lambda rows:rows[-1].update(scanned=3),2)
        self.assert_rejected(lambda rows:rows[-1].update(planet=dict(rows[1]['planet'],index=1)),2)
