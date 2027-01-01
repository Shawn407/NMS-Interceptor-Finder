"""Tests for the reachability contract. live_check requires the read-only install."""
from pathlib import Path
import unittest


class Reachability(unittest.TestCase):
    def test_location_and_portal_limit(self):
        from src.adapters.region import classify
        from src.search.verify import parse
        key,planet=parse('326CCE544238')
        self.assertEqual((key,planet),((568,-50,1348,620),3))
        for i in [523,524,620,767,1000,1001]:
            self.assertTrue(classify(i,523,0,0))
        self.assertFalse(classify(522,523,0,0))
        self.assertFalse(classify(620,651,0,0))
        self.assertTrue(classify(1,0,0,0))

    def test_restricted_and_unknown(self):
        from src.adapters.region import classify
        for kind in range(4):
            self.assertFalse(classify(167,525,kind,0))
        for anomaly in (1,3):
            self.assertTrue(classify(121,525,0,anomaly))
        self.assertTrue(classify(167,525,4,0))
        for k in (None,-1,True,6):
            with self.assertRaises(ValueError):
                classify(167,525,k,0)

    def test_bad_candidate_keys_never_count(self):
        from src.adapters.region import check_proof
        verified=dict(valid=True,normalCount=900,starType=0,anomaly=0,inhabited=True,
                      abandoned=False,uncharted=False,hasInterceptor=True)
        for key in [(0,0,0,768),(0,0,0,True),(2048,0,0,1),(1,128,3,1),(1,0,2048,1)]:
            with self.assertRaises(ValueError):
                check_proof(key,verified)

    def test_invalid_table_does_not_count(self):
        from src.adapters.region import validate_table
        region=0xCE544238
        keys=[region|(i<<40) for i in (1,2,3,*range(1001,1066))]
        validate_table(region,3,1000,65,keys)
        for bad in (keys[:-1],keys[::-1],keys[:2]+[keys[1]]+keys[3:],[x+1 for x in keys]):
            with self.assertRaises(ValueError):
                validate_table(region,3,1000,65,bad)

    def test_invalid_evidence(self):
        from src.adapters.region import check_proof
        key=(568,-50,1348,620)
        for row in (dict(valid=True),dict(valid=True,normalCount=523,starType=0),
                    dict(valid=True,normalCount=630,starType=4),dict(valid=True,normalCount=630,starType=0,anomaly=1)):
            with self.assertRaises(ValueError):
                check_proof(key,row)

    def test_system_flags_are_independent_of_portal_validity(self):
        from src.adapters.region import check_proof, system_flags
        key=(-726,-103,2015,167)
        for race,flag,abandoned,uncharted in [(0,0,False,False),(1,1,True,False),(7,0,False,True)]:
            flags=system_flags(race,flag)
            self.assertIs(flags['abandoned'],abandoned)
            self.assertIs(flags['uncharted'],uncharted)
            row=dict(valid=True,normalCount=525,starType=0,anomaly=0,inhabited=not uncharted,
                     hasInterceptor=not (abandoned or uncharted),**flags)
            check_proof(key,row)
            for field in ('abandoned','uncharted','inhabited','hasInterceptor'):
                for value in (None,int(row[field])):
                    with self.assertRaises(ValueError):
                        check_proof(key,dict(row,**{field:value}))
            with self.assertRaises(ValueError):
                check_proof(key,dict(row,inhabited=uncharted))
            if abandoned or uncharted:
                with self.assertRaises(ValueError):
                    check_proof(key,dict(row,hasInterceptor=True))
        for race,flag in [(9,0),(-1,1),(True,0),(7,2),(1,None),(2,False)]:
            with self.assertRaises(ValueError):
                system_flags(race,flag)

    def test_native_names_retain_raw_dissonance(self):
        from src.adapters.region import native_planets
        planets=[dict(index=i,biome=b,dissonant=i%2==1)
                 for i,b in enumerate(('Exotic','Dead','Waterworld','Gas giant','Lava'),1)]
        actual=native_planets(planets)
        self.assertEqual([p['biome'] for p in actual],['Weird','Dead','Waterworld','GasGiant','Lava'])
        self.assertEqual([(p['index'],p['dissonant']) for p in actual],
                         [(i,i%2==1) for i in range(1,6)])
        self.assertEqual(planets[0]['biome'],'Exotic')
        self.assertEqual(native_planets(actual),actual)

    def test_buildings_follow_only_this_planet_generation(self):
        from src.adapters.pool import decode
        from src.search.verify import portal
        key,item=_scan_item()
        one,two=item['planets']
        actual=decode(key,item,None)
        self.assertEqual(actual['seed'],item['seed'])
        self.assertIn(portal(key,2),actual['excluded'])
        for patch in (dict(input=portal(key,2)),dict(portals=[item['portal'],portal(key,2)]),
                      dict(portal=portal(key,2)),dict(planets=[]),dict(planets=[two,one]),
                      dict(planets=[one,dict(two,buildingLevel='unverified')]),
                      dict(planets=[dict(one,dissonant=False),two]),dict(seed='42'),
                      dict(status='abandoned')):
            with self.subTest(patch=patch),self.assertRaises(ValueError):
                decode(key,dict(item,**patch),None)


