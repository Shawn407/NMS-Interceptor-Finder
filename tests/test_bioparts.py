"""Living appearance, independent of the separately installed CLI."""
from importlib.util import find_spec
from pathlib import Path
import unittest

from src.adapters.installation import find_game, verify_build
from src.adapters.private import LocalModel

FIELD = '0xE949EC24E7B5A487'
BODY, BELLY, CABIN = 'BioShip_Body', 'BioShip_Underbelly', 'BioShip_Cockpit'


class LivingParts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        game = find_game()
        if not game:
            raise unittest.SkipTest('生物船原生色板测试需要本机游戏资源')
        try:
            verify_build(game)
        except (OSError, ValueError) as exc:
            raise unittest.SkipTest('本机游戏构建尚未适配') from exc
        if any(find_spec(name) is None for name in ('hgpaktool','numpy','PIL','lz4','zstandard','pefile')):
            raise unittest.SkipTest('未安装本地只读模型库')
        cls.model = LocalModel(Path(__file__).resolve().parents[1] / 'src' / 'engine')
        cls.addClassCleanup(cls.model.close)
        cls.data = cls.model.request('bioCatalogue')
        cls.rows = {row['path']: row for row in cls.data['rows']}

    def test_native_groups_are_selectable_and_not_lod_aliases(self):
        self.assertEqual(len(self.rows), len(self.data['rows']))
        self.assertNotIn('_COCKPITS_', self.rows)
        self.assertEqual(len(self.rows['_COCKPIT_']['options']), 4)
        bare = next(o for o in self.rows['_TOPACC_']['options'] if o['empty'])
        self.assertIn('只预览', bare['note'])
        for row in self.rows.values():
            options = row['options']
            keys = [o['optionId'] for o in options]
            self.assertGreater(len(options), 1)
            self.assertEqual(len(keys), len(set(keys)))
            self.assertFalse(any('LOD' in k for k in keys))
            self.assertLessEqual(sum(o['empty'] for o in options), 1)
        for name, count in ((BODY, 16), (BELLY, 16), (CABIN, 8)):
            self.assertEqual(len(self.rows[name]['options']), count)
        for preset in self.data['presets']:
            saved = self.model.request('bioDesign', selections=preset['selections'], colours=preset['colours'])
            self.assertEqual(preset['selections'], saved['selections'])
            self.assertEqual(preset['colours'], saved['colours'])

    def test_native_tree_cleans_child_paths_after_changing_parents(self):
        def edit(pairs):
            return self.model.request('bioDesign', selections=[dict(path=p, optionId=v) for p,v in pairs.items()],
                                      colours={})
        default = edit({})
        self.assertTrue(default['selections'])
        self.assertEqual(set(default['colours']), {BODY,BELLY,CABIN})
        branched = edit({'_FEET_':'_FEET_E','_COCKPIT_':'_COCKPIT_C5'})
        chosen = {s['path']:s['optionId'] for s in branched['selections']}
        self.assertTrue({'_FRONTFEET_', '_BACKPEDALS_', '_TOPHAT_'} <= chosen.keys())
        chosen.update(_FEET_='_FEET_D', _COCKPIT_='_COCKPIT_B')
        changed = {s['path']:s['optionId'] for s in edit(chosen)['selections']}
        self.assertIn('_BACKFEET_', changed)
        self.assertFalse({'_FRONTFEET_', '_BACKPEDALS_', '_TOPHAT_'} & changed.keys())

    def test_confirmed_single_thruster_and_native_colours(self):
        look, = self.model.batch('bioBatch', [FIELD])
        selected = {s['path']: s['optionId'] for s in look['selections']}
        self.assertEqual(selected['_COCKPIT_'], '_COCKPIT_B')
        self.assertEqual(selected['_ENGINE_'], '_ENGINE_BREF')
        self.assertIn('长头', look['summary'])
        self.assertIn('单喷', look['summary'])
        self.assertEqual(look['colours'], {BODY:'50',BELLY:'16',CABIN:'4'})
        self.assertTrue(look['cockpitVisible'])
        for path, expected in ((BODY,'#4B3E27'),(BELLY,'#967B57'),(CABIN,'#708189')):
            options = {o['optionId']:o for o in self.rows[path]['options']}
            option = options[look['colours'][path]]
            self.assertEqual(option['hex'], expected)
            self.assertEqual('#%02X%02X%02X'%tuple(option['rgb']), expected)

    def test_palette_fast_path_against_unabridged_native_tables(self):
        import subprocess
        import sys
        engine = self.model.root
        code = """
import bioparts as b
import numpy as np
from shapes import textures as tx
from unittest.mock import patch
b.catalogue()
# Include the nonzero fixed point of the generator (carry K-1, low 0xffffffff).
for seed in (0, 1, 2**64-1, ((tx.K-1)<<32)|0xffffffff, 0xE949EC24E7B5A487, *range(91,107)):
    reference = tx.palette_table(seed)
    layers = tx.ship_look(seed,'living')['textures']
    cockpit = next((item['palette'] for item in layers if item['list']=='BIOSHIP'
                    and item['layer']=='BASEU'), None)
    with patch.object(tx,'read',side_effect=AssertionError('uncached material')), \\
         patch.object(tx.gamefiles,'read',side_effect=AssertionError('uncached descriptor')):
        look = b.appearance(seed)
    assert look['cockpitVisible'] == (cockpit==b.CABIN)
    for path,oid in look['colours'].items():
        palette = tx.PALETTE_NAMES.index(path)
        assert oid == str(reference[palette][1][0])
        assert b.rgb(path,oid) == tuple(np.rint(reference[palette][0][0][:3]*255))
"""
        subprocess.run([sys.executable,'-B','-c',
                        'import sys; sys.path[:0]=sys.argv[1:]'+code,engine,engine.parent/'adapters'],
                       cwd=engine,check=True,timeout=120)

    def test_parts_first_lookups_match_full_results_and_reject_bad_input(self):
        seeds = [f'0x{i:016X}' for i in range(128)] + [FIELD,FIELD]
        parts = self.model.batch('bioStructure', seeds)
        paints = self.model.batch('bioPaint', seeds)
        looks = self.model.batch('bioBatch', seeds)
        self.assertEqual({p['cockpitVisible'] for p in paints}, {True, False})
        for a,b,c in zip(parts,paints,looks,strict=True):
            self.assertNotIn('colours', a)
            self.assertEqual(dict(a,**b), c)
        for choices, colours in (([], {CABIN:'9'}), ([dict(path='_FEET_', optionId='_PIT_A')],{}),
                                 (parts[0]['selections']*2, {})):
            with self.assertRaisesRegex(RuntimeError,'ValueError'):
                self.model.request('bioDesign', selections=choices, colours=colours)
