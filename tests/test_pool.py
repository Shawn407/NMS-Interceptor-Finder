"""Exercise the public NDJSON protocol without installing a game or engine."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event
import unittest
from unittest.mock import Mock, call, patch

from src.adapters import cli
from src.adapters.private import BUILD, Private
from src.adapters.pool import Pool
from src.search.lucky import Lucky
from src.core.design import blank
from src.search.verify import portal, verify


def _events(request):
    """Minimal server transcript. Deliberately keep address 2 unsuitable."""
    op=request['op']
    if op=='hello':
        yield dict(event='done',protocol=1,version='0.3.0')
        return
    if op=='doctor':
        yield dict(event='started')
        yield dict(event='done',ok=True,gameBuild=BUILD)
        return
    start=dict(event='started',dimension=request['dimension'],load=request['load'],threads=1)
    if op=='locate':
        yield dict(start,total=1,portal=request['portal'],kind=request['kind'])
        yield dict(event='item',ordinal=1)
        yield dict(event='done',scanned=1,total=1)
        return
    assert op=='scan-sentinel' and request['all'] is True
    total=len(request['portals'])
    yield dict(start,total=total)
    for n,code in enumerate(request['portals'],1):
        index=int(code[1:4],16)
        suitable=index!=2
        world=dict(index=1,dissonant=True,biome='Lush' if suitable else 'Weird',
                   buildingLevel='Full' if suitable else 'Weird')
        yield dict(event='item',ordinal=n,input=code,normalCount=525,starType=4 if index>1000 else 0,anomaly=0,
                   seed='0x0000000000000001' if suitable else None,planets=[world],
                   status='eligible' if suitable else 'empty',portals=[code] if suitable else [],
                   portal=code if suitable else None)
        yield dict(event='progress',scanned=n)
    yield dict(event='done',scanned=total,total=total)


class _Pipe:
    """Replace only the OS pipe. Real Connection, Pool and Source handle messages."""
    def __init__(self):
        self.stdin=self.stdout=self
        self.requests=[]
        self.queue=deque()
        self.stopped=Event()
        self.blocked=Event()
        self.block=False
        self.mutate=None

    def write(self,line):
        request=json.loads(line)
        assert line.endswith(b'\n') and request['protocol']==1
        self.requests.append(request)
        events=[dict(id=request['id'],**event) for event in _events(request)]
        if self.mutate:
            self.mutate(request,events)
        self.queue.extend(events)

    def flush(self):
        pass

    def readline(self,limit):
        if self.block and self.requests[-1]['op']=='scan-sentinel':
            self.blocked.set()
            assert self.stopped.wait(5)
            return b''
        return (json.dumps(self.queue.popleft()).encode()+b'\n')[:limit]


def _appearance(seed):
    assert seed=='0x0000000000000001'
    row=dict(parts=['_PIT_C'],selections=[dict(path='_PIT_',optionId='_PIT_C')],
             deepCatalogue=True,colours={'SENTINELPROC.OVERLAY':'3'})
    return row


KEY=(1,0,0,1)


class PoolTests(unittest.TestCase):
    def setUp(self):
        self.child=_Pipe()
        self.checked=self.enterContext(patch.object(cli,'verified_executable',return_value=Path('engine')))
        self.start=self.enterContext(patch.object(cli.process,'start',return_value=self.child))
        self.stop=self.enterContext(patch.object(cli.process,'stop',side_effect=lambda p:p.stopped.set()))
        self.model=Mock(rows=None,catalogue_index=None)
        self.model.resolve.side_effect=_appearance
        self.pool=Pool(Path('unused'),model=self.model)
        self.addCleanup(self.pool.close)
        self.client=self.pool.client('jobs')

    def test_living_cold_start_skips_doctor_and_reports_only_its_own_threads(self):
        living=self.pool.client('living-search')
        living.scan([KEY],lambda *_:None,dimension=1)
        self.assertEqual([r['op'] for r in self.child.requests],['hello','doctor','scan-sentinel'])
        self.assertEqual(living.telemetry['threads'],1)
        self.assertEqual(self.client.telemetry,{})
        self.pool.set_load('max')
        living.locate('100100000001',0,lambda _:None,kind='living')
        self.assertEqual(living.telemetry['load'],'max')
        self.assertEqual(self.client.telemetry,{})

    def test_ordered_batch_preserves_repeated_addresses_and_defers_appearance(self):
        keys=[(1,0,0,i) for i in (3,2,1,3)]
        received=[]
        self.client.scan(keys,lambda i,row:received.append((i,row)))
        self.assertEqual([(i,r['address']) for i,r in received],list(enumerate(keys)))
        self.assertEqual([r['hasInterceptor'] for i,r in received],[True,False,True,True])
        self.assertEqual(self.child.requests[-1]['portals'],[portal(k,1) for k in keys])
        self.assertNotIn('manual',self.child.requests[-1])
        self.model.resolve.assert_not_called()
        self.assertFalse(self.client.resolve(received[1][1])['hasInterceptor'])
        self.model.resolve.assert_not_called()
        self.assertNotIn('flightEmitters',self.client.resolve(received[0][1]))

    def test_scan_bounds_and_purple_restricted_to_manual_calls(self):
        for keys in ([],[KEY]*10001,[(1,0,0,1022)]):
            with self.assertRaises(ValueError):
                self.client.scan(keys,lambda *args:None)
        self.start.assert_not_called()
        manual=self.pool.locator_source(self.model,9)
        self.assertEqual(manual.identity[-1],'Galaxy-10-normal')
        self.assertEqual(manual.base((1,0,0,1022))['galaxy'],9)
        request=self.child.requests[-1]
        self.assertTrue(request['manual'])
        self.assertEqual(request['dimension'],10)

    def test_load_changes_on_next_command_without_restarting_shared_engine(self):
        self.client.base(KEY)
        self.assertEqual(self.child.requests[-1]['load'],'balanced')
        locator=self.pool.client('locator')
        for mode in ('low','max','balanced'):
            self.pool.set_load(mode)
            records=[]
            locator.locate('60A7997DFD2A',255,records.append)
            self.assertEqual([e['event'] for e in records],['started','item'])
            packet=self.child.requests[-1]
            self.assertEqual((packet['dimension'],packet['load'],packet['kind']),(256,mode,'sentinel'))
        with self.assertRaises(ValueError):
            self.pool.set_load('invalid')
        self.assertEqual(self.pool.connection.mode,'balanced')
        self.start.assert_called_once_with([Path('engine'),'serve'],Path('unused'))
        self.assertEqual([m['op'] for m in self.child.requests],
                         ['hello','doctor','scan-sentinel','locate','locate','locate'])

    def test_unverified_program_never_launched(self):
        self.checked.return_value=None
        with self.assertRaises(ValueError):
            self.client.base(KEY)
        self.start.assert_not_called()

    def test_protocol_or_game_mismatch_prevents_first_scan(self):
        for op,patches in [('hello',dict(protocol=2)),('hello',dict(version='0.0.1')),
                           ('doctor',dict(ok=False)),('doctor',dict(gameBuild='unknown'))]:
            with self.subTest(op=op,patches=patches):
                def modify(request,events):
                    if request['op']==op:
                        events[-1].update(patches)
                child=self.start.return_value=_Pipe()
                child.mutate=modify
                with self.assertRaises(RuntimeError):
                    self.client.base(KEY)
                self.assertTrue(child.stopped.is_set())
                self.assertEqual(child.requests[-1]['op'],op)

    def test_last_address_waits_for_verified_batch_end(self):
        def wrong_total(request,events):
            if request['op']=='scan-sentinel':
                events[-1].update(scanned=0)
        self.child.mutate=wrong_total
        delivered=[]
        with self.assertRaises(RuntimeError):
            self.client.scan([KEY],lambda i,row:delivered.append(row))
        self.assertEqual(delivered,[])

    def test_malformed_stream_discards_child_and_never_resolves(self):
        for pos,changes in [(0,dict(threads=0)),(0,dict(dimension=10)),(0,dict(load='max')),
                            (0,dict(total=3)),(1,dict(id='other')),(1,dict(ordinal=2)),
                            (1,dict(seed='0xF')),(1,dict(input='302FC6BB4403')),
                            (1,dict(portals=[])),(1,dict(status='unknown')),
                            (2,dict(scanned=0)),(-1,dict(scanned=0)),(-1,dict(total=2))]:
            with self.subTest(pos=pos,changes=changes):
                def modify(request,events):
                    if request['op']=='scan-sentinel':
                        events[pos].update(changes)
                child=self.start.return_value=_Pipe()
                child.mutate=modify
                with self.assertRaises((ValueError,RuntimeError)):
                    self.client.base(KEY)
                self.assertTrue(child.stopped.is_set())
                self.assertIsNone(self.pool.connection.child)
                self.model.resolve.assert_not_called()
        self.start.return_value=_Pipe()
        self.assertTrue(self.client.base(KEY)['valid'])

    def test_stale_call_and_nested_retry_cannot_recreate_cancelled_processes(self):
        stale=self.client.bind(self.client.base)
        nested=self.client.bind(lambda:self.client.bind(self.client.confirm))()
        self.pool.client('lucky').cancel()
        self.assertTrue(stale(KEY)['valid'])
        self.client.discard()
        self.assertTrue(self.child.stopped.is_set())
        for late in (stale,nested):
            with self.assertRaises(InterruptedError):
                late(KEY)
        self.assertEqual(self.start.call_count,1)
        self.start.return_value=_Pipe()
        self.assertTrue(self.client.bind(self.client.base)(KEY)['valid'])
        self.assertEqual(self.start.call_count,2)

    def test_interrupt_only_own_active_request_and_allow_other_waiter(self):
        self.child.block=True
        other=self.pool.client('lucky')
        with ThreadPoolExecutor(2) as executor:
            first=executor.submit(self.client.bind(self.client.base),KEY)
            self.assertTrue(self.child.blocked.wait(2))
            other.cancel()
            self.stop.assert_not_called()
            self.start.return_value=_Pipe()
            second=executor.submit(other.bind(other.base),KEY)
            self.client.cancel()
            with self.assertRaises(InterruptedError):
                first.result(timeout=2)
            self.assertTrue(second.result(timeout=2)['valid'])
        self.stop.assert_called_once_with(self.child)
        self.assertEqual(self.start.call_count,2)

    def test_parallel_clients_share_one_child_and_lookup_owns_shutdown(self):
        owners=[self.pool.client(name) for name in ('jobs','lucky','locator','lookup')]
        with ThreadPoolExecutor(8) as executor:
            rows=list(executor.map(lambda i:owners[i%4].base((1,0,0,i)),range(1,25)))
        self.assertEqual([r['address'][3] for r in rows],list(range(1,25)))
        self.assertEqual(len({q['id'] for q in self.child.requests}),26)
        self.start.assert_called_once()
        for client in owners[:-1]:
            client.close()
        self.stop.assert_not_called()
        owners[-1].close()
        self.pool.close()
        self.stop.assert_called_once_with(self.child)
        with self.assertRaises(InterruptedError):
            self.client.base(KEY)
        self.start.assert_called_once()

    def test_rejected_parts_skip_paint_and_survivors_keep_order(self):
        from src.core.match import prepare_catalogue
        self.model.catalogue_index=prepare_catalogue([dict(path='_PIT_',kind='part',requires={},
            options=[dict(optionId='_PIT_A'),dict(optionId='_PIT_B')])])
        def hull(part):
            return dict(parts=[part],selections=[dict(path='_PIT_',optionId=part)],deepCatalogue=True)
        rows=[dict(seed=k) for k in ('a','b','c')]
        rule=blank()['filter']
        rule['must']=['part:_PIT_=_PIT_A']
        self.model.batch.side_effect=[[hull('_PIT_A'),hull('_PIT_B'),hull('_PIT_A')],
                                      [{'layer':1},{'layer':4}]]
        survivors=self.client.candidates(rows,rule)
        self.assertEqual(self.model.batch.call_args_list[-1].args,('paint',['a','c']))
        self.assertEqual([r and r['colours']['layer'] for r in survivors],[1,None,4])
        self.model.batch.reset_mock()
        self.model.batch.side_effect=[[hull('_PIT_B')]]
        self.assertEqual(self.client.candidates(rows[1:2],rule),[None])
        self.model.batch.assert_called_once_with('structure',['b'])

    def test_misaligned_worker_batch_rejected(self):
        from src.adapters.private import LocalModel
        reader=LocalModel('.')
        self.addCleanup(reader.close)
        for items in ([('b',{}),('a',{})],[('a',{})],[('a',{}),('b',None)]):
            with patch.object(reader,'request',return_value=dict(items=items)),self.assertRaises(ValueError):
                reader.batch('paint',['a','b'])

    def test_stream_reuses_verified_row_without_geometry(self):
        source=self.pool.source('jobs',self.model)
        rule=blank()['filter']
        def one(i):
            key=(0,0,0,i)
            return verify(source,key,source.base(key),rule)
        self.assertEqual(one(2).kind,'empty')
        self.model.resolve.assert_not_called()
        rule['exclude']=['SENTINELPROC.OVERLAY=3']
        self.assertEqual(one(1).kind,'rejected')
        self.model.resolve.assert_called_once_with('0x0000000000000001')
        rule['exclude']=[]
        rule['must']=['jets.1']
        hit=one(3).hit
        self.assertEqual(hit['portal'],'100300000000')
        self.assertNotIn('jetCount',hit)
        self.assertEqual(self.model.resolve.call_count,2)
        self.assertEqual(sum(q['op']=='scan-sentinel' for q in self.child.requests),3)
        rule['must']=['not.proven']
        self.assertEqual(one(4).kind,'unknown_evidence')

    def test_draw_takes_first_in_order_and_bounds_speculation(self):
        draw=Lucky(self.pool.source('lucky',self.model))
        self.addCleanup(draw.close)
        draw._keys=lambda:((0,0,0,i) for i in range(2,80))
        ticket=draw.start()['ticket']
        draw.future.result(timeout=3)
        row=draw.status(ticket)
        self.assertEqual(row['status'],'done',row)
        self.assertEqual(row['done'],2)
        self.assertEqual(row['hit']['portal'],'100300000000')
        scans=[r['portals'] for r in self.child.requests if r['op']=='scan-sentinel']
        self.assertEqual([len(chunk) for chunk in scans],[32])
        self.assertEqual(self.model.resolve.call_count,1)


class PipeProcess(unittest.TestCase):
    def test_shutdown_reaps_one_shared_server(self):
        # Use a real idle subprocess for OS-level cleanup without a game or ZIP.
        program="""import json,sys
