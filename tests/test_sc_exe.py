"""Opt-in WebView2 and Edge checks against the portable build.

    python -B -X utf8 -m tests.test_sc_exe

A disposable, verified data root and WebView profile are mandatory. The test
observes the clipboard API boundary without touching the Windows clipboard.
"""
from pathlib import Path
import os
from tempfile import TemporaryDirectory
from time import monotonic

from tests.test_cards import _lucky
from tests.test_editor import until
from tests.test_exe import Family, attach, close_window, wait


ROOT = Path(__file__).resolve().parents[1]
LAVA = '60A7997DFD2A'
LUSH = '302FC6BB4403'
ATLAS = '207A0292EFB6'
TRUTH = [
    (1, '-42.038', '-152.675', 9, (2, 10)),
    (5, '-45.551', '-158.995', 10, (2, 1)),
]


def observe(page, errors):
    page.on('pageerror', lambda exc: errors.append(str(exc)))
    page.on('response', lambda r: errors.append(r.url) if r.status >= 500 else None)
    page.wait_for_selector('#tree button', timeout=45000)
    assert page.evaluate("init.source.status==='ready' && init.source.glyphsReady")
    page.evaluate("""()=>{
        Object.defineProperty(navigator.clipboard,'writeText',{value:async s=>{window.scCopied=s}})
        Object.defineProperty(navigator.clipboard,'readText',{value:async()=>window.scPasteText})
    }""")


def layout(page):
    assert page.evaluate('''()=>{
        const tabs=[...document.querySelectorAll('#scTabs button')].map(n=>n.getBoundingClientRect())
        const filters=document.querySelector('.scFilters').getBoundingClientRect()
        return tabs.every(r=>Math.abs(r.y-tabs[0].y)<1 && r.right<=filters.left+1)
    }''')
    result = page.evaluate("""()=>{
        const root=document.scrollingElement
        const nodes=[...document.querySelectorAll('header nav button,#scPage button,#scPage .scGrid')]
        const clipped=nodes.filter(n=>{const r=n.getBoundingClientRect()
            return r.width && (r.left<-.5 || r.right>root.clientWidth+.5 ||
                n.scrollWidth>n.clientWidth+1 || n.scrollHeight>n.clientHeight+1)
        })
        const cards=[...document.querySelectorAll('#scResults .scCard')]
        const overlapping=cards.some((n,i)=>{
            const r=n.getBoundingClientRect()
            return cards.slice(0,i).some(s=>{
                const p=s.getBoundingClientRect()
                return Math.min(p.right,r.right)>Math.max(p.left,r.left)+.5 &&
                       Math.min(p.bottom,r.bottom)>Math.max(p.top,r.top)+.5
            })
        })
        const panel=document.querySelector('.scConsole')
        const crop=panel.scrollHeight>panel.clientHeight+1 &&
                   /hidden|clip/.test(getComputedStyle(panel).overflowY)
        return [root.clientWidth,root.clientHeight,root.scrollWidth,
                clipped.map(n=>[n.id,n.textContent.slice(0,12)]),overlapping,crop]
    }""")
    w,h,actual,clipped,overlap,crop = result
    assert w >= actual and not clipped and not overlap and not crop, result
    print('layout ok', w, h, flush=True)


def glyph_input(page):
    page.click('#scTab')
    page.wait_for_selector('#scPage')
    keys = page.locator('#scKeys button[data-glyph]')
    assert keys.evaluate_all("nodes=>nodes.map(n=>n.dataset.glyph).join('')") == '0123456789ABCDEF'
    until(page, """[...document.querySelectorAll('#scKeys img')].filter(
        i=>i.complete && i.naturalWidth>0).length===16""", 30)
    assert page.locator('#scStart').is_disabled()
    # Exercise each of the 16 native keys without committing a stray full address.
    for start in (0, 8):
        for x in range(start, start+8):
            keys.nth(x).click()
        assert page.input_value('#scCode') == '0123456789ABCDEF'[start:start+8]
        page.click('#scBack')
        assert page.input_value('#scCode') == '0123456789ABCDEF'[start:start+7]
        page.click('#scClear')
        assert page.input_value('#scCode') == ''
    for i, x in enumerate(LAVA):
        page.click(f"#scKeys button[data-glyph='{x}']")
        assert page.input_value('#scCode') == LAVA[:i+1]
    until(page, """[...document.querySelectorAll('#scSlots img')].filter(
        i=>i.complete && i.naturalWidth>0).length===12""")
    assert page.locator('#scSlots [data-glyph]').evaluate_all(
        "nodes=>nodes.map(n=>n.dataset.glyph).join('')") == LAVA


