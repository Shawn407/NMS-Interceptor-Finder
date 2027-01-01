import json
from pathlib import Path
import unittest
from src.core.match import conflicts, match, ranked, evidence, unresolved


def load(name):
    return json.loads(Path(name+'.json').read_bytes())


class Matching(unittest.TestCase):
    def test_black_wing_preset_rewards_the_material_not_a_guessed_black_paint(self):
        rule=load('examples/long-flip')['filter']
        for layer in ('1','2','3','4'):
            data=evidence(dict(colours={'SENTINELPROC.OVERLAY':layer}))
            data.update({key:True for key in rule['must']})
            data.update({'eye.single':False,'jaw.twinFang':False})
            self.assertNotIn('hull.black',data)
            self.assertEqual(match(rule,data),(True,.5 if layer=='3' else 0))

    def test_eye_and_jaw(self):
        for pit,lamp,single in [('_PIT_B','_LIGHTS_H1',True),('_PIT_C','_LIGHTS_H',True),
                                ('_PIT_B','_LIGHTS_C1',False),('_PIT_C','_LIGHTS_NULL',False)]:
            self.assertIs(evidence(dict(parts=[pit,lamp]))['eye.single'],single)
        for variant in 'ABCD':
            jaw=['_SKIRT_A','_AFRONT_SNOUT2','_GRILL_SNOUT22']
            self.assertIsNone(evidence(dict(parts=jaw))['jaw.twinFang'])
            self.assertIs(evidence(dict(parts=jaw+['_TEETH_'+variant]))['jaw.twinFang'],True)
        self.assertIsNone(evidence(dict(parts=['_PIT_B']))['eye.single'])
        self.assertIsNone(evidence(dict(parts=['_LIGHTS_H']))['eye.single'])
        self.assertIsNone(evidence(dict(parts=['_WINGSU_LEGS']))['landing.tank'])

    def test_complete_semantics(self):
        common=['_PIT_A','_TOPFLAP_A','_SKIRT_A','_AFRONT_SNOUT1']
        for parts,upper,lower,tank,basic,flip in [
                (['_WINGS_V','_WINGSO_OTOP','_WINGSU_NULL'],True,False,False,True,False),
                (['_WINGS_V','_WINGSO_CTOP','_WINGSU_LEGS'],True,False,True,False,False),
                (['_WINGS_V','_WINGSO_OFLIP','_EXTRAWINGS_NULLQ','_WINGSU_OBOT'],True,True,False,False,False),
                (['_WINGS_H','_WINGS1_O'],True,True,False,False,False),
                (['_WINGS_H','_WINGS1_BF','_WINGS1_OBOT','_WINGS1B_CLOSEDTOP'],True,True,False,False,False),
                (['_WINGS_H','_WINGS1_TF','_WINGS1H_CTOP','_WINGS1H_NULL1'],True,False,False,True,False),
                (['_WINGS_B','_CARRIAGE_B','_NWTOP_FLIP','_EXTRAWINGS_TOPS4ZZ','_NWBOT_FULL'],True,True,False,False,True),
                (['_WINGS_B','_CARRIAGE_A','_FRONTTIPS_NULL','_TRUNKTOP_NULL','_TRUNKBOT_NULL'],False,False,False,False,False)]:
            with self.subTest(parts=parts):
                data=evidence(dict(parts=common+parts,deepCatalogue=True))
                self.assertEqual([data[k] for k in ('wing.upperSurface','wing.lowerSurface','landing.tank',
                                  'landing.basic','wing.longFlipWithFin')],[upper,lower,tank,basic,flip])
                self.assertEqual(data['slot.lowerV'],parts[0]=='_WINGS_V' and (lower or tank))
                for key in ('body.spine','wing.skirt','jaw.twinFang','eye.single'):
                    self.assertIs(data[key],False)

    def test_path_empty_and_contradiction(self):
        from src.core.match import fact,missing_hard
        rows=[dict(kind='part',path='_SKIRT_',requires={},options=[dict(optionId=o,empty=False)
                            for o in ('_SKIRT_A','_SKIRT_B')])]
        for path,slot in [('_SKIRT_/_SKIRT_B/_ENGINE_','_ENGINE_'),
                          ('_SKIRT_/_SKIRT_B/_SKIRTWINGS_','_SKIRTWINGS_')]:
            rows.append(dict(kind='part',path=path,id=slot,requires={'_SKIRT_':'_SKIRT_B'},
                         options=[dict(optionId=o,empty=v) for o,v in [('same',False),('air',True)]]))
        choices=[dict(path=r['path'],optionId=o) for r,o in zip(rows,['_SKIRT_B','same','air'])]
        def data(items):
            return evidence(dict(selections=items),rows)
        self.assertIs(data(choices)['body.spine'],True)
        self.assertIs(data(choices)['wing.skirt'],False)
        self.assertIsNone(data(choices[:-1])['wing.skirt'])
        rule=dict(must=['wing.skirt'],exclude=['body.spine'],absentGroups=['body.topFlap','wing.skirt'])
        self.assertEqual(missing_hard(rule,data(choices[:-1])),['wing.skirt','body.topFlap'])
        bad=choices+[dict(choices[1],optionId='air')]
        self.assertIsNone(data(bad)['body.spine'])
        self.assertIsNone(fact(data(bad),'part:'+rows[1]['path']+'=same'))
        choices[0]['optionId']='_SKIRT_A'
        self.assertIsNone(data(choices)['body.spine'])
        self.assertIs(data(choices[:1])['body.spine'],False)
        self.assertIs(fact(data(choices[:1]),'part:'+rows[1]['path']+'=same'),False)

    def test_named_null_without_optional_empty_flag(self):
        path='_TOPFLAP_'
        oid='_TOPFLAP_NULL'
        rows=[dict(kind='part',path=path,options=[dict(optionId=oid)])]
        record=dict(selections=[dict(path=path,optionId=oid)])
        data=evidence(record,rows)
        self.assertIs(data['body.topFlap'],False)
        self.assertIs(data['part:'+path+'='+oid],True)

    def test_conflicting_branch_unknown(self):
        parts=['_WINGS_H','_WINGS_V','_WINGSU_NULL','_WINGS1_O','_TOPFLAP_A','_TOPFLAP_NULL']
        data=evidence(dict(parts=parts,deepCatalogue=True))
        for key in ('body.topFlap','wing.lowerSurface','landing.tank','slot.lowerV','wing.upperSurface'):
            self.assertIsNone(data[key],key)

    def test_compact_requires_positive_empty_slot_evidence(self):
        """Synthetic alternatives to the two independently verified empty wing paths."""
        rule=load('examples/compact-basic')['filter']
        self.assertEqual(set(rule['must']),{'landing.basic'})
        rule['must'].append('jets.1')  # An imported pre-3A+ copy keeps its metadata.
        self.assertEqual(set(rule['absentGroups']),{'wing.upperSurface','wing.lowerSurface',
                         'wing.skirt','body.spine','body.topFlap'})
        for path,substitutions in [
            ('_WINGS_H',{'_WINGS1_NULL':'_WINGS1_O'}),
            ('_WINGS_V',{'_WINGSO_NULL':'_WINGSO_OFLIP','_WINGSU_NULL':'_WINGSU_LEGS'})]:
            substitutions.update(_TOPFLAP_NULL='_TOPFLAP_A',_ENGINE_NULL2='_ENGINE_A',
                                 _SKIRTWINGS_NULL='_SKIRTWINGS_A')
            parts=['_PIT_A',path,'_SKIRT_B',*substitutions]
            def verdict(ids,count=1):
                return match(rule,evidence(dict(parts=ids,deepCatalogue=True,jetCount=count)))[0]
            self.assertIs(verdict(parts),True)
            self.assertIs(verdict(parts,3),True)
            self.assertIs(verdict(parts,None),True)
            for key,other in substitutions.items():
                with self.subTest(path=path,key=key):
                    partial=[p for p in parts if p!=key]
                    self.assertIsNone(verdict(partial))
                    self.assertIs(verdict(partial+[other]),False)

    def test_old_nozzle_selectors_preserve_documents_but_never_filter_or_score(self):
        from src.core.match import effective_rule, missing_hard, preference_details
        from src.core.design import normalize
        from copy import deepcopy
        doc=load('examples/compact-basic')
        rule=doc['filter']
        rule.update(must=['jets.11','jets.1','landing.basic'],exclude=['jets.11'],
                    absentGroups=['jets.1'],prefer=[dict(id='jets.1',weight=5),dict(id='eye.single',weight=1)])
        before=deepcopy(doc)
        data={'landing.basic':True,'eye.single':True}
        self.assertEqual(match(rule,data),(True,1))
        self.assertFalse(conflicts(rule))
        self.assertFalse(missing_hard(rule,data))
        self.assertEqual(preference_details(rule,data),[dict(id='eye.single',weight=1,met=True)])
        self.assertEqual(effective_rule(rule)['must'],['landing.basic'])
        self.assertEqual(normalize(doc)['filter'],before['filter'])
        self.assertEqual(doc,before)
        self.assertEqual(unresolved(dict(rule,must=['jets.broken']),[]),['jets.broken'])

    def test_indexed_colour_visibility_blocks_hidden_must_and_preference(self):
        from src.core.match import prepare_catalogue, colour_key
        paint,overlay='Paint.Primary','SENTINELPROC.OVERLAY'
        rows=[dict(kind='colour',path=overlay,options=[
                  dict(optionId='1',paintVisibility={paint:'隐藏'}),
                  dict(optionId='3',paintVisibility={paint:'局部'})]),
              dict(kind='colour',path=paint,options=[],activeWhen={'SENTINELPROC.BASE':['1']})]
        index=prepare_catalogue(rows)
        colour=dict(palette='Paint',channel='Primary',index=0,material='SENTINELPROC.BASE',
                    regions=['body'],optionId='0')
        key=colour_key(paint,colour)
        rule=dict(must=[key],exclude=[],absentGroups=[],prefer=[])
        group=dict(path=paint,keys=[key],mode='must')
        for layer,expected in [('1',False),('3',True)]:
            row=dict(colours={paint:colour,overlay:layer,'SENTINELPROC.BASE':'1'})
            facts=evidence(row,index)
            self.assertEqual(facts,evidence(row,rows))
            self.assertIs(match(rule,facts)[0],expected)
            self.assertIs(match(dict(rule,must=[],exclude=[key]),facts)[0],not expected)
            self.assertIs(match(dict(rule,must=[],paint=[group]),facts)[0],expected)
            self.assertEqual(match(dict(rule,must=[],prefer=[dict(id=key,weight=2)]),facts),(True,float(expected)))
            self.assertEqual(match(dict(rule,must=[],paint=[dict(group,mode='prefer')]),facts),(True,float(expected)))
            legacy=evidence(dict(colours={paint:'0',overlay:layer,'SENTINELPROC.BASE':'1'}),index)
            self.assertIs(match(dict(rule,must=[paint+'=0']),legacy)[0],expected)
        missing=evidence(dict(colours={paint:colour,'SENTINELPROC.BASE':'1'}),index)
        self.assertIsNone(match(rule,missing)[0])

    def test_oracle(self):
        for case in load('tests/fixtures/expectations')['presetCases']:
            with self.subTest(case=case['caseId']):
                rule=load('examples/'+case['design'])['filter']
                changes=case.get('change',{})
                for k in ('must','exclude','absentGroups'):
                    rule[k].extend(changes.get('add'+k[0].upper()+k[1:],[]))
                for k in changes.get('removeAbsentGroups',[]):
                    rule['absentGroups'].remove(k)
                self.assertEqual(bool(conflicts(rule)),case.get('expectedState')=='invalid_design')
                if conflicts(rule):
                    continue
                got=[]
                pending=[]
                for r in load('tests/fixtures/euclid')['samples']:
                    key=r['id']
                    for part in changes.get('dropPartsFromSample',{}).get(key,[]):
                        r['parts'].remove(part)
                    if key in changes.get('dropOverlayFromSamples',[]):
                        r.pop('overlay')
                    if 'overlay' in r:
                        r['facts']={'hull.black': r['overlay']=='3'}
                    state,score=match(rule,evidence(r))
                    if state is True:
                        got.append(key)
                        if key in case.get('preferenceScores',{}):
                            self.assertEqual(score,case['preferenceScores'][key])
                    if state is None:
                        pending.append(key)
                self.assertEqual(got,case['expectedMatches'])
                self.assertEqual(pending,case.get('expectedPending',[]))

    def test_full_tree_surfaces(self):
        rule=load('examples/compact-basic')['filter']
        shared=['_TOPFLAP_NULL','_SKIRT_B','_SKIRTWINGS_NULL','_ENGINE_NULL2']
        for parts,upper,lower in [
             (['_WINGS_H','_WINGS1_C'],True,True),
             (['_WINGS_H','_WINGS1_O'],True,True),
             (['_WINGS_H','_WINGS1_TF','_WINGS1H_OTOP','_WINGS1H_NULL'],True,False),
             (['_WINGS_H','_WINGS1_BF','_WINGS1_CBOT','_WINGS1C_NULL'],False,True),
             (['_WINGS_B','_CARRIAGE_A','_TRUNKTOP_A','_TRUNKBOT_B'],True,True),
             (['_WINGS_B','_CARRIAGE_B','_NWTOP_FLIP','_NWBOT_FULL'],True,True)]:
            facts=evidence(dict(parts=shared+parts,deepCatalogue=True,jetCount=1))
            self.assertIs(facts['wing.upperSurface'],upper,parts)
            self.assertIs(facts['wing.lowerSurface'],lower,parts)
            self.assertIs(match(rule,facts)[0],False)
        for parts in [['_WINGS_H'],['_WINGS_B','_CARRIAGE_A'],['_WINGS1_C']]:
            self.assertIsNone(match(rule,evidence(dict(parts=shared+parts,deepCatalogue=True,jetCount=1)))[0])

    def test_unknown_and_exact(self):
        rule=dict(must=['part:a/b=K'],exclude=[],absentGroups=[],prefer=[])
        self.assertEqual(match(rule,{'part:c/b=K':True}),(None,None))
        self.assertEqual(match(rule,{'part:a/b=K':True}),(True,None))
        self.assertFalse(match(rule,{'part:a/b=Q':True})[0])
        self.assertTrue(unresolved(rule,[]))
        rule['must'].append('part:a/b=Z')
        self.assertTrue(conflicts(rule))
        self.assertIsNone(evidence(dict(overlay='3')).get('hull.black'))

    def test_order(self):
        self.assertEqual([x['id'] for x in ranked([dict(id=i,score=s) for i,s in enumerate([0,1,1])])],[1,2,0])

    def test_bound_colour_evidence(self):
        from src.core.match import colour_key, same_colour
        paint=dict(optionId='paint',palette='metal',channel='body',index=0,
                   material='pass/front',regions=['port','starboard'])
        key=colour_key('panel',paint)
        rules=dict(must=[key],exclude=[],absentGroups=[],prefer=[])
        def state(v):
            return match(rules,evidence(dict(colours={'panel':v})))[0]
        reordered=dict(paint,regions=['starboard','port','port'],rgb='#fff')
        self.assertTrue(same_colour(paint,reordered))
        self.assertIs(state(reordered),True)
        changes=dict(optionId='other',palette='glass',channel='trim',index=1,
                     material='pass/rear',regions=['port'])
        for k,v in changes.items():
            with self.subTest(field=k):
                changed=dict(paint,**{k:v})
                self.assertFalse(same_colour(paint,changed))
                self.assertIs(state(changed),False)
                self.assertTrue(conflicts(dict(rules,must=[key,colour_key('panel',changed)])))
        self.assertIsNone(state('paint'))
        self.assertIsNone(state(dict(optionId='paint')))
        self.assertIsNone(match(rules,evidence(dict(colours={'elsewhere':paint})))[0])
        self.assertEqual(colour_key('SENTINELPROC.OVERLAY','3'),'SENTINELPROC.OVERLAY=3')
        self.assertTrue(evidence(dict(colours={'SENTINELPROC.OVERLAY':'3'}))['SENTINELPROC.OVERLAY=3'])

    def test_deep_path_evidence(self):
        rule=dict(must=['part:root/A/wing/V/leg=X'],exclude=[],absentGroups=[],prefer=[])
        selected=[dict(path='root',optionId='A'),dict(path='root/A/wing',optionId='H')]
        data=dict(selections=selected)
        self.assertIsNone(match(rule,evidence(data))[0])
        data['deepCatalogue']=True
        self.assertIs(match(rule,evidence(data))[0],False)
        self.assertIs(match(dict(rule,must=[],exclude=rule['must']),evidence(data))[0],True)
        selected[1]['optionId']='V'
        self.assertIsNone(match(rule,evidence(data))[0])
        selected.append(dict(path='root/A/wing/V/leg',optionId='X'))
        self.assertIs(match(rule,evidence(data))[0],True)
        selected[0]['optionId']='B'
        self.assertIsNone(match(rule,evidence(data))[0])


