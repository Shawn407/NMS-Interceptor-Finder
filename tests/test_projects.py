"""Real temporary SQLite files, synthetic addresses. No game or player data."""
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from itertools import islice
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from time import monotonic, sleep
import unittest
from unittest.mock import patch

from src.search.sampler import Sampler
from src.storage.projects import Store
from src.adapters.source import Source
from src.core.design import blank
from src.main import serve
from tests.test_jobs import Provider


def browser_ecology(page):
    """Exercise the actual search page in a disposable real-source session."""
    from tests.test_editor import until
    page.click('#searchTab')
    for code,word in [('1158C5BB6403','奇异/死寂生态'), ('302FC6BB4403','繁茂')]:
        page.fill('#portal',code)
        page.click('#locate')
        until(page,"document.querySelector('#located').textContent.includes('"+word+"')",50)
        print(code,page.inner_text('#located'))
        if code.startswith('1'):
            assert not page.locator('#located button').count()
    details=page.evaluate("""async()=>{
        const hit=await api('locate',{portal:'302FC6BB4403'})
        return resultPanel(hit,true).querySelector('details').textContent
    }""")
    assert '繁茂' in details and '第 3 颗' in details


def allocated(path):
    if os.name == 'nt':
        import ctypes
        from ctypes import wintypes as w
        kernel = ctypes.windll.kernel32
        create = kernel.CreateFileW
        create.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
        create.restype = w.HANDLE
        handle = create(str(path), 0, 7, None, 3, 0, None)
        if handle == w.HANDLE(-1).value:
            raise ctypes.WinError()
        try:
            # FILE_STANDARD_INFO begins with AllocationSize, then EndOfFile.
            info = (ctypes.c_longlong * 3)()
            if not kernel.GetFileInformationByHandleEx(w.HANDLE(handle), 1, info, ctypes.sizeof(info)):
                raise ctypes.WinError()
            return info[0]
        finally:
            kernel.CloseHandle(w.HANDLE(handle))
    return path.stat().st_blocks * 512


