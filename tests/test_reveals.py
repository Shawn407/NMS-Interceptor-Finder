"""Notification contracts and an explicit real Edge run with disposable storage."""
from copy import deepcopy
from html.parser import HTMLParser
from http.client import HTTPConnection
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
import unittest

from tests.live import require_live
from src.main import serve
from tests.test_editor import until


class _Shell(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids=[]
        self.modes=[]
        self.brand=''
        self.header=self.strong=self.search=self.draws=False
        self.empty_badge=False

    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        element=attrs.get('id')
        if element:
            self.ids.append(element)
        if tag=='header':
            self.header=True
        if self.header and tag=='strong':
            self.strong=True
        if element=='searchTab':
            self.search=True
        if element=='unread':
            self.empty_badge=self.search and 'hidden' in attrs
        if element=='modes':
            self.draws=True
        if self.draws and tag=='button':
            self.modes.append(attrs.get('value'))

    def handle_endtag(self,tag):
        if tag=='strong':
            self.strong=False
        if tag=='header':
            self.header=False
        if tag=='button':
            self.search=False
        if tag=='div':
            self.draws=False

    def handle_data(self,text):
        if self.header and self.strong:
            self.brand+=text


class Reveals(unittest.TestCase):
    def test_controls_and_sweep(self):
        with TemporaryDirectory() as tmp,serve(lambda _:None,tmp) as server:
            conn=HTTPConnection(*server.server_address,timeout=5)
            def read(path):
                conn.request('GET',path)
                with conn.getresponse() as response:
                    self.assertEqual(response.status,200)
                    return response.read().decode('utf8')
            try:
                shell=_Shell()
                shell.feed(read('/'))
                css=read('/style.css')
            finally:
                conn.close()
        self.assertEqual(shell.brand.strip(),'INTERCEPTOR FINDER')
        self.assertTrue(shell.empty_badge)
        for key in ('searchTab','unread','showLatest','targetOrigin','fastDraw','hits'):
            self.assertEqual(shell.ids.count(key),1,key)
        self.assertEqual(shell.modes,['single','ten','continuous'])
        self.assertRegex(css,r'@keyframes\s+goldSweep\b')
        self.assertIn('.newHit',css)
        self.assertIn('.reveal',css)

    def test_idle_cursor_has_no_results(self):
        with TemporaryDirectory() as tmp,serve(lambda _:None,tmp) as server:
            for _ in range(2):
                self.assertEqual(server.dispatch(dict(action='reveals',since=0,wait=False)),
                                 dict(seq=0,events=[]))
            self.assertEqual(server.dispatch(dict(action='list'))['items'],[])


class _DelayedNotification:
    """Hold one real long-poll response across navigation. Do not alter its body."""
    def __init__(self,dispatch):
        self.dispatch=dispatch
        self.source=dispatch.source
        self.pending=Event()
        self.release=Event()

    def __call__(self,payload):
        result=self.dispatch(payload)
        if (payload['action']=='reveals' and payload['wait'] and
                result['seq']==4 and result['events']):
            self.pending.set()
            if not self.release.wait(15):
                raise TimeoutError('未能及时切换页面')
        return result


def _exercise(page,server,gate):
    def call(action,**params):
        return server.dispatch(dict(action=action,**params))

    def event_batch(since,count):
        end=monotonic()+120
        while monotonic()<end:
            log=call('reveals',since=since,wait=False)
            if log['seq']>=since+count:
                break
            assert not any(x['job'].get('status')=='blocked' for x in call('list')['items'])
            page.wait_for_timeout(120)
        assert log['seq']==since+count,log
        assert [e['seq'] for e in log['events']]==list(range(since+1,since+count+1))
        for event in log['events']:
            assert set(event)=={'seq','id','portal','at'}
            pid=event['id']
            assert call('status',id=pid)['status']=='done'
            assert call('results',id=pid)['latestPortal']==event['portal']
        assert call('reveals',since=log['seq'],wait=False)==dict(seq=log['seq'],events=[])
        return {e['id']:e['portal'] for e in log['events']}

    def badge(count):
        mark=page.locator('#searchTab #unread')
        assert mark.is_visible()==bool(count)
        assert mark.text_content()==str(count)

    def new_card(pid,portal):
        key=pid+'/'+portal
        card=page.locator(f'#hits .hit.newHit[data-key="{key}"]')
        card.wait_for()
        assert card.locator('.cap b').evaluate("n=>getComputedStyle(n,'::before').content")=='"NEW"'
        return key

    assert call('list')['items']==[]
    saved=[]
    for doc in deepcopy(call('init')['presets'][:2]):
        doc['filter'].update(must=[],exclude=[],absentGroups=[],prefer=[],matchMode='constraints')
        doc['search'].update(mode='continuous',stopOnMatch=True)
        saved.append(call('saveBlueprint',id=None,doc=doc)['id'])
    page.goto('http://'+server.host)
    until(page,'!!state?.doc',40)
    page.evaluate("""() => {
        window.sweeps=[]
        document.addEventListener('animationstart',e=>{
            if(e.animationName==='goldSweep' && e.target.matches('#hits .hit.reveal'))
                sweeps.push(e.target.dataset.key)
        })
    }""")
    assert page.locator('header strong').inner_text()=='INTERCEPTOR FINDER'
    badge(0)
    page.click('#searchTab')
    page.click('#addTasks')
    for bid in saved:
        page.check(f'#pickList input[value="{bid}"]')
    page.click('#launchTasks')
    page.click('#anyDraw')
    until(page,"!!searchId && currentJob.status==='running' && !starting",40)
    pid=page.evaluate('searchId')
    page.click('#work')
    badge(0)
    gate.set()
    first=event_batch(0,2)
    assert len(first)==2 and pid in first
    until(page,"document.querySelector('#unread').textContent==='2'",4)
    badge(2)
    page.click('#searchTab')
    badge(0)
    key=new_card(pid,first[pid])
    until(page,"sweeps.length && !document.querySelector('#hits .reveal')",8)
    assert page.evaluate('sweeps')==[key]
    until(page,'targetScene.ids?.some(Boolean) && targetScene.drawnFaces===targetScene.faces',45)
    before=page.evaluate('searchState.doc')
    for showing in (True,False):
        page.evaluate('window.previousFaces=targetScene.faces')
        page.click('#showLatest')
        until(page,"previousFaces!==targetScene.faces && targetScene.drawnFaces===targetScene.faces && "
                   "targetScene.ids?.some(Boolean)",45)
        assert (first[pid] in page.inner_text('#targetOrigin'))==showing
        assert page.get_attribute('#showLatest','aria-pressed')==str(showing).lower()
        assert page.evaluate('searchState.doc')==before
    page.click('#projectsTab')
    page.wait_for_timeout(2200)
    badge(0)
    page.click('#searchTab')
    page.locator(f'#hits .hit[data-key="{key}"]').wait_for()
    assert not page.locator('#hits .newHit').count()
    assert page.evaluate('sweeps')==[key]
    print('two hits away, badge 2 -> 0, one sweep and preview round trip',flush=True)

    page.check('#fastDraw')
    page.select_option('#first','any')
    page.click('#modes [value=continuous]')
    page.click('#anyDraw')
    third=event_batch(2,1)
    new_card(pid,third[pid])
    page.wait_for_timeout(1000)
    badge(0)
    assert page.evaluate('sweeps')==[key]
    assert not page.locator('#hits .reveal').count()

    # This result was already visible before leaving Search. A delayed
    # notification must not turn it back into an unread result.
    page.click('#modes [value=continuous]')
    page.click('#anyDraw')
    fourth=event_batch(3,1)
    late=server.dispatch
    assert late.pending.wait(5)
    page.locator(f'#hits .hit[data-key="{pid}/{fourth[pid]}"]').wait_for(timeout=8000)
    page.click('#work')
    def caught_up(request):
        if request.method!='POST' or not request.url.endswith('/api'):
            return False
        payload=request.post_data_json
        return payload.get('action')=='reveals' and payload['since']==4
    with page.expect_request(caught_up,timeout=8000):
        late.release.set()
    badge(0)
    page.reload()
    until(page,'!!state?.doc',40)
    page.click('#searchTab')
    page.wait_for_selector('#hits .hit')
    page.click('#work')
    page.wait_for_timeout(2200)
    badge(0)
    assert call('reveals',since=4,wait=False)==dict(seq=4,events=[])
    print('fast draw skipped animation, late response and reload did not replay history',flush=True)


def browser_check():
    """Explicit Edge run. A short gate makes the away-before-hit order deterministic."""
    from tests.live import browser_api
    sync_playwright = browser_api()
    src=require_live()
    gate=Event()
    try:
        assert src.info()['modelReady'] and src.info()['status']=='ready'
        base=src.base
        def gated(key):
            if not gate.wait(25):
                raise TimeoutError('还未切到工坊')
            return base(key)
        src.base=gated
        with TemporaryDirectory() as tmp,serve(lambda _:None,tmp,src) as server,sync_playwright() as pw:
            server.dispatch=_DelayedNotification(server.dispatch)
            browser=pw.chromium.launch(channel='msedge')
            try:
                page=browser.new_page(viewport=dict(width=1440,height=900),reduced_motion='no-preference')
                page.set_default_timeout(30000)
                errors=[]
                page.on('pageerror',lambda e:errors.append(str(e)))
                page.on('dialog',lambda d:(errors.append(d.message),d.dismiss()))
                _exercise(page,server,gate)
                assert not errors,errors
            finally:
                gate.set()
                server.dispatch.release.set()
                browser.close()
    finally:
        for worker in (src.provider,src.model):
            if worker:
                worker.close()
