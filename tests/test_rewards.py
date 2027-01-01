"""Synthetic order and retention tests. Real grading is exercised by live_check."""
from itertools import islice
from tempfile import TemporaryDirectory
from time import monotonic,sleep
import unittest

from src.adapters.source import Source
from src.core.design import blank
from src.main import serve
from src.search.sampler import Sampler
from tests.test_jobs import Provider


class Rewards(unittest.TestCase):
    def setUp(self):
        provider=self.provider=Provider()
        provider.valid=True
        original=provider.confirm
        self.outcomes={}
        def confirm(key):
            n=self.outcomes.get(key,0)
            return dict(original(key),facts={'eye.single':bool(n&1),'skirt.heavy':bool(n&2)})
        provider.confirm=confirm
        folder=self.enterContext(TemporaryDirectory())
        self.api=self.enterContext(serve(lambda _:None,folder,Source(provider,'test','test',True))).dispatch

    def run_job(self,values,mode='single',prefer=True,**settings):
        doc=blank()
        if prefer:
            doc['filter']['prefer']=[dict(id='eye.single',weight=1),dict(id='skirt.heavy',weight=3)]
        doc['search'].update(mode=mode,batchSize=len(values),**settings)
        pid=self.api(dict(action='create',doc=doc))['id']
        row=self.api.store.get(pid)
        keys=list(islice(Sampler(row['seed']).keys(doc['search']['scope']),len(values)+1))
        self.outcomes.update(zip(keys,values))
        # A missed stop must fail quickly, even on an unlimited task.
        self.provider.failed=keys[-1] if mode=='continuous' else None
        self.api(dict(action='start',id=pid,doc=doc))
        end=monotonic()+10
        while self.api.jobs.status(pid)['status']=='running':
            self.assertLess(monotonic(),end)
            sleep(.005)
        return pid,self.api.store.get(pid)

    def test_tier_evidence_regrade_and_independent_collection(self):
        pid,row=self.run_job([0,1,2,3])
        self.assertEqual([(h['tier'],h['score']) for h in row['hits']],
                         [('purple',0),('gold',.25),('gold',.75),('rainbow',1)])
        result=self.api(dict(action='results',id=pid))
        self.assertEqual([h['score'] for h in result['items']],[1,.75,.25,0])
        hit=result['items'][2]
        self.assertEqual([(p['id'],p['met'],p['weight']) for p in hit['preferences']],
                         [('eye.single',True,1),('skirt.heavy',False,3)])
        self.api(dict(action='collect',id=pid,portal=hit['portal']))
        doc=row['doc']
        doc['filter']['prefer']=[]
        self.api(dict(action='save',id=pid,doc=doc))
        for h in self.api(dict(action='results',id=pid))['items']:
            self.assertEqual((h['tier'],h['score'],h['preferences']),('gold',None,[]))
        self.api(dict(action='delete',id=pid))
        item,=self.api(dict(action='library'))['items']
        self.assertEqual((item['tier'],item['preferences']),('gold',hit['preferences']))

    def test_cap_evicts_weakest_then_oldest_without_losing_progress(self):
        values=[3,2,1]+[0]*102+[1,2]
        pid,row=self.run_job(values)
        self.assertEqual(row['progress']['count'],len(values))
        self.assertEqual(row['job']['hits'],len(values))
        self.assertEqual(len(row['hits']),100)
        self.assertEqual([h['score'] for h in row['hits']],[1,.75,.25]+[0]*95+[.25,.75])
        from src.search.verify import portal
        keys=list(islice(Sampler(row['seed']).keys(row['doc']['search']['scope']),len(values)))
        self.assertEqual([h['portal'] for h in row['hits']],[portal(k,2) for k in keys[:3]+keys[10:]])
        self.assertEqual(self.api(dict(action='results',id=pid))['latestPortal'],portal(keys[-1],2))
        _,second=self.run_job([3]*99+[2,1,0])
        self.assertEqual([h['score'] for h in second['hits']],[1]*99+[.75])
        self.assertFalse(any({'image','mesh','preview','thumbnail'}&h.keys() for h in second['hits']))

    def test_stopping_requires_verified_tier_and_respects_finite_budget(self):
        for stop,n in [('any',1),('gold',2),('rainbow',3)]:
            _,row=self.run_job([0,1,3,2],mode='continuous',stopRule=stop)
            self.assertEqual((row['job']['status'],row['job']['done']),('done',n))
            self.assertEqual(row['progress']['count'],n)
        _,row=self.run_job([3,0],mode='continuous',stopRule='gold')
        self.assertEqual(row['job']['done'],1)
        _,row=self.run_job([0,1],mode='continuous',prefer=False,stopRule='gold')
        self.assertEqual(row['hits'][0]['tier'],'gold')
        self.assertEqual(row['job']['done'],1)
        _,row=self.run_job([0,1],mode='continuous',stopOnMatch=True)
        self.assertEqual(row['job']['done'],1)
        _,row=self.run_job([0,1],mode='continuous',stopOnMatch=True,stopRule='none')
        self.assertEqual((row['job']['status'],row['job']['done']),('blocked',2))
        _,row=self.run_job([0,3],mode='ten',stopRule='any')
        self.assertEqual(row['job']['done'],20)

    def test_changed_preferences_cannot_leave_the_new_search_with_a_full_old_window(self):
        pid,row=self.run_job([3]*100)
        oldest=row['hits'][0]['portal']
        doc=row['doc']
        doc['filter']['prefer']=[dict(id='body.spine',weight=1)]
        doc['search'].update(mode='continuous',stopRule='any')
        self.api(dict(action='start',id=pid,doc=doc))
        end=monotonic()+5
        while self.api.jobs.status(pid)['status']=='running':
            self.assertLess(monotonic(),end)
            sleep(.005)
        kept=self.api.store.get(pid)
        self.assertEqual(kept['progress']['count'],101)
        self.assertEqual(len(kept['hits']),100)
        self.assertNotIn(oldest,[h['portal'] for h in kept['hits']])
        self.assertEqual(kept['hits'][-1]['tier'],'purple')
        self.assertEqual(kept['hits'][:-1],row['hits'][1:])

    def test_archived_preference_projection_does_not_mutate_snapshot(self):
        from src.search.projects import _display_hit
        jet=dict(id='jets.1',weight=2,met=False)
        tank=dict(id='landing.tank',weight=1,met=True)
        saved=dict(score=1/3,preferences=[jet,tank])
        shown=_display_hit(saved,True)
        self.assertEqual((shown['preferences'],shown['score'],shown['tier']),([tank],1,'rainbow'))
        self.assertEqual(saved,dict(score=1/3,preferences=[jet,tank]))
        shown=_display_hit(dict(score=0,preferences=[jet]),False)
        self.assertEqual((shown['preferences'],shown['score'],shown['tier']),([],None,'gold'))

    def test_server_routes_paint_sets_and_part_attitude(self):
        import http.client
        import json
        with TemporaryDirectory() as folder,serve(lambda _:None,folder) as server:
            origin='http://'+server.host
            client=http.client.HTTPConnection(*server.server_address)
            def post(action,**args):
                client.request('POST','/api',json.dumps(dict(action=action,**args)),
                               {'Content-Type':'application/json','Origin':origin,'X-Token':server.token})
                with client.getresponse() as response:
                    result=json.loads(response.read())
                    self.assertEqual(response.status,200,result)
                    return result
            try:
                doc=post('init')['skeleton']
                doc=post('attitude',path='wing',value='_WINGS_V',mode='prefer',doc=doc,
                         assembly=True)['doc']
                doc=post('paint',path='SENTINELPROC.OVERLAY',values=['2','4'],mode='prefer',doc=doc)['doc']
                self.assertEqual(doc['filter']['prefer'][0]['id'],'part:wing=_WINGS_V')
                self.assertEqual(doc['filter']['paint'][0]['keys'],
                                 ['SENTINELPROC.OVERLAY=2','SENTINELPROC.OVERLAY=4'])
            finally:
                client.close()


