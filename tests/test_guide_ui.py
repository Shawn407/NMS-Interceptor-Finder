"""Player guidance in the workshop. Live checks use a disposable data directory."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.test_editor import until
from tests.test_sc_ui import Controls


class GuidanceUI(TestCase):
    def test_paint_safety_actions(self):
        folder = Path(__file__).resolve().parents[1] / 'src/ui/static'
        html = (folder / 'index.html').read_text('utf8')
        parser = Controls()
        parser.feed(html)
        self.assertEqual(parser.entries['excludeOrange'][0], 'button')
        self.assertIn('自动排除固定橙（覆盖层 1）', html)
        script = (folder / 'app.js').read_text('utf8')
        self.assertIn("apply('excludeOrange')", script)
        self.assertIn('allowedOverlays', script)
        self.assertIn('固定哨兵橙不显示主副漆', script)
        self.assertIn('当前样式不显示副漆', script)
        self.assertIn('仅影响局部细节', script)

    def test_player_controls(self):
        folder = Path(__file__).resolve().parents[1] / 'src/ui/static'
        markup = (folder / 'index.html').read_text('utf8')
        parser = Controls()
        parser.feed(markup)
        controls = parser.entries
        self.assertEqual(controls['guideOpen'][1]['aria-controls'], 'guideDialog')
        self.assertEqual(controls['guideDialog'][0], 'dialog')
        self.assertNotIn('open', controls['guideDialog'][1])
        for name in ('guideClose', 'riskJump', 'relaxQuick', 'relax'):
            self.assertEqual(controls[name][0], 'button')
        for term in ('3～5', '必须留空', '多选几个', '最好有', '炫彩', '一键放宽为推荐策略'):
            self.assertIn(term, markup)
        self.assertIn('aria-live', controls['riskSummary'][1])
        script = (folder / 'app.js').read_text('utf8')
        self.assertIn("apply('relax')", script)
        self.assertNotIn("api('relax'", script)


def guide_flow(page, native=True):
    """Run after the desktop shell has loaded. No saved items are created."""
    page.click('#work')
    until(page, '!!state?.guidance')
    assert not page.locator('#guideDialog').is_visible()
    page.click('#guideOpen')
    guide = page.locator('#guideDialog')
    assert guide.is_visible() and guide.locator('li').count() == 4
    assert all(text in guide.inner_text() for text in ('预览', '必须留空', '多选几个', '3～5'))
    page.click('#guideClose')
    page.click('#newDraft')
    until(page, "step===1 && !state.guidance.hardCount && !blueprintId")
    page.click('#tools summary')
    page.select_option('#preset', '0')
    until(page, "step===1 && state.doc.name===init.presets[0].name")
    page.click('#riskJump')
    until(page, 'step===7')
    page.click('#exact')
    until(page, "state.doc.filter.matchMode==='exact' && state.guidance.hardCount>5")
    level = page.locator('#riskLevel').inner_text()
    assert level == page.locator('#riskJump b').inner_text()
    assert '最好有' in page.locator('#riskMessages').inner_text()
    assert 1 <= page.locator('#riskFactors li').count() <= 3
    before = page.evaluate('state.doc')
    assert page.locator('#relax').is_visible()
    page.click('#relax')
    until(page, "state.doc.filter.matchMode==='constraints' && !!state.doc.filter.prefer.length")
    after = page.evaluate('state.doc')
    assert before['design'] == after['design']
    assert page.evaluate('state.guidance.hardCount') < len(before['filter']['must'])
    page.click('#toast button')
    assert page.evaluate('state.doc') == before
    print('精确锁定', level, '放宽后保留造型，撤销后恢复全部条件', flush=True)
    page.click('#newDraft')
    until(page, "step===1 && !state.guidance.hardCount")
    assert page.locator('#riskJump b').inner_text() == '轻松'
    if not native:
        return

    def paint(node):
        with page.expect_response(lambda r: r.request.method == 'POST'
                                  and r.request.post_data_json.get('action') == 'paint') as response:
            node.click()
        assert response.value.ok
        until(page, 'JSON.stringify(state.doc.filter)===JSON.stringify(' +
              response.value.text() + '.doc.filter)')

    page.click('[data-step="6"]')
    page.click('[data-slot="SENTINELPROC.OVERLAY"]')
    paint(page.locator('.paintGrid button').nth(1))
    paint(page.locator('.paintModes [data-mode="must"]'))
    page.click('[data-slot="Paint.Alternative1"]')
    assert page.locator('.paintGrid button').first.is_disabled()
    page.click('#preparePaint')
    paint(page.locator('.paintGrid button').first)
    paint(page.locator('.paintModes [data-mode="must"]'))
    until(page, "state.guidance.level==='存在冲突'")
    assert '副漆' in page.locator('#riskNotice').inner_text()
    assert page.locator('#riskNotice').is_visible()
    page.click('#nextStep')
    assert '副漆' in page.locator('#riskMessages').inner_text()
    before = page.evaluate('state.doc')
    page.click('#prevStep')
    page.click('#relaxQuick')
    until(page, "!state.guidance.conflicts.length")
    assert page.evaluate('state.doc.design') == before['design']
    assert page.evaluate("state.doc.filter.paint.every(c=>c.mode==='prefer')")
    page.click('#undo')
    assert page.evaluate('state.doc') == before
    print('副漆提醒、冲突标记、快速放宽与撤销通过', flush=True)
    page.click('#newDraft')
    until(page, "step===1 && !state.guidance.hardCount")


def browser_check(real=False):
    from src.main import serve
    from tests.live import browser_api, require_live
    sync_playwright = browser_api()
    source = require_live() if real else None
    try:
        with TemporaryDirectory() as tmp, serve(lambda _: None, tmp, source) as server, sync_playwright() as pw:
            browser = pw.chromium.launch(channel='msedge')
            try:
                page = browser.new_page(viewport=dict(width=1280, height=720))
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.on('dialog', lambda d: (errors.append(d.type), d.dismiss()))
                page.set_default_timeout(15000)
                page.goto('http://' + server.host)
                guide_flow(page, native=real)
                for width, height in [(821, 560), (907, 560), (1280, 720), (1440, 900)]:
                    page.set_viewport_size(dict(width=width, height=height))
                    for step in (1, 6, 7):
                        page.click(f'[data-step="{step}"]')
                        assert page.evaluate("""() => {
                          const controls=document.querySelectorAll('.projectBar button,.stepFooter button')
                          return document.body.scrollWidth<=innerWidth && document.body.scrollHeight<=innerHeight &&
                            [...controls].every(n=>n.scrollWidth<=n.clientWidth+1)
                        }"""), (width, height, step)
                assert not errors, errors
            finally:
                browser.close()
    finally:
        if source:
            source.provider.close()
            source.model.close()