def ready(page, code, biome):
    assert page.input_value('#scCode') == code
    until(page, f"!$('scStart').disabled && $('scPlanet').innerText.includes('{biome}')", 60)
    assert code[0] in page.locator('#scPlanet').inner_text()
    until(page, """(()=>{
        const n=$('scModel')
        if(!n || !n.clientWidth || n.width<120)return false
        const pixels=n.getContext('2d').getImageData(0,0,n.width,n.height).data
        for(let i=3;i<pixels.length;i+=64)if(pixels[i])return true
        return false
    })()""", 50)


def launch(page):
    with page.expect_response(lambda r: r.url.endswith('/api') and r.request.method=='POST'
                              and r.request.post_data_json['action']=='scStart', timeout=60000) as event:
        page.click('#scStart')
    packet = event.value.json()
    assert packet.get('ticket'), packet.get('error')
    return packet['ticket']


def status(page, ticket):
    return page.evaluate("ticket=>api('scStatus',{ticket})", ticket)


def cli_seconds(engine):
    cpu = engine.cpu_times()
    return cpu.user + cpu.system


def scan(page, family, code, counts):
    engine = family.engine()
    page.evaluate("""()=> $('scStart').addEventListener('click',()=>{
        window.scInitialValue=$('scProgress').value
    },{once:true})""")
    before = cli_seconds(engine)
    start = monotonic()
    ticket = launch(page)
    # A warm native scan can finish before the first UI poll. Observe the
    # whole scan, including the initial and final counters in that case.
    values, poses = [page.evaluate('window.scInitialValue')], set()
    assert values == [0]
    while monotonic() - start < 120:
        now, total, pose, stopped = page.evaluate("""()=>{
            const p=$('scProgress'), b=$('scStop')
            const pose=['scStart','scStop','scCode','scTabs','scProgress'].flatMap(id=>{
                const box=$(id).getBoundingClientRect()
                return [box.x,box.y,box.width,box.height]
            })
            return [p.value,p.max,pose,!b.offsetWidth||b.disabled]
        }""")
        if values[-1]!=now:
            values.append(now)
        if stopped:
            elapsed = monotonic() - start
            packet = status(page,ticket)
            break
        poses.add(tuple(pose))
        page.wait_for_timeout(25)
    else:
        raise AssertionError(('scan timeout',page.inner_text('#scStatus')))
    assert packet['state']=='done', packet.get('reason')
    assert packet['portal']==code
    assert packet['scanned']==packet['total']==counts[0]==now==total
    assert [packet['counts'][key] for key in ('square','T','L','Z','I','trio')]==counts[1:]
    assert family.engine() == engine
    cpu = cli_seconds(engine) - before
    print('scan',code,packet['scanned'],packet['counts'],'backend seconds',packet['elapsed'],
          'UI seconds',round(elapsed,3),'CLI pid',engine.pid,'CPU seconds',round(cpu,3),
          'positions',len(poses),'progress',values,flush=True)
    assert values==sorted(values) and len(values)>1 and len(poses)<=1, (values,poses)
    tabs = page.locator('#scTabs button')
    assert tabs.count()==6
    assert tabs.locator('b').all_text_contents()==[str(n) for n in counts[1:]]
    first = next(i for i, n in enumerate(counts[1:]) if n)
    assert tabs.nth(first).get_attribute('aria-selected')=='true'
    assert page.locator('#scResults .scCard').count()==counts[first+1]
    return packet


