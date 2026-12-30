"""Dashboard checks. The optional Edge run only uses disposable project storage."""
from collections import Counter
from copy import deepcopy
from html.parser import HTMLParser
from http.client import HTTPConnection
from tempfile import TemporaryDirectory
from time import monotonic
import unittest

from tests.live import require_live
from src.adapters.source import Source
from src.main import serve
from tests.test_editor import Slow, until


def _save_blueprints(call):
    presets=call('init')['presets']
    saved={}
    for index in (0,2):
        doc=deepcopy(presets[index])
        doc['filter'].update(must=[],exclude=[],absentGroups=[],prefer=[],matchMode='constraints')
        doc['search'].update(mode='continuous',stopOnMatch=False)
        blueprint=call('saveBlueprint',id=None,doc=doc)
        saved[blueprint['id']]=blueprint['doc']
    return saved


class Dashboard(unittest.TestCase):
    def test_saved_picker_entries_do_not_create_tasks(self):
        with TemporaryDirectory() as tmp,serve(lambda _:None,tmp) as server:
            def call(action,**kwargs):
                return server.dispatch(dict(action=action,**kwargs))
            saved=_save_blueprints(call)
            self.assertEqual(len(saved),2)
            self.assertEqual(len({doc['name'] for doc in saved.values()}),2)
            self.assertEqual(call('list')['items'],[])
            for doc in saved.values():
                self.assertEqual(doc['search']['mode'],'continuous')
                self.assertIs(doc['search']['stopOnMatch'],False)

    def test_controls_served_once(self):
        class Elements(HTMLParser):
            def handle_starttag(self, tag, attrs):
                element=dict(attrs)
                if 'id' in element:
                    ids[element['id']]+=1
                if tag=='button' and 'value' in element:
                    modes[element['value']]+=1

        ids,modes=Counter(),Counter()
        with TemporaryDirectory() as tmp,serve(lambda _:None,tmp) as server:
            conn=HTTPConnection(*server.server_address,timeout=5)
            try:
                conn.request('GET','/')
                with conn.getresponse() as response:
                    self.assertEqual(response.status,200)
                    Elements().feed(response.read().decode('utf8'))
            finally:
                conn.close()
        for key in ('blueprints','steps','pickList','taskPicker','addTasks','launchTasks','taskRail','target','targetModel',
                    'targetPose','modes','jobControls','range','hits','showLatest','fastDraw','unread','replaceDraw'):
            self.assertEqual(ids[key],1,key)
        for key in ('single','ten','continuous'):
            self.assertEqual(modes[key],1,key)


