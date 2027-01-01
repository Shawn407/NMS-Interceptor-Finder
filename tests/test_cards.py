"""Static asset delivery and opt-in real Edge checks with isolated project storage."""
from http.client import HTTPConnection
from tempfile import TemporaryDirectory
from time import monotonic
import unittest

from tests.live import require_live
from src.core.design import blank
from src.main import serve
from src.search.verify import parse,verify
from tests.test_editor import until


class CardAssets(unittest.TestCase):
    def test_cards_are_part_of_the_local_shell(self):
        with TemporaryDirectory() as tmp,serve(lambda _:None,tmp) as server:
            conn=HTTPConnection(*server.server_address,timeout=5)
            try:
                def read(path,mime):
                    conn.request('GET',path)
                    with conn.getresponse() as response:
                        self.assertEqual(response.status,200)
                        self.assertTrue(response.getheader('Content-Type').startswith(mime))
                        return response.read().decode()
                html=read('/','text/html')
                self.assertLess(html.index('/cards.js'),html.index('/app.js'))
                self.assertIn('/cards.css',html)
                self.assertIn('id="lucky"',html)
                cards=read('/cards.js','text/javascript')
                self.assertIn('IntersectionObserver',cards)
                self.assertNotIn('jetCount',cards)
                self.assertIn('paintVisibility',cards)
                css=read('/cards.css','text/css')
                self.assertIn('goldSweep',css)
                self.assertIn('prefers-reduced-motion',css)
            finally:
                conn.close()


def _tiers(server,source):
    """Score three verified systems under explicit preferences, in temporary storage only."""
    entries=[
        ('206B9A7DFD2A',['landing.basic'],'purple'),
        ('60A7997DFD2A',['landing.tank','eye.single'],'gold'),
        ('216D777E0A2A',['landing.basic'],'rainbow'),
    ]
    for code,preferences,tier in entries:
        doc=blank()
        doc['filter']['prefer']=[dict(id=k,weight=1) for k in preferences]
        key,_=parse(code)
        result=verify(source,key,source.base(key),doc['filter'])
        assert result.kind=='matched' and result.hit['portal']==code,result
        assert result.hit['tier']==tier
        server.dispatch.library.add(result.hit)
    return entries


def _check_archive(page):
    until(page,"document.querySelector('#archiveModel')?.dataset.pose==='flight'",50)
    canvas=page.locator('#archiveModel')
    def pixels():
        return canvas.evaluate("""n=>{
            const data=n.getContext('2d').getImageData(0,0,n.width,n.height).data
            let sum=0
            for(let i=0;i<data.length;i+=64)sum+=data[i]+data[i+3]
            return sum
        }""")
    until(page,"document.querySelector('#archiveModel').width>400",12)
    before=pixels()
    assert before>0
    box=canvas.bounding_box()
    x=box['x']+box['width']/2
    y=box['y']+box['height']/2
    page.mouse.move(x,y)
    page.mouse.down()
    page.mouse.move(x+65,y+23,steps=5)
    page.mouse.up()
    page.wait_for_timeout(500)
    assert pixels()!=before
    page.click('#archivePose')
    until(page,"document.querySelector('#archiveModel').dataset.pose==='parked'",45)
    page.click('#archiveReset')
    page.click('#archivePose')
    until(page,"document.querySelector('#archiveModel').dataset.pose==='flight'",45)


def _lucky(page,button):
    start=monotonic()
    page.click(button)
    until(page,"!!document.querySelector('#archiveModel, #archiveClose')",140)
    assert page.locator('#luckyAgain').count(),page.locator('#shipArchive').inner_text()
    elapsed=monotonic()-start
    until(page,"document.querySelector('#archiveModel')?.dataset.pose==='flight'",45)
    until(page,"document.querySelector('#archiveModel').width>400")
    rendered=monotonic()-start
    code=page.locator('#shipArchive .copyCode').first.text_content().split()[0]
    print('盲盒',code,'揭晓',round(elapsed,2),'模型就绪',round(rendered,2),flush=True)
    return code,elapsed,rendered