def check_card(page, packet, number, lat, lon, column, added):
    page.locator('#scTabs button').nth(number).click()
    card = page.locator(f'#scResults .scCard[data-lat="{lat}"][data-lon="{lon}"]')
    assert card.count()==1 and card.get_attribute('data-rank')=='A'
    expected = {(i,column) for i in (1,2,3)}
    hit, = [item for item in packet['items']
            if (f"{item['lat']:.3f}",f"{item['lon']:.3f}")== (lat,lon)]
    assert hit['rank']=='A' and hit['type']==('T' if number==1 else 'trio')
    assert set(map(tuple,hit['initial']))==expected and hit['added']==[list(added)]
    assert set(map(tuple,hit['final']))==expected|{added}
    def cells(selector):
        return set(map(tuple, card.locator('.scGrid i'+selector).evaluate_all(
            'nodes=>nodes.map(n=>[+n.dataset.row,+n.dataset.col])')))
    assert cells('')=={(i,j) for i in (1,2,3) for j in range(1,11)}
    assert cells('.scInitial')==expected and cells('.scAdded')=={added}
    page.evaluate("window.scCopied=null")
    card.locator('.scCopy').click()
    until(page,f"window.scCopied?.includes('{lat}') && scCopied.includes('{lon}')")
    for selector, tag in [('.scChecked','checked'),('.scEmpty','empty')]:
        card.locator(selector).click()
        assert card.get_attribute('data-mark')==tag
        assert page.locator('#scResults .scCard').last.get_attribute('data-lat')==lat
        card.locator(selector).click()
        assert not card.get_attribute('data-mark')
    print('verified initial, upgrade, copy payload and survey marks', lat,lon, flush=True)


def inspect(page, packet):
    layout(page)
    tabs = page.locator('#scTabs button')
    tabs.nth(0).click()
    assert page.locator('#scResults .scCard').count()==0
    assert '田' in page.inner_text('#scResults')
    tabs.nth(2).click()
    assert page.locator('#scResults .scCard').count()==1
    tabs.nth(3).click()
    assert page.locator('#scResults [data-shape=Z]').count()==1
    assert 'Z 型四联' in page.inner_text('#scResults')
    tabs.nth(4).click()
    assert '一字四联' in page.inner_text('#scResults')
    for entry in TRUTH:
        check_card(page,packet,*entry)
    page.select_option('#scSort','rank')
    cards = page.locator('#scResults .scCard')
    ranks = cards.evaluate_all("nodes=>nodes.map(n=>n.dataset.rank)")
    assert ranks==sorted(ranks,key='SABC'.index)
    page.check('#scNatural')
    assert cards.count()==ranks.count('S')
    page.uncheck('#scNatural')
    assert cards.count()==len(ranks)
    page.select_option('#scSort','survey')
    layout(page)
    page.click('#scClear')
    page.fill('#scCode','302f c6bb 4403')
    ready(page,LUSH,'繁茂')


def links(page, data):
    assert not list(data.rglob('*.sqlite'))
    page.select_option('#scGalaxy','9')
    page.click('#searchTab')
    until(page, "!document.querySelector('.searchBody').inert && !$('lucky').disabled", 40)
    code,_,_ = _lucky(page,'#lucky')
    page.click('#archiveSave')
    until(page,"$('archiveFeedback').textContent.includes('已加入收藏夹')")
    for selector in ('#shipArchive','#favorites'):
        if selector=='#favorites':
            page.click('#libraryTab')
        page.locator(selector+' .scLink').first.click()
        page.wait_for_selector('#scPage')
        assert page.input_value('#scGalaxy')=='0'
        assert page.input_value('#scCode')==code and not page.locator('#shipArchive').is_visible()
        page.click('#scClear')
    assert [p.name for p in data.rglob('*.sqlite')]==['library.sqlite']
    print('archive + library links',code,flush=True)


