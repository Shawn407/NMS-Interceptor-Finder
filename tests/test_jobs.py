"""Synthetic providers and an in-memory CAS store for scheduler isolation."""
from collections import Counter
from concurrent.futures import Future
from copy import deepcopy
from itertools import islice
from threading import Event
from time import monotonic, sleep, time_ns
import unittest
from unittest.mock import patch

from src.adapters.source import Source
from src.core.design import blank
from src.search.jobs import Jobs, _signature
from src.search.sampler import Sampler, TOTAL


class Memory:
    def __init__(self):
        self.rows = {k: dict(id=k, doc=blank(), progress=None, generation=0, revision=0,
                             job={}, hits=[], seed=109) for k in 'abcd'}

    def get(self, k):
        return deepcopy(self.rows[k])

    def save(self, row):
        if self.rows[row['id']]['revision'] != row['revision']:
            raise ValueError('版本已变化')
        row['revision'] += 1
        self.rows[row['id']] = deepcopy(row)


class Provider:
    name = '测试'
    domain='synthetic'
    timeout=4
    def cancel(self): self.gate.set()
    version = '1'
    environment = 'synthetic'

    def __init__(self):
        self.reads = Counter()
        self.failed = None
        self.gate = Event()
        self.gate.set()
        self.valid = False

    def base(self, key):
        self.reads[key] += 1
        if not self.gate.wait(4) or self.failed == key:
            raise TimeoutError
        return dict(address=key, valid=self.valid, build='test', inhabited=True,
                    seed='0x0000000000000101')

    def confirm(self, key):
        return dict(address=key, valid=True, build='test', inhabited=True,
                    seed='0x0000000000000101', parts=['A'], selections=[dict(path='p', optionId='A')],
                    colours={'M':'1'}, flightEmitters=['A'], planets=[dict(index=2, dissonant=True)])


class StreamedChecks(unittest.TestCase):
    def setUp(self):
        self.db = Memory()
        self.reader = Provider()
        self.reader.parallelism = 1
        self.reader.bind = lambda fn: fn
        self.reader.scan = self.scan
        self.sent = []
        self.cut = None
        self.jobs = Jobs(self.db, Source(self.reader, 'test', 'test', True))
        self.jobs.WINDOW = 32
        self.addCleanup(self.jobs.close)
        self.doc = blank()
        self.doc['search']['batchSize'] = 113

    def scan(self, keys, receive):
        for i, key in enumerate(keys):
            if key == self.cut:
                raise OSError('interrupted at item')
            self.sent.append(key)
            receive(i, dict(address=key, valid=False, build='test', hasInterceptor=False))

    def run_batch(self, resume=False):
        if resume:
            self.jobs.resume('a')
        else:
            self.jobs.start('a', self.doc)
        end = monotonic()+5
        while monotonic() < end:
            job = self.jobs.status('a')
            if job['status'] != 'running':
                return job
            sleep(.005)
        self.fail('batch not settled')

    def test_bounded_prefetch_and_ordered_checkpoints(self):
        expected = list(islice(Sampler(109).keys(self.doc['search']['scope']),113))
        job = self.run_batch()
        self.assertEqual((job['status'],job['done'],job['remaining']),('done',113,0))
        self.assertCountEqual(self.sent,expected)
        self.assertEqual(self.db.rows['a']['progress']['count'],113)
        self.assertFalse(self.jobs.shared)

    def test_stream_failure_keeps_unsettled_head_for_resume(self):
        expected = list(islice(Sampler(109).keys(self.doc['search']['scope']),113))
        self.cut = expected[20]
        job = self.run_batch()
        self.assertEqual((job['status'],job['done'],job['remaining']),('blocked',20,93))
        self.assertEqual(self.db.rows['a']['progress']['count'],20)
        self.cut = None
        job = self.run_batch(resume=True)
        self.assertEqual((job['status'],job['done'],job['remaining']),('done',113,0))
        self.assertEqual(self.db.rows['a']['progress']['count'],113)


