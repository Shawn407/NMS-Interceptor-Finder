from pathlib import Path
import os
import subprocess
import sys
import tempfile
import unittest
from urllib.request import urlopen

from scripts.package import files


def portable_check(archive):
    """Explicit Edge integration test on an extracted copy without system Python."""
    from playwright.sync_api import sync_playwright
    from zipfile import ZipFile
    from tests.test_editor import until
    import shutil
    import json
    with tempfile.TemporaryDirectory() as d, sync_playwright() as pw:
        base=Path(d)
        profile=base/'隔离 数据'
        profile.mkdir()
        env=dict(os.environ,LOCALAPPDATA=str(profile),NMS_GAME_DIR=str(base/'absent-game'),
                 NMS_ENGINE_DIR=str(base/'absent-engine'),PATH=os.environ['SystemRoot']+'\\\\System32')
        browser=pw.chromium.launch(channel='msedge')
        errors=[]
        for iteration in range(2):
            folder=base/f'中文 安装 {iteration}'
            with ZipFile(archive) as bundle:
                assert not any('/tests/' in s or '/build/' in s or s.endswith('.sqlite') for s in bundle.namelist())
                runtime=[p.split('/runtime/',1)[1] for p in bundle.namelist()
                         if '/runtime/' in p and not p.endswith('/') and '/runtime/src/' in p]
                assert set(runtime)=={p for p in files() if p.startswith('src/')}
                assert not any(p.lower().endswith(('.dds','.pak','.mbin','.png','.jpg','.webp','.gltf'))
                               or Path(p).name.lower() in ('nms-engine-cli.exe','unicorn.dll') or p.endswith('.whl') for p in bundle.namelist())
                bundle.extractall(folder)
            exe=next(folder.glob('*/runtime/python.exe'))
            with subprocess.Popen([exe,'-B','-m','src.main','--desktop'],cwd=folder,env=env,
                                  stdin=subprocess.PIPE,stdout=subprocess.PIPE) as child:
                try:
                    url=child.stdout.readline().decode().strip()
                    page=browser.new_page(viewport=dict(width=920,height=600))
                    page.set_default_timeout(5000)
                    page.on('pageerror',lambda err:errors.append(str(err)))
                    page.on('dialog',lambda x:x.accept(x.default_value) if x.type=='prompt' else x.accept())
                    page.goto(url)
                    page.wait_for_selector('#tree button')
                    assert '离线模式' in page.locator('.badge').inner_text()
                    if iteration==0:
                        page.get_by_text('仰视',exact=True).click()
                        page.get_by_text('背面',exact=True).click()
                        page.click('#steps [data-step="6"]')
                        page.locator('#tree [data-slot="SENTINELPROC.OVERLAY"]').click()
                        page.locator('.paintGrid .choice').first.click()
                        until(page,"state.selected['SENTINELPROC.OVERLAY']==='1'")
                        page.click('#steps [data-step="7"]')
                        page.click('#exact')
                        page.get_by_text('已按完整路径锁定').wait_for()
                        page.click('#tools summary')
                        page.click('#save')
                        with page.expect_download() as download:
                            page.click('#download')
                        path=base/'备份 文件.json'
                        download.value.save_as(path)
                        export=json.loads(path.read_bytes())
                        assert export['previewSource']=='离线草图'
                        assert export['design']['colours']['SENTINELPROC.OVERLAY']=='1'
                        page.click('#projectSave')
                        page.locator('#draftState:has-text("已保存")').wait_for()
                        page.click('#searchTab')
                        page.wait_for_selector('#range:has-text("候选地址")')
                        assert page.locator('#modes button:disabled').count()==3
                    else:
                        page.click('#projectsTab')
                        page.locator('.editBlueprint').first.click()
                        page.click('#steps [data-step="7"]')
                        page.get_by_text('已按完整路径锁定').wait_for()
                        assert page.evaluate('state.doc.design.colours')==export['design']['colours']
                        page.click('#tools summary')
                        page.select_option('#preset','2')
                        until(page,"dirty() && state.doc.filter.must.includes('landing.basic')")
                        assert page.evaluate('state.doc.name')==export['name']
                        page.click('#searchTab')
                        page.select_option('#scope','manualCenter')
                        page.fill('#portal','2221997E2D2B')
                        page.click('#parse')
                        page.get_by_text('20,709',exact=False).wait_for()
                        assert page.locator('#modes button:disabled').count()==3
                        page.locator('#glyphs svg').nth(11).wait_for()
                        assert page.locator('#glyphs svg').count()==12
                        assert '示意' in page.locator('#glyphs small').inner_text()
                        assert page.locator('#x').input_value()=='-725'
                        page.click('#work')
                        page.click('#copy')
                        page.wait_for_selector('#draftState:has-text("已保存")')
                        page.click('#projectsTab')
                        page.locator('.blueprint').nth(1).wait_for()
                        page.locator('.blueprint .stop').last.click()
                        page.click('#confirmBox [value=ok]')
                        until(page,"document.querySelectorAll('.blueprint').length===1")
                        # Exercise the existing project format independently of blueprints.
                        page.evaluate("async()=>{for(let i=0;i<2;i++)await api('create',{doc:state.doc})}")
                        page.click('#projectsTab')
                        page.locator('.projectItem').nth(1).wait_for()
                        page.get_by_text('删除任务',exact=True).first.click()
                        page.click('#confirmBox [value=ok]')
                        page.get_by_text('任务已删除').wait_for()
                        until(page,"document.querySelectorAll('.projectItem').length===1")
                        assert page.locator('.projectItem').count()==1 and path.is_file()
                        page.click('#work')
                        page.set_input_files('#file',path)
                        until(page,'!blueprintId && state.doc.filter.matchMode==="exact"')
                        page.click('#steps [data-step="7"]')
                        page.get_by_text('已按完整路径锁定').wait_for()
                    page.close()
                    assert not errors,errors
                finally:
                    child.communicate(b'exit\\n',timeout=8)
                assert child.returncode==0
            assert folder.resolve().parent==base.resolve()
            shutil.rmtree(folder)
            assert list(profile.glob('*/blueprints/blueprints.sqlite'))
            if iteration:
                assert len(list(profile.glob('*/projects/*/state.sqlite')))==1
        browser.close()
        print('Portable checks passed: two isolated launches, changed directory, retained project and export.')


