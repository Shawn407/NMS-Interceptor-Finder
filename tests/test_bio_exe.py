"""Opt-in end-to-end verification of the actual packaged EXE, with fresh user data."""
import os
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from time import perf_counter
from tests.test_exe import Family, attach, wait
from tests.live import desktop_tools
from scripts.package import NAME,VERSION
from src.supercharge.geometry import classify


def model(page, selector, pose='flight'):
    page.wait_for_selector(selector+'[data-pose='+pose+']')
    page.wait_for_function("""s=>{
      const c=document.querySelector(s)
      if(!c||!c.width||!c.height)return false
      const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data
      let n=0
      for(let i=3;i<d.length;i+=64) if(d[i]&&++n>100)return true
      return false}""",arg=selector)


def check_grid(page,root,kind=None):
    cells=page.locator(root+' .scGrid i')
    assert cells.count()==30,cells.count()
    filled=cells.evaluate_all("""items=>items.map((c,i)=>c.classList.contains('scInitial')||
        c.classList.contains('scAdded')?[Math.floor(i/10)+1,1+i%10]:null).filter(Boolean)""")
    actual=classify(filled) or 'other'
    assert actual==(kind or page.get_attribute(root,'data-shape')),(root,actual,filled)
    return filled


def locate(page):
    page.click('#scTab')
    for code,n,strict in [('402FC6BB4403',1817,12),('202FC6BB4403',1043,7)]:
        if n==1817:
            page.fill('#bioCode',code)
        else:
            page.select_option('#bioPlanet','2')
        assert page.input_value('#bioCode')==code
        start=perf_counter()
        page.click('#bioLocate')
        page.wait_for_function("n=>document.querySelector('#bioCount').innerText.replace(/,/g,'').includes(n)",arg=str(n))
        page.wait_for_selector('#bioResults .bioCard')
        print('planet',code,n,round(perf_counter()-start,3),'seconds',page.inner_text('#bioTabs'),flush=True)
        if n==1817:
            first='#bioResults [data-seed="E949EC24E7B5A487"]'
            assert page.is_visible(first)
            assert check_grid(page,first,'square')==[[1,5],[1,6],[2,5],[2,6]]
            label=page.inner_text(first)
            for value in ('+23.546','-91.260','长头','单喷'):
                assert value in label,label
            page.click(first+' .bioPreview')
            model(page,'#bioArchiveModel')
            assert page.locator('#bioArchive .bioChip').count()==3
            print('ground truth',page.inner_text('#bioArchive .archiveDetail'),flush=True)
            assert '#4B3E27' in page.inner_text('#bioArchive .archiveDetail').upper()
            page.click('#bioArchivePose')
            model(page,'#bioArchiveModel','parked')
            page.click('#bioFavorite')
            wait(lambda: page.evaluate("()=>api('bioList').then(x=>x.favorites.length===1)"),10,'save')
            page.click('#bioClose')
        page.click('#bioTabs [data-shape=strict]')
        page.wait_for_function("n=>document.querySelectorAll('#bioResults .bioCard').length===n",arg=strict)
        assert page.locator('#bioResults .bioChip').count()==strict*3
        for seed in page.locator('#bioResults .bioCard').evaluate_all('ns=>ns.map(n=>n.dataset.seed)'):
            check_grid(page,'#bioResults [data-seed="'+seed+'"]')
        if n==1043:
            for idx in range(7):
                page.locator('#bioResults .bioPreview').nth(idx).click()
                model(page,'#bioArchiveModel')
                page.click('#bioClose')


def draws(page,family,bio):
    prefix='#bioLucky' if bio else '#lucky'
    dialog='#bioArchive' if bio else '#shipArchive'
    close='#bioClose' if bio else '#archiveClose'
    canvas='#bioArchiveModel' if bio else '#archiveModel'
    def one(shape):
        start=perf_counter()
        page.click(prefix)
        page.wait_for_selector(dialog+'[open] '+canvas,timeout=150000,state='attached')
        reveal=perf_counter()-start
        model(page,canvas)
        ready=perf_counter()-start
        root=dialog if bio else dialog+' .siteSummary'
        if bio or shape:
            actual=page.get_attribute(root,'data-shape')
            cells=check_grid(page,root)
            if shape:
                assert actual in ['square','T','L','Z','I']
            if shape=='square':
                assert actual=='square'
            print('layout',actual,cells,page.inner_text(root+' .archiveParts .bioLine') if bio
                  else page.inner_text(root+' code'),flush=True)
        else:
            assert not page.locator(root).count()
        portal=page.locator(dialog+(' .archiveDetail button' if bio else ' .archiveRoute button')).first.inner_text()
        print('living' if bio else 'sentinel',shape or 'any',portal,round(reveal,3),round(ready,3),flush=True)
        if not bio and shape=='square':
            page.locator('#shipArchive .archiveActions .saveHit').first.click()
        page.click(close)
        page.wait_for_selector(dialog,state='hidden')
        return reveal,ready
    assert not page.is_checked(prefix+'Only')
    times=[one('') for _ in range(5 if bio else 1)]
    print('means',*[round(mean(t),3) for t in zip(*times)],flush=True)
    page.check(prefix+'Only')
    assert page.locator(prefix+'Shapes input:checked').count()==5
    one('strict')
    for s in ('L','T','Z','I'):
        page.uncheck(prefix+'Shapes input[value='+s+']')
    page.click(prefix+'Shapes input[value=square]')
    assert page.is_checked(prefix+'Shapes input[value=square]')
    one('square')
    family.engine()
    page.click(prefix)
    page.click(prefix+'Cancel')
    family.idle(prefix+' cancel')
    page.wait_for_selector(prefix+':enabled')