def _observe(page,requests,real):
    """Measure three consecutive progress changes without keyboard or mouse input."""
    page.mouse.move(2,2)
    page.wait_for_timeout(300)
    boxes=page.evaluate("""() => {
        const nodes=[...document.querySelectorAll('#modes button,#jobControls button,#range,#hits')]
        return nodes.map(n=>{
            const r=n.getBoundingClientRect()
            return [n.id||n.textContent.slice(0,8),r.left,r.top,r.right,r.bottom]
        })
    }""")
    assert page.locator('#modes button').count()==3 and page.locator('#jobControls button').count()>=2
    for name,x,y,right,bottom in boxes:
        assert 0<=x<right<=1440 and 0<=y<900,(name,x,y,right,bottom)
        if name!='hits':
            assert y<bottom<=900,(name,y,bottom)
    # Two tasks can fit on a large display. Use a smaller actual viewport to
    # obtain an overflowing scroll container without adding dummy entries.
    if not real:
        page.set_viewport_size(dict(width=1230,height=490))
        page.wait_for_timeout(400)
    page.evaluate("""() => {
        const $=s=>document.querySelector(s)
        const controls=[...document.querySelectorAll('#modes button,#jobControls button,'+
            '#targetModel,#targetPose,#range,#hits,#taskRail .taskSelect,#taskRail button[data-action]')]
        const button=$('#jobControls button:enabled')
        button.focus({preventScroll:true})
        const area=[$('#taskRail'),$('#searchPage'),document.scrollingElement,
            ...document.querySelectorAll('#searchPage *')].find(n=>n &&
            n.scrollHeight>n.clientHeight+10 && n.clientHeight>0 &&
            (n===document.scrollingElement||/auto|scroll/.test(getComputedStyle(n).overflowY)))
        if(area)area.scrollTop=9
        const position=n=>{const r=n.getBoundingClientRect();return [r.x,r.y,r.width]}
        const actions=[...document.querySelectorAll('#modes button,#jobControls button')]
        const probe=window.dashboardProbe={
            controls,button,area,position,rects:controls.map(position),
            height:document.scrollingElement.scrollHeight,changes:0,
            actions,disabled:actions.map(n=>n.disabled),
            y:area?.scrollTop||0,first:$('#hits').firstChild,
            faces:targetScene.faces,scene:targetScene,frames:0,draw:targetScene.draw
        }
        probe.observer=new MutationObserver(records=>probe.changes+=records.length)
        for(const button of actions)probe.observer.observe(button,{attributeFilter:['disabled']})
        targetScene.draw=function(...args){probe.frames++;return probe.draw.apply(this,args)}
    }""")
    before=requests.copy()
    samples=[]
    heights=[]
    max_shift=0
    try:
        for _ in range(4):
            if samples:
                until(page,f"currentJob.done>{samples[-1]}",35 if real else 8)
            reading=page.evaluate("""() => {
                const a=window.dashboardProbe
                const displacement=Math.max(...a.controls.flatMap((node,i)=>
                    a.position(node).map((v,k)=>Math.abs(v-a.rects[i][k]))))
                const first=a.first
                return {done:currentJob.done,status:currentJob.status,
                    checked:Number(document.getElementById('checked').textContent.replace(/,/g,'')),
                    startHeight:a.height,height:document.scrollingElement.scrollHeight,
                    changes:a.changes,disabled:a.actions.map(n=>n.disabled),before:a.disabled,
                    focus:document.activeElement===a.button,
                    connected:a.controls.every(n=>n.isConnected),
                    kept:!first||!first.dataset?.key||
                        [...document.querySelectorAll('#hits .hit')].every(n=>n.dataset.key!==first.dataset.key||n===first),
                    displacement,scroll:a.area?.scrollTop||0,start:a.y,frames:a.frames,
                    sameModel:a.scene===targetScene&&a.faces===targetScene.faces,
                    sameResults:document.getElementById('hits').firstChild===a.first}
            }""")
            assert reading['status']=='running' and reading['focus'] and reading['connected'],reading
            assert reading['sameModel'] and reading['frames']==0,reading
            assert reading['done']==reading['checked'] and reading['kept'],reading
            assert reading['changes']==0 and reading['disabled']==reading['before'],reading
            assert reading['disabled'][:3]==[True]*3,reading
            assert reading['height']==reading['startHeight'],reading
            heights.append(reading['height'])
            max_shift=max(max_shift,reading['displacement'])
            assert reading['displacement']<1 and reading['scroll']==reading['start'],reading
            if not real:
                assert reading['sameResults'] and reading['start']>0,reading
            samples.append(reading['done'])
        delta=requests-before
        assert delta['watch']>=3 and not delta['estimate'] and not delta['mesh'],delta
        if not real:
            assert not delta['results'],delta
        print('progress',samples,'page heights',heights,'disabled mutations',reading['changes'],
              'draws',reading['frames'],'max shift',max_shift,
              'focus',reading['focus'],'scroll',reading['scroll'],'API',dict(delta),flush=True)
    finally:
        page.evaluate("""() => {
            const a=window.dashboardProbe
            a.observer.disconnect()
            a.scene.draw=a.draw
            if(a.area)a.area.scrollTop=0
            delete window.dashboardProbe
        }""")
        if not real:
            page.set_viewport_size(dict(width=1440,height=900))