def _scan_item():
    from src.search.verify import portal
    key=(-726,-103,2015,167)
    code=portal(key,1)
    return key,dict(input=code,status='eligible',normalCount=525,starType=0,anomaly=0,
                    portals=[code],portal=code,seed='0x000000000000002A',
                    planets=[dict(index=1,biome='Lava',buildingLevel='Mid',dissonant=True),
                             dict(index=2,biome='Weird',buildingLevel='Weird',dissonant=True)])


class StagedGeneration(unittest.TestCase):
    def test_manifest_checks_metadata_every_time(self):
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from src.adapters.region import Manifest
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            exe=root/'marker'
            bank=root/'test.PAK'
            exe.write_bytes(b'a')
            bank.write_bytes(b'b')
            worker=SimpleNamespace(exe=exe,stat=exe.stat(),stamp=[
                [bank.name,bank.stat().st_size,bank.stat().st_mtime_ns]],
                banks=SimpleNamespace(installed=lambda name:root))
            check=Manifest(worker)
            check.validate()
            extra=root/'extra.pak'
            extra.write_bytes(b'')
            with self.assertRaises(ValueError):
                check.validate()
            extra.unlink()
            check.validate()
            exe.write_bytes(b'change')
            with self.assertRaises(ValueError):
                check.validate()
            worker.stat=exe.stat()
            check=Manifest(worker)
            bank.write_bytes(b'change')
            with self.assertRaises(ValueError):
                check.validate()
            bank.unlink()
            with self.assertRaises(ValueError):
                check.validate()

    def test_stages_are_scoped_to_one_validated_key(self):
        from unittest.mock import Mock
        from src.adapters.pool import Pool
        key,item=_scan_item()
        code=item['input']
        model,connection=Mock(),Mock()
        model.resolve.return_value=dict(parts=['sample'])
        engine=Pool(None,model=model,connection=connection).client('jobs')
        def send(owner,epoch,job,consume):
            self.assertIs(owner,engine)
            self.assertFalse(epoch.is_set())
            self.assertEqual(job,dict(op='scan-sentinel',portals=[code],dimension=1,all=True))
            consume(dict(event='started',total=1))
            consume(dict(event='item',ordinal=1,**item))
            return dict(scanned=1)
        connection.execute.side_effect=send
        rows=[]
        engine.scan([key],lambda i,row:rows.append(row))
        model.resolve.assert_not_called()
        self.assertEqual(engine.resolve(rows[0])['parts'],['sample'])
        model.resolve.assert_called_once_with(item['seed'])
        model.resolve.reset_mock()
        item['input']='302FC6BB4403'
        with self.assertRaises(ValueError):
            engine.confirm(key)
        model.resolve.assert_not_called()

    def test_ghost_never_resolves_an_appearance(self):
        from unittest.mock import Mock
        from src.adapters.pool import Pool,decode
        from src.search.verify import portal
        model=Mock()
        engine=Pool(None,model=model,connection=Mock()).client('jobs')
        for index in (523,620,767):
            key=(568,-50,1348,index)
            item=dict(input=portal(key,1),status='outOfRange',normalCount=523,starType=-1,
                      anomaly=-1,seed=None,planets=[],portals=[])
            row=engine.resolve(decode(key,item,None))
            self.assertIs(row['valid'],False)
            self.assertIsNone(row['seed'])
            self.assertEqual(row['normalCount'],523)
            self.assertIn('522',row['reason'])
            with self.assertRaises(ValueError):
                decode(key,dict(item,seed='0x000000000000002A'),None)
        model.resolve.assert_not_called()


