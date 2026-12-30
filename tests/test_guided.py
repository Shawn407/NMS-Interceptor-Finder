"""Guided workshop and set filters. Synthetic swatches never stand in for live systems."""
from copy import deepcopy
import unittest

from src.core.design import blank,normalize
from src.core.match import evidence,match,missing_hard
from src.designer.workshop import Workshop


OVERLAY='SENTINELPROC.OVERLAY'
PAINT='Paint.Alternative1'


def palette():
    options=[dict(optionId=str(i),rgb=rgb,material=OVERLAY,palette='Paint',channel='Alternative1',
                  regions=['panel'],index=i) for i,rgb in enumerate(([250,0,0],[180,15,15],[0,30,255]))]
    return Workshop(rows=[
        dict(kind='colour',path=OVERLAY,requires={},options=[
            dict(optionId='1',materialOnly=True),dict(optionId='4',materialOnly=True,paintChannel=PAINT)]),
        dict(kind='colour',path=PAINT,requires={},activeWhen={OVERLAY:['4']},options=options)])


class Guided(unittest.TestCase):
    def setUp(self):
        self.app=Workshop()
        self.doc=self.app(dict(action='init'))['skeleton']

    def select(self,oid,mode):
        result=self.app(dict(action='attitude',path=self.app.ids[oid][0],value=oid,
                             mode=mode,doc=self.doc,assembly=True))
        self.assertFalse(result['errors']+result['invalid'])
        self.doc=result['doc']
        return result

    def test_stages(self):
        self.assertEqual({r['stage'] for r in self.app.rows},set(range(1,7)))
        for oid,stage in [('_LIGHTS_H',1),('_WINGS_V',2),('_WINGSO_NULL',2),('_WINGSU_LEGS',3),
                          ('_JETBOT_A',3),('_UNDERWING_A',4),('_ENGINE_A',5),('_TOPFLAP_NULL',5)]:
            row=self.app.paths[self.app.ids[oid][0]]
            self.assertEqual(row['stage'],stage,oid)
            self.assertEqual(row['emptyIds'],[o['optionId'] for o in row['options'] if o.get('empty')])

    def test_empty_and_replacement(self):
        path=self.app.ids['_WINGSU_NULL'][0]
        state=self.select('_WINGSU_NULL','must')
        self.assertEqual(state['attitudes'][path],dict(mode='must',value='_WINGSU_NULL'))
        self.assertEqual(state['selected'][path],'_WINGSU_NULL')
        rule=self.doc['filter']
        self.assertTrue(rule['absentGroups'])
        self.assertFalse(rule['must'])
        def facts(doc):
            return evidence(dict(selections=doc['design']['selections']),self.app.rows)
        self.assertIs(match(rule,facts(self.doc))[0],True)
        self.assertIsNone(match(rule,evidence({},self.app.rows))[0])
        self.select('_WINGSU_NULL','prefer')
        soft=self.doc['filter']
        self.assertEqual(match(soft,facts(self.doc)),(True,1))
        self.select('_WINGSU_LEGS','must')
        self.assertIs(match(rule,facts(self.doc))[0],False)
        self.assertEqual(match(soft,facts(self.doc)),(True,0))
        self.assertFalse(self.doc['filter']['prefer']+self.doc['filter']['absentGroups'])
        self.assertEqual(self.doc['filter']['must'],['part:'+path+'=_WINGSU_LEGS'])
        self.select('_WINGSU_LEGS','any')
        self.assertEqual(self.doc['filter'],blank()['filter'])

    def test_branch_cleanup_and_pure_preview(self):
        self.doc['filter']['must']=['jets.1']
        self.select('_TOPFLAP_NULL','must')
        before=deepcopy(self.doc['filter'])
        self.select('_WINGSO_OFLIP','must')
        self.select('_EXTRAWINGS_TOPS4Q','prefer')
        self.select('_TYPE_WHITE1Q','must')
        preview=self.app(dict(action='choose',doc=self.doc,path='wing',value='_WINGS_H'))
        self.assertEqual(preview['doc']['filter'],self.doc['filter'])
        self.select('_WINGS_H','any')
        self.assertEqual(self.doc['filter'],before)
        self.assertEqual(self.app(dict(action='check',doc=self.doc))['doc'],self.doc)

    def test_legacy_coexistence(self):
        self.doc['filter'].update(absentGroups=['wing.lowerSurface','body.spine'],must=['landing.basic','jets.1'])
        self.select('_WINGSU_LEGS','must')
        f=self.doc['filter']
        self.assertEqual(f['absentGroups'],['body.spine'])
        self.assertIn('jets.1',f['must'])
        self.assertNotIn('landing.basic',f['must'])

    def test_show_existing_semantic_attitude(self):
        self.doc['filter'].update(absentGroups=['body.topFlap'],prefer=[dict(id='eye.single',weight=3)])
        before=deepcopy(self.doc['filter'])
        state=self.app(dict(action='choose',path='flap',value='_TOPFLAP_NULL',doc=self.doc))
        self.assertEqual(state['doc']['filter'],before)
        self.assertEqual(state['attitudes']['flap']['mode'],'must')
        self.assertEqual(state['attitudes']['pit/_PIT_C/eye']['mode'],'prefer')
        self.assertEqual(state['attitudes']['wing']['mode'],'any')
        self.doc['filter']['must']=['landing.tank']
        state=self.app(dict(action='choose',path='wing/_WINGS_V/lower',value='_WINGSU_LEGS',doc=self.doc))
        self.assertEqual(state['attitudes']['wing/_WINGS_V/lower']['mode'],'must')

    def test_incompatible_native_parent(self):
        self.select('_WINGSO_NULL','must')
        child=self.app.ids['_EXTRAWINGS_TOPS4Q'][0]
        self.doc['filter']['must'].append('part:'+child+'=_EXTRAWINGS_TOPS4Q')
        self.assertTrue(self.app(dict(action='check',doc=self.doc))['errors'])

    def test_disabled_child_paint_removed(self):
        self.app=Workshop(rows=[
            dict(kind='part',path='wing',requires={},options=[dict(optionId='on'),dict(optionId='off')]),
            dict(kind='colour',path='wing/on/tip',requires={'wing':'on'},options=[dict(optionId='red')])])
        self.doc=blank()
        self.select('on','must')
        self.doc=self.app(dict(action='paint',doc=self.doc,path='wing/on/tip',values=['red'],mode='must'))['doc']
        self.select('off','must')
        self.assertFalse(self.doc['filter'].get('paint'))

    def test_remove_optional_mount_and_preserve_required(self):
        self.select('_TOPFLAP_NULL','must')
        previous=deepcopy(self.doc['filter'])
        self.select('_SKIRT_B','must')
        self.select('_SKIRTWINGS_NULL','prefer')
        state=self.app(dict(action='attitude',doc=self.doc,path='skirt',value=None,mode='any'))
        self.assertEqual(state['doc']['filter'],previous)
        self.assertNotIn('skirt',state['selected'])
        self.assertNotIn('skirt/_SKIRT_B/skirtWing',state['attitudes'])
        for p in ('pit','pit/_PIT_C/eye','wing'):
            for assembly in (False,True):
                with self.assertRaisesRegex(ValueError,'必选'):
                    self.app(dict(action='attitude',doc=self.doc,path=p,
                                  value=None,mode='any',assembly=assembly))
        with self.assertRaises(ValueError):
            self.app(dict(action='attitude',doc=self.doc,path='skirt',value=None,mode='must'))

    def test_empty_checks_equivalent_surfaces(self):
        from src.core.catalogue import expand
        from src.designer.workshop import slot
        tree=slot('_WINGS_','机翼',('_WINGS_V','分体',
                  slot('_WINGSO_','上翼',('_WINGSO_NULL','空'),('_WINGSO_OTOP','翼')),
                  slot('_WINGSU_','下翼',('_WINGSU_NULL','空'),('_WINGSU_LEGS','腿'))),
                  ('_WINGS_H','水平',slot('_WINGS1_','水平翼',('_WINGS1_NULL','空'),('_WINGS1_C','组合翼'))))
        self.app=Workshop(rows=expand(dict(roots=[tree])))
        self.doc=self.app(dict(action='init'))['skeleton']
        def facts(*parts):
            return evidence(dict(parts=list(parts)),self.app.rows)
        for oid in ('_WINGSO_NULL','_WINGSU_NULL'):
            hard=self.select(oid,'must')['doc']['filter']
            soft=self.select(oid,'prefer')['doc']['filter']
            self.assertEqual(match(hard,facts('_WINGS_H','_WINGS1_C')),(False,None))
            self.assertEqual(match(soft,facts('_WINGS_H','_WINGS1_C')),(True,0))
            self.assertEqual(match(hard,facts('_WINGS_H','_WINGS1_NULL')),(True,None))
            self.assertEqual(match(soft,facts('_WINGS_H','_WINGS1_NULL')),(True,1))
            self.assertIsNone(match(hard,facts('_WINGS_H'))[0])
            self.select(oid,'any')

    def test_paint_survives_shape_and_exact(self):
        self.doc=self.app(dict(action='paint',doc=self.doc,path=OVERLAY,mode='prefer',values=['2','4']))['doc']
        before=deepcopy(self.doc['filter']['paint'])
        self.select('_WINGSO_NULL','must')
        self.app(dict(action='exact',doc=self.doc))
        self.assertEqual(self.doc['filter']['paint'],before)
        self.assertEqual(self.app(dict(action='shape',doc=self.doc))['doc']['filter']['paint'],before)

    def test_stop_rule(self):
        original=blank()
        self.assertEqual(normalize(original),original)
        for mode in ('none','any','gold','rainbow'):
            self.doc['search']['stopRule']=mode
            self.assertEqual(normalize(self.doc)['search']['stopRule'],mode)
        self.doc['search']['stopRule']='invalid'
        with self.assertRaisesRegex(ValueError,'stopRule'):
            normalize(self.doc)


