"""Synthetic descriptor traversal. These are not game assets or coverage evidence."""
import json
import unittest

from src.core.catalogue import available, expand, invalid


def synthetic():
    colours = [dict(optionId=str(i), palette='test', channel='overlay', index=i,
                    regions=['left', 'right']) for i in range(1, 5)]
    shared = dict(id='wing', options=[
        dict(optionId='none', empty=True),
        dict(optionId='on', children=[dict(id='paint', kind='colour', options=colours)])])
    root = dict(id='body', options=[dict(optionId=parent, children=[dict(ref='shared')])
                                    for parent in ('A', 'B')])
    return dict(roots=[root], definitions=dict(shared=shared))


class Catalogue(unittest.TestCase):
    def test_all_paths_and_materials(self):
        rows = expand(synthetic())
        pairs = {(r['path'], o['optionId']) for r in rows for o in r['options']}
        expected = {('body', p) for p in 'AB'}
        for parent in 'AB':
            wing = f'body/{parent}/wing'
            expected.update((wing, item) for item in ('none', 'on'))
            expected.update((wing + '/on/paint', str(i)) for i in range(1, 5))
        self.assertEqual(pairs, expected)
        for row in rows:
            for opt in row['options']:
                selection = {**row['requires'], row['path']: opt['optionId']}
                self.assertIn(row, available(rows, selection))
                self.assertFalse(invalid(rows, json.loads(json.dumps(selection))))
                if row['kind'] == 'colour':
                    self.assertEqual(opt['regions'], ['left', 'right'])
                    self.assertEqual(opt['index'], int(opt['optionId']))
        self.assertTrue(rows[1]['options'][0]['empty'])

    def test_stale_or_unknown(self):
        rows = expand(synthetic())
        path = 'body/A/wing'
        paint = path + '/on/paint'
        self.assertEqual(invalid(rows, {'body': 'B', path: 'on', paint: '1'}), [path, paint])
        self.assertEqual(invalid(rows, {'body': 'A', path: 'none', paint: '3'}), [paint])
        self.assertEqual(invalid(rows, {'old': 'X', 'body': 'F'}), ['old', 'body'])

    def test_damaged_graph(self):
        tree = synthetic()
        shared = tree['definitions']['shared']
        shared['options'][1]['children'] = [dict(ref='shared')]
        with self.assertRaises(ValueError):
            expand(tree)
        for root in [dict(ref='missing'), dict(id='bad/path', options=[dict(optionId='X')]),
                     dict(id='x', options=[dict(optionId='X')]*2),
                     dict(kind='colour', id='paint', options=[dict(optionId='3')])]:
            with self.subTest(root=root), self.assertRaises(ValueError):
                expand(dict(roots=[root]))
