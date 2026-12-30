"""Reject divergent ordered results or a comparison of empty hit lists."""
import unittest


def compare(a, b, size, require_hits):
    for result in (a, b):
        job=result['job']
        if (job['status']!='done' or job['error'] or job['done']!=size
                or job['hits']!=len(result['hits']) or (require_hits and not job['hits'])):
            raise AssertionError('Incomplete or empty comparison')
    for name, x, y in [('ordered addresses', a['digest'], b['digest']),
                       ('valid', a['job']['valid'], b['job']['valid']),
                       ('portal, seed, jets, score in settlement order', a['hits'], b['hits'])]:
        if x!=y:
            raise AssertionError(name)


class BenchmarkTests(unittest.TestCase):
    def test_comparison_rejects_empty_or_different_hits(self):
        a=dict(job=dict(status='done',error='',done=5000,valid=3000,hits=1),
               digest='sequence',hits=[['302FC6BB4403','seed',1,.9]])
        compare(a,a,5000,True)
        for i in range(4):
            row=a['hits'][0].copy()
            row[i]=None
            with self.assertRaises(AssertionError):
                compare(a,dict(a,hits=[row]),5000,True)
        for b in (dict(a,digest='reordered'),dict(a,job=dict(a['job'],valid=2999)),
                  dict(a,job=dict(a['job'],hits=0),hits=[])):
            with self.assertRaises(AssertionError):
                compare(a,b,5000,True)
