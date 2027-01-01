"""Living ship UI contract; run this module directly for the no-engine Edge check."""
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, SkipTest

from src.main import serve
from tests.test_sc_ui import Controls


class LivingUI(TestCase):
    def test_living_pages_and_independent_shape_controls(self):
        page = Controls()
        ui = Path(__file__).resolve().parents[1] / 'src/ui/static'
        page.feed((ui / 'index.html').read_text('utf8'))
        for name in ('shipType', 'bioGalaxy', 'bioPlanet', 'bioLoad', 'bioShape', 'bioDimension'):
            self.assertEqual(page.entries[name][0], 'select')
        for name in ('bioStart', 'bioLucky', 'bioLocate'):
            self.assertIn('disabled', page.entries[name][1])
        for name in ('luckyFilter', 'bioLuckyFilter'):
            self.assertEqual(page.entries[name][0], 'div')
        for name in ('bioWorkshop', 'bioSearch', 'bioLocator', 'bioProjectPage', 'bioLibrary'):
            self.assertIn('hidden', page.entries[name][1])

    def test_local_scripts_and_recovery_guide(self):
        with TemporaryDirectory() as tmp, serve(lambda _: None, tmp) as server:
            conn = HTTPConnection(*server.server_address, timeout=5)
            try:
                for path, mime in (('/living.js', 'text/javascript'), ('/living.css', 'text/css')):
                    conn.request('GET', path)
                    with conn.getresponse() as response:
                        self.assertEqual(response.status, 200, path)
                        self.assertTrue(response.getheader('Content-Type').startswith(mime))
                        text = response.read().decode()
                        if path.endswith('.js'):
                            for term in ('未激活的虚空蛋', '10,000 纳米', '4,000 光年', '关闭多人联机',
                                         '使用附近建筑重启任务', '读取刚才的恢复点', '海洋', '光照'):
                                self.assertIn(term, text)
            finally:
                conn.close()


def shapes(page, key):
    """Exercise the same toggles for both ship types, including last-item protection."""
    toggle = page.locator('#' + key + 'Only')
    checks = page.locator('#' + key + 'Shapes input')
    selected = page.locator('#' + key + 'Shapes input:checked')
    assert not toggle.is_checked()
    toggle.check()
    assert checks.count() == selected.count() == 5
    assert sorted(c.input_value() for c in checks.all()) == ['I', 'L', 'T', 'Z', 'square']
    for c in checks.all()[1:]:
        c.uncheck()
    checks.first.click()
    assert selected.count() == 1 and selected.input_value() == 'square'
    toggle.uncheck()
    assert not checks.first.is_visible() and selected.count() == 0
    toggle.check()
    assert selected.count() == 5


def offline():
    from src.adapters.private import installed_source
    from tests.live import _close, browser_api
    with TemporaryDirectory() as tmp:
        source = installed_source(Path(tmp) / 'missing')
        try:
            if source.model is None:
                raise SkipTest(source.reason)
            assert source.provider is None
            with serve(lambda _: None, tmp, source) as server, browser_api()() as pw:
                browser = pw.chromium.launch(channel='msedge')
                try:
                    page = browser.new_page(viewport={'width': 1280, 'height': 720})
                    page.set_default_timeout(8000)
                    errors = []
                    page.on('pageerror', lambda e: errors.append(str(e)))
                    page.goto('http://' + server.host)
                    page.wait_for_selector('#shipType:enabled')
                    page.select_option('#shipType', 'living')
                    page.wait_for_selector('#bioModel[data-pose=flight]')
                    page.click('#bioTree button[data-path="_TOPACC_"]')
                    page.click('#bioOptions button:nth-child(2)')
                    page.wait_for_selector('#bioRules .warn')
                    page.click('#bioUndo')
                    page.click('#bioTree button[data-path="_COCKPIT_"]')
                    page.click('#bioOptions button:nth-child(2)')
                    page.click('#bioRules [data-mode=must]')
                    page.click('#bioNext')
                    assert page.locator('#bioTree button').count() == 3
                    page.fill('#bioName', '未装引擎')
                    page.click('#bioSave')
                    page.wait_for_selector('#bioCopy')
                    page.click('#searchTab')
                    page.wait_for_selector('#bioTargetModel[data-pose]')
                    assert page.locator('#bioStart').is_disabled() and page.locator('#bioLucky').is_disabled()
                    shapes(page, 'bioLucky')
                    page.click('#scTab')
                    page.fill('#bioCode', '402FC6BB4403')
                    assert page.locator('#bioLocate').is_disabled()
                    page.wait_for_selector('#bioSlots img')
                    page.click('#projectsTab')
                    page.wait_for_selector('#bioBlueprints .projectItem')
                    page.select_option('#shipType', 'sentinel')
                    page.click('#searchTab')
                    shapes(page, 'lucky')
                    assert not errors, errors
                finally:
                    browser.close()
        finally:
            _close(source)
    print('工坊、蓝图、原生符文与两套盲盒筛选已通过无引擎检查。')


if __name__ == '__main__':
    from tests.live import optional_cli
    optional_cli(offline)
