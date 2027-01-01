"""Isolated draw lifecycle tests. live_check requires the local engine."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic,sleep
import unittest
from unittest.mock import patch

from src.adapters.source import Source
from src.core.design import blank
from src.main import serve
from tests.test_jobs import Provider


def wait(api,ticket,timeout=5):
    end=monotonic()+timeout
    while monotonic()<end:
        row=api(dict(action='luckyStatus',ticket=ticket))
        if row['status']!='running':
            return row
        sleep(.02)
    raise AssertionError('盲盒超时')


class Draws(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.provider=Provider()
        self.provider.valid=True
        self.background=Provider()
        self.addCleanup(self.background.gate.set)
        self.addCleanup(self.provider.gate.set)
        self.isolated=Source(self.provider,'test','test',True)
        source=Source(self.background,'test','test',True)
        self.enterContext(patch('src.main._lucky_source',return_value=self.isolated))
        self.api=self.enterContext(serve(lambda _:None,self.root,source)).dispatch

    def test_one_verified_ship_no_project_or_history(self):
        original=self.provider.confirm
        first=[]
        def worlds(key):
            row=original(key)
            if not first:
                first.append(key)
                row['planets']=[dict(index=4,biome='Dead',dissonant=True)]
            return row
        self.provider.confirm=worlds
        ticket=self.api(dict(action='lucky'))['ticket']
        report=wait(self.api,ticket)
        self.assertEqual((report['status'],report['done']),('done',2))
        hit=deepcopy(report['hit'])
        self.assertEqual((hit['tier'],hit['score'],hit['preferences']),('gold',None,[]))
        self.assertFalse(list(self.root.iterdir()))
        self.assertFalse(self.background.reads)
        self.assertEqual(self.api.jobs.reveals(0,False)['seq'],0)
        report['hit']['seed']='forged'
        self.assertEqual(wait(self.api,ticket)['hit'],hit)
        for data in (dict(hit=hit),dict(ticket='bad'),dict(ticket=None),dict(ticket=ticket,hit=hit)):
            with self.assertRaises(ValueError):
                self.api(dict(action='luckyCollect',**data))
        self.assertFalse(list(self.root.iterdir()))
        saved=self.api(dict(action='luckyCollect',ticket=ticket))
        self.assertEqual(saved,self.api(dict(action='luckyCollect',ticket=ticket)))
        second=self.api(dict(action='lucky'))['ticket']
        self.assertNotEqual(ticket,second)
        with self.assertRaises(ValueError):
            self.api(dict(action='luckyCollect',ticket=ticket))
        self.assertEqual(wait(self.api,second)['status'],'done')
        item,=self.api(dict(action='library'))['items']
        self.assertEqual((item['uid'],item['seed'],item['tier']),(saved['uid'],hit['seed'],'gold'))
        self.assertFalse((self.root/'projects').exists())

    def test_cancel_rejects_late_results_without_disturbing_tasks(self):
        self.background.gate.clear()
        self.provider.gate.clear()
        doc=blank()
        doc['search']['batchSize']=3
        pid=self.api(dict(action='start',doc=doc))['id']
        entered=Event()
        original=self.provider.base
        def gated(key):
            entered.set()
            return original(key)
        self.provider.base=gated
        ticket=self.api(dict(action='lucky'))['ticket']
        self.assertTrue(entered.wait(3))
        for request in (dict(action='lucky'),dict(action='luckyCollect',ticket=ticket),
                        dict(action='luckyCancel',ticket=ticket,portal='forged')):
            with self.assertRaises(ValueError):
                self.api(request)
        status=self.api(dict(action='luckyCancel',ticket=ticket))
        self.assertEqual(status,dict(status='cancelled',done=0))
        self.assertFalse(self.background.gate.is_set())
        self.assertEqual(wait(self.api,ticket),status)
        self.assertEqual(self.api.jobs.status(pid)['done'],0)
        self.assertEqual(wait(self.api,self.api(dict(action='lucky'))['ticket'])['status'],'done')
        self.assertEqual(self.api.jobs.status(pid)['status'],'running')
        self.api.jobs.pause(pid)
        self.assertEqual(self.api.store.get(pid)['progress']['count'],0)

    def test_bounded_no_hits_and_invalid_provider(self):
        self.provider.valid=False
        with patch.object(self.api.lucky,'LIMIT',5):
            row=wait(self.api,self.api(dict(action='lucky'))['ticket'])
        self.assertEqual((row['status'],row['done']),('error',5))
        self.assertFalse('hit' in row)
        self.provider.valid=True
        self.provider.confirm=lambda key:{}
        ticket=self.api(dict(action='lucky'))['ticket']
        row=wait(self.api,ticket)
        self.assertEqual(row['status'],'error')
        self.assertNotIn('hit',row)
        with self.assertRaises(ValueError):
            self.api(dict(action='luckyCollect',ticket=ticket))
        self.assertFalse(list(self.root.iterdir()))

    def test_closed_session_discards_ticket(self):
        ticket=self.api(dict(action='lucky'))['ticket']
        self.assertEqual(wait(self.api,ticket)['status'],'done')
        self.api.lucky.close()
        for action in ('luckyStatus','luckyCollect','luckyCancel'):
            with self.assertRaises(ValueError):
                self.api(dict(action=action,ticket=ticket))
        with self.assertRaises(ValueError):
            self.api(dict(action='lucky'))


def live_check():
    from tests.live import require_live
    source=require_live()
    try:
        with TemporaryDirectory() as tmp,serve(lambda _:None,tmp,source) as server:
            api=server.dispatch
            ticket=api(dict(action='lucky'))['ticket']
            first=wait(api,ticket,150)
            assert first['status']=='done',first
            assert not list(Path(tmp).iterdir())
            h=first['hit']
            again=api(dict(action='locate',portal=h['portal']))
            assert all(h[k]==again[k] for k in ('seed','biome','selections','colours','tier'))
            assert 'jetCount' not in h
            print('盲盒',first['done'],h['portal'],h['biome'],flush=True)
            api(dict(action='luckyCollect',ticket=ticket))
            assert api(dict(action='library'))['items'][0]['seed']==h['seed']
            second=api(dict(action='lucky'))['ticket']
            assert wait(api,second,150)['status']=='done'
            third=api(dict(action='lucky'))['ticket']
            assert api(dict(action='luckyCancel',ticket=third))['status']=='cancelled'
            assert not api(dict(action='list'))['items']
            assert not (Path(tmp)/'projects').exists()
    finally:
        source.provider.close()
        source.model.close()