def search(page):
    page.click('#work')
    page.select_option('#bioPreset','1')
    page.click('#bioTree [data-path="_COCKPIT_"]')
    page.click('#bioRules [data-mode=must]')
    page.wait_for_selector('#bioRules [data-mode=must][aria-pressed=true]')
    page.click('#bioTree [data-path="_ENGINE_"]')
    page.click('#bioRules [data-mode=prefer]')
    page.wait_for_selector('#bioRules [data-mode=prefer][aria-pressed=true]')
    page.fill('#bioName','长头四联')
    page.click('#bioSave')
    wait(lambda: page.evaluate("()=>api('bioList').then(x=>x.blueprints.length===1)"),10,'blueprint')
    page.click('#bioToSearch')
    page.fill('#bioLimit','32')
    page.select_option('#bioShape','strict')
    page.click('#bioStart')
    wait(lambda: page.evaluate("()=>api('bioList').then(x=>x.projects[0]?.planets>0)"),45,'first planet')
    page.click('#bioPause')
    page.wait_for_selector('#bioResume:visible')
    state=page.evaluate("()=>api('bioList').then(x=>x.projects[0])")
    assert state['status']=='paused',state
    page.click('#bioResume')
    wait(lambda: page.evaluate("()=>api('bioList').then(x=>x.projects[0]?.status==='done')"),120,'search')
    result=page.evaluate("id=>api('bioStatus',{id,limit:100})",state['id'])
    print('pause/resume',[(v['status'],v['systems'],v['scanned'],v['elapsed'],v['error']) for v in (state,result)],flush=True)
    assert result['systems']==32 and result['scanned']>state['scanned']
    assert len(result['items']) and len({s['id'] for s in result['items']})==len(result['items'])
    for r in result['items']:
        assert r['shape'] in ('square','T','Z','L','I') and classify(r['final'])==r['shape']
        assert r['summary'].startswith('长头'),r
    print('search',state['scanned'],{k:result[k] for k in ('addresses','systems','planets','scanned','hits','elapsed')},
          [{k:s[k] for k in ('portal','seed','lat','lon','shape','summary','final')} for s in result['items'][:2]],flush=True)
    page.wait_for_selector('#bioHits .bioPreview')
    page.locator('#bioHits .bioPreview').first.click()
    model(page,'#bioArchiveModel')
    page.click('#bioCompare')
    page.wait_for_selector('#bioCompareDialog canvas')
    page.keyboard.press('Escape')
    page.click('#bioClose')

def desktop_check(package,checks=('locate','search','living','sentinel')):
    package=Path(package).resolve()
    psutil,browser=desktop_tools(package)
    with TemporaryDirectory(prefix='Finder-EXE-') as root, TemporaryDirectory() as profile,browser() as pw:
        env=dict(os.environ,NMS_FINDER_TEST_DATA=root,WEBVIEW2_USER_DATA_FOLDER=profile,
                 WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS='--remote-debugging-address=127.0.0.1 --remote-debugging-port=0')
        exe=psutil.Popen([str(package/(NAME+'.exe'))],cwd=package,env=env)
        family=Family(exe,package/'runtime/python.exe')
        errors=[]
        try:
            page=attach(pw,Path(profile),family)
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.wait_for_selector('#shipType:enabled')
            assert (Path(root)/'projects').is_dir()
            assert not list(Path(root).rglob('*.sqlite'))
            page.select_option('#shipType','living')
            model(page,'#bioModel')
            if 'locate' in checks:
                locate(page)
            if 'search' in checks:
                search(page)
            page.click('#searchTab')
            if 'living' in checks:
                draws(page,family,True)
            if 'sentinel' in checks:
                page.select_option('#shipType','sentinel')
                page.click('#searchTab')
                draws(page,family,False)
            assert not errors,errors
            if 'sentinel' in checks:
                page.click('#lucky')
                page.wait_for_selector('#luckyCancel')
            elif 'living' in checks:
                page.click('#bioLucky')
                page.wait_for_selector('#bioLuckyCancel')
            if {'sentinel','living'}.intersection(checks):
                page.wait_for_timeout(200)
                family.engine()
        except Exception:
            print('page errors',errors,flush=True)
            if 'page' in locals():
                print(page.locator('body').inner_text()[-560:],flush=True)
            raise
        finally:
            family.shutdown()


if __name__=='__main__':
    import sys
    desktop_check(Path(sys.argv[1]))
