import unittest
import json
from pathlib import Path
from src.search.verify import parse, portal, verify


class Verification(unittest.TestCase):
    def test_portals(self):
        for row in json.loads(Path('tests/fixtures/euclid.json').read_bytes())['samples']:
            key,p=parse(row['portal'])
            self.assertEqual(p,row['planetIndex'])
            self.assertEqual(portal(key,p),row['portal'])
            self.assertIn(p,row['dissonantPlanets'])
            self.assertEqual(int(row['systemAddress'],16),int(row['portal'][1:4]+'00'+row['portal'][4:],16))
        self.assertNotEqual(parse('1221997E2D2B')[1],2)
        self.assertEqual(parse('60A7997DFD2A')[1],6)
        for bad in ('0FFF00000000','100000000000','10010000000X','F00100000000'):
            with self.assertRaises(ValueError):
                parse(bad)

    build='synthetic'
    identity=('test','synthetic','1','test')
    def confirm(self,key):
        return self.row

    def test_integrity(self):
        key,_=parse('2221997E2D2B')
        base=dict(valid=True,inhabited=True,hasInterceptor=True,seed='0x0000000000000001',build=self.build)
        rules=dict(must=[],exclude=[],absentGroups=[],prefer=[])
        full=dict(base,parts=['A'],selections=[dict(path='pit',optionId='A')],colours={'X':'3'},
                  flightEmitters=['a'],planets=[dict(index=i,dissonant=i>1) for i in [1,2,3]])
        self.row=full
        self.assertEqual(verify(self,key,base,rules).hit['portals'],['2221997E2D2B','3221997E2D2B'])
        no_ship=dict(base,hasInterceptor=False,seed=None)
        self.assertEqual(verify(self,key,no_ship,rules).kind,'empty')
        for change in [dict(build='changed'),dict(seed='0x0000000000000000'),dict(hasInterceptor=False),
                       dict(planets=full['planets']*2)]:
            self.row=dict(full,**change)
            self.assertEqual(verify(self,key,base,rules).kind,'provider_error',change)
        self.row=full
        self.assertEqual(verify(self,key,dict(base,build='old'),rules).kind,'provider_error')
        self.assertEqual(verify(self,key,dict(base,hasInterceptor=False),rules).kind,'provider_error')
        self.row=dict(full,planets=[dict(index=1,dissonant=False)],colours={},flightEmitters=[])
        self.assertEqual(verify(self,key,base,rules).kind,'empty')
        self.row=full
        self.assertEqual(verify(self,key,base,dict(rules,must=['Y=5'])).kind,'unknown_evidence')

    def test_early_proof(self):
        key,_=parse('2221997E2D2B')
        base=dict(valid=True,inhabited=True,seed='0x0000000000000001',
                  parts=['_WINGS_V','_WINGSO_OTOP'],deepCatalogue=True)
        rules=dict(must=['wing.longFlipWithFin'],exclude=[],absentGroups=[],prefer=[])
        self.assertEqual(verify(self,key,base,rules).kind,'rejected')
        base['parts']=['_WINGS_V']
        self.assertEqual(verify(self,key,base,rules).kind,'provider_error')

    def test_ecology_and_missing_evidence(self):
        key,_=parse('1158C5BB6403')
        base=dict(valid=True,inhabited=True,seed='0x0000000000000001')
        rules=dict(must=['landing.basic'],exclude=[],absentGroups=['body.spine'],prefer=[])
        self.row=dict(base,parts=['A'],selections=[dict(path='pit',optionId='A')],
                      colours={'X':'3'},flightEmitters=['L'],planets=[dict(index=1,dissonant=True,biome='Lush')])
        v=verify(self,key,base,rules)
        self.assertEqual(v.kind,'unknown_evidence')
        self.assertEqual(v.missing,('landing.basic','body.spine'))
        self.assertIn('细腿',v.reason)
        self.assertIn('背脊',v.reason)
        original=self.row
        self.row=dict(original,flightEmitters=[])
        hit=verify(self,key,base,dict(rules,must=['jets.1'],absentGroups=[])).hit
        self.assertIsNotNone(hit)
        self.assertNotIn('jetCount',hit)
        self.row=original
        for biome in ('Weird','Exotic','Glitch','Dead','Airless','Waterworld','Gas giant'):
            self.row['planets'][0].update(biome=biome)
            self.assertEqual(verify(self,key,base,rules).kind,'empty',biome)
        self.row['planets'][0].update(biome='UnseenFutureBiome')
        self.assertEqual(verify(self,key,base,rules).kind,'provider_error')

    def test_complete_cli_item_requires_no_second_request_or_flight_geometry(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        self.provider=SimpleNamespace(stream_verified=True)
        self.confirm=Mock(side_effect=AssertionError('unexpected second request'))
        key,_=parse('2221997E2D2B')
        row=dict(address=key,valid=True,inhabited=True,seed='0x0000000000000001',build=self.build,
                 parts=['A'],selections=[dict(path='pit',optionId='A')],colours={'X':'3'},
                 planets=[dict(index=2,dissonant=True)])
        rules=dict(must=['jets.3'],exclude=[],absentGroups=[],prefer=[dict(id='jets.2',weight=1)])
        hit=verify(self,key,row,rules).hit
        self.assertEqual((hit['score'],hit['tier'],hit['preferences']),(None,'gold',[]))
        self.assertNotIn('jetCount',hit)
        for change in [dict(address=(0,0,0,1)),dict(parts=[]),dict(selections=[]),
                       dict(colours={}),dict(planets=[])]:
            self.assertEqual(verify(self,key,dict(row,**change),rules).kind,'provider_error')
        self.confirm.assert_not_called()

    def test_double_check(self):
        key,p=parse('2221997E2D2B')
        seed='0x0000000000000001'
        base=dict(valid=True,inhabited=True,seed=seed)
        rules=dict(must=['jets.1'],exclude=[],absentGroups=[],prefer=[])
        self.row=dict(base,parts=['A'],selections=[dict(path='pit',optionId='A')],
                      colours={'X':'3'},flightEmitters=['L','L'],planets=[dict(index=2,dissonant=True)])
        result=verify(self,key,base,rules)
        self.assertEqual(result.kind,'matched')
        hit=result.hit
        self.assertEqual(hit['portal'],'2221997E2D2B')
        self.assertEqual(hit['seed'],seed)
        rules['must'].append('hull.black')
        # A missing hard fact cannot consume a search address.
        self.assertEqual(verify(self,key,base,rules).kind,'unknown_evidence')
        rules['must']=['jets.3']
        self.assertEqual(verify(self,key,base,rules).kind,'matched')
        rules['must']=['X=4']
        self.assertEqual(verify(self,key,base,rules).kind,'rejected')
        self.assertEqual(verify(self,key,dict(valid=False),rules).kind,'empty')
        self.row['seed']='0x0000000000000002'
        self.assertEqual(verify(self,key,base,rules).kind,'provider_error')
