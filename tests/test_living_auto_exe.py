"""Real Windows EXE, new isolated project, restart, and an independent ordered replay.

Run python -B -m tests.test_living_auto_exe <unpacked folder>. Add --clipboard
to exercise the live copy button (this writes the public number to Windows).
"""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import argparse
import os

from scripts.package import NAME
from src.adapters.installation import find_game
from src.designer.living import LivingDesign
from src.search.living import _site, _worlds
from src.search.sampler import Sampler
from src.search.sites import KINDS, STRICT, sites
from src.storage.living import LivingStore
from tests.live import _close, desktop_tools, require_live
from tests.test_bio_exe import model
from tests.test_exe import Family, attach, wait


def replay(points):
    """Independently scan one continuous prefix and compare both DB checkpoints."""
    source=require_live()
    try:
        first,last=points
        sampler=Sampler(first['startSeed'])
        engine=source.provider.pool.client('living-search')
        design=LivingDesign(source.model)
        dimension=first['dimension']
        assert first['mode']=='continuous' and first['stopRule']=='none'
        assert set(first['doc']['rules'].values())=={'must','prefer'}
        assert set(first['selected'])==set(STRICT)
        keys=sampler.keys(dict(kind='randomCenter',radius=1))
        matches=[]
        counts=dict.fromkeys(KINDS,0)
        systems=planets=0
        snapshots=iter(points)
        wanted=next(snapshots)
        for n in range(last['addresses']+int(bool(last['cursor']))):
            key=next(keys)
            entries=[]
            engine.scan([key],lambda i,r:entries.append(r),dimension=dimension)
            worlds=_worlds(entries[0])
            for j,code in enumerate(worlds or [None],1):
                if code:
                    items,done=sites(engine,code,dimension,kind='living',shapes=STRICT)
                    planets+=1
                    for k,total in done['counts'].items():
                        counts[k]+=total
                    for item in design.filter(items,first['doc'],lambda:None):
                        matches.append(_site(item,code,dimension,done['planet']))
                end=j>=len(worlds)
                if end:
                    sampler.settle(key)
                    systems+=bool(worlds)
                if (sampler.count,0 if end else j)!=(wanted['addresses'],wanted['cursor']):
                    continue
                assert wanted['progress']==sampler.dump()
                assert (wanted['counts'],wanted['hits'],wanted['scanned'])==(counts,len(matches),sum(counts.values()))
                assert (wanted['systems'],wanted['planets'])==(systems,planets)
                ranked=sorted(reversed(matches),key=lambda r:r['score'] or 0,reverse=True)
                assert wanted['items']==ranked[:100]
                print('Replay matched',systems,planets,sum(counts.values()),len(matches),'hits, all retained fields',flush=True)
                wanted=next(snapshots,None)
                if wanted is None:
                    return
        raise AssertionError('checkpoint not reached')
    finally:
        _close(source)


@contextmanager
def window(package,data,psutil,browser):
    with TemporaryDirectory() as profile,browser() as pw:
        # The first-launch test switch intentionally rejects nonempty data.
        # Normal startup in an isolated profile exercises the real restart path.
        env=dict(os.environ,LOCALAPPDATA=data,APPDATA=data,NMS_GAME_DIR=str(find_game()),
                 WEBVIEW2_USER_DATA_FOLDER=profile,
                 WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS='--remote-debugging-address=127.0.0.1 --remote-debugging-port=0')
        env.pop('NMS_FINDER_TEST_DATA',None)
        child=psutil.Popen([str(package/(NAME+'.exe'))],cwd=package,env=env)
        family=Family(child,package/'runtime/python.exe')
        try:
            page=attach(pw,Path(profile),family)
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.wait_for_selector('#shipType:enabled')
            page.select_option('#shipType','living')
            model(page,'#bioModel')
            yield page,family
            assert not errors,errors
        finally:
            if family.service.is_running():
                family.shutdown()
            elif child.is_running():
                child.terminate()
                child.wait(10)


def copy_number(page):
    import ctypes as ct
    user=ct.windll.user32
    kernel=ct.windll.kernel32
    user.GetClipboardData.restype=ct.c_void_p
    kernel.GlobalLock.restype=ct.c_void_p
    assert page.inner_text('#freeNotice + #qqGroup')=='来Q群1136223291一起玩！'
    page.bring_to_front()
    page.click('#qqGroup')
    page.wait_for_function("()=>document.querySelector('#toast').innerText==='已复制群号 1136223291'",timeout=3000)
    assert user.OpenClipboard(None)
    try:
        handle=ct.c_void_p(user.GetClipboardData(13))
        ptr=kernel.GlobalLock(handle)
        assert ptr
        try:
            assert ct.wstring_at(ptr)=='1136223291'
        finally:
            kernel.GlobalUnlock(handle)
    finally:
        user.CloseClipboard()
    print('Native clipboard matched',flush=True)