def _rotate(page):
    until(page,'targetScene?.ids?.some(Boolean) && targetScene.drawnFaces===targetScene.faces',40)
    canvas=page.locator('#targetModel')
    canvas.scroll_into_view_if_needed()
    box=canvas.bounding_box()
    assert box and min(box['width'],box['height'])>60,box
    yaw=page.evaluate('targetScene.cam.yaw')
    x,y=(box['x']+box['width']*.36,box['y']+box['height']*.45)
    page.mouse.move(x,y)
    page.mouse.down()
    page.mouse.move(x+box['width']*.23,y+12,steps=5)
    page.mouse.up()
    until(page,'!targetScene.moving')
    assert abs(page.evaluate('targetScene.cam.yaw')-yaw)>.05
    page.click('#targetReset')
    until(page,'!targetScene.moving')
    assert abs(page.evaluate('targetScene.cam.yaw')-yaw)<1e-7
    page.evaluate('window.beforePose=targetScene.faces')
    page.click('#targetPose')
    until(page,'targetScene.faces!==window.beforePose && targetScene.drawnFaces===targetScene.faces && targetScene.ids.some(Boolean)',40)
    page.evaluate('delete window.beforePose')


def _hit_check(page,call,pid,doc):
    """Compare the actual retained result with its own independent library copy."""
    item=call('results',id=pid,doc=doc)['items'][0]
    codes=item.get('portals') or [item['portal']]
    until(page,f"document.querySelector('#hits .hit')?.dataset.key==={pid+'/'+item['portal']!r}",30)
    for container in ('hits','favorites'):
        card=page.locator('#'+container+' .hit').first
        card.wait_for()
        until(page,f"""(()=>{{
            const images=[...document.querySelector('#{container} .hit').querySelectorAll('.glyphs img')]
            return images.length==={len(codes)*12} && images.every(i=>i.complete&&i.naturalWidth>0)
        }})()""",30)
        assert card.locator('.glyphs').evaluate_all("""rows=>rows.map(r=>
            [...r.querySelectorAll('[data-glyph]')].map(c=>c.dataset.glyph).join(''))""")==codes
        assert [v.split()[0] for v in card.locator('.copyCode').all_text_contents()]==codes
        card.get_by_text('对照设计',exact=True).click()
        until(page,"document.getElementById('comparison').open && pair?.length===2 && "
                   "pair.every(s=>s.ids?.some(Boolean)&&s.drawnFaces===s.faces)",45)
        assert page.evaluate('pair[0].motion===pair[1].motion && pair[0].cam===pair[1].cam')
        page.evaluate('pair[1].zoom(1.2)')
        until(page,'!pair[1].moving')
        page.click('#camReset')
        until(page,'!pair[0].moving')
        page.click('#dismiss')
        if container=='hits':
            card.locator('.saveHit').click()
            until(page,"document.getElementById('toast').textContent.includes('已加入收藏夹')")
            page.click('#libraryTab')
    assert call('library')['items'][0]['portal']==item['portal']
    print('verified result and library',codes,'glyphs',len(codes)*12,'both comparisons',flush=True)


