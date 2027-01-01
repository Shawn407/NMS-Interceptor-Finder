"""In-memory mesh for contract tests only. Never shipped or used as a source."""
from base64 import b64encode
from struct import pack
from tempfile import TemporaryDirectory
import http.client
import json
import unittest
from src.main import serve
from src.adapters.source import Source
from src.core.catalogue import expand
from src.core.design import blank

def encoded(fmt,*values):
    return b64encode(pack('<'+fmt*len(values),*values)).decode('ascii')


class Mini:
    build='test-build'
    colour=dict(optionId='2',palette='P',channel='A',index=2,material='M',regions=['wings'])
    rows=expand(dict(roots=[
        dict(id='wing',options=[
            dict(optionId='open',children=[dict(id='tip',options=[dict(optionId='extra')])]),
            dict(optionId='blank',empty=True)]),
        dict(id='paint',kind='colour',options=[colour])]))
    def mesh(self,selections,colours,flying):
        batches=[]
        for side in (-1,1):
            positions=encoded('f',0,0,0,side*4,2 if flying else -1,0,side,0,2)
            batches.append(dict(path='wing',material='M',glow=False,channels=['paint'],positions=positions,
                                colors=encoded('B',*[118,170,206]*3),indices=encoded('I',0,1,2)))
        return dict(batches=batches,flightEmitters=['L','R'],centers=[[-1,0,0],[1,0,0]])

def design():
    doc=blank()
    doc['design'].update(selections=[dict(path='wing',optionId='open'),dict(path='wing/open/tip',optionId='extra')],
                        colours={'paint':Mini.colour})
    return doc

def mini_source():
    return Source(resources=Mini.build,approved=True,model=Mini())

