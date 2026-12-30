"""Tests for the reachability contract. live_check requires the read-only install."""
from pathlib import Path
import struct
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
        from src.adapters.region import building_levels
        ua=0x00700997dfd2a
        planets=[dict(index=1,biome='Lava',dissonant=True),dict(index=2,biome='Weird',dissonant=False)]
        slots=bytearray(2*0x58)
        heap=bytearray(0x8700)
        for j,(seed,biome,density,sentinel) in enumerate(((12,13,2,3),(100,7,4,2))):
            struct.pack_into('<Q',slots,j*0x58+0x20,seed)
            struct.pack_into('<iii',slots,j*0x58+0x30,biome,0,1)
            pos=(0x40,0x4330)[j]
            out=(0x200,0x4500)[j]
            struct.pack_into('<QQQ',heap,pos,ua|((j+1)<<52),seed,biome|(1<<16))
            struct.pack_into('<i',heap,pos+0x30,2)
            struct.pack_into('<i',heap,out+0x34fc,sentinel)
            struct.pack_into('<i',heap,out+0x3528,density)
        def read(address=ua,arena=heap):
            return building_levels(address,planets,slots,0x1000,arena,False,False)
        self.assertEqual(read(),['Mid','Weird'])
        with self.assertRaises(ValueError):
            read(ua+1)
        for broken in (heap[:-0x1000],heap+heap):
            with self.assertRaises(ValueError):
                read(arena=broken)
        for index in (0x40+8,0x40+0x30,0x4500+0x3528,0x200+0x34fc):
            broken=heap.copy()
            broken[index]=255
            with self.assertRaises(ValueError):
                read(arena=broken)
        slots[0x4e]=1
        with self.assertRaises(ValueError):
            read()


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
        from types import SimpleNamespace
        from unittest.mock import Mock
        from src.adapters.region import Stages
        key=(-726,-103,2015,167)
        worker=SimpleNamespace(build='test')
        engine=Stages(worker)
        engine.scan=Mock(return_value=dict(valid=True,hasInterceptor=True,
                       seed='0x000000000000002A',planets=[dict(dissonant=True)]))
        engine.resolve=Mock(return_value={'parts':['sample']})
        run=lambda op='scan',**args:engine.dispatch(dict(op=op,key=key,**args))
        with self.assertRaises(ValueError):
            run('resolve')
        for args in ({},{'normalCount':False},{'normalCount':1001},
                     {'normalCount':525,'seed':1}):
            with self.assertRaises(ValueError):
                run(**args)
        engine.scan.assert_not_called()
        run(normalCount=525)
        engine.resolve.assert_not_called()
        self.assertEqual(run('resolve'),{'parts':['sample']})
        engine.resolve.assert_called_once_with(42)
        with self.assertRaises(ValueError):
            run('resolve')
        run(normalCount=525)
        with self.assertRaises(ValueError):
            engine.dispatch(dict(op='resolve',key=(*key[:3],168)))
        with self.assertRaises(ValueError):
            run('resolve')
        for bad in [dict(op='warm',path='ignore'),dict(op='warmMap',key=key),
                    dict(op='map',key=key,normalCount=525),dict(op='map',key=key[:3]),
                    dict(op='recheck',key=(*key[:3],True),normalCount=525)]:
            with self.assertRaises(ValueError):
                engine.dispatch(bad)

    def test_cached_ghost_does_not_boot_an_emulator(self):
        from src.adapters.region import Stages
        from types import SimpleNamespace
        engine=Stages(SimpleNamespace(build='test'))
        for op in ('scan','recheck'):
            for index in (523,620,767):
                row=engine.dispatch(dict(op=op,key=(568,-50,1348,index),normalCount=523))
                self.assertIs(row['valid'],False)
                self.assertIsNone(row['seed'])
                self.assertEqual(row['normalCount'],523)
                self.assertIn('522',row['reason'])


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


def _metadata_check(region_path):
    """Only in the isolated, digest-checked environment. No files are extracted."""
    import runpy
    import worker
    worker.validate()
    from shapes.gamemeta import exe_meta,MEMBER_SIZE
    module=runpy.run_path(region_path)
    biomes,levels=module['_BIOMES'],module['_LEVELS']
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
    import subprocess
    from src.adapters.private import helper_digest,PACKAGE_ID
    from tests.live import checked_engine
    root=checked_engine()
    if helper_digest(root)!=PACKAGE_ID:
        raise ValueError('本机引擎校验不符')
    test=Path(__file__).resolve()
    runner="import runpy,sys; runpy.run_path(sys.argv[1])['_metadata_check'](sys.argv[2])"
    subprocess.run([root/'env/Scripts/python.exe','-E','-s','-B','-X','utf8','-c',runner,
                    test,test.parents[1]/'src/adapters/region.py'],cwd=root,check=True,timeout=60)


