import unittest
from tempfile import TemporaryDirectory
from unittest.mock import patch
from src.main import serve
from src.core.design import blank
from src.search.verify import parse


class Searching(unittest.TestCase):
    def test_watch_request_and_deleted(self):
        with TemporaryDirectory() as folder, serve(lambda _:None, folder) as s:
            api = s.dispatch
            ids = [api(dict(action='create', doc=blank()))['id'] for _ in range(9)]
            for request in ({}, dict(ids=None), dict(ids=ids[0]), dict(ids=[ids[0],ids[0]]),
                            dict(ids=ids), dict(ids=[{}]), dict(ids=['../']), dict(ids=[None]),
                            dict(ids=['F'*32]), dict(ids=['f'*31]), dict(ids=[], doc=blank())):
                with self.assertRaises(ValueError):
                    api(dict(action='watch', **request))
            self.assertEqual(api(dict(action='watch', ids=[])), {'items':[]})
            with patch.object(api.store, 'list', side_effect=AssertionError('不应遍历项目库')):
                keys = ids[7::-1]
                observed = api(dict(action='watch', ids=keys))['items']
                self.assertEqual([x['id'] for x in observed], keys)
                for x in observed:
                    self.assertEqual(set(x), {'id', 'job', 'count', 'signature'})
                    self.assertEqual(x['job'], {})
                    self.assertEqual(x['count'], 0)
                api(dict(action='delete', id=keys[2]))
                self.assertEqual(api(dict(action='watch', ids=keys))['items'], observed[:2]+observed[3:])

    def test_result_signature(self):
        with TemporaryDirectory() as folder, serve(lambda _:None, folder) as s:
            api = s.dispatch
            pid = api(dict(action='create', doc=blank()))['id']

            def signature():
                item, = api(dict(action='watch', ids=[pid]))['items']
                results = api(dict(action='results', id=pid))
                self.assertEqual(item['signature'], results['signature'])
                return item['signature']
            empty = signature()
            row = api.store.get(pid)
            row['hits'] = [dict(portal=f'{i:012X}', parts=['A'], seed='0x0000000000000001')
                           for i in range(100)]
            api.store.save(row)
            full = signature()
            self.assertNotEqual(full, empty)
            row['hits'][53]['parts'] = ['B']
            api.store.save(row)
            updated = signature()
            self.assertNotEqual(updated, full)
            row['hits'][53] = dict(reversed(list(row['hits'][53].items())))
            row['doc']['name'] = '改名不应重绘结果'
            api.store.save(row)
            self.assertEqual(signature(), updated)
            row['hits'].append(dict(row['hits'][0], portal='100000000001'))
            api.store.save(row)
            self.assertNotEqual(signature(), updated)
            api(dict(action='clearHits', id=pid))
            self.assertEqual(signature(), empty)

    def test_project_roundtrip(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        with TemporaryDirectory() as folder:
            with serve(lambda url:None,data_root=Path(folder)) as server:
                request=server.dispatch
                d=request(dict(action='init'))['presets'][0]
                pid=request(dict(action='create',doc=d))['id']
                self.assertEqual(len(request(dict(action='list'))['items']),1)
                d['name']='复核 001'
                request(dict(action='save',id=pid,doc=d))
            with serve(lambda url:None,data_root=Path(folder)) as server:
                data=server.dispatch(dict(action='open',id=pid))
                self.assertEqual(data['doc']['name'],'复核 001')
                self.assertEqual(data['count'],0)
                self.assertEqual(data['doc']['design']['colours'],d['design']['colours'])

    def test_database_and_scheduler(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from time import sleep,monotonic
        from src.adapters.source import Source

        class NoHits:
            name='合成临时集成测试'
            domain='synthetic'
            timeout=4
            def cancel(self): pass
            def confirm(self,key): raise AssertionError
            version='test'
            environment='standard'

            def base(self,key):
                return dict(address=key,valid=False,build='test')

        source=Source(NoHits(),'test','test',True)
        with TemporaryDirectory() as folder:
            with serve(lambda url:None,Path(folder),source) as s:
                doc=blank()
                doc['search'].update(batchSize=12,mode='ten')
                pid=s.dispatch(dict(action='start',doc=doc))['id']
                deadline=monotonic()+8
                while s.dispatch(dict(action='status',id=pid)).get('status')=='running':
                    self.assertLess(monotonic(),deadline)
                    sleep(.03)
                self.assertEqual(s.dispatch(dict(action='open',id=pid))['count'],120)
            with serve(lambda url:None,Path(folder),source) as s:
                doc['filter']['must']=['jets.3']
                s.dispatch(dict(action='save',id=pid,doc=doc))
                self.assertEqual(s.dispatch(dict(action='open',id=pid))['count'],120)

    def test_portal_and_scope(self):
        with serve(lambda url:None) as s:
            k=s.dispatch(dict(action='parse',portal='2221997E2D2B'))
            self.assertEqual(k['center'],[-725,-103,2018])
            self.assertEqual(parse("2221997E2D2B")[0],parse("1221997E2D2B")[0])
            doc=blank()
            doc['search']['scope']=dict(kind='manualCenter',center=k['center'],radius=1)
            self.assertEqual(s.dispatch(dict(action='estimate',doc=doc))['count'],20709)
            doc['search']['scope']['radius']=0
            self.assertEqual(s.dispatch(dict(action='estimate',doc=doc))['count'],767)
            doc['search']['scope']['radius']=2
            self.assertEqual(s.dispatch(dict(action='estimate',doc=doc))['count'],95875)
            for mode in ('single','ten','continuous'):
                doc['search']['mode']=mode
                with self.assertRaisesRegex(ValueError,'来源'):
                    s.dispatch(dict(action='start',doc=doc))