def timer(page,selector,show):
    start=perf_counter()
    page.click(selector)
    page.wait_for_selector(show)
    print(selector,'response ms',round(1000*(perf_counter()-start)),flush=True)


def check(package,clipboard):
    package=Path(package).resolve()
    psutil,browser=desktop_tools(package)
    with TemporaryDirectory(prefix='Finder-EXE-') as data:
        db=LivingStore(Path(data)/'NMS-Interceptor-Finder-Public')
        with window(package,data,psutil,browser) as (page,family):
            if clipboard:
                copy_number(page)
            page.click('#scTab')
            page.fill('#bioCode','5026793B558C')
            page.click('#bioLocate')
            page.wait_for_selector('#bioResults .bioCard')
            assert '429' in page.inner_text('#bioCount')
            print('Reprojection check',page.inner_text('#bioCount'),flush=True)
            page.click('#work')
            page.select_option('#bioPreset','1')
            for path,mode in [('_COCKPIT_','must'),('_ENGINE_','prefer')]:
                page.click(f'#bioTree [data-path="{path}"]')
                page.click(f'#bioRules [data-mode={mode}]')
                page.wait_for_selector(f'#bioRules [data-mode={mode}][aria-pressed=true]')
            page.click('#bioToSearch')
            page.click('#bioMode [data-mode=continuous]')
            page.select_option('#bioShape','strict')
            page.select_option('#bioStopRule','none')
            page.select_option('#bioLoad','max')
            page.wait_for_selector('#bioLoad:enabled')
            start=perf_counter()
            page.click('#bioStart')
            page.wait_for_selector('#bioHits .bioPreview',state='attached',timeout=19000)
            first=perf_counter()-start
            changes=set()
            while perf_counter()-start<22:
                changes.add(page.inner_text('#bioCounts'))
                page.wait_for_timeout(350)
            family.engine()
            print('First result seconds',round(first,3),'distinct on-screen counts',len(changes),
                  [page.inner_text('#'+s) for s in ('bioCounts','bioSpeed5','bioSpeed','bioThreads')],flush=True)
            assert len(changes)>3 and float(page.inner_text('#bioSpeed5'))>0 and int(page.inner_text('#bioThreads'))>0
            timer(page,'#bioPause','#bioResume:visible')
            family.idle('pause')
            a,=db.records('project')
            assert a['status']=='paused' and a['elapsed']>=20 and a['hits'] and a['load']=='max'
            print('22s search', {k:a[k] for k in ('addresses','systems','planets','elapsed','scanned','hits','speed')},flush=True)
        with window(package,data,psutil,browser) as (page,family):
            page.click('#searchTab')
            page.wait_for_selector('#bioResume:visible')
            assert page.input_value('#bioJobs')==a['id']
            timer(page,'#bioResume','#bioPause:visible')
            for mode in ('balanced','low','max'):
                page.select_option('#bioLoad',mode)
                def seen():
                    summary=page.evaluate("id=>api('bioStatus',{id,limit:1})",a['id'])
                    assert summary['status']=='running', (summary['status'],summary['error'],page.inner_text('#bioHint'))
                    return (summary.get('load')==mode and summary.get('threads',0)>0 and
                            page.inner_text('#bioThreads')==str(summary['threads']))
                wait(seen,15,'thread display '+mode)
                print('load',mode,page.inner_text('#bioThreads'),flush=True)
            page.wait_for_timeout(1400)
            family.engine()
            timer(page,'#bioCancel','#bioCancel:disabled')
            family.idle('stop')
            b,=db.records('project')
            assert b['status']=='cancelled' and b['id']==a['id'] and b['planets']>a['planets']
            page.click('#bioMode [data-mode=continuous]')
            page.click('#bioStart')
            page.wait_for_selector('#bioPause:visible')
            page.wait_for_function("()=>Number(document.querySelector('#bioThreads').textContent)>0")
            family.engine()
        replay([a,b])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('package')
    parser.add_argument('--clipboard',action='store_true')
    args=parser.parse_args()
    check(args.package,args.clipboard)
