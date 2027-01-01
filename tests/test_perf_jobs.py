"""Window handoff, switch and metering regressions without a game installation."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path

from src.adapters import cli
from src.adapters.pool import Pool
from src.adapters.source import Source
from src.core.design import blank
from src.search.jobs import Jobs
from src.search.sampler import Sampler
from tests.test_jobs import Memory, Provider
from tests.test_pool import _Pipe, KEY
from itertools import islice


class Continuous(TestCase):
    def test_full_chunks_and_early_handoff(self):
        store = Memory()
        reader = Provider()
        reader.parallelism = 1
        reader.stream_verified = True
        reader.bind = lambda fn: fn
        captured, gate, next_batch = [], Event(), Event()

        def scan(keys, receive):
            captured.append(keys)
            if len(captured) == 1:
                for i, key in enumerate(keys):
                    receive(i, dict(address=key, valid=False, hasInterceptor=False))
                    if i == 7999:
                        self.assertTrue(next_batch.wait(4))
                        break
            else:
                next_batch.set()
            gate.wait(6)

        reader.scan = scan
        jobs = Jobs(store, Source(reader, 'test', 'test', True))
        self.addCleanup(jobs.close)
        self.addCleanup(gate.set)
        doc = blank()
        doc['search']['mode'] = 'continuous'
        jobs.start('a', doc)
        self.assertTrue(next_batch.wait(5))
        self.assertEqual([len(c) for c in captured], [10000, 10000])
        self.assertEqual(captured[0]+captured[1],list(islice(Sampler(109).keys(doc['search']['scope']),20000)))
        status = jobs.watch('a')['job']
        self.assertTrue(7500 <= status['done'] <= 8000)
        self.assertGreater(status['speed5'], 0)
        stopped = jobs.pause('a')
        self.assertEqual(stopped['done'], store.rows['a']['progress']['count'])
        self.assertFalse(jobs.shared)

    def test_active_seconds_and_rolling_speed(self):
        from src.search.jobs import Rates
        rate = Rates(100, 25, 5)
        for count in range(1, 21):
            rate.add(100+count/2)
        self.assertEqual(rate.read(110), (15, 3.0, 2.0))
        self.assertEqual(rate.read(112), (17, 2.6, 1.2))
        self.assertEqual(rate.read(116), (21, 2.1, 0.0))

    def test_structure_and_paint_take_priority_over_queued_mesh(self):
        from src.adapters.private import ModelQueue
        queue = ModelQueue()
        entered = []
        def enter(op):
            with queue.turn(op):
                entered.append(op)
        with ThreadPoolExecutor(3) as pool:
            with queue.turn('mesh'):
                tasks = [pool.submit(enter, op) for op in ('mesh','structure','paint')]
                with queue.condition:
                    self.assertTrue(queue.condition.wait_for(lambda: queue.waiting==2,timeout=2))
            for f in tasks:
                f.result(timeout=2)
        self.assertEqual(entered[-1],'mesh')

    def test_mode_interrupt_resumes_exact_unseen_suffix(self):
        old, new = _Pipe(), _Pipe()
        for pipe in (old, new):
            def report(request, events):
                if request['op']=='scan-sentinel':
                    events[0].update(threads=12,targetThreads=20,memoryThreadLimit=12)
            pipe.mutate=report
        with patch.object(cli,'verified_executable',return_value=Path('engine')), \
                patch.object(cli.process,'start',side_effect=[old,new]), \
                patch.object(cli.process,'stop',side_effect=lambda p:p.stopped.set()):
            pool=Pool(Path('unused'),model=None)
            client=pool.client('jobs')
            keys=[KEY, (1,0,0,2), (1,0,0,3), (1,0,0,4)]
            received=[]
            def receive(i,value):
                received.append((i,value['address']))
                if i==1:
                    old.block=True
            try:
                with ThreadPoolExecutor(1) as worker:
                    f=worker.submit(client.scan,keys,receive)
                    self.assertTrue(old.blocked.wait(3))
                    pool.set_load('max')
                    f.result(timeout=4)
                self.assertEqual(received,list(enumerate(keys)))
                self.assertEqual(new.requests[-1]['portals'],old.requests[-1]['portals'][2:])
                self.assertEqual(client.telemetry,dict(load='max',threads=12,targetThreads=20,memoryThreadLimit=12))
            finally:
                pool.close()
