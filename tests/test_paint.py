"""Real paint inspection in Edge. No image or player data is saved."""
from tempfile import TemporaryDirectory

from tests.live import require_live
from src.main import serve


def paint_flow(page):
    """Check the displayed native mesh as well as the active swatch and filter."""
    from tests.test_editor import until
    main, secondary, overlay = 'Paint.Primary', 'Paint.Alternative1', 'SENTINELPROC.OVERLAY'
    grid = page.locator('#options .paintGrid button')

    def slot(path):
        page.click(f'#tree [data-slot="{path}"]')
        if page.is_visible('#preparePaint'):
            assert grid.first.is_disabled()
            page.click('#preparePaint')
            assert grid.first.is_enabled()

    def select(node):
        # A cached mesh needs no request. Wait for the *displayed* object to
        # change only if the design changed, then wait for its first draw.
        before = page.evaluate('state.doc.design')
        old = page.evaluate_handle('scene.mesh')
        try:
            with page.expect_response(lambda r: r.request.method == 'POST' and
                                      r.request.post_data_json.get('action') == 'paint') as event:
                node.click()
            assert event.value.ok, event.value.text()[:180]
            expected = event.value.json()['doc']
            page.wait_for_function('doc => JSON.stringify(state.doc)===JSON.stringify(doc)', arg=expected)
            if before != expected['design']:
                page.wait_for_function("""old => scene.mesh && scene.mesh!==old &&
                    scene.faces===scene.drawnFaces && !scene.moving""", arg=old, timeout=45000)
        finally:
            old.dispose()

    def paint(number):
        # Locate by the native index, independent of palette display order.
        index = page.evaluate("id => init.rows.find(r=>r.path===active).options.findIndex(o=>o.optionId===id)",
                              str(number))
        assert index >= 0
        select(grid.nth(index))

    def selected(path):
        return page.evaluate('k=>state.selected[k]', path)

    def group():
        return page.evaluate("state.doc.filter.paint.find(g=>g.path===active)")

    def snapshot():
        # Keep the per-vertex RGB buffers in the browser. Return only counts.
        return page.evaluate_handle("scene.faces.filter(f=>f.channels?.length).map(f=>f.colors.slice())")

    def changed(sample):
        try:
            count = page.evaluate("""prior=>{
                const current=scene.faces.filter(f=>f.channels?.length).map(f=>f.colors)
                if(!current.length || current.length!==prior.length)throw Error('涂装网格数量变化')
                let total=0
                current.forEach((rgb,j)=>{
                    if(rgb.length!==prior[j].length)throw Error('涂装顶点数量变化')
                    for(let i=0;i<rgb.length;i+=3)
                        if(rgb[i]!==prior[j][i]||rgb[i+1]!==prior[j][i+1]||rgb[i+2]!==prior[j][i+2])total++
                })
                return total
            }""", sample)
        finally:
            sample.dispose()
        return count

    page.click('#work')
    previous = page.evaluate_handle('state')
    try:
        page.click('#newDraft')
        page.wait_for_function('old => state!==old', arg=previous)
    finally:
        previous.dispose()
    until(page, "step===1 && state.doc.name===init.skeleton.name && jets.length===1 && !firstModel", 45)
    page.click('[data-step="6"]')
    slot(main)
    # Exclude swatch names and the reset button, which independently mention
    # orange, the numeral and restoring defaults even without a real warning.
    hint = ' '.join(page.locator('#options .legend').all_inner_texts())
    assert all(word in hint for word in ('默认', '1', '橙')), hint[:130]
    white, red = 6, 30
    paint(white)
    assert '白' in page.locator('.paintGrid button.on').inner_text()
    changes = []
    for layer in (1, 2, 3, 4):
        slot(overlay)
        labels = grid.all_inner_texts()
        assert len(labels) == 4 and '橙' in labels[0] and '黑' in labels[2], labels
        paint(layer)
        assert selected(overlay) == str(layer) and selected(main) == str(white)
        assert '雪白' in page.locator('#options .legend').first.inner_text()
        slot(main)
        assert '白' in page.locator('.paintGrid button.on').inner_text()
        sample = snapshot()
        paint(red)
        assert selected(main) == str(red) and '红' in page.locator('.paintGrid button.on').inner_text()
        changes.append(changed(sample))
        paint(white)
    print('主漆白换红，覆盖层 1–4 颜色变化顶点数', changes, flush=True)
    assert changes[0] == 0 and all(n > 0 for n in changes[1:]), changes

    page.locator('.paintTabs button').nth(1).click()
    select(grid.filter(has_text='白色系'))
    select(page.locator('.paintModes [data-mode="must"]'))
    whites = group()
    representative = selected(main)
    assert len(whites['keys']) > 1
    slot(overlay)
    paint(3)
    select(page.locator('.paintModes [data-mode="must"]'))
    assert '黑' in page.inner_text('#riskNotice') and '橙' not in page.inner_text('#riskNotice')
    page.click('#nextStep')
    assert '黑' in page.inner_text('#riskMessages')
    page.click('#prevStep')
    slot(overlay)
    select(page.locator('.paintModes [data-mode="any"]'))
    slot(main)
    assert group() == whites and selected(main) == representative
    assert '白色系' in page.locator('.paintGrid button.on').inner_text()
    page.locator('.paintTabs button').nth(2).click()
    paint(red)
    multi = group()
    assert len(multi['keys']) == len(whites['keys']) + 1
    slot(overlay)
    paint(2)
    slot(main)
    assert group() == multi and selected(main) == str(red)
    assert page.locator('.paintGrid button.on').count() == len(multi['keys'])
    paint(red)
    assert group() == whites and selected(main) == representative
    page.locator('.paintTabs button').nth(0).click()
    paint(white)
    select(page.locator('.paintModes [data-mode="any"]'))

    slot(overlay)
    paint(4)
    slot(secondary)
    paint(white)
    sample = snapshot()
    slot(overlay)
    paint(2)
    slot(secondary)
    paint(red)
    select(page.locator('.paintModes [data-mode="must"]'))
    slot(overlay)
    paint(4)
    slot(secondary)
    assert '红' in page.locator('.paintGrid button.on').inner_text()
    assert selected(secondary) == str(red) and selected(main) == str(white)
    assert page.evaluate("state.doc.design.colours['Paint.Alternative1'].index") == red
    assert changed(sample) > 0
    print('主漆单选、色系、多选，停用再启用副漆后实际颜色同步通过', flush=True)