def live_planets():
    """Check a fresh confirm, different slot counts, excluded systems, then replay."""
    from src.adapters.private import Private
    from tests.live import checked_engine
    root=checked_engine()
    engine=Private(root)
    try:
        region=(-726,-103,2015)
        first=engine.confirm((*region,167))
        for key,abandoned,empty,worlds in [
                ((*region,29),False,False,[(2,'Dead','Dead')]),
                ((*region,76),False,False,[(5,'Weird','Weird')]),
                ((*region,123),False,True,[(2,'Red','Mid')]),
                ((*region,285),True,False,[(5,'Blue','Mid')]),
                ((*region,222),False,False,[(1,'Frozen','Mid'),(2,'Lush','Mid')]),
                ((*region,471),False,True,[(1,'Green','Mid')]),
                ((100,-35,-1173,62),False,False,[(2,'Weird','Weird'),(5,'Lush','Mid')]),
                ((417,37,-162,20),False,False,[(2,'Green','Mid'),(5,'Radioactive','Mid')]),
                ((417,37,-162,308),False,False,[(3,'Blue','Mid')]),
                ((*region,167),False,False,[(6,'Lava','Mid')])]:
            base=engine.base(key)
            full=engine.confirm(key)
            for row in (base,full):
                assert row['valid'] and row['abandoned'] is abandoned and row['uncharted'] is empty
                assert row['inhabited'] is not empty and row['hasInterceptor']==(not abandoned and not empty)
            assert not base['planets'] and all(p['buildingLevel'] for p in full['planets'])
            assert [(p['index'],p['biome'],p['buildingLevel']) for p in full['planets']
                    if p['dissonant']]==worlds
            print(key,'abandoned',abandoned,'uncharted',empty,worlds,flush=True)
        assert full==first
    finally:
        engine.close()


def live_stages():
    """Compare the staged protocol with full direct calls in a real worker."""
    from src.adapters.private import Private,helper_digest,PACKAGE_ID,BUILD
    from src.adapters.region import check_proof
    from src.search.verify import parse
    from tests.live import checked_engine
    root=checked_engine()
    assert helper_digest(root)==PACKAGE_ID
    worker=Private(root)
    try:
        assert worker.request('warmMap')=={'build':BUILD}
        assert worker.request('warm')=={'build':BUILD}
        keys=[(-726,-103,2015,n) for n in (1,29,76,121,122,123,167,222,285,471,524,525,767)]
        keys.extend(parse(code)[0] for code in ('302FC6BB4403','1158C5BB6403','326CCE544238',
                                               '503EDDB6B064','60A7997DFD2A'))
        # Collect the reference before the first staged recheck prepares
        # any geometry caches in this process.
        baseline={key:worker.confirm(key) for key in keys}
        for key in keys:
            count=worker.request('map',key=key)['normalCount']
            args=dict(key=key,normalCount=count)
            scan=worker.request('scan',**args)
            check_proof(key,scan)
            assert 'flightEmitters' not in scan and 'parts' not in scan and 'colours' not in scan
            resolve={}
            if scan['hasInterceptor'] and any(p['dissonant'] for p in scan['planets']):
                resolve=worker.request('resolve',key=key)
                assert 'flightEmitters' not in resolve
            direct=baseline[key]
            assert count==direct['normalCount']
            for field in ('valid','inhabited','hasInterceptor','seed','build','reason'):
                assert scan[field]==direct[field],(key,field)
            if scan['hasInterceptor']:
                assert scan['planets']==direct['planets']
            if resolve:
                assert all(value==direct[k] for k,value in resolve.items())
                checked=worker.request('recheck',**args)
                checked['address']=tuple(checked['address'])
                assert checked==direct,key
        print('direct / staged evidence consistent',len(keys),flush=True)
    finally:
        worker.close()


def live_check():
    from src.adapters.private import Private
    from tests.live import checked_engine
    root=checked_engine()
    engine=Private(root)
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
        engine.close()
