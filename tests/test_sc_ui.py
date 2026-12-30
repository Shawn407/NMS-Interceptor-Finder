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
        self.assertEqual(controls.shapes, ['square', 'T', 'L', 'trio'])
        for name in ('Keys', 'Slots', 'Status', 'Results', 'Planet', 'Sort'):
            self.assertIn('sc' + name, page)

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
            p.press('#scCode', 'Enter')
            p.wait_for_timeout(400)
            assert p.input_value('#scCode') == '30A7997DFD2A'
            assert not set(requests).intersection(('scStart', 'scStatus', 'scCheck'))
            for w,h in [(907,560),(1280,720),(1366,768),(1024,615)]:
                p.set_viewport_size(dict(width=w,height=h))
                assert p.locator('.scConsole').evaluate(
                    "n=>n.clientHeight>=n.scrollHeight-1 && n.clientWidth>=n.scrollWidth-1"),(w,h)
            assert p.locator('#scModel').is_hidden() and not errors, errors
        finally:
            browser.close()