class Paint(unittest.TestCase):
    def setUp(self):
        self.app=palette()
        self.doc=blank()
        self.keys=[o['lockKey'] for o in self.app.paths[PAINT]['options']]

    def paint(self,values,mode,path=PAINT):
        result=self.app(dict(action='paint',doc=self.doc,path=path,values=values,mode=mode))
        self.doc=result['doc']
        return result

    def facts(self,index=None,overlay='4'):
        colours={OVERLAY:overlay}
        if index is not None:
            colours[PAINT]=self.app.bindings[PAINT,str(index)]
        return evidence(dict(colours=colours),self.app.rows)

    def test_family(self):
        red,wine,blue=self.app.paths[PAINT]['options']
        self.assertIn('红',red['family'])
        self.assertEqual(red['family'],wine['family'])
        self.assertIn('蓝',blue['family'])
        a,b=self.app.paths[OVERLAY]['options']
        self.assertNotEqual(a['family'],b['family'])

    def test_any_and_exclusion_sets(self):
        self.paint(['0','1'],'must')
        rule=self.doc['filter']
        self.assertEqual(rule['paint'],[dict(path=PAINT,mode='must',keys=self.keys[:2],weight=1)])
        self.assertEqual(self.doc['design']['colours'],{})
        self.assertEqual(normalize(self.doc),self.doc)
        for idx,expected in ((0,True),(1,True),(2,False),(None,None)):
            self.assertIs(match(rule,self.facts(idx))[0],expected)
        self.assertEqual(missing_hard(rule,self.facts()),[PAINT])
        self.assertIs(match(rule,self.facts(1,'1'))[0],False)
        self.paint(['0','1'],'exclude')
        rule=self.doc['filter']
        self.assertEqual(len(rule['paint']),1)
        for idx,expected in ((0,False),(1,False),(2,True),(None,None)):
            self.assertIs(match(rule,self.facts(idx))[0],expected)
        self.paint([],'any')
        self.assertFalse(self.doc['filter'].get('paint'))

    def test_weighted(self):
        from src.core.match import preference_details
        self.doc['filter']['prefer']=[dict(id='eye.single',weight=3)]
        self.paint(['0','1'],'prefer')
        rule=self.doc['filter']
        self.assertEqual(match(rule,self.facts(1)),(True,.25))
        self.assertEqual(preference_details(rule,self.facts(0)),[
            dict(id='eye.single',weight=3,met=None),dict(id=PAINT,keys=self.keys[:2],weight=1,met=True)])
        self.assertIsNone(preference_details(rule,self.facts())[1]['met'])
        self.assertIs(preference_details(rule,self.facts(2))[1]['met'],False)
        self.assertFalse(missing_hard(rule,self.facts()))

    def test_activation_and_overlay(self):
        self.paint(['0','2'],'must')
        self.assertTrue(self.paint(['1'],'must',OVERLAY)['errors'])
        self.assertFalse(self.paint(['1','4'],'must',OVERLAY)['errors'])
        self.assertIs(match(self.doc['filter'],self.facts(2))[0],True)
        self.assertIs(match(self.doc['filter'],self.facts(1))[0],False)
        self.assertTrue(self.paint(['4'],'exclude',OVERLAY)['errors'])
        self.assertFalse(self.paint(['1'],'exclude',OVERLAY)['errors'])
        # Excluding all secondary swatches is satisfiable only if the
        # overlay may actually switch that paint off.
        self.assertTrue(self.paint(['0','1','2'],'exclude')['errors'])
        self.assertFalse(self.paint([],'any',OVERLAY)['errors'])
        self.doc['filter']['must']=[self.keys[2]]
        self.assertTrue(self.paint(['4'],'must',OVERLAY)['errors'])

    def test_old_colour_lock_on_same_channel(self):
        self.doc['filter']['must']=[self.keys[0],OVERLAY+'=4']
        self.doc['filter']['exclude']=[self.keys[1]]
        self.doc['filter']['prefer']=[dict(id=self.keys[2],weight=2)]
        self.paint(['1'],'prefer')
        self.assertEqual(self.doc['filter']['must'],[OVERLAY+'=4'])
        self.assertFalse(self.doc['filter']['prefer']+self.doc['filter']['exclude'])

    def test_validation(self):
        for args in [([], 'must'),(['x'],'must'),(['1'],'wrong'),(['0','0'],'must')]:
            with self.assertRaises(ValueError):
                self.paint(*args)
        with self.assertRaises(ValueError):
            self.paint(['1'],'must','missing')
        self.paint(['0'],'must')
        group=self.doc['filter']['paint'][0]
        for change in (dict(keys=[]),dict(weight=False),dict(path=OVERLAY),dict(mode='any')):
            invalid=deepcopy(self.doc)
            invalid['filter']['paint']=[dict(group,**change)]
            with self.assertRaises(ValueError):
                normalize(invalid)
        self.doc['filter']['paint'].append(group)
        with self.assertRaises(ValueError):
            normalize(self.doc)
        self.doc['filter']['paint']=[dict(group,keys=['colour:'+PAINT+'='+'0'*64])]
        self.assertTrue(self.app(dict(action='check',doc=self.doc))['errors'])