class Scheduling(unittest.TestCase):
    def setUp(self):
        self.store = Memory()
        self.provider = Provider()
        self.source = Source(self.provider, 'test', 'test', True)
        self.jobs = Jobs(self.store, self.source)
        self.addCleanup(lambda: self.jobs.close())
        self.addCleanup(self.provider.gate.set)
        self.doc = blank()
        self.doc['search']['batchSize'] = 8

    def wait(self, k):
        end = monotonic()+5
        while monotonic() < end:
            job = self.jobs.status(k)
            if job['status'] != 'running':
                return job
            sleep(.005)
        self.fail('调度超时')

    def test_shared_then_late(self):
        self.provider.gate.clear()
        self.provider.valid = True
        for k in 'abc':
            self.jobs.start(k, self.doc)
        end = monotonic()+2
        while monotonic() < end and any(self.jobs.status(k)['inFlight'] < 8 for k in 'abc'):
            sleep(.005)
        self.provider.gate.set()
        self.assertEqual(sum(self.wait(k)['done'] for k in 'abc'), 24)
        self.assertEqual(sum(self.provider.reads.values()), 8)
        self.jobs.start('d', self.doc)
        self.assertEqual(self.wait('d')['hits'], 8)
        self.assertEqual(sum(self.provider.reads.values()), 16)

    def test_reveals_follow_commits_and_keep_only_recent_events(self):
        self.provider.valid = True
        self.doc['search'].update(mode='continuous',stopOnMatch=True)
        before=time_ns()//1_000_000
        self.jobs.start('a',self.doc)
        self.assertEqual(self.wait('a')['hits'],1)
        first=self.jobs.reveals(0,False)
        self.assertEqual(first['seq'],1)
        event,=first['events']
        self.assertLessEqual(before,event['at'])
        self.assertLessEqual(event['at'],time_ns()//1_000_000)
        self.assertEqual(event,dict(seq=1,id='a',portal=self.store.get('a')['hits'][0]['portal'],at=event['at']))
        event['portal']='tampered'
        self.assertNotEqual(event,self.jobs.reveals(0,False)['events'][0])
        self.assertEqual(self.jobs.reveals(1,False),dict(seq=1,events=[]))
        self.doc['search'].update(mode='single',batchSize=802)
        self.jobs.start('b',self.doc)
        self.jobs.controllers.shutdown(wait=True)
        self.assertEqual(self.jobs.status('b')['hits'],802)
        stream=self.jobs.reveals(0,False)
        self.assertEqual(stream['seq'],803)
        self.assertEqual([e['seq'] for e in stream['events']],list(range(4,804)))
        self.assertTrue(all(e['id']=='b' for e in stream['events']))
        tail=self.jobs.reveals(703,True)['events']
        self.assertEqual([e['portal'] for e in tail],[h['portal'] for h in self.store.get('b')['hits']])

    def test_reveals_ignore_late_confirmation_and_write_failure(self):
        self.provider.valid=True
        entered,release=Event(),Event()
        self.addCleanup(release.set)
        original=self.provider.confirm
        def confirm(key):
            entered.set()
            release.wait(4)
            return original(key)
        self.provider.confirm=confirm
        self.jobs.start('a',self.doc)
        self.assertTrue(entered.wait(2))
        self.jobs.pause('a')
        release.set()
        save=self.store.save
        def fail_on_hit(row):
            if row['hits']:
                raise OSError('test write failure')
            save(row)
        with patch.object(self.store,'save',side_effect=fail_on_hit):
            for key,mode in (('b','single'),('c','continuous')):
                self.doc['search'].update(mode=mode,stopOnMatch=True)
                self.jobs.start(key,self.doc)
                self.assertEqual(self.wait(key)['status'],'blocked')
        self.jobs.controllers.shutdown(wait=True)
        self.assertEqual(self.jobs.reveals(0,False),dict(seq=0,events=[]))
        for key in 'abc':
            self.assertEqual(self.store.get(key)['hits'],[])

    def test_live_watch_scope_and_prefix(self):
        self.jobs.start('a', self.doc)
        self.assertEqual(self.wait('a')['scopeRemaining'], TOTAL-8)
        seen = self.jobs.watch('a')
        self.assertEqual(seen['count'], 8)
        first = self.store.get('a')['progress']['cells'][0][:3]
        self.doc['search']['scope'] = dict(kind='manualCenter', center=first, radius=0)
        sampler = Sampler(109, self.store.get('a')['progress'])
        prefix = set(islice(sampler.keys(self.doc['search']['scope']), 3))
        original = self.provider.base
        self.provider.gate.clear()

        def gated(key):
            if key in prefix:
                return dict(address=key, valid=False, build='test')
            return original(key)
        self.provider.base = gated
        self.jobs.start('a', self.doc)
        deadline = monotonic()+2
        while self.jobs.status('a')['done'] != 3:
            self.assertLess(monotonic(), deadline)
            sleep(.005)
        with patch.object(self.store, 'get', side_effect=AssertionError('运行中不应查库')):
            live = self.jobs.watch('a')
            self.assertEqual(live['job'], self.jobs.status('a'))
            self.assertEqual(live['count'], 11)
            self.assertEqual(live['job']['scopeRemaining'], 767-11)
            self.assertEqual(live['signature'], seen['signature'])
            self.assertEqual(self.jobs.watch('a'), live)
        self.jobs.pause('a')
        self.assertEqual(self.jobs.watch('a')['job']['scopeRemaining'], 767-11)
        self.jobs.resume('a')
        self.assertEqual(self.wait('a')['scopeRemaining'], 767-16)
        self.doc['search']['scope'] = dict(kind='randomCenter', radius=1)
        self.jobs.start('a', self.doc)
        self.assertEqual(self.wait('a')['scopeRemaining'], TOTAL-24)
        self.assertEqual(self.jobs.watch('a')['count'], 24)

    def test_watch_refreshes_only_on_hits(self):
        self.provider.valid = True
        self.provider.gate.clear()
        original = self.provider.confirm
        second = list(islice(Sampler(109).keys(self.doc['search']['scope']), 2))[-1]
        release = Event()
        self.addCleanup(release.set)

        def gated(key):
            if key == second and not release.wait(4):
                raise TimeoutError
            return original(key)
        self.provider.confirm = gated
        self.jobs.start('a', self.doc)
        with patch.object(self.store, 'get', side_effect=AssertionError('不应查库')), \
                patch('src.search.jobs._signature', wraps=_signature) as digest:
            before = self.jobs.watch('a')
            for _ in range(10):
                self.assertEqual(self.jobs.watch('a')['signature'], before['signature'])
            self.assertEqual(digest.call_count, 1)
            self.provider.gate.set()
            deadline = monotonic()+2
            while self.jobs.status('a')['done'] != 1:
                self.assertLess(monotonic(), deadline)
                sleep(.005)
            changed = self.jobs.watch('a')
            self.assertNotEqual(changed['signature'], before['signature'])
            snapshot = self.jobs.watch('a', results=True)
            self.assertEqual(changed['signature'], snapshot['signature'])
            self.assertEqual(changed['signature'], _signature(snapshot['hits']))
            self.assertEqual(digest.call_count, 2)
        release.set()
        self.assertEqual(self.wait('a')['done'], 8)
        self.assertFalse(self.jobs.signatures)
        self.assertNotEqual(self.jobs.watch('a')['signature'], changed['signature'])

    def test_failed_order_and_resume(self):
        key = list(islice(Sampler(109).keys(self.doc['search']['scope']), 4))[-1]
        self.provider.failed = key
        self.jobs.start('a', self.doc)
        job = self.wait('a')
        self.assertEqual((job['status'], job['done'], job['remaining']), ('blocked', 3, 5))
        self.assertIn(str(key),job['error'])
        self.assertEqual(self.provider.reads[key], 3)
        self.provider.failed = None
        self.jobs.resume('a')
        self.assertEqual(self.wait('a')['done'], 8)
        self.assertEqual(self.store.get('a')['progress']['count'], 8)

    def test_pause_stop_restart(self):
        self.provider.gate.clear()
        for k in 'abc':
            self.jobs.start(k, self.doc)
        self.jobs.pause('a')
        self.jobs.stop('b')
        self.provider.gate.set()
        self.assertEqual(self.wait('c')['status'], 'done')
        self.jobs.close()
        self.jobs = Jobs(self.store, self.source)
        self.assertEqual(self.jobs.status('a')['remaining'], 8)
        self.assertEqual(self.jobs.status('b')['status'], 'stopped')
        self.jobs.resume('a')
        self.assertEqual(self.wait('a')['done'], 8)
        with self.assertRaises(ValueError):
            self.jobs.resume('b')
        self.source.identity = ('new', 'test', '1', 'test')
        with self.assertRaises(ValueError):
            self.jobs.start('a', self.doc)

    def test_two_prior_versions_resume_and_keep_old_counters(self):
        from src.adapters.private import Private
        from src.search.jobs import _previous_version
        self.provider.version=Private.version
        self.provider.previous_version=Private.previous_version
        self.provider.predecessors=Private.predecessors
        current=Source(self.provider,'test','test',True)
        self.jobs.close()
        self.jobs=Jobs(self.store,current)
        for version in ('5b02525-readonly-1','5b02525-readonly-2'):
            row=self.store.get('a')
            row.update(doc=self.doc,identity=[self.provider.name,'test',version,self.provider.environment],
                       progress=None,job=dict(status='blocked',done=0,remaining=8,valid=0,hits=0,checks=0,round=1))
            row.pop('stats',None)
            self.store.save(row)
            self.assertEqual(_previous_version(row,current),version)
            self.jobs.resume('a')
            self.assertEqual(self.wait('a')['done'],8)
            self.assertEqual(self.store.get('a')['identity'][2],Private.version)
        row['identity'][1]='foreign'
        self.assertIsNone(_previous_version(row,current))

    def test_previous_provider_resumes_on_next_address_without_old_counts(self):
        old='5b02525-readonly-1'
        self.provider.version='5b02525-readonly-2'
        self.provider.previous_version=old
        current=Source(self.provider,'test','test',True)
        self.jobs.close()
        self.jobs=Jobs(self.store,current)
        row=self.store.get('a')
        sampler=Sampler(row['seed'])
        stream=sampler.keys(self.doc['search']['scope'])
        keys=[]
        for _ in range(8):
            key=next(stream)
            keys.append(key)
            if len(keys)<=3:
                sampler.settle(key)
        row.update(doc=self.doc,identity=[self.provider.name,'test',old,self.provider.environment],
                   job=dict(status='paused',done=3,remaining=5,valid=2,hits=1,checks=2,round=1),
                   progress=sampler.dump(),stats=dict(done=3,valid=2,hits=1),
                   hits=[dict(portal='200100000000',version=old)])
        self.store.save(row)
        previous=dict(version=old,done=3,valid=2,hits=1,checks=2)
        preview=self.jobs.status('a')
        self.assertEqual(preview['legacy'],previous)
        self.assertEqual([preview[k] for k in ('done','remaining','valid','hits','checks')],[3,5,0,0,0])
        self.assertEqual(self.jobs.watch('a')['job'],preview)
        self.assertEqual(self.store.get('a'),row)
        with patch.object(self.store,'save',side_effect=ValueError('测试写入失败')):
            with self.assertRaises(ValueError):
                self.jobs.resume('a')
        self.assertEqual(self.store.get('a'),row)
        self.provider.gate.clear()
        self.jobs.resume('a')
        self.jobs.pause('a')
        self.assertEqual(self.jobs.status('a')['legacy'],previous)
        self.provider.reads.clear()
        self.jobs.resume('a')
        after=self.wait('a')
        self.assertEqual(after['status'],'done')
        self.assertEqual([after[k] for k in ('done','remaining','valid','hits','checks')],[8,0,0,0,0])
        self.assertEqual(after['legacy'],previous)
        self.assertEqual(set(self.provider.reads),set(keys[3:]))
        updated=self.store.get('a')
        self.assertEqual(updated['progress']['count'],8)
        self.assertEqual(updated['hits'],row['hits'])
        self.assertEqual(updated['identity'],list(current.identity))
        self.assertEqual([updated['stats'][k] for k in ('done','valid','hits')],[8,0,0])
        self.assertEqual(updated['stats']['legacy']['valid'],2)
        self.assertEqual(updated['stats']['legacy']['hits'],1)
        self.assertEqual(self.jobs.reveals(0,False),dict(seq=0,events=[]))

    def test_previous_provider_does_not_relax_identity_checks(self):
        current='5b02525-readonly-2'
        old='5b02525-readonly-1'
        self.provider.version=current
        self.provider.previous_version=old
        self.jobs.close()
        self.jobs=Jobs(self.store,Source(self.provider,'test','test',True))
        row=self.store.get('a')
        row['job']=dict(status='paused',done=0,remaining=8,valid=0,hits=0,checks=0)
        for i in (0,1,2,3,None):
            row['identity']=[self.provider.name,'test',old,self.provider.environment]
            if i is None:
                del self.provider.previous_version
            else:
                row['identity'][i]='different'
            self.store.save(row)
            with self.subTest(changed=i),self.assertRaises(ValueError):
                self.jobs.resume('a')
            self.assertEqual(self.store.get('a'),row)

    def test_edit_before_first_upgrade_preserves_both_counter_snapshots(self):
        self.provider.previous_version='5b02525-readonly-1'
        self.provider.version='5b02525-readonly-2'
        self.jobs.close()
        self.jobs=Jobs(self.store,Source(self.provider,'test','test',True))
        row=self.store.get('a')
        old=self.provider.previous_version
        sampler=Sampler(row['seed'])
        for key in islice(sampler.keys(self.doc['search']['scope']),11):
            sampler.settle(key)
        row.update(identity=[self.provider.name,'test',old,self.provider.environment],
                   doc=self.doc,progress=sampler.dump(),stats=dict(done=11,valid=9,hits=4),
                   job=dict(status='paused',done=5,remaining=3,valid=4,hits=2,checks=3),
                   hits=[dict(portal='200100000000',version=old)])
        self.store.save(row)
        changed=deepcopy(self.doc)
        changed['filter']['must']=['jets.1']
        with patch.object(self.store,'save',side_effect=ValueError('测试写入失败')):
            with self.assertRaises(ValueError):
                self.jobs.save_design('a',changed,row['generation'])
        self.assertEqual(self.store.get('a'),row)
        self.jobs.save_design('a',changed,row['generation'])
        old_job=dict(version=old,done=5,valid=4,hits=2,checks=3)
        expected=dict(row['stats'],version=old,job=old_job)
        saved=self.store.get('a')
        self.assertEqual(saved['stats'],dict(done=0,valid=0,hits=0,legacy=expected))
        for field in ('hits','seed','identity','progress'):
            self.assertEqual(saved[field],row[field])
        changed['search']['scope'].update(kind='manualCenter',center=[1,2,3],radius=0)
        self.jobs.save_design('a',changed)
        self.jobs.start('a',changed)
        self.assertEqual(self.wait('a')['done'],8)
        after=self.store.get('a')
        self.assertEqual(after['stats'],dict(done=8,valid=0,hits=0,legacy=expected))
        self.assertEqual(after['progress']['count'],19)
        self.assertEqual(after['hits'],row['hits'])

    def test_region_job_budget_covers_timed_retries_without_infinite_wait(self):
        self.provider.previous_version='old'
        self.provider.timeout=45
        self.provider.valid=True
        base,confirm=self.provider.base,self.provider.confirm
        proof=dict(normalCount=800,starType=1,anomaly=0)
        self.provider.base=lambda key:dict(base(key),**proof)
        self.provider.confirm=lambda key:dict(confirm(key),**proof)
        self.doc['search']['batchSize']=1
        observed=[]
        original=Future.result
        def timed(future,timeout=None):
            observed.append(timeout)
            return original(future,timeout=timeout)
        with patch.object(Future,'result',timed):
            self.jobs.start('a',self.doc)
            self.assertEqual(self.wait('a')['hits'],1)
        self.assertEqual(len(observed),2)
        for timeout in observed:
            self.assertTrue(3*self.provider.timeout<=timeout<=180,timeout)

    def test_start_replacement_checks_current_generation(self):
        self.provider.gate.clear()
        self.jobs.start('a', self.doc)
        running = self.jobs.status('a')['generation']
        with self.assertRaises(ValueError):
            self.jobs.start('a', self.doc, replace_generation=running)
        self.jobs.pause('a')
        paused = self.store.get('a')
        generation = self.jobs.status('a')['generation']
        self.assertEqual(paused['generation'], generation)
        self.assertNotEqual(generation, running)
        for stale in (None, running, str(generation), float(generation)):
            with self.assertRaises(ValueError):
                self.jobs.start('a', self.doc, replace_generation=stale)
            self.assertEqual(self.store.get('a'), paused)
        self.jobs.resume('a')
        self.assertEqual(self.wait('a')['done'], 8)
        with self.assertRaises(ValueError):
            self.jobs.start('a', self.doc, replace_generation=generation)

    def test_blocked_replacement_keeps_progress(self):
        keys = list(islice(Sampler(109).keys(self.doc['search']['scope']), 4))
        self.provider.failed = keys[-1]
        self.jobs.start('a', self.doc)
        blocked = self.wait('a')
        self.assertEqual(blocked['status'], 'blocked')
        before = self.store.get('a')
        with self.assertRaises(ValueError):
            self.jobs.start('a', self.doc)
        self.assertEqual(self.store.get('a'), before)
        self.provider.failed = None
        self.doc['search']['batchSize'] = 2
        self.jobs.start('a', self.doc, replace_generation=blocked['generation'])
        self.assertEqual(self.wait('a')['done'], 2)
        self.assertEqual(self.store.get('a')['progress']['count'], 5)
        self.assertEqual([self.provider.reads[key] for key in keys[:3]], [1, 1, 1])

    def test_snapshot_and_shared_work_during_confirmed_save(self):
        # Three settled misses can still be in memory while both projects wait
        # on the fourth address. Replacing A must leave B's shared work intact.
        keys = list(islice(Sampler(109).keys(self.doc['search']['scope']), 4))
        original = self.provider.base
        self.provider.gate.clear()
        both_issued = Event()
        self.addCleanup(both_issued.set)

        def gated(key):
            if key in keys[:3]:
                if not both_issued.wait(4):
                    raise TimeoutError
                return dict(address=key, valid=False, build='test')
            return original(key)
        self.provider.base = gated
        for pid in 'ab':
            self.jobs.start(pid, self.doc)
        deadline = monotonic()+2
        # Do not release the shared prefix until both controllers subscribe.
        while any(self.jobs.status(pid)['inFlight'] != 8 for pid in 'ab'):
            self.assertLess(monotonic(), deadline)
            sleep(.005)
        both_issued.set()
        while any(self.jobs.status(pid)['done'] != 3 for pid in 'ab'):
            self.assertLess(monotonic(), deadline)
            sleep(.005)
        job = self.jobs.status('a')
        self.jobs.save_design('a', dict(self.doc, name='已修改'), job['generation'])
        saved = self.store.get('a')
        self.assertEqual(saved['progress']['count'], 3)
        self.assertEqual(saved['stats']['done'], 3)
        self.assertFalse(self.provider.gate.is_set())
        self.provider.gate.set()
        self.assertEqual(self.wait('b')['done'], 8)
        self.assertEqual(self.provider.reads[keys[3]], 1)
        self.assertEqual(self.store.get('a'), saved)

    def test_unknown_prefix(self):
        self.provider.valid=True
        original=self.provider.confirm
        key=list(islice(Sampler(109).keys(self.doc['search']['scope']),4))[-1]
        self.doc['filter']['must']=['hull.black']
        self.provider.confirm=lambda k:dict(original(k),facts={} if k==key else {'hull.black':False})
        self.jobs.start('a',self.doc)
        job=self.wait('a')
        self.assertEqual((job['status'],job['done'],job['remaining'],job['hits']),('blocked',3,5,0))
        self.assertIn('黑色机身',job['error'])
        self.assertIn('hull.black',job['error'])
        self.assertIn(str(key),job['error'])
        self.assertEqual(self.jobs.reveals(0,False),dict(seq=0,events=[]))
        self.assertEqual(self.store.get('a')['progress']['count'],3)
        self.provider.confirm=lambda k:dict(original(k),facts={'hull.black':k==key})
        self.jobs.resume('a')
        job=self.wait('a')
        self.assertEqual((job['done'],job['hits'],job['remaining']), (8,1,0))
        self.assertEqual(self.store.get('a')['progress']['count'],8)

    def test_late_writes(self):
        self.provider.gate.clear()
        self.jobs.start('a',self.doc)
        self.jobs.start('b',self.doc)
        self.jobs.pause('a')
        self.jobs.stop('b')
        del self.store.rows['b']
        saved=self.store.get('a')
        self.provider.gate.set()
        self.jobs.controllers.shutdown(wait=True)
        self.assertEqual(saved,self.store.get('a'))
        self.assertNotIn('b',self.store.rows)

    def test_unsupported(self):
        from src.search.projects import Projects
        from src.designer.workshop import Workshop
        self.provider.unsupported={'hull.black'}
        self.doc['filter']['must']=['hull.black']
        with self.assertRaises(ValueError):
            Projects(Workshop(),self.source,self.store,self.jobs,None).checked(self.doc)

    def test_modes(self):
        self.provider.valid = True
        self.doc['search'].update(mode='continuous', stopOnMatch=True)
        self.jobs.start('a', self.doc)
        self.assertEqual(self.wait('a')['done'], 1)
        self.doc['search'].update(mode='ten', batchSize=12)
        self.jobs.start('a', self.doc)
        self.assertEqual(self.wait('a')['done'], 120)
        self.assertEqual(len(self.store.get('a')['hits']), 100)
        self.doc['search'].update(mode='continuous', scope=dict(kind='manualCenter',
                                                             radius=0, center=[0, 0, 0]))
        self.doc['filter']['must'] = ['part:p=B']
        self.jobs.start('a', self.doc)
        job = self.wait('a')
        self.assertEqual((job['status'], job['hits'], job['done']), ('exhausted', 0, 767))
        self.assertEqual(self.store.get('a')['progress']['count'], 888)