def overlay_flow(page):
    """Use a new draft, verify actual displayed controls and the search document."""
    from tests.test_editor import until
    page.click('#work')
    page.click('#newDraft')
    until(page, 'step===1 && !state.doc.filter.paint?.length && !state.guidance.hardCount')
    page.click('[data-step="6"]')
    tree = page.locator('#tree button')
    assert tree.first.get_attribute('data-slot') == 'SENTINELPROC.OVERLAY'
    grid = page.locator('#options .paintGrid button')
    assert [s.splitlines()[0] for s in grid.all_inner_texts()] == [
        '1 · 固定哨兵橙', '2 · 主色拼银灰', '3 · 暗黑机甲', '4 · 双色分区']
    primary = page.locator('[data-slot="Paint.Primary"]')
    secondary = page.locator('[data-slot="Paint.Alternative1"]')
    def edit(node, action='paint'):
        with page.expect_response(lambda r: r.request.method == 'POST'
                                  and r.request.post_data_json.get('action') == action) as event:
            node.click()
        assert event.value.ok
        page.wait_for_function('doc=>JSON.stringify(state.doc)===JSON.stringify(doc)',
                               arg=event.value.json()['doc'])
    def check(main, second):
        for row, muted in ((primary, main), (secondary, second)):
            assert row.evaluate("e=>e.classList.contains('dormant')") == muted

    check(False, False)
    for i, expected in enumerate(((True, True), (False, True), (False, True), (False, False))):
        edit(grid.nth(i))
        check(*expected)
        if i == 0:
            assert '固定哨兵橙不显示主副漆' in primary.inner_text()
        if i == 2:
            assert '仅影响局部细节' in primary.inner_text()
    page.locator('.paintTabs button').nth(2).click()
    edit(grid.nth(0))
    check(False, False)
    edit(page.locator('.clearChoice'))
    check(False, False)
    primary.click()
    edit(grid.nth(6))
    edit(page.locator('.paintModes [data-mode=must]'))
    before = page.evaluate('state.doc')
    button = page.locator('#excludeOrange')
    for step in (6, 7):
        if step == 7:
            page.click('#nextStep')
        assert button.is_visible() and '固定哨兵橙' in page.inner_text('#orangeHint')
        edit(button, 'excludeOrange')
        assert button.is_hidden()
        assert page.evaluate('state.guidance.paint.allowedOverlays') == ['2', '3', '4']
        assert page.evaluate('state.doc.design') == before['design']
        page.click('#toast button' if step == 6 else '#undo')
        assert page.evaluate('state.doc') == before and button.is_visible()
    page.click('#prevStep')
    edit(grid.nth(0))
    edit(page.locator('.paintModes [data-mode=must]'))
    check(True, True)
    assert '放开' in page.inner_text('#orangeHint')
    edit(button, 'excludeOrange')
    check(False, False)
    assert page.evaluate("state.selected['Paint.Primary']==='6' && !state.errors.length")
    print('四种覆盖层、漆面联动、组合选色、两处排除与撤销通过', flush=True)