class Native(unittest.TestCase):
    def test_preview_lru_limits_bytes_count_and_handles_failures(self):
        from src.adapters.preview import _cache_images
        calls=[]
        class Image:
            def __init__(self,n):self.size=n,1
        def load(path):
            calls.append(path)
            if path=='missing':return None
            if path=='bad':raise ValueError(path)
            return Image(path)
        read=_cache_images(load,limit=32,entries=2)
        a=read(1)
        read(2)
        self.assertIs(read(1),a)
        read(3)
        read(2)
        self.assertEqual(calls,[1,2,3,2])
        read(7)
        read(2)
        self.assertEqual(calls[-2:],[7,2])
        self.assertIsNot(read(9),read(9))
        for _ in range(2):
            self.assertIsNone(read('missing'))
            with self.assertRaises(ValueError):read('bad')
        self.assertEqual(calls[-4:],['missing','bad']*2)

    def test_install_preview_no_eager_reads_no_shared_builds(self):
        from types import SimpleNamespace
        from src.adapters.preview import prepare_model
        calls=[]
        def load(name):
            calls.append(name)
            return SimpleNamespace(size=(2,2))
        def worker():return SimpleNamespace(coating=SimpleNamespace(_read_image=load))
        one,two=worker(),worker()
        prepare_model(one)
        prepare_model(two)
        self.assertFalse(calls)
        read=one.coating._read_image
        value=read('overlay')
        prepare_model(one)
        self.assertIs(read,one.coating._read_image)
        self.assertIs(read('overlay'),value)
        self.assertIsNot(two.coating._read_image('overlay'),value)
        self.assertEqual(calls,['overlay','overlay'])

    def test_prepared_skin_identity_includes_full_pose(self):
        from src.adapters.preview import prepare_geometry
        from types import SimpleNamespace
        import math
        def prepare(path,pose):
            return {'slots':SimpleNamespace(nbytes=128),'blend':{}}
        def matrix(t):return t
        skin=SimpleNamespace(prepare=prepare)
        model=SimpleNamespace(_matrix=matrix)
        worker=SimpleNamespace(appearance=SimpleNamespace(skin=skin,model3d=model))
        def pose(v):
            return {'joint':SimpleNamespace(dtype='float64',shape=(4,4),tobytes=lambda:pack('d',v))}
        prepare_geometry(worker)
        first=skin.prepare('A',pose(1.0))
        self.assertIs(first,skin.prepare('A',pose(1.0)))
        self.assertIsNot(first,skin.prepare('A',pose(1+1e-15)))
        self.assertIsNot(first,skin.prepare('B',pose(1.0)))
        model._matrix((0.,)*9)
        self.assertEqual(math.copysign(1,model._matrix((-0.,)*9)[0]),-1)
        self.assertFalse(hasattr(worker,'coating'))

    def test_isolated_private_cancel(self):
        from src.search.jobs import Jobs
        from tests.test_jobs import Provider,Memory
        from src.core.design import blank
        provider=Provider()
        provider.gate.clear()
        source=Source(provider,'test','test',True)
        jobs=Jobs(Memory(),source)
        try:
            jobs.start('a',blank())
            jobs.start('b',blank())
            jobs.pause('a')
            self.assertFalse(provider.gate.is_set())
            jobs.pause('b')
            self.assertTrue(provider.gate.is_set())
        finally:
            provider.gate.set()
            jobs.close()

    def test_channel(self):
        from src.designer.workshop import Workshop
        rows=expand(dict(roots=[dict(id='ink',kind='colour',activeWhen={'base':['x']},options=[Mini.colour]),
                                 dict(id='base',kind='colour',options=[
                                     dict(optionId=k,materialOnly=True,regions=['body']) for k in ['x','y']])]))
        w=Workshop(rows=rows,build='test')
        doc=blank()
        doc['design']['colours']['base']='y'
        with self.assertRaises(ValueError):
            w(dict(action='choose',path='ink',value='2',doc=doc))
        doc['design']['colours']['base']='x'
        self.assertFalse(w(dict(action='choose',path='ink',value='2',doc=doc))['invalid'])

    def test_restricted(self):
        with TemporaryDirectory() as tmp, serve(lambda u:None,data_root=tmp,source=mini_source()) as server:
            def post(action,token=server.token,**data):
                connection=http.client.HTTPConnection(*server.server_address)
                connection.request('POST','/api',json.dumps(dict(action=action,**data)),
                       {'X-Token':token,'Origin':'http://'+server.host,'Content-Type':'application/json'})
                with connection.getresponse() as r:
                    val=(r.status,json.loads(r.read()))
                    self.assertIn("default-src 'none'",r.getheader('Content-Security-Policy'))
                connection.close()
                return val
            doc=design()
            self.assertEqual(post('init')[1]['build'],Mini.build)
            self.assertEqual(post('mesh',doc=doc,token='other')[0],403)
            self.assertEqual(post('mesh',doc=doc,path='../outside')[0],400)
            code,mesh=post('mesh',doc=doc)
            self.assertEqual(code,200,mesh)
            self.assertEqual(len(mesh['batches']),2)
            self.assertEqual(mesh['flightEmitters'],['L','R'])
            self.assertEqual(post('export',doc=doc)[1]['previewSource'],'原生模型')
            doc['design']['pose']='parked'
            self.assertNotEqual(post('mesh',doc=doc)[1]['batches'],mesh['batches'])
            changed=post('choose',doc=doc,path='wing',value='blank')[1]
            self.assertNotIn('wing/open/tip',changed['selected'])
            doc['design']['selections'][0]['optionId']='blank'
            self.assertEqual(post('mesh',doc=doc)[0],400)
            self.assertEqual(post('locate',portal='60A7997DFD2A')[0],400)