def native_portable_check(archive):
    """Run the installed-source dashboard suite against an extracted package and fresh data."""
    from tests.live import checked_engine
    checked_engine()
    from collections import Counter
    from zipfile import ZipFile
    from playwright.sync_api import sync_playwright
    from tests.test_dashboard import _exercise, _save_blueprints
    bootstrap="""
from src.main import serve
from src.adapters.private import installed_source
from pathlib import Path
import os, sys
from src.adapters.bootstrap import engine_root
source=installed_source(engine_root())
try:
    assert source.info()['glyphsReady'] and source.info()['modelReady']
    with serve(lambda u:print(u,flush=True),data_root=sys.argv[1],source=source):
        sys.stdin.readline()
finally:
    for worker in (source.provider,source.model):
        if worker:
            worker.close()
"""
    with tempfile.TemporaryDirectory() as d, sync_playwright() as pw:
        base=Path(d)
        with ZipFile(archive) as bundle:
            bundle.extractall(base/'本机 只读')
        exe=next(base.glob('本机 只读/*/runtime/python.exe'))
        env=dict(os.environ,PATH=os.environ['SystemRoot']+'\\System32')
        with subprocess.Popen([exe,'-B','-c',bootstrap,base/'独立数据'],cwd=exe.parents[1],
                              env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as child:
            browser=pw.chromium.launch(channel='msedge')
            try:
                page=browser.new_page(viewport=dict(width=1440,height=900))
                errors=[]
                requests=Counter()
                def call(action,**kwargs):
                    return page.evaluate('([op,args])=>api(op,args)',[action,kwargs])
                def track(req):
                    if req.method=='POST' and req.url.endswith('/api'):
                        data=req.post_data_json
                        action='cardMesh' if req.headers.get('x-preview')=='card' and data['action']=='mesh' else data['action']
                        requests[action]+=1
                page.on('pageerror',lambda error:errors.append(str(error)))
                page.on('request',track)
                page.on('dialog',lambda dlg:dlg.accept('1') if dlg.type=='prompt' else dlg.accept())
                page.goto(child.stdout.readline().decode().strip())
                page.wait_for_selector('#tree button')
                _exercise(page,call,requests,True,_save_blueprints(call))
                assert not errors,errors
            finally:
                browser.close()
                child.communicate(b'exit\n',timeout=15)
            assert child.returncode==0


def crash_check(package):
    """Stop only a disposable embedded test host between two transactions."""
    from tests.live import checked_engine
    checked_engine()
    import psutil
    code=r"""
import os,sys,time
from pathlib import Path
from src.adapters.private import installed_source
from src.main import serve
from src.search.sampler import Sampler
from itertools import islice
from src.adapters.bootstrap import engine_root
src=installed_source(engine_root())
assert src.status=='ready'
try:
    with serve(lambda _:None,sys.argv[1],src) as app:
        dispatch=app.dispatch
        def call(action,**kw):return dispatch(dict(action=action,**kw))
        store=dispatch.store
        seed=1128118504065119
        doc=next(d for d in call('init')['presets'] if d['name']=='黑翼猎手')
        doc['search'].update(mode='single',batchSize=500,stopOnMatch=False)
        if sys.argv[2]=='interrupt':
            pid=store.create(doc,seed=seed)['id']
            save=store.save
            def checkpoint(row):
                if row['job']['done']>=170:
                    print('last in memory',row['job']['done'],flush=True)
                    print('children',flush=True)
                    sys.stdin.readline()
                    os._exit(27)
                return save(row)
            store.save=checkpoint
            call('start',id=pid,doc=doc)
        else:
            pid,= [r['id'] for r in call('list')['items']]
            paused=call('status',id=pid)
            assert paused['status']=='paused' and 0<paused['done']<500,paused
            print('resuming from',paused['done'],flush=True)
            call('resume',id=pid)
        deadline=time.monotonic()+120
        while time.monotonic()<deadline:
            job=call('status',id=pid)
            if job['status']!='running':break
            time.sleep(.04)
        assert (job['status'],job['done'],job['valid'],job['remaining'])==('done',500,329,0),job
        row=store.get(pid)
        direct=Sampler(seed)
        for key in islice(direct.keys(doc['search']['scope']),500):
            direct.settle(key)
        assert row['progress']==direct.dump() and row['stats']['done']==500
        print('resumed exactly 500 addresses, 329 valid',flush=True)
finally:
    src.provider.close()
    src.model.close()
"""
    package=Path(package).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        cmd=[str(package/'runtime/python.exe'),'-B','-X','utf8','-c',code,tmp]
        with subprocess.Popen(cmd+['interrupt'],cwd=package,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as proc:
            try:
                line=proc.stdout.readline()
                assert line.startswith(b'last in memory') and proc.stdout.readline().strip()==b'children',line
                children=psutil.Process(proc.pid).children(recursive=True)
                assert children
                proc.communicate(b'exit\n',timeout=15)
                assert proc.returncode==27
                _,remaining=psutil.wait_procs(children,timeout=8)
                assert not remaining,remaining
                print(line.decode().strip(),'reaped',len(children),flush=True)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                    proc.wait(timeout=8)
        subprocess.run(cmd+['resume'],cwd=package,check=True,timeout=160)


class Desktop(unittest.TestCase):
    def test_portable_identity(self):
        from scripts.package import ARCHIVE, VERSION
        guide=Path('README.md').read_text(encoding='utf8').split('## 开发者专区')[0]
        self.assertIn('无人深空拦截机寻找器 '+VERSION,guide)
        self.assertIn('按当前造型一键生成寻船条件',guide)
        for action in ('随便来一台','保存并去抽卡','多选几个','炫彩'):
            self.assertIn(action,guide)
        self.assertIn('极速出货',guide)
        self.assertIn('奇异',guide)
        self.assertIn('恢复',guide)
        for step in ('Releases','完整解压','一键配置寻船引擎','手动选择游戏文件夹','更多信息','仍要运行'):
            self.assertIn(step,guide)
        self.assertNotIn('py -3.', guide)
        self.assertEqual(ARCHIVE,f'NMS-Interceptor-Finder-v{VERSION}.zip')
        self.assertIn(ARCHIVE,guide)
        self.assertIn('Text = "Interceptor Finder v" + Application.ProductVersion;',Path('scripts/Launcher.cs').read_text(encoding='utf8'))

    def test_allowlist(self):
        paths=files()
        self.assertIn('src/adapters/private.py',paths)
        self.assertIn('src/adapters/region.py',paths)
        for module in ('pool','process','preview'):
            self.assertIn(f'src/adapters/{module}.py',paths)
        for name in ('search/lucky.py','ui/static/cards.js','ui/static/cards.css'):
            self.assertIn('src/'+name,paths)
        self.assertIn('src/storage/blueprints.py',paths)
        self.assertIn('src/adapters/glyphs.py',paths)
        self.assertIn('src/core/guidance.py',paths)
        self.assertEqual({p for p in paths if p.startswith('src/engine/')},
                         {path.as_posix() for path in Path('src/engine').rglob('*.py')})
        for path in ('src/ui/setup.py','src/adapters/bootstrap.py','src/adapters/mirrors.py',
                     'src/adapters/offline.py','src/adapters/cli.py','src/adapters/winhttp.py'):
            self.assertIn(path,paths)
        self.assertEqual(len(paths),len(set(paths)))
        self.assertFalse(any(any(x in p.lower() for x in ('unicorn','fixtures','upstream',
            'config.json','.pak','.dds','.mbin','sqlite','.pyd','.whl','.dll','.exe')) for p in paths))
        self.assertIn('src/ui/static/github.svg', paths)
        self.assertTrue(all(Path(p).suffix in {'.py','.html','.css','.js','.json','.txt'}
                            or p=='src/ui/static/github.svg' for p in paths))
        self.assertTrue(all(Path(p).is_file() for p in paths))
        self.assertFalse(any(str(p).startswith(('build','tests','.venv')) for p in paths))

    def test_standalone_workshop_dependencies(self):
        from scripts.package import _runtime_member
        self.assertTrue(_runtime_member('numpy.libs/blas.dll'))
        self.assertTrue(_runtime_member('PIL/Image.py'))
        self.assertTrue(_runtime_member('PIL/_imaging.cp314-win_amd64.pyd'))
        for entry in ('../x.py','/x.py','numpy/tests/test.py','tests/t.py',
                      'numpy/unsafe.pth','foo.exe','foo.whl','numpy/lib/blah.zip'):
            self.assertFalse(_runtime_member(entry))
        forbidden={'requirements.txt','scripts/setup_engine.py','src/engine/galaxy.py',
                   'src/supercharge/locator.py','src/supercharge/grid.py','src/supercharge/inventory.py'}
        self.assertTrue(forbidden.isdisjoint(files()))
        self.assertFalse(any(name.startswith('src/engine/systems/') for name in files()))

    def test_stdio(self):
        with tempfile.TemporaryDirectory() as d:
            env=dict(os.environ,LOCALAPPDATA=d,NMS_ENGINE_DIR=str(Path(d)/'empty'),
                     NMS_GAME_DIR=str(Path(d)/'missing-game'))
            with subprocess.Popen([sys.executable,'-B','-m','src.main','--desktop'],
                                  env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as child:
                try:
                    url=child.stdout.readline().decode().strip()
                    with urlopen(url,timeout=5) as page:
                        self.assertIn('离线模式',page.read().decode())
                    child.communicate(b'exit\n',timeout=6)
                    self.assertEqual(child.returncode,0)
                finally:
                    if child.poll() is None:
                        child.terminate()
