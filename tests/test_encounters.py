"""Synthetic ecology contracts. Real portal rechecks use scripts.verify_local encounters."""
from collections import Counter
from contextlib import redirect_stdout
from io import StringIO
from tempfile import TemporaryDirectory
import unittest

from src.adapters.source import Source
from src.core.design import blank
from src.main import serve
from src.search.verify import ecology_proven,parse,portal,verify
from tests.test_jobs import Provider


class Planets(Provider):
    previous_version='synthetic-old'
    encounter_check=True

    def __init__(self):
        super().__init__()
        self.valid=True
        self.flags=dict(abandoned=False,uncharted=False)
        self.worlds=[]
        self.confirmed=Counter()

    def base(self,key):
        return dict(super().base(key),normalCount=500,starType=0,anomaly=0,hasInterceptor=True,**self.flags)

    def confirm(self,key):
        self.confirmed[key]+=1
        planets=[]
        for i,(biome,level,dissonant) in enumerate(self.worlds,1):
            world=dict(index=i,biome=biome,dissonant=dissonant)
            if level is not None:
                world['buildingLevel']=level
            planets.append(world)
        return dict(super().confirm(key),normalCount=500,starType=0,anomaly=0,hasInterceptor=True,
                    planets=planets,**self.flags)


class Encounters(unittest.TestCase):
    key=(1,2,3,167)

    def setUp(self):
        self.provider=Planets()
        self.source=Source(self.provider,'test','test',True)
        tmp=self.enterContext(TemporaryDirectory())
        self.api=self.enterContext(serve(lambda _:None,tmp,self.source)).dispatch

    def locate(self,index):
        return self.api(dict(action='locate',portal=portal(self.key,index)))

    def result(self):
        return verify(self.source,self.key,self.source.base(self.key),blank()['filter'])

    def test_no_spawn_reason(self):
        for biome in ('Exotic','Weird','Dead','GasGiant','Waterworld'):
            with self.subTest(biome=biome):
                self.provider.worlds=[(biome,'Weird' if biome=='Exotic' else biome,True)]
                result=self.result()
                self.assertEqual(result.kind,'empty')
                self.assertIn('不刷坠毁拦截机',result.excluded[portal(self.key,1)])
                with self.assertRaisesRegex(ValueError,'不刷坠毁拦截机'):
                    self.locate(1)

    def test_mixed_system_keeps_only_eligible_targets(self):
        self.provider.worlds=[('Weird','Weird',True),('Dead','Dead',True),('Lush','Low',False),
                              ('Lava','Full',True),('Frozen','Mid',True)]
        result=self.result()
        self.assertEqual(result.kind,'matched')
        self.assertEqual(result.hit['portals'],[portal(self.key,i) for i in (4,5)])
        self.assertEqual(result.hit['biome'],'Lava')
        self.assertEqual(result.hit['biomes'],{portal(self.key,4):'Lava',portal(self.key,5):'Frozen'})
        self.assertEqual(result.hit['buildingLevels'],{portal(self.key,4):'Full',portal(self.key,5):'Mid'})
        self.assertTrue(ecology_proven(result.hit))
        self.assertFalse(ecology_proven(dict(result.hit,buildingLevels={portal(self.key,4):'Full'})))
        for i in (1,2):
            with self.assertRaisesRegex(ValueError,'奇异/死寂生态'):
                self.locate(i)
        with self.assertRaises(ValueError):
            self.locate(3)
        for i,biome in [(4,'Lava'),(5,'Frozen')]:
            hit=self.locate(i)
            self.assertEqual(parse(hit['portal']),(self.key,i))
            self.assertEqual(hit['planetIndex'],i)
            self.assertEqual(hit['biome'],biome)
            self.assertTrue(hit['biomeName'])
            self.assertNotIn('planets',hit)

    def test_large_anomalies_use_the_actual_building_level(self):
        for biome in ('Red','Green','Blue'):
            for level in ('HalfWeird','Low','Mid','Full'):
                with self.subTest(biome=biome,level=level):
                    self.provider.worlds=[(biome,'Weird',True),(biome,level,True)]
                    result=self.result()
                    self.assertEqual(result.kind,'matched')
                    self.assertEqual(result.hit['portals'],[portal(self.key,2)])
                    self.assertEqual(result.hit['buildingLevels'],{portal(self.key,2):level})
                    self.assertIn(portal(self.key,1),result.excluded)
                    self.assertTrue(ecology_proven(result.hit))
                    with self.assertRaises(ValueError):
                        self.locate(1)
                    hit=self.locate(2)
                    self.assertEqual(hit['biome'],biome)
                    self.assertTrue(hit['biomeName'])
                    self.assertFalse(ecology_proven(dict(hit,buildingLevels={hit['portal']:'Dead'})))

    def test_ineligible_systems(self):
        self.provider.worlds=[('Lush','Mid',True)]
        for status in ('abandoned','uncharted'):
            with self.subTest(status=status):
                self.provider.flags[status]=True
                self.assertEqual(self.result().kind,'empty')
                with self.assertRaises(ValueError):
                    self.locate(1)
                self.provider.flags[status]=False

    def test_visit_uses_selected_world(self):
        self.provider.worlds=[('Dead','Dead',False),('Toxic','Low',False),('Lush','Mid',True)]
        hit=self.locate(3)
        self.assertEqual(hit['biome'],'Lush')
        self.assertEqual(hit['portals'],[portal(self.key,3)])
        self.assertEqual(hit['jetCount'],1)

    def test_missing_proof_cannot_be_shown_as_an_encounter(self):
        for biome,level in [('Unrecognized','Mid'),('Lush',None),('Lush','Unrecognized')]:
            with self.subTest(biome=biome,level=level):
                self.provider.worlds=[(biome,level,True)]
                self.assertEqual(self.result().kind,'provider_error')
        self.provider.worlds=[('Lush','Mid',True)]
        del self.provider.flags['abandoned']
        self.assertEqual(self.result().kind,'provider_error')

    def test_four_rules_share_read_not_verdict(self):
        from scripts.verify_local import _segment
        self.provider.worlds=[('Lush','Mid',True)]
        keys=[(1,2,3,i) for i in (14,27,32)]
        rules=[(str(i),dict(blank()['filter'],must=['jets.'+str(i)])) for i in (1,2,3,4)]
        with redirect_stdout(StringIO()):
            total,rows=_segment(self.source,keys,rules)
        self.assertEqual(total,dict(base=3,valid=3,confirm=3))
        self.assertEqual(self.provider.reads,Counter(keys))
        self.assertEqual(self.provider.confirmed,Counter(keys))
        self.assertEqual([r['matched'] for r in rows],[3,0,0,0])
        self.assertEqual([r['rejected'] for r in rows],[0,3,3,3])
