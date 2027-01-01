"""Exercise planet-boundary settlement and resumption independently of game assets."""
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic, sleep
from unittest import TestCase
from unittest.mock import patch

from src.adapters.source import Source
from src.search.living import Living
from src.search.sites import KINDS, STRICT


class Feed:
    telemetry=dict(load='balanced',threads=12,targetThreads=16,memoryThreadLimit=12)

    def __init__(self):
        self.calls=[]
        self.gate=Event()
        self.block=0

    def client(self,owner):
        return self

    def bind(self,f):
        return f

    def cancel(self):
        self.gate.set()

    def scan(self,keys,receive,dimension):
        for i,key in enumerate(keys):
            receive(i,dict(valid=True,inhabited=True,abandoned=False,uncharted=False,
                           address=key,planets=[dict(index=j,biome='Frozen',buildingLevel='Full') for j in (1,2)]))

    def sites(self,reader,code,dimension,*,kind,shapes=(),progress=None):
        self.calls.append((code,tuple(shapes)))
        if len(self.calls)==self.block:
            assert self.gate.wait(8)
        n=0 if code[0]=='1' else 1
        shape=shapes[0] if shapes else 'square'
        data=[dict(shape=shape,siteSeed=code,score=1.0,selections=[])] if n else []
        result=dict(total=n,planet=dict(biome='Frozen'),counts={k:n if k==shape else 0 for k in KINDS})
        return data,result


class Continuous(TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.feed=Feed()
        self.enterContext(patch('src.search.living.sites',self.feed.sites))
        self.app=Living(self.root,Source(),self.feed)
        self.addCleanup(self.app.close)
        self.addCleanup(self.feed.gate.set)
        self.app.design.design=lambda d:d
        self.app.design.filter=lambda items,d,f:iter(items)
        self.params=dict(action='bioSearch',dimension=10,mode='continuous',limit=1,
                         shape='strict',doc=dict(rules={'head':'prefer'},cockpitVisible=True))

    def wait(self,key,test):
        deadline=monotonic()+5
        while True:
            state=self.app(dict(action='bioStatus',id=key))
            if test(state):
                return state
            self.assertTrue(monotonic()<deadline and state['status']=='running',state)
            sleep(.005)

    def test_continuous_ignores_limit_pauses_and_reopens_exact_next_planet(self):
        self.feed.block=6
        key=self.app(self.params)['id']
        state=self.wait(key,lambda s:s['planets']==5 and len(self.feed.calls)>=6)
        self.assertEqual((state['systems'],state['hits'],state['skipped']),(2,2,3))
        self.assertEqual(state['visitedSystems'],3)
        self.assertEqual(state['threads'],12)
        self.assertGreater(state['speed5'],0)
        self.app(dict(action='bioPause',id=key))
        saved=self.app._saved(key)
        self.assertEqual((saved['cursor'],saved['addresses'],saved['progress']['count']),(1,2,2))
        self.app.close()
        self.feed.block=10
        self.feed.gate.clear()
        other=Living(self.root,Source(),self.feed)
        self.addCleanup(other.close)
        self.addCleanup(self.feed.gate.set)
        other.design.filter=self.app.design.filter
        other(dict(action='bioResume',id=key))
        for _ in range(400):
            if len(self.feed.calls)>=10:
                break
            sleep(.005)
        other(dict(action='bioCancel',id=key))
        state=other(dict(action='bioStatus',id=key))
        self.assertEqual(state['status'],'cancelled')
        self.assertEqual(self.feed.calls[5],self.feed.calls[6])
        self.assertEqual(len({h['id'] for h in state['items']}),state['hits'])
        self.assertTrue(all(s==STRICT for _,s in self.feed.calls))
        with self.assertRaises(ValueError):
            other(dict(action='bioResume',id=key))

    def test_goal_stops_on_the_qualifying_planet(self):
        for rule in ('any','gold','rainbow'):
            key=self.app(dict(self.params,stopRule=rule))['id']
            state=self.wait(key,lambda s:s['status']=='done')
            self.assertEqual((state['planets'],state['scanned'],state['hits']),(2,1,1))
            self.assertEqual(state['threads'],0)
        for args in (dict(mode='forever'),dict(stopRule='unknown'),
                     dict(stopRule='rainbow',doc=dict(rules={},cockpitVisible=True))):
            with self.assertRaises(ValueError):
                self.app(dict(self.params,**args))

    def test_ordinary_and_strict_lucky_skip_a_planet_with_no_sites(self):
        self.app.design.resolve=lambda items:items
        with patch('src.search.living.secrets.SystemRandom') as rng:
            rng.return_value.choice.side_effect=lambda rows:rows[0]
            for selected in ([],['square']):
                key=self.app(dict(action='bioLucky',shapes=selected))['id']
                state=self.wait(key,lambda s:s['status']=='done')
                self.assertEqual((state['planets'],state['scanned'],state['skipped']),(2,1,1))
                self.assertEqual(state['items'][0]['planet'],2)
        self.assertEqual(self.app._list()['projects'],[])

    def test_every_individual_strict_layout_is_forwarded(self):
        for shape in STRICT:
            key=self.app(dict(self.params,shape=shape,stopRule='any'))['id']
            self.wait(key,lambda s:s['status']=='done')
            self.assertEqual(self.feed.calls[-1][1],(shape,))

    def test_legacy_fixed_mode_and_manual_empty(self):
        old=self.params.copy()
        old.pop('mode')
        key=self.app(old)['id']
        state=self.wait(key,lambda s:s['status']=='done')
        self.assertEqual(state['systems'],1)
        self.assertEqual(len(self.feed.calls),2)
        key=self.app(dict(action='bioLocate',portal='102FC6BB4403'))['id']
        state=self.wait(key,lambda s:s['status']=='done')
        self.assertIn('失事',state['note'])
        self.assertFalse(state['error'])