def browser_check():
    from tests.live import browser_api
    sync_playwright = browser_api()
    from tests.test_editor import until
    source=require_live()
    assert source.status=='ready' and source.info()['modelReady']
    try:
        with TemporaryDirectory() as tmp,serve(lambda url:None,data_root=tmp,source=source) as server,sync_playwright() as pw:
            b=pw.chromium.launch(channel='msedge')
            p=b.new_page()
            p.goto('http://'+server.host)
            p.wait_for_selector('#tree button')
            p.evaluate("""async()=>{
                const hit=await api('locate',{portal:'60A7997DFD2A'})
                await freshDraft(candidate(hit,'flight'))
            }""")
            until(p,'jets.length===11',40)
            p.wait_for_timeout(600)
            assert p.evaluate("state.selected['SENTINELPROC.OVERLAY']==='2' && state.selected['Paint.Primary']==='20'")
            assert p.evaluate("state.inactive.includes('Paint.Alternative1')")
            sample=p.evaluate("""()=>{
                const canvas=document.querySelector('#model')
                const pixels=canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data
                let gold=0,metal=0,green=0,light=0
                for(let i=0;i<pixels.length;i+=4){
                    if(pixels[i+3]<250)continue
                    const r=pixels[i],g=pixels[i+1],b=pixels[i+2]
                    if(r>=g-8&&r>90&&g>0.7*r&&g>b*1.3){gold++;light+=r}
                    if(g>65&&g>r+15&&g>b+15)green++
                    if(Math.max(r,g,b)<42)metal++
                }
                return {gold,metal,green,light:light/gold,inactive:state.inactive,primary:state.selected['Paint.Primary']}
            }""")
            print('L3 原生模型像素分类（预览，不代表实景）',sample)
            assert sample['gold']>3000 and sample['metal']>3000 and sample['light']>170
            assert '副色' in p.inner_text('#modelSource')
            p.evaluate("""async()=>{
                const hit=await api('locate',{portal:'302FC6BB4403'})
                await freshDraft(candidate(hit,'flight'))
            }""")
            until(p,"jets.length===1 && !scene.moving",40)
            p.wait_for_timeout(500)
            assert p.evaluate("""state.selected['SENTINELPROC.OVERLAY']==='3' &&
                state.doc.design.previewParts.includes('_LIGHTS_C1')""")
            # Visible opaque pixels only. A neutral black panel is distinct
            # from the transparent stage and the saturated red cockpit strip.
            compact=p.evaluate("""()=>{
                const c=document.querySelector('#model')
                const data=c.getContext('2d').getImageData(0,0,c.width,c.height).data
                let visible=0,black=0,red=0
                for(let i=0;i<data.length;i+=4){
                    if(data[i+3]<250)continue
                    visible++
                    const r=data[i],g=data[i+1],b=data[i+2]
                    if(Math.max(r,g,b)<55 && Math.max(r,g,b)-Math.min(r,g,b)<14)black++
                    if(r>165 && g<45 && b<45)red++
                }
                return {visible,black,red}
            }""")
            print('302FC6BB4403 机身、灯带预览',compact)
            assert compact['visible']>5000 and compact['black']/compact['visible']>.65
            assert compact['red']>40
            overlay_flow(p)
            paint_flow(p)
            b.close()
    finally:
        source.provider.close()
        source.model.close()
