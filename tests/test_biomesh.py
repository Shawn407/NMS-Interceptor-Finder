"""Living ship model regressions. CLI checks are explicit. Native tests skip without assets."""
import unittest

from src.engine import biomesh


class BioMesh(unittest.TestCase):
    def test_material_choice_is_taken_from_the_current_sampler(self):
        choices = [{'name':'3','weight':1}, {'name':'2','weight':1}]
        self.assertIs(biomesh._chosen(choices,'2'), choices[1])
        self.assertIs(biomesh._chosen(choices,None), choices[0])
        self.assertIsNone(biomesh._chosen(choices,''))
        self.assertEqual(biomesh._chosen([{'name':'','weight':1}], '')['name'], '')

    def test_reject_invalid_seed(self):
        for value in ('0x', '-1', 'invalid', True, -42, 1<<64, '01'*9):
            with self.assertRaises(ValueError):
                biomesh._seed(value)
        self.assertEqual(biomesh._seed('0xE949EC24E7B5A487'),0xE949EC24E7B5A487)
        self.assertEqual(biomesh._seed('E949EC24E7B5A487'),0xE949EC24E7B5A487)
        self.assertIsNone(biomesh._seed(None))

    def test_export_duplicates_are_suppressed_only_with_identical_geometry(self):
        mesh = dict(path=('hat','hatLOD0'), material='outer', owner='hat',
                    positions=(1,2), indices=(2,1), normals=(1,1), uv=(0,1))
        shape = dict(mesh,path=('hat','hatLOD0Shape'))
        def same(a,b):
            return a == b
        self.assertEqual(list(biomesh._distinct([mesh,shape],same)),[mesh])
        self.assertEqual(list(biomesh._distinct([shape],same)),[shape])
        for different in [dict(shape,material='glow'),dict(shape,positions=(1,3)),dict(shape,uv=(1,0))]:
            self.assertEqual(list(biomesh._distinct([mesh,different],same)),[mesh,different])


FIELD = '0xE949EC24E7B5A487'
BODY, BELLY, CABIN = 'BioShip_Body','BioShip_Underbelly','BioShip_Cockpit'


def _packet(model, look, flying, seed):
    return model.request('bioMesh',selections=look['selections'],colours=look['colours'],
                         flying=flying,seed=seed)['batches']


def _summary(batches):
    from array import array
    from base64 import b64decode
    import math
    total = 0
    for b in batches:
        xyz = array('f',b64decode(b['positions'],validate=True))
        indices = array('I',b64decode(b['indices'],validate=True))
        assert xyz and not len(xyz)%3 and indices and not len(indices)%3
        assert max(indices)*3<len(xyz)
        assert len(b64decode(b['colors'],validate=True))==len(xyz)
        assert all(math.isfinite(n) and abs(n)<20 for n in xyz)
        if 'alpha' in b:
            assert len(b64decode(b['alpha'],validate=True))*3==len(xyz)
        total += len(xyz)//3
    return total