def _exercise(page,server,source,draws,previews):
    entries=_tiers(server,source)
    page.goto('http://'+server.host)
    until(page,"!!state?.doc && !$('lucky').disabled",40)
    previous=page.evaluate('JSON.stringify(state.doc)')
    page.click('#libraryTab')
    until(page,"document.querySelectorAll('#favorites .hit').length===3")
    for code,_,tier in entries:
        card=page.locator('#favorites .hit[data-tier="'+tier+'"]')
        assert card.locator('.copyCode').first.text_content().startswith(code)
        card.scroll_into_view_if_needed()
        card.locator('.openCard img').wait_for(timeout=45000)
        assert card.locator('img').first.evaluate('i=>i.naturalWidth>=500')
    before=len(previews)
    page.click('#favorites [data-tier=gold] .openCard')
    _check_archive(page)
    # Thumbnail, archive and the second flight view reuse the same packet.
    # The parked pose is the sole new mesh request for this round trip.
    assert len(previews)==before+1,previews
    assert page.locator('.archivePrefs .met').count()==1
    assert page.locator('.archivePrefs .unmet').count()==1
    assert '熔岩' in page.locator('.archiveRoutes').inner_text()
    assert page.locator('.archiveRoutes .signs img').count()==12
    page.click('#shipArchive .copyCode')
    until(page,"$('archiveFeedback').textContent.includes('60A7997DFD2A')")
    page.click('#archiveCompare')
    until(page,"$('comparison').open && pair?.every(s=>s.ids?.some(Boolean))",50)
    page.click('#dismiss')
    page.click('#archiveClose')
    assert page.evaluate('JSON.stringify(state.doc)')==previous
    page.click('#searchTab')
    until(page,"!document.querySelector('.searchBody').inert")
    rail_top=page.locator('#taskRail').bounding_box()['y']
    page.click('#lucky')
    page.click('#luckyCancel')
    until(page,"!$('shipArchive').open && !$('lucky').disabled")
    timing=[_lucky(page,'#lucky')]
    assert page.locator('#taskRail').bounding_box()['y']==rail_top
    page.click('#archiveSave')
    until(page,"$('archiveFeedback').textContent.includes('已加入收藏夹')")
    assert timing[0][0] in [i['portal'] for i in server.dispatch(dict(action='library'))['items']]
    for i in range(draws-1):
        timing.append(_lucky(page,'#luckyAgain'))
    details=server.dispatch(dict(action='locate',portal=timing[-1][0]))
    page.click('#luckyImport')
    page.click('#confirmBox [value=cancel]')
    assert page.evaluate('JSON.stringify(state.doc)')==previous
    page.click('#luckyImport')
    page.click('#confirmBox [value=ok]')
    until(page,"!$('shipArchive').open && !$('editor').hidden",30)
    loaded=page.evaluate('state.doc.design')
    assert set(loaded['previewParts'])==set(details['parts'])
    assert loaded['colours']==details['colours']
    assert not server.dispatch(dict(action='list'))['items']
    print('档案三档、双姿态、对照、复制、取消、收藏、复抽和导入',
          draws,'次揭晓与模型就绪均值（秒）',
          [round(sum(row[i] for row in timing)/draws,2) for i in (1,2)],flush=True)


def browser_check(real=True,draws=4):
    from tests.live import browser_api
    sync_playwright = browser_api()
    assert draws>=2
    source=require_live() if real else None
    try:
        with TemporaryDirectory() as tmp,serve(lambda _:None,tmp,source) as server,sync_playwright() as pw:
            browser=pw.chromium.launch(channel='msedge')
            try:
                page=browser.new_page(viewport=dict(width=1440,height=900),permissions=['clipboard-write'])
                errors=[]
                previews=[]
                page.on('pageerror',lambda e:errors.append(str(e)))
                def collect(req):
                    if req.method=='POST' and req.url.endswith('/api') and req.headers.get('x-preview')=='card':
                        data=req.post_data_json
                        previews.append((data.get('action'),set(data)))
                page.on('request',collect)
                if real:
                    assert source.info()['modelReady'] and source.status=='ready'
                    _exercise(page,server,source,draws,previews)
                    assert len(previews)>=3+1+draws and all(
                        row==('mesh',{'action','doc'}) for row in previews),previews
                else:
                    page.goto('http://'+server.host)
                    until(page,"!!state?.doc")
                    page.click('#searchTab')
                    assert page.locator('#lucky').is_disabled()
                    assert page.locator('#luckyState').inner_text().strip()
                assert not errors,errors
            finally:
                browser.close()
    finally:
        if source:
            for worker in (source.model,source.provider):
                if worker:
                    worker.close()