def catalogue_live():
    """Opt-in descriptor traversal. Forced choices are not generated star systems."""
    from tests.live import require_live
    from src.core.match import NAMES,fact
    src=require_live()
    try:
        assert src.info()['modelReady']
        parts=sorted((r for r in src.model.rows if r['kind']=='part'),key=lambda r:len(r['requires']))
        keys=set(NAMES)-{'hull.black'}
        choices=[(r,o['optionId']) for r in parts for o in r['options']]
        assert choices
        for row,option in choices:
            picked={**row['requires'],row['path']:option}
            for slot in parts:
                if all(picked.get(p)==v for p,v in slot['requires'].items()):
                    picked.setdefault(slot['path'],slot['options'][0]['optionId'])
            ids=list(picked.values())
            record=dict(deepCatalogue=True,parts=ids,
                        selections=[dict(path=p,optionId=v) for p,v in picked.items()])
            known=evidence(record,parts)
            for key in keys:
                assert type(known[key]) is bool,(option,key)
            for other in (evidence(record),evidence(dict(parts=ids)),evidence(dict(parts=ids),parts)):
                assert all(other[key]==known[key] for key in keys),option
            for slot,oid in choices:
                key='part:'+slot['path']+'='+oid
                assert fact(known,key) is (picked.get(slot['path'])==oid),(option,key)
        print(len(parts),'part paths',len(choices),'choices',len(choices)*len(keys),'semantic',
              len(choices)**2,'exact')
    finally:
        for worker in (src.provider,src.model):
            if worker:
                worker.close()