def browser_check(page):
    """Check both destinations in the actual search pane."""
    from tests.test_editor import until
    page.click('#searchTab')
    page.fill('#portal','326CCE544238')
    page.click('#locate')
    until(page,"document.querySelector('#located').textContent.includes('522')",40)
    assert '523' in page.inner_text('#located') and not page.locator('#located button').count()
    page.fill('#portal','60A7997DFD2A')
    page.click('#locate')
    until(page,"document.querySelector('#located button')!==null",40)
    assert '编号 167' in page.inner_text('#located') and '上限 524' in page.inner_text('#located')
    print('Edge 核验通过')


def _metadata_check():
    """Only in the isolated, digest-checked environment. No files are extracted."""
    import struct
    import worker
    worker.validate()
    from shapes.gamemeta import exe_meta,MEMBER_SIZE
    from region import _BIOMES as biomes,_LEVELS as levels
    m=exe_meta()

    def labels(layout,field):
        # Read the enumeration attached to this exact reflected class member.
        ref=m.data.find(struct.pack('<QQ',layout.name_hash,layout.guid))
        assert ref>=8 and m.cstr(struct.unpack_from('<Q',m.data,ref-8)[0])==layout.name
        members=m.offset(struct.unpack_from('<Q',m.data,ref+16)[0])
        slot=members+MEMBER_SIZE*list(layout.fields).index(field)
        assert m.cstr(struct.unpack_from('<Q',m.data,slot)[0])==field
        pointer,count=struct.unpack_from('<QI',m.data,slot+0x30)
        start=m.offset(pointer)
        assert start and 0<count<=128
        entries=struct.iter_unpack('<QQ',m.data[start:start+16*count])
        values={i:m.cstr(ptr) for i,ptr in entries}
        return tuple(values[i] for i in range(count))

    attrs=m.layout('cGcGalaxyStarAttributesData')
    assert [attrs.off(k)+0xb0 for k in ('Race','Type','AbandonedSystem')]==[0x74c,0x750,0x754]
    assert labels(m.element(attrs,'Race'),'AlienRace')[7]=='None'
    system=m.layout('cGcSolarSystemData')
    inp=m.element(system,'Planet Generation Inputs')
    assert (system.off('Planet Generation Inputs'),inp.size)==(0x2180,0x58)
    assert [inp.off(k) for k in ('Seed','Biome','Class','InAbandonedSystem','InEmptySystem')]==[
        0x20,0x30,0x38,0x4e,0x4f]
    assert labels(m.element(inp,'Biome'),'Biome')==biomes+('All',)
    planet=m.layout('cGcPlanetData')
    combat=m.element(planet,'GroundCombatDataPerDifficulty')
    assert planet.off('GroundCombatDataPerDifficulty')+combat.off('SentinelLevel')==0x34cc
    assert combat.size==24 and planet.off('BuildingLevel')==0x3528
    assert labels(m.element(planet,'BuildingLevel'),'BuildingDensity')==levels

    body=worker.banks.read('metadata/simulation/environment/planetbuildingtable.mbin')
    table=m.layout('cGcBuildingDefinitionTable')
    assert table.matches(body)
    placements=labels(table,'BuildingPlacement')
    signal=placements.index('SentinelDistressSignal')
    entry=m.element(table,'BuildingPlacement')
    assert signal==52 and labels(entry,'Density')==levels
    offset=0x20+table.off('BuildingPlacement')+signal*entry.size
    restrictions=m.element(entry,'PlanetRestrictions')
    assert body[offset+entry.off('PlanetRestrictions')+restrictions.off('RequiresCorruptSentinels')]==1
    values=struct.unpack_from('<8f',body,offset+entry.off('Density'))
    assert values==(0,1,1,1,0,1,0,0)
    print('SentinelDistressSignal',signal,dict(zip(levels,values)),flush=True)


