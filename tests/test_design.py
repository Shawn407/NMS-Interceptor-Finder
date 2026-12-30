import copy
import json
import unittest
from pathlib import Path
from src.core.design import normalize, blank


class Design(unittest.TestCase):
    def test_roundtrip(self):
        for f in Path('examples').glob('*.json'):
            data = json.loads(f.read_bytes())
            self.assertEqual(data, normalize(data))
            self.assertEqual(data, normalize(normalize(data)))
        data['search']['mode'] = 'batch'
        data['filter'].pop('absentGroups')
        data['design'].pop('colours')
        self.assertEqual(normalize(data)['search']['mode'], 'single')

    def test_reject(self):
        for path, value in [('schemaVersion',4),('galaxy',1),('shipType','cargo'),
                            ('search.mode','bad'),('search.batchSize',True),('search.batchSize',0),
                            ('filter.prefer',[dict(id='x',weight=float('nan'))]),
                            ('filter.prefer',[dict(id='x',weight=0)]),
                            ('design.selections',[dict(path=str(Path.cwd().anchor)+'outside',optionId='x')]),
                            ('search.scope',dict(kind='manualCenter',center=[0,128,0],radius=1)),
                            ('search.scope',dict(kind='manualCenter',center=[0,0,0],radius=-1))]:
            d = blank()
            nodes = path.split('.')
            (d[nodes[0]] if len(nodes)==2 else d)[nodes[-1]] = value
            with self.assertRaisesRegex(ValueError,path):
                normalize(d)

    def test_privacy(self):
        d = blank()
        d['search']['scope'] = dict(kind='manualCenter',center=[34,55,99],radius=2,raw='private')
        d['design']['previewParts'] = ['unknown']
        d['checkpoint'] = [34,55,99]
        saved = copy.deepcopy(d)
        out = normalize(d, include_center=False)
        self.assertNotIn('99',json.dumps(out))
        self.assertEqual(out['design']['previewParts'],['unknown'])
        self.assertEqual(d,saved)