def _exercise(page,call,requests,real,saved):
    def status(pid):
        return call('status',id=pid)
    def wait(pid,expected,after=-1):
        end=monotonic()+(50 if real else 8)
        while True:
            job=status(pid)
            if job.get('status')==expected and job.get('done',0)>after:
                return job['done']
            assert monotonic()<end,(expected,job,page.locator('#toast').text_content())
            page.wait_for_timeout(100)

    def row(pid):
        return page.locator(f'#taskRail [data-pid="{pid}"]')
    def select(pid):
        row(pid).locator('.taskSelect').click()
        until(page,f"searchId==={pid!r} && currentJob.status==='running' && currentJob.done>0 && "
                   f"document.getElementById('target').textContent.includes({names[pid]!r})",40)
    def control(pid,action):
        row(pid).locator(f'button[data-action="{action}"]').click()

    until(page,'!!state?.doc',40)
    assert page.locator('header strong').inner_text()=='INTERCEPTOR FINDER'
    assert page.locator('#unread').is_hidden()
    draft=page.evaluate('state.doc')
    page.click('#searchTab')
    page.click('#addTasks')
    for bid in saved:
        page.check(f'#pickList input[type=checkbox][value="{bid}"]')
    page.click('#launchTasks')
    page.click('#anyDraw')
    until(page,"document.querySelectorAll('#taskRail [data-pid]').length===2",40)
    tasks=call('list')['items']
    assert len(tasks)==2
    names={task['id']:task['name'] for task in tasks}
    assert not set(names).intersection(saved)
    by_name={name:pid for pid,name in names.items()}
    a,b=(by_name[doc['name']] for doc in saved.values())
    originals={pid:call('open',id=pid)['doc'] for pid in names}
    assert [originals[a],originals[b]]==list(saved.values())
    for pid in names:
        wait(pid,'running',0)
        assert status(pid)['remaining'] is None
    select(a)
    _rotate(page)
    _observe(page,requests,real)
    select(b)
    until(page,'targetScene?.ids?.some(Boolean)',40)
    control(a,'pause')
    paused=wait(a,'paused')
    other=wait(b,'running',status(b)['done'])
    assert status(a)['done']==paused and page.evaluate('searchId')==b
    control(a,'resume')
    resumed=wait(a,'running',paused)
    assert page.evaluate('searchId')==b
    print('A paused/resumed',paused,resumed,'B advanced to',other,flush=True)

    page.click('#work')
    assert page.evaluate('state.doc')==draft
    start={pid:status(pid)['done'] for pid in names}
    generations={pid:status(pid)['generation'] for pid in names}
    bid=next(iter(saved))
    page.click('#projectsTab')
    page.click(f'#blueprints [data-bid="{bid}"] .editBlueprint')
    until(page,f"state.doc.name==={saved[bid]['name']!r}")
    assert page.evaluate('state.doc.design')==saved[bid]['design']
    page.click('#tools summary')
    page.select_option('#preset','1')
    until(page,"state.doc.design.previewParts.includes('_LIGHTS_F')")
    assert page.evaluate('state.doc.name')==saved[bid]['name']
    page.click('#steps [data-step="5"]')
    path=page.evaluate("init.rows.find(r=>r.options.some(o=>o.optionId==='_TOPFLAP_A')).path")
    assert '_TOPFLAP_A' not in page.evaluate('state.doc.design.previewParts')
    flap=page.locator(f'#tree button[data-slot="{path}"]')
    if not flap.is_visible():
        flap.locator('..').locator('summary').click()
    flap.click()
    page.click('#options button[title="_TOPFLAP_A"]')
    until(page,"state.doc.design.previewParts.includes('_TOPFLAP_A')",40)
    with page.expect_response(lambda r:r.url.endswith('/api') and r.request.method=='POST' and
                              r.request.post_data_json.get('action')=='saveBlueprint') as response:
        page.click('#projectSave')
    result=response.value.json()
    assert response.value.ok and result['id']==bid,result
    assert result['doc']['name']==saved[bid]['name']
    assert '_TOPFLAP_A' in result['doc']['design']['previewParts']
    assert result['doc']['design']!=saved[bid]['design']
    edited=result['doc']
    shelf={item['id']:item['doc'] for item in call('blueprints')['items']}
    assert shelf=={**saved,bid:edited}
    assert {t['id'] for t in call('list')['items']}==set(names)
    for pid in names:
        assert wait(pid,'running',start[pid])>start[pid]
        assert status(pid)['generation']==generations[pid]
        assert call('open',id=pid)['doc']==originals[pid]
    page.click('#searchTab')
    until(page,f"searchId==={b!r} && currentJob.status==='running' && "
               f"document.getElementById('target').textContent.includes({names[b]!r})",40)
    assert page.evaluate('searchState.doc')==originals[b]
    select(a)
    assert page.evaluate('searchState.doc')==originals[a]
    control(b,'stop')
    stopped=wait(b,'stopped')
    running=wait(a,'running',status(a)['done'])
    assert status(b)['done']==stopped and page.evaluate('searchId')==a
    if real:
        until(page,"!!document.querySelector('#hits .hit')",90)
    control(a,'stop')
    wait(a,'stopped')
    if real:
        until(page,"currentJob.status==='stopped'")
        _hit_check(page,call,a,originals[a])
    page.click('#work')
    assert page.evaluate('state.doc')==edited
    print('blueprint overwrite isolated',[start[a],start[b]],'->',[running,stopped],flush=True)
    # Returning to the same stopped task can briefly expose its previous job
    # and range. Wait for this tab's data before typing the next portal code.
    with page.expect_response(lambda r:r.url.endswith('/api') and r.request.method=='POST' and
                              r.request.post_data_json.get('action')=='estimate'):
        page.click('#searchTab')
    until(page,f"searchId==={a!r} && currentJob.status==='stopped' && "
               "!document.getElementById('parse').disabled && rangeCount>0",40)
    previous=None
    for code in ('1123456789AB','60A7CDEF0123'):
        if previous:
            page.click('#work')
            page.click('#searchTab')
            # Click immediately, as a player would when pasting the next code.
            # During a refresh an inert form must defer the click. Switching
            # back to the same target must not erase the earlier input.
            page.click('#portal')
            assert page.input_value('#portal').upper()==previous
            assert page.evaluate("document.activeElement===document.getElementById('portal')")
            page.keyboard.press('Control+a')
            page.keyboard.insert_text(code.lower())
        else:
            page.fill('#portal',code.lower())
        with page.expect_request(lambda r:r.url.endswith('/api') and r.method=='POST' and
                                 r.post_data_json.get('action')=='parse') as parsed:
            page.click('#parse')
        assert parsed.value.post_data_json['portal'].upper()==code
        until(page,f"""[...document.querySelectorAll('#glyphs [data-glyph]')]
            .map(c=>c.dataset.glyph).join('')==={code!r}""")
        if real:
            until(page,"""document.querySelectorAll('#glyphs img').length===12 &&
                [...document.querySelectorAll('#glyphs img')].every(i=>i.complete&&i.naturalWidth>0)""")
            assert not page.locator('#glyphs small').is_visible()
        else:
            assert page.locator('#glyphs svg').count()==12
            assert '示意' in page.locator('#glyphs small').inner_text()
        previous=code
    print('portal input 0-F', 'native' if real else 'fallback',flush=True)