def browser_check():
    from tests.live import browser_api
    sync_playwright = browser_api()
    with TemporaryDirectory() as tmp, serve(lambda u:None,data_root=tmp,source=mini_source()) as s, sync_playwright() as pw:
        browser=pw.chromium.launch(channel='msedge')
        p=browser.new_page(viewport=dict(width=1360,height=840))
        errors=[]
        p.on('pageerror',lambda e:errors.append(str(e)))
        def until(expr):
            for _ in range(100):
                if p.evaluate(expr):return
                p.wait_for_timeout(60)
            raise AssertionError((expr,errors,p.locator('#readout').inner_text()))
        p.goto('http://'+s.host)
        until('!!state')
        requests=[]
        p.on('request',lambda req: requests.append(req.headers.get('x-preview',''))
             if req.method=='POST' and req.post_data_json.get('action')=='mesh' else None)
        p.evaluate("""async doc=>{
            meshCache.clear()
            const equivalent=structuredClone(doc)
            for(const item of equivalent.design.selections)item.auto=false
            await Promise.all([packet({doc},'card'),packet({doc:equivalent})])
        }""",design())
        assert requests==['card'],requests
        p.evaluate("""async doc=>{
            doc.design.pose='parked'
            await packet({doc})
            delete doc.design.colours.paint
            await packet({doc})
        }""",design())
        assert requests==['card','',''],requests
        p.evaluate("doc=>apply('check',{doc})",design())
        until('jets.length===2 && scene.ids?.some(Boolean)')
        p.get_by_text('切到停泊').click()
        until("state.doc.design.pose==='parked' && jets.length===2")
        hit=dict(selections=[dict(path='wing',optionId='blank')],colours={'paint':Mini.colour},build=Mini.build)
        p.evaluate("hit=>compare(hit)",hit)
        until("pair.every(x=>x.ids?.some(Boolean))")
        assert p.evaluate("pair[0].cam===pair[1].cam && !pair[0].selected.length")
        p.click('#diffs')
        assert p.evaluate("pair[0].selected.includes('wing')")
        p.click('#comparePose')
        until("document.getElementById('comparePose').textContent.includes('停泊')")
        assert p.evaluate("!sameColour({...state.doc.design.colours.paint,index:4},state.doc.design.colours.paint)")
        assert not errors,errors
        browser.close()


def _probe():
    # Run only in the checked read-only helper. No model data leaves the process.
    import worker
    import hashlib, json, runpy, sys, time
    api=runpy.run_path(sys.argv[1])
    worker.validate()
    np=worker.emit.np
    exact=worker.emit.exposed
    filtered=api['_projected'](np,exact)
    points=np.array([[0.,0.,1.]])
    a=[[-1.,-1.,0.],[1.,-1.,0.],[0.,1.,0.]]
    for offset in [(0,0,0),(0,0,2),(0,0,.9999),(-1,1,0),(0,-1,0)]:
        faces=np.array([a])+offset
        assert exact(points,faces)==filtered(points,faces)
    # Full native packets cover mesh positions, emitter centres, normals
    # baked into vertex colours, indices, material and selected colour channels.
    seeds=(0xF80C9BA5D91AB3E3,0x74BCA418B96BC9D5,0x3EB2E08E6F0C31D4,0xCA5A4B5CCC23FED8)
    def inspect():
        digests=[]
        timings=[]
        for flying in (True,False):
            for seed in seeds:
                q=dict(op='mesh',selections=worker.choices(seed),colours=worker.coating.pick(seed),flying=flying)
                t=time.monotonic()
                out=worker.serve(q)
                timings.append(round(time.monotonic()-t,3))
                assert out['batches'] and out['flightEmitters']
                digests.append(hashlib.sha256(json.dumps(out,separators=(',',':')).encode()).digest())
        print('mesh times',timings,flush=True)
        return digests
    baseline=inspect()
    api['prepare_model'](worker)
    assert inspect()==baseline
    worker.validate()
    print('identical native mesh packets',len(baseline))


def _worker_probe(model,fn,*args,timeout=90):
    """Run a read-only asset check in the same interpreter as the local renderer."""
    import inspect, subprocess
    root=model.root
    cmd=("import sys; sys.path[:0]=sys.argv[-2:]; del sys.argv[-2:]\n"
         +inspect.getsource(fn)+'\n'+fn.__name__+'()')
    return subprocess.check_output([model.executable,'-s','-B','-X','utf8','-c',cmd,
                                    *args,root,root.parent/'adapters'],cwd=root,timeout=timeout)


def preview_live():
    """Opt-in check against the original pinned renderer, in memory only."""
    from pathlib import Path
    from src.adapters import preview
    from tests.live import require_live
    source=require_live()
    try:
        output=_worker_probe(source.model,_probe,Path(preview.__file__).resolve(),timeout=160)
        print(output.decode('utf8'),end='')
    finally:
        source.provider.close()
        source.model.close()