for line in sys.stdin:
    msg=json.loads(line)
    def send(event,**fields):
        print(json.dumps(dict(event=event,id=msg['id'],**fields)),flush=True)
    if msg['op']=='hello':
        send('done',protocol=1,version='0.3.0')
    elif msg['op']=='doctor':
        send('started')
        send('done',ok=True,gameBuild=sys.argv[1])
    else:
        send('started',dimension=msg['dimension'],load=msg['load'],threads=1,
             portal=msg['portal'],kind=msg['kind'],total=1)
        send('item',ordinal=1)
        send('done',total=1,scanned=1)
"""
        with TemporaryDirectory() as tmp:
            start=cli.process.start
            def run(args,root):
                self.assertEqual(args[-1],'serve')
                return start([sys.executable,'-s','-B','-u','-c',program,BUILD],root)
            with patch.object(cli,'verified_executable',return_value=Path('engine')), \
                    patch.object(cli.process,'start',side_effect=run) as spawn:
                pool=Pool(Path(tmp),model=None)
                try:
                    for galaxy in (0,9):
                        locator=pool.locator_source(None,galaxy).provider
                        locator.locate('60A7997DFD2A',galaxy,lambda _:None)
                        locator.close()
                    spawn.assert_called_once()
                    child=pool.connection.child
                    self.assertIsNone(child.poll())
                    pool.client('lookup').close()
                    self.assertIsNotNone(child.poll())
                    self.assertTrue(child.stdin.closed and child.stdout.closed)
                finally:
                    pool.close()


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
