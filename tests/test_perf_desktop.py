"""Opt-in Windows desktop controls regression, using disposable application data.

Run python -B -m tests.test_perf_desktop <unpacked application directory>.
"""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from scripts.package import NAME
from src.search.sampler import Sampler
from src.storage.projects import Store
from tests.live import desktop_tools
from tests.test_bio_exe import model
from tests.test_exe import Family, attach


def check(package):
    package = Path(package).resolve()
    psutil, browser = desktop_tools(package)
    with TemporaryDirectory(prefix='Finder-EXE-') as data, TemporaryDirectory() as profile, browser() as pw:
        env = dict(os.environ, NMS_FINDER_TEST_DATA=data, WEBVIEW2_USER_DATA_FOLDER=profile,
                   WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS='--remote-debugging-address=127.0.0.1 --remote-debugging-port=0')
        process = psutil.Popen([str(package/(NAME+'.exe'))], cwd=package, env=env)
        family = Family(process, package/'runtime/python.exe')
        db = Store(data)
        errors = []
        try:
            page = attach(pw, Path(profile), family)
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.wait_for_selector('#shipType:enabled')
            page.click('#newDraft')
            page.wait_for_function("()=>state?.doc&&hardCount(state.doc.filter)===0")
            page.click('#searchTab')
            page.wait_for_selector('#engineLoad:enabled')
            page.select_option('#first','none')

            def start():
                page.click('#modes [value=continuous]')
                page.click('#anyDraw')
                page.wait_for_function("()=>!starting&&currentJob.status==='running'&&currentJob.done>0")
                family.engine()

            def checkpoint(status):
                row, = db.list()
                count = row['job']['done']
                assert row['job']['status']==status and count==row['progress']['count']
                replay = Sampler(row['seed'])
                seq = replay.keys(row['doc']['search']['scope'])
                for _ in range(count):
                    replay.settle(next(seq))
                assert replay.dump()==row['progress']
                return count

            def control(action, status):
                start = perf_counter()
                page.click(f'#jobControls [data-action={action}]')
                page.wait_for_function('s=>currentJob.status===s',arg=status)
                print(action,'UI ms',round((perf_counter()-start)*1000),flush=True)
                if status!='running':
                    family.idle(action)
                    assert page.inner_text('#workerThreads')=='—'
                return checkpoint(status)

            start()
            page.wait_for_selector('#hits .openCard')
            job = page.evaluate('currentJob')
            assert 0<job['done']<10000 and job['hits'] and job['threads']>0 and job['speed5']>0
            print('stream before batch completed',job['done'],job['hits'],job['threads'],flush=True)
            for mode in ('low','max'):
                previous = page.evaluate('currentJob.done')
                old = family.engine()
                t = perf_counter()
                page.select_option('#engineLoad',mode)
                page.wait_for_selector('#engineLoad:enabled')
                accepted = perf_counter()
                assert not old.is_running() and checkpoint('running')>=previous
                page.wait_for_function("m=>currentJob.load===m&&currentJob.threads>0",arg=mode)
                assert page.evaluate("currentJob.status==='running'&&Number(document.querySelector('#workerThreads').innerText)===currentJob.threads")
                print('switch',mode,'accepted ms',round(1000*(accepted-t)),
                      'displayed ms',round(1000*(perf_counter()-t)),page.evaluate('currentJob.threads'),flush=True)
                page.wait_for_function('n=>currentJob.done>n',arg=previous)
            pause = control('pause','paused')
            assert control('resume','running')>=pause
            page.wait_for_function('n=>currentJob.done>n',arg=pause)
            assert control('stop','stopped')>pause
            start()
            page.locator('#hits .openCard').first.click()
            model(page,'#archiveModel')
            page.click('#archiveClose')
            page.click('#projectsTab')
            page.click('#saved .projectItem button.stop')
            t = perf_counter()
            page.click('#confirmBox [value=ok]')
            page.wait_for_selector('#saved .projectItem',state='detached')
            print('delete UI ms',round((perf_counter()-t)*1000),flush=True)
            family.idle('delete')
            assert not db.list() and not errors,errors
            page.click('#searchTab')
            start()
            print('closing while active',flush=True)
        finally:
            family.shutdown()


if __name__=='__main__':
    import sys
    check(sys.argv[1])