def browser_check(real=False):
    """Explicit Edge run, never reads or writes an existing player project."""
    from tests.live import browser_api
    sync_playwright = browser_api()
    src=(require_live()
         if real else Source(Slow(),'test','test',True))
    try:
        if real:
            assert src.info()['modelReady'] and src.info()['status']=='ready'
        with TemporaryDirectory() as tmp,serve(lambda _:None,tmp,src) as server,sync_playwright() as pw:
            def call(action,**kwargs):
                return server.dispatch(dict(action=action,**kwargs))
            saved=_save_blueprints(call)
            assert len(saved)==2 and not call('list')['items']
            requests=Counter()
            errors=[]
            def track(request):
                if request.method=='POST' and request.url.endswith('/api'):
                    data=request.post_data_json
                    action='cardMesh' if request.headers.get('x-preview')=='card' and data['action']=='mesh' else data['action']
                    requests[action]+=1
            browser=pw.chromium.launch(channel='msedge')
            try:
                page=browser.new_page(viewport=dict(width=1440,height=900))
                page.set_default_timeout(25000 if real else 8000)
                page.on('request',track)
                page.on('pageerror',lambda err:errors.append(str(err)))
                def unexpected_dialog(dialog):
                    errors.append((dialog.type,dialog.message))
                    dialog.dismiss()
                page.on('dialog',unexpected_dialog)
                page.goto('http://'+server.host)
                _exercise(page,call,requests,real,saved)
                assert not errors,errors
            finally:
                browser.close()
    finally:
        if real:
            for worker in (src.provider,src.model):
                if worker:
                    worker.close()