def _inspect_compact(src,hit,rule):
    """Replay only the coordinates and check every selected path against native data."""
    from src.core.catalogue import available,invalid
    from src.search.verify import parse
    code=hit['portal']
    key,index=parse(code)
    full=src.base(key)
    assert full['valid'] and full['inhabited'] and full['hasInterceptor']
    for field in ('seed','parts','selections','colours'):
        assert full[field]==hit[field],(code,field)
    from src.search.verify import scan_targets
    targets,_,_=scan_targets(key,full['planets'],True)
    assert sorted(targets)==hit['portals'] and code in targets and index==hit['planetIndex']
    selected={s['path']:s['optionId'] for s in full['selections']}
    rows=src.model.rows
    assert not invalid(rows,selected)
    assert set(selected)=={r['path'] for r in available(rows,selected) if r['kind']=='part'}
    assert list(selected.values())==full['parts']
    required={'_TOPFLAP_':'_TOPFLAP_NULL'}
    if selected['_SKIRT_']=='_SKIRT_B':
        required.update({'_SKIRT_/_SKIRT_B/_SKIRTWINGS_':'_SKIRTWINGS_NULL',
                         '_SKIRT_/_SKIRT_B/_ENGINE_':'_ENGINE_NULL2'})
    else:
        assert selected['_SKIRT_']=='_SKIRT_A',code
    wing=selected['_WINGS_']
    if wing=='_WINGS_V':
        required.update({'_WINGS_/_WINGS_V/_WINGSO_':'_WINGSO_NULL',
                         '_WINGS_/_WINGS_V/_WINGSU_':'_WINGSU_NULL'})
    else:
        assert wing=='_WINGS_H',code
        required['_WINGS_/_WINGS_H/_WINGS1_']='_WINGS1_NULL'
    assert all(selected[p]==oid for p,oid in required.items()),(code,selected)
    assert 'flightEmitters' not in full and 'jetCount' not in hit
    facts=evidence(hit)
    assert all(facts[k] is True for k in rule['must'])
    assert all(facts[k] is False for k in rule['absentGroups'])
    assert match(rule,facts)[0] is True
    print('verified',code,key,hit['seed'],wing,len(selected),selected['_SKIRT_'],flush=True)


