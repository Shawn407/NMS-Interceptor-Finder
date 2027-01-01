"""Workshop guidance uses the active descriptor, never stored search samples."""
from copy import deepcopy
import unittest

from src.core.design import blank, normalize
from src.core.guidance import hard_count
from src.core.match import evidence, match
from src.designer.workshop import Workshop
from tests.test_guided import OVERLAY, PAINT, palette


PRIMARY = 'Paint.Primary'


def paint_shop():
    # Count indices, not the number of visually distinct colours.
    rows = Workshop().rows
    overlay = next(row for row in rows if row['path'] == OVERLAY)
    overlay['options'][-1]['paintChannel'] = PAINT
    for path, title in ((PRIMARY, '主漆'), (PAINT, '副漆')):
        channel = path.split('.')[1]
        options = [dict(optionId=str(i), palette='Paint', channel=channel, index=i,
                        regions=['机身'], rgb=[i, 0, 0]) for i in range(64)]
        rows.append(dict(kind='colour', path=path, name=title, requires={}, options=options,
                         activeWhen={OVERLAY: ['4']} if path == PAINT else {}))
    return Workshop(rows=rows)


class OverlayPreviewTests(unittest.TestCase):
    def setUp(self):
        rows = paint_shop().rows
        self.base = 'SENTINELPROC.BASE'
        rows.append(dict(path=self.base, name='基础纹理', kind='colour', requires={},
                         options=[dict(optionId='1', materialOnly=True)]))
        next(r for r in rows if r['path'] == PRIMARY)['activeWhen'] = {self.base: ['1']}
        self.app = Workshop(rows=rows)
        self.doc = self.app(dict(action='init'))['skeleton']

    def edit(self, path, *ids, mode='any', preview=True):
        result = self.app(dict(action='paint', doc=self.doc, path=path, values=list(ids),
                               mode=mode, preview=preview))
        self.doc = result['doc']
        return result

    def test_overlay_labels_require_known_materials(self):
        def effects(app):
            return [o.get('effect') for o in app.paths[OVERLAY]['options']]
        for effect, keyword in zip(effects(self.app), ('橙', '银灰', '黑', '副漆'), strict=True):
            self.assertIn(keyword, effect or '')
        self.assertFalse(any(effects(palette())))
        self.assertFalse(any(effects(Workshop())))

    def test_material_titles_preserve_ids_and_bindings(self):
        opts = self.app.paths[OVERLAY]['options']
        self.assertEqual([o['name'] for o in opts],
                         ['1 · 固定哨兵橙', '2 · 主色拼银灰', '3 · 暗黑机甲', '4 · 双色分区'])
        for i, option in enumerate(opts, 1):
            self.assertEqual(option['optionId'], str(i))
            self.assertEqual(option['lockKey'], OVERLAY + '=' + str(i))
            self.assertIn(option['name'], self.app.keys[option['lockKey']])

    def test_overlay_guidance_uses_hard_conditions_not_the_preview(self):
        info = self.edit(OVERLAY, '1')['guidance']['paint']
        self.assertEqual(info['allowedOverlays'], list('1234'))
        self.assertFalse(info['canExcludeOrange'])
        self.assertFalse(info['orangeHint'])
        self.edit(PRIMARY, '6', mode='must')
        for mode, ids, allowed in [
                ('must', '1', '1'), ('must', '2', '2'), ('must', '3', '3'), ('must', '4', '4'),
                ('must', '14', '14'), ('exclude', '124', '3'), ('exclude', '3', '124'),
                ('prefer', '3', '1234'), ('any', '2', '1234')]:
            with self.subTest(mode=mode, ids=ids):
                info = self.edit(OVERLAY, *ids, mode=mode)['guidance']['paint']
                self.assertEqual(info['allowedOverlays'], list(allowed))
                self.assertEqual(info['canExcludeOrange'], '1' in allowed)
                self.assertEqual('橙' in info['orangeHint'], '1' in allowed)
        info = self.edit(PAINT, '30', mode='must')['guidance']['paint']
        self.assertTrue(info['canExcludeOrange'])
        info = self.edit(PRIMARY, '6', mode='prefer')['guidance']['paint']
        self.assertFalse(info['canExcludeOrange'])

    def exclude(self, expected):
        before = deepcopy(self.doc)
        after = self.app(dict(action='excludeOrange', doc=self.doc))
        self.assertEqual(before, self.doc)
        self.assertEqual(before['design'], after['doc']['design'])
        self.assertEqual(after['doc'], normalize(after['doc']))
        self.assertFalse(after['errors'] + after['invalid'])
        self.assertEqual(after['guidance']['paint']['allowedOverlays'], list(expected))
        self.assertFalse(after['guidance']['paint']['canExcludeOrange'])
        self.assertFalse(after['guidance']['paint']['orangeHint'])
        self.assertEqual(self.app(dict(action='excludeOrange', doc=after['doc'])), after)
        # Evaluate the resulting design using the actual matcher's individual and grouped rules.
        for oid in '1234':
            colours = dict(after['doc']['design']['colours'], **{OVERLAY: oid})
            facts = evidence(dict(colours=colours), self.app.rows)
            self.assertEqual(match(after['doc']['filter'], facts)[0], oid in expected)
        return after['doc']['filter']

    def test_exclude_fixed_orange_with_legacy_locks(self):
        self.edit(PRIMARY, '6')
        self.edit(OVERLAY, '1')
        rule = self.doc['filter']
        primary = self.app.paths[PRIMARY]['options'][6]['lockKey']
        rule.update(must=[primary, OVERLAY + '=1'], exclude=[OVERLAY + '=3'], matchMode='exact')
        self.assertTrue(self.app(dict(action='check', doc=self.doc))['guidance']['paint']['canExcludeOrange'])
        after = self.exclude('24')
        self.assertEqual(after['must'], [primary])
        self.assertIn(OVERLAY + '=3', after['exclude'])
        self.assertEqual(after['matchMode'], 'constraints')

    def test_remove_legacy_orange_lock_keeps_other_members_of_a_modern_set(self):
        self.edit(PRIMARY, '6', mode='must')
        self.edit(OVERLAY, '1', '2', '3', mode='must')
        self.doc['filter']['must'].append(OVERLAY + '=1')
        self.doc['filter']['exclude'].append(OVERLAY + '=3')
        self.exclude('2')

    def test_exclude_orange_in_paint_sets(self):
        self.edit(PRIMARY, '3', '6', mode='must')
        for mode, ids, expected in [
                ('any', '1', '234'), ('must', '1', '234'), ('must', '134', '34'),
                ('exclude', '24', '3'), ('prefer', '1', '234'), ('prefer', '12', '234')]:
            with self.subTest(mode=mode, ids=ids):
                self.edit(OVERLAY, *ids, mode=mode)
                after = self.exclude(expected)
                if mode == 'prefer' and ids == '12':
                    pref = next(g for g in after['paint'] if g['path'] == OVERLAY)
                    self.assertEqual(pref['mode'], 'prefer')
                    self.assertEqual(pref['keys'], [OVERLAY + '=2'])

    def test_stops_before_excluding_the_last_permitted_layer(self):
        self.edit(PRIMARY, '6', mode='must')
        result = self.edit(OVERLAY, '2', '3', '4', mode='exclude')
        info = result['guidance']['paint']
        self.assertFalse(info['canExcludeOrange'])
        self.assertIn('放开', info['orangeHint'])
        self.assertEqual(result, self.app(dict(action='excludeOrange', doc=self.doc)))

    def test_overlays_keep_selected_swatch_and_multiple_choices(self):
        for ids in [('6',), ('3', '6'), ('6', '30')]:
            self.edit(PRIMARY, *ids, mode='must')
            original = deepcopy(self.doc['filter'])
            for layer in '1234':
                result = self.edit(OVERLAY, layer)
                self.assertEqual(result['selected'][self.base], '1')
                self.assertEqual(result['selected'][OVERLAY], layer)
                self.assertEqual(self.doc['design']['colours'][PRIMARY]['index'], int(ids[-1]))
                self.assertEqual(self.doc['filter'], original)
                self.assertFalse(result['errors'] + result['invalid'])

    def test_swatches_can_be_prepared_before_their_layer_is_visible(self):
        self.edit(OVERLAY, '4')
        self.edit(PAINT, '6')
        self.edit(OVERLAY, '2')
        result = self.edit(PAINT, '30', mode='must')
        self.assertIn(PAINT, result['inactive'])
        self.assertEqual(result['selected'][OVERLAY], '2')
        self.assertIn('副漆', result['guidance']['warnings'][0])
        result = self.edit(OVERLAY, '4')
        self.assertNotIn(PAINT, result['inactive'])
        self.assertEqual(result['selected'][PAINT], '30')
        self.assertEqual(self.doc['design']['colours'][PAINT]['index'], 30)
        self.assertEqual(self.app(dict(action='check', doc=self.doc))['selected'], result['selected'])

    def test_rule_edit_is_independent_of_preview_and_reset(self):
        self.edit(PRIMARY, '6')
        self.edit(PRIMARY, '30', mode='exclude', preview=False)
        self.assertEqual(self.doc['design']['colours'][PRIMARY]['index'], 6)
        self.assertNotIn(PRIMARY, self.edit(PRIMARY)['selected'])
        self.assertNotIn('paint', self.doc['filter'])
        with self.assertRaises(ValueError):
            self.edit(PAINT, '999')

    def test_appearance_warnings_are_not_impossible_search_rules(self):
        self.edit(PRIMARY, '6', mode='must')
        def warnings(*ids, mode='must'):
            result = self.edit(OVERLAY, *ids, mode=mode)
            self.assertFalse(result['errors'] + result['guidance']['conflicts'])
            return ''.join(result['guidance']['warnings'])
        self.assertIn('色号', warnings('1'))
        self.assertIn('橙', warnings('1'))
        self.assertNotIn('黑', warnings('1'))
        self.assertIn('黑', warnings('3'))
        self.assertNotIn('橙', warnings('3'))
        self.assertIn('橙', warnings('1', '2', '3'))
        self.assertIn('黑', warnings('1', '2', '3'))
        self.assertFalse(warnings('1', '3', mode='exclude'))
        self.assertFalse(warnings('2', '4'))
        self.assertIn('橙', warnings('2', mode='prefer'))
        self.edit(PAINT, '30', mode='must')
        self.assertNotIn('橙', warnings('1', '4'))