class NativeBioMesh(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from src.adapters.installation import find_game
        from src.adapters.private import LocalModel
        if not find_game():
            raise unittest.SkipTest('生物船实拍需要本机只读安装文件')
        cls.model = LocalModel(Path(__file__).resolve().parents[1]/'src'/'engine')
        cls.addClassCleanup(cls.model.close)
        cls.catalogue = cls.model.request('bioCatalogue')
        cls.ship = cls.model.request('bioBatch',seeds=[FIELD])['items'][0][1]
        cls.flying = _packet(cls.model,cls.ship,True,FIELD)

    def test_real_field_ship_landing_and_flight(self):
        from base64 import b64decode
        parked = _packet(self.model,self.ship,False,FIELD)
        self.assertGreater(_summary(self.flying),_summary(parked))
        paths = {s['path'] for s in self.ship['selections']}
        self.assertEqual({b['path'] for b in self.flying if b['path']},paths)
        for batches in (self.flying,parked):
            self.assertEqual({p for b in batches for p in b['channels']},{BODY,BELLY,CABIN})
            pulse = [b for b in batches if b['material'].startswith('PULSELINESMAT')]
            self.assertGreater(len(pulse),0)
            self.assertTrue(all(b['glow'] and b['channels']==[BELLY] for b in pulse))
            flash = next(b for b in batches if 'BIOSHIPFLASH' in b['material'])
            alpha = b64decode(flash['alpha'])
            self.assertLess(min(alpha),max(alpha))
            self.assertLess(max(alpha),255)
        def limb(batches):
            return next(b['positions'] for b in batches if b['path']=='_FEET_')
        self.assertNotEqual(limb(self.flying),limb(parked))
        self.assertTrue(any('ENGINEJET' in b['material'] for b in self.flying))
        self.assertFalse(any('ENGINEJET' in b['material'] for b in parked))

    def test_palette_changes_shading_and_preserves_shape(self):
        rows = {r['path']:r for r in self.catalogue['rows']}
        for key in (BODY,BELLY,CABIN):
            changed = self.ship['colours'].copy()
            changed[key] = next(o['optionId'] for o in rows[key]['options'] if o['optionId']!=changed[key])
            preview = _packet(self.model,dict(self.ship,colours=changed),True,FIELD)
            changes = {b['material'] for a,b in zip(self.flying,preview,strict=True)
                       if a['colors']!=b['colors']}
            self.assertTrue(changes,key)
            for a,b in zip(self.flying,preview,strict=True):
                self.assertEqual(a['positions'],b['positions'])
                if key not in b['channels']:
                    self.assertEqual(a['colors'],b['colors'])

    def test_unseeded_presets_are_visible_and_have_no_exporter_duplicates(self):
        for doc in self.catalogue['presets']:
            batches = _packet(self.model,doc,True,None)
            self.assertGreater(_summary(batches),10000)
            keys = [(b['positions'],b['indices'],b['material']) for b in batches]
            self.assertEqual(len(keys),len(set(keys)))


def native_check():
    """Read the actual point seeds. Render all strict samples plus every selectable branch."""
    import json
    import subprocess
    from src.adapters.bootstrap import verified_executable
    from tests.live import require_live, _close
    source = require_live()
    try:
        model = source.model
        exe = verified_executable(source.provider.root)
        rows = {r['path']:r for r in model.request('bioCatalogue')['rows'] if r['kind']=='part'}
        targets = {o['optionId'] for r in rows.values() for o in r['options']}
        empty = {o['optionId'] for r in rows.values() for o in r['options'] if o['empty']}
        wanted = set(targets)
        strict = set()
        seen = {}
        for portal,count in [('202FC6BB4403',1043),('402FC6BB4403',1817)]:
            ans = subprocess.check_output([exe,'locate','living'],input=json.dumps(
                dict(portal=portal,dimension=1)).encode()+b'\n',timeout=30)
            hits = [r for r in map(json.loads,ans.splitlines()) if r['event']=='item']
            assert len(hits)==count
            four = [r['seed'] for r in hits if r['shape'] in ('square','T','L','Z','I')]
            if count==1043:
                assert len(four)==7
            else:
                assert FIELD in four
            strict.update(four)
            for i in range(0,len(hits),128):
                seeds = [r['seed'] for r in hits[i:i+128]]
                for seed,look in model.request('bioBatch',seeds=seeds)['items']:
                    choices = {s['optionId'] for s in look['selections']}
                    if seed in strict or choices&wanted:
                        seen[seed]=look
                    wanted -= choices
        # The two natural sample planets contain no bare dorsal fin. Check
        # that editor-only case explicitly, without calling it a natural hit.
        designed = set()
        for opt in wanted:
            path = next(path for path,row in rows.items() if any(
                o['optionId']==opt and o.get('note') and o['empty'] for o in row['options']))
            look = model.request('bioDesign',selections=[dict(path=path,optionId=opt)],colours={})
            for pose in (False,True):
                preview = _packet(model,look,pose,None)
                assert _summary(preview)>10000 and path not in {b['path'] for b in preview}
            designed.add(opt)
        assert wanted==designed
        assert strict.issubset(seen)
        for seed,look in seen.items():
            expected = {s['path'] for s in look['selections'] if s['optionId'] not in empty|{'_FEET_E'}}
            for flying in (False,True):
                meshes = _packet(model,look,flying,seed)
                assert _summary(meshes)>10000
                assert {b['path'] for b in meshes if b['path']}==expected,seed
                assert any(CABIN in b['channels'] for b in meshes)==look['cockpitVisible']
        print('Editor-only',sorted(designed))
        print('Verified',len(targets)-len(designed),'options across',len(seen),'ships including',len(strict),
              'strict layouts, in flight and parked.')
    finally:
        _close(source)


if __name__=='__main__':
    from tests.live import optional_cli
    optional_cli(native_check)