def compact_live(portals=(),timeout=1200):
    """Opt-in. With no codes, search a fresh random center. Passing codes only replays them."""
    from tempfile import TemporaryDirectory
    from time import monotonic,sleep
    from tests.live import require_live
    from src.main import serve
    src=require_live()
    try:
        assert src.status=='ready' and src.info()['modelReady']
        with TemporaryDirectory() as tmp,serve(lambda _:None,tmp,src) as server:
            def api(action,**args):
                return server.dispatch(dict(action=action,**args))
            doc=load('examples/compact-basic')
            if portals:
                print('targeted replay',flush=True)
                hits=[api('locate',portal=code) for code in portals]
            else:
                doc['search'].update(mode='continuous',stopOnMatch=False)
                assert doc['search']['scope']['kind']=='randomCenter'
                pid=api('start',doc=doc)['id']
                end=monotonic()+timeout
                try:
                    while True:
                        job=api('status',id=pid)
                        assert job['status']=='running' and monotonic()<end,job
                        if job['hits']>=2:
                            break
                        sleep(.25)
                finally:
                    stopped=api('stop',id=pid)
                hits=api('results',id=pid,doc=doc)['items']
                known={row['portal'][1:] for row in load('tests/fixtures/euclid')['samples']}
                assert len({h['portal'][1:] for h in hits}-known)>=2
                print('random',stopped['done'],'checked',stopped['checks'],'checks',
                      [h['portal'] for h in hits],flush=True)
            for hit in hits:
                _inspect_compact(src,hit,doc['filter'])
    finally:
        for worker in (src.provider,src.model):
            if worker:
                worker.close()
