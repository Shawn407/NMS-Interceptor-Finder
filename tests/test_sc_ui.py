"""The local locator needs no third-party scripts or additional file access."""
from html.parser import HTMLParser
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from src.main import serve


class Controls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.entries = {}
        self.shapes = []

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        identity = data.get('id')
        if identity:
            if identity in self.entries:
                raise AssertionError('Duplicate ID ' + identity)
            self.entries[identity] = (tag, data)
        if 'data-shape' in data:
            self.shapes.append(data['data-shape'])


class LocatorUI(TestCase):
    def test_keyboard_and_results_accessibility(self):
        controls = Controls()
        ui = Path(__file__).resolve().parents[1] / 'src/ui/static'
        controls.feed((ui / 'index.html').read_text('utf8'))
        page = controls.entries
        for name in ('Tab', 'Start', 'Stop', 'Back', 'Clear', 'Paste'):
            self.assertEqual(page['sc' + name][0], 'button')
        self.assertIn('disabled', page['scStart'][1])
        self.assertIn('hidden', page['scPage'][1])
        self.assertEqual(page['scCode'][0], 'input')
        self.assertEqual(page['scModel'][0], 'canvas')
        self.assertEqual(page['scProgress'][0], 'progress')
        self.assertEqual(page['scNatural'][1]['type'], 'checkbox')
        self.assertEqual(page['scTabs'][1]['role'], 'tablist')
        self.assertEqual(controls.shapes, ['square', 'T', 'L', 'Z', 'I', 'trio'])
        for name in ('Keys', 'Slots', 'Status', 'Results', 'Planet', 'Sort'):
            self.assertIn('sc' + name, page)

    def test_dimension_and_survey_controls(self):
        ui = Path(__file__).resolve().parents[1] / 'src/ui/static'
        controls = Controls()
        html = (ui / 'index.html').read_text('utf8')
        controls.feed(html)
        self.assertEqual(controls.entries['scGalaxy'][0], 'select')
        self.assertIn('选择星系维度并输入 12 位门码', html)
        self.assertIn('已跳过地表海拔、坡度与海洋判定', html)
        self.assertIn('批量抽卡仅限欧几里得', html)
        script = (ui / 'supercharge.js').read_text('utf8')
        self.assertIn('现场无船', script)
        self.assertIn("mark('empty')", script)
        self.assertNotIn('扑空', html + script)

    def test_scripts_and_styles_in_restricted_local_server(self):
        with TemporaryDirectory() as tmp, serve(lambda _: None, tmp) as server:
            conn = HTTPConnection(*server.server_address, timeout=5)
            try:
                for path, mime in (('/', 'text/html'), ('/supercharge.js', 'text/javascript'),
                                   ('/supercharge.css', 'text/css')):
                    conn.request('GET', path)
                    with conn.getresponse() as response:
                        self.assertEqual(response.status, 200, path)
                        self.assertTrue(response.getheader('Content-Type').startswith(mime))
                        self.assertIn("script-src 'self'", response.getheader('Content-Security-Policy'))
                        content = response.read().decode()
                        if path == '/':
                            self.assertLess(content.index('/supercharge.js'), content.index('/app.js'))
                            self.assertIn('/supercharge.css', content)
                        else:
                            self.assertNotIn('build', content)
                            self.assertNotIn('localStorage', content)
                            self.assertNotIn('sessionStorage', content)
            finally:
                conn.close()


def offline_check():
    """Opt-in Edge control check. No private helper or clipboard access."""
    from tests.live import browser_api
    sync_playwright = browser_api()
    with TemporaryDirectory() as tmp, serve(lambda _: None, tmp) as server, sync_playwright() as pw:
        browser = pw.chromium.launch(channel='msedge')
        try:
            p = browser.new_page(viewport=dict(width=1280, height=720))
            requests, errors = [], []
            p.on('pageerror', lambda err: errors.append(str(err)))
            p.on('request', lambda req: requests.append(req.post_data_json['action'])
                 if req.method == 'POST' and req.url.endswith('/api') else None)
            p.goto('http://' + server.host)
            p.wait_for_selector('#tree button')
            p.click('#scTab')
            galaxies = p.locator('#scGalaxy option')
            assert galaxies.count() == 256
            values = galaxies.evaluate_all("xs=>xs.map(x=>Number(x.value))")
            assert values[:6] == [0, 1, 2, 9, 18, 255] and sorted(values) == list(range(256))
            assert p.input_value('#scGalaxy') == '0'
            assert galaxies.first.inner_text() == '1 · 欧几里得 (Euclid)'
            p.select_option('#scGalaxy', '9')
            p.fill('#scCode', ' 60a7 997d fd2a ')
            assert p.input_value('#scCode') == '60A7997DFD2A'
            assert p.locator('#scStart').is_disabled() and p.locator('#scFallback').is_visible()
            assert p.locator('#scSlots svg').count() == 12
            assert p.locator('#scKeys svg').count() == 16
            p.locator('#scSlots button').first.click()
            p.click('#scKeys button[data-glyph="3"]')
            assert p.input_value('#scCode') == '30A7997DFD2A'
            p.click('#work')
            p.click('#scTab')
            assert p.input_value('#scGalaxy') == '9'
            p.locator('#scGalaxy').press_sequentially('256')
            assert p.input_value('#scGalaxy') == '255'
            p.press('#scGalaxy', 'Enter')
            p.locator('#scGalaxy').press_sequentially('115')
            assert p.input_value('#scGalaxy') == '114'
            p.press('#scCode', 'Enter')
            p.wait_for_timeout(400)
            assert p.input_value('#scCode') == '30A7997DFD2A'
            # Opening the same code from a search/library card must still
            # reset the survey to Euclid, even from another dimension.
            p.evaluate("supercharge.open('30A7997DFD2A')")
            assert p.input_value('#scGalaxy') == '0'
            assert not set(requests).intersection(('scStart', 'scStatus', 'scCheck'))
            p.click('#scL')
            for key in ('Z', 'I', 'trio'):
                p.locator('#scTabs [aria-selected=true]').press('ArrowRight')
                assert p.locator('#scTabs [aria-selected=true]').get_attribute('data-shape') == key
            for w,h in [(821,560),(907,560),(1280,720),(1366,768),(1024,615)]:
                p.set_viewport_size(dict(width=w,height=h))
                assert p.locator('.scConsole').evaluate(
                    "n=>n.clientHeight>=n.scrollHeight-1 && n.clientWidth>=n.scrollWidth-1"),(w,h)
                assert p.locator('.scBar').evaluate("""n=>{
                    const tabs=[...n.querySelectorAll('button')]
                    const filters=n.querySelector('.scFilters')
                    const last=tabs.at(-1).getBoundingClientRect()
                    return n.scrollWidth<=n.clientWidth && tabs.length===6 &&
                        tabs.every(t=>t.offsetTop===tabs[0].offsetTop && t.scrollWidth<=t.clientWidth) &&
                        last.right<=filters.getBoundingClientRect().left &&
                        filters.querySelector('select').offsetWidth>120
                }"""), (w,h)
            assert p.locator('#scModel').is_hidden() and not errors, errors
        finally:
            browser.close()