def live_metadata():
    from tests.test_native import _worker_probe
    from tests.live import require_live
    source=require_live()
    try:
        print(_worker_probe(source.model,_metadata_check).decode('utf8'),end='')
    finally:
        source.provider.close()
        source.model.close()


def live_planets():
    """Check a fresh confirm, different slot counts, excluded systems, then replay."""
    from tests.live import require_live
    engine=require_live()
    try:
        region=(-726,-103,2015)
        first=engine.confirm((*region,167))
        for key,abandoned,empty,worlds in [
                ((*region,29),False,False,[(2,'Dead','Dead')]),
                ((*region,76),False,False,[(5,'Weird','Weird')]),
                ((*region,123),False,True,[]),
                ((*region,285),True,False,[]),
                ((*region,222),False,False,[(1,'Frozen','Mid'),(2,'Lush','Mid')]),
                ((*region,471),False,True,[]),
                ((100,-35,-1173,62),False,False,[(2,'Weird','Weird'),(5,'Lush','Mid')]),
                ((417,37,-162,20),False,False,[(2,'Green','Mid'),(5,'Radioactive','Mid')]),
                ((417,37,-162,308),False,False,[(3,'Blue','Mid')]),
                ((*region,167),False,False,[(6,'Lava','Mid')])]:
            base=engine.base(key)
            full=engine.confirm(key)
            for row in (base,full):
                assert row['valid'] and row['abandoned'] is abandoned and row['uncharted'] is empty
                assert row['inhabited'] is not empty
                assert row['hasInterceptor']==any(level=='Mid' for _,_,level in worlds)
            assert base['planets']==full['planets'] and all(p['buildingLevel'] for p in full['planets'])
            assert [(p['index'],p['biome'],p['buildingLevel']) for p in full['planets']
                    if p['dissonant']]==worlds
            print(key,'abandoned',abandoned,'uncharted',empty,worlds,flush=True)
        assert full==first
    finally:
        engine.provider.close()
        engine.model.close()


def live_stages():
    """Compare the staged protocol with full direct calls in a real worker."""
    from src.adapters.region import check_proof
    from src.search.verify import parse
    from tests.live import require_live
    source=require_live()
    worker=source.provider
    try:
        keys=[(-726,-103,2015,n) for n in (1,29,76,121,122,123,167,222,285,471,524,525,767)]
        keys.extend(parse(code)[0] for code in ('302FC6BB4403','1158C5BB6403','326CCE544238',
                                               '503EDDB6B064','60A7997DFD2A'))
        baseline=[source.confirm(key) for key in keys]
        batch=[]
        worker.scan(keys,lambda i,row:batch.append((i,row)))
        assert len(batch)==len(keys)
        for index,(ordinal,scan) in enumerate(batch):
            key=keys[index]
            assert ordinal==index and scan['address']==key
            check_proof(key,scan)
            assert not {'flightEmitters','parts','colours'}.intersection(scan)
            resolved=worker.resolve(scan)
            assert 'flightEmitters' not in resolved
            assert resolved==source.base(key)
            assert all(baseline[index][k]==v for k,v in resolved.items())
            assert worker.resolve(scan)==baseline[index],key
        print('direct / staged evidence consistent',len(keys),flush=True)
    finally:
        worker.close()
        source.model.close()


def live_check():
    from tests.live import require_live
    engine=require_live()
    try:
        for xyz,total in [((568,-50,1348),523),((1911,119,1911),219),((-726,-103,2015),525)]:
            for i in (1,121,122,total-1,total,total+1,620):
                key=(*xyz,i)
                row=engine.base(key)
                assert row['normalCount']==total,(key,row)
                assert row['valid']==(i<total and i not in (121,122)),(key,row)
                if not row['valid']:
                    assert not row['hasInterceptor'] and row['seed'] is None
                    assert not engine.confirm(key)['valid']
            print(xyz,total,'max portal',total-1,flush=True)
        for key in [(0,0,0,1),(-2048,0,50,1),(1,-128,2,1),(5,0,-2048,1)]:
            assert not engine.base(key)['valid'],key
    finally:
        engine.provider.close()
        engine.model.close()