def guided_live():
    """Opt-in traversal of the installed descriptor, not a random search."""
    from collections import Counter
    from tests.live import require_live
    source=require_live()
    try:
        assert source.info()['modelReady']
        rows=source.model.rows
        app=Workshop(rows=rows,build=source.build)
        stages=Counter(r['stage'] for r in app.rows)
        assert set(stages)==set(range(1,7))
        count=0
        for row in app.rows:
            path=row['path']
            for option in row['options']:
                oid=option['optionId']
                doc=blank()
                if row['kind']=='part':
                    doc['design']['selections']=[dict(path=k,optionId=v) for k,v in row['requires'].items()]
                    for mode in ('must','prefer','any'):
                        state=app(dict(action='attitude',doc=doc,path=path,value=oid,mode=mode,assembly=True))
                        assert not state['errors']+state['invalid'],(path,oid,mode)
                        assert state['attitudes'][path]==dict(mode=mode,value=oid)
                        doc=state['doc']
                        facts=evidence(dict(selections=doc['design']['selections']),rows)
                        assert match(doc['filter'],facts)==(True,1 if mode=='prefer' else None),(path,oid,mode)
                        count+=1
                else:
                    assert option['family']
                    colours={k:v[0] for k,v in row.get('activeWhen',{}).items()}
                    colours[path]=app.bindings[path,oid]
                    facts=evidence(dict(colours=colours),rows)
                    for mode in ('must','prefer','exclude','any'):
                        state=app(dict(action='paint',doc=doc,path=path,values=[oid],mode=mode))
                        impossible=mode=='exclude' and len(row['options'])==1
                        assert not state['invalid'] and bool(state['errors'])==impossible,(path,oid,mode)
                        doc=state['doc']
                        assert match(doc['filter'],facts)==(mode!='exclude',1 if mode=='prefer' else None)
                        count+=1
        print(stages,'empty options',sum(len(r['emptyIds']) for r in app.rows),'checks',count)
    finally:
        for worker in (source.provider,source.model):
            if worker:
                worker.close()
