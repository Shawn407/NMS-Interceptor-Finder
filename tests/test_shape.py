"""Assembly and search contracts independent of the installed game."""
import unittest
from src.designer.workshop import Workshop
from src.core.match import evidence,match


class Shape(unittest.TestCase):
    def setUp(self):
        self.w=Workshop()
        self.doc=self.w(dict(action='init'))['skeleton']

    def choose(self,*ids):
        for oid in ids:
            self.doc=self.w(dict(action='choose',doc=self.doc,assembly=True,
                                 path=self.w.ids[oid][0],value=oid))['doc']

    def test_light_mount_must_never_stand_alone(self):
        self.choose('_WINGSO_OFLIP','_EXTRAWINGS_TOPS4Q')
        key=self.w.ids['_TYPE_BLACK1Q'][0]
        self.assertTrue(self.w.paths[key]['required'])
        self.assertIn('_TYPE_BLACK1Q',self.doc['design']['previewParts'])
        with self.assertRaisesRegex(ValueError,'必选'):
            self.w(dict(action='choose',doc=self.doc,assembly=True,path=key,value=None))
        self.choose('_TYPE_WHITE1Q')
        self.assertEqual(self.w(dict(action='check',doc=self.doc))['selected'][key],'_TYPE_WHITE1Q')
        self.doc['design']['previewParts'].remove('_TYPE_WHITE1Q')
        self.doc['design']['selections']=[s for s in self.doc['design']['selections'] if s['path']!=key]
        self.assertEqual(self.w(dict(action='check',doc=self.doc))['selected'][key],'_TYPE_BLACK1Q')
        self.choose('_WINGSO_NULL')
        self.assertNotIn('_TYPE_BLACK1Q',self.doc['design']['previewParts'])

    def test_shape_ignores_preview_only(self):
        self.choose('_WINGSO_OFLIP','_EXTRAWINGS_TOPS4Q')
        self.doc['design']['colours']['SENTINELPROC.OVERLAY']='2'
        result=self.w(dict(action='shape',doc=self.doc))
        f=result['doc']['filter']
        self.assertFalse(result['errors'])
        self.assertIn('part:pit=_PIT_C',f['must'])
        self.assertIn('part:wing=_WINGS_V',f['must'])
        self.assertTrue(any(x.endswith('=_EXTRAWINGS_TOPS4Q') for x in f['must']))
        self.assertFalse(any(x.endswith(('=_VAR_1','=_TYPE_BLACK1Q')) or 'OVERLAY' in x for x in f['must']))
        self.assertFalse(self.doc['filter']['must'])
        with self.assertRaisesRegex(ValueError,'部件'):
            self.w(dict(action='shape',doc=self.w(dict(action='init'))['blank']))

    def test_explicit_empty_and_legs(self):
        self.choose('_WINGSO_NULL','_WINGSU_NULL','_TOPFLAP_NULL','_SKIRT_B','_SKIRTWINGS_NULL','_ENGINE_NULL2')
        self.doc['filter']['prefer']=[dict(id='eye.single',weight=2)]
        result=self.w(dict(action='shape',doc=self.doc))
        f=result['doc']['filter']
        self.assertFalse(result['errors'])
        self.assertEqual(set(f['absentGroups']),{'wing.upperSurface','wing.lowerSurface','wing.skirt','body.spine','body.topFlap'})
        self.assertIn('landing.basic',f['must'])
        self.assertEqual(f['prefer'],self.doc['filter']['prefer'])
        d=self.doc['design']
        self.assertTrue(match(f,evidence(dict(parts=d['previewParts'],selections=d['selections'])))[0])
        self.choose('_WINGSU_LEGS')
        d=self.doc['design']
        self.assertIs(match(f,evidence(dict(parts=d['previewParts'],selections=d['selections'])))[0],False)
