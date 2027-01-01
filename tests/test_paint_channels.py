"""Palette identity stays independent of display labels and visible layer priority."""
import unittest

from src.adapters.private import _swatch_names
from src.core.paint import (FIXED, OVERLAY, PRIMARY, SECONDARY, annotate_sentinel,
                            colour_family, profile, visibility)
from src.core.match import evidence, match
from src.designer.workshop import Workshop
from tests.test_guidance import paint_shop


class ColourMath(unittest.TestCase):
    def test_srgb_d65_reference_values(self):
        for rgb, lab in [((0,0,0), (0,0,0)), ((255,255,255), (100,0,0)),
                         ((255,0,0), (53.24,80.09,67.20)), ((0,0,255), (32.30,79.19,-107.86))]:
            with self.subTest(rgb=rgb):
                info = profile(rgb)
                for actual, target in zip(info['lab'],lab,strict=True):
                    self.assertAlmostEqual(actual,target,delta=.015)
                self.assertEqual(info['rgb'],list(rgb))
        self.assertEqual(profile([0,128,0])['hsv'],[120.,100.,50.2])

    def test_dark_chromatic_sentinels_are_never_black(self):
        for rgb, label in [([27,12,33],'暗紫'), ([8,15,44],'暗蓝'), ([11,37,15],'暗绿'),
                           ([78,85,103],'暗蓝'), ([83,113,87],'暗绿'), ([92,91,98],'深灰'),
                           ([0,0,0],'纯黑'), ([29,29,29],'炭黑'), ([33,34,33],'炭黑')]:
            with self.subTest(rgb=rgb):
                info=profile(rgb)
                self.assertEqual(info['label'],label)
                self.assertEqual('黑色系'==info['family'],label in ('纯黑','炭黑'))
                self.assertEqual(colour_family({},dict(rgb=rgb)), info['family'])
        for rgb in [[0,0,1],[3,0,4],[0,4,0],[32,36,45]]:
            self.assertNotEqual(profile(rgb)['family'],'黑色系')

    def test_mutable_ui_metadata_does_not_alias_or_overwrite_index(self):
        opts=[dict(rgb=[213,226,241],index=i,optionId=str(i)) for i in (4,5)]
        row=dict(kind='colour',path=PRIMARY,options=opts)
        _swatch_names(row)
        self.assertNotEqual(opts[0]['name'],opts[1]['name'])
        for o in opts:
            self.assertEqual((o['hex'],o['family']),('#D5E2F1','白色系'))
            self.assertIn(o['tone'],o['name'])
        info=profile(opts[0]['rgb'])
        info['rgb'][0]=0
        self.assertEqual(profile(opts[1]['rgb'])['rgb'],[213,226,241])

    def test_bad_swatch_rejected(self):
        for bad in [(-1,0,0),(0,256,0),(0,0,True),(1.0,2,3),[0,0],[],None]:
            with self.assertRaises(ValueError):
                profile(bad)


class OverlayState(unittest.TestCase):
    def test_native_effects_and_fixed_detail(self):
        for i, state in enumerate(('隐藏','显示','局部','显示'),1):
            self.assertEqual(visibility(str(i)), {PRIMARY:state,SECONDARY:'显示' if i==4 else '隐藏',FIXED:'固定'})
        with self.assertRaises(ValueError):
            visibility('9')

    def setUp(self):
        rows=paint_shop().rows
        rows.append(dict(path='SENTINELPROC.BASE',name='基础纹理',kind='colour',requires={},
                         options=[dict(optionId='1',materialOnly=True)]))
        next(r for r in rows if r['path']==PRIMARY)['activeWhen']={'SENTINELPROC.BASE':['1']}
        annotate_sentinel(rows)
        self.app=Workshop(rows=rows)

    def test_changed_material_binding_requires_review(self):
        rows = paint_shop().rows
        with self.assertRaises(ValueError):
            annotate_sentinel(rows)

    def test_visibility_leaves_hidden_paint_available_for_preview_and_undo(self):
        doc=self.app(dict(action='init'))['skeleton']
        for path, value in ((PRIMARY,'6'),(OVERLAY,'1')):
            reply=self.app(dict(action='paint',path=path,values=[value],mode='must',
                                doc=doc,preview=True))
            doc=reply['doc']
        self.assertTrue(reply['guidance']['conflicts'])
        self.assertEqual(reply['selected'][PRIMARY],'6')
        fixed=self.app(dict(action='excludeOrange',doc=doc))
        self.assertFalse(fixed['guidance']['conflicts'])
        self.assertEqual(fixed['doc']['design'],doc['design'])
        self.assertEqual(fixed['guidance']['paint']['allowedOverlays'],['2','3','4'])
        self.assertEqual(self.app(dict(action='check',doc=doc))['guidance'],reply['guidance'])

    def test_swatch_gates_agree_for_grouped_and_direct_rules(self):
        for path,expected in ((PRIMARY, '234'),(SECONDARY,'4')):
            key=self.app.paths[path]['options'][6]['lockKey']
            for overlay in '1234':
                colours={path:self.app.bindings[path,'6'], OVERLAY:overlay, 'SENTINELPROC.BASE':'1'}
                row=evidence(dict(colours=colours),self.app.rows)
                for grouped in (True,False):
                    for mode in ('must','exclude','prefer'):
                        rule=dict(must=[OVERLAY+'='+overlay],exclude=[],absentGroups=[],prefer=[])
                        if grouped:
                            rule['paint']=[dict(path=path,mode=mode,keys=[key],weight=1)]
                        else:
                            rule[mode].append(dict(id=key,weight=1) if mode=='prefer' else key)
                        ok,score=match(rule,row)
                        visible=overlay in expected
                        with self.subTest(path=path,overlay=overlay,grouped=grouped,mode=mode):
                            self.assertEqual(ok, mode=='prefer' or visible==(mode=='must'))
                            if mode=='prefer':
                                self.assertEqual(score,float(visible))
                            conflicts=self.app.guidance.assess(rule,[])['conflicts']
                            self.assertEqual(bool(conflicts),mode=='must' and not visible)
