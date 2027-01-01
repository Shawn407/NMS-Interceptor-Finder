"""Opt-in Edge checks. Use an isolated storage root even with the local renderer."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep, monotonic
from src.adapters.source import Source
from tests.live import require_live
from src.main import serve


import unittest


class GuidedUI(unittest.TestCase):
    def test_guided_controls(self):
        root = Path(__file__).resolve().parents[1] / 'src/ui/static'
        html = (root / 'index.html').read_text('utf8')
        script = (root / 'app.js').read_text('utf8')
        for identifier in ('prevStep','nextStep','legacyJets','tools','lucky','finalName'):
            self.assertIn('id="'+identifier+'"',html)
        for label in ('驾驶舱与眼型','主翼与上翼','下翼与起落架','侧裙与机鼻','背脊与顶部小翼','涂装与材质','总览与保存目标','最好留空','多选几个'):
            self.assertIn(label,script)
        for rule in ('any','gold','rainbow','none'):
            self.assertGreaterEqual(html.count('value="'+rule+'"'),2)
        self.assertNotIn('jetLock', html+script)
        self.assertNotIn('喷口数。未选部位',html)
        self.assertNotIn('flightIds(await packet',script)
        self.assertNotRegex(script, r'\b(?:prompt|confirm)\(')


class Slow:
    name='调度测试'
    domain='isolated'
    timeout=5
    version='1'
    environment='synthetic'

    def base(self,key):
        sleep(.04)
        return dict(valid=False,address=key,build='test')

    def confirm(self,key):
        raise AssertionError

    def cancel(self): pass


def until(page,expression,seconds=15):
    end=monotonic()+seconds
    while monotonic()<end:
        if page.evaluate(expression):
            return
        page.wait_for_timeout(90)
    raise AssertionError((expression,page.locator('#toast').text_content()))


def guided_edge():
    """Two linear builds on the complete local catalogue, without player data."""
    from tests.live import browser_api
    sync_playwright = browser_api()
    src=require_live()
    try:
        assert src.info()['modelReady']
        with TemporaryDirectory() as tmp,serve(lambda _:None,tmp,src) as server,sync_playwright() as pw:
            b=pw.chromium.launch(channel='msedge')
            p=b.new_page(viewport=dict(width=1366,height=768))
            errors=[]
            p.on('pageerror',lambda e:errors.append(str(e)))
            p.on('dialog',lambda d:(errors.append(d.type),d.dismiss()))
            p.set_default_timeout(15000)
            p.goto('http://'+server.host)
            until(p,'!!state && jets.length>0',45)
            def next_step(i):
                p.click('#nextStep')
                assert p.evaluate('step')==i
                assert p.evaluate('document.body.scrollWidth<=innerWidth&&document.body.scrollHeight<=innerHeight')
            def slot(name):
                p.locator('#tree button').filter(has_text=name).first.click()
            def select(value,mode='any'):
                node=p.locator('#options .partCard').filter(has=p.locator(f'.choice[title="{value}"]'))
                with p.expect_response(lambda r:r.request.method=='POST' and r.request.post_data_json.get('action')=='attitude') as resp:
                    node.locator(f'[data-kind="{mode}"]').click()
                assert resp.value.ok,resp.value.text()
                until(p,f'state.selected[active]==={value!r} && state.attitudes[active]?.mode==={mode!r}')
            def paint(node):
                with p.expect_response(lambda r:r.request.method=='POST' and r.request.post_data_json.get('action')=='paint') as resp:
                    node.click()
                assert resp.value.ok,resp.value.text()
                until(p,'JSON.stringify(state.doc.filter)===JSON.stringify('+resp.value.text()+'.doc.filter)')
            for heavy in (False,True):
                p.click('#newDraft')
                until(p,'step===1 && state.doc.name===init.skeleton.name && jets.length===1 && scene.ids.some(Boolean)',45)
                slot('灯带与眼型')
                select('_LIGHTS_C','must')
                next_step(2)
                slot('上翼')
                select('_WINGSO_OFLIP' if heavy else '_WINGSO_NULL','must')
                if heavy:
                    slot('加长翼')
                    select('_EXTRAWINGS_TOPS4Q','must')
                    slot('翼鳍')
                    select('_TYPE_WHITE1Q','prefer')
                else:
                    assert '加长翼' not in p.locator('#tree').inner_text()
                next_step(3)
                select('_WINGSU_LEGS' if heavy else '_WINGSU_NULL','must')
                next_step(4)
                select('_SKIRT_A' if heavy else '_SKIRT_B','must')
                if heavy:
                    slot('机鼻')
                    select('_AFRONT_SNOUT2','must')
                else:
                    slot('裙翼')
                    select('_SKIRTWINGS_NULL','must')
                next_step(5)
                if not heavy:
                    select('_ENGINE_NULL2','must')
                slot('顶部小翼')
                select('_TOPFLAP_A' if heavy else '_TOPFLAP_NULL','prefer' if heavy else 'must')
                next_step(6)
                if heavy:
                    paint(p.locator('.paintGrid button').nth(3))
                    paint(p.locator('.paintModes [data-mode=must]'))
                    slot('主漆')
                    p.locator('.paintTabs button').nth(1).click()
                    paint(p.locator('.paintGrid button').first)
                    paint(p.locator('.paintModes [data-mode=prefer]'))
                    assert p.evaluate('state.doc.filter.paint.at(-1).keys.length>1')
                    p.locator('.paintTabs button').nth(0).click()
                    paint(p.locator('.paintGrid button').nth(0))
                    p.locator('.paintTabs button').nth(2).click()
                    paint(p.locator('.paintGrid button').nth(1))
                    for mode in ('must','exclude','any','prefer'):
                        paint(p.locator(f'.paintModes [data-mode={mode}]'))
                        rule=p.evaluate("state.doc.filter.paint.find(g=>g.path==='Paint.Primary')")
                        if mode=='any':
                            assert not rule
                        else:
                            assert rule['mode']==mode and len(rule['keys'])==2
                    assert p.evaluate("state.selected['Paint.Primary']==='1'")
                next_step(7)
                p.click('#prevStep')
                next_step(7)
                until(p,'jets.length>0',50)
                assert not p.locator('#jetLock').count()
                assert not p.evaluate("state.doc.filter.must.some(x=>x.startsWith('jets.'))")
                if not heavy:
                    assert len(p.evaluate('state.doc.filter.absentGroups'))>=5
                else:
                    assert ' 或 ' in p.locator('#rules').inner_text()
                    p.select_option('#defaultFirst','rainbow')
                    until(p,"state.doc.search.stopRule==='rainbow'")
                assert not p.evaluate('state.errors')
                assert not p.locator('#rules').evaluate("e=>e.innerText.includes('_')||e.innerText.includes('colour:')")
                name='重装白翼' if heavy else '极简细腿'
                p.fill('#finalName',name)
                p.click('#nextStep' if heavy else '#finalSave')
                until(p,'!!blueprintId')
                assert p.evaluate('state.doc.name')==name
                if heavy:
                    until(p,"!document.querySelector('#searchPage').hidden && document.querySelector('#first').value==='rainbow'")
                    assert p.evaluate('searchState.doc.filter.paint.length===2')
                print(name,'all seven stages passed',flush=True)
            assert not errors,errors
            b.close()
    finally:
        src.provider.close()
        src.model.close()


def browser_check(real=False):
    from tests.live import browser_api
    sync_playwright = browser_api()
    src=require_live() if real else Source(Slow(),'test','test',True)
    try:
        if real:
            assert src.info()['modelReady']
        with TemporaryDirectory() as tmp,serve(lambda _:None,tmp,src) as server,sync_playwright() as pw:
            def call(action,**args):return server.dispatch(dict(action=action,**args))
            b=pw.chromium.launch(channel='msedge')
            p=b.new_page(viewport=dict(width=1380,height=900))
            errors=[]
            p.on('pageerror',lambda e:errors.append(str(e)))
            p.set_default_timeout(12000)
            p.goto('http://'+server.host)
            p.wait_for_selector('#tree button')
            dialogs=[]
            p.on('dialog',lambda d:(dialogs.append(d.type),d.dismiss()))
            requests=[]
            p.on('request',lambda r:requests.append(r.post_data_json['action']) if r.method=='POST' else None)
            assert p.locator('#steps [data-step]').count()==7
            until(p,'scene.ids?.some(Boolean) && jets.length>0')
            p.click('#newDraft')
            until(p,'state.doc.name===init.skeleton.name && scene.ids?.some(Boolean) && jets.length>0')
            assert p.locator('#tree [data-required=true]').count()>=1
            assert p.evaluate('rows(state).filter(r=>r.required&&!r.fixed).length>=2')
            assert p.locator('#tree [data-fixed=true]').count()==0
            assert not p.locator('.clearChoice').count()
            assert p.locator('#shapeAdvice').is_visible()
            assert p.evaluate("""() => init.rows.every(r=>{
                const host=document.createElement('div')
                renderOptions(r,host)
                const empty=r.options.filter(o=>o.empty||(!o.linked&&o.optionId.includes('_NULL')))
                if(empty.length) return !host.querySelector('.clearChoice') &&
                    host.querySelector('.choice').title===empty[0].optionId &&
                    host.querySelector('[data-kind=must]').innerText==='必须留空' &&
                    host.querySelectorAll('[data-kind=must]').length===r.options.length &&
                    host.querySelectorAll('.emptyChoice').length===1
                return !!host.querySelector('.clearChoice')===(!r.required&&!r.fixed)
            })""")
            p.click('#steps [data-step="7"]')
            p.click('#lockShape')
            until(p,'document.getElementById("shapeAdvice").hidden && state.doc.filter.must.length>=3')
            assert not p.evaluate("state.doc.filter.must.some(x=>x.startsWith('jets.'))")
            p.click('#undo')
            until(p,'state.doc.filter.must.length===0')
            p.click('#steps [data-step="1"]')
            assert '空节点' not in p.locator('#tree').text_content()
            p.evaluate('window.firstFaces=scene.faces')
            before=requests.count('mesh'),requests.count('choose')+requests.count('attitude')
            p.locator('#options .choice:not(.on)').first.hover()
            p.wait_for_timeout(650)
            p.mouse.move(12,12)
            p.wait_for_timeout(180)
            assert before==(requests.count('mesh'),requests.count('choose')+requests.count('attitude'))
            assert p.evaluate("window.firstFaces===scene.faces && !scene.selected.length")
            assert not p.locator('#readout').inner_text()
            for i in (2,3,4,5,6,7,1):
                p.click(f'#steps [data-step="{i}"]')
                assert p.locator(f'#steps [data-step="{i}"]').get_attribute('aria-current')=='step'
                if i==7:
                    assert p.locator('#exact').is_visible()
                else:
                    assert p.locator('#tree button').count()
            if real:
                p.click('#tools summary')
                p.select_option('#preset','0')
                until(p,"state.doc.name===init.presets[0].name && jets.length===11")
                p.click('#steps [data-step="2"]')
                p.click('#tools summary')
                p.check('#allSlots')
                assert p.evaluate("rows(state).some(r=>r.fixed)")
                p.uncheck('#allSlots')
                p.click('#tools summary')
                p.click('#steps [data-step="2"]')
                p.locator('#tree button').filter(has_text='机翼结构').first.click()
                prior=p.evaluate('state.doc')
                p.click('#options button[title="_WINGS_H"]')
                until(p,"state.doc.design.previewParts.includes('_WINGS_H')")
                assert '_WINGS_V' not in p.evaluate('state.doc.design.previewParts')
                assert not dialogs and not p.evaluate('scene.selected.length')
                p.click('#toast button')
                until(p,"state.doc.design.previewParts.includes('_WINGS_V') && jets.length===11")
                assert p.evaluate('state.doc')==prior
                x,y=p.evaluate("""()=>{
                    const index=scene.faces.findIndex((f,i)=>f.path&&scene.ids.includes(i+1))
                    const n=scene.ids.indexOf(index+1)
                    return [n%scene.canvas.width/scene.dpi,Math.floor(n/scene.canvas.width/scene.dpi)]
                }""")
                p.locator('#model').click(position=dict(x=x,y=y))
                until(p,"!!document.querySelector('#tree button.on')")
                assert not p.evaluate('scene.selected.length')
            p.click('#steps [data-step="1"]')
            p.locator('#options [data-kind=prefer]').first.click()
            until(p,"!!document.querySelector('#options [data-kind=prefer].on')")
            p.click('#projectSave')
            until(p,'!!blueprintId')
            key=p.evaluate('blueprintId')
            doc=call('blueprints')['items'][0]['doc']
            doc['search'].update(mode='continuous',stopOnMatch=False)
            doc['filter'].update(must=[],exclude=[],absentGroups=[],prefer=[],matchMode='constraints')
            pid=call('start',doc=doc)['id']
            before=call('open',id=pid)['doc']
            p.click('#tools summary')
            p.select_option('#preset','2')
            until(p,"dirty() && state.doc.design.previewParts.includes('_WINGS_V') && state.doc.filter.must.length===init.presets[2].filter.must.length")
            p.click('#projectSave')
            until(p,"!dirty()")
            assert call('blueprints')['items'][0]['id']==key
            assert call('open',id=pid)['doc']==before
            p.click('#copy')
            until(p,f"blueprintId!=={key!r} && !!blueprintId")
            assert len(call('blueprints')['items'])==2
            p.click('#newDraft')
            until(p,'!blueprintId')
            assert call('status',id=pid)['status']=='running'
            call('stop',id=pid)
            if real:
                p.click('#steps [data-step="2"]')
                p.locator('#tree button').filter(has_text='上翼').first.click()
                p.click('#options button[title="_WINGSO_OFLIP"]')
                p.locator('#tree button').filter(has_text='加长翼').first.click()
                p.click('#options button[title="_EXTRAWINGS_TOPS4Q"]')
                until(p,"scene.faces.filter(f=>f.path?.endsWith('TOPS4Q/_TYPE_')).reduce((n,f)=>n+f.indices.length/3,0)===1288")
                until(p,"scene.faces.filter((f,i)=>f.path?.endsWith('TOPS4Q/_TYPE_') && scene.ids.includes(i+1)).length===2")
                p.locator('#tree button').filter(has_text='翼鳍').first.click()
                assert not p.locator('.clearChoice').count()
                p.click('#options button[title="_TYPE_WHITE1Q"]')
                until(p,"state.doc.design.previewParts.includes('_TYPE_WHITE1Q') && jets.length")
                assert not p.evaluate('hardCount(state.doc.filter)')
                p.click('#steps [data-step="7"]')
                p.click('#nextStep')
                p.click('#modes button[value=single]')
                p.wait_for_selector('#zeroRules[open]')
                p.keyboard.press('Escape')
                until(p,"!starting")
                assert len(call('list')['items'])==1
                p.click('#modes button[value=single]')
                p.click('#lockDraw')
                until(p,"!!searchId && hardCount(searchState.doc.filter)>0",35)
                locked=call('open',id=p.evaluate('searchId'))['doc']['filter']['must']
                assert any(s.endswith('=_TYPE_WHITE1Q') for s in locked)
                assert not p.evaluate('hardCount(state.doc.filter)')
            assert not dialogs,dialogs
            assert not errors,errors
            b.close()
    finally:
        if real:
            src.provider.close()
            src.model.close()
