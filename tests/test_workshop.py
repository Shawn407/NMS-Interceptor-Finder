import unittest
from src.designer.workshop import Workshop


class Editing(unittest.TestCase):
    def setUp(self):
        import json
        from pathlib import Path
        self.app=Workshop([json.loads(f.read_bytes()) for f in sorted(Path('examples').glob('*.json'),reverse=True)])
        self.data=self.app(dict(action='init'))

    def test_skeleton_and_assembly_steps(self):
        old=self.app(dict(action='check',doc=self.data['blank']))
        self.assertEqual(old['selected'],{})
        skeleton=self.data['skeleton']
        state=self.app(dict(action='check',doc=skeleton))
        self.assertEqual(state['selected'],{'pit':'_PIT_C','pit/_PIT_C/eye':'_LIGHTS_H','wing':'_WINGS_V'})
        self.assertEqual(state['doc'],skeleton)
        self.assertFalse(state['invalid']+state['errors'])
        self.assertFalse(skeleton['design']['colours'])
        self.assertTrue(all(x['auto'] for x in skeleton['design']['selections']))
        self.assertEqual({r['step'] for r in self.data['rows']},{1,2,3,4})
        for row in self.data['rows']:
            path=row['path']
            expected=(4 if row['kind']=='colour' else
                      1 if path in ('wing','pit') or path.endswith('/eye') else
                      2 if path.startswith('wing/') else 3)
            self.assertEqual(row['step'],expected,path)
            self.assertEqual(row['required'],row['fixed'] or expected==1 or path.endswith('/fin'),path)
        self.assertFalse(self.app(dict(action='exact',doc=skeleton))['locks'])

    def test_assembly_replacement_and_detach(self):
        def choose(doc,path,value):
            return self.app(dict(action='choose',doc=doc,assembly=True,path=path,optionId=value))
        d=self.data['blank']
        upper='wing/_WINGS_V/upper'
        state=choose(d,upper,'_WINGSO_OFLIP')
        self.assertIn(upper+'/_WINGSO_OFLIP/var',state['selected'])
        for path in ('pit','pit/_PIT_C/eye','wing',upper+'/_WINGSO_OFLIP/var'):
            with self.assertRaisesRegex(ValueError,'必选'):
                choose(state['doc'],path,None)
        changed=choose(state['doc'],'pit','_PIT_B')
        self.assertNotIn('pit/_PIT_C/eye',changed['selected'])
        self.assertIn('pit/_PIT_B/eye',changed['selected'])
        self.assertEqual(len(changed['removed']),1)
        self.assertIn(upper,changed['selected'])
        detached=choose(changed['doc'],upper,None)
        self.assertNotIn(upper,detached['selected'])
        self.assertFalse(detached['invalid'])
        self.assertEqual(len(detached['removed']),1)
        self.assertFalse(self.app(dict(action='choose',doc=d,path='wing',value=None))['selected'])

    def test_assembly_fixed_parent_and_random(self):
        from src.core.catalogue import expand
        child=dict(id='_CARRIAGE_',options=[dict(optionId='a'),dict(optionId='b')])
        wing=dict(id='_WINGS_',options=[dict(optionId='_WINGS_B',linked=True,children=[child]),
                                        dict(optionId='_WINGS_V',linked=True)])
        app=Workshop(rows=expand(dict(roots=[wing])),build='test')
        state=app(dict(action='choose',doc=self.data['blank'],assembly=True,path='_WINGS_',value='_WINGS_B'))
        path='_WINGS_/_WINGS_B/_CARRIAGE_'
        self.assertTrue(app.paths[path]['required'])
        self.assertEqual(state['selected'][path],'a')
        self.assertTrue(state['doc']['design']['selections'][-1]['auto'])
        changed=app(dict(action='random',doc=state['doc'],assembly=True,fixed=[path]))
        self.assertEqual(changed['selected'],state['selected'])
        for action in ('random','fill'):
            state=self.app(dict(action=action,doc=self.data['blank'],assembly=True))
            for r in self.data['rows']:
                if r['required'] and all(state['selected'].get(k)==v for k,v in r['requires'].items()):
                    self.assertIn(r['path'],state['selected'])
            self.assertFalse(state['invalid'])

    def test_presets(self):
        for doc in self.data['presets']:
            before=self.app(dict(action='check',doc=doc))
            self.assertFalse(before['invalid'])
            after=self.app(dict(action='check',doc=before['doc']))
            self.assertEqual(after,before)

    def test_branch(self):
        d=self.data['presets'][0]
        changed=self.app(dict(action='choose',doc=d,path='wing',value='_WINGS_H'))
        self.assertTrue(changed['removed'])
        self.assertNotIn('_WINGSO_OFLIP',changed['doc']['design']['previewParts'])
        self.assertIn('_WINGSO_OFLIP',d['design']['previewParts'])
        r=self.app(dict(action='random',doc=d,fixed=['wing/_WINGS_V/upper']))
        self.assertEqual(r['selected']['wing'],'_WINGS_V')
        self.assertFalse(r['invalid'])

    def test_offline_catalogue_roundtrip(self):
        paths=set()
        for row in self.data['rows']:
            for opt in row['options']:
                doc=self.data['blank']
                for path,value in [*row['requires'].items(),(row['path'],opt['optionId'])]:
                    doc=self.app(dict(action='choose',path=path,value=value,doc=doc))['doc']
                data=self.app(dict(action='export',doc=doc))
                checked=self.app(dict(action='check',doc=data))
                self.assertEqual(checked['invalid'],[])
                self.assertEqual(checked['selected'][row['path']],opt['optionId'])
                paths.add((row['path'],opt['optionId']))
        self.assertEqual(len(paths),sum(len(r['options']) for r in self.data['rows']))

    def test_fallback(self):
        row=dict(path='slot',kind='part',requires={},options=[dict(optionId='X',empty=True)])
        self.assertIn('slot',Workshop(rows=[row]).keys['part:slot=X'])

    def test_parent_locks(self):
        d=self.data['presets'][0]
        d['filter']['must']=['part:wing=_WINGS_H','part:wing/_WINGS_V/lower=_WINGSU_LEGS']
        self.assertTrue(self.app(dict(action='check',doc=d))['errors'])
        d['filter']['must']=['part:wing/_WINGS_V/lower=_WINGSU_LEGS']
        d['filter']['absentGroups']=['slot.lowerV']
        self.assertTrue(self.app(dict(action='check',doc=d))['errors'])

    def test_exact(self):
        d=self.data['presets'][0]
        x=self.app(dict(action='exact',doc=d))
        self.assertIn('SENTINELPROC.OVERLAY=3',x['locks'])
        self.assertIn('part:pit=_PIT_C',x['locks'])
        y=self.app(dict(action='fill',doc=self.data['blank']))
        x=self.app(dict(action='exact',doc=y['doc']))
        self.assertFalse(x['locks'])
        self.assertTrue(x['skipped'])

    def test_export(self):
        d=self.data['presets'][0]
        d['search']['scope']=dict(kind='manualCenter',center=[5,7,8],radius=1)
        x=self.app(dict(action='export',doc=d))
        self.assertNotIn('center',x['search']['scope'])

    def test_bad_selection(self):
        doc=self.data['presets'][0]
        doc['design']['previewParts'].append('unknown')
        self.assertIn('unknown',self.app(dict(action='check',doc=doc))['invalid'])
        with self.assertRaises(ValueError):
            self.app(dict(action='choose',path='wing',value='wrong',doc=doc))

    def test_colour_roundtrip_and_stale_binding(self):
        from copy import deepcopy
        option=dict(optionId='p',palette='P',channel='C',index=2,
                    material='skin/mat',regions=['right','left'])
        rows=[dict(path='skin',kind='colour',requires={},options=[option]),
              dict(path='base',kind='part',requires={},options=[dict(optionId='body')])]
        app=Workshop(rows=rows,build='test')
        doc=app(dict(action='choose',doc=self.data['blank'],path='skin',value='p'))['doc']
        self.assertEqual(doc['design']['colours']['skin'],option)
        lock,=app(dict(action='exact',doc=doc))['locks']
        self.assertIn(lock,app.keys)
        self.assertEqual(app(dict(action='init'))['rows'][0]['options'][0]['lockKey'],lock)
        self.assertNotEqual(lock,'skin=p')
        doc['filter']['must']=[lock]
        saved=app(dict(action='export',doc=doc))
        self.assertEqual(saved,doc)
        reordered=deepcopy(saved)
        reordered['design']['colours']['skin']['regions'].reverse()
        valid=app(dict(action='check',doc=reordered))
        self.assertFalse(valid['invalid']+valid['errors'])
        for field,value in dict(palette='X',channel='X',index=3,material='X',regions=['left']).items():
            with self.subTest(field=field):
                stale=deepcopy(saved)
                stale['design']['colours']['skin'][field]=value
                for args in (dict(action='check'),dict(action='choose',path='base',value='body'),
                             dict(action='fill'),dict(action='random',fixed=['skin'])):
                    result=app(dict(doc=stale,**args))
                    self.assertIn('skin',result['invalid'])
                    self.assertEqual(result['doc']['design']['colours'],stale['design']['colours'])
                self.assertNotIn(lock,app(dict(action='exact',doc=stale))['locks'])
                repaired=app(dict(action='choose',path='skin',value='p',doc=stale))
                self.assertFalse(repaired['invalid'])
                self.assertEqual(repaired['doc'],doc)
        # In-place changes to returned designs cannot rewrite future binding checks.
        doc['design']['colours']['skin']['regions'].append('unexpected')
        self.assertIn('skin',app(dict(action='check',doc=doc))['invalid'])

    def test_presets_and_offline_paths_with_duplicate_ids(self):
        # Synthetic build with changed paths and a repeated ID on another branch.
        def migrated(path):
            return 'native/'+path if path!='SENTINELPROC.OVERLAY' else path
        rows=[dict(r,path=migrated(r['path']),requires={migrated(p):v for p,v in r['requires'].items()})
              for r in self.data['rows']]
        rows.append(dict(path='extra',kind='part',requires={'native/wing':'_WINGS_H'},
                         options=[dict(optionId='_WINGSO_NULL'),dict(optionId='_VAR_1')]))
        app=Workshop(rows=rows,build='test')
        for doc in self.data['presets']:
            with self.subTest(name=doc['name']):
                legacy=self.app(dict(action='check',doc=doc))['doc']
                legacy['design']['selections'][0]['auto']=True
                legacy['filter']['must'].append('part:wing=_WINGS_V')
                doc['design']['previewParts'].reverse()
                for data in (doc,legacy):
                    result=app(dict(action='check',doc=data))
                    self.assertFalse(result['invalid'])
                    self.assertEqual(result['doc']['filter'],data['filter'])
                    self.assertCountEqual(result['doc']['design']['previewParts'],doc['design']['previewParts'])
                    self.assertEqual(result['selected']['native/wing'],'_WINGS_V')
                    self.assertEqual(app(dict(action='check',doc=result['doc'])),result)
                self.assertTrue(result['errors'])
                self.assertEqual(sum(x['auto'] for x in result['doc']['design']['selections']),1)

    def test_no_guessing_old_or_ambiguous_paths(self):
        rows=[dict(path=p,kind='part',requires={},options=[dict(optionId='x')]) for p in ('a','b')]
        d=self.data['blank']
        d['design'].update(previewParts=['x'],selections=[dict(path='old',optionId='x')])
        for app,build in [(Workshop(rows=rows,build='current'),None),
                          (Workshop(rows=rows[:1],build='current'),'old-build')]:
            if build:
                d['design']['gameBuild']=build
            state=app(dict(action='check',doc=d))
            self.assertIn('old',state['invalid'])
            self.assertEqual(state['selected'],{'old':'x'})

    def test_late_parent_introduces_duplicate(self):
        rows=[dict(path='first',kind='part',requires={},options=[dict(optionId='x')]),
              dict(path='root',kind='part',requires={},options=[dict(optionId='A')]),
              dict(path='root/A/second',kind='part',requires={'root':'A'},options=[dict(optionId='x')])]
        app=Workshop(rows=rows,build='test')
        d=self.data['blank']
        for order in (['A','x'],['x','A']):
            d['design']['previewParts']=order
            state=app(dict(action='check',doc=d))
            self.assertIn('x',state['invalid'])
            self.assertEqual(state['selected'],{'root':'A'})

    def test_workshop_groups(self):
        groups={'驾驶舱与眼型','机翼结构','起落架与腿','侧裙与机鼻','背脊与顶部','机身配色与材质'}
        self.assertEqual({r['group'] for r in self.data['rows']},groups)
        for row in self.data['rows']:
            for o in row['options']:
                self.assertRegex(o['name'],'[一-龥]')
        self.assertTrue(self.app.paths['wing/_WINGS_V/upper/_WINGSO_OFLIP/var']['fixed'])
        # The offline vocabulary only demonstrates one side engine and one extra
        # wing. Their full branches have alternatives, so they are not mandatory.
        self.assertFalse(self.app.paths['skirt/_SKIRT_A/sideJet']['fixed'])
        self.assertFalse(self.app.paths['wing/_WINGS_V/upper/_WINGSO_OFLIP/var/_VAR_1/extra']['fixed'])
        labels=['眼型','副翼','起落架','侧装甲','顶部小翼']
        ids=['_PIT_','_WINGS_','_WINGSU_','_ASIDES_','_TOPFLAP_']
        for keys in (labels,ids):
            rows=[dict(path=k,kind='part',requires={},options=[dict(optionId='on')]) for k in keys]
            app=Workshop(rows=rows)
            self.assertEqual({r['group'] for r in app.rows},groups-{'机身配色与材质'})

    @staticmethod
    def _paint_roots():
        from src.core.paint import PRIMARY, SECONDARY, BASE, OVERLAY
        def swatch(path, parent, layer):
            return dict(id=path,kind='colour',activeWhen={parent:[layer]},options=[
                dict(optionId='1',palette='Paint',channel=path.split('.')[1],index=1,
                     regions=['panel'],rgb=[80,100,198])])
        def material(path, name, layers):
            return dict(id=path,name=name,kind='colour',options=[
                dict(optionId=i,materialOnly=True,regions=['panel'],paintChannel=channel)
                for i,channel in layers])
        return [swatch(PRIMARY,BASE,'1'),swatch(SECONDARY,OVERLAY,'4'),
                material(BASE,'基础漆面',[('1',PRIMARY)]),
                material(OVERLAY,'机身覆盖层',[('1',None),('2',None),('3',None),('4',SECONDARY)])]

    def test_native_locators_and_labels(self):
        from unittest.mock import patch
        from src.adapters.private import LocalModel
        def group(slot,*values):
            return dict(id=slot,options=[dict(optionId=slot+suffix,empty=empty,linked=linked)
                                        for suffix,empty,linked in values])
        roots=[group('_ASIDES_',('A2',True,False),('A4',False,False)),
               group('_AFRONT_',('SNOUT1',True,False),('SNOUT2',False,False)),
               group('_SIDEENGINES_',('NULL',True,False),('A2',False,False)),
               group('_FRONTTIPS_',('NULL',False,True)),*self._paint_roots()]
        model=LocalModel('.')
        self.addCleanup(model.close)
        with patch.object(model,'request',return_value={'roots':roots}):
            model.prepare()
        first,nose,engine,tip,paint=model.rows[:5]
        for option in (first['options'][0],nose['options'][0]):
            self.assertFalse(option['empty'])
            self.assertTrue(option['locator'])
            self.assertIn('基础',option['name'])
        self.assertTrue(engine['options'][0]['empty'])
        self.assertFalse(engine['options'][1]['empty'])
        self.assertFalse(tip['options'][0]['empty'])
        self.assertTrue(tip['options'][0]['linked'])
        self.assertIn('蓝',paint['options'][0]['name'])
        for row in model.rows:
            for o in row['options']:
                self.assertRegex(o['name'],'[一-龥]')
                self.assertNotIn('空节点',o['name'])

    def test_native_names_follow_branch(self):
        from unittest.mock import patch
        from src.adapters.private import LocalModel
        def branch(slot,oid,*children):
            return dict(id=slot,options=[dict(optionId=oid,children=list(children))])
        tree=dict(roots=[
            branch('_AALTSKIRT_','_AALTSKIRT_A',branch('_VAR_','_VAR_A7')),
            branch('_WINGSO_','_WINGSO_OFLIP',branch('_VAR_','_VAR_1')),
            branch('_NWTOP_','_NWTOP_CARRIAGE',branch('_CARRIAGE_','_CARRIAGE_HALF')),
            branch('_NWBOT_','_NWBOT_CARRIAGE',branch('_CARRIAGE_','_CARRIAGE_FULLBOT')),*self._paint_roots()])
        model=LocalModel('.')
        self.addCleanup(model.close)
        with patch.object(model,'request',return_value=tree):
            model.prepare()
        rows=Workshop(rows=model.rows,build=model.build).rows
        self.assertEqual(rows[1]['group'],'侧裙与机鼻')
        self.assertIn('装甲',rows[1]['name'])
        self.assertEqual(rows[3]['group'],'机翼结构')
        self.assertIn('翼',rows[3]['name'])
        self.assertIn('上翼',rows[5]['name'])
        self.assertIn('下翼',rows[7]['name'])
        self.assertTrue(all(r['group']=='机翼结构' for r in rows[5:8:2]))

    def test_fixed_child_and_advanced_selection(self):
        from src.core.catalogue import expand
        branch=dict(id='support',options=[dict(optionId='link',linked=True,children=[
            dict(id='tip',options=[dict(optionId='plain'),dict(optionId='lit')])])])
        tree=dict(roots=[dict(id='wing',options=[dict(optionId='on',children=[branch]),
                                                dict(optionId='off',empty=True)])])
        app=Workshop(rows=expand(tree),build='test')
        fixed='wing/on/support'
        tip=fixed+'/link/tip'
        self.assertTrue(app.paths[fixed]['fixed'])
        state=app(dict(action='choose',path='wing',value='on',doc=self.data['blank']))
        self.assertEqual(state['selected'],{'wing':'on',fixed:'link'})
        self.assertTrue(state['doc']['design']['selections'][1]['auto'])
        self.assertEqual(app(dict(action='exact',doc=state['doc']))['locks'],['part:wing=on'])
        state=app(dict(action='choose',path=tip,value='lit',doc=state['doc']))
        direct=app(dict(action='choose',path=fixed,value='link',doc=state['doc']))
        locks=app(dict(action='exact',doc=direct['doc']))['locks']
        self.assertIn('part:'+fixed+'=link',locks)
        self.assertIn('part:'+tip+'=lit',locks)
        saved=app(dict(action='export',doc=direct['doc']))
        self.assertEqual(app(dict(action='check',doc=saved))['doc'],direct['doc'])
        restored=app(dict(action='choose',path=fixed,value=None,doc=saved))
        self.assertEqual(restored['selected'],direct['selected'])
        self.assertFalse(restored['removed'])
        changed=app(dict(action='choose',path='wing',value='off',doc=saved))
        self.assertEqual(changed['selected'],{'wing':'off'})
        d=self.data['blank']
        d['design']['previewParts']=['lit','on']
        partial=app(dict(action='check',doc=d))
        self.assertEqual(partial['selected'],direct['selected'])
        self.assertFalse(partial['invalid'])
        self.assertEqual(app(dict(action='check',doc=partial['doc'])),partial)