def edge(pw, url, errors):
    browser = pw.chromium.launch(channel='msedge')
    try:
        page = browser.new_page(viewport=dict(width=1280,height=720))
        page.goto(url)
        observe(page, errors)
        page.click('#scTab')
        for code,reason in [('326CCE544238','编号'),('1158C5BB6403','奇异')]:
            page.fill('#scCode', code)
            until(page,f"$('scPlanet').innerText.includes('{reason}') && $('scStart').disabled",45)
            assert page.locator('#scModel').is_hidden()
            print('rejected',code,page.inner_text('#scPlanet'),flush=True)
            page.click('#scClear')
        page.evaluate("window.scPasteText=' 60a7 997d fd2a '")
        page.click('#scPaste')
        ready(page,LAVA,'熔岩')
        ticket = launch(page)
        until(page,"$('scStatus').textContent==='扫描完成'",90)
        assert status(page,ticket)['counts']==dict(square=0,T=2,L=1,Z=1,I=0,trio=44)
        assert page.locator('#scResults .scCard').count()==2
        for w,h in ((1280,720),(1366,768),(1600,900),(1920,1080)):
            page.set_viewport_size(dict(width=w,height=h))
            page.wait_for_timeout(300)
            layout(page)
    finally:
        browser.close()


def cancellation(page, family):
    page.fill('#scCode',LAVA)
    ready(page,LAVA,'熔岩')
    engine = family.engine()
    # Stop immediately after the real start click. Waiting for an intermediate
    # poll first can miss an entire native scan on a fast machine.
    page.evaluate("""()=> $('scStart').addEventListener('click',()=>{
        if(!$('scStop').hidden)$('scStop').click()
    },{once:true})""")
    ticket = launch(page)
    until(page,"!$('scStart').disabled",15)
    packet = status(page,ticket)
    assert packet['state']=='cancelled' and packet['scanned'] < 1747
    family.idle('locator cancel')
    assert not engine.is_running()
    page.wait_for_timeout(600)
    later = status(page,ticket)
    assert later['state']=='cancelled' and later['scanned']==packet['scanned']
    print('cancelled at',packet['scanned'],'CLI exited',flush=True)
    ticket = launch(page)
    wait(lambda: 'engine' in family.active().values(),10,'CLI did not restart')
    assert family.engine() != engine
    assert status(page,ticket)['state'] in ('checking','preparing','running')


def desktop_check(*, package=None):
    from tests.live import desktop_tools
    from scripts.package import NAME,VERSION
    if package is None:
        package = ROOT / 'dist' / (NAME+' '+VERSION)
    psutil, sync_playwright = desktop_tools(package)
    service = package / 'runtime/python.exe'
    if (not __debug__ or 'NMS_FINDER_TEST_DATA' not in
            (service.parent/'src/main.py').read_text('utf-8')):
        raise RuntimeError('需要带隔离数据根的正式包，并启用断言')
    with TemporaryDirectory(prefix='Finder-EXE-') as root, TemporaryDirectory() as profile:
        data = Path(root)
        env = dict(os.environ,NMS_FINDER_TEST_DATA=root,WEBVIEW2_USER_DATA_FOLDER=profile,
                   WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=(
                       '--remote-debugging-address=127.0.0.1 --remote-debugging-port=0'))
        with sync_playwright() as pw:
            launcher = psutil.Popen([str(package/(NAME+'.exe'))],cwd=package,env=env)
            family = page = None
            try:
                family = Family(launcher,service)
                page = attach(pw,Path(profile),family)
                errors = []
                observe(page,errors)
                assert (data/'projects').is_dir() and not list((data/'projects').iterdir())
                glyph_input(page)
                ready(page,LAVA,'熔岩')
                packet = scan(page,family,LAVA,[1747,0,2,1,1,0,44])
                inspect(page,packet)
                scan(page,family,LUSH,[1015,0,0,0,0,0,8])
                page.fill('#scCode', ATLAS)
                ready(page,ATLAS,'冰冻')
                scan(page,family,ATLAS,[35,0,0,6,0,0,1])
                links(page,data)
                edge(pw,page.url,errors)
                cancellation(page,family)
                assert not errors,errors
                print('closing while locator is active',flush=True)
            except Exception:
                if page and not page.is_closed():
                    print(page.locator('#scPage').inner_text()[:560],flush=True)
                raise
            finally:
                if family:
                    family.shutdown()
                elif launcher.is_running():
                    close_window(launcher.pid)
                    launcher.wait(20)


if __name__ == '__main__':
    from tests.live import optional_cli
    optional_cli(desktop_check)
