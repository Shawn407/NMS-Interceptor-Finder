"""Opt-in Edge check using live catalogue and a temporary, isolated library."""
from tempfile import TemporaryDirectory

from src.main import serve
from tests.live import require_live, _close, browser_api, optional_cli
from tests.test_editor import until

SAMPLES = (
    ('206B9A7DFD2A', '1', ()),
    ('60A7997DFD2A', '2', ('Paint.Primary',)),
    ('1068977E1D2B', '3', ('Paint.Primary',)),
    ('2177987D96CC', '4', ('Paint.Primary', 'Paint.Alternative1')),
)


def verify_channels(view, hit, channels, options, archive=False):
    swatches = view.locator('.shipSwatch')
    assert swatches.count() == len(channels), view.inner_text()
    for channel in channels:
        value = hit['colours'][channel]
        option = options[channel, value['optionId']]
        chip = swatches.filter(has_text=option['tone']).and_(
            view.locator('[data-channel="' + channel + '"]'))
        assert chip.get_attribute('data-index') == str(value['index'])
        expected = 'rgb(' + ', '.join(map(str, option['rgb'])) + ')'
        assert chip.locator('i').evaluate('i=>getComputedStyle(i).backgroundColor') == expected
        assert option['hex'] in chip.get_attribute('title')
        if archive:
            assert option['hex'] in chip.inner_text()
    paint = view.locator('.shipPaint')
    assert paint.evaluate('n=>n.scrollWidth<=n.clientWidth')
    if archive:
        assert '黑色骨架' in paint.inner_text()


def live_check():
    api = browser_api()
    source = require_live()
    try:
        with TemporaryDirectory() as tmp, serve(lambda _:None, tmp, source) as server, api() as pw:
            hits = {}
            for code, overlay, _ in SAMPLES:
                hit = server.dispatch(dict(action='locate',portal=code))
                assert hit['colours']['SENTINELPROC.OVERLAY'] == overlay
                assert 'jetCount' not in hit
                hits[code] = hit
                server.dispatch.library.add(hit)
            browser = pw.chromium.launch(channel='msedge')
            page = browser.new_page(viewport=dict(width=1280, height=768))
            errors = []
            page.on('pageerror', lambda err: errors.append(str(err)))
            page.goto('http://' + server.host)
            until(page, '!!state?.doc && scene.ids?.some(Boolean)', 45)
            options = {(r['path'], o['optionId']): o for r in page.evaluate('init.rows')
                       if r['kind']=='colour' for o in r['options']}
            legacy = page.evaluate('init.skeleton')
            legacy['filter'].update(must=['jets.1'], prefer=[dict(id='jets.3', weight=1)])
            page.evaluate('d=>freshDraft(d)', legacy)
            page.evaluate('switchStep(7)')
            assert page.locator('#legacyJets').is_visible()
            assert page.locator('#shapeAdvice').is_visible()
            assert '0 项' in page.locator('#conditionCount').inner_text()
            assert not page.evaluate('prefers(state.doc.filter)')
            assert 'jets.1' in page.evaluate('state.doc.filter.must')
            actions = []
            page.on('request', lambda r: actions.append(r.post_data_json.get('action'))
                    if r.method=='POST' else None)
            locked = page.evaluate('d=>lockedDesign(d)', legacy)
            assert 'shape' in actions and 'mesh' not in actions
            assert 'jets.1' not in locked['filter']['must']
            page.click('#libraryTab')
            until(page, "document.querySelectorAll('#favorites .hit').length===4")
            for code, layer, channels in SAMPLES:
                card = page.locator('#favorites .hit').filter(has_text=code)
                verify_channels(card, hits[code], channels, options)
                if layer == '3':
                    assert '局部' in card.locator('.shipPaint').inner_text()
                card.locator('.openCard').click()
                archive = page.locator('#shipArchive')
                archive.locator('.shipPaint').wait_for()
                verify_channels(archive, hits[code], channels, options, archive=True)
                print(code, archive.locator('.shipPaint').inner_text().replace(chr(10),' '), flush=True)
                page.click('#archiveClose')
            assert not errors, errors
            browser.close()
    finally:
        _close(source)


if __name__=='__main__':
    optional_cli(live_check)