class GuidanceTests(unittest.TestCase):
    def setUp(self):
        self.app = paint_shop()
        self.doc = self.app(dict(action='init'))['skeleton']

    def apply(self, action='check', **args):
        result = self.app(dict(action=action, doc=self.doc, **args))
        self.doc = result['doc']
        self.assertEqual(result['guidance']['hardCount'], hard_count(self.doc['filter']))
        return result['guidance']

    def paint(self, path, *ids, mode='must'):
        return self.apply('paint', path=path, values=list(ids), mode=mode)

    def lock(self, oid):
        return self.apply('attitude', path=self.app.ids[oid][0], value=oid, mode='must', assembly=True)

    def test_only_hard_conditions_count_and_no_saved_metadata(self):
        self.assertEqual(self.apply()['level'], '轻松')
        self.paint(PAINT, '0', mode='prefer')
        self.doc['filter']['prefer'].append(dict(id='eye.single', weight=9))
        guide = self.apply()
        self.assertEqual((guide['level'], guide['hardCount'], guide['factors']), ('轻松', 0, []))
        self.assertFalse(guide['canRelax'])
        self.assertFalse(guide['warnings'])
        self.assertEqual(normalize(self.doc), self.doc)
        self.assertEqual(self.apply(), guide)

    def test_dependent_choices_share_ancestors(self):
        self.lock('_WINGS_V')
        self.lock('_WINGSO_OFLIP')
        self.lock('_EXTRAWINGS_TOPS4Q')
        self.lock('_TYPE_BLACK1Q')
        self.lock('_WINGSU_LEGS')
        self.assertEqual(self.paint(PRIMARY, '1')['level'], '适中')
        # The fin and lower wing already require the main wing and folding wing.
        self.doc['filter']['must'] = self.doc['filter']['must'][-2:]
        self.assertEqual(self.apply()['level'], '适中')
        self.assertEqual(self.paint(PRIMARY, '1', '2', '3', '4')['level'], '轻松')
        self.assertEqual(self.paint(PRIMARY, '1')['hardCount'], 3)
        self.assertEqual(self.paint(OVERLAY, '4')['level'], '稀有')

    def test_material_gate_and_same_index(self):
        self.paint(PRIMARY, '5')
        result = self.paint(PAINT, '6')
        self.assertIn('副漆', result['warnings'][0])
        self.assertEqual(result['level'], '极难')
        result = self.paint(OVERLAY, '4')
        self.assertFalse(result['warnings'])
        self.assertTrue(any('副漆' in line for line in result['factors']))
        self.assertLessEqual(len(result['factors']), 3)
        self.assertTrue(self.paint(OVERLAY, '4', '3')['warnings'])
        conflict = self.paint(OVERLAY, '1', '3')
        self.assertEqual(conflict['level'], '存在冲突')
        self.assertIn('副漆', conflict['conflicts'][0])
        self.assertFalse(conflict['warnings'])
        self.assertEqual(self.paint(OVERLAY, '4', mode='exclude')['level'], '存在冲突')
        self.assertFalse(self.paint(OVERLAY, '1', mode='exclude')['conflicts'])
        result = self.paint(PAINT, '5')
        self.assertIn('副漆', result['conflicts'][0])
        self.assertFalse(self.paint(PAINT, '5', '6')['conflicts'])

    def test_nonstandard_catalogue_gate_and_exclusion(self):
        self.app = palette()
        self.doc = blank()
        self.assertTrue(self.paint(PAINT, '2')['warnings'])
        self.assertFalse(self.paint(OVERLAY, '1', mode='exclude')['warnings'])
        self.assertTrue(self.paint(OVERLAY, '4', mode='exclude')['conflicts'])
        self.assertFalse(self.paint(PAINT, '2', mode='prefer')['warnings'])

    def test_must_child_conflicting_parent_and_empty(self):
        self.lock('_WINGSO_OFLIP')
        self.lock('_EXTRAWINGS_TOPS4Q')
        f = self.doc['filter']
        f['must'] = f['must'][-1:]
        f['absentGroups'] = ['slot:wing/_WINGS_V/upper']
        guide = self.apply()
        self.assertEqual(guide['level'], '存在冲突')
        self.assertIn('上翼', guide['conflicts'][0])
        self.assertIn('加长翼', guide['conflicts'][0])
        self.assertNotIn('_WINGS', str(guide))
        self.assertFalse(self.apply('relax')['conflicts'])
        self.doc['filter'].update(must=['part:wing=_WINGS_H', 'part:wing/_WINGS_V/lower=_WINGSU_LEGS'])
        self.assertTrue(self.apply()['conflicts'])
        self.assertFalse(self.apply('relax')['conflicts'])

    def test_legacy_semantic_and_path_mix(self):
        self.lock('_SKIRT_A')
        self.doc['filter']['must'].append('body.spine')
        self.assertTrue(self.apply()['conflicts'])
        self.assertFalse(self.apply('relax')['conflicts'])
        self.doc['filter'].update(must=['landing.tank'], absentGroups=['wing.lowerSurface'])
        self.assertFalse(self.apply()['conflicts'])

    def test_relax_keeps_shape_and_preferences_and_reversible(self):
        self.doc['filter']['prefer'] = [dict(id='eye.single', weight=4)]
        self.doc['filter']['exclude'] = ['jaw.twinFang']
        for oid in ('_WINGS_V', '_WINGSO_NULL', '_WINGSU_LEGS', '_SKIRT_A',
                    '_AFRONT_SNOUT2', '_ASIDES_A2', '_SIDEENGINES_A2'):
            self.lock(oid)
        self.doc['filter']['must'].append('jets.5')
        self.paint(PRIMARY, '2', '3')
        self.paint(PAINT, '5')
        self.paint(OVERLAY, '1')
        before = self.app(dict(action='check', doc=self.doc))
        self.assertTrue(before['guidance']['canRelax'])
        self.assertTrue(any('5' in w for w in before['guidance']['warnings']))
        snapshot = deepcopy(before)
        after = self.app(dict(action='relax', doc=before['doc']))
        self.assertEqual(before, snapshot)
        self.assertEqual(before['doc']['design'], after['doc']['design'])
        self.assertEqual(before['selected'], after['selected'])
        self.assertFalse(after['errors'] + after['guidance']['conflicts'])
        rule = after['doc']['filter']
        self.assertIn('part:wing=_WINGS_V', rule['must'])
        self.assertIn('part:wing/_WINGS_V/lower=_WINGSU_LEGS', rule['must'])
        self.assertEqual(rule['absentGroups'], ['slot:wing/_WINGS_V/upper'])
        self.assertEqual([g['mode'] for g in rule['paint']], ['must', 'prefer', 'prefer'])
        self.assertEqual(len(rule['paint'][0]['keys']), 2)
        self.assertEqual(rule['exclude'], ['jaw.twinFang'])
        self.assertIn(dict(id='eye.single', weight=4), rule['prefer'])
        self.assertTrue(any(p['id'].endswith('_AFRONT_SNOUT2') for p in rule['prefer']))
        self.assertNotIn('jets.5',rule['must'])
        self.assertFalse(any(p['id'].startswith('jets.') for p in rule['prefer']))
        self.assertIn('jets.5',snapshot['doc']['filter']['must'])
        self.assertFalse(after['guidance']['canRelax'])
        self.assertEqual(self.app(dict(action='relax', doc=after['doc'])), after)
        self.assertEqual(self.app(dict(action='check', doc=snapshot['doc'])), before)

    def test_preserve_core_with_five_slot_budget(self):
        self.lock('_WINGS_V')
        self.lock('_WINGSO_NULL')
        self.lock('_WINGSU_NULL')
        self.lock('_SKIRT_B')
        self.lock('_TOPFLAP_NULL')
        self.apply('shape')
        self.paint(PRIMARY, '4')
        self.assertGreater(hard_count(self.doc['filter']), 5)
        result = self.apply('relax')
        self.assertLessEqual(result['hardCount'], 5)
        self.assertEqual(self.doc['filter']['paint'][0]['mode'], 'must')
        self.assertIn('wing.upperSurface', self.doc['filter']['absentGroups'])
        self.assertFalse(result['canRelax'])

    def test_demotion_to_prefer_empty(self):
        self.lock('_TOPFLAP_NULL')
        self.apply('relax')
        self.assertIn(dict(id='empty:flap', weight=1), self.doc['filter']['prefer'])
        self.assertFalse(self.doc['filter']['absentGroups'])
