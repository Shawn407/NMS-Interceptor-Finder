import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from src.main import serve
from src.storage.projects import Store


class Results(unittest.TestCase):
    def test_reclassify(self):
        from src.core.design import blank
        with TemporaryDirectory() as tmp, serve(lambda url:None,Path(tmp)) as s:
            api=s.dispatch
            src=api.source
            src.identity=('local','b','1','env')
            src.build='b'
            doc=blank()
            doc['filter']['must']=['jets.1']
            pid=api(dict(action='create',doc=doc))['id']
            rec=api.store.get(pid)
            rec['identity']=list(src.identity)
            rec['progress']={'count':41}
            rec['hits']=[dict(portal=str(i),build='b',environment='env',status='离线已核验',
                              seed=str(i),jetCount=1,parts=[p],score=1-i)
                         for i,p in enumerate(['_SKIRT_B','_SKIRT_A'])]
            api.store.save(rec)
            api(dict(action='collect',id=pid,portal='0'))
            db=api.library.db
            copy=db.read_bytes()
            def change():
                api(dict(action='save',id=pid,doc=doc))
                return api(dict(action='results',id=pid))
            doc['filter']['must']=['jets.3']
            self.assertEqual(len(change()['items']),2)
            doc['filter']['must']=['skirt.heavy']
            self.assertEqual([h['portal'] for h in change()['items']],['1'])
            self.assertEqual(change()['history'][0]['filterStatus'],'rejected')
            doc['filter']['must']=['hull.black']
            self.assertEqual(change()['history'][0]['filterStatus'],'unknown_evidence')
            doc['filter']['must']=['jets.1']
            self.assertEqual(len(change()['items']),2)
            doc['filter']['prefer']=[dict(id='skirt.heavy',weight=3)]
            self.assertEqual([h['portal'] for h in change()['items']],['1','0'])
            doc['search']['scope']=dict(kind='manualCenter',center=[0,0,0],radius=1)
            self.assertEqual(len(change()['items']),2)
            for version,env in [('2','env'),('1','another')]:
                src.identity=('local','b',version,env)
                r=change()
                self.assertFalse(r['items'])
                self.assertTrue(r['history'][0]['buildStale'])
            self.assertEqual(copy,db.read_bytes())
            self.assertEqual(api.store.get(pid)['progress'],{'count':41})

    def test_library_scope(self):
        with TemporaryDirectory() as tmp,serve(lambda url:None,Path(tmp)) as s:
            api=s.dispatch
            doc=api(dict(action='init'))['presets'][0]
            pid=api(dict(action='create',doc=doc))['id']
            with self.assertRaises(ValueError):
                api(dict(action='collect',id=pid,portal='2221997E2D2B'))
            store=Store(tmp)
            r=store.get(pid)
            r['hits']=[dict(portal='2221997E2D2B',build='synthetic',environment='test',
                            seed='0x0000000000000000',status='离线已核验',score=None)]
            r['progress']=dict(count=10)
            store.save(r)
            api(dict(action='collect',id=pid,portal='2221997E2D2B'))
            api(dict(action='clearHits',id=pid))
            self.assertEqual(store.get(pid)['progress']['count'],10)
            self.assertEqual(store.get(pid)['hits'],[])
            item=api(dict(action='library'))['items'][0]
            self.assertTrue(item['stale'])
            api(dict(action='mark',uid=item['uid'],status='报告异常'))
            self.assertEqual(api(dict(action='library'))['items'][0]['status'],'报告异常')