def natural_check():
    """Search in Edge using disposable project storage."""
    from tests.live import browser_api
    sync_playwright = browser_api()
    source=require_live()
    try:
        assert source.info()['modelReady'] and source.status=='ready'
        with TemporaryDirectory() as tmp,serve(lambda _:None,tmp,source) as server,sync_playwright() as pw:
            def call(action,**args):
                return server.dispatch(dict(action=action,**args))
            doc=call('init')['skeleton']
            doc['filter'].update(must=['skirt.heavy'],prefer=[
                dict(id='body.topFlap',weight=1),dict(id='wing.upperSurface',weight=1)])
            doc['search'].update(mode='continuous',scope=dict(kind='randomCenter',radius=1),
                                 stopOnMatch=False,stopRule='none')
            pid=call('create',doc=doc)['id']
            assert not call('results',id=pid)['items']
            browser=pw.chromium.launch(channel='msedge')
            try:
                page=browser.new_page(viewport=dict(width=1440,height=900),reduced_motion='no-preference')
                errors=[]
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.goto('http://'+server.host)
                until(page,'!!state?.doc',40)
                page.evaluate("""() => {
                    window.observedFlips=[]
                    document.addEventListener('animationstart',e=>{
                        if(e.animationName==='goldSweep'&&e.target.matches('#hits .hit.reveal'))
                            observedFlips.push([e.target.dataset.tier,e.target.dataset.key])
                    })
                }""")
                page.click('#searchTab')
                until(page,f"searchId==={pid!r} && !document.querySelector('#modes [value=continuous]').disabled",30)
                page.click('#modes [value=continuous]')
                until(page,"currentJob.status==='running'",30)
                required={'purple','gold','rainbow'}
                end=monotonic()+360
                while monotonic()<end:
                    status=call('status',id=pid)
                    assert status['status']=='running',status
                    if required==set(page.evaluate('observedFlips.map(x=>x[0])')):
                        break
                    page.wait_for_timeout(250)
                page.click('#jobControls [data-action=pause]')
                until(page,"currentJob.status==='paused'",30)
                status=call('status',id=pid)
                items=call('results',id=pid)['items']
                flips=page.evaluate('observedFlips')
                assert {x[0] for x in flips}==required,(status,flips)
                assert len(flips)==len({key for _,key in flips})
                assert all('_SKIRT_A' in h['parts'] for h in items)
                print('随机搜索',status['done'],status['valid'],status['checks'],status['hits'],
                      '实际翻牌',len(flips),flush=True)
                for tier,score in [('purple',0),('gold',.5),('rainbow',1)]:
                    hit=next(h for h in items if h['tier']==tier and [tier,pid+'/'+h['portal']] in flips)
                    assert hit['score']==score and sum(bool(p['met']) for p in hit['preferences'])==score*2
                    code=hit['portal']
                    card=page.locator(f'#hits [data-tier="{tier}"][data-key="{pid}/{code}"]')
                    card.scroll_into_view_if_needed()
                    card.locator('.openCard img').wait_for(timeout=60000)
                    assert card.locator('.openCard img').evaluate('n=>n.naturalWidth>=500')
                    card.locator('.openCard').click()
                    until(page,"document.querySelector('#archiveModel')?.dataset.pose==='flight'",45)
                    assert page.locator('#shipArchive').get_attribute('data-tier')==tier
                    assert page.locator('#shipArchive .met').count()==score*2
                    assert page.locator('#shipArchive .unmet').count()==2-score*2
                    assert call('locate',portal=code)['seed']==hit['seed']
                    print(tier,code,hit['seed'],score,flush=True)
                    page.click('#archiveClose')
                assert not errors,errors
            finally:
                browser.close()
    finally:
        for worker in (source.model,source.provider):
            if worker:
                worker.close()
