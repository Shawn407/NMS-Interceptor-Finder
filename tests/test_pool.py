"""Controlled scheduling and lifecycle checks. Real work is tested separately."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
import unittest

from src.adapters.private import BUILD, Private
from src.adapters.pool import Pool, worker_count
from src.search.lucky import Lucky
from src.core.design import blank
from src.search.verify import verify


class Worker:
    def __init__(self,role):
        self.role=role
        self.calls=Counter()
        self.closed=False
        self.last=None

    def request(self,op,**payload):
        self.calls[op]+=1
        if self.closed:
            raise InterruptedError
        if op.startswith('warm'):
            return dict(build=BUILD)
        if op=='map':
            time.sleep(.005)
            return dict(normalCount=16)
        key=payload['key']
        if op=='resolve':
            assert self.last==key
            return dict(parts=['_PIT_C'],selections=[dict(path='_PIT_',optionId='_PIT_C')],
                        deepCatalogue=True,colours={'SENTINELPROC.OVERLAY':'3'})
        self.last=key
        time.sleep(.003)
        planet=dict(index=1,dissonant=True,biome='Weird' if key[-1]==2 else 'Lush',buildingLevel='Full')
        row=dict(address=key,build=BUILD,valid=True,inhabited=True,abandoned=False,uncharted=False,
                 normalCount=16,starType=0,anomaly=0,seed='0x0000000000000001',
                 hasInterceptor=True,planets=[planet])
        if op=='recheck':
            row.update(self.request('resolve',key=key),flightEmitters=['A'])
        return row

    def close(self):
        self.closed=True


class PoolTests(unittest.TestCase):
    def setUp(self):
        self.created=[]
        def spawn(role):
            w=Worker(role)
            self.created.append(w)
            return w
        self.pool=Pool(Path('unused'),count=3,factory=spawn)
        self.addCleanup(self.pool.close)
        self.client=self.pool.client('jobs')
        self.total=lambda op:sum(w.calls[op] for w in self.created)

    def test_region_boundary_singleflight_and_eviction(self):
        with ThreadPoolExecutor(8) as executor:
            rows=list(executor.map(self.client.base,[(0,0,0,i) for i in range(16,49)]))
        self.assertTrue(all(r['valid'] is False for r in rows))
        self.assertEqual((self.total('map'),self.total('scan')),(1,0))
        self.assertTrue(self.client.base((0,0,0,15))['valid'])
        for x in range(1,130):
            self.client.base((x,0,0,50))
        self.client.base((0,0,0,16))
        self.assertEqual(self.total('map'),131)

    def test_stale_call_and_retry_cannot_recreate_cancelled_processes(self):
        query=self.client.bind(self.client.base)
        key=(1,0,0,1)
        query(key)
        self.pool.client('lucky').cancel()
        query(key)
        self.assertEqual(len(self.created),4)
        self.client.cancel()
        with self.assertRaises(InterruptedError):
            query(key)
        self.assertEqual(len(self.created),4)
        self.client.bind(self.client.base)(key)
        self.assertEqual(len(self.created),8)

    def test_cached_ghost_does_not_wait_for_unrelated_region(self):
        key=(0,0,0,26)
        self.client.base(key)
        ready=threading.Event()
        release=threading.Event()
        def hold(*a,**kw):
            ready.set()
            release.wait(4)
            return dict(normalCount=16)
        self.created[0].request=hold
        with ThreadPoolExecutor(2) as pool:
            miss=pool.submit(self.client.base,(5,0,0,30))
            try:
                self.assertTrue(ready.wait(1))
                self.assertFalse(pool.submit(self.client.base,key).result(timeout=.5)['valid'])
            finally:
                release.set()
            self.assertFalse(miss.result()['valid'])

    def test_budget(self):
        self.assertEqual(worker_count(1,10000,10000),1)
        self.assertLessEqual(worker_count(20,1000,8000),2)
        self.assertLessEqual(worker_count(20,9000,1400),2)
        self.assertGreater(worker_count(20,5000,12000),1)
        self.assertLess(worker_count(20,5000,12000),18)

    def test_filtered_before_geometry_and_full_confirm(self):
        from src.adapters.source import Source
        source=Source(self.client,BUILD,BUILD,True)
        rule=blank()['filter']
        def one(i):
            key=(0,0,0,i)
            return verify(source,key,source.base(key),rule)
        self.assertEqual(one(2).kind,'empty')
        self.assertEqual(self.total('resolve'),0)
        rule['exclude']=['SENTINELPROC.OVERLAY=3']
        self.assertEqual(one(1).kind,'rejected')
        self.assertEqual(self.total('recheck'),0)
        rule['exclude']=[]
        self.assertEqual(one(3).hit['jetCount'],1)
        self.assertEqual(self.total('recheck'),1)
        rule['must']=['not.proven']
        self.assertEqual(one(4).kind,'unknown_evidence')

    def test_parallel_worker_ownership_stop_restart_and_close(self):
        with ThreadPoolExecutor(12) as executor:
            rows=list(executor.map(self.client.base,[(0,0,0,i) for i in range(1,16)]))
        self.assertEqual(len(rows),15)
        self.assertEqual(sum(bool(w.calls['scan']) for w in self.created),3)
        self.client.cancel()
        self.assertTrue(all(w.closed for w in self.created))
        self.assertTrue(self.client.base((0,0,0,3))['valid'])
        self.pool.close()
        self.assertTrue(all(w.closed for w in self.created))
        with self.assertRaises(InterruptedError):
            self.client.base((0,0,0,5))

    def test_map_warmup_only_prepares_one_random_region(self):
        from src.adapters.source import Source
        from src.search.sampler import Sampler
        provider=self.pool.client('lucky')
        draw=Lucky(Source(provider,BUILD,BUILD,True))
        self.addCleanup(draw.close)
        self.pool.preheat()
        prep=draw.prime()
        prep.result(timeout=2)
        expected=next(Sampler(draw.first_seed).keys(dict(kind='randomCenter',radius=1)))
        self.assertEqual(next(draw._keys()),expected)
        self.assertEqual((self.total('map'),self.total('scan'),self.total('recheck')),(1,0,0))
        self.assertIsNone(draw.first_seed)
        self.client.cancel()
        self.assertIsNone(draw.prime())
        self.assertTrue(all(w.closed for w in self.created))

    def test_draw_takes_first_in_order_and_bounds_speculation(self):
        from src.adapters.source import Source
        provider=self.pool.client('lucky')
        first=threading.Event()
        original=provider.base
        def slow(key):
            if key[3]==1:
                if not first.wait(3):raise RuntimeError
            else:first.set()
            return original(key)
        provider.base=slow
        draw=Lucky(Source(provider,BUILD,BUILD,True))
        self.addCleanup(draw.close)
        draw._keys=lambda:((0,0,0,i) for i in range(1,16))
        ticket=draw.start()['ticket']
        end=time.monotonic()+5
        while (row:=draw.status(ticket))['status']=='running':
            self.assertLess(time.monotonic(),end)
            time.sleep(.01)
        self.assertEqual(row['status'],'done',row)
        self.assertEqual(row['done'],1)
        self.assertEqual(row['hit']['portal'],'100100000000')
        self.assertLessEqual(self.total('scan'),6)
        self.assertEqual(self.total('recheck'),1)


@unittest.skipUnless(sys.platform=='win32','Windows process tree')
class ProcessTree(unittest.TestCase):
    def test_descendant_reaped_on_cancel_and_timeout(self):
        import ctypes
        kernel=ctypes.WinDLL('kernel32',use_last_error=True)
        kernel.OpenProcess.restype=ctypes.c_void_p
        with TemporaryDirectory() as tmp:
            Path(tmp,'worker.py').write_text(
                "import subprocess,sys,time,json\n"
                "p=subprocess.Popen([sys.executable,'-c','import time;time.sleep(9)'])\n"
                "sys.stdin.readline();print(json.dumps({'pid':p.pid}),flush=True);time.sleep(9)")
            for timeout in (False,True):
                engine=Private(tmp,sys.executable)
                self.addCleanup(engine.close)
                pid=engine.request('hello')['pid']
                handle=ctypes.c_void_p(kernel.OpenProcess(0x100000,False,pid))
                self.assertTrue(handle.value)
                try:
                    if timeout:
                        engine.timeout=.1
                        with self.assertRaises(TimeoutError):engine.request('wait')
                    else:engine.cancel()
                    self.assertEqual(kernel.WaitForSingleObject(handle,2000),0)
                finally:kernel.CloseHandle(handle)