def live_check():
    """Recheck and grade a known ship, then exercise a real continuous draw."""
    from tests.live import require_live
    from src.search.verify import parse,verify
    source=require_live()
    try:
        key,_=parse('60A7997DFD2A')
        base=source.base(key)
        for preferences,expected in [([],('gold',None)),(['landing.basic'],('purple',0)),
                                     (['landing.basic','landing.tank'],('gold',.5)),(['landing.tank'],('rainbow',1))]:
            rule=blank()['filter']
            rule['prefer']=[dict(id=k,weight=1) for k in preferences]
            hit=verify(source,key,base,rule).hit
            assert (hit['tier'],hit['score'])==expected
            assert [p['met'] for p in hit['preferences']]==[k=='landing.tank' for k in preferences]
            print(hit['portal'],hit['tier'],hit['score'],flush=True)
        with TemporaryDirectory() as tmp,serve(lambda _:None,tmp,source) as server:
            api=server.dispatch
            doc=api(dict(action='paint',doc=blank(),path='SENTINELPROC.OVERLAY',
                         mode='prefer',values=['2','4']))['doc']
            doc['search'].update(mode='continuous',stopRule='rainbow',
                                 scope=dict(kind='manualCenter',center=list(key[:3]),radius=0))
            # Exercise the first settled position against the known replay.
            # The private process still receives only a system address.
            seed=next(s for s in range(20000) if next(Sampler(s).keys(doc['search']['scope']))==key)
            pid=api.store.create(doc,seed=seed)['id']
            api(dict(action='start',id=pid,doc=doc))
            end=monotonic()+60
            while api.jobs.status(pid)['status']=='running':
                assert monotonic()<end
                sleep(.03)
            job=api.jobs.status(pid)
            assert (job['status'],job['done'],job['hits'])==('done',1,1),job
            item,=api(dict(action='results',id=pid))['items']
            assert item['tier']=='rainbow' and item['portal']==hit['portal']
            preference,=item['preferences']
            assert preference['met'] and preference['keys']==doc['filter']['paint'][0]['keys']
            api(dict(action='collect',id=pid,portal=item['portal']))
            favorite,=api(dict(action='library'))['items']
            assert favorite['preferences']==item['preferences']
            print(item['portal'],job['status'],job['done'],preference,flush=True)
    finally:
        source.provider.close()
        source.model.close()