class Projects(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name, '中文 测试')
        self.store = Store(self.root)

    def active_project(self):
        provider = Provider()
        provider.gate.clear()
        source = Source(provider, 'test', 'test', True)
        server = self.enterContext(serve(lambda _: None, self.root, source))
        api = server.dispatch
        doc = blank()
        doc['search']['batchSize'] = 8
        pid = api(dict(action='start', doc=doc))['id']
        return api, pid, provider

    def test_reveals_wait_outside_projects_lock_and_do_not_replay_on_open(self):
        provider=Provider()
        provider.valid=True
        source=Source(provider,'test','test',True)
        poll=dict(action='reveals',since=0,wait=False)
        with serve(lambda _:None,self.root,source) as server,ThreadPoolExecutor(2) as pool:
            api=server.dispatch
            for invalid in (dict(since=-1),dict(since=1.0),dict(since=False),dict(wait=1),dict(id='a')):
                with self.assertRaises(ValueError):
                    api({**poll,**invalid})
            with api.lock:
                self.assertEqual(pool.submit(api,poll).result(1),dict(seq=0,events=[]))
            waiting=pool.submit(api,dict(poll,wait=True))
            sleep(.05)
            self.assertFalse(waiting.done())
            doc=blank()
            doc['search'].update(mode='continuous',stopOnMatch=True)
            pid=api(dict(action='start',doc=doc))['id']
            report=waiting.result(1)
            hit,=self.store.get(pid)['hits']
            event,=report['events']
            self.assertEqual((report['seq'],event['id'],event['portal']),(1,pid,hit['portal']))
            self.assertEqual(hit['status'],'离线已核验')
            for action in ('open','results','stop'):
                api(dict(action=action,id=pid))
            api(dict(action='locate',portal=hit['portal']))
            self.assertEqual(api(dict(poll,since=1)),dict(seq=1,events=[]))
            blocked=pool.submit(api,dict(poll,since=1,wait=True))
            sleep(.05)
            self.assertFalse(blocked.done())
            api.jobs.close()
            self.assertEqual(blocked.result(1),dict(seq=1,events=[]))
        with serve(lambda _:None,self.root,source) as server:
            self.assertEqual(server.dispatch(dict(action='results',id=pid))['latestPortal'],hit['portal'])
            self.assertEqual(server.dispatch(poll),dict(seq=0,events=[]))

    def test_latest_portal_uses_matching_insertion_order(self):
        source=Source(Provider(),'test','test',True)
        with serve(lambda _:None,self.root,source) as server:
            api=server.dispatch
            doc=blank()
            doc['filter'].update(must=['M=1'],prefer=[dict(id='eye.single',weight=1)])
            row=dict(identity=list(source.identity),hits=[
                dict(portal='older',colours={'M':'1'}),dict(portal='newer',colours={'M':'1'},facts={'eye.single':True}),
                dict(portal='latest',colours={'M':'1'},facts={'eye.single':True}),dict(portal='excluded',colours={'M':'3'})])
            results=api.results(row,doc)
            self.assertEqual([h['portal'] for h in results['items']],['newer','latest','older'])
            self.assertEqual(results['latestPortal'],'latest')
            for hits in ([],[dict(colours={'M':'3'})],[dict(colours={'M':'1'})]):
                self.assertIsNone(api.results(dict(row,hits=hits),doc)['latestPortal'])

    def test_region_upgrade_keeps_old_database_and_library_out_of_new_results(self):
        provider=Provider()
        provider.version='5b02525-readonly-1'
        provider.valid=True
        old=Source(provider,'test','test',True)
        with serve(lambda _:None,self.root,old) as server:
            api=server.dispatch
            doc=blank()
            doc['search']['batchSize']=4
            pid=api(dict(action='create',doc=doc))['id']
            stream=Sampler(self.store.get(pid)['seed']).keys(doc['search']['scope'])
            provider.failed=list(islice(stream,3))[-1]
            api(dict(action='start',id=pid,doc=doc))
            deadline=monotonic()+5
            while api.jobs.status(pid)['status']=='running':
                self.assertLess(monotonic(),deadline)
                sleep(.005)
            prior=self.store.get(pid)
            self.assertEqual(prior['job']['hits'],2)
            api(dict(action='collect',id=pid,portal=prior['hits'][0]['portal']))
            uid=api(dict(action='library'))['items'][0]['uid']
            api(dict(action='mark',uid=uid,status='玩家已到访'))
            library=api.library.db.read_bytes()
        provider.previous_version=provider.version
        provider.version='5b02525-readonly-2'
        provider.failed=None
        # Synthetic positive region evidence on just the two unvisited addresses.
        base,confirm=provider.base,provider.confirm
        proof=dict(normalCount=800,starType=0,anomaly=0)
        provider.base=lambda key:dict(base(key),**proof)
        provider.confirm=lambda key:dict(confirm(key),**proof)
        with serve(lambda _:None,self.root,Source(provider,'test','test',True)) as server:
            api=server.dispatch
            item,=api(dict(action='library'))['items']
            self.assertEqual((item['uid'],item['status'],item['stale']),(uid,'玩家已到访',True))
            opened=api(dict(action='open',id=pid))
            self.assertEqual((opened['hits'],opened['job']['hits'],opened['job']['legacy']['hits']),(0,0,2))
            self.assertEqual(self.store.get(pid),prior)
            old_result=api(dict(action='results',id=pid))
            self.assertEqual((old_result['items'],old_result['latestPortal']),([],None))
            api(dict(action='resume',id=pid))
            deadline=monotonic()+5
            while api.jobs.status(pid)['status']=='running':
                self.assertLess(monotonic(),deadline)
                sleep(.005)
            after=self.store.get(pid)
            self.assertEqual(after['job']['status'],'done')
            self.assertEqual(after['hits'][:2],prior['hits'])
            self.assertEqual(after['progress']['count'],4)
            self.assertEqual([after['job'][k] for k in ('done','valid','hits')],[4,2,2])
            result=api(dict(action='results',id=pid))
            self.assertEqual(len(result['items']),2)
            self.assertEqual(result['latestPortal'],after['hits'][-1]['portal'])
            for hit in result['items']:
                self.assertEqual(hit['version'],provider.version)
                self.assertEqual({k:hit[k] for k in proof},proof)
            self.assertEqual(len(result['history']),2)
            self.assertTrue(all(h['buildStale'] for h in result['history']))
            self.assertEqual(api.library.db.read_bytes(),library)
            report=api(dict(action='reveals',since=0,wait=False))
            self.assertEqual(report['seq'],2)
            self.assertEqual([e['portal'] for e in report['events']],[h['portal'] for h in result['items']])

    def test_region_evidence_and_locate_rejection_reason(self):
        provider=Provider()
        provider.version='5b02525-readonly-2'
        provider.previous_version='5b02525-readonly-1'
        provider.base=lambda key:dict(address=key,valid=False,build='test',reason='星系编号超出本区直达范围')
        source=Source(provider,'test','test',True)
        with serve(lambda _:None,self.root,source) as server:
            api=server.dispatch
            with self.assertRaisesRegex(ValueError,'星系编号超出本区直达范围'):
                api(dict(action='locate',portal='326CCE544238'))
            hit=dict(portal='200100000000',source=provider.name,build='test',
                     version=provider.version,environment=provider.environment,normalCount=2,starType=0,anomaly=0)
            self.assertFalse(api.stale(hit))
            self.assertFalse(api.stale(dict(hit,starType=3)))
            missing=hit.copy()
            del missing['anomaly']
            with self.subTest(missing='anomaly'):
                self.assertTrue(api.stale(missing))
            for code in ('200100000800','200100800000','200180000000','230000000000'):
                with self.subTest(code=code):
                    self.assertTrue(api.stale(dict(hit,portal=code,normalCount=800)))
            self.assertFalse(api.stale(dict(hit,portal='200181801801')))
            for bad in (dict(portal='200000000000'),dict(portal='200200000000'),dict(portal='xx'),
                        dict(starType=-1),dict(starType=True),dict(starType=4),dict(starType=None),
                        dict(normalCount=None),dict(normalCount=2.5),dict(version=provider.previous_version),
                        dict(anomaly=1),dict(anomaly=True),dict(normalCount=1001)):
                with self.subTest(change=bad):
                    self.assertTrue(api.stale(dict(hit,**bad)))

    def test_saved_ecology_requires_complete_and_eligible_targets(self):
        provider=Provider()
        provider.encounter_check=True
        provider.previous_version='old'
        with serve(lambda _:None,self.root,Source(provider,'test','test',True)) as server:
            api=server.dispatch
            code='200100000000'
            alt='300100000000'
            hit=dict(portal=code,source=provider.name,build='test',status='离线已核验',
                     version=provider.version,environment=provider.environment,normalCount=2,starType=0,anomaly=0,
                     abandoned=False,uncharted=False,portals=[code,alt],biome='Lush',biomes={code:'Lush',alt:'Lava'},
                     buildingLevels={code:'Low',alt:'Mid'})
            self.assertFalse(api.stale(hit))
            for bad in (dict(abandoned=True),dict(uncharted=True),dict(biomes={code:'Lush'}),
                        dict(biome='Weird'),dict(biomes={code:'Lush',alt:'Dead'}),dict(portals=[code,code]),
                        dict(buildingLevels={code:'Low'}),dict(buildingLevels={code:'Low',alt:'Weird'})):
                self.assertTrue(api.stale(dict(hit,**bad)),bad)
            row=api.results(dict(hits=[hit]),blank())['items'][0]
            self.assertEqual(row['biomeNames'],{code:'繁茂',alt:'熔岩'})

    def test_save_requires_confirmation_and_preserves_history(self):
        api, pid, provider = self.active_project()
        opened = api(dict(action='open', id=pid))
        generation = opened['job']['generation']
        self.assertEqual(generation, api(dict(action='status', id=pid))['generation'])
        initial = self.store.get(pid)
        original = opened['doc']
        api(dict(action='save', id=pid, doc=original))
        self.assertEqual(initial, self.store.get(pid))
        for field, edit in [('name', '另一艘'), ('design', dict(original['design'], pose='parked')),
                            ('filter', dict(original['filter'], must=['jets.3'])),
                            ('search', dict(original['search'], batchSize=3))]:
            changed = dict(original, **{field: edit})
            with self.assertRaises(ValueError):
                api(dict(action='save', id=pid, doc=changed))
            for stale in (True, generation-1, generation+1, str(generation)):
                with self.assertRaises(ValueError):
                    api(dict(action='save', id=pid, doc=changed, replaceGeneration=stale))
            self.assertEqual(initial, self.store.get(pid))
            self.assertFalse(provider.gate.is_set())
        copy = api(dict(action='create', id=pid, doc=changed))['id']
        self.assertNotEqual(pid, copy)
        self.assertFalse(provider.gate.is_set())
        self.assertEqual(initial, self.store.get(pid))
        with self.assertRaises(ValueError):
            api(dict(action='start', id=pid, doc=changed, replaceGeneration=generation))
        with patch.object(api.store, 'save', side_effect=ValueError('写入失败')):
            with self.assertRaises(ValueError):
                api(dict(action='save', id=pid, doc=changed, replaceGeneration=generation))
        self.assertEqual(initial, self.store.get(pid))
        self.assertEqual(api.jobs.status(pid)['status'], 'running')
        self.assertFalse(provider.gate.is_set())
        api(dict(action='save', id=pid, doc=changed, replaceGeneration=generation))
        self.assertTrue(provider.gate.is_set())
        api.jobs.controllers.shutdown(wait=True)
        saved = self.store.get(pid)
        self.assertEqual(saved['doc'], changed)
        self.assertEqual(saved['revision'], initial['revision']+1)
        self.assertEqual(saved['generation'], generation+1)
        self.assertFalse(saved['job'])

    def test_paused_generation_after_resume(self):
        api, pid, provider = self.active_project()
        old = api(dict(action='pause', id=pid))['generation']
        provider.gate.clear()
        api(dict(action='resume', id=pid))
        current = api(dict(action='pause', id=pid))['generation']
        self.assertGreater(current, old)
        row = self.store.get(pid)
        edited = dict(row['doc'], name='新名称')
        for action in ('start', 'save'):
            for token in ({}, {'replaceGeneration': old}):
                with self.assertRaises(ValueError):
                    api(dict(action=action, id=pid, doc=edited, **token))
                self.assertEqual(self.store.get(pid), row)
        provider.gate.clear()
        api(dict(action='start', id=pid, doc=edited, replaceGeneration=current))
        self.assertEqual(api.jobs.status(pid)['status'], 'running')
        self.assertEqual(self.store.get(pid)['doc'], edited)

    def test_confirmed_update_keeps_hits_and_library(self):
        provider = Provider()
        provider.valid = True
        source = Source(provider, 'test', 'test', True)
        with serve(lambda _: None, self.root, source) as server:
            api = server.dispatch
            doc = blank()
            doc['search']['batchSize'] = 8
            pid = api(dict(action='create', doc=doc))['id']
            stream = Sampler(self.store.get(pid)['seed'])
            provider.failed = list(islice(stream.keys(doc['search']['scope']), 4))[-1]
            api(dict(action='start', id=pid, doc=doc))
            deadline = monotonic()+5
            while api.jobs.status(pid)['status']=='running':
                self.assertLess(monotonic(), deadline)
                sleep(.005)
            row = self.store.get(pid)
            self.assertEqual((row['job']['status'], row['progress']['count']), ('blocked', 3))
            api(dict(action='collect', id=pid, portal=row['hits'][0]['portal']))
            library = api.library.db.read_bytes()
            new = deepcopy(row['doc'])
            new['filter']['must'] = ['landing.basic']
            with self.assertRaises(ValueError):
                api(dict(action='save', id=pid, doc=new))
            self.assertEqual(row, self.store.get(pid))
            api(dict(action='save', id=pid, doc=new, replaceGeneration=row['generation']))
            result = self.store.get(pid)
            for field in ('hits', 'progress', 'identity', 'seed'):
                self.assertEqual(result[field], row[field])
            self.assertNotIn('stats', result)
            self.assertEqual(len(api(dict(action='results', id=pid))['history']), 3)
            self.assertEqual(api.library.db.read_bytes(), library)

    def test_atomic_and_bounded(self):
        self.assertEqual(self.store.list(), [])
        self.assertFalse(self.root.exists())
        item = self.store.create({'name': '测试'})
        stale = self.store.get(item['id'])
        self.assertEqual(item, stale)
        item.update(generation=1, job={'left': 99}, progress={'count': 1},
                    hits=[{'id': i} for i in range(124)], discarded='do not save')
        self.store.save(item)
        self.assertEqual(item['revision'], 1)
        with self.assertRaises(ValueError):
            self.store.save(stale)
        reopened, = Store(self.root).list()
        self.assertEqual(reopened['job'], {'left': 99})
        self.assertEqual(reopened['progress'], {'count': 1})
        self.assertEqual(reopened['hits'], [{'id': i} for i in range(24, 124)])
        self.assertNotIn('discarded', reopened)
        for bad in (0, 3):
            with self.assertRaises(ValueError):
                self.store.save(dict(reopened, generation=bad))
        with self.assertRaises(ValueError):
            self.store.save(dict(reopened, job={'left': float('nan')}))
        self.assertEqual(reopened, self.store.get(item['id']))

    def test_paths(self):
        for name in ('../', '..', 'a'*32 + '/', '0'*32, self.root, None):
            with self.assertRaises(ValueError):
                self.store.get(name)
        item = self.store.create({})
        db = self.root / 'projects' / item['id'] / 'state.sqlite'
        os.link(db, self.root / 'outside')
        with self.assertRaises(ValueError):
            self.store.save(item)
        with self.assertRaises(ValueError):
            self.store.get(item['id'])

    def test_junction_or_symlink(self):
        self.root.mkdir()
        target = self.root / 'outside'
        target.mkdir()
        link = self.root / 'projects'
        if os.name == 'nt':
            import subprocess
            subprocess.run(['powershell.exe', '-NoProfile', '-NonInteractive', '-Command',
                            'New-Item -ItemType Junction -Path projects -Target (Resolve-Path outside).Path'],
                           check=True, cwd=self.root, capture_output=True)
        else:
            link.symlink_to(target, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.store.create({})
        self.assertEqual(list(target.iterdir()), [])

    def test_million_zero_hits(self):
        doc = json.loads(Path('examples/workshop-heavy.json').read_bytes())
        record = self.store.create(doc, seed=12345)
        folder = self.root / 'projects' / record['id']
        db = folder / 'state.sqlite'
        before = db.stat().st_size, allocated(db)
        stream = Sampler(record['seed'])
        scope = doc['search']['scope']
        connect = sqlite3.connect
        journals = []

        def measured(*args, **kwargs):
            connection = connect(*args, **kwargs)

            def trace(sql):
                if sql == 'COMMIT':
                    journal = folder / 'state.sqlite-journal'
                    if journal.is_file():
                        journals.append((journal.stat().st_size, allocated(journal)))
            connection.set_trace_callback(trace)
            return connection

        with patch('sqlite3.connect', measured):
            for key in islice(stream.keys(scope), 1_000_000):
                stream.settle(key)
                if stream.count % 4096 == 0 or stream.count == 1_000_000:
                    record.update(progress=stream.dump(), job={'left': 1_000_000 - stream.count},
                                  stats={'settled': stream.count, 'matches': 0})
                    self.store.save(record)
        saved = self.store.get(record['id'])
        self.assertEqual(saved['revision'], 245)
        self.assertEqual(saved['hits'], [])
        self.assertEqual(saved['progress']['count'], 1_000_000)
        self.assertEqual(saved['job']['left'], 0)
        self.assertEqual(next(Sampler(saved['seed'], saved['progress']).keys(scope)),
                         next(stream.keys(scope)))
        self.assertEqual(list(folder.iterdir()), [db])
        with closing(connect(db)) as conn:
            self.assertEqual(conn.execute('select count(*) from state').fetchone(), (1,))
            pages, = conn.execute('pragma page_count').fetchone()
        after = db.stat().st_size, allocated(db)
        self.assertLessEqual(after[0], before[0] + 4096)
        self.assertTrue(journals)
        print('SQLite (size, allocated)', before, after, 'pages', pages,
              'pre-commit journal peak', max(journals), 'residual 0',
              'prefix', stream.prefix, 'sparse cells', len(stream.cells))
