"""Storage-free contracts for the isolated read-only site calculator."""
import struct
import unittest


class PrivateLocatorTests(unittest.TestCase):
    def test_target_requires_exact_dissonant_body_with_buildings(self):
        from src.supercharge.locator import target_level
        for level,code in [('Low',1),('Mid',2),('Full',3),('HalfWeird',5)]:
            planet=dict(index=3,dissonant=True,buildingLevel=level)
            self.assertEqual(target_level(planet,3),code)
            for invalid in (dict(index=2),dict(dissonant=False),dict(dissonant=1),
                            dict(buildingLevel='Dead'),dict(buildingLevel='Weird'),
                            dict(buildingLevel='Waterworld'),dict(buildingLevel='GasGiant')):
                with self.assertRaises(ValueError):
                    target_level(planet | invalid,3)

    def test_reject_non_grid_or_out_of_bounds_records(self):
        from src.supercharge.locator import checked_cell
        valid=[-139,-273,-269,'76cb728cc49e8f1e',520]
        self.assertEqual(checked_cell(valid,546),((-139,-273,-269),int(valid[3],16)))
        for i,value in ((0,True),(1,0),(2,274),(3,'xyz'),(3,'1'),(3,None),(4,521)):
            changed=valid.copy()
            changed[i]=value
            with self.assertRaises(ValueError):
                checked_cell(changed,546)

    def test_bad_scan_parameters_stop_before_private_imports(self):
        from src.supercharge.locator import predict
        for params in ({},None,{'radius':1,'divisions':10**8,'sector':0}):
            with self.assertRaises(ValueError):
                predict(params,[])

    def test_tech_bonus_is_one_based_row_then_column(self):
        from src.supercharge.inventory import read_bonus
        initial=[(0,9),(1,9),(2,9)]
        def packed(pairs):
            return b''.join(struct.pack('<iii',x,y,4) for y,x in pairs)
        expected=[[1,10],[2,10],[3,10]]
        self.assertEqual(read_bonus(packed(initial),3,[]),expected)
        self.assertEqual(read_bonus(packed(initial+[(1,0)]),4,expected),expected+[[2,1]])
        for bad in ([(1,10)],[(3,0)],[(0,9)],[(-1,1)]):
            with self.assertRaises(ValueError):
                read_bonus(packed(initial+bad),4,expected)
        with self.assertRaises(ValueError):
            read_bonus(packed([(0,1)]+initial),4,expected)
        with self.assertRaises(ValueError):
            read_bonus(packed(initial)+struct.pack('<iii',0,1,3),4,expected)

    def test_transfer_requires_exactly_one_sentinel_slot(self):
        from src.supercharge.locator import placement
        slots=[struct.pack('<ifB3x',0,1.0,i==0) for i in range(10)]
        placement(b''.join(slots))
        for first in ((0,0.5,1),(-1,1,1),(0,1,0)):
            with self.assertRaises(ValueError):
                placement(struct.pack('<ifB3x',*first)+b''.join(slots[1:]))
        with self.assertRaises(ValueError):
            placement(slots[0]+slots[0]+b''.join(slots[2:]))
