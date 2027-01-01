"""Shared top bar and opt-in Edge clipboard check without changing the system clipboard."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tests.test_sc_ui import Controls


UI = Path(__file__).resolve().parents[1] / 'src/ui/static'
GROUP = '1136223291'


class GroupLink(TestCase):
    def test_local_copy_button_next_to_notice(self):
        html = (UI / 'index.html').read_text('utf8')
        controls = Controls()
        controls.feed(html)
        ids = list(controls.entries)
        self.assertEqual(ids[ids.index('freeNotice') + 1], 'qqGroup')
        tag, attrs = controls.entries['qqGroup']
        self.assertEqual(tag, 'button')
        self.assertNotIn('href', attrs)
        self.assertIn('复制群号', attrs['title'])
        self.assertIn(f'来Q群<span>{GROUP}</span>一起玩！', html)


def browser_check():
    from src.main import serve
    from tests.live import browser_api
    with (TemporaryDirectory() as data,
          serve(lambda _: None, data, engine_root=Path(data) / 'engine') as server,
          browser_api()() as pw):
        browser = pw.chromium.launch(channel='msedge')
        try:
            page = browser.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto('http://' + server.host)
            page.wait_for_selector('#shipType:enabled')
            # The connected badge is wider than the offline one.
            page.evaluate("document.querySelector('.badge').textContent='●　可查询星系'")
            page.evaluate("""Object.defineProperty(navigator.clipboard, 'writeText',
              {value:async text=>{window.copied=text}})""")
            for ship in ('sentinel', 'living'):
                page.select_option('#shipType', ship)
                page.wait_for_selector('#bioWorkshop' if ship == 'living' else '#model')
                assert page.inner_text('#qqGroup') == f'来Q群{GROUP}一起玩！'
                for width in (821, 907, 921, 1024, 1031, 1101, 1151, 1251, 1280, 1321, 1366, 1471, 1600, 1920):
                    page.set_viewport_size({'width': width, 'height': 768})
                    layout = page.evaluate("""()=>{
                      const nodes=[...document.querySelectorAll('header button,header select')]
                      const boxes=nodes.map(n=>n.getBoundingClientRect())
                      const overflow=nodes.filter(n=>n.scrollWidth>n.clientWidth+1)
                      return {overflow:overflow.map(n=>n.id||n.className),
                        aligned:boxes.every((b,i)=>b.width>0 && b.left>=0 && b.right<=innerWidth &&
                          (!i||b.left>=boxes[i-1].right) && Math.abs(b.y+b.height/2-boxes[0].y-boxes[0].height/2)<1)}
                    }""")
                    assert not layout['overflow'] and layout['aligned'], (ship, width, layout)
                page.evaluate('window.copied=null')
                page.click('#qqGroup')
                assert page.evaluate('window.copied') == GROUP
                assert page.inner_text('#toast') == f'已复制群号 {GROUP}'
            assert not errors, errors
        finally:
            browser.close()


if __name__ == '__main__':
    browser_check()
